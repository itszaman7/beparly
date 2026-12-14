"""Document layouts shared by report previews and downloads."""
from base64 import b64encode
from dataclasses import dataclass
from decimal import Decimal
from io import BytesIO
import re

from django.db.models.fields.files import ImageFieldFile
from django.http import HttpResponse, JsonResponse
from PIL import Image, ImageChops, ImageOps

from accounts.views import error
from stockkeeper.services import business_today
from .formatting import decimal_text


def report_logo(logo, *, monochrome=False):
    if not logo:
        return None
    try:
        with logo.open('rb') as source, Image.open(source) as image:
            foreground = image.convert('RGBA')
            white = Image.new('RGBA', foreground.size, 'white')
            flattened = Image.alpha_composite(white, foreground).convert('RGB')
            difference = ImageChops.difference(flattened, white.convert('RGB'))
            bounds = difference.point(lambda channel: 255 if channel > 12 else 0).getbbox() or difference.getbbox()
            if bounds:
                left, top, right, bottom = bounds
                bounds = (max(0, left - 2), max(0, top - 2),
                          min(foreground.width, right + 2), min(foreground.height, bottom + 2))
                foreground = foreground.crop(bounds)
                flattened = flattened.crop(bounds)
            if monochrome:
                foreground = ImageOps.grayscale(flattened)
            foreground.thumbnail((320, 180))
            output = BytesIO()
            foreground.save(output, format='PNG', optimize=True)
            return output.getvalue()
    except (OSError, ValueError, NotImplementedError, Image.DecompressionBombError):
        return None


@dataclass(frozen=True)
class ReportPage:
    number: int = 1
    size: int | None = 50

    @property
    def offset(self):
        return (self.number - 1) * self.size if self.size else 0

    def select(self, rows):
        stop = self.offset + self.size + 1 if self.size else None
        return rows[self.offset:stop]

    def visible(self, rows):
        return rows[:self.size]

    def result(self, rows, selected):
        return {'rows': rows, 'page': self.number,
                'next_page': self.number + 1 if self.size and len(selected) > self.size else None}


@dataclass(frozen=True)
class ReportDownload:
    document: dict
    filename: str
    output: str
    logo: ImageFieldFile

    def response(self):
        from .report_renderers import MIME_TYPES, render_pdf, render_xlsx

        render = render_pdf if self.output == 'pdf' else render_xlsx
        logo = report_logo(self.logo, monochrome=self.output == 'pdf')
        response = HttpResponse(render(self.document, logo=logo), content_type=MIME_TYPES[self.output])
        response['Content-Disposition'] = f'attachment; filename="{self.filename}"'
        response['Access-Control-Expose-Headers'] = 'Content-Disposition'
        response['Cache-Control'] = 'private, no-store'
        return response


def column(key, label, kind='text'):
    return {'key': key, 'label': label, 'kind': kind}


def money(key, label):
    return column(key, label, 'money')


def quantity(key, label):
    return column(key, label, 'quantity')


def dated(key='date', label='Posting date'):
    return column(key, label, 'date')


ACCOUNT = (column('display_code', 'Account code'), column('name', 'Account name'))
ITEM = (column('name', 'Product'), column('variant', 'Variant'))
LOCATION = column('location', 'Location')
SOURCE = column('document_reference', 'Document / reference')
ACTIVITY = (dated(), SOURCE, column('source_type', 'Entry type'), column('description', 'Description'),
            money('amount', 'Amount'))
MOVEMENT = (dated(label='Movement date'), *ITEM, LOCATION, column('type', 'Movement'),
            SOURCE, quantity('quantity', 'Stock change'), money('cost', 'Cost change'))
DUE = (column('contact_name', 'Party'), column('number', 'Document'), column('document_type', 'Document type'),
       dated('due_date', 'Due date'), column('bucket', 'Due status'), money('outstanding', 'Outstanding'))

