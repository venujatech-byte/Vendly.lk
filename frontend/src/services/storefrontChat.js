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

export function checkoutScope(key, session) {
  return session?.sessionId && session?.sessionToken
    ? JSON.stringify([key, session.sessionId, session.sessionToken])
    : "";
}

export function pendingChatPostIsCurrent(post, livePost, route, scope) {
  return Boolean(post && post === livePost && post.route === route && post.scopes.has(scope));
}

export function checkoutSessionIsRestored(key, active, saved) {
  const scope = checkoutScope(key, active);
  return Boolean(scope) && scope === checkoutScope(key, saved);
}

export function checkoutCartIsSupplied(versioned, shared, edited) {
  return versioned ? edited : !shared || edited;
}

export function checkoutHistoryCard(history) {
  const revision = history?.checkout?.quoteRevision;
  if (!revision || history.checkout.state !== "awaiting-confirmation") return null;
  const row = (history.messages || []).findLast((message) =>
    message.role === "assistant" && message.metadata?.action === "confirm-order"
      && message.metadata.checkoutQuoteRevision === revision);
  return row ? {
    id: row.id, role: row.role, text: row.message, action: row.metadata.action,
    createdAt: row.createdAt, cartSummary: row.metadata.cartSummary,
    ...checkoutMessageFields(row.metadata),
  } : null;
}

export function activeCheckoutQuote(messages, state, revision) {
  if (state !== "awaiting-confirmation" || !revision) return null;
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
      return message.checkoutQuoteRevision !== revision || message.checkoutQuoteRejected
        || invalidated.has(message.checkoutQuoteRevision) ? null : message;
    }
  }
  return null;
}

export function checkoutBasketKey(lines) {
  if (!Array.isArray(lines)) return null;
  const entries = new Map();
  for (const line of lines) {
    const { variantId, quantity } = line || {};
    if (typeof variantId !== "string" || !variantId || !Number.isSafeInteger(quantity) || quantity <= 0) return null;
    const total = (entries.get(variantId) || 0) + quantity;
    if (total > 999) return null;
    entries.set(variantId, total);
  }
  return Object.fromEntries(entries);
}

export function checkoutBasketMatches(lines, saved) {
  if (!saved || typeof saved !== "object" || Array.isArray(saved)) return false;
  const wanted = checkoutBasketKey(lines);
  return Boolean(wanted) && Object.keys(wanted).length === Object.keys(saved).length
    && Object.entries(wanted).every(([id, quantity]) => Object.hasOwn(saved, id) && saved[id] === quantity);
}

export function checkoutQuoteControls(messages, state, revision, basket, cart, edited) {
  const quote = activeCheckoutQuote(messages, state, revision);
  const mismatch = Boolean(quote && edited && !checkoutBasketMatches(cart, basket));
  return {
    quote,
    actionable: mismatch ? null : quote,
    mismatch,
    canRestore: mismatch && checkoutBasketMatches(quote.cartSummary, basket),
  };
}

export function checkoutButtonOptions(action, message) {
  if (!["confirm order", "change order"].includes(action) || !message?.checkoutQuoteRevision) return {};
  return { checkoutQuoteRevision: message.checkoutQuoteRevision };
}
