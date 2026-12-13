import PageLoader from "./PageLoader";
import { ChartBar, Reveal, ScrollReveal } from "./Motion";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowUpRight, Bot, CircleDollarSign, Clock3, MessagesSquare, RefreshCw, ShoppingBag, CircleHelp, Store } from "lucide-react";
import { useAuth } from "../context/authContextValue";
import { getChatAnalytics } from "../services/messageService";
import { channels, summarizeChats } from "../services/chatAnalytics";
import StatCard from "./StatCard";
import "./ChatAnalytics.css";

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
    <ScrollReveal as="article" position={4} className="analytics-panel">
      <header>
        <div><span>{days === 1 ? "Today" : "Last " + (days || 30) + " days"}</span><h3>Daily activity</h3></div>
        <select aria-label="Chart metric" value={measure} onChange={e => setMeasure(e.target.value)}>
          <option value="turns">Bot replies</option>
          <option value="microUSD">Estimated AI spend</option>
        </select>
      </header>
      {entries.some(([, row]) => row.turns) ? <>
        <div className="ca-bars">
          {entries.map(([day, row], index) => (
            <div key={day} tabIndex={0} aria-label={dayLabel(day) + ", " + label(row)}>
              <span>{dayLabel(day)} · {label(row)}</span>
              {spending && !row.priced ? <b>?</b> :
                <ChartBar index={index} height={row[measure] ? Math.max(2, row[measure] / max * 100) + "%" : "0%"} />}
            </div>
          ))}
        </div>
        <div className="ca-controls"><small>{dayLabel(entries[0][0])}</small>
          <small>{dayLabel(entries.at(-1)[0])}</small></div>
        {spending && entries.some(([, row]) => !row.priced) &&
          <p>? means the provider reported incomplete usage, a call failed or pricing is missing.</p>}
      </> : <p>No dated replies for this period. Earlier chat totals appear under All recorded.</p>}
    </ScrollReveal>
  );
}

export default function ChatAnalytics() {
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
  if (!summary) return result?.error || (result && result.id === id && !report)
    ? <PageLoader label="Couldn’t load chat analytics." onRetry={() => setRefresh(value => value + 1)} />
    : <PageLoader label="Loading chat analytics…" />;
  const { total, byChannel, daily, topics } = summary;
  return (
    <Reveal as="section" effect="fade" className="chat-analytics" aria-label="AI chatbot analytics">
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
      <div className="analytics-summary">
        <StatCard position={0} label="Measured chats" value={total.chats.toLocaleString()} icon={MessagesSquare} tone="blue"
          note={total.help + " currently need seller help"} />
        <StatCard position={1} label="Bot replies" value={total.turns.toLocaleString()} icon={Bot} tone="purple"
          note={"95th percentile time · " + latency(total)} />
        <StatCard position={2} label="AI calls" value={total.calls.toLocaleString()} icon={Clock3} tone="orange"
          note={total.failed + " failed · " + total.tokens.toLocaleString() + " tokens"} />
        <StatCard position={3} label="Estimated AI spend" value={price(total)} icon={CircleDollarSign} tone="green"
          note={price(total, total.chats) + " per chat"} />
      </div>
      <div className="analytics-grid analytics-grid--bottom">
        <DailyChart daily={daily} days={days} />
        <ScrollReveal as="article" position={4.5} className="analytics-panel">
          <header><div><span>Checkout</span><h3>Order performance</h3></div><ShoppingBag /></header>
          <dl>
            <div><dt>Chats with checkout activity</dt><dd>{total.checkouts}</dd></div>
            <div><dt>Chats with completed orders</dt><dd>{total.completed}</dd></div>
            <div><dt>Orders placed</dt><dd>{total.orders}</dd></div>
            <div><dt>AI cost per order</dt><dd>{price(total, total.orders)}</dd></div>
          </dl>
        </ScrollReveal>
      </div>
      <ScrollReveal as="article" position={6} className="analytics-panel">
        <header><div><span>Conversations</span><h3>Channel performance</h3></div><Store /></header>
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
      </ScrollReveal>
      <ScrollReveal as="article" position={8} className="analytics-panel">
        <header><div><span>Seller follow-up</span><h3>Unanswered product questions</h3></div><CircleHelp /></header>
        <p>{topics.length ? "Select a topic to open a matching conversation. Counts include up to 20 recent gaps per chat." :
          "No unanswered topics recorded for this selection."}</p>
        {topics.map(({ topic, session, count }) => <Link key={topic} to={"/messages?session=" + encodeURIComponent(session)}>
          {topic}<b>{count}</b><ArrowUpRight size={16}/>
        </Link>)}
      </ScrollReveal>
    </Reveal>
  );
}