# The explicit column lists keep display labels and field ordering identical in all three formats.
LAYOUTS = {
    'sales-summary': ('Sales Summary', ACTIVITY),
    'daily-sales': ('Daily Sales', (dated(), money('amount', 'Net sales'))),
    'money-received': ('Money Received', ACTIVITY),
    'expenses': ('Expenses', ACTIVITY),
    'purchase-summary': ('Purchase Summary', ACTIVITY),
    'customer-dues': ('Customer Dues', DUE),
    'supplier-dues': ('Supplier Dues', DUE),
    'stock-sold': ('Stock Sold', MOVEMENT),
    'best-sellers': ('Best Sellers', (*ITEM, quantity('quantity', 'Net units sold'), money('cost', 'Net cost'))),
    'current-stock': ('Current Stock', (*ITEM, quantity('quantity', 'Quantity on hand'))),
    'stock-valuation': ('Stock Valuation', (*ITEM, quantity('quantity', 'Quantity on hand'), money('value', 'FIFO value'))),
    'wastage-loss': ('Wastage & Loss', MOVEMENT),
    'expiry': ('Expiry', (*ITEM, LOCATION, dated('expires_on', 'Expiry date'), quantity('quantity', 'Quantity'),
                         column('status', 'Status'))),
    'stock-movements': ('Stock Movements', MOVEMENT),
    'profit-loss': ('Profit & Loss', (*ACCOUNT, column('type', 'Classification'), money('amount', 'Amount'))),
    'balance-sheet': ('Balance Sheet', (column('type', 'Section'), *ACCOUNT, money('amount', 'Balance'))),
    'trial-balance': ('Trial Balance', (*ACCOUNT, column('type', 'Account type'), money('debit', 'Debit'),
                                       money('credit', 'Credit'))),
    'general-ledger': ('General Ledger', (dated('event_date'), SOURCE, column('description', 'Description'),
                                         money('debit', 'Debit'), money('credit', 'Credit'),
                                         money('running_balance', 'Running balance'))),
    'financial-summary': ('Financial Summary', (column('period_label', 'Period'), money('income', 'Income'),
                                                money('product_cost', 'Cost of goods sold'),
                                                money('other_expenses', 'Other expenses'),
                                                money('profit_loss', 'Net profit / loss'))),
    'sales': ('Posted Sales Register', (dated('posted_date'), dated('invoice_date', 'Invoice date'),
                                        column('sale_number', 'Invoice'), column('customer_name', 'Customer'),
                                        quantity('product_count', 'Product lines'), column('sale_status', 'Current status'),
                                        money('sale_total', 'Invoice total'))),
}

SUMMARY = {
    'total_outstanding': 'Total outstanding', 'advances': 'Advances (shown separately)',
    'value': 'Total FIFO value', 'ledger_value': 'Inventory ledger balance',
    'total_quantity': 'Total base units', 'total_cost': 'Net cost change',
    'expired_awaiting_disposal': 'Expired units awaiting disposal',
    'expired_awaiting_disposal_cost': 'Cost of expired stock awaiting disposal',
    'recognized_write_off_quantity': 'Recognized write-off units',
    'recognized_write_off_cost': 'Recognized write-off cost',
}
ACTIVITY_TOTALS = {'sales-summary': 'Net sales', 'daily-sales': 'Net sales',
                   'money-received': 'Net receipts', 'expenses': 'Total expenses',
                   'purchase-summary': 'Net posted purchases'}
QUANTITY_TOTALS = {'total_quantity', 'expired_awaiting_disposal', 'recognized_write_off_quantity'}
LABELS = {'asset': 'Assets', 'liability': 'Liabilities', 'equity': 'Equity', 'expense': 'Expense',
          'income': 'Income', 'product_cost': 'Cost of goods sold', 'other_expenses': 'Other expenses',
          'due_date_not_set': 'No due date', 'awaiting_expiry': 'Awaiting expiry'}


def human(value):
    return LABELS.get(value, value.replace('_', ' ').capitalize())


def summary_lines(name, data):
    def item(label, value, kind='money', emphasis=False):
        return {'label': label, 'value': decimal_text(Decimal(value)), 'kind': kind, 'emphasis': emphasis}

    if name in ('profit-loss', 'sales-summary', 'financial-summary'):
        metrics, totals = data['profit_metrics'], data['totals']
        lines = [item('Net sales', data.get('total', metrics['net_sales'])),
                 item('Cost of goods sold', totals['product_cost']),
                 item('Gross profit / loss', metrics['gross_profit'], emphasis=True),
                 item('Other income', metrics['other_income']), item('Other expenses', totals['other_expenses']),
                 item('Net profit / loss', totals['profit_loss'], emphasis=True)]
        if name == 'financial-summary':
            lines.insert(4, item('Total income', totals['income']))
        return lines
    if name == 'balance-sheet':
        equity = Decimal(data['equity']) + Decimal(data['current_earnings'])
        return [item('Total assets', data['assets'], emphasis=True), item('Total liabilities', data['liabilities']),
                item('Posted equity balances', data['equity']), item('Accumulated earnings', data['current_earnings']),
                item('Total equity including earnings', str(equity)),
                item('Total liabilities and equity', str(Decimal(data['liabilities']) + equity), emphasis=True)]
    if name in ('trial-balance', 'general-ledger'):
        result = [item('Total debit', data['total_debit']), item('Total credit', data['total_credit'])]
        if name == 'general-ledger':
            result.insert(0, item('Opening balance', data['opening_balance']))
            result.append(item('Closing balance', data['closing_balance'], emphasis=True))
        return result
    result = []
    if 'total' in data:
        result.append(item(ACTIVITY_TOTALS[name], data['total'], emphasis=True))
    for key, label in SUMMARY.items():
        if data.get(key) is not None:
            if name == 'best-sellers':
                # Ranked rows show net units sold, while the movement totals use the opposite sign.
                label = {'total_quantity': 'Net units sold', 'total_cost': 'Net cost of units sold'}[key]
                value = str(-Decimal(data[key]))
            else:
                value = data[key]
                if key == 'total_quantity' and name in ('stock-sold', 'stock-movements', 'wastage-loss'):
                    label = 'Net stock change (base units)'
            result.append(item(label, value, 'quantity' if key in QUANTITY_TOTALS else 'money',
                               emphasis=key in ('total_outstanding', 'value')))
    result.extend(item(human(key), value) for key, value in data.get('buckets', {}).items())
    return result


