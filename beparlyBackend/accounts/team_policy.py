from django.core.exceptions import PermissionDenied

from .models import BusinessMember


TEAM_SUSPEND = 'team.suspend'
TEAM_ASSIGN = 'team.assign'
TEAM_VIEW = 'team.view'
TEAM_INVITE = 'team.invite'
TEAM_PHONE = 'team.change_phone'
MONEY_BALANCES = 'money.balances'
MONEY_HISTORY = 'money.history'
SALES_VIEW_OWN = 'sales.view_own'
SALES_VIEW_ALL = 'sales.view_all'
SALES_POST = 'sales.post'
SALES_CHECKOUT_PAYMENT = 'sales.checkout_payment'
SALES_COLLECT = 'sales.collect'
SALES_REFUND = 'sales.refund'
SALES_CANCEL = 'sales.cancel'
SALES_CREDIT = 'sales.credit'
SALES_RECEIVE = 'sales.receive_return'
SALES_DISPOSITION = 'sales.return_disposition'
SALES_DISCOUNT = 'sales.discount'
SALES_PRICE_OVERRIDE = 'sales.price_override'
SALES_NOTES = 'sales.notes'
STOCK_LOCATIONS = 'stock.locations'
STOCK_RECEIVE = 'stock.receive'
STOCK_TRANSFER = 'stock.transfer'
STOCK_ADJUST = 'stock.adjust'
STOCK_WASTE = 'stock.waste'
STOCK_TRACKING = 'stock.tracking'
STOCK_VIEW = 'stock.view'
STOCK_MOVEMENTS = 'stock.movements'
STOCK_PERMISSIONS = {STOCK_LOCATIONS, STOCK_RECEIVE, STOCK_TRANSFER, STOCK_ADJUST, STOCK_WASTE, STOCK_TRACKING,
                     STOCK_VIEW, STOCK_MOVEMENTS}
PURCHASE_VIEW = 'purchases.view'
PURCHASE_PERMISSIONS = {
    PURCHASE_VIEW, 'purchases.draft', 'purchases.complete', 'purchases.cancel', 'purchases.payment',
    'purchases.notes', 'purchases.print', 'purchases.share', 'purchases.suppliers_view', 'purchases.suppliers_edit',
}
QUOTATION_PERMISSIONS = {
    'quotations.view', 'quotations.draft', 'quotations.issue', 'quotations.status',
    'quotations.duplicate', 'quotations.convert', 'quotations.print', 'quotations.share',
}
MONEY_WRITE_BY_KIND = {
    'owner_contribution': 'money.in', 'customer_advance': 'money.in', 'other_income': 'money.in',
    'supplier_advance_refund': 'money.in',
    'owner_drawing': 'money.out', 'supplier_advance': 'money.out', 'customer_advance_refund': 'money.out',
    'expense': 'money.expense', 'transfer': 'money.transfer',
}
ACCOUNTING_PERMISSIONS = {
    'money.manage_accounts', 'money.manage_categories', 'money.reverse', 'money.ledger',
    'reports.financial', 'reports.sales', 'reports.stock', 'reports.purchases',
    'dues.customer_view', 'dues.supplier_view', 'dues.customer_reschedule', 'dues.supplier_reschedule',
} | set(MONEY_WRITE_BY_KIND.values())
CATALOG_PERMISSIONS = {
    'catalog.create', 'catalog.edit', 'catalog.categories', 'catalog.variants',
    'catalog.packaging', 'catalog.batches', 'catalog.barcode', 'catalog.view', 'catalog.cost',
    'catalog.prices', 'catalog.archive', 'catalog.print', 'catalog.share',
}
MEDIA_PERMISSIONS = {'media.view', 'media.upload', 'media.delete', 'media.attach'}
SETTINGS_PERMISSIONS = {'audit.view', 'settings.business', 'settings.print', 'settings.inventory'}
CONTACT_PERMISSIONS = {
    f'contacts.{role}_{action}'
    for role in ('customer', 'supplier')
    for action in ('view', 'create', 'edit', 'statement')
}
ATTACHMENT_PERMISSIONS = {'attachments.view', 'attachments.upload'}
SALES_PRINT = 'sales.print'
SALES_SHARE = 'sales.share'
PERMISSIONS = {
    TEAM_SUSPEND, TEAM_ASSIGN, TEAM_VIEW, TEAM_INVITE, TEAM_PHONE, MONEY_BALANCES, MONEY_HISTORY,
    SALES_VIEW_OWN, SALES_VIEW_ALL,
    SALES_POST, SALES_PRINT, SALES_SHARE, SALES_CHECKOUT_PAYMENT, SALES_DISCOUNT, SALES_COLLECT, SALES_REFUND,
    SALES_PRICE_OVERRIDE, SALES_NOTES,
    SALES_CANCEL, SALES_CREDIT, SALES_RECEIVE, SALES_DISPOSITION,
} | STOCK_PERMISSIONS | PURCHASE_PERMISSIONS | QUOTATION_PERMISSIONS | ACCOUNTING_PERMISSIONS | CATALOG_PERMISSIONS | MEDIA_PERMISSIONS | SETTINGS_PERMISSIONS | CONTACT_PERMISSIONS | ATTACHMENT_PERMISSIONS


def allows(member, permission):
    if not member.is_active:
        return False
    if member.role == BusinessMember.OWNER:
        return True
    role = member.team_role
    return bool(role and role.business_id == member.business_id and permission in role.permissions)


def allows_stock(member, permission, legacy_flag='can_post_stock'):
    if allows(member, permission):
        return True
    return uses_legacy_access(member) and getattr(member, legacy_flag)


def uses_legacy_access(member):
    role = member.team_role
    return role is None or (role.business_id == member.business_id and role.preserves_legacy_access)


def uses_grants(member, permissions):
    return member.role != BusinessMember.OWNER and any(allows(member, grant) for grant in permissions)


def can_delegate_role(actor, role):
    if not role or role.business_id != actor.business_id:
        return False
    if actor.role == BusinessMember.OWNER:
        return True
    if role.preserves_legacy_access:
        return False
    return all(allows(actor, grant) or (grant == SALES_VIEW_OWN and allows(actor, SALES_VIEW_ALL))
               for grant in role.permissions)


def can_manage_employee(actor, target):
    if target.role != BusinessMember.EMPLOYEE or actor.user_id == target.user_id:
        return False
    if actor.role == BusinessMember.OWNER:
        return True
    return can_delegate_role(actor, target.team_role)


def assigned_shop_for(business_id, actor):
    return BusinessMember.objects.filter(
        business_id=business_id, user=actor, role=BusinessMember.EMPLOYEE, is_active=True,
    ).values_list('assigned_shop_id', flat=True).first()


class AssignedShopDenied(PermissionDenied):
    pass


def require_assigned_shop(assigned_shop_id, location_id):
    if assigned_shop_id is not None and assigned_shop_id != location_id:
        raise AssignedShopDenied('This entry must use your assigned shop.')
