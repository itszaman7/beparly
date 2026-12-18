"""Read-only preparation and transactional application of master-data imports."""
import re
from decimal import Decimal

from django.core.exceptions import ValidationError
from rest_framework.exceptions import ValidationError as SerializerError

from accounts.team_policy import STOCK_RECEIVE, allows, allows_stock
from accounting.models import Contact, normalize_customer_phone
from accounting.services import ensure_party_accounts, setup_business, setup_shop_cash
from audit.services import record, snapshot
from products.barcodes import assert_barcode_available
from products.models import Category, Product, ProductAttributeValue, ProductVariant, ProductUnit, StockBatch
from products.serializers import CategorySerializer, ProductSerializer, ProductUnitSerializer, ProductVariantSerializer
from products.variants import make_attributes, make_variant
from products.views import OpeningSerializer
from stockkeeper.models import StockLocation
from stockkeeper.services import receive, validate_location
from stockkeeper.views import parse_location_data

from .schema import ATTRIBUTE_PAIRS, SPECS


class RowError(ValueError):
    def __init__(self, field, message, choices=None):
        self.field = field
        self.choices = choices
        super().__init__(message)


def require(member, permission):
    if not allows(member, permission):
        raise RowError('permission', 'Your role does not allow this action or field.')


def phone_key(value):
    try:
        return normalize_customer_phone(value)
    except ValidationError:
        return re.sub(r'[\s().-]', '', value).casefold()


def category_map(business_id):
    rows = {c.pk: c for c in Category.objects.filter(business_id=business_id)}
    result = {}
    for category in rows.values():
        parts, seen, cursor = [], set(), category
        while cursor:
            if cursor.pk in seen:
                break
            seen.add(cursor.pk)
            parts.append(cursor.name)
            cursor = rows.get(cursor.parent_id)
        result['/'.join(reversed(parts)).casefold()] = category
    return result


def path_key(value):
    return '/'.join(part.strip() for part in value.split('/')).casefold()


def category_for(business_id, path):
    if not path:
        return None
    category = category_map(business_id).get(path_key(path))
    if not category or not category.is_active:
        raise RowError('category_path', 'Category not found or inactive. Import categories first.')
    return category


def category_match(categories, name, field, virtual=()):
    key = name.casefold()
    matches = sorted({path for path in (*categories, *virtual) if path.rsplit('/', 1)[-1] == key})
    if len(matches) > 1:
        choices = [{'value': path, 'label': category_label(categories, path)} for path in matches
                   if path not in categories or categories[path].is_active]
        raise RowError(field, 'Several categories use this name. Choose the correct one.', choices[:25])
    return matches[0] if matches else ''


def category_label(categories, path):
    return ' / '.join(categories[part].name if part in categories else part.rsplit('/', 1)[-1]
                      for part in ('/'.join(path.split('/')[:i + 1]) for i in range(len(path.split('/')))))


def product_category(member, values, selection):
    name = values.get('category', '')
    if not name:
        return category_for(member.business_id, values.get('category_path', '')), None
    categories = category_map(member.business_id)
    path = selection or (path_key(name) if '/' in name else category_match(categories, name, 'category'))
    if path and path in categories:
        category = categories[path]
        if not category.is_active:
            raise RowError('category', 'This category is inactive. Choose an active category.')
        return category, None
    if selection or '/' in name:
        raise RowError('category', 'This category was not found. Enter an existing category or a new category name.')
    require(member, 'catalog.categories')
    return None, validate(CategorySerializer(data={'name': name}, context={'business_id': member.business_id}))


def product_supplier(member, values):
    name = values.get('supplier', '')
    if not name:
        return None, ''
    if len(name) > 160:
        raise RowError('supplier', 'Use at most 160 characters.')
    matches = list(Contact.objects.filter(business_id=member.business_id, name__iexact=name).order_by('pk')[:2])
    if len(matches) > 1:
        raise RowError('supplier', 'Several contacts use this name. Use a unique supplier name before importing.')
    if matches:
        contact = matches[0]
        if not contact.is_supplier or not contact.is_active:
            raise RowError('supplier', 'Check this name in Contacts. The existing contact must be an active supplier.')
        return contact, ''
    require(member, 'contacts.supplier_create')
    return None, name


