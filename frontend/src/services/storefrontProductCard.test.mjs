import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { runInNewContext } from "node:vm";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { Bot, Check, CheckCircle2, Package, Search, ShoppingCart, Sparkles, Star, X } from "lucide-react";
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
  section("const isAvailable =", "const MAX_CART_QUANTITY"),
  section("function money(", "function getInitialView("),
  section("function ProductDetailModal(", "// The model answers"),
].join("\n"), "StorefrontProductCard.jsx", { jsx: { runtime: "classic" } });
const layout = ({ as = "div", className, children }) => React.createElement(as, { className }, children);
const { ProductCard, ProductDetailModal } = runInNewContext(code + "\n({ProductCard, ProductDetailModal})", {
  React, Bot, Check, CheckCircle2, Package, Search, ShoppingCart, Sparkles, Star, X, storefrontText,
  useState: React.useState, useEffect: React.useEffect, ScrollReveal: layout, Reveal: layout,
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


const alignedVariant = { id: "aligned", inStock: true, sellingPriceMinor: fixture.sellingPriceMinor };
const wideVariant = { id: "wide", inStock: true, sellingPriceMinor: 259975 };
const renderPriceCard = (variants, locale = "en") => renderToStaticMarkup(React.createElement(ProductCard, {
  position: 0, product: { ...fixture, inStock: true, variants, compareAtPriceMinor: 240000 },
  cart: [], chatLanguage: locale,
}));

const renderPriceDetails = (variants, locale = "en") => renderToStaticMarkup(React.createElement(ProductDetailModal, {
  product: { ...fixture, inStock: true, variants, compareAtPriceMinor: 240000 },
  cart: [], reviews: [], chatLanguage: locale,
}));

for (const [locale, notice] of [
  ["en", "Price isn’t shown here."],
  ["si", "මිල මෙතැන පෙන්වන්නේ නැහැ."],
  ["ta", "விலை இங்கே காட்டப்படவில்லை."],
]) {
  test(`a differently priced remaining sellable variant never borrows the base price: ${locale}`, () => {
    const html = renderPriceCard([wideVariant], locale);
    assert.ok(html.includes(`class="storefront-product-card__price">${notice}</strong>`));
    assert.doesNotMatch(html, /storefront-product-card__compare-price|storefront-product-card__discount|Rs [0-9]/);
    assert.match(html, /class="storefront-product-card__stock-tag"/);
    assert.doesNotMatch(html, /<button[^>]*class="storefront-product-card__cart-btn[^"]*"[^>]* disabled/);
    const detail = renderPriceDetails([wideVariant], locale);
    assert.ok(detail.includes(`class="storefront-product-modal__price"><strong>${notice}</strong>`));
    assert.ok(!detail.includes(`<dt>${storefrontText(locale).specPrice}</dt>`));
    assert.doesNotMatch(detail, /Rs [0-9]/);
  });
}

test("one matching option does not make a single price truthful for both buyable options", () => {
  const html = renderPriceCard([alignedVariant, wideVariant]);
  assert.match(html, /Price isn’t shown here/);
  assert.match(html, /Choose an option/);
  assert.doesNotMatch(html, /storefront-product-card__compare-price|storefront-product-card__discount|Rs [0-9]/);
});

for (const [label, variants] of [
  ["one aligned buyable option", [alignedVariant]],
  ["equal prices across buyable options", [alignedVariant, { ...alignedVariant, id: "equal-second" }]],
  ["a different unavailable option", [alignedVariant, { ...wideVariant, inStock: false }]],
  ["a legacy option without a confirmed amount", [alignedVariant, { id: "missing-price", inStock: true }]],
]) {
  test(`preserves the usual published base and discount when disagreement is not proven: ${label}`, () => {
    const html = renderPriceCard(variants);
    assert.match(html, /storefront-product-card__price">Rs 2,199\.5<\/strong>/);
    assert.match(html, /storefront-product-card__compare-price">Rs 2,400<\/small>/);
    assert.match(html, /storefront-product-card__discount">-8%<\/span>/);
    assert.doesNotMatch(html, /Price isn’t shown here/);
    const detail = renderPriceDetails(variants);
    assert.match(detail, /storefront-product-modal__price"><strong>Rs 2,199\.5<\/strong><small>Rs 2,400<\/small>/);
    assert.ok(detail.includes(`<dt>${storefrontText("en").specPrice}</dt><dd>Rs 2,199.5</dd>`));
  });
}
