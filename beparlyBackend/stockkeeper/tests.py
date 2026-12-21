import json
from importlib import import_module
from types import SimpleNamespace

from django.apps import apps
from django.db import connection
from django.test import TestCase

from accounts.models import Business, BusinessMember, User
from accounting.models import MoneyAccount, MoneyTransaction
from accounting.services import balance, money_operation, setup_business

from .models import StockLocation
from .models import StockBalance, StockMovement
from .services import StockError, receive, post_transfer, post_waste
from products.models import Product, StockBatch
from django.test import TransactionTestCase
from django.db import close_old_connections, transaction
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from datetime import timedelta
from django.utils import timezone
import uuid
from unittest import skipUnless


class LocationApiTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(phone='01712345678', password='OwnerPass#83')
        self.employee = User.objects.create_user(phone='01812345678', password='StaffPass#83')
        self.outsider = User.objects.create_user(phone='01912345678', password='OtherPass#83')
        self.business = Business.objects.create(name='Rahman Traders')
        self.other_business = Business.objects.create(name='Other Shop')
        BusinessMember.objects.create(user=self.owner, business=self.business, role=BusinessMember.OWNER)
        self.staff_member = BusinessMember.objects.create(
            user=self.employee, business=self.business, role=BusinessMember.EMPLOYEE
        )
        BusinessMember.objects.create(user=self.outsider, business=self.other_business, role=BusinessMember.OWNER)
        self.owner_token = self.login('01712345678', 'OwnerPass#83')
        self.staff_token = self.login('01812345678', 'StaffPass#83')
        self.outsider_token = self.login('01912345678', 'OtherPass#83')
        self.list_path = f'/api/v1/businesses/{self.business.id}/locations/'
        self.default = StockLocation.objects.get(business=self.business, is_default=True)

    def login(self, phone, password):
        response = self.client.post('/api/v1/auth/login/',
                                    data=json.dumps({'phone': phone, 'password': password}),
                                    content_type='application/json')
        self.assertEqual(response.status_code, 200)
        return response.json()['token']

    def request(self, method, path, token=None, data=None, command=None):
        headers = {'HTTP_AUTHORIZATION': f'Bearer {token}'} if token else {}
        if command:
            headers['HTTP_X_COMMAND_ID'] = str(command)
        payload = {'data': json.dumps(data), 'content_type': 'application/json'} if data is not None else {}
        return getattr(self.client, method)(path, **payload, **headers)

    def test_new_default_shop_inherits_business_address(self):
        business = Business.objects.create(name='Addressed Shop', address='42 Bazaar Road, Dhaka')
        location = StockLocation.objects.get(business=business, is_default=True)
        self.assertEqual(location.address, business.address)

    def test_shop_cash_opens_once_and_closes_after_transfer(self):
        data = {'name': 'Counter Two', 'type': 'shop', 'address': 'Market Road', 'opening_cash': '1500.25'}
        command = uuid.uuid4()
        result = self.request('post', self.list_path, self.owner_token, data, command)
        self.assertEqual(result.status_code, 201, result.content)
        shop_id = result.json()['location']['id']
        retry = self.request('post', self.list_path, self.owner_token, data, command)
        self.assertEqual(retry.json()['location']['id'], shop_id)
        mismatch = self.request('post', self.list_path, self.owner_token, {**data, 'opening_cash': '5'}, command)
        self.assertEqual(mismatch.status_code, 400)
        account = MoneyAccount.objects.get(shop_id=shop_id)
        self.assertEqual(account.kind, 'cash')
        self.assertEqual(balance(account.ledger_account), Decimal('1500.25'))
        self.assertEqual(MoneyTransaction.objects.filter(account=account, kind='opening_balance').count(), 1)
        self.assertEqual(MoneyAccount.objects.get(business=self.business, is_default=True).shop_id, self.default.pk)

        detail = f'{self.list_path}{shop_id}/'
        denied = self.request('patch', detail, self.owner_token, {'is_active': False})
        self.assertEqual(denied.status_code, 409)
        self.assertEqual(denied.json()['error']['code'], 'shop_cash_balance')
        self.assertTrue(StockLocation.objects.get(pk=shop_id).is_active)
        account.refresh_from_db()
        self.assertTrue(account.is_active)
        destination = MoneyAccount.objects.get(shop=self.default)
        money_operation(self.business, self.owner, uuid.uuid4(), 'transfer', '1500.25', account, destination=destination)
        self.assertEqual(self.request('patch', detail, self.owner_token, {'is_active': False}).status_code, 200)
        account.refresh_from_db()
        self.assertFalse(account.is_active)
        self.assertFalse(account.ledger_account.is_active)
        self.assertEqual(balance(account.ledger_account), 0)

        accounts = f'/api/v1/businesses/{self.business.pk}/money/accounts/'
        self.assertNotIn(str(account.pk), [row['id'] for row in self.request(
            'get', accounts + '?purpose=transfer', self.owner_token).json()['accounts']])
        history = self.request('get', accounts + f'{account.pk}/ledger/', self.owner_token).json()
        self.assertFalse(history['account']['is_active'])
        self.assertEqual(len(history['transactions']), 2)
        with self.assertRaisesMessage(ValueError, 'Choose an active money account.'):
            money_operation(self.business, self.owner, uuid.uuid4(), 'owner_contribution', '10', account)
        self.assertEqual(self.request('patch', detail, self.owner_token, {
            'is_active': True, 'name': 'Counter East',
        }).status_code, 200)
        account.refresh_from_db()
        self.assertTrue(account.is_active)
        self.assertTrue(account.ledger_account.is_active)
        self.assertEqual(account.name, 'Cash · Counter East')
        self.assertEqual(MoneyTransaction.objects.filter(account=account, kind='opening_balance').count(), 1)

    def test_warehouse_has_no_cash_and_location_access_cannot_post_opening_money(self):
        warehouse = {'name': 'Godown', 'type': 'warehouse', 'address': ''}
        rejected = self.request('post', self.list_path, self.owner_token, {**warehouse, 'opening_cash': '50'})
        self.assertEqual(rejected.status_code, 400)
        created = self.request('post', self.list_path, self.owner_token, warehouse)
        self.assertEqual(created.status_code, 201)
        self.assertFalse(MoneyAccount.objects.filter(shop_id=created.json()['location']['id']).exists())
        shop = {'name': 'Staff Counter', 'type': 'shop', 'address': 'Market Road', 'opening_cash': '50'}
        self.assertEqual(self.request('post', self.list_path, self.outsider_token, shop).status_code, 404)
        self.assertEqual(self.request('post', self.list_path, self.staff_token, shop).status_code, 403)
        self.assertFalse(StockLocation.objects.filter(business=self.business, name=shop['name']).exists())

    def test_cash_backfill_keeps_legacy_money_with_original_shop(self):
        setup_business(self.business)
        legacy = MoneyAccount.objects.get(business=self.business, is_default=True)
        opening = money_operation(self.business, self.owner, uuid.uuid4(), 'opening_balance', '105.30',
                                  legacy, allow_opening=True)
        MoneyAccount.objects.filter(pk=legacy.pk).update(shop=None)
        StockLocation.objects.filter(pk=self.default.pk).update(is_default=False)
        second = StockLocation.objects.create(business=self.business, name='New Default', is_default=True)
        inactive = StockLocation.objects.create(business=self.business, name='Old Store', is_active=False)
        warehouse = StockLocation.objects.create(business=self.business, name='Warehouse', type=StockLocation.WAREHOUSE)

        migration = import_module('accounting.migrations.0014_shop_cash_accounts')
        for _ in range(2):
            migration.add_shop_accounts(apps, SimpleNamespace(connection=connection))
        legacy.refresh_from_db()
        self.assertEqual(legacy.shop_id, self.default.pk)
        self.assertEqual(opening.account_id, legacy.pk)
        self.assertEqual(balance(legacy.ledger_account), Decimal('105.30'))
        self.assertEqual(balance(MoneyAccount.objects.get(shop=second).ledger_account), 0)
        self.assertFalse(MoneyAccount.objects.get(shop=inactive).is_active)
        self.assertFalse(MoneyAccount.objects.filter(shop=warehouse).exists())

    def test_transfer_list_is_atomic_authorized_and_retry_safe(self):
        target = StockLocation.objects.create(business=self.business, name='Store')
        lines = []
        for name in ['Tea', 'Coffee']:
            product = Product.objects.create(business=self.business, name=name, sku=name, base_unit='Piece')
            receive(product, self.default, Decimal('3'), Decimal('2'), self.owner, uuid.uuid4())
            lines.append({'product_id': str(product.pk), 'quantity': '2'})
        command = str(uuid.uuid4())

        def post(token):
            return self.client.post(f'/api/v1/businesses/{self.business.pk}/stock/transfers/',
                data=json.dumps({'location_id': self.default.pk, 'destination_id': target.pk, 'lines': lines}),
                content_type='application/json', HTTP_AUTHORIZATION=f'Bearer {token}', HTTP_X_COMMAND_ID=command)

        self.assertEqual(post(self.outsider_token).status_code, 404)
        lines[1]['quantity'] = '4'
        self.assertEqual(post(self.owner_token).status_code, 409)
        self.assertFalse(StockBalance.objects.filter(location=target).exists())
        lines[1]['quantity'] = '1'
        response = post(self.owner_token)
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(post(self.owner_token).json(), response.json())
        self.assertEqual(StockMovement.objects.filter(type='transfer').count(), 4)
        self.assertCountEqual(StockBalance.objects.filter(location=target).values_list('quantity', flat=True), [2, 1])
        self.assertCountEqual(StockBalance.objects.filter(location=self.default).values_list('quantity', flat=True), [1, 2])

    def test_default_location_for_each_business_and_list_isolation(self):
        self.assertEqual(StockLocation.objects.filter(business=self.business, is_default=True).count(), 1)
        self.assertEqual(StockLocation.objects.filter(business=self.other_business, is_default=True).count(), 1)
        self.assertEqual(self.default.name, 'Main Shop')
        self.assertTrue(self.default.is_active)
        response = self.request('get', self.list_path, self.owner_token)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item['id'] for item in response.json()['locations']], [self.default.id])
        self.assertTrue(response.json()['can_manage_locations'])
        self.assertEqual(self.request('get', self.list_path, self.outsider_token).status_code, 404)
        self.assertEqual(self.request('get', self.list_path).status_code, 401)

    def test_location_overview_uses_variant_stock_and_cost_layers(self):
        product = Product.objects.create(business=self.business, name='Soap', sku='SOAP-1',
                                         base_unit='Piece', retail_price=Decimal('5.00'),
                                         purchase_price=Decimal('2.00'), minimum_stock=Decimal('4'))
        receive(product, self.default, Decimal('3'), Decimal('2'), self.owner, uuid.uuid4())
        path = f'{self.list_path}{self.default.id}/overview/'
        response = self.request('get', path, self.owner_token)
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(Decimal(payload['summary']['inventory_value']), Decimal('6'))
        self.assertEqual({key: payload['summary'][key] for key in ('sku_count', 'low_stock_count', 'expiring_soon_count')},
                         {'sku_count': 1, 'low_stock_count': 1, 'expiring_soon_count': 0})
        row = payload['inventory'][0]
        self.assertEqual(row['available_quantity'], '3.000')
        self.assertEqual(Decimal(row['stock_value']), Decimal('15'))
        self.assertEqual(Decimal(row['purchase_cost']), Decimal('6'))
        self.assertIsNone(row['returning_quantity'])
        self.assertIsNone(row['shortage_quantity'])
        self.assertEqual(self.request('get', path, self.outsider_token).status_code, 404)

    def test_location_movements_fetch_ten_more_without_duplicates(self):
        product = Product.objects.create(business=self.business, name='Soap', sku='SOAP-2', base_unit='Piece')
        for _ in range(12):
            receive(product, self.default, Decimal('1'), Decimal('2'), self.owner, uuid.uuid4())
        path = f'{self.list_path}{self.default.id}/movements/'
        first = self.request('get', path + '?page=1', self.owner_token).json()
        second = self.request('get', path + '?page=2', self.owner_token).json()
        self.assertEqual((len(first['movements']), first['next_page']), (10, 2))
        self.assertEqual((len(second['movements']), second['next_page']), (2, None))
        self.assertEqual(len({item['id'] for item in first['movements'] + second['movements']}), 12)
        self.assertEqual(self.request('get', path + '?page=0', self.owner_token).status_code, 400)

    def test_location_overview_excludes_expired_stock_from_available_quantity(self):
        product = Product.objects.create(business=self.business, name='Milk', sku='MILK-1',
                                         retail_price=Decimal('10.00'), tracking_mode='expiry')
        variant = product.variants.get(is_default=True)
        expired = StockBatch.objects.create(product=product, variant=variant, lot_code='OLD',
                                            expires_on=timezone.localdate() - timedelta(days=1))
        soon = StockBatch.objects.create(product=product, variant=variant, lot_code='SOON',
                                         expires_on=timezone.localdate() + timedelta(days=2))
        receive(product, self.default, Decimal('2'), Decimal('3'), self.owner, uuid.uuid4(), batch=expired)
        receive(product, self.default, Decimal('3'), Decimal('3'), self.owner, uuid.uuid4(), batch=soon)
        payload = self.request('get', f'{self.list_path}{self.default.id}/overview/', self.owner_token).json()
        self.assertEqual(payload['summary']['expiring_soon_count'], 1)
        self.assertEqual(payload['inventory'][0]['physical_quantity'], '5.000')
        self.assertEqual(payload['inventory'][0]['available_quantity'], '3.000')
        self.assertEqual(Decimal(payload['inventory'][0]['stock_value']), Decimal('30'))

    def test_backfill_creates_default_for_existing_business(self):
        StockLocation.objects.filter(business=self.business, is_default=True).delete()
        self.assertFalse(StockLocation.objects.filter(business=self.business).exists())
        migration = import_module('stockkeeper.migrations.0002_backfill_default_locations')
        migration.create_defaults(apps, SimpleNamespace(connection=connection))
        migration.create_defaults(apps, SimpleNamespace(connection=connection))
        self.assertEqual(StockLocation.objects.filter(business=self.business, is_default=True).count(), 1)

    def test_permission_migration_grants_existing_employees(self):
        self.staff_member.can_manage_locations = False
        self.staff_member.can_post_stock = False
        self.staff_member.save(update_fields=['can_manage_locations', 'can_post_stock'])
        migration = import_module('accounts.migrations.0004_stock_permissions')
        migration.grant_existing_employees(apps, SimpleNamespace(connection=connection))
        self.staff_member.refresh_from_db()
        self.assertTrue(self.staff_member.can_manage_locations)
        self.assertTrue(self.staff_member.can_post_stock)

    def test_owner_create_edit_and_deactivate_without_deleting_history(self):
        create = self.request('post', self.list_path, self.owner_token, {
            'name': 'Mirpur Godown', 'type': 'warehouse', 'address': 'Mirpur, Dhaka',
        })
        self.assertEqual(create.status_code, 201, create.content)
        location_id = create.json()['location']['id']
        path = f'{self.list_path}{location_id}/'
        edit = self.request('patch', path, self.owner_token, {'name': 'North Godown', 'address': ''})
        self.assertEqual(edit.status_code, 200, edit.content)
        self.assertEqual(edit.json()['location']['name'], 'North Godown')
        deactivate = self.request('patch', path, self.owner_token, {'is_active': False})
        self.assertEqual(deactivate.status_code, 200, deactivate.content)
        self.assertFalse(deactivate.json()['location']['is_active'])
        self.assertEqual(self.request('delete', path, self.owner_token).status_code, 405)
        self.assertEqual(self.request('get', path, self.owner_token).json()['location']['is_active'], False)
        self.assertEqual(self.request('patch', path, self.owner_token, {'is_active': True}).status_code, 200)

    def test_default_cannot_be_deactivated_and_duplicate_names_rejected(self):
        default_path = f'{self.list_path}{self.default.id}/'
        self.assertEqual(self.request('patch', default_path, self.owner_token, {'is_active': False}).status_code, 409)
        self.assertEqual(self.request('post', self.list_path, self.owner_token,
                                      {'name': 'main shop', 'type': 'shop', 'address': 'Main Shop, Dhaka'}).status_code, 409)
        self.assertEqual(self.request('post', self.list_path, self.owner_token,
                                      {'name': 'Address required', 'type': 'shop'}).status_code, 400)
        self.assertEqual(self.request('post', self.list_path, self.owner_token,
                                      {'name': 'New', 'type': 'invalid'}).status_code, 400)
        self.assertEqual(StockLocation.objects.filter(business=self.business).count(), 1)

    def test_location_cannot_close_until_physical_stock_has_been_transferred(self):
        created = self.request('post', self.list_path, self.owner_token, {
            'name': 'Branch Shop', 'type': 'shop', 'address': 'Market Road',
        })
        self.assertEqual(created.status_code, 201, created.content)
        shop = StockLocation.objects.get(pk=created.json()['location']['id'])
        warehouse = StockLocation.objects.create(business=self.business, name='Warehouse', type=StockLocation.WAREHOUSE)
        product = Product.objects.create(business=self.business, name='Soap', sku='CLOSE-SHOP-SOAP')
        receive(product, shop, Decimal('7'), Decimal('4'), self.owner, uuid.uuid4())
        detail = f'{self.list_path}{shop.pk}/'

        blocked = self.request('patch', detail, self.owner_token, {'is_active': False})
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(blocked.json()['error']['code'], 'location_has_stock')
        self.assertTrue(StockLocation.objects.get(pk=shop.pk).is_active)
        self.assertTrue(MoneyAccount.objects.get(shop=shop).is_active)

        transfer = self.request('post', f'/api/v1/businesses/{self.business.pk}/stock/transfers/',
            self.owner_token, {'product_id': str(product.pk), 'location_id': shop.pk,
                               'destination_id': warehouse.pk, 'quantity': '7'}, uuid.uuid4())
        self.assertEqual(transfer.status_code, 201, transfer.content)
        closed = self.request('patch', detail, self.owner_token, {'is_active': False})
        self.assertEqual(closed.status_code, 200, closed.content)
        self.assertFalse(closed.json()['location']['is_active'])
        self.assertFalse(MoneyAccount.objects.get(shop=shop).is_active)
        self.assertEqual(StockBalance.objects.get(location=warehouse, product=product).quantity, 7)
        with self.assertRaisesMessage(StockError, 'Choose an active stock location.'):
            post_transfer(product, warehouse, shop, Decimal('1'), self.owner, uuid.uuid4())
        self.assertEqual(StockBalance.objects.get(location=warehouse, product=product).quantity, 7)

    def test_employee_permission_and_cross_business_detail_access(self):
        self.assertTrue(self.request('get', self.list_path, self.staff_token).json()['can_manage_locations'])
        self.assertTrue(self.staff_member.can_post_stock)
        permission_path = f'/api/v1/businesses/{self.business.id}/employees/{self.employee.id}/permissions/'
        self.assertEqual(self.request('patch', permission_path, self.staff_token,
                                      {'can_manage_locations': True}).status_code, 403)
        self.assertEqual(self.request('patch', permission_path, self.owner_token,
                                      {'can_manage_locations': 'yes'}).status_code, 400)
        granted = self.request('patch', permission_path, self.owner_token, {'can_manage_locations': True})
        self.assertEqual(granted.status_code, 200, granted.content)
        self.assertTrue(granted.json()['employee']['can_manage_locations'])
        self.assertEqual(self.request('post', self.list_path, self.staff_token,
                                      {'name': 'Branch', 'type': 'shop', 'address': 'Branch, Dhaka'}).status_code, 201)
        other_location = StockLocation.objects.get(business=self.other_business, is_default=True)
        self.assertEqual(self.request('get', f'{self.list_path}{other_location.id}/', self.staff_token).status_code, 404)
        self.assertEqual(self.request('patch', permission_path, self.owner_token,
                                      {'can_manage_locations': False}).status_code, 200)
        self.assertEqual(self.request('post', self.list_path, self.staff_token,
                                      {'name': 'Blocked', 'type': 'shop', 'address': 'Dhaka'}).status_code, 403)
        revoked = self.request('patch', permission_path, self.owner_token, {'can_post_stock': False})
        self.assertEqual(revoked.status_code, 200)
        self.assertFalse(revoked.json()['employee']['can_post_stock'])
        self.assertEqual(self.request('patch', permission_path, self.owner_token,
                                      {'can_post_stock': 'no'}).status_code, 400)

    def test_default_switch_is_scoped_and_preserves_one_active_default(self):
        create = self.request('post', self.list_path, self.staff_token, {
            'name': 'Godown', 'type': 'warehouse',
        })
        self.assertEqual(create.status_code, 201)
        target_id = create.json()['location']['id']
        command = f'{self.list_path}{target_id}/set-default/'
        self.assertEqual(self.request('post', command, self.outsider_token).status_code, 404)
        self.assertEqual(self.request('post', command).status_code, 401)
        self.assertEqual(self.request('post', command, self.staff_token).status_code, 200)
        self.assertEqual(self.request('post', command, self.staff_token).status_code, 200)
        self.assertEqual(StockLocation.objects.filter(business=self.business, is_default=True).count(), 1)
        self.assertFalse(StockLocation.objects.get(pk=self.default.pk).is_default)
        self.assertEqual(self.request('patch', f'{self.list_path}{target_id}/', self.owner_token,
                                      {'is_active': False}).status_code, 409)
        self.assertEqual(self.request('post', f'{self.list_path}{self.default.pk}/set-default/',
                                      self.owner_token).status_code, 200)
        self.assertEqual(self.request('patch', f'{self.list_path}{target_id}/', self.owner_token,
                                      {'is_active': False}).status_code, 200)
        self.assertEqual(self.request('post', command, self.owner_token).status_code, 409)
        self.assertEqual(StockLocation.objects.filter(business=self.business, is_default=True,
                                                     is_active=True).count(), 1)

    def test_revoked_employee_cannot_switch_default(self):
        location = StockLocation.objects.create(business=self.business, name='Second', type='shop')
        permission_path = f'/api/v1/businesses/{self.business.id}/employees/{self.employee.id}/permissions/'
        self.assertEqual(self.request('patch', permission_path, self.owner_token,
                                      {'can_manage_locations': False}).status_code, 200)
        response = self.request('post', f'{self.list_path}{location.id}/set-default/', self.staff_token)
        self.assertEqual(response.status_code, 403)
        self.assertTrue(StockLocation.objects.get(pk=self.default.pk).is_default)

    def test_patch_preflight_for_web_preview(self):
        response = self.client.options(
            f'{self.list_path}{self.default.id}/',
            HTTP_ORIGIN='http://localhost:8082',
            HTTP_ACCESS_CONTROL_REQUEST_METHOD='PATCH',
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS='authorization,content-type',
        )
        self.assertEqual(response.status_code, 204)
        self.assertIn('PATCH', response['Access-Control-Allow-Methods'])
        self.assertEqual(response['Access-Control-Allow-Origin'], 'http://localhost:8082')


class ConcurrentStockTests(TransactionTestCase):
    @skipUnless(connection.vendor == 'postgresql', 'SQLite has no row-level select_for_update locking.')
    def test_two_deductions_cannot_oversell_one_balance(self):
        user = User.objects.create_user(phone='01722222222', password='ExamplePass#83')
        business = Business.objects.create(name='Concurrent Shop')
        location = StockLocation.objects.get(business=business, is_default=True)
        product = Product.objects.create(business=business, name='Item', sku='I-1')
        with transaction.atomic():
            receive(product, location, Decimal('5'), Decimal('12'), user, uuid.uuid4())

        def deduct(_):
            close_old_connections()
            try:
                return post_waste(product, location, Decimal('5'), user, uuid.uuid4(), 'damaged')
            except StockError:
                return None
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(deduct, range(2)))
        self.assertEqual(sum(value is not None for value in outcomes), 1)
        self.assertEqual(StockBalance.objects.get(product=product, location=location).quantity, Decimal('0'))
        self.assertEqual(StockMovement.objects.filter(product=product, type='waste').count(), 1)
