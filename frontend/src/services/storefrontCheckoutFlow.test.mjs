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
  section("  function isCurrentChatPost(", "\n  const [checkoutAuthority"),
  section("  function acceptChatRenewal(", "\n  const runChatRequest"),
  section("  function markBrowserCartEdited(", "\n  const [customer"),
  section("  function retireChatPost(", "\n  useEffect("),
  section("  async function refreshCheckoutQuote(", "\n  useEffect(() => {\n    if (browserCheckoutScope)"),
  section("  async function ensureChatSession(", "\n  // Reuse the private chat"),
  section("  function restoreCheckoutBasket(", "\n  // Product share links"),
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
    cartEditedRef: { current: false }, cartEditVersion: { current: 0 }, browserCartRef: { current: [] },
    storeCode: "store", linkType: "store", activeProductCode: "", business: { id: "fictional-shop" },
    user: null, products: [], cart: [], customer: {}, messages: [], localSaved: a, isSending: false,
    order: null, history, calls: [], cacheWrites: [], messagesCacheRef: { current: new Map() },
    voices: [], CHAT_LANGUAGE_TO_VOICE: { ta: "ta-LK" }, ...changes,
  };
  Object.defineProperty(c, "browserCheckoutScope", { get: () => scope(c.session) });
  Object.defineProperty(c, "liveCheckoutAuthority", { get: () =>
    c.checkoutAuthority?.scope === scope(c.session) ? c.checkoutAuthority : null });
  for (const [name, field] of Object.entries({
    Cart: "cart", Messages: "messages", Session: "session", ErrorMessage: "error", CheckoutAuthority: "checkoutAuthority",
    CheckoutRecoveryScope: "checkoutRecoveryScope", HasMoreMessages: "hasMoreMessages", MessageText: "messageText",
    IsSending: "isSending", Customer: "customer", ConfirmedOrder: "order", ChatLanguage: "language", VoiceLanguage: "voice",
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
