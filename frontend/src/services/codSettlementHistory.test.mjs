import assert from "node:assert/strict";
import test from "node:test";
import { codMoneyOrUnknown, editableCodEntries, formatCodDeliveredDate } from "./codSettlementHistory.js";

test("historical receipts are not offered for settlement edits, but current rows still are", () => {
  const active = { orderId: "open", isHistorical: false };
  assert.deepEqual(editableCodEntries([active, { orderId: "recorded", isHistorical: true }]), [active]);
});

test("COD history displays a recorded zero, but not an unknown amount as zero", () => {
  const format = (minor) => "LKR " + (minor / 100).toFixed(2);
  assert.equal(codMoneyOrUnknown(null, format), "—");
  assert.equal(codMoneyOrUnknown(undefined, format), "—");
  assert.equal(codMoneyOrUnknown(0, format), "LKR 0.00");
  assert.equal(codMoneyOrUnknown(66304, format), "LKR 663.04");
});

test("COD delivery day uses Colombo across the UTC month cutoff", () => {
  const december = formatCodDeliveredDate("2026-12-01T08:00:00+05:30");
  assert.equal(formatCodDeliveredDate("2026-11-30T18:30:00Z"), december);
  assert.notEqual(formatCodDeliveredDate("2026-11-30T18:29:59Z"), december);
  assert.equal(formatCodDeliveredDate(undefined), "");
});
