"""The public template contract, shared by templates, parsing and the wizard."""
import re

MAX_ROWS = 1000
MAX_BYTES = 5 * 1024 * 1024


def field(key, label, required=False, example='', help='', permission=None):
    return dict(key=key, label=label, required=required, example=example, help=help, permission=permission)


PRICES = [
    field('purchase_price', 'Buying price', example='80.00', permission='catalog.cost'),
    field('retail_price', 'Selling price', example='100.00', permission='catalog.prices'),
    field('wholesale_price', 'Wholesale price', example='90.00', permission='catalog.prices'),
]
OPENING = [
    field('opening_quantity', 'Opening stock', help='Quantity already on hand, in base units.'),
    field('opening_unit_cost', 'Opening unit cost', help='Actual cost per unit. Leave blank to use Buying price.', permission='catalog.cost'),
    field('stock_location', 'Stock location', help='Leave blank to use the default location.'),
    field('batch', 'Batch number', help='Required when tracking batches or expiry.'),
    field('expiry_date', 'Expiry date', help='Use YYYY-MM-DD for expiry-tracked stock.'),
]
ATTRIBUTE_PAIRS = tuple((f'attribute_{i}', f'attribute_value_{i}') for i in range(1, 9))


def attribute_pairs(values):
    numbers = sorted({int(match.group(1)) for key in values
                      if (match := re.fullmatch(r'attribute_(?:value_)?([1-9][0-9]*)', key))})
    return [(f'attribute_{number}', f'attribute_value_{number}') for number in numbers]


def attribute_header(header):
    match = re.fullmatch(r'(attribute|value)[ _]([1-9][0-9]*)', header, re.IGNORECASE)
    if match:
        return f"attribute_{'value_' if match.group(1).casefold() == 'value' else ''}{int(match.group(2))}"
    return header
OPTIONS = [
    option
    for i, (name, value) in enumerate(ATTRIBUTE_PAIRS, 1)
    for option in (
        field(name, f'Attribute {i}', help='Optional. Add more Attribute / Value pairs as needed, such as Attribute 9 and Value 9.'),
        field(value, f'Value {i}', help='Enter the value for this attribute, such as 128 GB.'),
    )
] + [{**field(key, label), 'legacy': True} for key, label in [('color', 'Color'), ('size', 'Size')]]
SUPPLIER = field('supplier', 'Supplier', help='Optional. Enter the supplier name. New suppliers are listed in review.', permission='contacts.supplier_view')
PRODUCT = [field('name', 'Product name', True, 'চাল'), field('sku', 'SKU', True, 'RICE-01'),
           field('barcode', 'Barcode', example='001234567890'),
           field('category_path', 'Category path', example='', help='Existing category path, separated by /.'),
           field('description', 'Description'), field('base_unit', 'Base unit', example='Piece'),
           *PRICES, field('minimum_stock', 'Low-stock threshold', example='0'),
           field('tracking_mode', 'Tracking', example='simple', help='simple, batch or expiry')]
PRODUCT_UPLOAD = [
    PRODUCT[0], field('category', 'Category', help='Enter the category name.'),
    PRICES[1], PRICES[0], OPENING[0], SUPPLIER, {**PRODUCT[1], 'required': False, 'example': ''},
    PRODUCT[2],
    PRICES[2], *PRODUCT[4:6], *PRODUCT[9:], *OPENING[1:],
    *OPTIONS,
    {**PRODUCT[3], 'legacy': True},
]
CONTACT = [field('name', 'Name', True, 'Rahman Traders'), field('phone', 'Phone', example='01712345678'),
           field('address', 'Address'), field('district', 'District'), field('area', 'Area'),
           field('notes', 'Notes')]
SPECS = {
    'products': dict(label='Products', description='Regular products and products with variants.',
                     permission='catalog.create', friendly=True,
                     prerequisites='Use one row per product. For variants, repeat the product name and fill in the attribute names and values. Leave SKU blank to generate it.', fields=PRODUCT_UPLOAD),
    'variants': dict(label='Variant products', description='One row per size, color or other variant.',
                    permission='catalog.variants', prerequisites='Import categories first. Repeat parent details for each variant.',
                    fields=[field('product_sku', 'Parent SKU', True, 'SHIRT'),
                            field('name', 'Product name', True, 'Shirt'),
                            field('category_path', 'Category path'), field('description', 'Description'),
                            field('sku', 'Variant SKU', True, 'SHIRT-RED-M'), field('label', 'Variant label'),
                            *PRODUCT[2:3], *PRODUCT[5:],
                            field('attribute.Color', 'Color', True, 'Red', help='Rename/add attribute.<name> columns as needed.'),
                            field('attribute.Size', 'Size', True, 'M'), *OPENING, SUPPLIER]),
    'packaging': dict(label='Packaging units', description='Cartons, packs and validated unit conversions.',
                     permission='catalog.packaging', friendly=True, prerequisites='Enter the name of an existing product. Enter its attributes or choose the variant in review.', fields=[
                         field('product_name', 'Product name', example='Rice'),
                         field('name', 'Package name', True, 'Carton'),
                         field('factor', 'Base units per package', True, '12'),
                         field('selling_price', 'Selling price', example='1100.00', permission='catalog.prices'),
                         field('barcode', 'Barcode'), *OPTIONS, {**field('sku', 'Product / variant SKU'), 'legacy': True}]),
    'categories': dict(label='Categories', description='Categories and nested subcategories.',
                      permission='catalog.categories', friendly=True, prerequisites='For a subcategory, enter its parent’s name under “Under category.” The parent can be in the same file.', fields=[
                          field('name', 'Category name', True, 'Rice'), field('parent_name', 'Under category'),
                          {**field('parent_path', 'Parent category path'), 'legacy': True}]),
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
