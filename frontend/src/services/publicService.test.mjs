import assert from "node:assert/strict";
import { registerHooks } from "node:module";
import { test } from "node:test";

const serviceUrl = new URL("./publicService.js", import.meta.url);
const hook = registerHooks({
  resolve(specifier, context, nextResolve) {
    if (context.parentURL === serviceUrl.href && specifier === "./apiClient") {
      return { url: "public-store-test:api", shortCircuit: true };
    }
    return nextResolve(specifier, context);
  },
  load(url, context, nextLoad) {
    if (url === "public-store-test:api") {
      return {
        format: "module", shortCircuit: true,
        source: "export const apiRequest = (...args) => globalThis.__publicStoreRequest(...args);",
      };
    }
    return nextLoad(url, context);
  },
});
const { getPublicStore } = await import(serviceUrl.href);
hook.deregister();

test("storefront loads every page and passes the same cancellation signal", async () => {
  const signal = new AbortController().signal;
  const business = { id: "store" };
  const calls = [];
  globalThis.__publicStoreRequest = async (path, options) => {
    calls.push(path);
    assert.equal(options.signal, signal);
    assert.equal(options.requiresAuthentication, false);
    return calls.length === 1
      ? { business, products: [{ id: "first" }], nextCursor: "page & one" }
      : { business, products: [{ id: "last" }], nextCursor: null };
  };

  assert.deepEqual(await getPublicStore("store", { signal }), {
    business, products: [{ id: "first" }, { id: "last" }],
  });
  assert.deepEqual(calls, ["/public/stores/store", "/public/stores/store?after=page+%26+one"]);
});
