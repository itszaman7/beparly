"""Read-only preparation and transactional application of master-data imports."""
import re
from decimal import Decimal

from django.core.exceptions import ValidationError
from rest_framework.exceptions import ValidationError as SerializerError

from accounts.team_policy import allows
from accounting.models import Contact, normalize_customer_phone
from accounting.services import ensure_party_accounts, setup_business, setup_shop_cash
from audit.services import record, snapshot
from products.barcodes import assert_barcode_available
from products.models import Category, Product, ProductVariant, ProductUnit
from products.serializers import CategorySerializer, ProductSerializer, ProductUnitSerializer, ProductVariantSerializer
from products.variants import make_attributes, make_variant
from stockkeeper.models import StockLocation
from stockkeeper.views import parse_location_data

from .schema import SPECS


class RowError(ValueError):
    def __init__(self, field, message):
        self.field = field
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
        category = category_for(business_id, values.get('category_path', ''))
        if category:
            data['category'] = category.pk
    data.setdefault('base_unit', 'Piece')
    if values.get('sku'):
        check_sku(business_id, values['sku'])
    if values.get('barcode'):
        assert_barcode_available(business_id, values['barcode'])
    return data


def prepare(kind, rows, member, virtual_categories=()):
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
    if kind == 'products':
        return {'serializer': validate(ProductSerializer(data=product_values(business_id, values), context={'business_id': business_id}))}
    if kind == 'categories':
        if '/' in values['name']:
            raise RowError('name', 'Use a category name without /. Use parent_path for nesting.')
        parent_path = path_key(values.get('parent_path', ''))
        categories = category_map(business_id)
        parent = categories.get(parent_path)
        if parent_path and (not parent or not parent.is_active) and parent_path not in virtual_categories:
            raise RowError('parent_path', 'Parent category not found or failed validation.')
        full_path = '/'.join(filter(None, [parent_path, values['name'].casefold()]))
        if full_path in categories:
            raise RowError('name', 'This category path already exists.')
        serializer = validate(CategorySerializer(data={'name': values['name'], **({'parent': parent.pk} if parent else {})}, context={'business_id': business_id}))
        return {'serializer': serializer, 'path': full_path}
    if kind == 'packaging':
        variant = ProductVariant.objects.filter(business_id=business_id, sku=values['sku'], is_active=True, product__is_active=True).select_related('product').first()
        if not variant:
            raise RowError('sku', 'Active product / variant SKU not found. Import products first.')
        if ProductUnit.objects.filter(variant=variant, name__iexact=values['name']).exists():
            raise RowError('name', 'This packaging unit already exists for this SKU.')
        assert_barcode_available(business_id, values.get('barcode', ''))
        data = {k: v for k, v in values.items() if k != 'sku' and v != ''}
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
        parent_sku = values['product_sku']
        product = Product.objects.filter(business_id=business_id, sku=parent_sku).first()
        if product and (product.product_type != 'variant' or not product.is_active):
            raise RowError('product_sku', 'Parent SKU must refer to an active variant product.')
        attributes = {}
        variants, combinations, seen_skus, seen_codes = [], set(), set(), set()
        parent_fields = ('name', 'category_path', 'description')
        for row in rows:
            value = row['values']
            if any(value.get(k, '') != values.get(k, '') for k in parent_fields):
                raise RowError('product_sku', 'Repeat identical parent name, category and description for every variant.')
            selections = {k[10:]: v for k, v in value.items() if k.startswith('attribute.')}
            if not selections or any(not v or len(v) > 100 for v in selections.values()):
                raise RowError('attributes', 'Each variant needs a value of up to 100 characters for every attribute.')
            combination = tuple(sorted((k.casefold(), v.casefold()) for k, v in selections.items()))
            if combination in combinations:
                raise RowError('attributes', 'Duplicate variant combination in this product group.')
            combinations.add(combination)
            if value['sku'] == parent_sku or value['sku'] in seen_skus:
                raise RowError('sku', 'Variant SKUs must be unique and different from the parent SKU.')
            seen_skus.add(value['sku'])
            code = value.get('barcode', '').casefold()
            if code and code in seen_codes:
                raise RowError('barcode', 'Duplicate barcode in this product group.')
            seen_codes.add(code)
            data = product_values(business_id, value, variant=True)
            validate(ProductVariantSerializer(data=data))
            data['selections'] = selections
            variants.append(data)
            for name, choice in selections.items():
                attributes.setdefault(name, {}).setdefault(choice.casefold(), choice)
        if any(len(choices) > 100 for choices in attributes.values()):
            raise RowError('attributes', 'An attribute can have up to 100 values.')
        if product:
            # Metadata on existing parents remains unchanged.
            existing = {a.name.casefold(): (a, {v.value.casefold(): v for v in a.values.all()}) for a in product.attributes.prefetch_related('values')}
            existing_combinations = {tuple(sorted((s.attribute.name.casefold(), s.value.value.casefold()) for s in variant.selections.select_related('attribute', 'value'))) for variant in product.variants.filter(is_active=True)}
            for data in variants:
                if {k.casefold() for k in data['selections']} != set(existing) or any(v.casefold() not in existing[k.casefold()][1] for k, v in data['selections'].items()):
                    raise RowError('attributes', 'Existing products require their existing attribute names and allowed values.')
            if combinations & existing_combinations:
                raise RowError('attributes', 'A variant combination already exists.')
            return {'product': product, 'attributes': existing, 'variants': variants}
        require(member, 'catalog.create')
        check_sku(business_id, parent_sku)
        parent = {'name': values['name'], 'sku': parent_sku, 'description': values.get('description', ''), 'product_type': 'variant'}
        category = category_for(business_id, values.get('category_path', ''))
        if category:
            parent['category'] = category.pk
        serializer = validate(ProductSerializer(data=parent, context={'business_id': business_id}))
        return {'serializer': serializer, 'definitions': [{'name': k, 'values': sorted(v.values())} for k, v in attributes.items()], 'variants': variants}
    raise ValueError('Unsupported import type.')


