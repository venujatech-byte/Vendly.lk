import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";
import * as helpers from "./storefrontChat.js";

// Exercise the actual page handlers with synthetic state setters and a fake
// transport. No renderer, Firebase, physical browser, or live order is needed.
const source = readFileSync(new URL("../pages/StorefrontPage.jsx", import.meta.url), "utf8");
function section(from, to) {
  const start = source.indexOf(from);
  const end = source.indexOf(to, start);
  assert.ok(start >= 0 && end > start, 'The tested page handler must exist');
  return source.slice(start, end);
}
const implementation = [
  section("  function isCurrentChatHistory(", "\n  const [checkoutAuthority"),
  section("  function acceptChatRenewal(", "\n  const runChatRequest"),
  section("  function markBrowserCartEdited(", "\n  const [customer"),
  section("  function retireChatPost(", "\n  useEffect("),
  section("  async function refreshCheckoutQuote(", "\n  useEffect(() => {\n    if (browserCheckoutScope)"),
  section("  async function ensureChatSession(", "\n  // Reuse the private chat"),
  section("  function restoreCheckoutBasket(", "\n  // Product share links"),
  section("  async function sendChatImage(", "\n  function restoreCheckoutBasket"),
  section("  async function checkout(event)", "\n  async function submitReview"),
  section("  async function loadOlderChatMessages()", "\n  useEffect("),
  section("  async function handleResumeChat(", "\n  async function submitStorefrontReview("),
  readFileSync(new URL("../hooks/useChatSessionRecovery.js", import.meta.url), "utf8")
    .replace(/^[^]*?export function /, "function "),
].join("\n");

const key = helpers.chatSessionStorageKey("store", "", null, "fictional-shop");
const a = { sessionId: "chat-a", sessionToken: "proof-a" };
const b = { sessionId: "chat-b", sessionToken: "proof-b", state: "browsing" };
const quoteId = "approved-quote";
const item = { variantId: "v1", quantity: 2, unitPriceMinor: 7551, productName: "Fixture lamp" };
const history = {
  checkout: { state: "awaiting-confirmation", quoteRevision: quoteId, basket: { v1: 2 } },
  messages: [{
    id: "message-q", role: "assistant", message: "Review the two lamps.",
    metadata: { action: "confirm-order", state: "awaiting-confirmation", checkoutQuoteRevision: quoteId, cartSummary: [item] },
  }],
};
const historicalCard = helpers.checkoutHistoryCard(history);
const scope = (session) => helpers.checkoutScope(key, session);
const plain = (value) => JSON.parse(JSON.stringify(value));
const deferred = () => {
  let resolve, reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
};
const nextTick = () => new Promise((resolve) => setImmediate(resolve));

