import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { runInNewContext } from "node:vm";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { Check, CheckCircle2, Package, Search, ShoppingCart, Sparkles, Star } from "lucide-react";
import { transformWithOxc } from "vite";
import { storefrontText } from "../data/storefrontText.js";

// Render the actual catalogue card and its stock helper without mounting the
// surrounding storefront, which performs auth/network work. Only motion is stubbed.
const page = await readFile(new URL("../pages/StorefrontPage.jsx", import.meta.url), "utf8");
function section(start, end) {
  const from = page.indexOf(start);
  const to = page.indexOf(end, from);
  assert.ok(from >= 0 && to > from, `The tested storefront source must contain ${start}`);
  return page.slice(from, to);
}
const { code } = await transformWithOxc([
  section("const isAvailable =", "const availabilityText"),
  section("function money(", "function productMediaUrls("),
  section("function ProductCard(", "// The model answers"),
].join("\n"), "StorefrontProductCard.jsx", { jsx: { runtime: "classic" } });
const ProductCard = runInNewContext(code + "\nProductCard", {
  React, Check, CheckCircle2, Package, Search, ShoppingCart, Sparkles, Star, storefrontText,
  ScrollReveal: ({ as, className, children }) => React.createElement(as, { className }, children),
});

const fixture = {
  id: "paper-lantern", name: "Fictional Paper Lantern", categoryName: "Lighting",
  sellingPriceMinor: 219950, approvedReviewCount: 0,
  variants: [{ id: "paper-lantern-standard", inStock: true }],
};
for (const [label, fields, available, reviews] of [
  ["sold out without reviews", { inStock: false, variants: [] }, false, 0],
  ["in stock without reviews", { inStock: true, availableStock: 0 }, true, 0],
  ["sold out with reviews", { inStock: false, availableStock: 8, approvedReviewCount: 4 }, false, 4],
  ["in stock with reviews", { inStock: true, approvedReviewCount: 3 }, true, 3],
  ["old card with no stock fields", {}, false, 0],
  ["old card with positive availability", { availableStock: 2 }, true, 0],
]) {
  test(`catalogue card renders one truthful stock presentation: ${label}`, () => {
    const html = renderToStaticMarkup(React.createElement(ProductCard, {
      position: 0, product: { ...fixture, ...fields }, cart: [], chatLanguage: "en",
    }));
    const soldOut = /class="storefront-product-card__stock-badge is-out">Out of stock<\/span>/;
    const inStock = /class="storefront-product-card__stock-tag">[^]*?In stock<\/span>/;
    assert.equal(soldOut.test(html), !available);
    assert.equal(inStock.test(html), available && !reviews);
    const rating = html.match(/class="storefront-product-card__rating">([^]*?)<\/span>/);
    assert.equal(Boolean(rating), reviews > 0);
    if (reviews) assert.ok(rating[1].endsWith(String(reviews)));
    const addButton = html.match(/<button[^>]*class="storefront-product-card__cart-btn[^"]*"[^>]*>/)?.[0];
    assert.ok(addButton);
    assert.equal(/\sdisabled=""/.test(addButton), !available);
  });
}
