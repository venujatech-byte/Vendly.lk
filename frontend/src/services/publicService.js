import { apiRequest } from "./apiClient";

export function getPublicStorePage(storeCode, { after, signal } = {}) {
  const path = `/public/stores/${storeCode}`;
  const query = after ? `?${new URLSearchParams({ after })}` : "";
  return apiRequest(path + query, { requiresAuthentication: false, signal });
}

export async function getPublicStore(storeCode, { signal } = {}) {
  const first = await getPublicStorePage(storeCode, { signal });
  const products = [...first.products];

  // Search and sort in the browser after loading the same complete catalogue as chat.
  let cursor = first.nextCursor;
  while (cursor) {
    const page = await getPublicStorePage(storeCode, { after: cursor, signal });
    if (page.nextCursor === cursor) throw new Error("The catalogue could not finish loading.");
    products.push(...page.products);
    cursor = page.nextCursor;
  }
  return { business: first.business, products };
}

export function getPublicProduct(productCode) {
  return apiRequest(`/public/products/${productCode}`, {
    requiresAuthentication: false,
  });
}

export function createPublicChatSession({ storeCode, productCode, language }) {
  return apiRequest("/public/chat/sessions", {
    method: "POST",
    body: { storeCode, productCode, language },
    requiresAuthentication: "optional",
  });
}

export function claimPublicChatSession(sessionId, sessionToken, data = {}) {
  return apiRequest(`/public/chat/sessions/${sessionId}/claim`, {
    method: "POST",
    body: data,
    headers: { "X-Chat-Session-Token": sessionToken },
    requiresAuthentication: "optional",
  });
}

export function getCustomerOrders(storeCode) {
  return apiRequest(`/public/stores/${storeCode}/customer/orders`);
}

export function getCustomerChats(storeCode) {
  return apiRequest(`/public/stores/${storeCode}/customer/chats`);
}

export function sendPublicChatMessage(sessionId, sessionToken, message, orderDraft = {}) {
  return apiRequest(`/public/chat/sessions/${sessionId}/messages`, {
    method: "POST",
    body: { message, ...orderDraft },
    headers: { "X-Chat-Session-Token": sessionToken },
    requiresAuthentication: "optional",
  });
}

export function getPublicChatMessages(sessionId, sessionToken, { before = "", since = "", limit = 10, checkout = false } = {}) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (before) params.set("before", before);
  if (since) params.set("since", since);
  if (checkout) params.set("checkout", "1");
  return apiRequest(`/public/chat/sessions/${sessionId}/messages?${params}`, {
    headers: { "X-Chat-Session-Token": sessionToken },
    // Verified owners can read a shared chat after another device rotates its token.
    requiresAuthentication: "optional",
  });
}

export function getPublicChatAttachmentLink(sessionId, sessionToken, { id, format }, signal) {
  return apiRequest(
    `/public/chat/sessions/${sessionId}/attachments/${encodeURIComponent(id)}/${encodeURIComponent(format)}`,
    {
      headers: { "X-Chat-Session-Token": sessionToken },
      requiresAuthentication: "optional",
      signal,
    },
  );
}

export function createPublicChatOrder(sessionId, sessionToken, orderData) {
  return apiRequest(`/public/chat/sessions/${sessionId}/orders`, {
    method: "POST",
    body: orderData,
    headers: { "X-Chat-Session-Token": sessionToken },
    requiresAuthentication: "optional",
  });
}

export function getPublicProductReviews(productCode) {
  return apiRequest(`/public/products/${productCode}/reviews`, {
    requiresAuthentication: false,
  });
}

export function submitPublicReview(storeCode, reviewData) {
  return apiRequest(`/public/stores/${storeCode}/reviews`, {
    method: "POST",
    body: reviewData,
    // Send the Firebase token when the customer is signed in. Guests remain
    // supported and are verified by the order phone number on the server.
    requiresAuthentication: "optional",
  });
}

export function sendPublicChatImage(sessionId, sessionToken, image, caption = "", payment) {
  return apiRequest(`/public/chat/sessions/${sessionId}/images`, {
    method: "POST",
    headers: { "X-Chat-Session-Token": sessionToken },
    body: payment ? { image, caption, payment } : { image, caption },
    requiresAuthentication: "optional",
  });
}

// Send existing ownership credentials before changing the receipt destination.
export function submitGuestOrderEmail(storeCode, orderId, email, chatSession) {
  return apiRequest(`/public/stores/${storeCode}/orders/${orderId}/email`, {
    method: "POST",
    headers: chatSession?.sessionToken ? { "X-Chat-Session-Token": chatSession.sessionToken } : {},
    body: { email, sessionId: chatSession?.sessionId },
    requiresAuthentication: "optional",
  });
}

// Prove ownership of the previous anonymous account before linking its orders to the signed-in one.
export function claimGuestCustomerOrders(storeCode, guestIdToken, accountIdToken) {
  return apiRequest(`/public/stores/${storeCode}/customer/claim-guest-orders`, {
    method: "POST",
    headers: { Authorization: `Bearer ${accountIdToken}` },
    body: { guestIdToken },
    requiresAuthentication: false,
  });
}

export function resumePublicChatSession(sessionId) {
  return apiRequest(`/public/chat/sessions/${sessionId}/resume`, {
    method: "POST",
    requiresAuthentication: true,
  });
}



// The private WhatsApp payment link has its own token and never signs the customer into a chat.
export function requestWhatsAppPayment(token, receipt, signal) {
  return apiRequest("/public/whatsapp/payment", {
    method: receipt ? "POST" : "GET",
    headers: { "X-Chat-Session-Token": token },
    body: receipt,
    signal,
    requiresAuthentication: false,
  });
}
