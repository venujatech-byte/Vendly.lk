import assert from "node:assert/strict";
import { registerHooks } from "node:module";
import { test } from "node:test";

import {
  activeCheckoutQuote, chatSessionStorageKey, chatCartFromSummary,
  checkoutButtonOptions, checkoutMessageFields, sameChatReply,
} from "./storefrontChat.js";

// Product links share registered-customer storage only within the same verified store/account.
test("registered customers reuse one store key across product links", () => {
  const user = { uid: "customer-a", isAnonymous: false };
  const store = chatSessionStorageKey("store-a", "", user, "business-a");
  assert.equal(store, chatSessionStorageKey(undefined, "product-a", user, "business-a"));
  assert.equal(store, chatSessionStorageKey("store-a", "product-b", user, "business-a"));
  assert.notEqual(store, chatSessionStorageKey("store-b", "product-a", user, "business-b"));
  assert.notEqual(store, chatSessionStorageKey("store-a", "", { uid: "customer-b" }, "business-a"));
});

test("guest and legacy keys retain their existing identities", () => {
  const guest = { uid: "guest-a", isAnonymous: true };
  assert.equal(chatSessionStorageKey("store-a", "product-a", guest, "business-a"), "vendly-chat-session:product:product-a:guest-a");
  assert.equal(chatSessionStorageKey("store-a", "", null, "business-a"), "vendly-chat-session:store:store-a:guest");
  assert.equal(chatSessionStorageKey("store-a", "product-a", { uid: "customer-a" }), "vendly-chat-session:product:product-a:customer-a");
});

test("restored carts retain prices, images and the existing stock fallback behavior", () => {
  const summary = [{ variantId: "variant-a", productName: "Synthetic item", unitPriceMinor: 1250, quantity: 2 }];
  const current = [{ variantId: "variant-a", imageUrl: "synthetic-image", availableStock: 6 }];
  const products = [{ variants: [{ id: "variant-a", availableStock: 9 }] }];
  const restored = chatCartFromSummary(summary, current, products)[0];
  assert.equal(restored.sellingPriceMinor, 1250);
  assert.equal(restored.quantity, 2);
  assert.equal(restored.imageUrl, "synthetic-image");
  assert.equal(restored.availableStock, 9);
  assert.equal(chatCartFromSummary(summary, current, [])[0].availableStock, 6);
  assert.equal(chatCartFromSummary(summary, [], [])[0].availableStock, 2);
  assert.deepEqual(chatCartFromSummary([], current, products), []);
});

// Exercise the real public API helpers while replacing only network transport.
const calls = [];
globalThis.__vendlySharedChatRequest = async (path, options) => { calls.push({ path, options }); return {}; };
const moduleUrl = new URL("./publicService.js", import.meta.url);
const hook = registerHooks({
  resolve(specifier, context, nextResolve) {
    if (context.parentURL === moduleUrl.href && specifier === "./apiClient") {
      return { url: "shared-chat-test:api", shortCircuit: true };
    }
    return nextResolve(specifier, context);
  },
  load(url, context, nextLoad) {
    if (url === "shared-chat-test:api") return {
      format: "module", shortCircuit: true, source: "export const apiRequest = globalThis.__vendlySharedChatRequest;",
    };
    return nextLoad(url, context);
  },
});
const { getPublicChatMessages, sendPublicChatImage, sendPublicChatMessage } = await import(moduleUrl.href);
hook.deregister();

test("history and uploads send available Firebase proof without requiring guest sign-in", async () => {
  await getPublicChatMessages("chat-a", "synthetic-token", { before: "older", limit: 10 });
  await sendPublicChatImage("chat-a", "synthetic-token", "synthetic-image", "Synthetic caption");
  const payment = { orderId: "order-a", amount: "2,500.00", submissionId: "a".repeat(32) };
  await sendPublicChatImage("chat-a", "synthetic-token", "synthetic-slip", "", payment);
  for (const { options } of calls) {
    assert.equal(options.requiresAuthentication, "optional");
    assert.equal(options.headers["X-Chat-Session-Token"], "synthetic-token");
  }
  assert.match(calls[0].path, /before=older/);
  assert.deepEqual(calls[1].options.body, { image: "synthetic-image", caption: "Synthetic caption" });
  assert.deepEqual(calls[2].options.body, { image: "synthetic-slip", caption: "", payment });
});

