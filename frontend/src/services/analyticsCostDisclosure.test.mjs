/* Actual compiled JSX, real React server rendering, offline fixture state. */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { transformWithOxc } from "vite";

const jsx = [
  "../pages/AnalyticsPage", "../pages/OverviewPage", "../components/CustomerProfitability",
  "../components/SalesChannelPerformance", "../components/RecordedCostBasisNote", "../components/StatCard",
  "../components/PageLoader", "../components/TablePagination",
];
const clientServices = ["./analyticsService", "./readCache", "../hooks/useTablePagination", "../utils/permissions"];
const urls = (names, extension) => names.map((name) => new URL(name + extension, import.meta.url));
const components = urls(jsx, ".jsx");
const services = urls(clientServices, ".js");
const source = new Map(await Promise.all(components.map(async (url) => {
  const { code } = await transformWithOxc(readFileSync(url, "utf8"), url.pathname, { jsx: { runtime: "automatic" } });
  return [url.href, code];
})));
const imports = new Set([...components, ...services].map((url) => url.href));
const pageHooks = new Set(components.slice(0, 2).map((url) => url.href));
const prefix = "vendly-cost_disclosure:";
const passthrough = `
import { createElement } from "react";
export function Reveal({as="div", children, effect, lead, position, ref, ...attrs}) {
  return createElement(as, attrs, children);
}
export const ScrollReveal = Reveal;
export const PressButton = (props) => Reveal({ ...props, as: "button" });
export const ProgressBar = ({as="i", width}) => createElement(as, {style:{width}});
export const ChartBar = ({className, height}) => createElement("i", {className, style:{height}});
export const useChartMotion = () => ({enabled:false});
export const useMotionEnabled = () => false;
`;
const mocks = {
  "/page-hooks": `export * from "react"; import { useState as reactUseState } from "react";
    export const useState = (initial) => reactUseState(globalThis.__costFixture.next(initial));`,
  "/router": `import { createElement } from "react";
    export const useSearchParams = () => [new URLSearchParams(globalThis.__costFixture.query), ()=>{}];
    export const Link = ({to, children, ...attrs}) => createElement("a", {...attrs, href:to}, children);`,
  "/auth": "export const useAuth = () => globalThis.__costFixture.auth;",
  "/motion": passthrough,
  "/motion-react": `import { createElement } from "react"; export const m = {div: ({initial, animate, transition, children, ...attrs}) => createElement("div",attrs,children)};`,
  "/api": "export const apiRequest = () => { throw Error('unexpected network'); }; export const apiFileRequest = apiRequest;",
  "/custom-select": `import { createElement } from "react"; export default ({children, ...attrs}) => createElement("select",attrs,children);`,
  "/css": "",
  "/image": 'export default "synthetic-logo.png";',
};
const hook = registerHooks({
  resolve(name, context, next) {
    if (context.parentURL?.startsWith(prefix)) return next(name, { ...context, parentURL: import.meta.url });
    if (!imports.has(context.parentURL)) return next(name, context);
    const local = (suffix) => ({ url: prefix + suffix, shortCircuit: true });
    if (name === "react" && pageHooks.has(context.parentURL)) return local("/page-hooks");
    if (name === "react-router-dom") return local("/router");
    if (name === "motion/react") return local("/motion-react");
    if (name.endsWith("authContextValue")) return local("/auth");
    if (name.endsWith("/Motion")) return local("/motion");
    if (name.endsWith("/CustomSelect")) return local("/custom-select");
    if (name === "./apiClient") return local("/api");
    if (name.endsWith(".css")) return local("/css");
    if (name.endsWith(".png")) return local("/image");
    if (!name.startsWith(".")) return next(name, context);
    for (const suffix of [".jsx", ".js"]) {
      const url = new URL(name + suffix, context.parentURL);
      if (imports.has(url.href)) return next(url.href, context);
    }
    return local("/passthrough-" + name.split("/").at(-1));
  },
  load(url, context, next) {
    if (source.has(url)) return { format: "module", source: source.get(url), shortCircuit: true };
    if (!url.startsWith(prefix)) return next(url, context);
    const key = url.slice(prefix.length);
    return { format: "module", source: mocks[key] ?? `import { createElement } from "react";
      export default () => createElement("div", {"data-isolated-widget":${JSON.stringify(key.slice("/passthrough-".length))}});`, shortCircuit: true };
  },
});
const [Analytics, Home, Customer, Channels] = await Promise.all(components.slice(0, 4).map(async (url) => (await import(url.href)).default));
hook.deregister();

const rendered = (Component, { seeds = [], view = "overview", props = {} } = {}) => {
  const remaining = [...seeds];
  globalThis.__costFixture = {
    auth: { business: { id: "fixture-local-seller" }, membership: { role: "owner" } },
    next(initial) { return remaining.length ? remaining.shift() : initial; },
    query: { view },
  };
  try { return renderToStaticMarkup(createElement(Component, props)); }
  finally { delete globalThis.__costFixture; }
};

