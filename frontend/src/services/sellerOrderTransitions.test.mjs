import assert from "node:assert/strict";
import { test } from "node:test";
import {
  canChangeSellerOrderStatus,
  sellerBulkOrderNextStatuses,
  sellerOrderNextStatuses,
} from "./sellerOrderTransitions.js";

const order = (id, fulfilmentStatus, paymentStatus = "unpaid") => ({ id, fulfilmentStatus, paymentStatus });

test("only canonical seller fulfilment transitions and legal cancellations are listed", () => {
  const contract = {
    "needs-confirmation": ["confirmed", "cancelled"],
    confirmed: ["packed", "cancelled"],
    packed: ["shipped", "cancelled"],
    shipped: ["delivered", "returned"],
    delivered: [], returned: [], cancelled: [],
  };
  for (const [state, targets] of Object.entries(contract)) {
    const current = order(state, state);
    assert.deepEqual(sellerOrderNextStatuses(current), targets);
    assert.equal(canChangeSellerOrderStatus(current, "cancelled"), targets.includes("cancelled"));
    assert.equal(canChangeSellerOrderStatus(current, "returned"), state === "shipped");
    assert.equal(canChangeSellerOrderStatus(current, "pending"), false);
  }
});

test("pending transfer blocks confirmation but keeps cancellation", () => {
  const unpaidTransfer = order("p", "needs-confirmation", "pending-payment");
  assert.deepEqual(sellerOrderNextStatuses(unpaidTransfer), ["cancelled"]);
  assert.equal(canChangeSellerOrderStatus(unpaidTransfer, "confirmed"), false);
  assert.deepEqual(sellerOrderNextStatuses(order("p", "needs-confirmation", "partially-paid")), ["confirmed", "cancelled"]);
});

test("display status and unknown canonical states never supply permission", () => {
  for (const value of [undefined, "pending", "constructor", "toString", "uncharted", ["shipped"]]) {
    const stale = { ...order("x", value), status: "pending" };
    assert.deepEqual(sellerOrderNextStatuses(stale), []);
  }
  assert.deepEqual(sellerOrderNextStatuses({ ...order("x", "shipped"), status: "pending" }), ["delivered", "returned"]);
});

test("bulk offers only shared pre-existing actions across every known selection", () => {
  const live = [
    order("a", "shipped"), order("b", "shipped"), order("c", "packed"),
    order("d", "delivered"), order("e", "needs-confirmation", "pending-payment"),
    order("f", "needs-confirmation"), order("g", "needs-confirmation"),
  ];
  assert.deepEqual(sellerBulkOrderNextStatuses(live, ["a", "b"]), ["delivered", "returned"]);
  assert.deepEqual(sellerBulkOrderNextStatuses(live, ["c"]), ["shipped"]);
  assert.deepEqual(sellerBulkOrderNextStatuses(live, ["f", "g"]), ["confirmed"]);
  for (const stale of [["a", "c"], ["a", "d"], ["e", "f"], ["a", "unknown"], ["a", "a"], [""], []]) {
    assert.deepEqual(sellerBulkOrderNextStatuses(live, stale), []);
  }
});
