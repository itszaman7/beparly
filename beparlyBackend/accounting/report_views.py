"""Owner-only, business-scoped report queries. Posted journals are the financial source."""
from datetime import datetime, time, timedelta
from decimal import Decimal
import json
from uuid import UUID
from zoneinfo import ZoneInfo

from django.db.models import OuterRef, Q, Subquery, Sum
from django.http import JsonResponse
from django.utils import timezone

from accounts.views import error
from purchases.models import Purchase
from stockkeeper.models import CostLayer, StockBalance, StockLocation, StockMovement
from stockkeeper.services import business_today
from .models import JournalEntry, JournalLine, LedgerAccount
from .reports import financial_summary
from .report_account_codes import display_account_code, find_display_account
from .report_documents import ReportPage, report_response
from .sale_reports import add_sale_previews_to_entries, add_sale_previews_to_movements
from .services import AccountingError
from .formatting import decimal_text
from .views import owner, parse_date

ZERO = Decimal('0')
ACTIVITY = {'sales-summary', 'daily-sales', 'money-received', 'expenses', 'purchase-summary'}
INVENTORY = {'stock-sold', 'best-sellers', 'current-stock', 'stock-valuation',
             'wastage-loss', 'expiry', 'stock-movements'}
STATEMENTS = {'profit-loss', 'balance-sheet', 'trial-balance', 'general-ledger'}


def total(query, field):
    return query.aggregate(value=Sum(field))['value'] or ZERO


def dates(request, business, *, balance=False):
    today = business_today(business)
    if balance:
        cutoff = parse_date(request.GET.get('as_of')) or today
        return None, cutoff
    start = parse_date(request.GET.get('start_date'))
    end = parse_date(request.GET.get('end_date'))
    if start is None and end is None:
        start, end = today.replace(day=1), today
    if start is None or end is None or start > end or (end - start).days > 3660:
        raise AccountingError('Choose a valid date range of 10 years or less.')
    return start, end


def page(request):
    try:
        value = int(request.GET.get('page', '1'))
        if not 1 <= value <= 100000:
            raise ValueError
        return value
    except ValueError:
        raise AccountingError('Choose a valid page.') from None


def paged(query, window, serializer):
    rows = list(window.select(query))
    return window.result([serializer(row) for row in window.visible(rows)], rows)


def entry_references(detail, entries, business):
    # Keep source lookups bounded on full exports as well as interactive pages.
    for start in range(0, len(entries), 250):
        batch = entries[start:start + 250]
        rows = detail[start:start + 250]
        add_sale_previews_to_entries(rows, batch, business)
        purchase_ids = [(entry.reverses or entry).source_id for entry in batch
                        if (entry.reverses or entry).source_type == 'purchase']
        ids = []
        for value in purchase_ids:
            try:
                ids.append(UUID(value))
            except ValueError:
                continue
        purchases = {str(pk): number for pk, number in
                     Purchase.objects.filter(business=business, pk__in=ids).values_list('pk', 'number')}
        for row, entry in zip(rows, batch):
            original = entry.reverses or entry
            if original.source_type == 'purchase' and original.source_id in purchases:
                row['document_number'] = purchases[original.source_id]


def local_window(business, start, end):
    zone = ZoneInfo(business.timezone)
    return (datetime.combine(start, time.min, zone),
            datetime.combine(end + timedelta(days=1), time.min, zone))


def account_sums(business, cutoff):
    lines = (JournalLine.objects.filter(entry__business=business, entry__event_date__lte=cutoff)
             .values('account_id', 'account__code', 'account__name', 'account__type')
             .annotate(debit=Sum('debit'), credit=Sum('credit'))
             .order_by('account__code'))
    return [{'id': row['account__code'], 'name': row['account__name'],
             'display_code': display_account_code(row['account__code'], row['account_id']),
             'type': row['account__type'], 'debit': row['debit'] or ZERO,
             'credit': row['credit'] or ZERO} for row in lines]


