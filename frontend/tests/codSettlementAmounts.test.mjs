import assert from "node:assert/strict";
import test from "node:test";

import {
  changeSettlementAmount,
  editedSettlementAmounts,
  markFullSettlement,
  settlementAmountInputs,
} from "../src/services/codSettlementAmounts.js";

test("opening a pending COD record does not infer money or write amounts on note edit", () => {
  const form = settlementAmountInputs({ expectedCollectionMinor: 100000, receivedSettlementMinor: 0 });
  assert.equal(form.amountCollected, "1000");
  assert.equal(form.receivedSettlement, "0");
  assert.deepEqual(editedSettlementAmounts({ ...form, note: "Checked" }), {});
});

test("explicit recorded zero collected is not replaced by expected collection", () => {
  const form = settlementAmountInputs({ amountCollectedMinor: 0, expectedCollectionMinor: 100000 });
  assert.equal(form.amountCollected, "0");
});

test("fee and collection changes do not replace a recorded partial receipt", () => {
  const entry = { amountCollectedMinor: 100000, courierChargeMinor: 10000, receivedSettlementMinor: 30000 };
  let form = settlementAmountInputs(entry);
  form = changeSettlementAmount(form, "amountCollected", "950.27");
  form = changeSettlementAmount(form, "courierCharge", "120.50");
  assert.equal(form.receivedSettlement, "300");
  assert.deepEqual(editedSettlementAmounts(form), { amountCollectedMinor: 95027, courierChargeMinor: 12050 });
});

test("receipt edits explicitly send exact amount including zero", () => {
  const form = settlementAmountInputs({ receivedSettlementMinor: 30000 });
  assert.deepEqual(editedSettlementAmounts(changeSettlementAmount(form, "receivedSettlement", "51.09")),
    { receivedSettlementMinor: 5109 });
  assert.deepEqual(editedSettlementAmounts(changeSettlementAmount(form, "receivedSettlement", "0")),
    { receivedSettlementMinor: 0 });
});

test("only the explicit full-settlement action fills the received difference", () => {
  const form = settlementAmountInputs({ amountCollectedMinor: 30, courierChargeMinor: 20 });
  const filled = markFullSettlement(form);
  assert.equal(filled.receivedSettlement, "0.1");
  assert.deepEqual(editedSettlementAmounts(filled), { receivedSettlementMinor: 10 });
  assert.deepEqual(editedSettlementAmounts(markFullSettlement({ ...form, courierCharge: "0.40" })),
    { receivedSettlementMinor: 0 });
});
