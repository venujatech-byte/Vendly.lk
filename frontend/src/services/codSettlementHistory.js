const sriLankaDate = new Intl.DateTimeFormat("en-LK", { timeZone: "Asia/Colombo" });

export function formatCodDeliveredDate(value) {
  if (!value) return "";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "" : sriLankaDate.format(date);
}

export function editableCodEntries(entries) {
  return entries.filter((entry) => !entry.isHistorical);
}

export function codMoneyOrUnknown(value, formatMoney) {
  return value == null ? "—" : formatMoney(value);
}