def opening_stock(member, values, tracking):
    quantity = values.get('opening_quantity', '')
    extra = {key: values.get(key, '') for key in ('opening_unit_cost', 'stock_location', 'batch', 'expiry_date')}
    if not quantity and not any(extra.values()):
        return None
    data = {'quantity': quantity or '0'}
    cost = extra['opening_unit_cost'] or values.get('purchase_price', '')
    if cost:
        data['unit_cost'] = cost
    if extra['batch']:
        data['lot_code'] = extra['batch']
    if extra['expiry_date']:
        data['expires_on'] = extra['expiry_date']
    serializer = OpeningSerializer(data=data)
    if not serializer.is_valid():
        labels = {'quantity': 'opening_quantity', 'unit_cost': 'opening_unit_cost',
                  'lot_code': 'batch', 'expires_on': 'expiry_date'}
        key, messages = next(iter(serializer.errors.items()))
        raise RowError(labels.get(key, 'opening_quantity'), str(messages[0]))
    stock = serializer.validated_data
    if not stock['quantity']:
        if any(extra.values()):
            raise RowError('opening_quantity', 'Enter a positive opening quantity or clear the opening stock details.')
        return None
    if not allows_stock(member, STOCK_RECEIVE):
        raise RowError('opening_quantity', 'Your role cannot post opening stock.')
    require(member, 'catalog.cost')
    location_id = None
    if extra['stock_location']:
        location = StockLocation.objects.filter(business_id=member.business_id, is_active=True,
                                                 name__iexact=extra['stock_location']).first()
        if not location:
            raise RowError('stock_location', 'Use the name of an active shop or warehouse.')
        location_id = location.pk
    try:
        location = validate_location(member.business_id, location_id)
    except ValueError as exc:
        raise RowError('stock_location', 'Choose an active stock location or set a default location.') from exc
    if tracking != Product.SIMPLE and not stock.get('lot_code'):
        raise RowError('batch', 'Enter a batch number for tracked opening stock.')
    if tracking == Product.EXPIRY and not stock.get('expires_on'):
        raise RowError('expiry_date', 'Enter an expiry date for expiry-tracked opening stock.')
    if tracking == Product.SIMPLE and (stock.get('lot_code') or stock.get('expires_on')):
        raise RowError('batch', 'Choose batch or expiry tracking to import a batch.')
    return {**stock, 'location': location}


def product_setup(member, values, selection=None):
    category, new_category = product_category(member, values, selection)
    supplier, new_supplier = product_supplier(member, values)
    return dict(category=category, new_category=new_category, supplier=supplier, new_supplier=new_supplier)


def has_attributes(values):
    return any(values.get(key) for pair in ATTRIBUTE_PAIRS for key in pair) or bool(values.get('color') or values.get('size'))


def option_values(values):
    options = {}

    def add(name, value, name_field, value_field):
        if not name:
            raise RowError(name_field, 'Enter an attribute name for this value.')
        if not value:
            raise RowError(value_field, 'Enter a value for this attribute.')
        if len(name) > 80 or len(value) > 100:
            raise RowError('attributes', 'Use up to 80 characters for a name and 100 for a value.')
        if name.casefold() in options:
            raise RowError(name_field, 'Each attribute name can appear only once per row.')
        options[name.casefold()] = (name, value)

    for name_key, value_key in ATTRIBUTE_PAIRS:
        name, value = values.get(name_key), values.get(value_key)
        if name or value:
            add(name, value, name_key, value_key)
    for key, label in (('color', 'Color'), ('size', 'Size')):
        if values.get(key):
            add(label, values[key], key, key)
    if len(options) > len(ATTRIBUTE_PAIRS):
        raise RowError('attributes', 'Use up to eight attributes per row.')
    return dict(options.values())