def statement(request, business, name, cutoff, start, window):
    rows = account_sums(business, cutoff) if name != 'profit-loss' else []
    debit = sum((r['debit'] for r in rows), ZERO)
    credit = sum((r['credit'] for r in rows), ZERO)
    if name == 'trial-balance':
        result = []
        for row in rows:
            net = row['debit'] - row['credit']
            result.append({'id': row['id'], 'display_code': row['display_code'], 'name': row['name'], 'type': row['type'],
                           'debit': decimal_text(max(net, ZERO)), 'credit': decimal_text(max(-net, ZERO))})
        selected = window.select(result)
        return {'as_of': cutoff.isoformat(), **window.result(window.visible(selected), selected),
                'total_debit': decimal_text(sum((Decimal(r['debit']) for r in result), ZERO)),
                'total_credit': decimal_text(sum((Decimal(r['credit']) for r in result), ZERO)),
                'reconciled': debit == credit}
    if name == 'balance-sheet':
        groups = {'asset': [], 'liability': [], 'equity': []}
        earnings = ZERO
        for row in rows:
            net = row['debit'] - row['credit']
            if row['type'] in groups:
                value = net if row['type'] == 'asset' else -net
                groups[row['type']].append({'id': row['id'], 'display_code': row['display_code'],
                                            'name': row['name'], 'amount': decimal_text(value)})
            elif row['type'] == 'income':
                earnings -= net
            else:
                earnings -= net
        assets = sum((Decimal(r['amount']) for r in groups['asset']), ZERO)
        liabilities = sum((Decimal(r['amount']) for r in groups['liability']), ZERO)
        equity = sum((Decimal(r['amount']) for r in groups['equity']), ZERO)
        ordered = [dict(item, type=kind) for kind, items in groups.items() for item in items]
        selected = window.select(ordered)
        return {'as_of': cutoff.isoformat(), **window.result(window.visible(selected), selected),
                'current_earnings': decimal_text(earnings), 'assets': decimal_text(assets),
                'liabilities': decimal_text(liabilities), 'equity': decimal_text(equity),
                'reconciled': debit == credit and assets == liabilities + equity + earnings}
    if name == 'profit-loss':
        response = financial_summary(request, business.pk, raw=True)
        # The same date range and journal calculation are the statement's source.
        data = json.loads(response.content)
        data['reconciled'] = (Decimal(data['totals']['income']) -
                              Decimal(data['totals']['product_cost']) -
                              Decimal(data['totals']['other_expenses']) ==
                              Decimal(data['totals']['profit_loss']))
        expenses = data['breakdown']['expenses']
        if window.size is None or request.GET.get('view') == 'document':
            expenses = sorted(expenses, key=lambda row: row['type'] != 'product_cost')
        details = data['breakdown']['income'] + expenses
        selected = window.select(details)
        data.update(window.result(window.visible(selected), selected))
        return data
    account_code = request.GET.get('account_code', '')
    accounts = LedgerAccount.objects.filter(business=business)
    account = accounts.filter(code=account_code).first() or find_display_account(accounts, account_code)
    if not account:
        raise AccountingError('Choose an account in this business.')
    normal_credit = account.type in ('liability', 'equity', 'income')
    lines = JournalLine.objects.filter(account=account, entry__business=business, entry__event_date__lte=cutoff)
    opening_lines = lines.filter(entry__event_date__lt=start).aggregate(debit=Sum('debit'), credit=Sum('credit')) if start else {'debit': ZERO, 'credit': ZERO}
    opening_raw = (opening_lines['credit'] or ZERO) - (opening_lines['debit'] or ZERO) if normal_credit else (opening_lines['debit'] or ZERO) - (opening_lines['credit'] or ZERO)
    period = lines.filter(entry__event_date__gte=start) if start else lines
    sums = period.aggregate(debit=Sum('debit'), credit=Sum('credit'))
    period_debit, period_credit = sums['debit'] or ZERO, sums['credit'] or ZERO
    offset = window.offset
    ordered = period.select_related('entry', 'entry__reverses').order_by('entry__event_date', 'entry__created_at', 'entry_id', 'pk')
    prior = period.filter(pk__in=Subquery(ordered.values('pk')[:offset])).aggregate(debit=Sum('debit'), credit=Sum('credit')) if offset else {'debit': ZERO, 'credit': ZERO}
    running = opening_raw + (((prior['credit'] or ZERO) - (prior['debit'] or ZERO)) if normal_credit else
                             ((prior['debit'] or ZERO) - (prior['credit'] or ZERO)))
    selected = list(window.select(ordered))
    visible = window.visible(selected)
    detail = []
    for line in visible:
        running += (line.credit - line.debit) if normal_credit else (line.debit - line.credit)
        entry = line.entry
        detail.append({'id': line.pk, 'journal_id': str(entry.pk), 'event_date': entry.event_date.isoformat(),
                       'source_type': entry.source_type, 'source_id': entry.source_id,
                       'description': entry.description, 'debit': decimal_text(line.debit), 'credit': decimal_text(line.credit),
                       'running_balance': decimal_text(running)})
    entry_references(detail, [line.entry for line in visible], business)
    closing = opening_raw + ((period_credit - period_debit) if normal_credit else (period_debit - period_credit))
    return {'as_of': cutoff.isoformat(), 'start_date': start.isoformat() if start else None,
            'account': {'id': account.code, 'name': account.name, 'type': account.type,
                        'display_code': display_account_code(account.code, account.pk)},
            'opening_balance': decimal_text(opening_raw), 'total_debit': decimal_text(period_debit),
            'total_credit': decimal_text(period_credit), 'closing_balance': decimal_text(closing),
            **window.result(detail, selected),
            'reconciled': debit == credit}


