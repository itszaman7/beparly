"""Sale references shared by report rows and the paginated sale drill-down."""
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db.models import CharField, Exists, OuterRef, Subquery, Value
from django.db.models.functions import Cast, Replace

from accounts.views import error
from products.models import Product, ProductVariant
from sales.models import Sale, SalePayment, SaleReturn, SaleReturnReceipt, SaleReturnDisposition
from stockkeeper.models import StockLocation
from stockkeeper.services import business_today

from .models import Contact, JournalEntry
from .report_documents import ReportPage, report_response
from .services import AccountingError
from .views import owner, parse_date


def sale_preview(sale):
    lines = list(sale.lines.all())
    return {
        'sale_id': str(sale.pk), 'sale_number': sale.invoice_number, 'service_title': sale.service_title,
        'customer_id': str(sale.customer_id) if sale.customer_id else None,
        'customer_name': sale.customer_name_snapshot or (sale.customer.name if sale.customer else 'Walk-in customer'),
        'products': [{'name': line.product_name, 'variant': line.variant_name,
                      'quantity': str(line.quantity), 'unit': line.unit_name}
                     for line in lines[:3]],
        'product_count': len(lines), 'sale_total': str(sale.total),
        'sale_status': sale.status,
    }


def previews(business, sale_ids):
    from uuid import UUID

    ids = []
    for value in sale_ids:
        try:
            ids.append(UUID(str(value)))
        except (ValueError, TypeError, AttributeError):
            # Historic/custom journal source IDs need not be sale UUIDs.
            continue
    return {str(sale.pk): sale_preview(sale) for sale in
            Sale.objects.filter(business=business, pk__in=ids).select_related('customer').prefetch_related('lines')}


def entry_sale_ids(business, entries):
    """Resolve journals for sales, returns, collections and their reversals in batches."""
    result = {}
    returns = {}
    payments = []
    receipts = {}
    dispositions = {}
    for entry in entries:
        original = entry.reverses if entry.reverses_id else entry
        if original.source_type == 'sale':
            result[str(entry.pk)] = original.source_id
        elif original.source_type == 'sale_return':
            returns[str(entry.pk)] = original.source_id
        elif original.source_type == 'sale_return_receipt':
            receipts[str(entry.pk)] = original.source_id
        elif original.source_type == 'sale_return_disposition':
            dispositions[str(entry.pk)] = original.source_id
        elif original.source_type in ('sale_collection', 'sale_refund', 'sale_return_refund'):
            payments.append((str(entry.pk), original.pk))
    if returns:
        mapping = {str(row.pk): str(row.sale_id) for row in
                   SaleReturn.objects.filter(sale__business=business, pk__in=returns.values())}
        result.update({entry_id: mapping[return_id] for entry_id, return_id in returns.items() if return_id in mapping})
    if payments:
        mapping = {str(row.journal_id): str(row.sale_id) for row in
                   SalePayment.objects.filter(sale__business=business,
                                              journal_id__in=[journal_id for _, journal_id in payments])}
        mapping.update({str(row.refund_journal_id): str(row.sale_id) for row in
                        SaleReturn.objects.filter(sale__business=business,
                                                  refund_journal_id__in=[journal_id for _, journal_id in payments])})
        result.update({entry_id: mapping[str(journal_id)] for entry_id, journal_id in payments
                       if str(journal_id) in mapping})
    if receipts:
        mapping = {str(row.pk): str(row.return_line.sale_return.sale_id) for row in
                   SaleReturnReceipt.objects.filter(business=business, pk__in=receipts.values())
                   .select_related('return_line__sale_return')}
        result.update({entry_id: mapping[receipt_id] for entry_id, receipt_id in receipts.items()
                       if receipt_id in mapping})
    if dispositions:
        mapping = {str(row.pk): str(row.receipt.return_line.sale_return.sale_id) for row in
                   SaleReturnDisposition.objects.filter(business=business, pk__in=dispositions.values())
                   .select_related('receipt__return_line__sale_return')}
        result.update({entry_id: mapping[decision_id] for entry_id, decision_id in dispositions.items()
                       if decision_id in mapping})
    return result


def add_sale_previews_to_entries(rows, entries, business):
    by_entry = entry_sale_ids(business, entries)
    by_sale = previews(business, by_entry.values())
    for row, entry in zip(rows, entries):
        preview = by_sale.get(by_entry.get(str(entry.pk), ''))
        if preview:
            row.update(preview)


