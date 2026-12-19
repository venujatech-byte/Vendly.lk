// Registered customers share a store key; guest and legacy keys retain their existing scope.
export function chatSessionStorageKey(storeCode, productCode, user, businessId = "") {
  const customerKey = user?.uid || "guest";
  const linkKey = businessId && user?.uid && !user.isAnonymous
    ? `business:${businessId}`
    : productCode ? `product:${productCode}` : `store:${storeCode}`;
  return `vendly-chat-session:${linkKey}:${customerKey}`;
}

// Reuse the existing cart mapping for restored conversations and normal chatbot replies.
export function chatCartFromSummary(summary, current, products) {
  return summary.map((line) => {
    const existing = current.find((item) => item.variantId === line.variantId);
    const variant = products.flatMap((product) => product.variants || [])
      .find((item) => item.id === line.variantId);
    return {
      ...existing,
      variantId: line.variantId,
      productName: line.productName,
      size: line.size,
      sku: line.sku,
      imageUrl: line.imageUrl || existing?.imageUrl || "",
      sellingPriceMinor: line.unitPriceMinor,
      availableStock: variant?.availableStock ?? existing?.availableStock ?? line.quantity,
      quantity: line.quantity,
    };
  });
}

// A quote may appear more than once with identical text. Its server-assigned
// revision, not the displayed amount or message text, identifies the card.
export function sameChatReply(first, second) {
  if (first.checkoutQuoteRevision || second.checkoutQuoteRevision) {
    return Boolean(first.checkoutQuoteRevision) && first.checkoutQuoteRevision === second.checkoutQuoteRevision;
  }
  if (first.invalidatedCheckoutQuoteRevision || second.invalidatedCheckoutQuoteRevision) {
    return Boolean(first.invalidatedCheckoutQuoteRevision)
      && first.invalidatedCheckoutQuoteRevision === second.invalidatedCheckoutQuoteRevision;
  }
  return first.text === second.text;
}

export function checkoutMessageFields(source = {}) {
  return {
    ...(source?.state ? { state: source.state } : {}),
    ...(source?.checkoutQuoteRevision ? { checkoutQuoteRevision: source.checkoutQuoteRevision } : {}),
    ...(source?.checkoutQuoteInvalidated ? { checkoutQuoteInvalidated: true } : {}),
    ...(source?.invalidatedCheckoutQuoteRevision ? {
      invalidatedCheckoutQuoteRevision: source.invalidatedCheckoutQuoteRevision,
    } : {}),
  };
}

export function activeCheckoutQuote(messages, state) {
  if (state !== "awaiting-confirmation") return null;
  const invalidated = new Set();
  for (let i = messages.length - 1; i >= 0; i--) {
    const message = messages[i];
    if (message.role !== "assistant") continue;
    if (message.invalidatedCheckoutQuoteRevision && message.state === "awaiting-confirmation") {
      invalidated.add(message.invalidatedCheckoutQuoteRevision);
      continue;
    }
    if (message.checkoutQuoteInvalidated
      || ["checkout-delivery-unavailable", "order-confirmed"].includes(message.action)
      || (message.state && message.state !== "awaiting-confirmation")) return null;
    if (message.action === "confirm-order" && message.checkoutQuoteRevision) {
      return message.checkoutQuoteRejected || invalidated.has(message.checkoutQuoteRevision) ? null : message;
    }
  }
  return null;
}

export function checkoutButtonOptions(action, message) {
  if (!["confirm order", "change order"].includes(action) || !message?.checkoutQuoteRevision) return {};
  return { checkoutQuoteRevision: message.checkoutQuoteRevision };
}
