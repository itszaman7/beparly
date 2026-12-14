import type { MoneyAccount } from '@/services/api';

export function checkoutAccounts(accounts: MoneyAccount[], locationId: number | null, chosenId?: string) {
  const available = accounts.filter((account) => account.is_active
    && (account.kind !== 'cash' || (locationId !== null && account.shop_id === locationId)));
  const selected = available.find((account) => account.id === chosenId)
    ?? available.find((account) => account.kind === 'cash');
  return { available, selected };
}