def package_product(candidates, values, selection):
    name = values.get('product_name')
    if not name:
        raise RowError('product_name', 'Enter the product name or SKU.')
    choices = option_values(values)
    matches = candidates.filter(product__name__iexact=name).prefetch_related('selections__attribute', 'selections__value')
    if selection:
        matches = matches.filter(pk=selection)
    if not choices:
        matches = list(matches.order_by('product__name', 'label', 'pk')[:25])
    else:
        matches = [variant for variant in matches if
                   {s.attribute.name.casefold(): s.value.value.casefold() for s in variant.selections.all()}
                   == {k.casefold(): v.casefold() for k, v in choices.items()}]
    if len(matches) > 1:
        raise RowError('product_name', 'More than one product or variant matches. Choose the correct one.',
                       [{'value': str(v.pk), 'label': ' · '.join(filter(None, [v.product.name, v.label, v.sku]))}
                        for v in matches[:25]])
    return matches[0] if matches else None


def validate(serializer):
    serializer.is_valid(raise_exception=True)
    return serializer


def check_sku(business_id, sku):
    if Product.objects.filter(business_id=business_id, sku=sku).exists() or ProductVariant.objects.filter(business_id=business_id, sku=sku).exists():
        raise RowError('sku', 'SKU already exists. Existing records are never overwritten.')


def product_values(business_id, values, *, variant=False):
    keys = {'name', 'sku', 'barcode', 'description', 'base_unit', 'purchase_price', 'retail_price',
            'wholesale_price', 'minimum_stock', 'tracking_mode', 'label'}
    data = {k: v for k, v in values.items() if k in keys and v != ''}
    if variant:
        data.pop('name', None)
        data.pop('description', None)
    else:
        data.pop('label', None)
    data.setdefault('base_unit', 'Piece')
    if values.get('sku'):
        check_sku(business_id, values['sku'])
    if values.get('barcode'):
        assert_barcode_available(business_id, values['barcode'])
    return data


