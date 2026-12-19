// Mirror the seller transitions enforced by backend/app/services/order_service.py.
// The authenticated status endpoint remains authoritative when an order changes
// between the seller viewing it and a request reaching the server.
const SELLER_NEXT = Object.freeze({
  "needs-confirmation": Object.freeze(["confirmed", "cancelled"]),
  confirmed: Object.freeze(["packed", "cancelled"]),
  packed: Object.freeze(["shipped", "cancelled"]),
  shipped: Object.freeze(["delivered", "returned"]),
});
const NO_STATUS_CHANGES = Object.freeze([]);
// Preserve the existing bulk operation's scope: cancellation is not a bulk action.
const BULK_TARGETS = Object.freeze(["confirmed", "packed", "shipped", "delivered", "returned"]);

export function sellerOrderNextStatuses(order) {
  // "pending" is presentation text, not an authoritative fulfilment state.
  const status = order?.fulfilmentStatus;
  if (typeof status !== "string" || !Object.hasOwn(SELLER_NEXT, status)) return NO_STATUS_CHANGES;
  const choices = SELLER_NEXT[status];
  return order.paymentStatus === "pending-payment"
    ? choices.filter((candidate) => candidate !== "confirmed")
    : choices;
}

export function canChangeSellerOrderStatus(order, status) {
  return sellerOrderNextStatuses(order).includes(status);
}

export function sellerBulkOrderNextStatuses(orders, selectedIds) {
  if (!Array.isArray(orders) || !Array.isArray(selectedIds) || !selectedIds.length
      || new Set(selectedIds).size !== selectedIds.length) return NO_STATUS_CHANGES;
  const byId = new Map(orders.map((order) => [order?.id, order]));
  const choices = selectedIds.map((id) => (
    typeof id === "string" && id ? sellerOrderNextStatuses(byId.get(id)) : NO_STATUS_CHANGES
  ));
  return BULK_TARGETS.filter((target) => choices.every((options) => options.includes(target)));
}