function fixture(changes = {}) {
  const c = {
    ...helpers,
    session: a, sessionStorageKey: key, chatRoute: "store:main", chatRouteRef: { current: "store:main" },
    checkoutScopeRef: { current: scope(a) }, pendingChatPost: { current: null }, checkoutRead: { current: 0 },
    pendingChatHistory: { current: { older: null, resume: null } }, receivedSellerMessageIds: { current: new Set() },
    messageCursor: null, isLoadingOlderMessages: false, isResumingChat: false,
    closedChatPaymentOrder: () => undefined, changeView: () => {}, console: { error() {} },
    cartEditedRef: { current: false }, cartEditVersion: { current: 0 }, browserCartRef: { current: [] },
    storeCode: "store", linkType: "store", activeProductCode: "", business: { id: "fictional-shop" },
    user: null, products: [], cart: [], customer: {}, messages: [], localSaved: a, isSending: false,
    order: null, checkoutOpen: true, cartOpen: true, paymentChoice: "cod", history, calls: [], cacheWrites: [], messagesCacheRef: { current: new Map() },
    voices: [], CHAT_LANGUAGE_TO_VOICE: { ta: "ta-LK" }, ...changes,
  };
  Object.defineProperty(c, "browserCheckoutScope", { get: () => scope(c.session) });
  Object.defineProperty(c, "liveCheckoutAuthority", { get: () =>
    c.checkoutAuthority?.scope === scope(c.session) ? c.checkoutAuthority : null });
  for (const [name, field] of Object.entries({
    Cart: "cart", Messages: "messages", Session: "session", ErrorMessage: "error", CheckoutAuthority: "checkoutAuthority",
    CheckoutRecoveryScope: "checkoutRecoveryScope", HasMoreMessages: "hasMoreMessages", MessageText: "messageText",
    IsSending: "isSending", Customer: "customer", ConfirmedOrder: "order", ChatLanguage: "language", VoiceLanguage: "voice",
    IsCheckoutOpen: "checkoutOpen", IsCartOpen: "cartOpen", IsAccountOpen: "accountOpen",
    IsLoadingOlderMessages: "isLoadingOlderMessages", MessageCursor: "messageCursor", IsResumingChat: "isResumingChat",
  })) {
    c["set" + name] = (value) => {
      const apply = () => {
        c[field] = typeof value === "function" ? value(c[field]) : value;
        if (field === "cart") c.browserCartRef.current = c.cart;
        if (field === "session") c.checkoutScopeRef.current = scope(c.session);
      };
      if (c.queue?.has(field)) c.setters.push({ field, apply });
      else apply();
    };
  }
  c.localStorage = {
    getItem: () => JSON.stringify(c.localSaved),
    setItem: (k, value) => {
      c.cacheWrites.push([k, JSON.parse(value)]);
      c.localSaved = JSON.parse(value);
    },
  };
  c.saveMessagesToSession = (id, messages) => c.cacheWrites.push([id, messages]);
  c.savedChatLanguage = () => "en";
  c.runChatRequest = (session, send) => send(session);
  c.speakAssistantReply = (text) => c.voices.push(text);
  c.createPublicChatSession = async () => {
    c.calls.push({ method: "CREATE" });
    return c.creating || a;
  };
  c.getPublicChatMessages = async (id, token, options) => {
    c.calls.push({ method: "GET", id, token, options });
    return c.history;
  };
  c.sendPublicChatMessage = async (id, token, command, body) => {
    c.calls.push({ method: "POST", id, token, command, body });
    if (c.postResult) return c.postResult;
    throw Object.assign(new Error("Synthetic stale quote"), { code: "checkout_quote_stale" });
  };
  c.useRef = (current) => ({ current });
  c.createPublicChatOrder = (id, token, body) => {
    c.calls.push({ method: "ORDER", id, token, body });
    return c.orderResult;
  };
  c.compressUploadImage = async () => ({ url: "fixture:local-only-image" });
  c.sendPublicChatImage = (id, token, url, caption, payment) => {
    c.calls.push({ method: "IMAGE", id, token, url, caption, payment });
    return c.imageResult;
  };
  vm.createContext(c);
  vm.runInContext(implementation, c, { filename: "StorefrontPage.checkout-handlers.js" });
  return c;
}

function shown(c) {
  return helpers.checkoutQuoteControls(
    c.messages, c.session?.state, c.liveCheckoutAuthority?.revision,
    c.liveCheckoutAuthority?.basket, c.cart, c.cartEditedRef.current,
  );
}
function click(c, command) {
  const { actionable } = shown(c);
  return c.requestChatMessage(command, undefined, helpers.checkoutButtonOptions(command, actionable || historicalCard));
}
function edit(c, cart) {
  c.markBrowserCartEdited();
  c.setCart(cart);
}
function open(c, next, route = c.chatRoute) {
  c.session = next;
  c.localSaved = next;
  c.checkoutScopeRef.current = scope(next);
  c.chatRoute = route;
  c.chatRouteRef.current = route;
  c.messages = [{ role: "assistant", text: "Only conversation B." }];
}
async function sent(c) {
  for (let tries = 0; !c.calls.length && tries < 12; tries++) await nextTick();
  assert.ok(c.calls.length, "the handler should reach the mocked transport");
}
const accepted = {
  message: "Private confirmation for A.",
  action: "order-confirmed", state: "completed", order: { id: "order-a" },
  customerDraft: { name: "Only A can see this name." }, language: "ta",
};

test("first guest reload restores an authorized quote and omits the untouched browser cart", async () => {
  const c = fixture({ postResult: accepted });
  await c.refreshCheckoutQuote(a);
  assert.equal(shown(c).actionable.checkoutQuoteRevision, quoteId);
  assert.equal(c.session.orderId, undefined);
  assert.deepEqual(plain(c.cart.map(({ quantity }) => quantity)), [2]);
  await click(c, "confirm order");
  const [read, post] = c.calls;
  assert.equal(read.method, "GET");
  assert.equal(read.options.checkout, true);
  assert.equal(post.method, "POST");
  assert.equal(post.body.checkoutQuoteRevision, quoteId);
  assert.equal(Object.hasOwn(post.body, "cart"), false);
  assert.equal(c.session.orderId, "order-a");
});

