const MILLISECONDS_PER_DAY = 86_400_000;
const sriLankaCalendar = new Intl.DateTimeFormat("en-LK", {
  timeZone: "Asia/Colombo", year: "numeric", month: "2-digit", day: "2-digit",
});
const calendarLabel = new Intl.DateTimeFormat("en-LK", {
  // The server has already provided a local day, not an instant to shift.
  timeZone: "UTC", year: "numeric", month: "short", day: "numeric",
});

function dayOrdinal(value) {
  if (typeof value !== "string" || !/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(value)) return NaN;
  const calendar = new Date(`${value}T00:00:00Z`);
  if (!Number.isFinite(calendar.getTime()) || calendar.toISOString().slice(0, 10) !== value) return NaN;
  return calendar.getTime() / MILLISECONDS_PER_DAY;
}

export function ledgerToday(now = new Date()) {
  const parts = Object.fromEntries(sriLankaCalendar.formatToParts(now).map(({ type, value }) => [type, value]));
  return `${parts.year.padStart(4, "0")}-${parts.month}-${parts.day}`;
}

export function ledgerStatementWindow(dateFrom, dateTo) {
  if (!dateFrom && !dateTo) return () => true;
  const first = dateFrom ? dayOrdinal(dateFrom) : -Infinity;
  const stop = dateTo ? dayOrdinal(dateTo) + 1 : Infinity;
  return (statementDate) => {
    const day = dayOrdinal(statementDate);
    return first <= day && day < stop;
  };
}

export function displayLedgerStatement(entry) {
  const day = dayOrdinal(entry.statementDate);
  return Number.isFinite(day)
    ? { date: calendarLabel.format(day * MILLISECONDS_PER_DAY), time: entry.statementTime ?? "" }
    : { date: "Date unavailable", time: "" };
}