def activity(request, business, name, start, end, window):
    base = JournalLine.objects.filter(entry__business=business, entry__event_date__range=(start, end))
    if name in ('sales-summary', 'daily-sales'):
        lines = base.filter(account__type='income').filter(
            Q(entry__source_type__in=('sale', 'sale_return')) |
            Q(entry__source_type='reversal', entry__reverses__source_type__in=('sale', 'sale_return')))
        sign = -1
    elif name == 'money-received':
        lines = base.filter(account__moneyaccount__isnull=False).filter(
            Q(entry__source_type__in=('sale_collection', 'sale_refund', 'sale_return_refund')) |
            Q(entry__source_type='money', entry__moneytransaction__kind__in=('other_income', 'customer_advance', 'customer_advance_refund')) |
            Q(entry__source_type='supplier_operation', entry__supplieroperation__kind__in=('advance_refund', 'payment_refund')) |
            Q(entry__source_type='asset_sale') |
            Q(entry__source_type='reversal', entry__reverses__source_type__in=('sale_collection', 'asset_sale')) |
            Q(entry__source_type='reversal', entry__reverses__source_type='money',
              entry__reverses__moneytransaction__kind__in=('other_income', 'customer_advance', 'customer_advance_refund')))
        sign = 1
    elif name == 'expenses':
        lines = base.filter(account__type='expense').exclude(account__code='COGS')
        sign = 1
    else:
        lines = base.filter(account__code='INVENTORY').filter(
            Q(entry__source_type='purchase') |
            Q(entry__source_type='reversal', entry__reverses__source_type='purchase'))
        sign = 1
    sums = lines.aggregate(debit=Sum('debit'), credit=Sum('credit'))
    debit, credit = sums['debit'], sums['credit']
    amount = (debit or ZERO) - (credit or ZERO) if sign == 1 else (credit or ZERO) - (debit or ZERO)
    if name == 'daily-sales':
        day_rows = (lines.values('entry__event_date').annotate(debit=Sum('debit'), credit=Sum('credit'))
                    .order_by('-entry__event_date'))
        result = paged(day_rows, window, lambda row: {'date': row['entry__event_date'].isoformat(),
            'amount': decimal_text((row['credit'] - row['debit']) if sign == -1 else (row['debit'] - row['credit']))})
    else:
        entries = (JournalEntry.objects.filter(pk__in=lines.values('entry_id'))
                   .select_related('reverses').order_by('-event_date', '-created_at', '-pk'))
        amounts = (lines.filter(entry_id=OuterRef('pk')).order_by().values('entry_id')
                   .annotate(debit_total=Sum('debit'), credit_total=Sum('credit')))
        entries = entries.annotate(report_debit=Subquery(amounts.values('debit_total')),
                                   report_credit=Subquery(amounts.values('credit_total')))
        selected = list(window.select(entries))
        visible = window.visible(selected)
        detail = [ {'id': str(entry.pk), 'source_type': entry.source_type,
            'source_id': entry.source_id, 'date': entry.event_date.isoformat(), 'description': entry.description,
            'amount': decimal_text((entry.report_debit - entry.report_credit) * sign)} for entry in visible]
        entry_references(detail, visible, business)
        result = window.result(detail, selected)
    response = {'start_date': start.isoformat(), 'end_date': end.isoformat(), 'total': decimal_text(amount), **result}
    if name == 'sales-summary':
        summary = json.loads(financial_summary(request, business.pk, raw=True).content)
        response['profit_metrics'] = summary['profit_metrics']
        response['totals'] = summary['totals']
        response['reconciled'] = Decimal(summary['profit_metrics']['net_sales']) == amount
    return response