test("a read-only same-revision refresh keeps actual edits and both buttons inert until the basket matches", async () => {
  const c = fixture();
  await c.refreshCheckoutQuote(a);
  edit(c, []);
  await c.refreshCheckoutQuote(c.session, { report: true });
  assert.equal(shown(c).actionable, null);
  assert.equal(shown(c).canRestore, true);
  assert.match(c.error, /don’t match the saved quote/);
  for (const command of ["confirm order", "change order"]) await click(c, command);
  assert.deepEqual(plain(c.cart), []);
  assert.deepEqual(c.calls.map(({ method }) => method), ["GET", "GET"]);

  // Manually editing back to the same quantities is enough. Editing again
  // immediately stops both controls, without discarding anything.
  edit(c, [{ ...item, quantity: 2 }]);
  assert.ok(shown(c).actionable);
  edit(c, [{ ...item, quantity: 1 }]);
  assert.equal(shown(c).actionable, null);
  const beforeRestore = c.calls.length;
  c.restoreCheckoutBasket(shown(c).quote);
  assert.equal(c.calls.length, beforeRestore, "explicitly restoring is client-local, not a checkout request");
  assert.equal(c.cart[0].quantity, 2);
  assert.ok(shown(c).actionable);
  assert.equal(c.cartEditedRef.current, true);
  c.postResult = accepted;
  await click(c, "confirm order");
  assert.deepEqual(plain(c.calls.at(-1).body.cart), [{ variantId: "v1", quantity: 2 }]);
});

test("completed history and missing quoted lines never authorize an old card or restoration", async () => {
  const c = fixture({ messages: [historicalCard], history: {
    ...history, checkout: { state: "completed", quoteRevision: null, basket: null },
  } });
  await c.refreshCheckoutQuote(a, { report: true });
  assert.equal(shown(c).actionable, null);
  assert.equal(shown(c).canRestore, false);
  c.restoreCheckoutBasket(historicalCard);
  await click(c, "confirm order");
  assert.deepEqual(c.calls.map(({ method }) => method), ["GET"]);
  assert.match(c.error, /already complete/);
  assert.equal(helpers.checkoutBasketMatches([null], { v1: 2 }), false);
});

test("a late success for A cannot disclose its order, contact, voice, transcript or cache in B", async () => {
  const result = deferred();
  const c = fixture({ session: { ...a, state: "awaiting-confirmation" }, messages: [historicalCard],
    checkoutAuthority: { scope: scope(a), revision: quoteId, basket: { v1: 2 } }, postResult: result.promise });
  const pending = click(c, "confirm order");
  await sent(c);
  open(c, b);
  c.isSending = true; // a different view's own loading indicator
  const cacheSize = c.cacheWrites.length;
  result.resolve(accepted);
  await pending;
  assert.equal(c.isSending, true);
  assert.equal(c.order, null);
  assert.equal(c.language, undefined);
  assert.deepEqual(c.customer, {});
  assert.deepEqual(c.voices, []);
  assert.deepEqual(c.session, b);
  assert.equal(c.messages[0].text, "Only conversation B.");
  assert.equal(c.messages.length, 1);
  assert.equal(c.cacheWrites.length, cacheSize);
});

test("a late error from the old product route cannot pop a banner or clear the new route's loader", async () => {
  const answer = deferred();
  const c = fixture({ postResult: answer.promise });
  const pending = c.requestChatMessage("What colors?");
  await sent(c);
  // Same conversation and token, but the user navigated to a different product route.
  open(c, a, "store:another-product");
  c.error = "A banner on the new route.";
  c.isSending = true;
  answer.reject(new Error("Late private message."));
  await pending;
  assert.equal(c.error, "A banner on the new route.");
  assert.equal(c.isSending, true);
  assert.equal(c.messages.length, 1);
});

