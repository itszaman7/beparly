import { useAuth } from '@/features/auth/auth-context';
import { FinanceHub } from '@/features/hubs/section-hubs';
import { MoneyHome } from '@/features/money/money-ui';

export default function FinanceTab() {
  const { session } = useAuth();
  return session?.account?.role === 'employee' ? <MoneyHome /> : <FinanceHub />;
}