const finance = { productRevenueMinor: 114093, costOfGoodsMinor: 30000, grossProfitMinor: 84093, averageOrderValueMinor: 57047 };
const performance = { grossMarginPercent: 73.7 };
const sameNote = /<p class="recorded-cost-basis-note">These estimates use Vendly’s recorded unit costs\. Historical stock changes may not be fully reflected\.<\/p>/;
const report = { financials: finance, performance,
  productProfitability: [{ id:"product", name:"Synthetic Parcel", quantity:3, revenueMinor:114093, costOfGoodsMinor:30000,
    grossProfitMinor:84093, grossMarginPercent:73.7 }],
  customerProfitability: {
    summary: { ...finance, customerCount:1 },
    customers: [{ ...finance, id:"customer", name:"Synthetic Buyer", orderCount:1, deliveredOrderCount:1,
      profitabilityState:"profitable", grossMarginPercent:73.7, returnedOrderCount:0, returnRatePercent:0 }],
  },
  salesChannels: { summary: { ...finance, saleCount:1, unitsSold:3 }, channels: [{
    ...finance, id:"online", label:"Online orders", saleCount:1, unitsSold:3, grossMarginPercent:73.7,
    monthlyRevenue:[{month:"2026-12", revenueMinor:114093}],
  }] },
};

test("actual financial health and product summaries disclose costs without changing displayed values", () => {
  const html = rendered(Analytics, { seeds:[report] });
  assert.match(html, /Total Revenue<\/span><strong[^>]+>LKR 1,141<\/strong>/);
  assert.match(html, /Product revenue<\/span><strong>LKR 1,141<\/strong>/);
  assert.match(html, /Estimated cost of goods<\/span><strong>− LKR 300<\/strong>/);
  assert.match(html, /Estimated gross profit<\/span><strong>LKR 841<\/strong>/);
  assert.match(html, /Estimated gross margin<\/b><strong>73.7%/);
  assert.match(html, /estimated cost LKR 300/);
  assert.match(html, sameNote);
});

test("real dashboard tile describes estimates independently of the Analytics page", () => {
  const html = rendered(Home, { seeds:[report, null, false] });
  assert.match(html, /Product revenue<\/span><strong>LKR 1,141<\/strong>/);
  assert.match(html, /Estimated gross profit<\/span><strong>LKR 841<\/strong><small>73.7% estimated margin<\/small>/);
  assert.match(html, sameNote);
});

test("actual Customer profit and Sales channels tabs disclose estimates but keep revenue and other indicators", () => {
  const customers = rendered(Analytics, { seeds:[report], view:"customers" });
  assert.match(customers, sameNote);
  assert.match(customers, /Customer revenue<\/span><strong[^>]+>LKR 1,141/);
  assert.match(customers, /<th>Estimated product cost<\/th><th>Estimated gross profit<\/th><th>Estimated margin<\/th>/);
  assert.match(customers, /Synthetic Buyer/);
  assert.match(customers, /<td>LKR 300<\/td><td><strong class="is-profit">LKR 841/);
  const channels = rendered(Analytics, { seeds:[report], view:"channels" });
  assert.match(channels, sameNote);
  assert.match(channels, /Combined revenue<\/span><strong[^>]+>LKR 1,141/);
  assert.match(channels, /Estimated product cost<\/dt><dd>LKR 300/);
  assert.match(channels, /Estimated gross profit<\/dt><dd>LKR 841/);
  assert.match(channels, /Estimated gross margin<\/span><strong>73.7%/);
  assert.match(channels, /Revenue by channel/);
  assert.match(channels, /online LKR 1,141, shop LKR 0/);
});

test("missing/loading data and unrelated sales and ledger views do not get a cost notice", () => {
  assert.doesNotMatch(rendered(Home, { seeds:[null, null, false] }), sameNote);
  assert.match(rendered(Home, { seeds:[null, null, true] }), /Loading overview/);
  assert.match(rendered(Analytics), /Loading analytics/);
  assert.match(rendered(Customer, { props:{isLoading:false} }), /No customers match these filters/);
  assert.doesNotMatch(rendered(Customer, { props:{isLoading:true} }), sameNote);
  assert.match(rendered(Channels, { props:{isLoading:true} }), /Loading sales-channel performance/);
  assert.doesNotMatch(rendered(Channels, { props:{isLoading:true} }), sameNote);
  for (const view of ["ledger","cod","forecast","dead-stock"]) {
    const html = rendered(Analytics, { seeds:[report, {}, {}], view });
    assert.match(html, /data-isolated-widget/);
    assert.doesNotMatch(html, sameNote);
    assert.doesNotMatch(html, /Estimated gross profit/);
  }
});

test("confirmed empty report retains zero display and loss presentation stays signed", () => {
  const empty = rendered(Analytics, { seeds:[{ financials:{}, productProfitability:[] }] });
  assert.match(empty, /Total Revenue<\/span><strong[^>]+>LKR 0/);
  assert.match(empty, /Delivered product profitability will appear here/);
  assert.match(empty, sameNote);
  const customer = report.customerProfitability.customers[0];
  const loss = rendered(Customer, { props:{report:{ summary:report.customerProfitability.summary,
    customers:[{...customer, grossProfitMinor:-5700, grossMarginPercent:-5, profitabilityState:"loss"}]}}});
  assert.match(loss, /class="is-loss">LKR -57/);
  assert.match(loss, sameNote);
});