test("creating a new session succeeds only in the initiating route, and late creation never sends the message", async () => {
  const c = fixture({ session: null, localSaved: null, checkoutScopeRef: { current: "" }, postResult: accepted });
  await c.requestChatMessage("Start in this store.");
  assert.deepEqual(c.calls.map(({ method }) => method), ["CREATE", "POST"]);
  assert.equal(c.session.sessionId, a.sessionId);
  assert.equal(c.session.orderId, "order-a");

  const creation = deferred();
  const old = fixture({ session: null, localSaved: null, checkoutScopeRef: { current: "" }, creating: creation.promise });
  const abandoned = old.requestChatMessage("Abandoned old prompt.");
  await sent(old);
  open(old, b);
  creation.resolve(a);
  await abandoned;
  assert.deepEqual(old.calls.map(({ method }) => method), ["CREATE"]);
  assert.deepEqual(old.session, b);
  assert.equal(old.cacheWrites.length, 0);
});

test("same-operation authenticated renewal can retry the same chat with its new proof", async () => {
  const c = fixture({ postResult: accepted });
  const renewed = { ...a, sessionToken: "new-proof-a" };
  c.runChatRequest = async (active, send) => {
    try {
      return await send(active);
    } catch (error) {
      assert.equal(error.code, "chat_session_expired");
      c.acceptChatRenewal(renewed);
      c.postResult = accepted;
      return send(renewed);
    }
  };
  c.postResult = Promise.reject(Object.assign(new Error("Expired fixture"), { code: "chat_session_expired" }));
  await c.requestChatMessage("Ask this same chat.");
  assert.deepEqual(c.calls.map(({ token }) => token), [a.sessionToken, renewed.sessionToken]);
  assert.equal(c.session.sessionToken, renewed.sessionToken);
  assert.equal(c.order.id, "order-a");
});

test("cart edits made while a response is pending are not replaced by an older returned quote", async () => {
  const result = deferred();
  const c = fixture({ postResult: result.promise, messages: [historicalCard], session: { ...a, state: "awaiting-confirmation" } });
  const pending = c.requestChatMessage("Review my checkout.");
  await sent(c);
  edit(c, [{ ...item, quantity: 1 }]);
  result.resolve({ state: "awaiting-confirmation", message: "A newer quote on two lamps.", action: "confirm-order",
    checkoutQuoteRevision: "current-two-quote", cartSummary: [item] });
  await pending;
  assert.equal(c.cart[0].quantity, 1);
  assert.equal(shown(c).actionable, null);
  assert.equal(shown(c).canRestore, true);
});

const checkoutEvent = () => ({ preventDefault() {} });
const secondItem = { ...item, variantId: "v2", quantity: 3 };
const receipt = { name: "fixture.jpg", type: "image/jpeg" };
const receiptPayment = { orderId: "order-a", amount: "19.95", submissionId: "fixture-only" };
const imageAccepted = {
  caption: "First chat fixture receipt", message: "Fixture receipt acknowledged",
  imageUrl: "fixture:receipt-only", privateAttachment: { id: "attachment-a" },
};

test("a late direct checkout success does not update the new conversation's display or basket", async () => {
  const result = deferred();
  const c = fixture({ cart: [item], orderResult: result.promise });
  const pending = c.checkout(checkoutEvent());
  await sent(c);
  open(c, b);
  edit(c, [secondItem]);
  c.isSending = true;
  result.resolve(accepted);
  await pending;
  assert.equal(c.calls[0].id, a.sessionId);
  assert.equal(c.order, null);
  assert.deepEqual(c.session, b);
  assert.deepEqual(c.cart, [secondItem]);
  assert.equal(c.checkoutOpen, true);
  assert.equal(c.cartOpen, true);
  assert.equal(c.isSending, true);
});

test("a queued direct success is ignored after scope changes; present direct success still renders once", async () => {
  const c = fixture({ cart: [item], orderResult: accepted, queue: new Set(["order", "session", "cart"]), setters: [] });
  await c.checkout(checkoutEvent());
  assert.ok(c.setters.length > 0);
  open(c, b);
  edit(c, [secondItem]);
  for (const { apply } of c.setters) apply();
  assert.equal(c.order, null);
  assert.deepEqual(c.session, b);
  assert.deepEqual(c.cart, [secondItem]);

  const result = deferred();
  const current = fixture({ cart: [item], orderResult: result.promise, paymentChoice: "bank-full" });
  const first = current.checkout(checkoutEvent());
  await current.checkout(checkoutEvent());
  assert.equal(current.calls.length, 1, "do not double send the same pending form");
  assert.equal(current.calls[0].body.paymentMethod, "paid");
  assert.equal(current.calls[0].body.paymentPending, true);
  assert.deepEqual(plain(current.calls[0].body.items), [{ variantId: "v1", quantity: 2 }]);
  result.resolve(accepted);
  await first;
  assert.equal(current.order.id, "order-a");
  assert.equal(current.session.state, "completed");
  assert.equal(current.session.orderId, "order-a");
  assert.deepEqual(plain(current.cart), []);
  assert.equal(current.checkoutOpen, false);
  assert.equal(current.isSending, false);
});

