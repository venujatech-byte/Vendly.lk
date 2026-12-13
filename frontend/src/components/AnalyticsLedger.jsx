import { Reveal, ScrollReveal } from "./Motion";
import {
  BanknoteArrowDown,
  BanknoteArrowUp,
  ChevronDown,
  Download,
  Funnel,
  ReceiptText,
  RotateCcw,
  Search,
  WalletCards,
  X,
  Plus,
} from "lucide-react";
import { useMemo, useState } from "react";

import AddLedgerEntryModal from "./AddLedgerEntryModal";
import DateRangePicker from "./DateRangePicker";
import TablePagination from "./TablePagination";
import CustomSelect from "./CustomSelect";
import useTablePagination from "../hooks/useTablePagination";
import { downloadAnalyticsLedger, formatAnalyticsMoney } from "../services/analyticsService";
import StatCard from "./StatCard";
import "./OrderFilters.css";
import "./OrderTable.css";
import "../pages/Buttons.css";
import "./AnalyticsLedger.css";


const TRANSACTION_TYPES = [
  ["all", "All transactions"],
  ["expense", "Expenses (Manual)"],
  ["income", "Income (Manual)"],
  ["online-order", "Online orders"],
  ["shop-sale", "Shop sales"],
  ["returned", "Order returns"],
  ["cancelled", "Order cancellations"],
  ["voided-sale", "Voided shop sales"],
  ["warranty-adjustment", "Warranty adjustments"],
  ["inventory-purchase", "Inventory purchases"],
];


function dateKey(value) {
  if (!value) return "";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? String(value).slice(0, 10) : parsed.toISOString().slice(0, 10);
}


function displayDate(value) {
  if (!value) return { date: "Date unavailable", time: "" };
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return { date: String(value), time: "" };
  return {
    date: parsed.toLocaleDateString("en-LK", { year: "numeric", month: "short", day: "numeric" }),
    time: parsed.toLocaleTimeString("en-LK", { hour: "2-digit", minute: "2-digit" }),
  };
}


