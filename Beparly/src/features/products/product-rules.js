function validDecimal(value, places, optional = false) {
  const trimmed = value.trim();
  if (!trimmed) return optional;
  return new RegExp(`^\\d+(\\.\\d{1,${places}})?$`).test(trimmed);
}

let currencySymbolVisible = true;
function setCurrencySymbolVisible(value) { currencySymbolVisible = value !== false; }
function currencySymbol() { return currencySymbolVisible ? '৳' : ''; }
function formatBdt(value, showCurrencySymbol = currencySymbolVisible) {
  if (value === null) return 'Not set';
  if (/^-?0(?:\.0+)?(?:E[+-]?\d+)?$/i.test(value)) return `${showCurrencySymbol ? '৳' : ''}0.00`;
  const [whole, fractional = ''] = value.split('.');
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  return `${showCurrencySymbol ? '৳' : ''}${grouped}.${fractional.padEnd(2, '0').slice(0, 2)}`;
}

function mergeProductPage(previous, incoming, page) {
  const rows = new Map();
  if (page > 1) for (const row of previous) rows.set(row.id, row);
  for (const row of incoming) rows.set(row.id, row);
  return [...rows.values()];
}

module.exports = { validDecimal, mergeProductPage, formatBdt, setCurrencySymbolVisible, currencySymbol };
