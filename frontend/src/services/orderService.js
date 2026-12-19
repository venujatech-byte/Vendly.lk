import { apiRequest } from "./apiClient";
import { cachedRequest, getReadCacheSession, invalidateReadCache } from "./readCache";
import { customerNoteFromPrivateNote } from "./orderNotes";

function formatCurrency(minorUnits = 0) {
  return `LKR ${(minorUnits / 100).toLocaleString("en-LK", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function displayStatus(status) {
  return status === "needs-confirmation" ? "pending" : status;
}

export function mapOrderForTable(order) {
  const createdAt = order.createdAt ? new Date(order.createdAt) : null;
  const fraudWarning = order.fraudRiskSnapshot?.matched
    ? {
        score: order.fraudRiskSnapshot.score ?? 0,
        riskLevel: order.fraudRiskSnapshot.riskLevel ?? "high",
        reportCount: order.fraudRiskSnapshot.reportCount ?? 0,
        returnedOrderCount: order.fraudRiskSnapshot.returnedOrderCount ?? 0,
        message:
          "This customer matches the shared fraud registry. Review the order details before dispatch.",
      }
    : null;

  return {
    ...order,
    customerName: order.customerSnapshot?.name ?? "Customer",
    phoneNumber: order.customerSnapshot?.normalizedPhone ?? "",
    secondaryPhoneNumber:
      order.customerSnapshot?.secondaryPhoneNumber
      ?? order.customerSnapshot?.normalizedSecondaryPhone
      ?? "",
    email: order.customerSnapshot?.email ?? "",
    courier: order.courierSnapshot?.name ?? "Not assigned",
    // Keep the courier's short code available for compact order-table views.
    courierCode: order.courierSnapshot?.code ?? "",
    status: displayStatus(order.fulfilmentStatus),
    fulfilmentStatus: order.fulfilmentStatus,
    paymentMethod: order.paymentMethod ?? "cod",
    privateNote: order.privateNote ?? "",
    paymentPending: order.paymentStatus === "pending-payment",
    // Every slip recorded against this order, newest last. A customer paying
    // in two transfers leaves two, and the seller may need either later.
    paymentReceipts: order.paymentReceipts ?? [],
    totalAmountMinor: order.totalAmountMinor ?? 0,
    // Grams below a kilo, kilograms above: couriers price by the kilo, and
    // "1250 g" makes the seller do the conversion at the counter.
    totalWeightGrams: order.totalWeightGrams ?? 0,
    totalWeight:
      (order.totalWeightGrams ?? 0) >= 1000
        ? `${((order.totalWeightGrams ?? 0) / 1000).toFixed(2)} kg`
        : `${order.totalWeightGrams ?? 0} g`,
    // The customer's own instruction, kept separate from the seller's private
    // note so the two are never shown as one another's words. Orders placed
    // before the field existed still have it, concatenated into privateNote by
    // the chatbot - recovered here so those notes are not lost to the seller.
    customerNote: order.customerNote || customerNoteFromPrivateNote(order.privateNote),
    fraudWarning,
    total: formatCurrency(order.totalAmountMinor),
    subtotal: formatCurrency(order.subtotalMinor),
    deliveryFee: formatCurrency(order.deliveryFeeMinor),
    discount: formatCurrency(order.discountTotalMinor),
    deposit: formatCurrency(order.depositAmountMinor),
    paidAmount: formatCurrency(order.paidAmountMinor),
    // What the courier still has to collect once any deposit is deducted.
    balanceDue: formatCurrency(order.balanceAmountMinor),
    // Keep the raw minor units so callers can test "is there a discount?"
    // without having to parse a formatted currency string.
    discountMinor: order.discountTotalMinor ?? 0,
    depositMinor: order.depositAmountMinor ?? 0,
    paidAmountMinor: order.paidAmountMinor ?? 0,
    balanceMinor: order.balanceAmountMinor ?? 0,
    paymentStatus: order.paymentStatus ?? "unpaid",
    deliveryAddress: [
      order.deliveryAddress?.line1,
      order.deliveryAddress?.line2,
      order.deliveryAddress?.city,
      order.deliveryAddress?.district,
      order.deliveryAddress?.postalCode,
      order.deliveryAddress?.country,
    ]
      .filter(Boolean)
      .join(", "),
    deliveryAddressObject: order.deliveryAddress ?? {},
    date: createdAt
      ? createdAt.toLocaleDateString("en-LK", {
          year: "numeric",
          month: "short",
          day: "numeric",
        })
      : "",
    time: createdAt
      ? createdAt.toLocaleTimeString("en-LK", {
          hour: "2-digit",
          minute: "2-digit",
        })
      : "",
    items: (order.items ?? []).map((item) => ({
      ...item,
      id: item.variantId,
      unitPrice: formatCurrency(item.unitPriceMinor),
      price: formatCurrency(item.lineTotalMinor),
      imageUrl: item.mediaUrl ?? item.imageUrl ?? "",
      warrantyPeriodMonths: item.warrantyPeriodMonths ?? item.warrantyMonths ?? 0,
      warrantyExpiresAt: item.warrantyExpiresAt ?? null,
    })),
  };
}

export async function getOrders(businessId, filters = {}, { signal } = {}) {
  // Validate current access and shared backend freshness before returning cached business orders.
  signal?.throwIfAborted();
  const session = getReadCacheSession();
  const { revision } = await apiRequest(`/businesses/${businessId}/orders/cache/version`, { signal });
  signal?.throwIfAborted();
  if (session !== getReadCacheSession()) throw new DOMException("The login session changed.", "AbortError");
  if (typeof revision !== "string" || !revision || revision.length > 128) {
    throw new Error("Order freshness could not be verified.");
  }
  const parameters = new URLSearchParams();

  if (filters.status) parameters.set("status", filters.status);
  if (filters.search) parameters.set("search", filters.search);
  if (filters.dateFrom) parameters.set("dateFrom", filters.dateFrom);
  if (filters.dateTo) parameters.set("dateTo", filters.dateTo);
  if (filters.courierId) parameters.set("courierId", filters.courierId);
  const prefix = `orders:${businessId}:${encodeURIComponent(revision)}:`;
  invalidateReadCache(`orders:${businessId}:`, prefix);
  // Do not share in-flight loads: each Orders view owns and cancels its own page requests.
  const result = await cachedRequest(`${prefix}${parameters.toString()}`, async () => {
    const orders = new Map();
    const cursors = new Set();
    // Finish every scan page before publishing data, preserving whole-list sorting and summary cards.
    while (true) {
      signal?.throwIfAborted();
      const query = parameters.toString();
      const response = await apiRequest(
        `/businesses/${businessId}/orders${query ? `?${query}` : ""}`,
        { signal },
      );
      signal?.throwIfAborted();
      for (const order of response.orders) orders.set(order.id, order);
      if (!response.hasMore) break;
      // Fail rather than loop forever if a server returns a missing or repeated continuation cursor.
      if (typeof response.nextCursor !== "string" || !response.nextCursor || cursors.has(response.nextCursor)) {
        throw new Error("Orders could not be loaded. Reload the orders list.");
      }
      cursors.add(response.nextCursor);
      parameters.set("after", response.nextCursor);
    }
    return [...orders.values()].map(mapOrderForTable);
  }, Infinity, false);
  signal?.throwIfAborted();
  return result;
}

export async function createOrder(businessId, orderData) {
  const response = await apiRequest(`/businesses/${businessId}/orders`, {
    method: "POST",
    body: orderData,
  });
  invalidateReadCache(`orders:${businessId}:`);
  return mapOrderForTable(response.order);
}

export async function createStaffOrder(businessId, orderData, requestIsCurrent) {
  const positivePayment = orderData.paymentPending !== true
    && ["paid", "deposit"].includes(orderData.paymentMethod);
  if (positivePayment && !orderData.staffPaymentReview) throw new Error("Review the received payment before creating the order.");
  const path = `/businesses/${businessId}/orders${positivePayment ? "/reviewed-payment" : ""}`;
  const response = await apiRequest(path, {
    method: "POST",
    body: { ...orderData, staffOrderOutcome: "receipt-v1" },
    retryInvalidToken: false,
    requestIsCurrent,
  });
  if (!requestIsCurrent()) throw new DOMException("The order draft changed.", "AbortError");
  const status = response?.receiptAttachment?.status;
  if (typeof response?.order?.id !== "string" || !response.order.id
    || !["not-requested", "not-attached", "unconfirmed", "attached"].includes(status)) {
    throw new Error("Order outcome could not be confirmed.");
  }
  invalidateReadCache(`orders:${businessId}:`);
  return { order: mapOrderForTable(response.order), receiptStatus: status };
}

export async function recordOrderPayment(businessId, orderId, payment) {
  const response = await apiRequest(
    `/businesses/${businessId}/orders/${orderId}/payment`,
    { method: "PATCH", body: payment },
  );
  invalidateReadCache(`orders:${businessId}:`);
  return mapOrderForTable(response.order);
}

// Request fresh receipt links without putting them in the order cache.
export async function getPaymentReceiptLinks(businessId, orderId, signal) {
  const { links } = await apiRequest(`/businesses/${businessId}/orders/${orderId}/payment-receipts/links`, { signal });
  return links;
}

export async function updateOrderStatus(businessId, orderId, status, note = "") {
  const response = await apiRequest(
    `/businesses/${businessId}/orders/${orderId}/status`,
    {
      method: "PATCH",
      body: { status, note },
    },
  );
  invalidateReadCache(`orders:${businessId}:`);
  return mapOrderForTable(response.order);
}

export async function removeOrder(businessId, orderId) {
  const response = await apiRequest(`/businesses/${businessId}/orders/${orderId}`, {
    method: "DELETE",
  });
  invalidateReadCache(`orders:${businessId}:`);
  return mapOrderForTable(response.order);
}

export async function updateOrder(businessId, orderId, changes) {
  const response = await apiRequest(`/businesses/${businessId}/orders/${orderId}`, { method: "PATCH", body: changes });
  invalidateReadCache(`orders:${businessId}:`);
  return mapOrderForTable(response.order);
}
