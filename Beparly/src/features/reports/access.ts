import type { Account } from '@/services/api';

export function canReadReport(account: Account | null | undefined, name: string) {
  if (account?.role === 'owner') return true;
  const permission = ['sales', 'daily-sales', 'stock-sold', 'best-sellers'].includes(name) ? 'reports.sales'
    : name === 'customer-dues' ? 'dues.customer_view'
      : name === 'supplier-dues' ? 'dues.supplier_view'
        : name === 'current-stock' ? 'reports.stock'
      : name === 'purchase-summary' ? 'reports.purchases' : 'reports.financial';
  return !!account?.permissions?.includes(permission);
}
