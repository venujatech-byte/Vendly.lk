import { ChartBar, ProgressBar, Reveal, ScrollReveal } from "./Motion";
import {
  BadgeDollarSign,
  CircleDollarSign,
  Globe2,
  PackageCheck,
  Store,
  Trophy,
} from "lucide-react";

import { formatAnalyticsMoney } from "../services/analyticsService";
import RecordedCostBasisNote from "./RecordedCostBasisNote";
import StatCard from "./StatCard";
import "./SalesChannelPerformance.css";

function monthLabel(value) {
  if (!value) return "";
  const [year, month] = value.split("-").map(Number);
  return new Date(year, month - 1, 1).toLocaleDateString("en-LK", { month: "short" });
}

function SalesChannelPerformance({ report, isLoading }) {
  const summary = report?.summary ?? {};
  const channels = report?.channels ?? [];
  const online = channels.find((channel) => channel.id === "online");
  const shop = channels.find((channel) => channel.id === "shop");
  const months = online?.monthlyRevenue ?? shop?.monthlyRevenue ?? [];
  const maximumMonthlyRevenue = Math.max(
    ...channels.flatMap((channel) => (channel.monthlyRevenue ?? []).map((item) => item.revenueMinor)),
    1,
  );
  const totalRevenue = summary.productRevenueMinor ?? 0;

  return (
    <Reveal as="section" effect="fade" className="sales-channel-report" aria-labelledby="sales-channel-title">
      <div className="sales-channel-report__stats stats-grid">
        <StatCard position={0} label="Recognized sales" value={String(summary.saleCount ?? 0)} icon={PackageCheck} tone="blue" />
        <StatCard position={1} label="Units sold" value={String(summary.unitsSold ?? 0)} icon={Store} tone="orange" />
        <StatCard position={2} label="Combined revenue" value={formatAnalyticsMoney(summary.productRevenueMinor)} icon={CircleDollarSign} tone="purple" />
        <StatCard position={3} label="Estimated gross profit" value={formatAnalyticsMoney(summary.grossProfitMinor)} icon={BadgeDollarSign} tone="green" />
      </div>
      {report && !isLoading && <RecordedCostBasisNote />}

      {isLoading ? (
        <div className="sales-channel-report__empty">Loading sales-channel performance...</div>
      ) : (
        <>
          <ScrollReveal as="section" position={4} className="sales-channel-report__channels" aria-label="Sales channel comparison">
            {channels.map((channel) => {
              const Icon = channel.id === "online" ? Globe2 : Store;
              const share = totalRevenue ? Math.round((channel.productRevenueMinor / totalRevenue) * 100) : 0;
              return (
                <article className={`sales-channel-card sales-channel-card--${channel.id}`} key={channel.id}>
                  <header>
                    <span><Icon size={19} aria-hidden="true" /></span>
                    <div><small>Sales channel</small><h4>{channel.label}</h4></div>
                    {summary.strongestChannel === channel.label && totalRevenue > 0 ? <b><Trophy size={13} /> Strongest</b> : null}
                  </header>
                  <strong className="sales-channel-card__revenue">{formatAnalyticsMoney(channel.productRevenueMinor)}</strong>
                  <span className="sales-channel-card__share">{share}% of recognized revenue</span>
                  <div className="sales-channel-card__bar"><ProgressBar as="i" width={`${share}%`} /></div>
                  <dl>
                    <div><dt>Sales</dt><dd>{channel.saleCount}</dd></div>
                    <div><dt>Units</dt><dd>{channel.unitsSold}</dd></div>
                    <div><dt>Average sale</dt><dd>{formatAnalyticsMoney(channel.averageSaleValueMinor)}</dd></div>
                    <div><dt>Discounts</dt><dd>{formatAnalyticsMoney(channel.discountTotalMinor)}</dd></div>
                    <div><dt>Estimated product cost</dt><dd>{formatAnalyticsMoney(channel.costOfGoodsMinor)}</dd></div>
                    <div><dt>Estimated gross profit</dt><dd>{formatAnalyticsMoney(channel.grossProfitMinor)}</dd></div>
                  </dl>
                  <footer><span>Estimated gross margin</span><strong>{channel.grossMarginPercent}%</strong></footer>
                </article>
              );
            })}
          </ScrollReveal>

          <ScrollReveal as="section" position={6} className="sales-channel-report__trend" aria-labelledby="sales-channel-trend-title">
            <header>
              <div><span>Last six months</span><h4 id="sales-channel-trend-title">Revenue by channel</h4></div>
              <div className="sales-channel-report__legend"><span className="is-online">Online orders</span><span className="is-shop">Physical shop</span></div>
            </header>
            <div className="sales-channel-report__bars">
              {months.map((month, index) => {
                const onlineValue = online?.monthlyRevenue?.[index]?.revenueMinor ?? 0;
                const shopValue = shop?.monthlyRevenue?.[index]?.revenueMinor ?? 0;
                return (
                  <div className="sales-channel-report__month" key={month.month}>
                    <div className="sales-channel-report__bar-pair" title={`${monthLabel(month.month)}: online ${formatAnalyticsMoney(onlineValue)}, shop ${formatAnalyticsMoney(shopValue)}`}>
                      <ChartBar index={index} className="is-online" height={`${Math.max((onlineValue / maximumMonthlyRevenue) * 100, onlineValue ? 5 : 0)}%`} />
                      <ChartBar index={index} className="is-shop" height={`${Math.max((shopValue / maximumMonthlyRevenue) * 100, shopValue ? 5 : 0)}%`} />
                    </div>
                    <span>{monthLabel(month.month)}</span>
                  </div>
                );
              })}
            </div>
          </ScrollReveal>
        </>
      )}
    </Reveal>
  );
}

export default SalesChannelPerformance;