def build_document(business, name, data):
    title, columns = LAYOUTS[name]
    as_of, start, end = (data.get(key) for key in ('as_of', 'start_date', 'end_date'))
    if start and (end or as_of):
        period = f'{start} to {end or as_of} (inclusive)'
    else:
        period = f'As of {as_of}'
    filters = list(data.get('document_filters', []))
    if data.get('account'):
        account = data['account']
        side = 'credit' if account['type'] in ('liability', 'equity', 'income') else 'debit'
        filters.extend([['Account', f"{account['display_code']} · {account['name']}"], ['Normal balance', side.capitalize()]])
    if name == 'financial-summary':
        filters.append(['Grouping', {'day': 'Daily', 'month': 'Monthly', 'year': 'Yearly'}[data['group_by']]])
    notices = []
    if data.get('available') is False:
        notices.append(data['reason'])
    if data.get('reconciled') is False:
        notices.append('Reconciliation difference found. Review the underlying records before using these totals.')

    records = []
    for index, row in enumerate(data.get('rows', [])):
        if name == 'financial-summary' and not row['has_activity']:
            continue
        values = []
        for spec in columns:
            key = spec['key']
            if key == 'document_reference':
                value = row.get('document_number') or row.get('sale_number') or row.get('source_id') or row.get('reference_id')
            elif key == 'period_label':
                value = row['period'][:{'day': 10, 'month': 7, 'year': 4}[data['group_by']]]
            else:
                value = row.get(key)
            if value and key in ('type', 'source_type', 'document_type', 'bucket', 'status', 'sale_status'):
                value = human(value)
            if value is not None and spec['kind'] in ('money', 'quantity'):
                value = decimal_text(Decimal(value))
            values.append(value)
        record = {'index': index, 'values': values}
        if name == 'balance-sheet':
            record['group'] = human(row['type'])
        records.append(record)
    return {'business': business.name, 'title': title, 'period': period, 'issued_on': business_today(business).isoformat(),
            'currency': 'BDT' if name != 'current-stock' else None,
            'filters': filters, 'notices': notices, 'columns': columns, 'records': records,
            'summary': summary_lines(name, data), 'section': {
                'profit-loss': 'Account breakdown', 'balance-sheet': 'Account balances by section',
                'trial-balance': 'Account balances', 'general-ledger': 'Ledger entries',
                'financial-summary': 'Periods with activity',
            }.get(name, 'Detail')}


def report_response(request, business, name, data, export_format=None, *, raw=False):
    if raw or (not export_format and request.GET.get('view') != 'document'):
        return JsonResponse(data)
    document = build_document(business, name, data)
    if not export_format:
        logo = report_logo(business.logo)
        document['logo'] = f"data:image/png;base64,{b64encode(logo).decode('ascii')}" if logo else None
        return JsonResponse({**data, 'document': document})
    if data.get('available') is False:
        return error('report_unavailable', data['reason'], 422)
    date_key = data.get('as_of') or data['end_date']
    if data.get('start_date') and data['start_date'] != date_key:
        date_key = f"{data['start_date']}-to-{date_key}"
    reference = re.sub(r'[^a-zA-Z0-9_-]+', '-', (data.get('account') or {}).get('display_code', '')).strip('-')
    filename = '-'.join(part for part in (name, reference, date_key) if part)
    return ReportDownload(document, f'{filename}.{export_format}', export_format, business.logo)