def inventory(business, name, start, end, cutoff, location, window):
    movements = StockMovement.objects.filter(business=business)
    balances = StockBalance.objects.filter(business=business)
    layers = CostLayer.objects.filter(business=business)
    if location:
        movements, balances, layers = (query.filter(location=location) for query in (movements, balances, layers))
    if name in ('current-stock', 'stock-valuation', 'expiry'):
        if cutoff != business_today(business):
            return {'as_of': cutoff.isoformat(), 'available': False,
                    'reason': 'Historical stock balances and FIFO cost layers cannot be reconstructed reliably for this date.'}
        if name == 'expiry':
            balances = balances.filter(batch__expires_on__isnull=False, quantity__gt=0)
            expired = balances.filter(batch__expires_on__lt=cutoff)
            _, upper = local_window(business, cutoff, cutoff)
            recognized = StockMovement.objects.filter(business=business, type='waste',
                batch__expires_on__lt=cutoff, created_at__lt=upper)
            if location:
                recognized = recognized.filter(location=location)
            expired_layers = layers.filter(batch__expires_on__lt=cutoff)
            return {'as_of': cutoff.isoformat(), 'expired_awaiting_disposal': decimal_text(total(expired, 'quantity')),
                    'expired_awaiting_disposal_cost': decimal_text(sum((layer.remaining_quantity * layer.unit_cost for layer in expired_layers), ZERO)),
                    'recognized_write_off_quantity': decimal_text(-total(recognized, 'quantity_change')),
                    'recognized_write_off_cost': decimal_text(-total(recognized, 'inventory_cost')),
                    **paged(balances.select_related('product', 'variant', 'batch', 'location').order_by('batch__expires_on', 'pk'), window,
                        lambda row: {'id': row.pk, 'product_id': row.product_id, 'variant_id': row.variant_id,
                            'name': row.product.name, 'variant': row.variant.label, 'location': row.location.name,
                            'expires_on': row.batch.expires_on.isoformat(), 'quantity': decimal_text(row.quantity),
                            'status': 'expired' if row.batch.expires_on < cutoff else 'awaiting_expiry'})}
        quantities = balances.values('product_id', 'variant_id', 'product__name', 'variant__label').annotate(quantity=Sum('quantity')).order_by('product__name', 'variant__label', 'product_id', 'variant_id')
        result = paged(quantities, window, lambda row: {'product_id': row['product_id'], 'variant_id': row['variant_id'],
            'name': row['product__name'], 'variant': row['variant__label'], 'quantity': decimal_text(row['quantity'])})
        result.update({'as_of': cutoff.isoformat(), 'total_quantity': decimal_text(total(balances, 'quantity'))})
        if name == 'stock-valuation':
            value = sum((layer.remaining_quantity * layer.unit_cost for layer in layers), ZERO)
            costs = {}
            for layer in layers:
                costs[layer.variant_id] = costs.get(layer.variant_id, ZERO) + layer.remaining_quantity * layer.unit_cost
            for row in result['rows']:
                row['value'] = decimal_text(costs.get(row['variant_id'], ZERO))
            ledger_value = total(JournalLine.objects.filter(entry__business=business, entry__event_date__lte=cutoff,
                account__code='INVENTORY'), 'debit') - total(JournalLine.objects.filter(entry__business=business,
                entry__event_date__lte=cutoff, account__code='INVENTORY'), 'credit')
            layer_quantity = sum((layer.remaining_quantity for layer in layers), ZERO)
            result.update({'available': True, 'value': decimal_text(value), 'ledger_value': decimal_text(ledger_value) if not location else None,
                           'reconciled': value == ledger_value and layer_quantity == total(balances, 'quantity') if not location else
                               layer_quantity == total(balances, 'quantity')})
        return result
    lower, upper = local_window(business, start, end)
    movements = movements.filter(created_at__gte=lower, created_at__lt=upper)
    if name in ('stock-sold', 'best-sellers'):
        movements = movements.filter(type__in=('sale', 'sale_return', 'sale_cancellation'))
    elif name == 'wastage-loss':
        movements = movements.filter(type__in=('waste', 'adjustment'))
    if name == 'best-sellers':
        grouped = (movements.values('product_id', 'variant_id', 'product__name', 'variant__label')
                   .annotate(quantity=Sum('quantity_change'), cost=Sum('inventory_cost')).order_by('quantity', 'product__name', 'product_id', 'variant_id'))
        result = paged(grouped, window, lambda row: {'product_id': row['product_id'], 'variant_id': row['variant_id'],
            'name': row['product__name'], 'variant': row['variant__label'],
            'quantity': decimal_text(-row['quantity']), 'cost': decimal_text(-row['cost'])})
    else:
        selected = list(window.select(movements.select_related('product', 'variant', 'location').order_by('-created_at', '-pk')))
        visible = window.visible(selected)
        detail = [{'id': str(row.pk), 'product_id': row.product_id, 'variant_id': row.variant_id,
                'name': row.product.name, 'variant': row.variant.label, 'location': row.location.name,
                'date': timezone.localtime(row.created_at, ZoneInfo(business.timezone)).date().isoformat(),
                'type': row.type, 'reference_id': str(row.reference_id),
                'quantity': decimal_text(row.quantity_change), 'cost': decimal_text(row.inventory_cost)} for row in visible]
        for offset in range(0, len(visible), 250):
            add_sale_previews_to_movements(detail[offset:offset + 250], visible[offset:offset + 250], business)
        result = window.result(detail, selected)
    result.update({'start_date': start.isoformat(), 'end_date': end.isoformat(),
                   'total_quantity': decimal_text(total(movements, 'quantity_change')),
                   'total_cost': decimal_text(total(movements, 'inventory_cost'))})
    return result