function AnalyticsLedger({ businessId, ledger, isLoading, error, onRefresh }) {
  const [filters, setFilters] = useState({ search: "", type: "all", dateFrom: "", dateTo: "" });
  const [areMobileFiltersOpen, setAreMobileFiltersOpen] = useState(false);
  const [isExporting, setIsExporting] = useState(false);
  const [exportError, setExportError] = useState("");
  const [isAddModalOpen, setIsAddModalOpen] = useState(false);

  const filteredEntries = useMemo(() => {
    const needle = filters.search.trim().toLowerCase();
    return (ledger?.entries ?? []).filter((entry) => {
      const entryDate = dateKey(entry.createdAt);
      const searchable = [entry.reference, entry.customerName, entry.description, entry.label, entry.paymentMethod, entry.status]
        .join(" ")
        .toLowerCase();
      return (!needle || searchable.includes(needle))
        && (filters.type === "all" || entry.transactionType === filters.type)
        && (!filters.dateFrom || entryDate >= filters.dateFrom)
        && (!filters.dateTo || entryDate <= filters.dateTo);
    });
  }, [filters, ledger?.entries]);

  const filteredSummary = useMemo(() => {
    const creditMinor = filteredEntries.reduce(
      (total, entry) => total + (entry.direction === "credit" ? entry.amountMinor : 0),
      0,
    );
    const debitMinor = filteredEntries.reduce(
      (total, entry) => total + (entry.direction === "debit" ? entry.amountMinor : 0),
      0,
    );
    return { creditMinor, debitMinor, netMinor: creditMinor - debitMinor };
  }, [filteredEntries]);

  const pagination = useTablePagination(filteredEntries);

  function resetFilters() {
    setFilters({ search: "", type: "all", dateFrom: "", dateTo: "" });
  }

  async function exportLedger() {
    if (!businessId || isExporting) return;
    setIsExporting(true);
    setExportError("");
    try {
      await downloadAnalyticsLedger(businessId, filters);
    } catch (downloadError) {
      setExportError(downloadError.message || "The transaction ledger could not be exported.");
    } finally {
      setIsExporting(false);
    }
  }

  if (error) {
    return <Reveal as="section" effect="fade" className="analytics-ledger analytics-ledger--message" role="alert">The transaction ledger could not be loaded.</Reveal>;
  }

  return (
    <Reveal as="section" effect="fade" className="analytics-ledger" aria-labelledby="ledger-title">
      {exportError && <p className="analytics-ledger__export-error" role="alert">{exportError}</p>}

      <div className="analytics-ledger__stats stats-grid" aria-label="Filtered ledger totals">
        <StatCard position={0} label="Transactions" value={String(filteredEntries.length)} icon={ReceiptText} tone="blue" />
        <StatCard position={1} label="Money in" value={formatAnalyticsMoney(filteredSummary.creditMinor)} icon={BanknoteArrowUp} tone="green" />
        <StatCard position={2} label="Money out" value={formatAnalyticsMoney(filteredSummary.debitMinor)} icon={BanknoteArrowDown} tone="red" />
        <StatCard position={3} label="Net movement" value={formatAnalyticsMoney(filteredSummary.netMinor)} icon={WalletCards} tone="purple" />
      </div>

      <ScrollReveal as="section" position={4} className="orders-table-section analytics-ledger__table-card">
        <div className="orders-table__filters-wrapper">
          <Reveal as="section" position={4.5} className="analytics-ledger__filters filter-panel" aria-label="Ledger filters">
            <button
              className="filter-panel__mobile-toggle"
              type="button"
              aria-expanded={areMobileFiltersOpen}
              aria-controls="ledger-filter-fields"
              onClick={() => setAreMobileFiltersOpen((isOpen) => !isOpen)}
            >
              <span><Funnel size={17} aria-hidden="true" /> {areMobileFiltersOpen ? "Hide filters" : "Show filters"}</span>
              <ChevronDown className={areMobileFiltersOpen ? "is-open" : ""} size={18} aria-hidden="true" />
            </button>
            <div id="ledger-filter-fields" className={`analytics-ledger__filter-form filter-panel__form ${areMobileFiltersOpen ? "is-open" : ""}`}>
              <div className="filter-panel__field filter-panel__field--search">
                <Search size={15} className="filter-panel__search-icon" aria-hidden="true" />
                <input
                  type="search"
                  value={filters.search}
                  onChange={(event) => setFilters((current) => ({ ...current, search: event.target.value }))}
                  placeholder="Search reference, customer, item or payment..."
                />
                {filters.search && (
                  <button
                    type="button"
                    className="filter-panel__clear"
                    onClick={() => setFilters((current) => ({ ...current, search: "" }))}
                    aria-label="Clear search"
                  >
                    <X size={14} />
                  </button>
                )}
              </div>
              <div className="filter-panel__field filter-panel__field--date">
                <DateRangePicker
                  startDate={filters.dateFrom}
                  endDate={filters.dateTo}
                  onChange={({ startDate, endDate }) =>
                    setFilters((current) => ({
                      ...current,
                      dateFrom: startDate,
                      dateTo: endDate,
                    }))
                  }
                />
              </div>
              <div className="filter-panel__field filter-panel__field--select">
                <CustomSelect value={filters.type} onChange={(event) => setFilters((current) => ({ ...current, type: event.target.value }))}>
                  {TRANSACTION_TYPES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                </CustomSelect>
              </div>
              <div className="filter-panel__actions">
                <button
                  className="filter-panel__apply"
                  type="button"
                  onClick={() => setAreMobileFiltersOpen(false)}
                  aria-label="Filter"
                  title="Filter"
                >
                  <Funnel size={15} aria-hidden="true" />
                </button>
                <button
                  className="filter-panel__reset"
                  type="button"
                  onClick={resetFilters}
                  aria-label="Reset ledger filters"
                  title="Reset filters"
                >
                  <RotateCcw className="order-filters__resetbt" size={17} aria-hidden="true" />
                </button>
              </div>

              <div className="filter-panel__extra-actions">
                <div className="page__actions">
                  <button
                    type="button"
                    className="button button--primary"
                    onClick={() => setIsAddModalOpen(true)}
                    title="Record expense or income"
                  >
                    <Plus size={15} aria-hidden="true" />
                    <span>Add Expense / Income</span>
                  </button>
                  <button
                    type="button"
                    onClick={exportLedger}
                    disabled={!businessId || isExporting}
                    title="Export ledger"
                  >
                    <Download size={14} aria-hidden="true" />
                    <span>{isExporting ? "Exporting..." : "Export ledger"}</span>
                  </button>
                </div>
              </div>
            </div>
          </Reveal>
        </div>

        <div className="orders-table__scroll analytics-ledger__table-shell">
        <table className="analytics-ledger__table">
          <thead><tr><th>Date</th><th>Reference</th><th>Type</th><th>Customer &amp; details</th><th>Payment</th><th>Money in</th><th>Money out</th><th>Balance</th></tr></thead>
          <tbody>
            {isLoading ? (
              <tr><td className="analytics-ledger__empty" colSpan="8">Loading transactions...</td></tr>
            ) : pagination.pageItems.length === 0 ? (
              <tr><td className="analytics-ledger__empty" colSpan="8">No transactions match these filters.</td></tr>
            ) : pagination.pageItems.map((entry) => {
              const displayed = displayDate(entry.createdAt);
              return (
                <tr key={entry.id} className={`analytics-ledger__row analytics-ledger__row--${entry.direction}`}>
                  <td data-label="Date"><span className="analytics-ledger__cell-value"><strong>{displayed.date}</strong><small>{displayed.time}</small></span></td>
                  <td data-label="Reference"><span className="analytics-ledger__cell-value"><strong>{entry.reference}</strong><small>{entry.status?.replaceAll("-", " ")}</small></span></td>
                  <td data-label="Type"><span className="analytics-ledger__cell-value"><span className={`analytics-ledger__type analytics-ledger__type--${entry.direction}`}>{entry.label}</span></span></td>
                  <td data-label="Details"><span className="analytics-ledger__cell-value"><strong>{entry.customerName}</strong><small>{entry.description}</small></span></td>
                  <td data-label="Payment"><span className="analytics-ledger__cell-value"><strong>{entry.paymentMethod?.replaceAll("-", " ")}</strong><small>{entry.paymentStatus?.replaceAll("-", " ")}</small></span></td>
                  <td data-label="Money in" className="analytics-ledger__money analytics-ledger__money--credit">{entry.direction === "credit" ? formatAnalyticsMoney(entry.amountMinor) : "—"}</td>
                  <td data-label="Money out" className="analytics-ledger__money analytics-ledger__money--debit">{entry.direction === "debit" ? formatAnalyticsMoney(entry.amountMinor) : "—"}</td>
                  <td data-label="Balance" className="analytics-ledger__balance">{formatAnalyticsMoney(entry.balanceMinor)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {!isLoading && <TablePagination pagination={pagination} label="transactions" />}
        </div>
      </ScrollReveal>

      <p className="analytics-ledger__note">This activity ledger is derived from Vendly sales, warranty and stock-in records. It is not a bank statement or a double-entry accounting report.</p>

      <AddLedgerEntryModal
        isOpen={isAddModalOpen}
        businessId={businessId}
        onClose={() => setIsAddModalOpen(false)}
        onSuccess={() => onRefresh?.()}
      />
    </Reveal>
  );
}

export default AnalyticsLedger;
