import uuid
import json
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase, TransactionTestCase
from django.db import close_old_connections, connection

from accounting.models import Contact, DueDateChange, IncomeCategory, MoneyAccount
from accounting.due_views import effective_date
from accounts.models import AuthSession
from datetime import date, timedelta
from accounting.services import balance, contact_position, create_financial_category, setup_business, setup_shop_cash
from accounts.models import Business, BusinessMember, User
from products.models import Product, ProductUnit
from stockkeeper.models import StockBalance, StockLocation, StockMovement
from stockkeeper.services import receive

from .models import ChallanSequence, Sale, SalePayment, SaleReturn
from .services import SaleError, cancel_sale, create_sale, collect_sale, return_sale, serialize_sale
from .return_workflow import receive_credited_goods, refund_credited_sale


class SalePostingTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(phone='01712345678', password='OwnerPass#83')
        self.business = Business.objects.create(name='Sales Test')
        BusinessMember.objects.create(user=self.owner, business=self.business, role=BusinessMember.OWNER)
        setup_business(self.business)
        self.location = StockLocation.objects.get(business=self.business, is_default=True)
        self.location.address = 'Main Shop, Dhaka'
        self.location.save(update_fields=['address'])
        self.cash = MoneyAccount.objects.get(business=self.business, is_default=True)
        self.category = create_financial_category(self.business, self.owner, 'Sales', 'income')
        self.product = Product.objects.create(business=self.business, name='Soap', sku='SOAP-1', base_unit='Piece',
            retail_price=Decimal('10.00'), wholesale_price=Decimal('8.00'), purchase_price=Decimal('4.00'))
        receive(self.product, self.location, Decimal('10'), Decimal('4'), self.owner, uuid.uuid4())

    def payload(self, **changes):
        data = {'mode': 'manual', 'price_tier': 'retail', 'location_id': self.location.pk,
            'income_category_id': self.category.pk, 'paid': '20.00', 'account_id': str(self.cash.pk),
            'due_date': '2026-11-30',
            'lines': [{'product_id': str(self.product.pk), 'quantity': '2'}]}
        data.update(changes)
        return data

    def test_checkout_options_expose_shop_cash_and_sale_credits_that_ledger(self):
        branch = StockLocation.objects.create(business=self.business, name='Branch', address='Branch Road')
        branch_cash = setup_shop_cash(branch)
        receive(self.product, branch, Decimal('5'), Decimal('4'), self.owner, uuid.uuid4())
        base = f'/api/v1/businesses/{self.business.pk}/sales/'
        headers = {'HTTP_AUTHORIZATION': f'Bearer {AuthSession.issue(self.owner)}'}
        response = self.client.get(base + 'options/', **headers)
        self.assertEqual(response.status_code, 200, response.content)
        options = {row['id']: row for row in response.json()['accounts']}
        self.assertEqual(options[str(self.cash.pk)]['shop_id'], self.location.pk)
        self.assertEqual(options[str(branch_cash.pk)]['shop_id'], branch.pk)

        posted = self.client.post(base, self.payload(location_id=branch.pk, account_id=str(branch_cash.pk)),
                                  content_type='application/json', HTTP_X_COMMAND_ID=str(uuid.uuid4()), **headers)
        self.assertEqual(posted.status_code, 201, posted.content)
        self.assertEqual(balance(branch_cash.ledger_account), Decimal('20'))
        self.assertEqual(balance(self.cash.ledger_account), 0)

    def test_checkout_role_separates_payment_from_discount(self):
        from accounts.models import AuthSession, TeamRole

        employee = User.objects.create_user(phone='01812345678')
        role = TeamRole.objects.create(business=self.business, name='Cashier', permissions=['sales.post'])
        BusinessMember.objects.create(business=self.business, user=employee, role=BusinessMember.EMPLOYEE,
                                      team_role=role, can_post_stock=False)
        token = AuthSession.issue(employee)
        url = f'/api/v1/businesses/{self.business.pk}/sales/'

        def post(**changes):
            return self.client.post(url, self.payload(**changes), content_type='application/json',
                                    HTTP_AUTHORIZATION=f'Bearer {token}', HTTP_X_COMMAND_ID=str(uuid.uuid4()))

        self.assertEqual(post().status_code, 403)
        role.permissions.append('sales.checkout_payment')
        role.save(update_fields=['permissions'])
        self.assertEqual(post(discount='1.00', paid='19.00').status_code, 403)
        adjusted = [{'product_id': str(self.product.pk), 'quantity': '2', 'unit_price': '9.00'}]
        self.assertEqual(post(lines=adjusted, paid='18.00').status_code, 403)
        self.assertFalse(Sale.objects.filter(business=self.business).exists())
        self.assertEqual(post().status_code, 201)
        role.permissions.append('sales.price_override')
        role.save(update_fields=['permissions'])
        response = post(lines=adjusted, paid='18.00')
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()['sale']['total'], '18.00')

    def test_missing_price_can_be_entered_by_cashier_and_is_audited_once(self):
        from accounts.models import TeamRole
        from audit.models import AuditEvent

        employee = User.objects.create_user(phone='01812345678', first_name='Rahim')
        role = TeamRole.objects.create(business=self.business, name='Cashier', permissions=['sales.post', 'sales.checkout_payment'])
        BusinessMember.objects.create(business=self.business, user=employee, role=BusinessMember.EMPLOYEE, team_role=role)
        self.product.retail_price = None
        self.product.wholesale_price = None
        self.product.save(update_fields=['retail_price', 'wholesale_price'])
        self.product.variants.update(retail_price=None, wholesale_price=None)
        for tier in ('retail', 'wholesale'):
            command = uuid.uuid4()
            data = self.payload(price_tier=tier, paid='25.00',
                                lines=[{'product_id': str(self.product.pk), 'quantity': '2', 'unit_price': '12.50'}])
            sale = create_sale(self.business, employee, command, data)
            self.assertEqual(create_sale(self.business, employee, command, data).pk, sale.pk)
            self.assertEqual(sale.total, Decimal('25'))
            event = AuditEvent.objects.get(business=self.business, reference_id=command, entity_type='sale_price')
            self.assertEqual(event.actor_id, employee.pk)
            self.assertEqual(event.changes['employee'], 'Rahim')
            self.assertEqual(event.changes['unit_price'], {'before': None, 'after': '12.50'})
            self.assertEqual(event.changes['price_tier'], tier)
        self.product.refresh_from_db()
        self.assertIsNone(self.product.retail_price)
        self.assertIsNone(self.product.wholesale_price)

    def test_missing_price_requires_valid_input_and_failed_sale_has_no_price_log(self):
        from audit.models import AuditEvent

        self.product.variants.update(retail_price=None)
        for price in (None, '', '0', '-1', 'bad'):
            line = {'product_id': str(self.product.pk), 'quantity': '2'}
            if price is not None:
                line['unit_price'] = price
            with self.subTest(price=price), self.assertRaises((SaleError, ValueError)):
                create_sale(self.business, self.owner, uuid.uuid4(), self.payload(lines=[line]))
        with self.assertRaises(ValueError):
            create_sale(self.business, self.owner, uuid.uuid4(), self.payload(paid='2000',
                        lines=[{'product_id': str(self.product.pk), 'quantity': '200', 'unit_price': '10'}]))
        self.assertFalse(AuditEvent.objects.filter(business=self.business, entity_type='sale_price').exists())
        self.assertFalse(Sale.objects.filter(business=self.business).exists())

    def test_checkout_enforces_assigned_shop_and_preserves_original_retry(self):
        from accounts.models import AuthSession, TeamRole

        other = StockLocation.objects.create(business=self.business, name='East Shop', address='Dhaka')
        employee = User.objects.create_user(phone='01812345678')
        role = TeamRole.objects.create(business=self.business, name='Cashier',
                                      permissions=['sales.post', 'sales.checkout_payment'])
        member = BusinessMember.objects.create(business=self.business, user=employee,
                  role=BusinessMember.EMPLOYEE, team_role=role, assigned_shop=other)
        token = AuthSession.issue(employee)
        command_id = str(uuid.uuid4())

        def post():
            return self.client.post(f'/api/v1/businesses/{self.business.pk}/sales/', self.payload(),
                                    content_type='application/json', HTTP_AUTHORIZATION=f'Bearer {token}',
                                    HTTP_X_COMMAND_ID=command_id)

        rejected = post()
        self.assertEqual(rejected.status_code, 403)
        self.assertEqual(rejected.json()['error']['code'], 'assigned_shop')
        self.assertFalse(Sale.objects.filter(business=self.business).exists())
        member.assigned_shop = self.location
        member.save(update_fields=['assigned_shop'])
        accepted = post()
        self.assertEqual(accepted.status_code, 201, accepted.content)
        member.assigned_shop = other
        member.save(update_fields=['assigned_shop'])
        self.assertEqual(post().json()['sale']['id'], accepted.json()['sale']['id'])
        self.assertEqual(Sale.objects.filter(business=self.business).count(), 1)

    def test_later_collection_requires_grant_and_respects_own_sales(self):
        from accounts.models import AuthSession, TeamRole

        employee = User.objects.create_user(phone='01812345678')
        role = TeamRole.objects.create(business=self.business, name='Collector', permissions=['sales.view_own'])
        BusinessMember.objects.create(business=self.business, user=employee, role=BusinessMember.EMPLOYEE,
                                      team_role=role, can_post_stock=False)
        buyer = Contact.objects.create(business=self.business, name='Buyer', is_customer=True)
        payload = self.payload(customer_id=str(buyer.pk), paid='0')
        own = create_sale(self.business, employee, uuid.uuid4(), payload)
        other = create_sale(self.business, self.owner, uuid.uuid4(), payload)
        token = AuthSession.issue(employee)
        root = f'/api/v1/businesses/{self.business.pk}/sales/'

        def collect(sale):
            return self.client.post(root + f'{sale.pk}/payments/',
                                    {'amount': '5', 'account_id': str(self.cash.pk)}, content_type='application/json',
                                    HTTP_AUTHORIZATION=f'Bearer {token}', HTTP_X_COMMAND_ID=str(uuid.uuid4()))

        self.assertEqual(collect(own).status_code, 403)
        role.permissions.append('sales.collect')
        role.save(update_fields=['permissions'])
        self.assertEqual(collect(other).status_code, 404)
        payment = collect(own)
        self.assertEqual(payment.status_code, 201, payment.content)
        self.assertNotIn('profit', payment.json()['sale'])
        self.assertEqual(SalePayment.objects.filter(sale=own).count(), 1)

    def test_sale_posts_stock_revenue_cogs_and_receipt_atomically_and_is_idempotent(self):
        command = uuid.uuid4()
        sale = create_sale(self.business, self.owner, command, self.payload())
        self.assertEqual(sale.invoice_number, 'S-001')
        self.assertEqual(sale.challan_number, 'DC-001')
        self.assertEqual(sale.initial_advance, Decimal('20.00'))
        self.assertEqual(sale.total, Decimal('20.00'))
        self.assertEqual(sale.paid, Decimal('20.00'))
        self.assertEqual(sale.payment_status, 'paid')
        self.assertEqual(sale.lines.get().inventory_cost, Decimal('8.0000000'))
        self.assertEqual(SalePayment.objects.filter(sale=sale).count(), 1)
        self.assertEqual(StockMovement.objects.filter(reference_id=sale.pk, type='sale').count(), 1)
        self.assertEqual(create_sale(self.business, self.owner, command, self.payload()).pk, sale.pk)
        self.assertEqual(ChallanSequence.objects.get(business=self.business).value, 1)

    def test_challan_number_and_advance_survive_later_collection(self):
        customer = Contact.objects.create(business=self.business, name='Buyer', is_customer=True)
        first = create_sale(self.business, self.owner, uuid.uuid4(), self.payload(
            customer_id=str(customer.pk), paid='5.00'))
        second = create_sale(self.business, self.owner, uuid.uuid4(), self.payload(
            customer_id=str(customer.pk), paid='0', mode='quick'))
        self.assertEqual((first.challan_number, second.challan_number), ('DC-001', 'DC-002'))
        collect_sale(first, self.owner, uuid.uuid4(), '10.00', self.cash)
        first.refresh_from_db()
        self.assertEqual(first.initial_advance, Decimal('5.00'))
        self.assertEqual(first.total - first.initial_advance, Decimal('15.00'))
        self.assertEqual(serialize_sale(first)['challan_number'], 'DC-001')

    def test_challan_sequence_is_scoped_to_shop_and_pdf_is_authorized(self):
        sale = create_sale(self.business, self.owner, uuid.uuid4(), self.payload())
        other = Business.objects.create(name='Other shop')
        BusinessMember.objects.create(user=self.owner, business=other, role=BusinessMember.OWNER)
        setup_business(other)
        other_location = StockLocation.objects.get(business=other, is_default=True)
        other_location.address = 'Other shop, Dhaka'
        other_location.save(update_fields=['address'])
        other_product = Product.objects.create(business=other, name='Soap', sku='OTHER-SOAP',
            base_unit='Piece', retail_price=Decimal('10'), purchase_price=Decimal('4'))
        receive(other_product, other_location, Decimal('2'), Decimal('4'), self.owner, uuid.uuid4())
        other_cash = MoneyAccount.objects.get(business=other, is_default=True)
        other_category = create_financial_category(other, self.owner, 'Sales', 'income')
        other_sale = create_sale(other, self.owner, uuid.uuid4(), {
            **self.payload(), 'location_id': other_location.pk, 'income_category_id': other_category.pk,
            'account_id': str(other_cash.pk), 'lines': [{'product_id': str(other_product.pk), 'quantity': '2'}]})
        self.assertEqual(other_sale.challan_number, 'DC-001')
        path = f'/api/v1/businesses/{self.business.pk}/sales/{sale.pk}/documents/challan/'
        self.assertEqual(self.client.get(path).status_code, 401)
        auth = {'HTTP_AUTHORIZATION': f'Bearer {AuthSession.issue(self.owner)}'}
        response = self.client.get(path, **auth)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith(b'%PDF-'))
        self.assertEqual(self.client.get(path.replace(f'/{self.business.pk}/', f'/{other.pk}/'), **auth).status_code, 404)
        self.assertEqual(self.client.get(path + '?paper=80mm', **auth).status_code, 400)

    def test_historical_backfill_uses_checkout_payment(self):
        from importlib import import_module
        from django.apps import apps

        customer = Contact.objects.create(business=self.business, name='Buyer', is_customer=True)
        first = create_sale(self.business, self.owner, uuid.uuid4(), self.payload(
            customer_id=str(customer.pk), paid='5.00'))
        second = create_sale(self.business, self.owner, uuid.uuid4(), self.payload())
        collect_sale(first, self.owner, uuid.uuid4(), '10.00', self.cash)
        Sale.objects.filter(pk__in=[first.pk, second.pk]).update(challan_number='', initial_advance=0)
        ChallanSequence.objects.filter(business=self.business).delete()
        import_module('sales.migrations.0012_delivery_challan').backfill(apps, None)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual((first.challan_number, second.challan_number), ('DC-001', 'DC-002'))
        self.assertEqual(first.initial_advance, Decimal('5.00'))
        self.assertEqual(ChallanSequence.objects.get(business=self.business).value, 2)

    def test_command_replay_rejects_changed_payload_without_second_posting(self):
        command = uuid.uuid4()
        original = create_sale(self.business, self.owner, command, self.payload())
        with self.assertRaisesMessage(SaleError, 'different sale details'):
            create_sale(self.business, self.owner, command, self.payload(discount='1.00'))
        self.assertEqual(Sale.objects.filter(business=self.business).count(), 1)
        self.assertEqual(StockMovement.objects.filter(reference_id=original.pk, type='sale').count(), 1)
        self.assertEqual(SalePayment.objects.filter(sale=original).count(), 1)

    def test_scanned_package_sale_uses_factor_price_and_base_stock(self):
        unit = ProductUnit.objects.create(product=self.product, variant=self.product.variants.get(is_default=True),
            name='Carton', factor=Decimal('3'), selling_price=Decimal('25.00'), barcode='SOAP-CARTON')
        sale = create_sale(self.business, self.owner, uuid.uuid4(), self.payload(
            lines=[{'product_id': str(self.product.pk), 'unit_id': str(unit.pk), 'quantity': '2'}], paid='50.00'))
        line = sale.lines.get()
        self.assertEqual((line.quantity, line.conversion_factor, line.line_total),
                         (Decimal('2'), Decimal('3'), Decimal('50.00')))
        self.assertEqual(StockBalance.objects.get(variant=unit.variant, location=self.location).quantity, Decimal('4'))
        self.assertEqual(StockMovement.objects.get(reference_id=sale.pk, type='sale').quantity_change, Decimal('-6'))

    def test_authorized_command_status_recovers_lost_response(self):
        command = uuid.uuid4()
        sale = create_sale(self.business, self.owner, command, self.payload())
        auth = {'HTTP_AUTHORIZATION': f'Bearer {AuthSession.issue(self.owner)}'}
        path = f'/api/v1/businesses/{self.business.pk}/sales/commands/{command}/'
        response = self.client.get(path, **auth)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['sale']['id'], str(sale.pk))
        self.assertEqual(response.json()['request_hash'], sale.request_hash)
        self.assertEqual(self.client.get(path.replace(f'/{self.business.pk}/', '/999999/'), **auth).status_code, 404)
        self.assertEqual(self.client.get(path.replace(str(command), str(uuid.uuid4())), **auth).status_code, 404)
        self.assertEqual(self.client.get(path).status_code, 401)

    def test_stock_sold_and_best_sellers_use_base_units_and_recorded_cost(self):
        sale = create_sale(self.business, self.owner, uuid.uuid4(), self.payload())
        from stockkeeper.services import business_today
        from accounts.models import AuthSession
        today = business_today(self.business).isoformat()
        auth = {'HTTP_AUTHORIZATION': f'Bearer {AuthSession.issue(self.owner)}'}
        root = f'/api/v1/businesses/{self.business.pk}/reports/'
        sold = self.client.get(f'{root}stock-sold/?start_date={today}&end_date={today}', **auth)
        self.assertEqual(sold.status_code, 200, sold.content)
        self.assertEqual(Decimal(sold.json()['total_quantity']), Decimal('-2'))
        self.assertEqual(Decimal(sold.json()['total_cost']), Decimal('-8'))
        best = self.client.get(f'{root}best-sellers/?start_date={today}&end_date={today}', **auth)
        self.assertEqual(best.status_code, 200, best.content)
        self.assertEqual(best.json()['rows'][0]['product_id'], str(self.product.pk))
        self.assertEqual(Decimal(best.json()['rows'][0]['quantity']), Decimal('2'))
        self.assertEqual(Decimal(best.json()['rows'][0]['cost']), Decimal('8'))
        self.assertEqual(sold.json()['rows'][0]['sale_id'], str(sale.pk))
        self.assertEqual(sold.json()['rows'][0]['products'][0]['name'], 'Soap')

    def test_report_sales_drilldown_includes_customer_products_and_scopes_business(self):
        customer = Contact.objects.create(business=self.business, name='Karim', phone='01712345679', is_customer=True)
        sale = create_sale(self.business, self.owner, uuid.uuid4(), self.payload(customer_id=str(customer.pk)))
        from stockkeeper.services import business_today
        today = business_today(self.business).isoformat()
        auth = {'HTTP_AUTHORIZATION': f'Bearer {AuthSession.issue(self.owner)}'}
        path = f'/api/v1/businesses/{self.business.pk}/reports/sales/?start_date={today}&end_date={today}'
        response = self.client.get(path, **auth)
        self.assertEqual(response.status_code, 200, response.content)
        row = response.json()['rows'][0]
        self.assertEqual((row['sale_id'], row['sale_number'], row['customer_name']),
                         (str(sale.pk), sale.invoice_number, 'Karim'))
        self.assertEqual(row['products'][0]['name'], 'Soap')
        self.assertEqual(Decimal(row['products'][0]['quantity']), Decimal('2'))
        sales_summary = self.client.get(f'/api/v1/businesses/{self.business.pk}/reports/sales-summary/'
            f'?start_date={today}&end_date={today}', **auth).json()
        self.assertEqual(sales_summary['rows'][0]['sale_id'], str(sale.pk))
        self.assertEqual(sales_summary['rows'][0]['customer_name'], 'Karim')
        money_received = self.client.get(f'/api/v1/businesses/{self.business.pk}/reports/money-received/'
            f'?start_date={today}&end_date={today}', **auth).json()
        self.assertEqual(money_received['rows'][0]['sale_id'], str(sale.pk))
        self.assertEqual(self.client.get(path + f'&product_id={self.product.pk}', **auth).json()['rows'][0]['sale_id'], str(sale.pk))
        self.assertEqual(self.client.get(path + '&product_id=00000000-0000-0000-0000-000000000000', **auth).json()['rows'], [])
        self.assertEqual(self.client.get(path + '&product_id=bad-id', **auth).status_code, 400)
        self.assertEqual(self.client.get(path + '&location_id=bad-id', **auth).status_code, 400)
        self.assertEqual(self.client.get(path).status_code, 401)
        other = Business.objects.create(name='Other')
        self.assertEqual(self.client.get(path.replace(f'/{self.business.pk}/', f'/{other.pk}/'), **auth).status_code, 404)

    def test_credit_requires_customer_and_collection_clears_due(self):
        customer = Contact.objects.create(business=self.business, name='Karim', is_customer=True)
        sale = create_sale(self.business, self.owner, uuid.uuid4(), self.payload(customer_id=str(customer.pk), paid='5.00'))
        self.assertEqual(sale.total - sale.paid, Decimal('15.00'))
        self.assertEqual(Decimal(contact_position(customer)['to_collect']), Decimal('15'))
        collect_sale(sale, self.owner, uuid.uuid4(), '15.00', self.cash)
        sale.refresh_from_db()
        self.assertEqual(sale.payment_status, 'paid')
        self.assertEqual(Decimal(contact_position(customer)['to_collect']), Decimal('0'))

    def test_credit_due_date_aging_and_owner_rescheduling(self):
        from stockkeeper.services import business_today
        today = business_today(self.business)
        overdue_date = today - timedelta(days=5)
        extended_date = today + timedelta(days=35)
        customer = Contact.objects.create(business=self.business, name='Due buyer', phone='01712345679', is_customer=True)
        with self.assertRaisesMessage(SaleError, 'due date'):
            create_sale(self.business, self.owner, uuid.uuid4(), self.payload(customer_id=str(customer.pk), paid='0', due_date=None))
        sale = create_sale(self.business, self.owner, uuid.uuid4(), self.payload(
            customer_id=str(customer.pk), paid='5.00', due_date=overdue_date.isoformat()))
        auth = {'HTTP_AUTHORIZATION': f'Bearer {AuthSession.issue(self.owner)}'}
        root = f'/api/v1/businesses/{self.business.pk}/'
        report = self.client.get(root + f'reports/customer-dues/?as_of={today.isoformat()}', **auth)
        self.assertEqual(report.status_code, 200, report.content)
        self.assertEqual(report.json()['buckets']['overdue'], '15.00')
        command_id = str(uuid.uuid4())
        route = root + f'dues/sale/{sale.pk}/reschedule/'
        payload = json.dumps({'due_date': extended_date.isoformat(), 'reason': 'Agreed extension'})
        response = self.client.post(route, data=payload, content_type='application/json',
            HTTP_X_COMMAND_ID=command_id, **auth)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.client.post(route, data=payload, content_type='application/json',
            HTTP_X_COMMAND_ID=command_id, **auth).json()['change_id'], response.json()['change_id'])
        self.assertEqual(DueDateChange.objects.filter(sale=sale).count(), 1)
        self.assertEqual(effective_date(sale, today - timedelta(days=1), 'sale'), overdue_date)
        self.assertEqual(effective_date(sale, today, 'sale'), extended_date)
        report = self.client.get(root + f'reports/customer-dues/?as_of={today.isoformat()}', **auth).json()
        self.assertEqual(report['buckets']['overdue'], '0')
        self.assertEqual(report['buckets']['upcoming'], '15.00')

    def test_sales_list_filters_to_selected_customer(self):
        first = Contact.objects.create(business=self.business, name='First buyer', is_customer=True)
        second = Contact.objects.create(business=self.business, name='Second buyer', is_customer=True)
        expected = create_sale(self.business, self.owner, uuid.uuid4(), self.payload(customer_id=str(first.pk)))
        create_sale(self.business, self.owner, uuid.uuid4(), self.payload(customer_id=str(second.pk)))
        login = self.client.post('/api/v1/auth/login/', data=json.dumps(
            {'phone': self.owner.phone, 'password': 'OwnerPass#83'}), content_type='application/json')
        path = f'/api/v1/businesses/{self.business.pk}/sales/?customer_id={first.pk}'
        response = self.client.get(path, HTTP_AUTHORIZATION=f"Bearer {login.json()['token']}")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual([row['id'] for row in response.json()['sales']], [str(expected.pk)])

    def test_sales_list_pages_through_history(self):
        first = create_sale(self.business, self.owner, uuid.uuid4(), self.payload())
        second = create_sale(self.business, self.owner, uuid.uuid4(), self.payload())
        auth = {'HTTP_AUTHORIZATION': f'Bearer {AuthSession.issue(self.owner)}'}
        path = f'/api/v1/businesses/{self.business.pk}/sales/'
        with patch('sales.views.SALES_PAGE_SIZE', 1):
            newest = self.client.get(path, **auth)
            older = self.client.get(path + '?page=2', **auth)
            invalid = self.client.get(path + '?page=0', **auth)
        self.assertEqual(newest.status_code, 200, newest.content)
        self.assertEqual([row['id'] for row in newest.json()['sales']], [str(second.pk)])
        self.assertEqual(newest.json()['next_page'], 2)
        self.assertEqual([row['id'] for row in older.json()['sales']], [str(first.pk)])
        self.assertIsNone(older.json()['next_page'])
        self.assertEqual(invalid.status_code, 400)

    def test_sales_label_requires_business_access(self):
        sale = create_sale(self.business, self.owner, uuid.uuid4(), self.payload())
        path = f'/api/v1/businesses/{self.business.pk}/sales/{sale.pk}/documents/label/'
        self.assertEqual(self.client.get(path).status_code, 401)
        login = self.client.post('/api/v1/auth/login/', data=json.dumps(
            {'phone': self.owner.phone, 'password': 'OwnerPass#83'}), content_type='application/json')
        auth = {'HTTP_AUTHORIZATION': f"Bearer {login.json()['token']}"}
        response = self.client.get(path, **auth)
        self.assertEqual(response.status_code, 200, response.content[:300])
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertTrue(response.content.startswith(b'%PDF-'))
        other = Business.objects.create(name='Another shop')
        BusinessMember.objects.create(user=self.owner, business=other, role=BusinessMember.OWNER)
        self.assertEqual(self.client.get(path.replace(f'/{self.business.pk}/', f'/{other.pk}/'), **auth).status_code, 404)

    def test_checkout_rejects_guest_due_and_rolls_back_stock(self):
        with self.assertRaises(SaleError):
            create_sale(self.business, self.owner, uuid.uuid4(), self.payload(paid='0'))
        self.assertFalse(Sale.objects.exists())
        self.assertFalse(StockMovement.objects.filter(type='sale').exists())

    def test_wholesale_walk_in_is_paid_and_keeps_checkout_metadata(self):
        sale = create_sale(self.business, self.owner, uuid.uuid4(), self.payload(
            mode='manual', price_tier='wholesale', income_category_id=None, paid='16.00',
            billing_address={'text': 'Billing'}, delivery_address={'text': 'Delivery'},
            source='Phone order', notes='Leave at front desk', invoice_date='2026-10-22'))
        self.assertEqual(sale.customer.name, 'Walk-in Customer')
        self.assertEqual(sale.price_tier, 'wholesale')
        self.assertEqual(sale.payment_status, 'paid')
        self.assertEqual(sale.billing_address, {'text': 'Main Shop, Dhaka', 'location_id': str(self.location.pk)})
        self.assertEqual(sale.invoice_date.isoformat(), '2026-10-22')

    def test_registered_customer_can_buy_at_retail_tier_and_leave_due(self):
        customer = Contact.objects.create(business=self.business, name='Retail buyer', phone='01712345679', is_customer=True)
        sale = create_sale(self.business, self.owner, uuid.uuid4(), self.payload(
            customer_id=str(customer.pk), mode='quick', price_tier='retail', paid='0'))
        self.assertEqual(sale.customer_id, customer.pk)
        self.assertEqual(sale.price_tier, 'retail')
        self.assertEqual(sale.payment_status, 'due')

    def test_sale_keeps_customer_snapshot_after_contact_changes(self):
        customer = Contact.objects.create(business=self.business, name='Original buyer', phone='01712345679',
                                           address='Old address', district='Dhaka', is_customer=True)
        sale = create_sale(self.business, self.owner, uuid.uuid4(), self.payload(
            customer_id=str(customer.pk), mode='quick', price_tier='retail', paid='0'))
        customer.name = 'Updated buyer'
        customer.phone = '01712345670'
        customer.address = 'New address'
        customer.save(update_fields=['name', 'phone', 'address'])
        sale.refresh_from_db()
        self.assertEqual(sale.customer_name_snapshot, 'Original buyer')
        self.assertEqual(sale.customer_phone_snapshot, '01712345679')
        self.assertEqual(sale.customer_address_snapshot['address'], 'Old address')

    def test_sale_creates_default_sales_income_category_when_business_has_none(self):
        IncomeCategory.objects.filter(business=self.business).delete()
        sale = create_sale(self.business, self.owner, uuid.uuid4(), self.payload())
        self.assertEqual(sale.income_category.name, 'Sales')
        self.assertEqual(sale.income_category.ledger_account.type, 'income')

    def test_sale_does_not_use_miscellaneous_income_category(self):
        sale = create_sale(self.business, self.owner, uuid.uuid4(), self.payload())
        self.assertEqual(sale.income_category.name, 'Sales')
        miscellaneous = IncomeCategory.objects.get(business=self.business, name='Miscellaneous income')
        with self.assertRaises(SaleError):
            create_sale(self.business, self.owner, uuid.uuid4(), {**self.payload(), 'income_category_id': miscellaneous.pk})

    def test_completed_cancellation_cannot_restore_stock_or_refund(self):
        sale = create_sale(self.business, self.owner, uuid.uuid4(), self.payload())
        self.assertEqual(balance(self.cash.ledger_account), Decimal('20'))
        command = uuid.uuid4()
        with self.assertRaises(SaleError):
            cancel_sale(sale, self.owner, command, 'Entered incorrectly')
        sale.refresh_from_db()
        self.assertEqual(sale.status, 'completed')
        self.assertEqual(StockBalance.objects.get(variant=self.product.variants.get(), location=self.location).quantity, Decimal('8'))
        self.assertEqual(balance(self.cash.ledger_account), Decimal('20'))
        self.assertEqual(StockMovement.objects.filter(reference_id=sale.pk).count(), 1)

    def test_delivery_charge_posts_separately_and_requires_address(self):
        with self.assertRaises(SaleError):
            create_sale(self.business, self.owner, uuid.uuid4(), self.payload(delivery_fee='5.00', paid='25.00'))
        sale = create_sale(self.business, self.owner, uuid.uuid4(), self.payload(
            delivery_fee='5.00', delivery_address='House 10, Dhaka', paid='25.00'))
        self.assertEqual(sale.total, Decimal('25.00'))
        self.assertEqual(sale.delivery_address, {'text': 'House 10, Dhaka'})
        self.assertEqual(balance(sale.business.ledgeraccount_set.get(code='DELIVERY_INCOME')), Decimal('-5'))
        self.assertEqual(serialize_sale(sale)['delivery_fee'], '5.00')

    def test_partial_return_reduces_due_then_refunds_and_restocks_only_sellable(self):
        customer = Contact.objects.create(business=self.business, name='Return buyer', is_customer=True)
        sale = create_sale(self.business, self.owner, uuid.uuid4(), self.payload(
            customer_id=str(customer.pk), paid='15.00', delivery_fee='5.00', delivery_address='Dhaka'))
        line = sale.lines.get()
        first = return_sale(sale, self.owner, uuid.uuid4(), {'reason': 'Wrong size',
            'lines': [{'line_id': line.pk, 'quantity': '1'}]})
        sale.refresh_from_db()
        self.assertEqual(first.amount, Decimal('10.00'))
        self.assertEqual(first.due_reduction, Decimal('10.00'))
        self.assertEqual(first.refund_amount, Decimal('0.00'))
        self.assertEqual(Decimal(serialize_sale(sale)['due']), Decimal('0.00'))
        self.assertEqual(Decimal(contact_position(customer)['to_collect']), Decimal('0'))
        self.assertEqual(StockBalance.objects.get(variant=line.variant, location=self.location).quantity, Decimal('8'))
        command = uuid.uuid4()
        data = {'reason': 'Damaged', 'lines': [{'line_id': line.pk, 'quantity': '1'}]}
        second = return_sale(sale, self.owner, command, data)
        self.assertEqual(return_sale(sale, self.owner, command, data).pk, second.pk)
        with self.assertRaises(SaleError):
            return_sale(sale, self.owner, command, {})
        sale.refresh_from_db()
        self.assertEqual(second.refund_amount, Decimal('0'))
        self.assertEqual(serialize_sale(sale)['refund_outstanding'], '10.00')
        self.assertEqual(sale.paid, Decimal('15.00'))
        self.assertEqual(serialize_sale(sale)['net_total'], '5.00')
        self.assertEqual(balance(self.cash.ledger_account), Decimal('15'))
        self.assertEqual(Decimal(contact_position(customer)['to_collect']), Decimal('0'))
        self.assertEqual(balance(self.business.ledgeraccount_set.get(code='INVENTORY_LOSS')), Decimal('0'))
        self.assertEqual(StockBalance.objects.get(variant=line.variant, location=self.location).quantity, Decimal('8'))
        self.assertEqual(SaleReturn.objects.filter(sale=sale).count(), 2)
        refund = refund_credited_sale(second, self.owner, uuid.uuid4(), {'amount': '10.00',
            'account_id': str(self.cash.pk), 'refund_confirmed': True, 'confirmation_reference': 'REF-1'})
        from accounting.sale_reports import entry_sale_ids
        related = entry_sale_ids(self.business, [first.journal, second.journal, refund.journal])
        self.assertEqual(set(related.values()), {str(sale.pk)})
        self.assertEqual(len(related), 3)
        with self.assertRaises(SaleError):
            cancel_sale(sale, self.owner, uuid.uuid4(), 'Too late')

    def test_return_rejects_overreturn_and_other_business_refund_account(self):
        sale = create_sale(self.business, self.owner, uuid.uuid4(), self.payload())
        line = sale.lines.get()
        with self.assertRaises(SaleError):
            return_sale(sale, self.owner, uuid.uuid4(), {'reason': 'Invalid',
                'lines': [{'line_id': line.pk, 'quantity': '3'}]})
        other = Business.objects.create(name='Other business')
        setup_business(other)
        other_cash = MoneyAccount.objects.get(business=other, is_default=True)
        credit = return_sale(sale, self.owner, uuid.uuid4(), {'reason': 'Wrong item',
            'lines': [{'line_id': line.pk, 'quantity': '1'}]})
        with self.assertRaises(SaleError):
            refund_credited_sale(credit, self.owner, uuid.uuid4(), {'amount': '10.00',
                'account_id': str(other_cash.pk), 'refund_confirmed': True,
                'confirmation_reference': 'INVALID'})
        self.assertEqual(SaleReturn.objects.filter(sale=sale).count(), 1)

    def test_return_rounding_across_three_partial_returns_reconciles(self):
        sale = create_sale(self.business, self.owner, uuid.uuid4(), self.payload(
            lines=[{'product_id': str(self.product.pk), 'quantity': '3'}],
            discount='1.00', paid='29.00'))
        line = sale.lines.get()
        amounts = []
        for _ in range(3):
            row = return_sale(sale, self.owner, uuid.uuid4(), {'reason': 'Wrong item',
                'lines': [{'line_id': line.pk, 'quantity': '1'}]})
            amounts.append(row.amount)
        sale.refresh_from_db()
        self.assertEqual(sum(amounts), Decimal('29.00'))
        self.assertEqual(sale.paid, Decimal('29'))
        self.assertEqual(balance(self.cash.ledger_account), Decimal('29'))
        self.assertEqual(StockBalance.objects.get(variant=line.variant, location=self.location).quantity, Decimal('7'))

    def test_credit_api_requires_member_and_refund_requires_active_account(self):
        sale = create_sale(self.business, self.owner, uuid.uuid4(), self.payload())
        line = sale.lines.get()
        path = f'/api/v1/businesses/{self.business.pk}/sales/{sale.pk}/returns/'
        payload = {'reason': 'Customer credit',
                   'lines': [{'line_id': line.pk, 'quantity': '1'}]}
        command = str(uuid.uuid4())
        self.assertEqual(self.client.post(path, data=json.dumps(payload), content_type='application/json',
            HTTP_X_COMMAND_ID=command).status_code, 401)
        login = self.client.post('/api/v1/auth/login/', data=json.dumps(
            {'phone': self.owner.phone, 'password': 'OwnerPass#83'}), content_type='application/json')
        token = login.json()['token']
        posted = self.client.post(path, data=json.dumps(payload), content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {token}', HTTP_X_COMMAND_ID=command)
        self.assertEqual(posted.status_code, 201, posted.content)
        replay = self.client.post(path, data=json.dumps(payload), content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {token}', HTTP_X_COMMAND_ID=command)
        self.assertEqual(replay.json()['return_id'], posted.json()['return_id'])
        refund_path = f'{path}{posted.json()["return_id"]}/refunds/'
        refund = {'amount': '10.00', 'account_id': str(self.cash.pk),
            'refund_confirmed': True, 'confirmation_reference': 'EXEC-1'}
        self.cash.is_active = False
        self.cash.save(update_fields=['is_active'])
        self.assertEqual(self.client.post(refund_path, data=json.dumps(refund),
            content_type='application/json', HTTP_AUTHORIZATION=f'Bearer {token}',
            HTTP_X_COMMAND_ID=str(uuid.uuid4())).status_code, 400)
        self.cash.is_active = True
        self.cash.save(update_fields=['is_active'])
        other = Business.objects.create(name='No membership')
        self.assertEqual(self.client.post(path.replace(str(self.business.pk), str(other.pk), 1),
            data=json.dumps(payload), content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {token}', HTTP_X_COMMAND_ID=str(uuid.uuid4())).status_code, 404)

    def test_sales_hub_summary_counts_more_than_list_limit_and_scopes_access(self):
        from datetime import timedelta
        from stockkeeper.services import business_today

        today = business_today(self.business)
        rows = [Sale(business=self.business, location=self.location, income_category=self.category,
                     actor=self.owner, command_id=uuid.uuid4(), invoice_number=f'HUB-{index}',
                     mode='manual', price_tier='retail', status='completed', payment_status='partial',
                     subtotal=Decimal('10'), discount=Decimal('0'), total=Decimal('10'),
                     paid=Decimal('4'), invoice_date=today) for index in range(101)]
        rows.append(Sale(business=self.business, location=self.location, income_category=self.category,
                         actor=self.owner, command_id=uuid.uuid4(), invoice_number='HUB-OLD',
                         mode='manual', price_tier='retail', status='completed', subtotal=Decimal('20'),
                         discount=Decimal('0'), total=Decimal('20'), paid=Decimal('20'),
                         invoice_date=today - timedelta(days=8)))
        rows.append(Sale(business=self.business, location=self.location, income_category=self.category,
                         actor=self.owner, command_id=uuid.uuid4(), invoice_number='HUB-CANCELLED',
                         mode='manual', price_tier='retail', status='cancelled', subtotal=Decimal('50'),
                         discount=Decimal('0'), total=Decimal('50'), paid=Decimal('0'), invoice_date=today))
        Sale.objects.bulk_create(rows)
        path = f'/api/v1/businesses/{self.business.pk}/sales/hub-summary/'
        self.assertEqual(self.client.get(path).status_code, 401)
        token = AuthSession.issue(self.owner)
        response = self.client.get(path, HTTP_AUTHORIZATION=f'Bearer {token}')
        self.assertEqual(response.status_code, 200, response.content)
        data = response.json()
        self.assertEqual(data['completed_sales'], 102)
        self.assertEqual(Decimal(data['collected_against_sales']), Decimal('424'))
        self.assertEqual(Decimal(data['customer_due']), Decimal('606'))
        self.assertEqual(len(data['last_seven_days']), 7)
        self.assertEqual(Decimal(data['last_seven_days'][-1]['amount']), Decimal('1010'))
        self.assertEqual(data['last_seven_days'][-1]['count'], 101)

        employee = User.objects.create_user(phone='01812345678', password='EmployeePass#89')
        member = BusinessMember.objects.create(user=employee, business=self.business,
                                               role=BusinessMember.EMPLOYEE, can_post_stock=False)
        staff_token = AuthSession.issue(employee)
        self.assertEqual(self.client.get(path, HTTP_AUTHORIZATION=f'Bearer {staff_token}').status_code, 403)
        member.can_post_stock = True
        member.save(update_fields=['can_post_stock'])
        self.assertEqual(self.client.get(path, HTTP_AUTHORIZATION=f'Bearer {staff_token}').status_code, 200)
        other = Business.objects.create(name='Private shop')
        self.assertEqual(self.client.get(path.replace(str(self.business.pk), str(other.pk), 1),
                                         HTTP_AUTHORIZATION=f'Bearer {staff_token}').status_code, 404)


    def test_sales_hub_summary_uses_net_sale_after_return(self):
        customer = Contact.objects.create(business=self.business, name='Return buyer', is_customer=True)
        sale = create_sale(self.business, self.owner, uuid.uuid4(), self.payload(
            customer_id=str(customer.pk), paid='15.00', delivery_fee='5.00', delivery_address='Dhaka'))
        line = sale.lines.get()
        return_sale(sale, self.owner, uuid.uuid4(), {'reason': 'Wrong size',
            'lines': [{'line_id': line.pk, 'quantity': '1'}]})
        token = AuthSession.issue(self.owner)
        response = self.client.get(f'/api/v1/businesses/{self.business.pk}/sales/hub-summary/',
                                   HTTP_AUTHORIZATION=f'Bearer {token}')
        self.assertEqual(response.status_code, 200, response.content)
        result = response.json()
        self.assertEqual(result['completed_sales'], 1)
        self.assertEqual(Decimal(result['collected_against_sales']), Decimal('15'))
        self.assertEqual(Decimal(result['customer_due']), Decimal('0'))
        self.assertEqual(Decimal(result['last_seven_days'][-1]['amount']), Decimal('15'))
        self.assertEqual(result['last_seven_days'][-1]['count'], 1)

    def test_dashboard_activity_is_recent_posted_and_permission_scoped(self):
        from django.utils import timezone
        from purchases.models import Purchase

        customer = Contact.objects.create(business=self.business, name='Buyer', is_customer=True)
        supplier = Contact.objects.create(business=self.business, name='Supplier', is_supplier=True)
        sale = create_sale(self.business, self.owner, uuid.uuid4(), self.payload(
            customer_id=str(customer.pk), paid='15.00', delivery_fee='5.00', delivery_address='Dhaka'))
        return_sale(sale, self.owner, uuid.uuid4(), {'reason': 'Wrong size',
            'lines': [{'line_id': sale.lines.get().pk, 'quantity': '1'}]})
        Purchase.objects.create(business=self.business, supplier=supplier, location=self.location,
            supplier_name=supplier.name, location_name=self.location.name, number='PUR-1', status='completed',
            total=Decimal('33.00'), create_command_id=uuid.uuid4(), actor=self.owner, completed_at=timezone.now())
        path = f'/api/v1/businesses/{self.business.pk}/dashboard-activity/'
        self.assertEqual(self.client.get(path).status_code, 401)
        token = AuthSession.issue(self.owner)
        response = self.client.get(path, HTTP_AUTHORIZATION=f'Bearer {token}')
        self.assertEqual(response.status_code, 200, response.content)
        rows = response.json()['activity']
        self.assertEqual({row['kind'] for row in rows}, {'sale', 'purchase'})
        self.assertEqual(next(row['amount'] for row in rows if row['kind'] == 'sale'), '15.00')

        employee = User.objects.create_user(phone='01812345678', password='EmployeePass#89')
        member = BusinessMember.objects.create(user=employee, business=self.business,
            role=BusinessMember.EMPLOYEE, can_post_stock=True, can_manage_purchases=False)
        staff_token = AuthSession.issue(employee)
        staff = self.client.get(path, HTTP_AUTHORIZATION=f'Bearer {staff_token}')
        self.assertEqual([row['kind'] for row in staff.json()['activity']], ['sale'])
        member.can_post_stock = False
        member.can_manage_purchases = True
        member.save(update_fields=['can_post_stock', 'can_manage_purchases'])
        staff = self.client.get(path, HTTP_AUTHORIZATION=f'Bearer {staff_token}')
        self.assertEqual([row['kind'] for row in staff.json()['activity']], ['purchase'])
        other = Business.objects.create(name='Private shop')
        self.assertEqual(self.client.get(path.replace(str(self.business.pk), str(other.pk), 1),
                                         HTTP_AUTHORIZATION=f'Bearer {staff_token}').status_code, 404)


class ConcurrentChallanTests(TransactionTestCase):
    def test_simultaneous_checkouts_allocate_distinct_numbers(self):
        if connection.vendor != 'postgresql':
            self.skipTest('Concurrent row locking requires PostgreSQL.')
        owner = User.objects.create_user(phone='01777770000', password='OwnerPass#83')
        business = Business.objects.create(name='Concurrent shop')
        BusinessMember.objects.create(user=owner, business=business, role=BusinessMember.OWNER)
        setup_business(business)
        location = StockLocation.objects.get(business=business, is_default=True)
        location.address = 'Main Shop, Dhaka'
        location.save(update_fields=['address'])
        account = MoneyAccount.objects.get(business=business, is_default=True)
        category = create_financial_category(business, owner, 'Sales', 'income')
        product = Product.objects.create(business=business, name='Soap', sku='CONCURRENT-SOAP',
            base_unit='Piece', retail_price=Decimal('10'), purchase_price=Decimal('4'))
        receive(product, location, Decimal('5'), Decimal('4'), owner, uuid.uuid4())
        payload = {'mode': 'quick', 'location_id': location.pk,
            'income_category_id': category.pk, 'paid': '10.00', 'account_id': str(account.pk),
            'lines': [{'product_id': str(product.pk), 'quantity': '1'}]}

        def checkout(_):
            close_old_connections()
            try:
                return create_sale(business, owner, uuid.uuid4(), payload).challan_number
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            numbers = list(pool.map(checkout, range(2)))
        self.assertEqual(set(numbers), {'DC-001', 'DC-002'})
        self.assertEqual(ChallanSequence.objects.get(business=business).value, 2)
