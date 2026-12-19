// Use the canonical stored grams projected with the inventory record. The
// separately formatted `weightKg` is a display value, not a quote input.
export function sellerOrderWeightGrams(items) {
  let total = 0;
  for (const { weightGrams, quantity } of items) {
    if (!Number.isSafeInteger(weightGrams) || weightGrams < 0
      || !Number.isSafeInteger(quantity) || quantity < 1) return null;
    total += weightGrams * quantity;
    if (!Number.isSafeInteger(total)) return null;
  }
  return total;
}

export function usableSellerCourierQuotes(value) {
  if (!Array.isArray(value)) return [];
  return value.filter((quote) => (
    typeof quote?.courier?.id === "string" && quote.courier.id.trim()
    && Number.isSafeInteger(quote.deliveryFeeMinor) && quote.deliveryFeeMinor >= 0
  ));
}
