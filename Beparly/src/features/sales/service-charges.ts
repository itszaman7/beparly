const moneyPattern = /^\d{1,14}(?:\.\d{1,2})?$/;

export function parseServiceAmount(value: string): bigint | null {
  if (!moneyPattern.test(value.trim())) return null;
  const [whole, fraction = ''] = value.trim().split('.');
  return BigInt(whole) * BigInt(100) + BigInt(fraction.padEnd(2, '0'));
}

export function serviceMoney(cents: bigint): string {
  const digits = cents.toString().padStart(3, '0');
  return digits.slice(0, -2) + '.' + digits.slice(-2);
}

export function serviceTotals(amounts: string[], discount: string, type: 'amount' | 'percent') {
  const zero = BigInt(0);
  const subtotal = amounts.reduce((sum, value) => sum + (parseServiceAmount(value) ?? zero), zero);
  const discountInput = parseServiceAmount(discount.trim() || '0');
  const denominator = BigInt(10000);
  const reduction = type === 'amount' ? discountInput ?? zero
    : (subtotal * (discountInput ?? zero) + BigInt(5000)) / denominator;
  return {
    subtotal,
    reduction,
    total: reduction < subtotal ? subtotal - reduction : zero,
    validDiscount: discountInput !== null && (type !== 'percent' || discountInput <= denominator)
      && reduction < subtotal,
  };
}