def prepare(kind, rows, member, virtual_categories=(), selections=None):
    selections = selections or {}
    business_id = member.business_id
    require(member, SPECS[kind]['permission'])
    for row in rows:
        values = row['values']
        for f in SPECS[kind]['fields']:
            if f['required'] and not f['key'].startswith('attribute.') and not values.get(f['key']):
                raise RowError(f['key'], f"{f['label']} is required.")
            if f['permission'] and values.get(f['key']):
                require(member, f['permission'])
        if values.get('tracking_mode', 'simple') not in ('', 'simple'):
            require(member, 'stock.tracking')
    values = rows[0]['values']
    if kind == 'products' and any(has_attributes(row['values']) for row in rows):
        require(member, 'catalog.variants')
        return prepare_variants(rows, member, named=True, selected=selections)
    if kind == 'products':
        if Product.objects.filter(business_id=business_id, name__iexact=values['name']).exists() and not values.get('sku'):
            raise RowError('name', 'A product with this name already exists. Enter a distinct name or an unused SKU.')
        return {**product_setup(member, values, selections.get('category')),
                'stock': opening_stock(member, values, values.get('tracking_mode') or Product.SIMPLE),
                'serializer': validate(ProductSerializer(data=product_values(business_id, values), context={'business_id': business_id}))}
    if kind == 'categories':
        if '/' in values['name']:
            raise RowError('name', 'Enter a category name without /. Put its parent in Under category.')
        parent_name = values.get('parent_name', '')
        parent_path = path_key(parent_name or values.get('parent_path', ''))
        categories = category_map(business_id)
        if parent_name and '/' not in parent_name:
            parent_path = selections.get('parent_name') or category_match(categories, parent_name, 'parent_name', virtual_categories)
            if not parent_path:
                raise RowError('parent_name', 'Add the parent category to the file or use an existing name.')
        parent = categories.get(parent_path)
        if parent_path and (not parent or not parent.is_active) and parent_path not in virtual_categories:
            raise RowError('parent_name' if parent_name else 'parent_path', 'Parent category not found or failed validation.')
        full_path = '/'.join(filter(None, [parent_path, values['name'].casefold()]))
        if full_path in categories:
            raise RowError('name', 'This category path already exists.')
        serializer = validate(CategorySerializer(data={'name': values['name'], **({'parent': parent.pk} if parent else {})}, context={'business_id': business_id}))
        return {'serializer': serializer, 'path': full_path}
    if kind == 'packaging':
        candidates = ProductVariant.objects.filter(business_id=business_id, is_active=True, product__is_active=True).select_related('product')
        if values.get('sku'):
            variant = candidates.filter(sku=values['sku']).first()
        else:
            variant = package_product(candidates, values, selections.get('product_name'))
        if not variant:
            raise RowError('product_name', 'Active product or variant not found. Import products first.')
        if ProductUnit.objects.filter(variant=variant, name__iexact=values['name']).exists():
            raise RowError('name', 'This packaging unit already exists for this SKU.')
        assert_barcode_available(business_id, values.get('barcode', ''))
        data = {k: values[k] for k in ('name', 'factor', 'selling_price', 'barcode') if values.get(k)}
        return {'serializer': validate(ProductUnitSerializer(data=data)), 'variant': variant}
    if kind == 'locations':
        fields = parse_location_data(values, creating=True)
        if StockLocation.objects.filter(business_id=business_id, name__iexact=fields['name']).exists():
            raise RowError('name', 'A location with this name already exists.')
        return {'fields': fields}
    if kind in ('customers', 'suppliers'):
        role = 'customer' if kind == 'customers' else 'supplier'
        limits = {'name': 160, 'phone': 20, 'address': 255, 'district': 80, 'area': 100,
                  'notes': 2000, 'payment_terms': 240}
        for key, limit in limits.items():
            if len(values.get(key, '')) > limit:
                raise RowError(key, f'Use at most {limit} characters.')
        phone = values.get('phone', '')
        if role == 'customer':
            phone = normalize_customer_phone(phone)
            if values.get('customer_type', '') not in ('', 'regular', 'wholesale'):
                raise RowError('customer_type', 'Choose regular or wholesale.')
        key = phone_key(phone) if phone else ''
        # Compare legacy/local and E.164 representations, including suppliers.
        matches = [c for c in Contact.objects.filter(business_id=business_id).exclude(phone='') if phone_key(c.phone) == key] if key else []
        if len(matches) > 1:
            raise RowError('phone', 'Several contacts use this phone. Resolve them manually before importing.')
        contact = matches[0] if matches else None
        if contact:
            for existing in ('customer', 'supplier'):
                if getattr(contact, f'is_{existing}'):
                    require(member, f'contacts.{existing}_view')
                    require(member, f'contacts.{existing}_edit')
            if not contact.is_active:
                raise RowError('phone', 'The matching contact is inactive. Review it manually.')
            if getattr(contact, f'is_{role}'):
                raise RowError('phone', f'This contact is already a {role}.')
            if role == 'customer':
                normalize_customer_phone(contact.phone)
            return {'contact': contact, 'role': role, 'action': 'role'}
        if role == 'supplier' and not phone and Contact.objects.filter(business_id=business_id, name__iexact=values['name'], address__iexact=values.get('address', '')).exists():
            raise RowError('name', 'A contact with this name and address exists. Review it manually.')
        fields = {k: values.get(k, '') for k in limits}
        fields.update(phone=phone_key(phone) if phone else '', customer_type=values.get('customer_type') or 'regular')
        return {'fields': fields, 'role': role, 'action': 'create'}
    if kind == 'variants':
        return prepare_variants(rows, member)
    raise ValueError('Unsupported import type.')


