"""The public template contract, shared by templates, parsing and the wizard."""
MAX_ROWS = 1000
MAX_BYTES = 5 * 1024 * 1024


def field(key, label, required=False, example='', help='', permission=None):
    return dict(key=key, label=label, required=required, example=example, help=help, permission=permission)


PRICES = [
    field('purchase_price', 'Buying price', example='80.00', permission='catalog.cost'),
    field('retail_price', 'Retail price', example='100.00', permission='catalog.prices'),
    field('wholesale_price', 'Wholesale price', example='90.00', permission='catalog.prices'),
]
PRODUCT = [field('name', 'Product name', True, 'চাল'), field('sku', 'SKU', True, 'RICE-01'),
           field('barcode', 'Barcode', example='001234567890'),
           field('category_path', 'Category path', example='', help='Existing category path, separated by /.'),
           field('description', 'Description'), field('base_unit', 'Base unit', example='Piece'),
           *PRICES, field('minimum_stock', 'Low-stock threshold', example='0'),
           field('tracking_mode', 'Tracking', example='simple', help='simple, batch or expiry')]
CONTACT = [field('name', 'Name', True, 'Rahman Traders'), field('phone', 'Phone', example='01712345678'),
           field('address', 'Address'), field('district', 'District'), field('area', 'Area'),
           field('notes', 'Notes')]
SPECS = {
    'products': dict(label='Products', description='Simple products and their default prices.',
                     permission='catalog.create', prerequisites='Import categories first if you use them.', fields=PRODUCT),
    'variants': dict(label='Variant products', description='One row per size, color or other variant.',
                    permission='catalog.variants', prerequisites='Import categories first. Repeat parent details for each variant.',
                    fields=[field('product_sku', 'Parent SKU', True, 'SHIRT'),
                            field('name', 'Product name', True, 'Shirt'),
                            field('category_path', 'Category path'), field('description', 'Description'),
                            field('sku', 'Variant SKU', True, 'SHIRT-RED-M'), field('label', 'Variant label'),
                            *PRODUCT[2:3], *PRODUCT[5:],
                            field('attribute.Color', 'Color', True, 'Red', help='Rename/add attribute.<name> columns; up to 8 attributes.'),
                            field('attribute.Size', 'Size', True, 'M')]),
    'packaging': dict(label='Packaging units', description='Cartons, packs and validated unit conversions.',
                     permission='catalog.packaging', prerequisites='Import products and variants first.', fields=[
                         field('sku', 'Product / variant SKU', True, 'RICE-01'), field('name', 'Package name', True, 'Carton'),
                         field('factor', 'Base units per package', True, '12'),
                         field('selling_price', 'Selling price', example='1100.00', permission='catalog.prices'),
                         field('barcode', 'Barcode')]),
    'categories': dict(label='Categories', description='Categories and nested subcategories.',
                      permission='catalog.categories', prerequisites='Parents can be in the same file.', fields=[
                          field('name', 'Category name', True, 'Rice'), field('parent_path', 'Parent category path')]),
    'customers': dict(label='Customers', description='Regular and wholesale customers.',
                     permission='contacts.customer_create', prerequisites='A valid Bangladeshi mobile number is required.',
                     fields=[{**f, 'required': True} if f['key'] == 'phone' else f for f in CONTACT] + [
                         field('customer_type', 'Customer type', example='regular', help='regular or wholesale')]),
    'suppliers': dict(label='Suppliers', description='Supplier details and payment terms.',
                     permission='contacts.supplier_create', prerequisites='Phone numbers help identify shared contacts.',
                     fields=CONTACT + [field('payment_terms', 'Payment terms')]),
    'locations': dict(label='Shops / warehouses', description='Stock locations and shop billing addresses.',
                     permission='stock.locations', prerequisites='A billing address is required for shops. Opening cash stays zero.',
                     fields=[field('name', 'Location name', True, 'Uttara Shop'),
                             field('type', 'Type', True, 'shop', help='shop or warehouse'),
                             field('address', 'Address', example='Uttara, Dhaka')]),
}
