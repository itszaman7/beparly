from django.db.models import Q, Sum
from rest_framework.views import APIView

from accounts.team_policy import allows, uses_legacy_access
from accounting.models import Contact
from .models import Category, Product
from .serializers import ProductSerializer
from .views import access, catalog_response, error
from stockkeeper.models import StockBalance


class BulkEditorView(APIView):
    authentication_classes = []
    permission_classes = []

    def get(self, request, business_id):
        member, problem = access(request, business_id)
        if problem:
            return problem
        grants = {key: uses_legacy_access(member) or allows(member, permission) for key, permission in {
            'products': 'catalog.edit', 'variants': 'catalog.variants', 'prices': 'catalog.prices',
            'costs': 'catalog.cost', 'archive': 'catalog.archive', 'suppliers': 'contacts.supplier_view',
        }.items()}
        if not grants['products'] and not grants['variants']:
            return error('forbidden', 'Your role cannot use the bulk editor.', 403)
        try:
            page = int(request.query_params.get('page', 1))
        except (TypeError, ValueError):
            return error('invalid_input', 'Choose a valid page.')
        if not 1 <= page <= 100000:
            return error('invalid_input', 'Choose a valid page.')
        query = Product.objects.filter(business_id=business_id)
        search = request.query_params.get('search', '').strip()[:100]
        if search:
            query = query.filter(Q(name__icontains=search) | Q(sku__icontains=search) |
                                 Q(variants__sku__icontains=search) | Q(variants__label__icontains=search)).distinct()
        products = list(query.order_by('name', 'pk').prefetch_related(
            'variants__selections__attribute', 'variants__selections__value')[(page - 1) * 20:page * 20 + 21])
        stock = {str(row['variant_id']): str(row['quantity']) for row in StockBalance.objects.filter(
            business_id=business_id, product_id__in=[product.pk for product in products[:20]])
            .values('variant_id').annotate(quantity=Sum('quantity'))}
        result = []
        for product in products[:20]:
            data = ProductSerializer(product).data
            data['stock_quantity'] = ''
            if not grants['suppliers']:
                data.pop('supplier_id', None)
            variants = []
            for variant in product.variants.all():
                if variant.is_default:
                    data['stock_quantity'] = stock.get(str(variant.pk), '0')
                    continue
                values = {field: getattr(variant, field) for field in (
                    'label', 'sku', 'barcode', 'base_unit', 'minimum_stock', 'tracking_mode', 'is_active',
                    'purchase_price', 'retail_price', 'wholesale_price')}
                for field, value in values.items():
                    if field.endswith('price') or field == 'minimum_stock':
                        values[field] = str(value) if value is not None else None
                values.update(id=str(variant.pk), updated_at=variant.updated_at.isoformat(),
                              stock_quantity=stock.get(str(variant.pk), '0'),
                              selections={selection.attribute.name: selection.value.value for selection in variant.selections.all()})
                variants.append(values)
            data['variants'] = sorted(variants, key=lambda variant: (variant['label'], variant['id']))
            result.append(data)
        suppliers = list(Contact.objects.filter(business_id=business_id, is_supplier=True, is_active=True)
                         .order_by('name', 'pk').values('id', 'name')) if grants['suppliers'] else []
        return catalog_response(request, business_id, {
            'products': result, 'page': page, 'next_page': page + 1 if len(products) > 20 else None,
            'permissions': grants, 'categories': list(Category.objects.filter(business_id=business_id, is_active=True)
                                                     .order_by('name', 'pk').values('id', 'name', 'parent_id')),
            'suppliers': [{'id': str(supplier['id']), 'name': supplier['name']} for supplier in suppliers],
        })