def prepare_variants(rows, member, *, named=False, selected=None):
    selected = selected or {}
    business_id = member.business_id
    values = rows[0]['values']
    parent_sku = values.get('product_sku', '')
    products = Product.objects.filter(business_id=business_id)
    if named:
        matches = products.filter(name__iexact=values['name'])
        if selected.get('name'):
            matches = matches.filter(pk=selected['name'])
        matches = list(matches.order_by('sku')[:25])
        if len(matches) > 1:
            raise RowError('name', 'Several products use this name. Choose the product to add variants to.',
                           [{'value': str(p.pk), 'label': f'{p.name} · {p.sku}'} for p in matches
                            if p.is_active and p.product_type == 'variant'])
        if selected.get('name') and not matches:
            raise RowError('name', 'The selected product was changed. Upload again to choose a match.')
        product = matches[0] if matches else None
    else:
        product = products.filter(sku=parent_sku).first()
    if product and (product.product_type != 'variant' or not product.is_active):
        raise RowError('name' if named else 'product_sku', 'The existing product must be active and already have variants.')
    parent_values = dict(values)
    for key in ('category', 'category_path', 'description', 'supplier'):
        candidates = {row['values'][key].casefold(): row['values'][key] for row in rows if row['values'].get(key)}
        if len(candidates) > 1:
            raise RowError(key, 'Use the same value for all variants of this product.')
        if candidates:
            parent_values[key] = next(iter(candidates.values()))
    if any(row['values']['name'].casefold() != values['name'].casefold() for row in rows):
        raise RowError('name', 'Use the same product name for every variant.')
    variants, stocks, combinations, attributes = [], [], set(), {}
    attribute_names = {}
    for row in rows:
        value = row['values']
        selections = option_values(value) if named else {k[10:]: v for k, v in value.items() if k.startswith('attribute.')}
        if not selections or any(not v or len(v) > 100 for v in selections.values()):
            raise RowError('attributes', 'Enter the attribute values for every variant. Use up to 100 characters per value.')
        if not attribute_names:
            attribute_names = {name.casefold(): name for name in selections}
        if {name.casefold() for name in selections} != set(attribute_names):
            raise RowError('attributes', 'Use the same attribute names for all variants of this product.')
        selections = {attribute_names[name.casefold()]: choice for name, choice in selections.items()}
        combination = tuple(sorted((k.casefold(), v.casefold()) for k, v in selections.items()))
        if combination in combinations:
            raise RowError('attributes', 'This combination of attribute values is repeated.')
        combinations.add(combination)
        data = product_values(business_id, value, variant=True)
        validate(ProductVariantSerializer(data=data))
        data['selections'] = selections
        variants.append(data)
        stocks.append(opening_stock(member, value, data.get('tracking_mode') or Product.SIMPLE))
        for name, choice in selections.items():
            attributes.setdefault(name, {}).setdefault(choice.casefold(), choice)
    if any(len(choices) > 100 for choices in attributes.values()):
        raise RowError('attributes', 'An option can have up to 100 values.')
    if product:
        if parent_values.get('supplier') or (named and (parent_values.get('category') or parent_values.get('category_path'))):
            setup = product_setup(member, parent_values, selected.get('category'))
            if (parent_values.get('supplier') and getattr(setup['supplier'], 'pk', None) != product.supplier_id
                    or setup['new_supplier'] or setup['new_category']
                    or (parent_values.get('category') or parent_values.get('category_path'))
                    and getattr(setup['category'], 'pk', None) != product.category_id):
                raise RowError('name', 'The category and supplier must match the existing product. Clear those cells to keep its details.')
        existing = {a.name.casefold(): (a, {v.value.casefold(): v for v in a.values.all()}) for a in product.attributes.prefetch_related('values')}
        existing_combinations = {tuple(sorted((s.attribute.name.casefold(), s.value.value.casefold()) for s in variant.selections.select_related('attribute', 'value'))) for variant in product.variants.filter(is_active=True)}
        new_values = {}
        for data in variants:
            if {k.casefold() for k in data['selections']} != set(existing):
                raise RowError('attributes', 'Use the same options as the existing product.')
            for name, value in data['selections'].items():
                if value.casefold() not in existing[name.casefold()][1]:
                    if not named:
                        raise RowError('attributes', 'Use the existing option values for the referenced product.')
                    new_values.setdefault(name.casefold(), {}).setdefault(value.casefold(), value)
        if any(len(values) + len(existing[name][1]) > 100 for name, values in new_values.items()):
            raise RowError('attributes', 'An option can have up to 100 values.')
        if combinations & existing_combinations:
            raise RowError('attributes', 'A variant with this combination already exists.')
        return {'product': product, 'attributes': existing, 'variants': variants,
                'stocks': stocks, 'confirm_product': named, 'new_values': new_values}
    require(member, 'catalog.create')
    if parent_sku:
        check_sku(business_id, parent_sku)
    parent = {'name': values['name'], 'sku': parent_sku, 'description': parent_values.get('description', ''), 'product_type': 'variant'}
    serializer = validate(ProductSerializer(data=parent, context={'business_id': business_id}))
    definitions = [{'name': k, 'values': sorted(v.values())} for k, v in attributes.items()]
    return {**product_setup(member, parent_values, selected.get('category')), 'serializer': serializer,
            'definitions': definitions, 'variants': variants, 'stocks': stocks}


