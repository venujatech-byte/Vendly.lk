import assert from "node:assert/strict";
import test from "node:test";
import {
  defaultCodSettlementDate, editableCodEntries, formatCodDeliveredDate, formatCodMoney,
} from "./codSettlementHistory.js";

test("historical receipts are not offered for settlement edits, but current rows still are", () => {
  const active = { orderId: "open", isHistorical: false };
  assert.deepEqual(editableCodEntries([active, { orderId: "recorded", isHistorical: true }]), [active]);
});

test("COD history shows exact stored cents, grouping, zero and the variance sign", () => {
  assert.equal(formatCodMoney(0), "LKR 0.00");
  assert.equal(formatCodMoney(1), "LKR 0.01");
  assert.equal(formatCodMoney(-1), "LKR -0.01");
  assert.equal(formatCodMoney(66207), "LKR 662.07");
  assert.equal(formatCodMoney(1208), "LKR 12.08");
  assert.equal(formatCodMoney(123456789), "LKR 1,234,567.89");
  assert.equal(formatCodMoney(Number.MAX_SAFE_INTEGER), "LKR 90,071,992,547,409.91");
  assert.equal(formatCodMoney(Number.MIN_SAFE_INTEGER), "LKR -90,071,992,547,409.91");
});

test("COD amounts do not fabricate zero or round unsafe and malformed entries", () => {
  for (const value of [
    null, undefined, "", "66207", true, 1n, {}, NaN, Infinity, 12.25, -12.25,
    Number.MAX_SAFE_INTEGER + 1, Number.MIN_SAFE_INTEGER - 1,
  ]) {
    assert.equal(formatCodMoney(value), "—");
  }
});

test("COD delivery day uses Colombo across the UTC month cutoff", () => {
  const december = formatCodDeliveredDate("2026-12-01T08:00:00+05:30");
  assert.equal(formatCodDeliveredDate("2026-11-30T18:30:00Z"), december);
  assert.notEqual(formatCodDeliveredDate("2026-11-30T18:29:59Z"), december);
  assert.equal(formatCodDeliveredDate(undefined), "");
});


test("new settlement defaults switch at Colombo midnight without changing saved dates", () => {
  const before = new Date("2026-11-30T18:29:59.999Z");
  const midnight = new Date("2026-11-30T18:30:00.000Z");
  assert.equal(defaultCodSettlementDate(undefined, before), "2026-11-30");
  assert.equal(defaultCodSettlementDate("", midnight), "2026-12-01");
  assert.equal(defaultCodSettlementDate("2026-11-27", midnight), "2026-11-27");
  assert.equal(defaultCodSettlementDate("2027-01-10", midnight), "2027-01-10");
  assert.equal(midnight.toISOString(), "2026-11-30T18:30:00.000Z");
});
