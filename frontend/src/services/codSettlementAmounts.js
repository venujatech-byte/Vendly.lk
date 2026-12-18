const AMOUNT_FIELDS = {
  amountCollected: "amountCollectedMinor",
  courierCharge: "courierChargeMinor",
  receivedSettlement: "receivedSettlementMinor",
};

export function toMinor(value) {
  return Math.round(Math.max(Number(value) || 0, 0) * 100);
}

function toMajor(minor) {
  return String(minor / 100);
}

export function settlementAmountInputs(entry) {
  return {
    amountCollected: toMajor(entry.amountCollectedMinor ?? entry.expectedCollectionMinor ?? 0),
    courierCharge: toMajor(entry.courierChargeMinor ?? 0),
    receivedSettlement: toMajor(entry.receivedSettlementMinor ?? 0),
    editedAmounts: {},
  };
}

export function changeSettlementAmount(form, field, value) {
  return { ...form, [field]: value, editedAmounts: { ...form.editedAmounts, [field]: true } };
}

export function editedSettlementAmounts(form) {
  return Object.fromEntries(Object.entries(AMOUNT_FIELDS)
    .filter(([field]) => form.editedAmounts?.[field])
    .map(([field, key]) => [key, toMinor(form[field])]));
}

export function markFullSettlement(form) {
  const receivedMinor = Math.max(toMinor(form.amountCollected) - toMinor(form.courierCharge), 0);
  return changeSettlementAmount(form, "receivedSettlement", toMajor(receivedMinor));
}