test("same-conversation direct success preserves a deliberately edited basket made after submission", async () => {
  const result = deferred();
  const c = fixture({ cart: [item], orderResult: result.promise });
  const pending = c.checkout(checkoutEvent());
  await sent(c);
  edit(c, [secondItem]);
  result.resolve(accepted);
  await pending;
  assert.equal(c.order.id, "order-a");
  assert.equal(c.session.state, "completed");
  assert.deepEqual(c.cart, [secondItem]);
  assert.equal(c.cartOpen, true);
  assert.equal(c.checkoutOpen, false);
});

test("a late direct checkout error cannot change a new route's error or spinner", async () => {
  const result = deferred();
  const c = fixture({ cart: [item], orderResult: result.promise });
  const pending = c.checkout(checkoutEvent());
  await sent(c);
  open(c, a, "store:new-route");
  c.error = "The current route has its own banner.";
  c.isSending = true;
  result.reject(new Error("Late direct fixture error."));
  await pending;
  assert.equal(c.error, "The current route has its own banner.");
  assert.equal(c.isSending, true);
});

test("a late fixture receipt never appends to the new conversation or overwrites either cache", async () => {
  const result = deferred();
  const c = fixture({ imageResult: result.promise });
  const pending = c.sendChatImage(receipt, receiptPayment);
  await sent(c);
  open(c, b);
  c.isSending = true;
  result.resolve(imageAccepted);
  assert.equal(await pending, false, "the new form must not report sent");
  assert.equal(c.calls[0].id, a.sessionId);
  assert.deepEqual(c.messages.map(({ text }) => text), ["Only conversation B."]);
  assert.equal(c.cacheWrites.length, 0);
  assert.equal(c.messagesCacheRef.current.size, 0);
  assert.equal(c.isSending, true);
});

test("a retired image is not posted after local image preparation, and late failures stay in their scope", async () => {
  const preparation = deferred();
  const c = fixture();
  let begun = false;
  c.compressUploadImage = () => { begun = true; return preparation.promise; };
  const pending = c.sendChatImage(receipt, receiptPayment);
  await nextTick();
  assert.equal(begun, true);
  open(c, b);
  c.retireChatPost();
  assert.equal(c.isSending, false);
  preparation.resolve({ url: "fixture:prepared-but-never-sent" });
  assert.equal(await pending, false);
  assert.deepEqual(c.calls, []);

  const result = deferred();
  const late = fixture({ imageResult: result.promise });
  const old = late.sendChatImage(receipt, receiptPayment);
  await sent(late);
  open(late, { ...a, sessionToken: "unrelated-token-rotation" });
  late.error = "Current scope's banner.";
  late.isSending = true;
  result.reject(new Error("Late fixture receipt error."));
  assert.equal(await old, false);
  assert.equal(late.error, "Current scope's banner.");
  assert.equal(late.isSending, true);
});

test("authenticated same-conversation form renewal may retry exactly once; receipt remains in its own transcript", async () => {
  const renewed = { ...a, sessionToken: "authenticated-rotated-token" };
  for (const kind of ["ORDER", "IMAGE"]) {
    const c = fixture({ user: { uid: "fixture-buyer", isAnonymous: false }, cart: [item], imageResult: imageAccepted, orderResult: accepted });
    let renewals = 0;
    c.resumePublicChatSession = async (id) => {
      assert.equal(id, a.sessionId);
      ++renewals;
      return renewed;
    };
    c.runChatRequest = vm.runInContext("useChatSessionRecovery(session, user, chatRoute, acceptChatRenewal)", c);
    const transport = kind === "ORDER" ? "createPublicChatOrder" : "sendPublicChatImage";
    const send = c[transport];
    c[transport] = (id, token, ...rest) => {
      const response = send(id, token, ...rest);
      if (token === a.sessionToken) throw Object.assign(new Error("Expired test proof"), { code: "chat_session_expired" });
      return response;
    };
    if (kind === "ORDER") await c.checkout(checkoutEvent());
    else assert.equal(await c.sendChatImage(receipt, receiptPayment), true);
    assert.equal(renewals, 1);
    assert.deepEqual(c.calls.filter(({ method }) => method === kind).map(({ token }) => token),
      [a.sessionToken, renewed.sessionToken]);
    assert.equal(c.session.sessionToken, renewed.sessionToken);
    assert.equal(c.isSending, false);
    if (kind === "ORDER") assert.equal(c.order.id, "order-a");
    else {
      assert.equal(c.calls[1].payment.amount, "19.95");
      assert.deepEqual(plain(c.messages.map(({ text }) => text)), [
        imageAccepted.caption, imageAccepted.message,
      ]);
      assert.equal(c.messages[0].privateAttachment.id, "attachment-a");
      assert.deepEqual([...c.messagesCacheRef.current.keys()], [a.sessionId]);
      assert.equal(c.cacheWrites.filter(([key]) => key === a.sessionId).length, 1);
    }
  }
});

