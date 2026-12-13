from django.db import connection, transaction
from django.urls import path
from accounts.views import error

from . import views
from . import attachments
from .reports import financial_summary
from .report_documents import ReportDownload
from .report_views import ledger_accounts, report
from .due_views import due_report, reschedule
from .sale_reports import report_sales


def export_report(request, business_id, name):
    if request.method != 'GET':
        return error('method_not_allowed', 'Use GET.', 405)
    output = request.GET.get('format')
    if output not in ('pdf', 'xlsx'):
        return error('invalid_input', 'Choose PDF or XLSX.', 400)
    # Totals and detail must see the same postings if another device is posting
    # during the download. Release the snapshot before formatting the file.
    set_snapshot = connection.vendor == 'postgresql' and not connection.in_atomic_block
    with transaction.atomic():
        if set_snapshot:
            with connection.cursor() as cursor:
                cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        if name == 'financial-summary':
            result = financial_summary(request, business_id, output)
        elif name == 'sales':
            result = report_sales(request, business_id, output)
        elif name in ('customer-dues', 'supplier-dues'):
            result = due_report(request, business_id, name.removesuffix('-dues'), output)
        else:
            result = report(request, business_id, name, output)
    return result.response() if isinstance(result, ReportDownload) else result

urlpatterns = [
    path('businesses/<int:business_id>/attachments/<str:kind>/<uuid:target_id>/', attachments.collection),
    path('businesses/<int:business_id>/attachments/<str:kind>/<uuid:target_id>/<uuid:attachment_id>/', attachments.download),
    path('businesses/<int:business_id>/reports/financial-summary/', financial_summary),
    path('businesses/<int:business_id>/reports/sales/', report_sales),
    path('businesses/<int:business_id>/reports/ledger-accounts/', ledger_accounts),
    path('businesses/<int:business_id>/reports/<slug:name>/export/', export_report),
    path('businesses/<int:business_id>/reports/<str:kind>-dues/', due_report),
    path('businesses/<int:business_id>/reports/<slug:name>/', report),
    path('businesses/<int:business_id>/dues/<str:kind>/<uuid:document_id>/reschedule/', reschedule),
    path('businesses/<int:business_id>/money/accounts/', views.money_accounts),
    path('businesses/<int:business_id>/money/transactions/', views.money_transactions),
    path('businesses/<int:business_id>/money/expenses/<uuid:transaction_id>/', views.expense_detail),
    path('businesses/<int:business_id>/money/accounts/<str:account_id>/ledger/', views.money_account_ledger),
    path('businesses/<int:business_id>/money/transactions/<uuid:transaction_id>/reverse/', views.reverse_transaction),
    path('businesses/<int:business_id>/money/expense-categories/', views.expense_categories),
    path('businesses/<int:business_id>/money/income-categories/', views.income_categories),
    path('businesses/<int:business_id>/money/income-categories/<int:category_id>/', views.income_category_detail),
    path('businesses/<int:business_id>/contacts/', views.contacts),
    path('businesses/<int:business_id>/contacts/<uuid:contact_id>/', views.contact_detail),
]
