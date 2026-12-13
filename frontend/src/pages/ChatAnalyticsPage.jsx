import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowUpRight, RefreshCw } from "lucide-react";
import { useAuth } from "../context/authContextValue";
import { getChatAnalytics } from "../services/messageService";
import { channels, summarizeChats } from "../services/chatAnalytics";
import "./ChatAnalyticsPage.css";

const price = (row, divisor = 1) => !row.turns || !divisor ? "—" :
  row.priced ? "$" + (row.microUSD / 1e6 / divisor).toFixed(6) : "Unavailable";
const latency = row => row.p95 == null ? "—" : row.p95.toLocaleString() + " ms";
const dayLabel = day => new Date(day).toLocaleDateString("en-GB", {
  timeZone: "UTC", day: "numeric", month: "short",
});

function DailyChart({ daily, days }) {
  const [measure, setMeasure] = useState("turns");
  const entries = Object.entries(daily);
  const max = Math.max(1, ...entries.map(([, row]) => row[measure]));
  const spending = measure === "microUSD";
  const label = row => spending ? price(row) : row.turns.toLocaleString() + " replies";
  return (
    <section>
      <div className="ca-controls">
        <h2>Daily activity{!days && " · Last 30 days"}</h2>
        <select aria-label="Chart metric" value={measure} onChange={e => setMeasure(e.target.value)}>
          <option value="turns">Bot replies</option>
          <option value="microUSD">Estimated AI spend</option>
        </select>
      </div>
      {entries.some(([, row]) => row.turns) ? <>
        <div className="ca-bars">
          {entries.map(([day, row]) => (
            <div key={day} tabIndex={0} aria-label={dayLabel(day) + ", " + label(row)}>
              <span>{dayLabel(day)} · {label(row)}</span>
              {spending && !row.priced ? <b>?</b> :
                <i style={{ height: row[measure] ? Math.max(2, row[measure] / max * 100) + "%" : 0 }} />}
            </div>
          ))}
        </div>
        <div className="ca-controls"><small>{dayLabel(entries[0][0])}</small>
          <small>{dayLabel(entries.at(-1)[0])}</small></div>
        {spending && entries.some(([, row]) => !row.priced) &&
          <p>? means the provider reported incomplete usage, a call failed or pricing is missing.</p>}
      </> : <p>No dated replies for this period. Earlier chat totals appear under All recorded.</p>}
    </section>
  );
}

export default function ChatAnalyticsPage() {
  const { business } = useAuth();
  const id = business?.id;
  const [result, setResult] = useState(null);
  const [refresh, setRefresh] = useState(0);
  const [channel, setChannel] = useState("");
  const [days, setDays] = useState(0);
  useEffect(() => {
    if (!id) return;
    const controller = new AbortController();
    setResult(null);
    getChatAnalytics(id, controller.signal).then(report => {
      if (!controller.signal.aborted) setResult({ id, report });
    }).catch(() => {
      if (!controller.signal.aborted) setResult({ id, error: true });
    });
    return () => controller.abort();
  }, [id, refresh]);
  const report = result?.id === id && result?.report;
  const summary = useMemo(() => report && summarizeChats(report, days, channel), [report, days, channel]);
  const reload = <button onClick={() => setRefresh(value => value + 1)}><RefreshCw size={14}/> Refresh</button>;
  if (!summary) return <main className="chat-analytics">
    {result?.error ? <section role="alert">Couldn’t load chat analytics. {reload}</section> : <p>Loading chat analytics…</p>}
  </main>;
  const { total, byChannel, daily, topics } = summary;
  const stats = [
    ["Measured chats", total.chats, total.help + " currently need seller help"],
    ["Bot replies", total.turns, "95th percentile time · " + latency(total)],
    ["AI calls", total.calls, total.failed + " failed · " + total.tokens.toLocaleString() + " tokens"],
    ["Estimated AI spend", price(total), price(total, total.chats) + " per chat"],
    ["Orders", total.orders, price(total, total.orders) + " per order"],
    ["Completed checkouts", total.completed + " / " + total.checkouts, "Chats with orders / checkout activity"],
  ];
  return (
    <main className="chat-analytics">
      <div className="ca-controls">
        <select aria-label="Date range" value={days} onChange={e => setDays(Number(e.target.value))}>
          <option value={0}>All recorded</option><option value={1}>Today</option>
          <option value={7}>Last 7 days</option><option value={30}>Last 30 days</option>
        </select>
        <select aria-label="Channel" value={channel} onChange={e => setChannel(e.target.value)}>
          <option value="">All channels</option>
          {Object.entries(channels).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
        </select>
        {reload}
      </div>
      <small>Sri Lanka time · {report.sessions.length} visible conversations{report.truncated &&
        " from the latest " + report.limit + " sessions only"}. Older undated totals appear only under All recorded.</small>
      <div className="ca-stats">
        {stats.map(([title, value, note]) => <section key={title}>
          <small>{title}</small><strong>{value.toLocaleString()}</strong><small>{note}</small>
        </section>)}
      </div>
      <DailyChart daily={daily} days={days} />
      <section>
        <h2>Channel performance</h2>
        <div className="ca-scroll">
          <table><thead><tr>{["Channel", "Chats", "Replies", "AI calls", "Failed", "P95 time", "Orders", "Spend"].map(
            label => <th key={label}>{label}</th>)}</tr></thead>
            <tbody>{Object.entries(byChannel).filter(([key]) => !channel || key === channel).map(([key, row]) =>
              <tr key={key}><th>{channels[key]}</th><td>{row.chats}</td><td>{row.turns}</td>
                <td>{row.calls}</td><td>{row.failed}</td><td>{latency(row)}</td><td>{row.orders}</td><td>{price(row)}</td></tr>)}</tbody>
          </table>
        </div>
        <p>Text model estimates in USD. Missing rates, incomplete usage or failed calls make costs unavailable.
          Reply time samples cover up to 30 recent replies per chat, per day for date filters.</p>
      </section>
      <section>
        <h2>Unanswered product questions</h2>
        <p>{topics.length ? "Select a topic to open its most recent matching conversation. Counts include up to 20 recent gaps per chat." :
          "No unanswered topics recorded for this selection."}</p>
        {topics.map(({ topic, session, count }) => <Link key={topic} to={"/messages?session=" + encodeURIComponent(session)}>
          {topic}<b>{count}</b><ArrowUpRight size={16}/>
        </Link>)}
      </section>
    </main>
  );
}
