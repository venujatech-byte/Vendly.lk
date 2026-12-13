import test from "node:test";
import assert from "node:assert/strict";
import { summarizeChats } from "../src/services/chatAnalytics.js";

const report = { today: "2026-12-13", sessions: [
  { id: "a", channel: "whatsapp", metrics: { turns: 10, microUSD: 500, orders: 1, checkout: true },
    daily: { "2026-12-12": { turns: 2, checkout: true, latencyMs: [100] },
      "2026-12-13": { turns: 1, checkout: true, orders: 1, latencyMs: [900], microUSD: 25 } },
    gaps: ["older", "ANC"], datedGaps: [{ day: "2026-12-13", topic: "ANC" }] },
  { id: "b", channel: "website", metrics: { turns: 1, unpriced: 1 },
    daily: { "2026-12-12": { turns: 1, unpriced: 1 } }, gaps: ["ANC"], datedGaps: [] },
] };

test("dated totals exclude older spending and count a chat only once", () => {
  const { total, topics } = summarizeChats(report, 7, "whatsapp");
  assert.equal(total.turns, 3);
  assert.equal(total.chats, 1);
  assert.equal(total.checkouts, 1);
  assert.equal(total.p95, 900);
  assert.equal(total.microUSD, 25);
  assert.equal(total.priced, true);
  assert.deepEqual(topics, [{ topic: "ANC", session: "a", count: 1 }]);
});

test("older totals and gaps are visible separately from daily usage", () => {
  const { total, daily, topics } = summarizeChats(report, 0, "");
  assert.equal(total.turns, 11);
  assert.equal(total.priced, false);
  assert.equal(daily["2026-12-13"].priced, true);
  assert.equal(daily["2026-12-12"].priced, false);
  assert.equal(topics[0].count, 2);
  assert.equal(summarizeChats(report, 1, "").total.turns, 1);
});
