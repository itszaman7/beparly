import type { Account } from '@/services/api';

export function workspaceAccess(account?: Account | null) {
  const owner = account?.role === 'owner';
  const legacy = !!account && account.uses_legacy_access !== false;
  const has = (grant: string) => owner || !!account?.permissions?.includes(grant);
  const group = (prefix: string) => owner || !!account?.permissions?.some(grant => grant.startsWith(prefix + '.'));
  const legacyPurchases = legacy && !!account?.can_manage_purchases;
  return {
    owner, has,
    sales: legacy || has('sales.view_own') || has('sales.view_all'),
    checkout: legacy || has('sales.post'),
    quotations: legacy || has('quotations.view'),
    purchases: legacyPurchases || has('purchases.view'),
    draftPurchase: legacyPurchases || has('purchases.draft'),
    suppliers: legacyPurchases || has('purchases.suppliers_view'),
    contacts: has('contacts.customer_view') || has('contacts.supplier_view') || has('contacts.customer_create') || has('contacts.supplier_create'),
    editSupplier: legacyPurchases || has('purchases.suppliers_edit'),
    paySupplier: legacyPurchases || has('purchases.payment'),
    draftQuotation: legacy || has('quotations.draft'),
    stockAction: (action: string) => legacy || has('stock.' + action),
    products: legacy || group('catalog'),
    createProduct: legacy || has('catalog.create'),
    editProduct: legacy || has('catalog.edit') || has('catalog.variants'),
    stock: legacy || group('stock'),
    money: group('money'),
    reports: group('reports') || has('dues.customer_view') || has('dues.supplier_view'),
    team: group('team'),
    media: legacy || has('media.view') || has('media.upload'),
    imports: ['catalog.create', 'catalog.categories', 'catalog.variants', 'catalog.packaging',
      'contacts.customer_create', 'contacts.supplier_create', 'stock.locations'].some(has),
  };
}