const historyPage = (key, prefix = "private") => ({
  messages: [{ id: `id-${key}`, role: "seller", message: `Only ${key} ${prefix} fixture.` }],
  nextCursor: `cursor-${key}`, hasMore: true,
});

test("an earlier history page cannot prepend the other chat's messages or move the current cursor", async () => {
  const older = deferred();
  const c = fixture({ messages: [{ id: "latest-a", role: "seller", text: "Original A." }] });
  c.resumePublicChatSession = async (id) => ({ ...b, sessionId: id });
  c.getPublicChatMessages = (id, token, options) => {
    c.calls.push({ method: "GET", id, token, options });
    return id === a.sessionId ? older.promise : historyPage("B");
  };
  const pending = c.loadOlderChatMessages();
  await sent(c);
  assert.equal(c.calls[0].options.before, "latest-a");
  assert.equal(c.isLoadingOlderMessages, true);
  await c.handleResumeChat({ id: b.sessionId });
  assert.equal(c.isLoadingOlderMessages, false);
  older.resolve(historyPage("A"));
  await pending;
  assert.deepEqual(plain(c.messages.map(({ id }) => id)), ["id-B"]);
  assert.equal(c.messageCursor, "cursor-B");
  assert.equal(c.receivedSellerMessageIds.current.has("id-A"), false);
  assert.deepEqual([...c.messagesCacheRef.current.keys()], [b.sessionId]);
});

test("the latest account selection keeps its transcript whether the older full GET succeeds late or fails", async () => {
  for (const rejectOlder of [false, true]) {
    const old = deferred();
    const c = fixture();
    c.resumePublicChatSession = async (id) => id === a.sessionId ? a : b;
    c.getPublicChatMessages = (id, token, options) => {
      c.calls.push({ method: "GET", id, token, options });
      return id === a.sessionId ? old.promise : historyPage("B");
    };
    const pending = c.handleResumeChat({ id: a.sessionId });
    await sent(c);
    await c.handleResumeChat({ id: b.sessionId });
    c.error = "Keep the current chat's banner.";
    if (rejectOlder) old.reject(new Error("A stale fixture history error."));
    else old.resolve(historyPage("A"));
    await pending;
    assert.deepEqual(c.session, b);
    assert.deepEqual(plain(c.messages.map(({ id }) => id)), ["id-B"]);
    assert.equal(c.messageCursor, "cursor-B");
    assert.equal(c.error, "Keep the current chat's banner.");
    assert.deepEqual([...c.messagesCacheRef.current.keys()], [b.sessionId]);
  }
});

test("a late first-stage resume cannot adopt its credential or read its history after a newer selection", async () => {
  const auth = deferred();
  const c = fixture();
  c.resumePublicChatSession = (id) => id === a.sessionId ? auth.promise : Promise.resolve(b);
  c.getPublicChatMessages = (id, token, options) => {
    c.calls.push({ method: "GET", id, token, options });
    return historyPage("B");
  };
  const pending = c.handleResumeChat({ id: a.sessionId });
  await c.handleResumeChat({ id: b.sessionId });
  auth.resolve({ ...a, sessionToken: "do-not-adopt-old-proof" });
  await pending;
  assert.deepEqual(c.session, b);
  assert.equal(c.localSaved.sessionToken, b.sessionToken);
  assert.deepEqual(c.calls.map(({ id }) => id), [b.sessionId]);
});