def add_sale_previews_to_movements(rows, movements, business):
    by_movement = {}
    return_refs = {}
    for movement in movements:
        if movement.type in ('sale', 'sale_cancellation'):
            by_movement[str(movement.pk)] = str(movement.reference_id)
        elif movement.type == 'sale_return':
            return_refs[str(movement.pk)] = str(movement.reference_id)
    if return_refs:
        mapping = {str(row.pk): str(row.sale_id) for row in
                   SaleReturn.objects.filter(sale__business=business, pk__in=return_refs.values())}
        mapping.update({str(row.pk): str(row.return_line.sale_return.sale_id) for row in
            SaleReturnReceipt.objects.filter(business=business, pk__in=return_refs.values())
            .select_related('return_line__sale_return')})
        mapping.update({str(row.pk): str(row.receipt.return_line.sale_return.sale_id) for row in
            SaleReturnDisposition.objects.filter(business=business, pk__in=return_refs.values())
            .select_related('receipt__return_line__sale_return')})
        by_movement.update({movement_id: mapping[return_id] for movement_id, return_id in return_refs.items()
                            if return_id in mapping})
    by_sale = previews(business, by_movement.values())
    for row, movement in zip(rows, movements):
        preview = by_sale.get(by_movement.get(str(movement.pk), ''))
        if preview:
            row.update(preview)


def report_sales(request, business_id, export_format=None):
    if request.method != 'GET':
        return error('method_not_allowed', 'Use GET.', 405)
    member, problem = owner(request, business_id, 'reports.sales')
    if problem:
        return problem
    try:
        cutoff = parse_date(request.GET.get('as_of'))
        start = parse_date(request.GET.get('start_date'))
        end = parse_date(request.GET.get('end_date'))
        if cutoff and (start or end):
            raise AccountingError('Choose a date range or an as-of date.')
        if cutoff is None:
            today = business_today(member.business)
            if start is None and end is None:
                start, end = today.replace(day=1), today
            if start is None or end is None or start > end or (end - start).days > 3660:
                raise AccountingError('Choose a valid date range of 10 years or less.')
        if export_format:
            window = ReportPage(size=None)
        else:
            try:
                number = int(request.GET.get('page', '1'))
                if not 1 <= number <= 100000:
                    raise ValueError
                window = ReportPage(number, 25)
            except ValueError:
                raise AccountingError('Choose a valid page.') from None
        sales = Sale.objects.filter(business=member.business)
        filters = []
        for field, label, model, field_name, lookup in (
            ('product_id', 'Product', Product, 'name', 'lines__product_id'),
            ('variant_id', 'Variant', ProductVariant, 'label', 'lines__variant_id'),
            ('customer_id', 'Customer', Contact, 'name', 'customer_id'),
            ('location_id', 'Location', StockLocation, 'name', 'location_id'),
        ):
            raw_value = request.GET.get(field)
            if not raw_value:
                continue
            value = int(raw_value) if field == 'location_id' else UUID(raw_value)
            sales = sales.filter(**{lookup: value})
            if export_format or request.GET.get('view') == 'document':
                filter_name = model.objects.filter(business=member.business, pk=value).values_list(field_name, flat=True).first()
                filters.append([label, filter_name or f'Selected {label.lower()}'])
        sale_key = Replace(Cast(OuterRef('pk'), output_field=CharField()), Value('-'), Value(''))
        posting = (JournalEntry.objects.filter(business=member.business, source_type='sale')
                   .annotate(source_key=Replace('source_id', Value('-'), Value('')))
                   .filter(source_key=sale_key))
        if cutoff:
            posting = posting.filter(event_date__lte=cutoff)
        else:
            posting = posting.filter(event_date__range=(start, end))
        # The journal existence check excludes drafts and uses the posting event date.
        sales = (sales.alias(has_posting=Exists(posting)).filter(has_posting=True)
                 .annotate(posted_date=Subquery(posting.values('event_date')[:1])).distinct()
                 .select_related('customer').prefetch_related('lines').order_by('-created_at', '-pk'))
        records = list(window.select(sales))
        detail = [dict(sale_preview(sale), invoice_date=sale.invoice_date.isoformat(),
                       posted_date=sale.posted_date.isoformat()) for sale in window.visible(records)]
        data = {'start_date': start.isoformat() if start else None,
            'end_date': end.isoformat() if end else None,
            'as_of': cutoff.isoformat() if cutoff else None, **window.result(detail, records)}
        if filters:
            data['document_filters'] = filters
        return report_response(request, member.business, 'sales', data, export_format)
    except (AccountingError, ValueError, TypeError, ValidationError) as exc:
        return error('invalid_input', str(exc))
