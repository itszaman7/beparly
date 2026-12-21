export function validDecimal(value: string, places: number, optional?: boolean): boolean;
export function formatBdt(value: string | number | null, showCurrencySymbol?: boolean): string;
export function setCurrencySymbolVisible(value: boolean): void;
export function currencySymbol(): string;

export function mergeProductPage<T extends { id: string }>(previous: T[], incoming: T[], page: number): T[];