def apply(kind, prepared, member, command_id):
    actor, business_id = member.user, member.business_id

    def audit(instance, entity_type, subject, fields=None, changes=None, action='created'):
        record(business_id=business_id, actor=actor, entity_type=entity_type, entity_id=instance.pk,
               subject=subject, action=action, reference_id=command_id,
               product_id=instance.pk if entity_type == 'product' else getattr(instance, 'product_id', None),
               location_id=instance.pk if entity_type == 'location' else None,
               changes=changes or {'after': snapshot(instance, fields)})

    if kind in ('products', 'categories', 'packaging'):
        extra = {}
        if kind == 'categories':
            extra['business_id'] = business_id
        if kind == 'packaging':
            extra = {'variant': prepared['variant'], 'product': prepared['variant'].product}
        instance = prepared['serializer'].save(**extra)
        if kind == 'products':
            assert_barcode_available(business_id, instance.barcode, product_id=instance.pk)
        if kind == 'packaging':
            assert_barcode_available(business_id, instance.barcode, unit_id=instance.pk)
        audit(instance, {'products': 'product', 'categories': 'category', 'packaging': 'package'}[kind], instance.name,
              fields=[f.attname for f in instance._meta.fields if f.name not in ('business', 'created_at', 'updated_at')])
        return [str(instance.pk)]
    if kind == 'variants':
        product = prepared.get('product')
        if product is None:
            product = prepared['serializer'].save()
            attributes = make_attributes(product, prepared['definitions'])
            audit(product, 'product', product.name, fields=['name', 'sku', 'product_type', 'description', 'category_id'])
            for attribute, choices in attributes.values():
                audit(attribute, 'attribute', attribute.name, changes={'values': [v.value for v in choices.values()]})
            assert_barcode_available(business_id, product.barcode, product_id=product.pk)
        else:
            attributes = prepared['attributes']
        identifiers = []
        for data in prepared['variants']:
            variant = make_variant(product, data, attributes)
            assert_barcode_available(business_id, variant.barcode, variant_id=variant.pk)
            audit(variant, 'variant', variant.label, fields=['sku', 'barcode', 'base_unit', 'purchase_price', 'retail_price', 'wholesale_price', 'minimum_stock', 'tracking_mode', 'combination_key'])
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
    return [{'row': row['number'], 'field': field, 'message': message} for row in rows for field, message in messages]
