import csv
import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from io import BytesIO, StringIO
from unittest import skipUnless
from unittest.mock import patch
from zipfile import ZipFile, ZIP_DEFLATED

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import close_old_connections, connection
from django.test import TestCase, TransactionTestCase
from openpyxl import Workbook, load_workbook

from accounts.models import AuthSession, Business, BusinessMember, TeamRole, User
from accounting.models import Contact, JournalEntry, MoneyAccount
from audit.models import AuditEvent
from products.models import Category, Product, ProductUnit, ProductVariant
from stockkeeper.models import StockLocation, StockMovement

from .files import SAMPLE_PREFIX, parse_file, render_file
from .models import ImportSession
from .schema import SPECS
from .services import create_session, process_batch


class ImportTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(phone='01712345678', password='ImportTest#823')
        self.business = Business.objects.create(name='Import shop')
        self.member = BusinessMember.objects.create(business=self.business, user=self.owner, role='owner')
        self.token = AuthSession.issue(self.owner)
        self.headers = {'HTTP_AUTHORIZATION': f'Bearer {self.token}'}
        self.root = f'/api/v1/businesses/{self.business.pk}/imports/'
        self.audit_baseline = AuditEvent.objects.count()

    def upload(self, kind, headers, rows, command=None, filename='records.csv', **auth):
        content = StringIO(newline='')
        writer = csv.writer(content)
        writer.writerow(headers)
        writer.writerows(rows)
        return self.client.post(self.root, {'kind': kind, 'file': SimpleUploadedFile(filename, content.getvalue().encode('utf-8-sig'), content_type='text/csv')},
                                HTTP_X_COMMAND_ID=str(command or uuid.uuid4()), **(auth or self.headers))

    def process(self, session_id, approvals=None):
        return self.client.post(self.root + f'{session_id}/process/', data=json.dumps({'approved_contacts': approvals or []}), content_type='application/json', **self.headers)

    def test_preview_partial_success_retry_and_audit(self):
        command = uuid.uuid4()
        headers, rows = ['name', 'sku', 'purchase_price', 'barcode'], [['চাল', 'RICE', '80.15', '00123456'], ['Bad', 'BAD', '-1', ''], ['Duplicate', 'RICE', '10', '']]
        response = self.upload('products', headers, rows, command)
        self.assertEqual(response.status_code, 201, response.content)
        preview = response.json()
        self.assertEqual(preview['totals']['ready'], 1)
        self.assertEqual(preview['totals']['rejected'], 2)
        self.assertNotIn('ErrorDetail', json.dumps(preview))
        self.assertFalse(Product.objects.exists())
        self.assertEqual(AuditEvent.objects.count(), self.audit_baseline)
        duplicate = self.upload('products', headers, rows, command)
        self.assertEqual(duplicate.json()['id'], preview['id'])
        self.assertEqual(self.upload('products', headers, [['Different', 'OTHER', '', '']], command).status_code, 400)
        posted = self.process(preview['id'])
        self.assertEqual(posted.status_code, 200, posted.content)
        self.assertEqual(posted.json()['status'], 'completed')
        product = Product.objects.get()
        self.assertEqual(product.name, 'চাল')
        self.assertEqual(str(product.purchase_price), '80.15')
        self.assertEqual(product.barcode, '00123456')
        self.assertEqual(product.variants.get().sku, product.sku)
        self.assertEqual(AuditEvent.objects.filter(entity_type='product').count(), 1)
        self.process(preview['id'])
        self.assertEqual(Product.objects.count(), 1)
        self.assertEqual(AuditEvent.objects.count(), self.audit_baseline + 1)
        errors = self.client.get(self.root + f"{preview['id']}/errors/?format=csv", **self.headers)
        values = list(csv.reader(StringIO(errors.content.decode('utf-8-sig'))))
        self.assertEqual(len(values), 3)
        self.assertEqual(values[0][-2:], ['source_row', 'error'])
        self.assertFalse(StockMovement.objects.exists())

    def test_each_template_csv_and_excel_round_trip(self):
        for kind, spec in SPECS.items():
            fields = [field for field in spec['fields'] if not field.get('legacy')]
            headings = [field['label' if spec.get('friendly') else 'key'] for field in fields]
            for output in ('xlsx', 'csv'):
                with self.subTest(kind=kind, output=output):
                    template = self.client.get(self.root + f'templates/{kind}/?format={output}', **self.headers)
                    self.assertEqual(template.status_code, 200)
                    with self.assertRaisesMessage(ValueError, 'Add your own records below the sample row'):
                        parse_file(SimpleUploadedFile(f'template.{output}', template.content), kind)
                    if output == 'xlsx':
                        book = load_workbook(BytesIO(template.content))
                        self.assertEqual(book.sheetnames, ['Data', 'Instructions', 'Examples'])
                        data_sheet = book['Data']
                        self.assertEqual(data_sheet.cell(2, 1).number_format, '@')
                        self.assertEqual([cell.value for cell in data_sheet[1]], headings)
                        self.assertFalse(any(column.hidden for column in data_sheet.column_dimensions.values()))
                        self.assertTrue(data_sheet.cell(2, 1).value.startswith(SAMPLE_PREFIX))
                        for index, field in enumerate(fields, 1):
                            data_sheet.cell(3, index, field['example'])
                        stream = BytesIO()
                        book.save(stream)
                        file = SimpleUploadedFile('template.xlsx', stream.getvalue())
                    else:
                        text = template.content.decode('utf-8-sig')
                        downloaded = list(csv.reader(StringIO(text)))
                        self.assertEqual(len(downloaded), 2)
                        self.assertEqual(downloaded[0], headings)
                        self.assertTrue(downloaded[1][0].startswith(SAMPLE_PREFIX))
                        stream = StringIO(text, newline='')
                        stream.seek(0, 2)
                        csv.writer(stream).writerow([field['example'] for field in fields])
                        file = SimpleUploadedFile('template.csv', stream.getvalue().encode('utf-8-sig'))
                    headers, rows, _ = parse_file(file, kind)
                    self.assertEqual(len(rows), 1)
                    self.assertEqual(rows[0]['number'], 3)
                    self.assertEqual(headers, [field['key'] for field in fields])
                    if 'phone' in headers:
                        self.assertEqual(rows[0]['values']['phone'], '01712345678')

    def test_sample_rows_do_not_consume_the_import_row_limit(self):
        headers = ['Category name', 'Under category']
        for output in ('csv', 'xlsx'):
            with self.subTest(output=output):
                data = render_file(headers, [[f'Category {i}', ''] for i in range(1000)], output,
                                   sample=['Do not create this category', ''])
                _, rows, _ = parse_file(SimpleUploadedFile(f'categories.{output}', data), 'categories')
                self.assertEqual(len(rows), 1000)
                self.assertEqual(rows[0], {'number': 3, 'values': {'name': 'Category 0', 'parent_name': ''}})
                self.assertEqual(rows[-1]['number'], 1002)

    def test_categories_parent_order_and_failed_dependency(self):
        response = self.upload('categories', ['name', 'parent_path'], [['Child', 'Food'], ['Food', ''], ['Bad/Name', ''], ['Child', 'Bad/Name']])
        result = self.process(response.json()['id'])
        self.assertEqual(result.json()['totals']['created'], 2, result.content)
        self.assertEqual(Category.objects.get(name='Child').parent.name, 'Food')
        self.assertEqual(AuditEvent.objects.filter(entity_type='category').count(), 2)

    def resolve(self, session_id, item, field, value):
        return self.client.post(self.root + f'{session_id}/resolve/',
                                data=json.dumps({'position': item['position'], 'field': field, 'value': value}),
                                content_type='application/json', **self.headers)

    def test_owner_can_choose_a_category_by_name(self):
        other = Category.objects.create(business=self.business, name='Electronics')
        Category.objects.create(business=self.business, name='Accessories', parent=other)
        root = Category.objects.create(business=self.business, name='Accessories')
        preview = self.upload('categories', ['Category name', 'Under category'],
                              [['Travel cases', 'Accessories'], ['Kids cases', 'Travel cases']]).json()
        item = preview['items'][0]
        choices = item['issues'][0]['choices']
        self.assertEqual([c['label'] for c in choices], ['Accessories', 'Electronics / Accessories'])
        self.assertEqual(self.resolve(preview['id'], item, 'parent_name', 'invalid').status_code, 400)
        resolved = self.resolve(preview['id'], item, 'parent_name', choices[0]['value'])
        self.assertEqual(resolved.json()['totals']['ready'], 2, resolved.content)
        self.assertEqual(self.process(preview['id']).json()['totals']['created'], 2)
        self.assertEqual(Category.objects.get(name='Travel cases').parent_id, root.pk)

    def test_combined_products_opening_stock_and_supplier_are_atomic_and_retryable(self):
        location = StockLocation.objects.get(business=self.business, is_default=True)
        headers = ['Product name', 'Category', 'Color', 'Selling price', 'Buying price', 'Opening stock', 'Supplier']
        rows = [['Phone case', 'Cases', 'Black', '350', '200.25', '2', 'Rahman'],
                ['Phone case', '', 'Blue', '360', '201.50', '3', ''],
                ['Charger', 'Cases', '', '750', '550', '4', 'rahman'],
                ['Bad stock', 'Orphan category', '', '750', '', '4', 'Orphan supplier']]
        response = self.upload('products', headers, rows)
        self.assertEqual(response.status_code, 201, response.content)
        preview = response.json()
        self.assertEqual(preview['totals']['ready'], 3)
        self.assertEqual(preview['totals']['rejected'], 1)
        self.assertIn('Rahman', preview['additions']['new_supplier'])
        self.assertEqual(preview['additions']['new_category'], ['Cases'])
        self.assertFalse(Product.objects.exists())
        self.assertFalse(Contact.objects.exists())
        self.assertFalse(StockMovement.objects.exists())
        result = self.process(preview['id'])
        self.assertEqual(result.json()['totals']['created'], 3, result.content)
        self.process(preview['id'])
        supplier = Contact.objects.get(is_supplier=True)
        self.assertEqual(Product.objects.filter(supplier=supplier).count(), 2)
        phone_case = Product.objects.get(name='Phone case')
        self.assertEqual(phone_case.variants.count(), 2)
        self.assertEqual(phone_case.variants.exclude(sku='').count(), 2)
        self.assertEqual(StockMovement.objects.filter(location=location, type='opening').count(), 3)
        self.assertEqual(StockMovement.objects.get(variant__label__icontains='Black').inventory_cost, Decimal('400.50'))
        self.assertEqual(AuditEvent.objects.filter(entity_type='supplier').count(), 1)
        self.assertFalse(Contact.objects.filter(name='Orphan supplier').exists())
        self.assertFalse(Category.objects.filter(name='Orphan category').exists())

    def test_packaging_name_requires_a_choice_when_variants_share_the_name(self):
        variants = self.upload('products', ['Product name', 'Color'], [['Case', 'Black'], ['Case', 'Blue']]).json()
        self.assertEqual(self.process(variants['id']).json()['totals']['created'], 2)
        preview = self.upload('packaging', ['Product name', 'Package name', 'Base units per package'],
                              [['Case', 'Box', '4']]).json()
        item = preview['items'][0]
        black = next(c for c in item['issues'][0]['choices'] if 'Black' in c['label'])
        self.assertEqual(self.resolve(preview['id'], item, 'product_name', black['value']).json()['totals']['ready'], 1)
        self.assertEqual(self.process(preview['id']).json()['totals']['created'], 1)
        self.assertEqual(str(ProductUnit.objects.get().variant_id), black['value'])

    def test_products_screen_accepts_old_variant_template(self):
        result = self.upload('products', ['product_sku', 'name', 'sku', 'attribute.Color'],
                             [['PARENT', 'Shirt', 'SHIRT-RED', 'Red']])
        self.assertEqual(result.status_code, 201, result.content)
        self.assertEqual(result.json()['kind'], 'variants')
        self.assertEqual(self.process(result.json()['id']).json()['totals']['created'], 1)

    def test_product_and_package_templates_accept_custom_attribute_names(self):
        headers = ['Product name', 'Attribute 1', 'Value 1', 'Attribute 2', 'Value 2']
        uploaded = self.upload('products', headers, [
            ['USB drive', 'Storage', '64 GB', 'Connector', 'USB-C'],
            ['USB drive', 'connector', 'USB-C', 'storage', '128 GB'],
            ['Adapter', 'Plug', '', '', ''],
            ['Cable', 'Length', '1 m', 'length', '2 m'],
            ['Charger', '', '', '', ''],
        ])
        self.assertEqual(uploaded.status_code, 201, uploaded.content)
        preview = uploaded.json()
        self.assertEqual(preview['totals']['ready'], 3)
        self.assertEqual(preview['totals']['rejected'], 2)
        self.assertEqual({item['issues'][0]['field'] for item in preview['items'] if item['issues']},
                         {'attribute_value_1', 'attribute_2'})
        self.assertEqual(self.process(preview['id']).json()['totals']['created'], 3)
        drive = Product.objects.get(name='USB drive')
        self.assertEqual(set(drive.attributes.values_list('name', flat=True)), {'Storage', 'Connector'})
        self.assertEqual(drive.variants.count(), 2)
        self.assertEqual(Product.objects.get(name='Charger').product_type, 'simple')

        preview = self.upload('packaging', headers + ['Package name', 'Base units per package'],
                              [['USB drive', 'Storage', '128 GB', 'Connector', 'USB-C', 'Box', '10']]).json()
        self.assertEqual(preview['totals']['ready'], 1)
        self.assertEqual(self.process(preview['id']).json()['totals']['created'], 1)
        self.assertTrue(ProductUnit.objects.get().variant.selections.filter(value__value='128 GB').exists())

    def test_product_import_accepts_more_than_eight_attributes_and_64_columns(self):
        headers = ['Product name']
        row = ['Industrial part']
        for number in range(1, 41):
            headers.extend([f'Attribute {number}', f'Value {number}'])
            row.extend([f'Specification {number}', f'Option {number}'])
        preview = self.upload('products', headers, [row])
        self.assertEqual(preview.status_code, 201, preview.content)
        self.assertEqual(preview.json()['totals']['ready'], 1)
        posted = self.process(preview.json()['id'])
        self.assertEqual(posted.json()['totals']['created'], 1, posted.content)
        variant = ProductVariant.objects.get(is_default=False)
        self.assertEqual(variant.selections.count(), 40)
        self.assertEqual(len(variant.combination_key), 64)
        self.assertLessEqual(len(variant.label), 180)
        for output in ('xlsx', 'csv'):
            template = self.client.get(self.root + f'templates/products/?format={output}&attribute_count=40', **self.headers)
            self.assertEqual(template.status_code, 200)
            if output == 'xlsx':
                book = load_workbook(BytesIO(template.content))
                columns = [cell.value for cell in book['Data'][1]]
                book.close()
            else:
                columns = next(csv.reader(StringIO(template.content.decode('utf-8-sig'))))
            self.assertIn('Attribute 40', columns)
            self.assertIn('Value 40', columns)

    def test_existing_product_needs_confirmation_for_new_color(self):
        headers = ['Product name', 'Color']
        original = self.upload('products', headers, [['Case', 'Black']]).json()
        self.process(original['id'])
        proposed = self.upload('products', headers, [['Case', 'Blue']]).json()
        self.assertEqual(proposed['totals']['confirmation'], 1)
        self.assertEqual(self.process(proposed['id']).json()['totals']['rejected'], 1)
        product = Product.objects.get(name='Case')
        self.assertEqual(product.variants.count(), 1)
        self.assertFalse(product.attributes.get().values.filter(value='Blue').exists())
        proposed = self.upload('products', headers, [['Case', 'Blue']]).json()
        approval = proposed['items'][0]['review']['product']['id']
        self.assertEqual(self.process(proposed['id'], [approval]).json()['totals']['created'], 1)
        self.process(proposed['id'], [approval])
        self.assertEqual(product.variants.count(), 2)
        self.assertEqual(product.attributes.get().values.filter(value='Blue').count(), 1)

    def test_opening_stock_failure_rolls_back_product_category_and_new_supplier(self):
        response = self.upload('products', ['Product name', 'Category', 'Supplier', 'Opening stock', 'Buying price'],
                               [['Phone case', 'Cases', 'Vendor', '2', '20']]).json()
        self.assertEqual(response['totals']['ready'], 1)
        with patch('imports.domain.receive', side_effect=ValueError('Cannot post stock')):
            posted = self.process(response['id'])
        self.assertEqual(posted.json()['totals']['rejected'], 1, posted.content)
        self.assertFalse(Product.objects.exists())
        self.assertFalse(Contact.objects.exists())
        self.assertFalse(Category.objects.exists())
        self.assertEqual(AuditEvent.objects.count(), self.audit_baseline)

    def test_corrected_error_file_can_be_uploaded_with_error_columns(self):
        response = self.upload('categories', ['Category name', 'Under category', 'source_row', 'error'],
                               [['Cases', '', '3', 'Original correction note']])
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(self.process(response.json()['id']).json()['totals']['created'], 1)

    def test_category_product_packaging_and_locations(self):
        category = Category.objects.create(business=self.business, name='Food')
        product = self.upload('products', ['name', 'sku', 'category_path'], [['Rice', 'RICE', 'Food']])
        self.process(product.json()['id'])
        self.assertEqual(Product.objects.get().category_id, category.pk)
        packages = self.upload('packaging', ['sku', 'name', 'factor', 'selling_price'], [['RICE', 'Carton', '12.500', '800.15'], ['RICE', 'Invalid', '0', '']])
        self.assertEqual(self.process(packages.json()['id']).json()['totals']['created'], 1)
        package = ProductUnit.objects.get()
        self.assertEqual(str(package.factor), '12.500')
        self.assertEqual(AuditEvent.objects.filter(entity_type='package').count(), 1)
        locations = self.upload('locations', ['name', 'type', 'address'], [['Second shop', 'shop', 'Dhaka'], ['Godown', 'warehouse', ''], ['No address', 'shop', '']])
        result = self.process(locations.json()['id'])
        self.assertEqual(result.json()['totals']['created'], 2, result.content)
        self.assertTrue(MoneyAccount.objects.filter(shop__name='Second shop').exists())
        self.assertFalse(MoneyAccount.objects.filter(shop__name='Godown').exists())
        self.assertFalse(JournalEntry.objects.filter(source_type='shop_opening').exists())

    def test_variant_family_atomicity_and_existing_parent(self):
        headers = ['product_sku', 'name', 'sku', 'base_unit', 'retail_price', 'attribute.Color', 'attribute.Size']
        rows = [['SHIRT', 'Shirt', 'RED-M', 'Piece', '100', 'Red', 'M'], ['SHIRT', 'Shirt', 'BLUE-M', 'Piece', '90', 'Blue', 'M']]
        result = self.upload('variants', headers, rows)
        self.assertEqual(result.json()['totals']['ready'], 2, result.content)
        posted = self.process(result.json()['id'])
        self.assertEqual(posted.json()['totals']['created'], 2, posted.content)
        parent = Product.objects.get(sku='SHIRT')
        self.assertEqual(parent.product_type, 'variant')
        self.assertEqual(parent.variants.count(), 2)
        self.assertEqual(parent.retail_price, 90)
        self.assertEqual(AuditEvent.objects.filter(entity_type='variant').count(), 2)
        self.assertEqual(AuditEvent.objects.filter(entity_type='attribute').count(), 2)
        # New combination from existing values; no new attributes or parent changes.
        more = self.upload('variants', headers, [['SHIRT', 'Ignored parent name', 'RED-L', 'Piece', '95', 'Red', 'L']])
        self.assertEqual(more.json()['totals']['rejected'], 1)
        duplicate = self.upload('variants', headers, [rows[0]])
        self.assertEqual(duplicate.json()['totals']['rejected'], 1)
        invalid = self.upload('variants', headers, [['BAD', 'Bad', 'BAD1', 'Piece', '5', 'Red', 'M'], ['BAD', 'Bad', 'BAD2', 'Piece', '-1', 'Blue', 'M']])
        self.assertEqual(invalid.json()['totals']['rejected'], 2)
        self.process(invalid.json()['id'])
        self.assertFalse(Product.objects.filter(sku='BAD').exists())

    def test_shared_contact_requires_explicit_approval_and_preserves_profile(self):
        supplier = Contact.objects.create(business=self.business, name='Existing', phone='01755555555', is_supplier=True, address='Original address')
        preview = self.upload('customers', ['name', 'phone', 'address'], [['Uploaded name', '+8801755555555', 'New address']]).json()
        self.assertEqual(preview['totals']['confirmation'], 1)
        self.assertEqual(preview['items'][0]['contact']['name'], 'Existing')
        denied = self.process(preview['id'])
        self.assertEqual(denied.json()['totals']['rejected'], 1)
        supplier.refresh_from_db()
        self.assertFalse(supplier.is_customer)
        approved = self.upload('customers', ['name', 'phone'], [['Uploaded name', '8801755555555']]).json()
        result = self.process(approved['id'], [str(supplier.pk)])
        self.assertEqual(result.json()['totals']['role_added'], 1, result.content)
        supplier.refresh_from_db()
        self.assertTrue(supplier.is_customer)
        self.assertEqual(supplier.name, 'Existing')
        self.assertEqual(supplier.phone, '01755555555')
        self.assertEqual(supplier.address, 'Original address')
        self.assertIsNotNone(supplier.receivable_account_id)
        self.assertIsNotNone(supplier.payable_account_id)
        self.process(approved['id'], [str(supplier.pk)])
        self.assertEqual(AuditEvent.objects.filter(entity_type='customer').count(), 1)
        self.assertEqual(self.process(approved['id'], []).status_code, 400)

    def test_contacts_normalization_duplicates_and_ambiguous_match(self):
        preview = self.upload('customers', ['name', 'phone', 'customer_type'], [['রহিম', '01711111111', 'wholesale'], ['Invalid', '12', ''], ['Duplicate', '+8801711111111', '']]).json()
        self.assertEqual(preview['totals']['ready'], 1)
        self.assertEqual(self.process(preview['id']).json()['totals']['created'], 1)
        contact = Contact.objects.get()
        self.assertEqual(contact.phone, '+8801711111111')
        self.assertEqual(contact.customer_type, 'wholesale')
        Contact.objects.create(business=self.business, name='Supplier A', phone='01722222222', is_supplier=True)
        Contact.objects.create(business=self.business, name='Supplier B', phone='+8801722222222', is_supplier=True)
        ambiguous = self.upload('customers', ['name', 'phone'], [['Customer', '01722222222']]).json()
        self.assertEqual(ambiguous['totals']['rejected'], 1)
        self.assertIsNone(ambiguous['items'][0]['contact'])

    def test_processing_revalidates_stale_preview_and_rolls_back_family(self):
        preview = self.upload('products', ['name', 'sku'], [['New', 'DUP'], ['Good', 'GOOD']]).json()
        Product.objects.create(business=self.business, name='Concurrent', sku='DUP')
        posted = self.process(preview['id']).json()
        self.assertEqual(posted['totals']['created'], 1)
        self.assertEqual(posted['totals']['rejected'], 1)
        self.assertEqual(Product.objects.count(), 2)
        self.assertEqual(AuditEvent.objects.count(), self.audit_baseline + 1)

    def test_unexpected_failure_rolls_back_domain_write_and_leaves_item_resumable(self):
        preview = self.upload('products', ['name', 'sku'], [['Rice', 'RICE']]).json()
        session = ImportSession.objects.get(pk=preview['id'])
        with patch('imports.domain.record', side_effect=RuntimeError('Database unavailable')):
            with self.assertRaisesRegex(RuntimeError, 'unavailable'):
                process_batch(session, self.member, [])
        self.assertFalse(Product.objects.filter(sku='RICE').exists())
        self.assertEqual(session.items.get().status, 'ready')
        result = self.process(preview['id'])
        self.assertEqual(result.json()['totals']['created'], 1, result.content)
        self.assertEqual(AuditEvent.objects.filter(entity_type='product').count(), 1)

    def test_existing_variant_parent_accepts_only_new_combinations_of_allowed_values(self):
        headers = ['product_sku', 'name', 'sku', 'attribute.Color', 'attribute.Size']
        initial = self.upload('variants', headers, [['SHIRT', 'Shirt', 'RED-M', 'Red', 'M'], ['SHIRT', 'Shirt', 'BLUE-L', 'Blue', 'L'], ['SHIRT', 'Shirt', 'RED-XL', 'red', 'XL']]).json()
        self.process(initial['id'])
        more = self.upload('variants', headers, [['SHIRT', 'Ignored profile', 'RED-L', 'Red', 'L']]).json()
        self.assertEqual(more['totals']['ready'], 1, more)
        posted = self.process(more['id'])
        self.assertEqual(posted.json()['totals']['created'], 1, posted.content)
        product = Product.objects.get(sku='SHIRT')
        self.assertEqual(product.name, 'Shirt')
        self.assertEqual(product.variants.count(), 4)
        self.assertEqual(AuditEvent.objects.filter(entity_type='attribute').count(), 2)

    def test_changed_contact_and_revoked_permissions_cannot_use_stale_approval(self):
        supplier = Contact.objects.create(business=self.business, name='Original', phone='01755555555', is_supplier=True)
        preview = self.upload('customers', ['name', 'phone'], [['Customer', '01755555555']]).json()
        supplier.name = 'Changed'
        supplier.save(update_fields=['name'])
        result = self.process(preview['id'], [str(supplier.pk)])
        self.assertEqual(result.json()['totals']['rejected'], 1, result.content)
        supplier.refresh_from_db()
        self.assertFalse(supplier.is_customer)
        staff = User.objects.create_user(phone='01812345678', password='StaffTest#892')
        role = TeamRole.objects.create(business=self.business, name='Writer', permissions=['catalog.create'])
        member = BusinessMember.objects.create(business=self.business, user=staff, role='employee', team_role=role)
        rows = [{'number': 2, 'values': {'name': 'Rice', 'sku': 'RICE'}}]
        session = create_session(member, 'products', 'products.csv', ['name', 'sku'], rows, b'Rice,RICE', uuid.uuid4())
        role.permissions = []
        role.save(update_fields=['permissions'])
        member.refresh_from_db()
        with self.assertRaisesRegex(ValueError, 'role'):
            process_batch(session, member, [])
        self.assertFalse(Product.objects.filter(sku='RICE').exists())

    def test_multiple_batches_resume_and_pagination(self):
        preview = self.upload('products', ['name', 'sku'], [[f'Item {i}', f'SKU-{i}'] for i in range(55)]).json()
        first = self.process(preview['id']).json()
        self.assertEqual(first['status'], 'importing')
        self.assertEqual(first['totals']['created'], 50)
        self.assertEqual(Product.objects.count(), 50)
        self.assertEqual(self.client.get(self.root + f"{preview['id']}/?page=2", **self.headers).json()['page'], 2)
        second = self.process(preview['id']).json()
        self.assertEqual(second['status'], 'completed')
        self.assertEqual(Product.objects.count(), 55)
        self.assertEqual(AuditEvent.objects.count(), self.audit_baseline + 55)

    def test_permissions_business_isolation_private_sessions_and_protected_costs(self):
        preview = self.upload('products', ['name', 'sku'], [['Rice', 'RICE']]).json()
        other = Business.objects.create(name='Other')
        self.assertEqual(self.client.get(f'/api/v1/businesses/{other.pk}/imports/', **self.headers).status_code, 404)
        user = User.objects.create_user(phone='01812345678', password='StaffTest#892')
        role = TeamRole.objects.create(business=self.business, name='Catalog writer', permissions=['catalog.create'])
        BusinessMember.objects.create(business=self.business, user=user, role='employee', team_role=role)
        staff_headers = {'HTTP_AUTHORIZATION': f'Bearer {AuthSession.issue(user)}'}
        types = self.client.get(self.root + 'types/', **staff_headers).json()['types']
        self.assertEqual([t['kind'] for t in types], ['products'])
        self.assertNotIn('purchase_price', [f['key'] for f in types[0]['fields']])
        self.assertEqual(self.client.get(self.root + f"{preview['id']}/", **staff_headers).status_code, 404)
        denied = self.upload('products', ['name', 'sku', 'purchase_price'], [['Cost', 'COST', '10']], **staff_headers)
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(ImportSession.objects.count(), 1)
        self.assertEqual(self.upload('locations', ['name', 'type'], [['Denied', 'warehouse']], **staff_headers).status_code, 403)

    def test_malformed_files_limits_and_formula_exports(self):
        self.assertEqual(self.upload('products', ['name', 'sku'], [['=1+1', 'FORMULA']]).status_code, 400)
        safe_csv = render_file(['name', 'phone'], [['Customer', '+8801711111111']], 'csv')
        _, rows, _ = parse_file(SimpleUploadedFile('corrected.csv', safe_csv), 'customers')
        self.assertEqual(rows[0]['values']['phone'], '+8801711111111')
        self.assertEqual(self.upload('products', ['name', 'sku'], [['Item', f'S{i}'] for i in range(1001)]).status_code, 400)
        self.assertEqual(self.upload('products', ['name', 'wrong'], [['Item', 'S']]).status_code, 400)
        self.assertEqual(self.upload('products', ['name', 'name', 'sku'], [['Item', 'Item', 'S']]).status_code, 400)
        book = Workbook()
        book.active.title = 'Data'
        book.active.append(['name', 'sku'])
        book.active.append(['=1+1', 'FORMULA'])
        stream = BytesIO()
        book.save(stream)
        with self.assertRaisesRegex(ValueError, 'formulas'):
            parse_file(SimpleUploadedFile('formula.xlsx', stream.getvalue()), 'products')
        for file in [SimpleUploadedFile('bad.xlsx', b'not zip'), SimpleUploadedFile('large.csv', b'a' * (5 * 1024 * 1024 + 1)), SimpleUploadedFile('empty.csv', b'')]:
            with self.assertRaises(ValueError):
                parse_file(file, 'products')
        stream = BytesIO()
        with ZipFile(stream, 'w', compression=ZIP_DEFLATED) as archive:
            archive.writestr('large.xml', b'a' * (26 * 1024 * 1024))
        with self.assertRaisesRegex(ValueError, 'safe size'):
            parse_file(SimpleUploadedFile('bomb.xlsx', stream.getvalue()), 'products')
        for output in ('csv', 'xlsx'):
            data = render_file(['value'], [['=HYPERLINK("bad")'], ['+cmd'], ['@SUM(1)']], output)
            if output == 'csv':
                values = list(csv.reader(StringIO(data.decode('utf-8-sig'))))
                self.assertTrue(all(row[0].startswith("'") for row in values[1:]))
            else:
                sheet = load_workbook(BytesIO(data)).active
                self.assertTrue(all(sheet.cell(i, 1).data_type != 'f' for i in range(2, 5)))


@skipUnless(connection.vendor == 'postgresql', 'PostgreSQL locking is required')
class ConcurrentImportTests(TransactionTestCase):
    def test_concurrent_batch_retry_has_one_record_and_audit(self):
        owner = User.objects.create_user(phone='01712345678', password='ConcurrentTest#823')
        business = Business.objects.create(name='Concurrent import')
        member = BusinessMember.objects.create(business=business, user=owner, role='owner')
        rows = [{'number': 2, 'values': {'name': 'Rice', 'sku': 'RICE'}}]
        session = create_session(member, 'products', 'records.csv', ['name', 'sku'], rows, b'Rice,RICE', uuid.uuid4())

        def worker(_):
            close_old_connections()
            try:
                local_member = BusinessMember.objects.select_related('user', 'business').get(pk=member.pk)
                process_batch(ImportSession.objects.get(pk=session.pk), local_member, [])
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(worker, range(2)))
        self.assertEqual(Product.objects.count(), 1)
        self.assertEqual(AuditEvent.objects.filter(entity_type='product').count(), 1)
