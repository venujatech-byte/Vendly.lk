import assert from "node:assert/strict";
import test from "node:test";
import { displayLedgerStatement, ledgerStatementWindow, ledgerToday } from "./ledgerCalendar.js";

test("ledger presets take the Colombo day across a month boundary, regardless of browser timezone", () => {
  assert.equal(ledgerToday(new Date("2026-11-30T18:29:59.999Z")), "2026-11-30");
  assert.equal(ledgerToday(new Date("2026-11-30T18:30:00.000Z")), "2026-12-01");
});

test("day and month statement windows are end-exclusive and leave unknown dates available in all time", () => {
  const decemberFirst = ledgerStatementWindow("2026-12-01", "2026-12-01");
  assert.equal(decemberFirst("2026-11-30"), false);
  assert.equal(decemberFirst("2026-12-01"), true);
  assert.equal(decemberFirst("2026-12-02"), false);
  assert.equal(decemberFirst(null), false);
  assert.equal(ledgerStatementWindow("2026-12-01", "2026-12-31")("2027-01-01"), false);
  assert.equal(ledgerStatementWindow("", "2026-12-01")(null), false);
  assert.equal(ledgerStatementWindow("", "")(null), true);
});

test("ledger displays canonical local day and time without inventing a date or time for legacy rows", () => {
  const date = "2026-12-01";
  const current = displayLedgerStatement({
    createdAt: "2026-11-30T18:30:00+00:00", statementDate: date, statementTime: "00:00",
  });
  assert.match(current.date, /(?:1 Dec|Dec 1)/);
  assert.equal(current.time, "00:00");
  assert.deepEqual(displayLedgerStatement({ statementDate: date, statementTime: null }),
    { date: current.date, time: "" });
  assert.deepEqual(displayLedgerStatement({ createdAt: date, statementDate: null, statementTime: null }),
    { date: "Date unavailable", time: "" });
});
