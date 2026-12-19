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

// The dashboard displays and sends the same whole cents. Its quote is only
// an expectation; the reviewed-payment endpoint recomputes it before writing.
export function sellerOrderMoneyMinor(value) {
  if (typeof value !== "string" && typeof value !== "number") return null;
  const text = String(value).trim();
  if (!/^(?:[0-9]+(?:\.[0-9]{1,2})?|\.[0-9]{1,2})$/.test(text)) return null;
  const [whole, fraction = ""] = text.split(".");
  const amount = Number(whole) * 100 + Number(fraction.padEnd(2, "0"));
  return Number.isSafeInteger(amount) ? amount : null;
}

const exact = (value, minimum = 0) => Number.isSafeInteger(value) && value >= minimum;
const identifier = (value, max = 120) => (
  typeof value === "string" && value.length <= max && value.length > 0 && value.trim() === value
);
const validReviewLine = ({ productId, variantId, quantity, unitPriceMinor, unitWeightGrams }) => (
  identifier(productId) && identifier(variantId) && exact(quantity, 1)
  && exact(unitPriceMinor) && exact(unitWeightGrams)
);

export function sellerOrderPaymentReview(items, quote, district, discountAmount) {
  if (!quote || !identifier(quote.courier?.id) || !identifier(district, 100)
    || !exact(quote.deliveryFeeMinor) || !(sellerOrderWeightGrams(items) > 0)
    || items.length < 1 || items.length > 50) return null;
  const lines = items.map((item) => ({
    productId: item.productId,
    variantId: item.variantId,
    quantity: item.quantity,
    unitPriceMinor: item.sellingPriceMinor ?? sellerOrderMoneyMinor(item.sellingPrice),
    unitWeightGrams: item.weightGrams,
  }));
  if (!lines.every(validReviewLine) || new Set(lines.map((line) => line.variantId)).size !== lines.length) return null;
  const subtotalMinor = lines.reduce((sum, line) => sum + line.unitPriceMinor * line.quantity, 0);
  const discountMinor = sellerOrderMoneyMinor(discountAmount);
  if (!exact(subtotalMinor) || !exact(discountMinor) || discountMinor > subtotalMinor) return null;
  const totalMinor = subtotalMinor - discountMinor + quote.deliveryFeeMinor;
  return exact(totalMinor)
    ? { currency: "LKR", courierId: quote.courier.id, district, lines, subtotalMinor,
      discountMinor, deliveryFeeMinor: quote.deliveryFeeMinor, taxMinor: 0, totalMinor }
    : null;
}

export function readChangedStaffReview(value, expected) {
  if (!value || !expected || value.currency !== expected.currency || value.district !== expected.district
    || value.courierId !== expected.courierId || value.discountMinor !== expected.discountMinor
    || !Array.isArray(value.lines) || value.lines.length !== expected.lines.length
    || !value.lines.every((line, i) => line && validReviewLine(line)
      && ["productId", "variantId", "quantity"].every((key) => line[key] === expected.lines[i][key]))) return null;
  const reconstructed = sellerOrderPaymentReview(value.lines.map((line) => ({
    ...line, sellingPriceMinor: line.unitPriceMinor, weightGrams: line.unitWeightGrams,
  })), {
    courier: { id: value.courierId }, deliveryFeeMinor: value.deliveryFeeMinor,
  }, value.district, minorToSellerDecimal(value.discountMinor));
  if (!reconstructed || ["totalMinor", "subtotalMinor", "taxMinor"].some((key) => reconstructed[key] !== value[key])) return null;
  return reconstructed;
}

export function minorToSellerDecimal(minor) {
  return `${Math.floor(minor / 100)}.${String(minor % 100).padStart(2, "0")}`;
}

export function sellerMinorLabel(minor) {
  const [whole, fraction] = minorToSellerDecimal(minor).split(".");
  return `LKR ${Number(whole).toLocaleString("en-LK")}.${fraction}`;
}
