export const channels = { website: "Website", whatsapp: "WhatsApp", messenger: "Messenger" };

function totals() {
  return { chats: 0, turns: 0, calls: 0, failed: 0, tokens: 0, orders: 0, help: 0,
    checkouts: 0, completed: 0, microUSD: 0, times: [], priced: true };
}

function add(total, row) {
  for (const key of ["turns", "calls", "failed", "tokens", "orders", "microUSD"]) {
    total[key] += row[key] || 0;
  }
  total.times.push(...(row.latencyMs || []));
  if (row.failed || row.unpriced) total.priced = false;
}

export function summarizeChats(report, days, channel) {
  const total = totals();
  const byChannel = Object.fromEntries(Object.keys(channels).map(key => [key, totals()]));
  const daily = {};
  const topics = new Map();
  const end = Date.parse(report.today);
  for (let offset = (days || 30) - 1; offset >= 0; offset--) {
    const day = new Date(end - offset * 86400000).toISOString().slice(0, 10);
    daily[day] = totals();
  }
  for (const chat of report.sessions) {
    if (channel && chat.channel !== channel) continue;
    const dated = Object.entries(chat.daily).filter(([day]) => daily[day]);
    for (const [day, row] of dated) add(daily[day], row);
    const rows = days ? dated.map(([, row]) => row) : [chat.metrics].filter(Boolean);
    const gaps = days ? chat.datedGaps.filter(gap => daily[gap.day]).map(gap => gap.topic) : chat.gaps;
    for (const topic of gaps) {
      const prev = topics.get(topic);
      if (prev) prev.count++;
      else topics.set(topic, { topic, count: 1, session: chat.id });
    }
    if (!rows.length) continue;
    for (const group of [total, byChannel[chat.channel]]) {
      group.chats++;
      if (chat.needsHelp) group.help++;
      if (rows.some(row => row.checkout)) group.checkouts++;
      if (rows.some(row => row.orders)) group.completed++;
      for (const row of rows) add(group, row);
    }
  }
  for (const group of [total, ...Object.values(byChannel)]) {
    const times = group.times.sort((a, b) => a - b);
    group.p95 = times[Math.ceil(times.length * 0.95) - 1];
  }
  return { total, byChannel, daily, topics: [...topics.values()].sort((a, b) => b.count - a.count) };
}
