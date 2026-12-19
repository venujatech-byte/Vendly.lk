import { ledgerToday } from "./ledgerCalendar.js";

const sriLankaDate = new Intl.DateTimeFormat("en-LK", { timeZone: "Asia/Colombo" });
const sriLankaInteger = new Intl.NumberFormat("en-LK");

export function formatCodDeliveredDate(value) {
  if (!value) return "";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "" : sriLankaDate.format(date);
}

export function defaultCodSettlementDate(savedDate, now) {
  // A saved settlement date is already a calendar day. Only a new default
  // needs converting from an instant to the business's Sri Lankan day.
  return savedDate || ledgerToday(now);
}

export function editableCodEntries(entries) {
  return entries.filter((entry) => !entry.isHistorical);
}

export function formatCodMoney(value) {
  if (!Number.isSafeInteger(value)) return "—";

  // Split the stored integer before formatting, so dividing by 100 as a
  // floating-point number cannot lose a cent at the safe-integer boundary.
  const magnitude = BigInt(Math.abs(value));
  const whole = sriLankaInteger.format(magnitude / 100n);
  const cents = String(magnitude % 100n).padStart(2, "0");
  return `LKR ${value < 0 ? "-" : ""}${whole}.${cents}`;
}
