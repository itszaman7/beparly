import { useLocalSearchParams } from 'expo-router';

import { MoneyInScreen } from '@/features/money/money-in';
import { ExpenseScreen } from '@/features/money/expense';
import { MoneyForm } from '@/features/money/money-ui';
import { useAuth } from '@/features/auth/auth-context';

export default function NewMoneyScreen() {
  const { flow } = useLocalSearchParams<{ flow?: string }>();
  const { session } = useAuth();
  if (session?.account?.role === 'employee') return <MoneyForm />;
  return flow === 'expense' ? <ExpenseScreen /> : flow === 'out' || flow === 'transfer' ? <MoneyForm /> : <MoneyInScreen />;
}