def report(request, business_id, name, export_format=None):
    if request.method != 'GET':
        return error('method_not_allowed', 'Use GET.', 405)
    permission = 'reports.financial'
    if name in {'daily-sales', 'stock-sold', 'best-sellers'}:
        permission = 'reports.sales'
    elif name == 'current-stock':
        permission = 'reports.stock'
    elif name == 'purchase-summary':
        permission = 'reports.purchases'
    member, problem = owner(request, business_id, permission)
    if problem:
        return problem
    if name not in ACTIVITY | INVENTORY | STATEMENTS:
        return error('not_found', 'Report not found.', 404)
    try:
        window = ReportPage(size=None) if export_format else ReportPage(page(request))
        if name in ('sales-summary', 'profit-loss') and request.GET.get('group_by', 'day') not in ('day', 'month', 'year'):
            raise AccountingError('Choose day, month or year grouping.')
        is_balance = name in ('current-stock', 'stock-valuation', 'expiry', 'balance-sheet', 'trial-balance')
        if name == 'general-ledger':
            start = parse_date(request.GET.get('start_date'))
            end = parse_date(request.GET.get('as_of')) or business_today(member.business)
            if start and start > end:
                raise AccountingError('Start date cannot be after cutoff.')
        else:
            start, end = dates(request, member.business, balance=is_balance)
        location = None
        if request.GET.get('location_id'):
            if name not in INVENTORY and name not in ('purchase-summary',):
                raise AccountingError('Location filter is unavailable for this report.')
            location = StockLocation.objects.filter(business=member.business, pk=request.GET['location_id']).first()
            if not location:
                raise AccountingError('Choose a location in this business.')
        if name in ACTIVITY:
            if location:
                raise AccountingError('Location filtering is unavailable for journal activity totals.')
            data = activity(request, member.business, name, start, end, window)
        elif name in INVENTORY:
            data = inventory(member.business, name, start, end, end, location, window)
            if export_format or request.GET.get('view') == 'document':
                data['document_filters'] = [['Location', location.name if location else 'All locations']]
        else:
            data = statement(request, member.business, name, end, start, window)
        return report_response(request, member.business, name, data, export_format)
    except (AccountingError, ValueError) as exc:
        return error('invalid_input', str(exc))


def ledger_accounts(request, business_id):
    if request.method != 'GET':
        return error('method_not_allowed', 'Use GET.', 405)
    member, problem = owner(request, business_id, 'reports.financial')
    if problem:
        return problem
    search = request.GET.get('q', '').strip()[:120]
    accounts = LedgerAccount.objects.filter(business=member.business)
    if search:
        display_match = find_display_account(accounts, search)
        matches = Q(code__icontains=search) | Q(name__icontains=search)
        if display_match:
            matches |= Q(pk=display_match.pk)
        accounts = accounts.filter(matches)
    rows = [{'code': account.code, 'name': account.name, 'type': account.type,
             'display_code': display_account_code(account.code, account.pk)}
            for account in accounts.order_by('name', 'code')[:26]]
    return JsonResponse({'accounts': rows[:25], 'more': len(rows) > 25})
