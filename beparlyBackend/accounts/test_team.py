from datetime import datetime, timedelta
from unittest.mock import patch
from uuid import uuid4
from importlib import import_module
from types import SimpleNamespace

from django.apps import apps
from django.db import connection
from django.test import TestCase, override_settings
from django.utils import timezone

from .models import AuthSession, Business, BusinessMember, User


class MembershipStatusTests(TestCase):
    def test_employee_shop_assignment_is_scoped_and_audited(self):
        from audit.models import AuditEvent
        from stockkeeper.models import StockLocation
        from .models import TeamRole

        business = Business.objects.create(name='Business')
        other = Business.objects.create(name='Other business')
        shop = StockLocation.objects.create(business=business, name='East Shop')
        warehouse = StockLocation.objects.create(business=business, name='Godown', type='warehouse')
        foreign = StockLocation.objects.get(business=other, is_default=True)
        cashier_role = TeamRole.objects.create(business=business, name='Cashier', permissions=['sales.post'])
        manager_role = TeamRole.objects.create(
            business=business, name='Manager', permissions=['team.assign', 'sales.post'],
        )
        owner = User.objects.create_user('01710000001')
        BusinessMember.objects.create(user=owner, business=business, role=BusinessMember.OWNER)
        manager = User.objects.create_user('01710000002')
        BusinessMember.objects.create(user=manager, business=business, role=BusinessMember.EMPLOYEE, team_role=manager_role)
        cashier = User.objects.create_user('01710000003')
        employee = BusinessMember.objects.create(user=cashier, business=business, role=BusinessMember.EMPLOYEE, team_role=cashier_role)
        base = f'/api/v1/businesses/{business.pk}/'
        owner_token, manager_token, cashier_token = (AuthSession.issue(user) for user in (owner, manager, cashier))

        def assign(token, shop_id, user=cashier):
            return self.client.patch(f'{base}employees/{user.pk}/shop/', {'assigned_shop_id': shop_id},
                                     content_type='application/json', HTTP_AUTHORIZATION=f'Bearer {token}')

        self.assertEqual(assign(cashier_token, shop.pk).status_code, 403)
        self.assertEqual(assign(manager_token, shop.pk, user=manager).status_code, 403)
        self.assertEqual(assign(owner_token, foreign.pk).status_code, 400)
        self.assertEqual(assign(owner_token, warehouse.pk).status_code, 400)
        self.assertEqual(assign(manager_token, shop.pk).status_code, 200)
        self.assertEqual(assign(manager_token, shop.pk).status_code, 200)
        employee.refresh_from_db()
        self.assertEqual(employee.assigned_shop_id, shop.pk)
        self.assertEqual(AuditEvent.objects.filter(business=business, action='shop_assignment_changed').count(), 1)
        locations = self.client.get(f'{base}locations/', HTTP_AUTHORIZATION=f'Bearer {cashier_token}')
        self.assertEqual(locations.json()['assigned_shop_id'], shop.pk)
        blocked = self.client.patch(f'{base}locations/{shop.pk}/', {'is_active': False},
                                    content_type='application/json', HTTP_AUTHORIZATION=f'Bearer {owner_token}')
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(assign(owner_token, None).status_code, 200)
        employee.refresh_from_db()
        self.assertIsNone(employee.assigned_shop_id)

    @override_settings(TEAM_SMS_SENDER='')
    def test_invitation_works_without_sms(self):
        from .models import TeamRole

        owner = User.objects.create_user('01712345678')
        business = Business.objects.create(name='Shop')
        BusinessMember.objects.create(user=owner, business=business, role=BusinessMember.OWNER)
        role = TeamRole.objects.create(business=business, name='Cashier')
        issued_at = timezone.now()
        with patch('accounts.team_verification.timezone.now', return_value=issued_at):
            response = self.client.post(f'/api/v1/businesses/{business.pk}/team/invitations/',
                                        {'phone': '01812345678', 'role_id': role.pk}, content_type='application/json',
                                        HTTP_AUTHORIZATION=f'Bearer {AuthSession.issue(owner)}')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()['delivery'], 'manual')
        self.assertEqual(response['Cache-Control'], 'no-store')
        self.assertEqual(datetime.fromisoformat(response.json()['expires_at']), issued_at + timedelta(hours=24))
        with patch('accounts.team_verification.timezone.now', return_value=issued_at + timedelta(hours=23)):
            result = self.client.post('/api/v1/auth/team-verification/',
                                      {'code': response.json()['code'], 'password': 'UniqueStaffPassword!42'},
                                      content_type='application/json')
        self.assertEqual(result.status_code, 200, result.content)

    def test_backfill_groups_existing_access_without_changing_flags(self):
        from .models import TeamRole

        business = Business.objects.create(name='Shop')
        other = Business.objects.create(name='Other shop')
        user = User.objects.create_user('01812345678')
        second = User.objects.create_user('01912345678')
        original = BusinessMember.objects.create(business=business, user=user, role=BusinessMember.EMPLOYEE)
        matching = BusinessMember.objects.create(business=business, user=second, role=BusinessMember.EMPLOYEE)
        foreign = BusinessMember.objects.create(business=other, user=user, role=BusinessMember.EMPLOYEE)
        role = TeamRole.objects.create(business=other, name='Custom')
        custom = BusinessMember.objects.create(business=other, user=second, role=BusinessMember.EMPLOYEE, team_role=role)
        migration = import_module('accounts.migrations.0016_backfill_legacy_team_roles')
        migration.backfill(apps, SimpleNamespace(connection=connection))
        for member in (original, matching, foreign, custom):
            member.refresh_from_db()
        self.assertEqual(original.team_role_id, matching.team_role_id)
        self.assertNotEqual(original.team_role_id, foreign.team_role_id)
        self.assertTrue(original.team_role.preserves_legacy_access)
        self.assertTrue(original.can_post_stock)
        self.assertFalse(original.can_manage_purchases)
        self.assertEqual(custom.team_role_id, role.pk)

    def test_catalog_role_receives_products_without_cost_fields(self):
        from products.models import Product
        from .models import TeamRole

        business = Business.objects.create(name='Shop')
        staff = User.objects.create_user('01812345678')
        role = TeamRole.objects.create(business=business, name='Product viewer', permissions=['catalog.view'])
        BusinessMember.objects.create(business=business, user=staff, role=BusinessMember.EMPLOYEE, team_role=role)
        product = Product.objects.create(business=business, name='Soap', sku='SOAP1', purchase_price='3.00')
        headers = {'HTTP_AUTHORIZATION': f'Bearer {AuthSession.issue(staff)}'}
        url = f'/api/v1/businesses/{business.pk}/products/{product.pk}/'
        result = self.client.get(url, **headers)
        self.assertEqual(result.status_code, 200)
        self.assertNotIn('purchase_price', result.json()['product'])
        self.assertNotIn('inventory_value', result.json()['stock'])
        self.assertEqual(self.client.patch(url, {'name': 'Updated'}, content_type='application/json',
                                           **headers).status_code, 403)

    @override_settings(TEAM_SMS_SENDER='accounts.sms.send')
    def test_invitation_and_phone_change_require_single_use_phone_verification(self):
        from .models import TeamRole

        owner = User.objects.create_user('01712345678')
        business = Business.objects.create(name='Shop')
        BusinessMember.objects.create(user=owner, business=business, role=BusinessMember.OWNER)
        role = TeamRole.objects.create(business=business, name='Cashier', permissions=['sales.post'])
        owner_headers = {'HTTP_AUTHORIZATION': f'Bearer {AuthSession.issue(owner)}'}
        root = f'/api/v1/businesses/{business.pk}/'
        confirm = '/api/v1/auth/team-verification/'
        password = 'UniqueStaffPassword!42'
        with patch('accounts.sms.send') as sender:
            invited = self.client.post(root + 'team/invitations/', {'phone': '01812345678', 'role_id': role.pk},
                                       content_type='application/json', **owner_headers)
            self.assertEqual(invited.status_code, 201, invited.content)
            code = sender.call_args.args[1].split()[-1]
            self.assertNotIn(code, invited.content.decode())
            self.assertEqual(self.client.post(confirm, {'code': code, 'password': password},
                                              content_type='application/json').status_code, 200)
            self.assertEqual(self.client.post(confirm, {'code': code, 'password': password},
                                              content_type='application/json').status_code, 400)
            employee = User.objects.get(phone='01812345678')
            self.assertEqual(BusinessMember.objects.get(user=employee, business=business).team_role, role)
            staff_headers = {'HTTP_AUTHORIZATION': f'Bearer {AuthSession.issue(employee)}'}
            issued_at = timezone.now()
            with patch('accounts.team_verification.timezone.now', return_value=issued_at):
                change = self.client.post(root + f'employees/{employee.pk}/phone-change/', {'phone': '01912345678'},
                                          content_type='application/json', **owner_headers)
            self.assertEqual(change.status_code, 201, change.content)
            self.assertEqual(datetime.fromisoformat(change.json()['expires_at']), issued_at + timedelta(minutes=30))
            phone_code = sender.call_args.args[1].split()[-1]
            payload = {'code': phone_code, 'password': password}
            self.assertEqual(self.client.post(confirm, payload, content_type='application/json',
                                              **owner_headers).status_code, 403)
            self.assertEqual(self.client.post(confirm, payload, content_type='application/json',
                                              **staff_headers).status_code, 200)
            employee.refresh_from_db()
            self.assertEqual(employee.phone, '01912345678')
            self.assertEqual(self.client.get('/api/v1/auth/me/', **staff_headers).status_code, 401)

    def test_purchase_view_grant_allows_reads_without_draft_writes(self):
        from .models import TeamRole

        staff = User.objects.create_user('01812345678')
        business = Business.objects.create(name='Shop')
        role = TeamRole.objects.create(business=business, name='Purchase viewer', permissions=['purchases.view'])
        BusinessMember.objects.create(business=business, user=staff, role=BusinessMember.EMPLOYEE,
                                      team_role=role, can_manage_purchases=True)
        headers = {'HTTP_AUTHORIZATION': f'Bearer {AuthSession.issue(staff)}'}
        path = f'/api/v1/businesses/{business.pk}/purchases/'
        self.assertEqual(self.client.get(path, **headers).status_code, 200)
        self.assertEqual(self.client.post(path, {}, content_type='application/json', **headers).status_code, 403)
        document = path + 'batch/documents/summary/'
        role.permissions = ['purchases.print']
        role.save(update_fields=['permissions'])
        self.assertEqual(self.client.get(document + '?output=print', **headers).status_code, 403)
        role.permissions.append('purchases.view')
        role.save(update_fields=['permissions'])
        self.assertEqual(self.client.get(document + '?output=share', **headers).status_code, 403)
        self.assertEqual(self.client.get(document + '?output=print', **headers).status_code, 400)

    def test_stock_grants_replace_legacy_stock_toggle_for_role(self):
        from .models import TeamRole

        staff = User.objects.create_user('01812345678')
        business = Business.objects.create(name='Shop')
        role = TeamRole.objects.create(business=business, name='Stock receiver', permissions=['stock.receive'])
        BusinessMember.objects.create(business=business, user=staff, role=BusinessMember.EMPLOYEE,
                                      team_role=role, can_post_stock=True)
        headers = {'HTTP_AUTHORIZATION': f'Bearer {AuthSession.issue(staff)}'}
        root = f'/api/v1/businesses/{business.pk}/stock/'
        for action in ('transfers', 'adjustments', 'waste'):
            self.assertEqual(self.client.post(root + action + '/', {}, content_type='application/json',
                                              **headers).status_code, 403)
        self.assertEqual(self.client.post(root + 'receipts/', {}, content_type='application/json',
                                          **headers).status_code, 400)

    def test_own_sales_history_filters_records_and_costs(self):
        from accounting.models import IncomeCategory
        from accounting.services import setup_business
        from sales.models import Sale
        from stockkeeper.models import StockLocation
        from .models import TeamRole

        employee = User.objects.create_user('01812345678')
        another = User.objects.create_user('01912345678')
        business = Business.objects.create(name='Shop')
        setup_business(business)
        role = TeamRole.objects.create(business=business, name='Cashier', permissions=['sales.view_own'])
        BusinessMember.objects.create(user=employee, business=business, role=BusinessMember.EMPLOYEE, team_role=role)
        location = StockLocation.objects.get(business=business, is_default=True)
        category = IncomeCategory.objects.filter(business=business).first()
        own, other = [
            Sale.objects.create(business=business, location=location, income_category=category,
                                invoice_number=f'INV-{index}', command_id=uuid4(), actor=actor,
                                mode='quick', price_tier='retail', subtotal=10, total=10)
            for index, actor in enumerate((employee, another))
        ]
        headers = {'HTTP_AUTHORIZATION': f'Bearer {AuthSession.issue(employee)}'}
        root = f'/api/v1/businesses/{business.pk}/sales/'
        rows = self.client.get(root, **headers).json()['sales']
        self.assertEqual([row['id'] for row in rows], [str(own.pk)])
        self.assertNotIn('profit', rows[0])
        self.assertEqual(self.client.get(root + f'{other.pk}/payments/', **headers).status_code, 404)
        self.assertEqual(self.client.get(root + f'{other.pk}/documents/invoice/', **headers).status_code, 403)
        role.permissions.append('sales.print')
        role.save(update_fields=['permissions'])
        with patch('sales.documents.render_sale_document', return_value=b'%PDF-test'):
            self.assertEqual(self.client.get(root + f'{own.pk}/documents/invoice/?output=print', **headers).status_code, 200)
            self.assertEqual(self.client.get(root + f'{own.pk}/documents/invoice/?output=share', **headers).status_code, 403)
            self.assertEqual(self.client.get(root + f'{other.pk}/documents/invoice/?output=print', **headers).status_code, 404)
        self.assertEqual(self.client.get(root + f'batch/documents/invoice/?output=print&id={own.pk}&id={other.pk}',
                                        **headers).status_code, 404)

    def test_reassigning_employee_changes_money_access_for_existing_session(self):
        from .models import TeamRole
        from audit.models import AuditEvent

        business = Business.objects.create(name='Shop')
        owner = User.objects.create_user('01712345678')
        employee = User.objects.create_user('01812345678')
        BusinessMember.objects.create(business=business, user=owner, role='owner')
        basic = TeamRole.objects.create(business=business, name='Basic')
        ledger = TeamRole.objects.create(business=business, name='Ledger', permissions=['money.ledger'])
        BusinessMember.objects.create(business=business, user=employee, role='employee', team_role=basic)
        headers = {'HTTP_AUTHORIZATION': f'Bearer {AuthSession.issue(employee)}'}
        owner_headers = {'HTTP_AUTHORIZATION': f'Bearer {AuthSession.issue(owner)}'}
        root = f'/api/v1/businesses/{business.pk}/'
        path = root + f'employees/{employee.pk}/role/'
        choices = root + 'money/accounts/?purpose=ledger'
        self.assertEqual(self.client.get(choices, **headers).status_code, 403)
        for role in (ledger, ledger):
            self.assertEqual(self.client.patch(path, {'role_id': role.pk}, content_type='application/json',
                                               **owner_headers).status_code, 200)
        self.assertEqual(AuditEvent.objects.filter(business=business, action='role_assigned').count(), 1)
        profile = self.client.get('/api/v1/auth/me/', **headers).json()['businesses'][0]
        self.assertEqual(profile['permissions'], ['money.ledger'])
        self.assertNotIn('balance', self.client.get(choices, **headers).json()['accounts'][0])
        self.assertEqual(self.client.get(root + 'money/accounts/', **headers).status_code, 403)
        self.assertEqual(self.client.patch(path, {'role_id': basic.pk}, content_type='application/json',
                                           **owner_headers).status_code, 200)
        self.assertEqual(self.client.get(choices, **headers).status_code, 403)

    def test_money_history_grant_does_not_allow_balances_or_posting(self):
        from .models import TeamRole

        employee = User.objects.create_user('01812345678')
        business = Business.objects.create(name='Shop')
        role = TeamRole.objects.create(business=business, name='Bookkeeper', permissions=['money.history'])
        BusinessMember.objects.create(user=employee, business=business, role=BusinessMember.EMPLOYEE, team_role=role)
        headers = {'HTTP_AUTHORIZATION': f'Bearer {AuthSession.issue(employee)}'}
        root = f'/api/v1/businesses/{business.pk}/money/'
        self.assertEqual(self.client.get(root + 'transactions/', **headers).status_code, 200)
        self.assertEqual(self.client.get(root + 'accounts/', **headers).status_code, 403)
        self.assertEqual(self.client.post(root + 'transactions/', {}, content_type='application/json', **headers).status_code, 403)
        role.permissions = ['money.balances']
        role.save(update_fields=['permissions'])
        response = self.client.get(root + 'accounts/', **headers)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['accounts'])
        for field in ('ledger_accounts', 'party_accounts', 'income_accounts'):
            self.assertEqual(response.json()[field], [])
        self.assertEqual(self.client.get(root + 'transactions/', **headers).status_code, 403)

    def test_roles_are_scoped_and_delegated_suspension_requires_authority(self):
        owner = User.objects.create_user('01712345678')
        manager = User.objects.create_user('01812345678')
        employee = User.objects.create_user('01912345678')
        business = Business.objects.create(name='First')
        other = Business.objects.create(name='Second')
        for shop in (business, other):
            BusinessMember.objects.create(user=owner, business=shop, role=BusinessMember.OWNER)
        for user in (manager, employee):
            BusinessMember.objects.create(user=user, business=business, role=BusinessMember.EMPLOYEE)
        owner_token = AuthSession.issue(owner)
        manager_token = AuthSession.issue(manager)
        root = f'/api/v1/businesses/{business.pk}/'

        def request(method, path, data, token=owner_token):
            return getattr(self.client, method)(path, data, content_type='application/json',
                                                HTTP_AUTHORIZATION=f'Bearer {token}')

        manager_data = {'name': 'Manager', 'permissions': ['team.suspend']}
        created = request('post', root + 'team/roles/', manager_data)
        self.assertEqual(created.status_code, 201)
        manager_role = created.json()['role']
        role_url = root + f"team/roles/{manager_role['id']}/"
        edit = {**manager_data, 'revision': manager_role['revision']}
        self.assertEqual(request('patch', role_url, edit).status_code, 200)
        self.assertEqual(request('patch', role_url, edit).status_code, 409)
        self.assertEqual(request('patch', role_url, edit, manager_token).status_code, 403)
        foreign = request('post', f'/api/v1/businesses/{other.pk}/team/roles/',
                          {'name': 'Foreign role', 'permissions': []}).json()['role']
        employee_role_url = root + f'employees/{employee.pk}/role/'
        self.assertEqual(request('patch', employee_role_url, {'role_id': foreign['id']}).status_code, 404)
        self.assertEqual(request('patch', root + f'employees/{manager.pk}/role/',
                                 {'role_id': manager_role['id']}).status_code, 200)
        status_url = root + f'employees/{employee.pk}/status/'
        self.assertEqual(request('patch', status_url, {'is_active': False}, manager_token).status_code, 403)
        staff = request('post', root + 'team/roles/', {'name': 'Staff', 'permissions': []}).json()['role']
        self.assertEqual(request('patch', employee_role_url, {'role_id': staff['id']}).status_code, 200)
        self.assertEqual(request('patch', status_url, {'is_active': False}, manager_token).status_code, 200)
        self.assertFalse(BusinessMember.objects.get(user=employee, business=business).is_active)

    def test_suspension_blocks_existing_token_only_in_selected_business(self):
        owner = User.objects.create_user('01712345678')
        employee = User.objects.create_user('01812345678')
        first = Business.objects.create(name='First')
        second = Business.objects.create(name='Second')
        BusinessMember.objects.create(user=owner, business=first, role=BusinessMember.OWNER)
        for business in (first, second):
            BusinessMember.objects.create(user=employee, business=business, role=BusinessMember.EMPLOYEE)
        owner_token = AuthSession.issue(owner)
        employee_token = AuthSession.issue(employee)
        status_url = f'/api/v1/businesses/{first.pk}/employees/{employee.pk}/status/'

        def change_status(active, token):
            return self.client.patch(status_url, {'is_active': active}, content_type='application/json',
                                     HTTP_AUTHORIZATION=f'Bearer {token}')

        def profile(business):
            return self.client.get(f'/api/v1/businesses/{business.pk}/profile/',
                                   HTTP_AUTHORIZATION=f'Bearer {employee_token}')

        self.assertEqual(change_status(False, employee_token).status_code, 403)
        self.assertEqual(change_status(False, owner_token).status_code, 200)
        self.assertEqual(profile(first).status_code, 404)
        self.assertEqual(profile(second).status_code, 200)
        self.assertEqual(change_status(True, owner_token).status_code, 200)
        self.assertEqual(profile(first).status_code, 200)
