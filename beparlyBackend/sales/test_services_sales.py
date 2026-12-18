import uuid
from decimal import Decimal
from io import BytesIO

from django.test import TestCase
from pypdf import PdfReader

from accounting.models import Contact, JournalEntry, MoneyAccount
from accounting.services import balance, setup_business
from accounts.models import AuthSession, Business, BusinessMember, TeamRole, User
from stockkeeper.models import StockLocation, StockMovement

from .models import ChallanSequence, Sale, SaleLine, SalePayment, SaleReturn


class ServiceSaleTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(phone='01712345678')
        self.business = Business.objects.create(name='Repair Shop')
        BusinessMember.objects.create(business=self.business, user=self.owner, role='owner')
        setup_business(self.business)
        self.location = StockLocation.objects.get(business=self.business, is_default=True)
        self.location.address = 'Dhaka'
        self.location.save(update_fields=['address'])
        self.cash = MoneyAccount.objects.get(business=self.business, is_default=True)
        self.customer = Contact.objects.create(business=self.business, phone='01812345678',
                                               name='Customer', is_customer=True)
        self.url = f'/api/v1/businesses/{self.business.pk}/sales/'
        self.headers = {'HTTP_AUTHORIZATION': f'Bearer {AuthSession.issue(self.owner)}'}

    def payload(self, **changes):
        data = {
            'mode': 'quick', 'location_id': self.location.pk, 'lines': [],
            'service_title': 'Screen replacement',
            'service_charges': [{'description': 'Screen', 'amount': '1800.00'},
                                {'description': 'Labor', 'amount': '600.00'}],
            'discount': '200.00', 'paid': '1500.00', 'account_id': str(self.cash.pk),
            'customer_id': str(self.customer.pk), 'due_date': '2027-01-15',
        }
        return dict(data, **changes)

    def submit(self, data, command=None, headers=None):
        return self.client.post(self.url, data, content_type='application/json',
                                HTTP_X_COMMAND_ID=str(command or uuid.uuid4()), **(headers or self.headers))

    def test_service_posts_once_without_stock_and_renders_documents(self):
        command = uuid.uuid4()
        response = self.submit(self.payload(), command)
        self.assertEqual(response.status_code, 201, response.content)
        data = response.json()['sale']
        self.assertEqual(data['service_title'], 'Screen replacement')
        self.assertEqual([line['description'] for line in data['service_charges']], ['Screen', 'Labor'])
        self.assertEqual(Decimal(data['subtotal']), Decimal('2400.00'))
        self.assertEqual(Decimal(data['total']), Decimal('2200.00'))
        self.assertEqual(Decimal(data['due']), Decimal('700.00'))
        self.assertNotIn('profit', data)
        self.assertFalse(SaleLine.objects.exists())
        self.assertFalse(StockMovement.objects.filter(business=self.business).exists())
        self.assertFalse(ChallanSequence.objects.filter(business=self.business).exists())
        self.assertEqual(balance(self.cash.ledger_account), Decimal('1500.00'))
        self.assertEqual(self.submit(self.payload(), command).json()['sale']['id'], data['id'])
        self.assertEqual(self.submit(self.payload(service_title='Changed'), command).status_code, 400)
        self.assertEqual(Sale.objects.count(), 1)
        self.assertEqual(SalePayment.objects.count(), 1)
        self.assertEqual(JournalEntry.objects.filter(source_type='sale', business=self.business).count(), 1)
        history = self.client.get(self.url, **self.headers).json()['sales']
        self.assertEqual(history[0]['service_title'], data['service_title'])
        for document in ('invoice', 'receipt'):
            pdf = self.client.get(self.url + f"{data['id']}/documents/{document}/", **self.headers)
            self.assertEqual(pdf.status_code, 200, pdf.content[:100])
            text = ' '.join(page.extract_text() for page in PdfReader(BytesIO(pdf.content)).pages)
            self.assertIn('Screen replacement', text)
            self.assertIn('Labor', text)
        self.assertEqual(self.client.get(self.url + f"{data['id']}/documents/challan/", **self.headers).status_code, 404)

    def test_flat_charge_rounds_discount_and_credit_reverses_due_without_goods(self):
        response = self.submit(self.payload(
            service_charges=[{'description': 'Service charge', 'amount': '10.03'}],
            discount='50', discount_type='percent', paid='2.00',
        ))
        self.assertEqual(response.status_code, 201, response.content)
        sale = response.json()['sale']
        self.assertEqual(Decimal(sale['discount']), Decimal('5.02'))
        self.assertEqual(Decimal(sale['total']), Decimal('5.01'))
        credit_url = self.url + f"{sale['id']}/returns/"
        command = str(uuid.uuid4())
        data = {'lines': [], 'credit_service': True, 'reason': 'Incorrect bill'}
        first = self.client.post(credit_url, data, content_type='application/json', HTTP_X_COMMAND_ID=command, **self.headers)
        self.assertEqual(first.status_code, 201, first.content)
        result = first.json()['sale']
        self.assertEqual(Decimal(result['due']), 0)
        self.assertEqual(Decimal(result['refund_outstanding']), Decimal('2.00'))
        self.assertEqual(result['returns'][0]['lines'], [])
        self.assertEqual(balance(self.cash.ledger_account), Decimal('2.00'))
        retry = self.client.post(credit_url, data, content_type='application/json', HTTP_X_COMMAND_ID=command, **self.headers)
        self.assertEqual(retry.json()['return_id'], first.json()['return_id'])
        self.assertEqual(SaleReturn.objects.count(), 1)
        refund = self.client.post(
            credit_url + f"{first.json()['return_id']}/refunds/",
            {'amount': '2.00', 'account_id': str(self.cash.pk), 'refund_confirmed': True,
             'confirmation_reference': 'Cash paid back'},
            content_type='application/json', HTTP_X_COMMAND_ID=str(uuid.uuid4()), **self.headers,
        )
        self.assertEqual(refund.status_code, 201, refund.content)
        self.assertEqual(balance(self.cash.ledger_account), 0)
        self.assertFalse(StockMovement.objects.filter(business=self.business).exists())

    def test_service_uses_sale_permissions_and_rejects_invalid_charges(self):
        employee = User.objects.create_user(phone='01912345678')
        role = TeamRole.objects.create(business=self.business, name='Service clerk', permissions=['sales.post'])
        BusinessMember.objects.create(business=self.business, user=employee, role='employee', team_role=role)
        headers = {'HTTP_AUTHORIZATION': f'Bearer {AuthSession.issue(employee)}'}
        self.assertEqual(self.submit(self.payload(), headers=headers).status_code, 403)
        self.assertEqual(self.submit(self.payload(paid='0'), headers=headers).status_code, 403)
        self.assertEqual(self.submit(self.payload(paid='0', discount='0'), headers=headers).status_code, 201)
        for changes in (
            {'service_title': ' '}, {'service_charges': []},
            {'service_charges': [{'description': 'Bad', 'amount': '12.345'}]},
            {'lines': [{'product_id': str(uuid.uuid4())}]},
            {'delivery_fee': '1', 'delivery_address': 'Dhaka'},
            {'customer_id': None}, {'discount': '2400'},
        ):
            with self.subTest(changes=changes):
                self.assertEqual(self.submit(self.payload(**changes)).status_code, 400)
        self.assertEqual(Sale.objects.count(), 1)