test("an older page returning after a route change cannot set the new cursor, banner or loader", async () => {
  const get = deferred();
  const c = fixture({ messageCursor: "start-cursor" });
  c.getPublicChatMessages = () => get.promise;
  const pending = c.loadOlderChatMessages();
  open(c, a, "store:other-product");
  c.error = "Other product’s banner.";
  c.messageCursor = "Other product’s cursor.";
  c.isLoadingOlderMessages = true;
  get.reject(new Error("Old history error."));
  await pending;
  assert.equal(c.messageCursor, "Other product’s cursor.");
  assert.equal(c.error, "Other product’s banner.");
  assert.equal(c.isLoadingOlderMessages, true);
  assert.equal(c.cacheWrites.length, 0);
});

test("a failed history GET for a newly accepted chat never shows the previous transcript or cursor", async () => {
  const c = fixture({ messageCursor: "cursor-A", messages: [{ id: "only-a", text: "Original A" }], hasMoreMessages: true });
  const cached = [{ id: "cached-b", role: "seller", text: "Only B cached fixture." }];
  c.messagesCacheRef.current.set(b.sessionId, cached);
  c.resumePublicChatSession = async () => b;
  c.getPublicChatMessages = async () => { throw new Error("Fixture history temporarily unavailable."); };
  await c.handleResumeChat({ id: b.sessionId });
  assert.deepEqual(c.session, b);
  assert.deepEqual(c.messages, cached);
  assert.equal(c.hasMoreMessages, false);
  assert.equal(c.messageCursor, null);
  assert.equal(c.error, "Fixture history temporarily unavailable.");
  assert.equal(c.isResumingChat, false);
});

test("explicit account resume accepts only the right chat and keeps the current spinner while its history is loading", async () => {
  const old = deferred();
  const latest = deferred();
  const c = fixture();
  c.resumePublicChatSession = (id) => id === a.sessionId ? old.promise : Promise.resolve(b);
  c.getPublicChatMessages = (id, token, options) => {
    c.calls.push({ method: "GET", id, token, options });
    return latest.promise;
  };
  const first = c.handleResumeChat({ id: a.sessionId });
  const second = c.handleResumeChat({ id: b.sessionId });
  await sent(c);
  old.resolve(a);
  await first;
  assert.equal(c.isResumingChat, true);
  latest.resolve({ messages: [], nextCursor: "cannot-use-unavailable-page-token" });
  await second;
  assert.equal(c.session.sessionId, b.sessionId);
  assert.equal(c.isResumingChat, false);
  assert.equal(c.hasMoreMessages, false);
  assert.equal(c.messageCursor, null);
  assert.match(c.messages[0].text, /Welcome back/);

  const wrong = fixture();
  wrong.resumePublicChatSession = async () => a;
  await wrong.handleResumeChat({ id: b.sessionId });
  assert.equal(wrong.calls.length, 0);
  assert.equal(wrong.cacheWrites.length, 0);
  assert.match(wrong.error, /Failed to resume/);
});

test("ordinary same-chat older history uses the server cursor, deduplicates and can renew verified credentials", async () => {
  const c = fixture({ user: { uid: "synthetic-buyer", isAnonymous: false }, messageCursor: "server-cursor",
    messages: [{ id: "already", role: "seller", text: "Latest own message." }] });
  const renewed = { ...a, sessionToken: "authorized-paging-token" };
  c.resumePublicChatSession = async () => renewed;
  c.runChatRequest = vm.runInContext("useChatSessionRecovery(session, user, chatRoute, acceptChatRenewal)", c);
  c.getPublicChatMessages = (id, token, options) => {
    c.calls.push({ method: "GET", id, token, options });
    if (token === a.sessionToken) throw Object.assign(new Error("Expired fixture"), { code: "chat_session_expired" });
    const page = historyPage("older-own");
    return { ...page, messages: [...page.messages, { id: "already", role: "seller", message: "Duplicate fixture." }] };
  };
  await c.loadOlderChatMessages();
  assert.deepEqual(c.calls.map(({ token }) => token), [a.sessionToken, renewed.sessionToken]);
  assert.ok(c.calls.every(({ options }) => options.before === "server-cursor" && options.limit === 10));
  assert.deepEqual(plain(c.messages.map(({ id }) => id)), ["id-older-own", "already"]);
  assert.equal(c.messageCursor, "cursor-older-own");
  assert.equal(c.isLoadingOlderMessages, false);
  assert.equal(c.hasMoreMessages, true);
  assert.deepEqual([...c.messagesCacheRef.current.keys()], [a.sessionId]);
});