const olderQuoteCard = {
  role: "assistant", action: "confirm-order", text: "Confirm LKR 276.62.",
  state: "awaiting-confirmation", checkoutQuoteRevision: "fixture-older",
};
const newerQuoteCard = { ...olderQuoteCard, checkoutQuoteRevision: "fixture-current" };

test("only the last authoritative quote remains actionable through a neutral checkout turn", () => {
  const messages = [
    olderQuoteCard, newerQuoteCard,
    { role: "assistant", action: "show-cart", state: "awaiting-confirmation", text: "Your cart…" },
  ];
  assert.strictEqual(activeCheckoutQuote(messages, "awaiting-confirmation"), newerQuoteCard);
  assert.notStrictEqual(activeCheckoutQuote(messages, "awaiting-confirmation"), olderQuoteCard);
  assert.strictEqual(activeCheckoutQuote(messages, "completed"), null);
  assert.strictEqual(activeCheckoutQuote(messages, "browsing"), null);
  assert.notEqual(sameChatReply(olderQuoteCard, newerQuoteCard), true, "do not deduplicate same-price carrier cards");
  assert.equal(sameChatReply(newerQuoteCard, { ...newerQuoteCard, text: "Same card with rich display" }), true);
});

test("unavailable, invalidated, rejected and completed replies do not resurrect an older card", () => {
  for (const invalidating of [
    { role: "assistant", action: "checkout-delivery-unavailable", state: "awaiting-confirmation" },
    { role: "assistant", action: "conversation", checkoutQuoteInvalidated: true },
    { role: "assistant", action: "order-confirmed" },
    { role: "assistant", action: "collect-name", state: "collecting-name" },
    { ...newerQuoteCard, checkoutQuoteRejected: true },
  ]) {
    assert.strictEqual(activeCheckoutQuote([olderQuoteCard, invalidating], "awaiting-confirmation"), null);
  }
  const { checkoutQuoteRevision, ...historical } = olderQuoteCard;
  assert.strictEqual(activeCheckoutQuote([historical], "awaiting-confirmation"), null);
  assert.deepEqual(checkoutMessageFields(null), {});
  assert.deepEqual(checkoutMessageFields(newerQuoteCard), {
    state: "awaiting-confirmation", checkoutQuoteRevision: "fixture-current",
  });
});

test("real storefront request sends only the clicked card revision; typing still omits it", async () => {
  const start = calls.length;
  const command = "confirm order";
  await sendPublicChatMessage("fixture-session", "fixture-token", command, checkoutButtonOptions(command, newerQuoteCard));
  await sendPublicChatMessage("fixture-session", "fixture-token", "change order", checkoutButtonOptions("change order", newerQuoteCard));
  await sendPublicChatMessage("fixture-session", "fixture-token", command);
  assert.deepEqual(calls.slice(start).map(({ options }) => options.body), [
    { message: command, checkoutQuoteRevision: "fixture-current" },
    { message: "change order", checkoutQuoteRevision: "fixture-current" },
    { message: command },
  ]);
  assert.deepEqual(checkoutButtonOptions("show my cart", newerQuoteCard), {});
});

test("repeated unavailable text does not overwrite another quote's invalidation", () => {
  const oldInvalidation = {
    role: "assistant", state: "awaiting-confirmation", action: "checkout-delivery-unavailable",
    text: "No order was placed.", checkoutQuoteInvalidated: true,
    invalidatedCheckoutQuoteRevision: olderQuoteCard.checkoutQuoteRevision,
  };
  const newInvalidation = {
    ...oldInvalidation, invalidatedCheckoutQuoteRevision: newerQuoteCard.checkoutQuoteRevision,
  };
  assert.equal(sameChatReply(oldInvalidation, newInvalidation), false);
  assert.equal(activeCheckoutQuote([olderQuoteCard, newerQuoteCard, newInvalidation], "awaiting-confirmation"), null);
  assert.strictEqual(
    activeCheckoutQuote([olderQuoteCard, newerQuoteCard, oldInvalidation], "awaiting-confirmation"),
    newerQuoteCard,
  );
});