def apply(kind, prepared, member, command_id):
    actor, business_id = member.user, member.business_id

    def audit(instance, entity_type, subject, fields=None, changes=None, action='created'):
        record(business_id=business_id, actor=actor, entity_type=entity_type, entity_id=instance.pk,
               subject=subject, action=action, reference_id=command_id,
               product_id=instance.pk if entity_type == 'product' else getattr(instance, 'product_id', None),
               location_id=instance.pk if entity_type == 'location' else None,
               changes=changes or {'after': snapshot(instance, fields)})

    def save_product():
        category = prepared.get('category')
        supplier = prepared.get('supplier')
        if prepared.get('new_category'):
            category = prepared['new_category'].save(business_id=business_id)
            audit(category, 'category', category.name, fields=['name', 'parent_id', 'is_active'])
        if prepared.get('new_supplier'):
            supplier = Contact.objects.create(business_id=business_id, created_by=actor,
                                              name=prepared['new_supplier'], is_supplier=True)
            ensure_party_accounts(supplier)
            audit(supplier, 'supplier', supplier.name, fields=['name', 'is_supplier'])
        return prepared['serializer'].save(category=category, supplier=supplier)

    def post_opening(product, variant, stock):
        if not stock:
            return
        batch = None
        if variant.tracking_mode != Product.SIMPLE:
            batch = StockBatch.objects.create(product=product, variant=variant, lot_code=stock['lot_code'],
                                              expires_on=stock.get('expires_on'))
            audit(batch, 'batch', batch.lot_code, fields=['variant_id', 'lot_code', 'expires_on'])
        receive(product, stock['location'], stock['quantity'], stock['unit_cost'], actor, command_id,
                batch=batch, variant=variant)

    if kind in ('products', 'categories', 'packaging') and 'variants' not in prepared:
        extra = {}
        if kind == 'categories':
            extra['business_id'] = business_id
        if kind == 'packaging':
            extra = {'variant': prepared['variant'], 'product': prepared['variant'].product}
        instance = save_product() if kind == 'products' else prepared['serializer'].save(**extra)
        if kind == 'products':
            assert_barcode_available(business_id, instance.barcode, product_id=instance.pk)
            post_opening(instance, instance.variants.get(is_default=True), prepared.get('stock'))
        if kind == 'packaging':
            assert_barcode_available(business_id, instance.barcode, unit_id=instance.pk)
        audit(instance, {'products': 'product', 'categories': 'category', 'packaging': 'package'}[kind], instance.name,
              fields=[f.attname for f in instance._meta.fields if f.name not in ('business', 'created_at', 'updated_at')])
        return [str(instance.pk)]
    if 'variants' in prepared:
        product = prepared.get('product')
        if product is None:
            product = save_product()
            attributes = make_attributes(product, prepared['definitions'])
            audit(product, 'product', product.name, fields=['name', 'sku', 'product_type', 'description', 'category_id', 'supplier_id'])
            for attribute, choices in attributes.values():
                audit(attribute, 'attribute', attribute.name, changes={'values': [v.value for v in choices.values()]})
            assert_barcode_available(business_id, product.barcode, product_id=product.pk)
        else:
            attributes = prepared['attributes']
            for name, additions in prepared['new_values'].items():
                attribute, choices = attributes[name]
                for key, text in additions.items():
                    choice = ProductAttributeValue.objects.create(attribute=attribute, value=text)
                    choices[key] = choice
                    record(business_id=business_id, actor=actor, entity_type='attribute_value', entity_id=choice.pk,
                           subject=choice.value, product_id=product.pk, action='created', reference_id=command_id,
                           changes={'attribute': attribute.name})
        identifiers = []
        for data, stock in zip(prepared['variants'], prepared['stocks']):
            variant = make_variant(product, data, attributes)
            assert_barcode_available(business_id, variant.barcode, variant_id=variant.pk)
            audit(variant, 'variant', variant.label, fields=['sku', 'barcode', 'base_unit', 'purchase_price', 'retail_price', 'wholesale_price', 'minimum_stock', 'tracking_mode', 'combination_key'])
            post_opening(product, variant, stock)
            identifiers.append(str(variant.pk))
        before = product.retail_price
        prices = list(product.variants.filter(is_active=True, retail_price__isnull=False).values_list('retail_price', flat=True))
        product.retail_price = min(prices) if prices else None
        if product.retail_price != before:
            product.save(update_fields=['retail_price', 'updated_at'])
            audit(product, 'product', product.name, changes={'retail_price': {'before': str(before) if before is not None else None, 'after': str(product.retail_price) if product.retail_price is not None else None}}, action='updated')
        return identifiers
    if kind == 'locations':
        location = StockLocation.objects.create(business_id=business_id, **prepared['fields'])
        if location.type == StockLocation.SHOP:
            setup_business(member.business)
            setup_shop_cash(location, opening=Decimal('0'), actor=actor, command_id=command_id)
        audit(location, 'location', location.name, fields=['name', 'type', 'address', 'is_active'])
        return [str(location.pk)]
    role = prepared['role']
    if prepared['action'] == 'role':
        contact = prepared['contact']
        setattr(contact, f'is_{role}', True)
        contact.save(update_fields=[f'is_{role}', 'updated_at'])
        ensure_party_accounts(contact)
        audit(contact, role, contact.name, changes={f'is_{role}': {'before': False, 'after': True}}, action='updated')
    else:
        contact = Contact.objects.create(business_id=business_id, created_by=actor, **{f'is_{role}': True}, **prepared['fields'])
        ensure_party_accounts(contact)
        audit(contact, role, contact.name, fields=['name', 'phone', 'address', 'district', 'area', 'notes', 'payment_terms', 'customer_type', 'is_customer', 'is_supplier'])
    return [str(contact.pk)]


def issues_for(exc, rows):
    if isinstance(exc, RowError):
        messages = [(exc.field, str(exc))]
    elif isinstance(exc, (ValidationError, SerializerError)):
        detail = getattr(exc, 'detail', None) or getattr(exc, 'message_dict', None) or str(exc)
        def flatten(value, field='row'):
            if isinstance(value, dict):
                return [message for key, child in value.items() for message in flatten(child, str(key) if field == 'row' else f'{field}.{key}')]
            if isinstance(value, (list, tuple)):
                return [message for child in value for message in flatten(child, field)]
            return [(field, str(value))]
        messages = flatten(detail)
    else:
        messages = [('row', str(exc))]
    choices = {'choices': exc.choices} if isinstance(exc, RowError) and exc.choices else {}
    return [{'row': row['number'], 'field': field, 'message': message, **choices}
            for row in rows for field, message in messages]
