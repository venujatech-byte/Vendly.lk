import { Reveal, ScrollReveal } from "./Motion";
// React state controls selected and expanded order rows.
import { Fragment, useState } from "react";
import OrderDetails from "./OrderDetails";

import {
  CheckSquare,
  ChevronDown,
  ChevronRight,
  CircleAlert,
  Package,
  Download,
  Flag,
  Hash,
  Pencil,
  Printer,
  RefreshCw,
  Trash2,
  ShieldCheck,
  X,
} from "lucide-react";
import ActionMenu from "./ActionMenu";
import TablePagination from "./TablePagination";
import SortableHeader from "./SortableHeader";
import CustomSelect from "./CustomSelect";
import useTablePagination from "../hooks/useTablePagination";
import useTableSort from "../hooks/useTableSort";
import { printWaybill } from "../services/operationService";

import "./OrderTable.css";

// Capitalize an order status for display inside its coloured status badge.
function formatStatus(status) {
  return status.charAt(0).toUpperCase() + status.slice(1);
}

// Only valid next states are offered in the row action menu.
const nextStatuses = {
  pending: ["confirmed", "cancelled"],
  "needs-confirmation": ["confirmed", "cancelled"],
  confirmed: ["packed", "cancelled"],
  packed: ["shipped", "cancelled"],
  shipped: ["delivered", "returned"],
};

function readableStatus(status) {
  return status
    .split("-")
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ");
}

// Keep payment status compact and readable inside the Total column.
function paymentLabel(order) {
  const paid = Number(order.paidAmountMinor ?? order.paidAmount ?? 0);
  const balance = Number(order.balanceAmountMinor ?? order.balanceMinor ?? 0);
  if (order.paymentStatus === "paid" || (order.paymentMethod === "paid" && balance <= 0)) return "Fully paid";
  if (order.paymentStatus === "partially-paid" || order.paymentMethod === "deposit" || paid > 0 && balance > 0) return "Half paid";
  return "COD";
}

const orderSortAccessors = {
  order: (order) => order.orderNumber,
  customer: (order) => order.customerName,
  items: (order) => order.itemCount ?? order.items?.length ?? 0,
  total: (order) => Number(String(order.total ?? "0").replace(/[^0-9.-]/g, "")),
  courier: (order) => order.courierCode || order.courier,
  status: (order) => order.fulfilmentStatus || order.status,
  date: (order) => new Date(`${order.date ?? ""} ${order.time ?? ""}`),
  waybill: (order) => order.waybillNumber,
};

function OrderTable({
  businessId,
  orders = [],
  filterControls,
  onStatusChange,
  onGenerateWaybill,
  onFraudReport,
  onRecordPayment,
  onCourierIssue,
  onEditOrder,
  onRemoveOrder,
  onBulkStatusChange,
  onExportSelected,
  onWaybillSave,
  onWarrantyClaim,
}) {
  // Remember which row is expanded and which rows are checkbox-selected.
  const [expandedOrderId, setExpandedOrderId] = useState(null);
  const [selectedOrderIds, setSelectedOrderIds] = useState([]);
  const sorting = useTableSort(orders, orderSortAccessors);
  const pagination = useTablePagination(sorting.sortedItems);

  // Expand one order at a time, or close the row when clicked again.
  function toggleExpandedOrder(orderId) {
    if (expandedOrderId === orderId) {
      setExpandedOrderId(null);
      return;
    }

    setExpandedOrderId(orderId);
  }

  // Add or remove a single order ID from the selected-order list.
  function toggleSelectedOrder(orderId) {
    setSelectedOrderIds((currentIds) => {
      const isAlreadySelected = currentIds.includes(orderId);

      if (isAlreadySelected) {
        return currentIds.filter((id) => id !== orderId);
      }

      return [...currentIds, orderId];
    });
  }

  // Select every order or clear the full selection.
  function toggleAllOrders() {
    const visibleOrderIds = pagination.pageItems.map((order) => order.id);
    const allOrdersAreSelected =
      visibleOrderIds.length > 0 && visibleOrderIds.every((id) => selectedOrderIds.includes(id));

    if (allOrdersAreSelected) {
      setSelectedOrderIds((currentIds) => currentIds.filter((id) => !visibleOrderIds.includes(id)));
      return;
    }

    setSelectedOrderIds((currentIds) => [...new Set([...currentIds, ...visibleOrderIds])]);
  }

  function showActionError(error) {
    window.alert(error?.message || "The order action could not be completed.");
  }

  async function printOrderWaybill(order) {
    const printWindow = window.open("", "_blank", "width=900,height=700");

    try {
      const printableOrder = order.waybillNumber
        ? order
        : await onGenerateWaybill?.(order.id);
      printWaybill(printableOrder, printWindow);
    } catch (error) {
      printWindow?.close();
      showActionError(error);
    }
  }

  async function editOrderWaybill(order) {
    const waybillNumber = window.prompt(
      "Enter the waybill number:",
      order.waybillNumber ?? "",
    );

    if (waybillNumber === null) return;
    if (!waybillNumber.trim()) {
      window.alert("Enter a waybill number before saving.");
      return;
    }

    try {
      await onWaybillSave?.(order.id, waybillNumber.trim());
    } catch (error) {
      showActionError(error);
    }
  }

  async function reportOrderCourierIssue(order) {
    const note = window.prompt(
      "Describe the courier branch problem:",
      "Delivery was affected by a courier branch problem.",
    );

    if (note === null) return;

    try {
      await onCourierIssue?.(order.id, note);
    } catch (error) {
      showActionError(error);
    }
  }

  async function reportOrderAsFake(order) {
    const note = window.prompt(
      "Add a private note explaining why this appears to be a fake order:",
      "Customer details could not be verified.",
    );

    if (note === null) return;

    try {
      await onFraudReport?.(order.id, note);
    } catch (error) {
      showActionError(error);
    }
  }

  return (
    <ScrollReveal as="section" position={4} className="orders-table-section" aria-label="Orders list">
      {filterControls && (
        <div className="orders-table__filters-wrapper">
          {filterControls}
        </div>
      )}
      {selectedOrderIds.length > 0 && (
        <Reveal className="inventory-table__bulk-actions" role="toolbar" aria-label="Bulk selection actions">
          <div className="inventory-table__bulk-summary">
            <span className="inventory-table__bulk-badge">
              <CheckSquare size={13} aria-hidden="true" />
              {selectedOrderIds.length}
            </span>
            <span className="inventory-table__bulk-count-label">
              {selectedOrderIds.length === 1 ? "order selected" : "orders selected"}
            </span>
            <button
              type="button"
              className="inventory-table__bulk-clear-btn"
              onClick={() => setSelectedOrderIds([])}
              title="Clear selection"
            >
              <X size={13} aria-hidden="true" />
              <span>Deselect</span>
            </button>
          </div>

          <div className="inventory-table__bulk-controls">
            <div className="inventory-table__bulk-select-wrap">
              <CustomSelect
                value=""
                placeholder="Change status"
                aria-label="Change status for selected orders"
                onChange={(event) => {
                  if (event.target.value) {
                    Promise.resolve(onBulkStatusChange?.(selectedOrderIds, event.target.value))
                      .then((updatedOrders) => {
                        if (updatedOrders) setSelectedOrderIds([]);
                      });
                  }
                }}
              >
                <option value="pending">Pending</option>
                <option value="confirmed">Confirmed</option>
                <option value="packed">Packed</option>
                <option value="shipped">Shipped</option>
                <option value="delivered">Delivered</option>
                <option value="returned">Returned</option>
              </CustomSelect>
            </div>

            <button
              type="button"
              className="inventory-table__bulk-action-btn"
              onClick={() => onExportSelected?.(selectedOrderIds)}
              title="Export selected orders"
            >
              <Download size={14} aria-hidden="true" />
              <span>Export</span>
            </button>
          </div>
        </Reveal>
      )}
      {/* Horizontal scrolling protects the table layout on narrow screens. */}
      <div className="orders-table__scroll">
        <table className="orders-table orders-table--orders">
          <thead>
            <tr>
              <th className="orders-table__checkbox-column">
                <input
                  type="checkbox"
                  checked={
                    orders.length > 0 && selectedOrderIds.length === orders.length
                  }
                  onChange={toggleAllOrders}
                  aria-label="Select all orders"
                />
              </th>

              <th className="orders-table__expand-column"></th>
              <SortableHeader columnKey="order" label="Order" sorting={sorting} />
              <SortableHeader columnKey="customer" label="Customer" sorting={sorting} />
              <SortableHeader columnKey="items" label="Items" sorting={sorting} />
              <SortableHeader columnKey="total" label="Total" sorting={sorting} />
              <SortableHeader columnKey="courier" label="Courier" sorting={sorting} />
              <SortableHeader columnKey="status" label="Status" sorting={sorting} />
              <SortableHeader columnKey="date" label="Date" sorting={sorting} />
              <SortableHeader columnKey="waybill" label="Waybill ID" sorting={sorting} />
              <th className="orders-table__actions-heading">Actions</th>
            </tr>
          </thead>

          <tbody>
            {pagination.pageItems.map((order, rowIndex) => {
              // Row-specific display values for the current order.
              const isExpanded = expandedOrderId === order.id;
              const isSelected = selectedOrderIds.includes(order.id);
              const hasWarning = Boolean(order.fraudWarning?.matched ?? order.fraudWarning);
              // Colour by where the money is, which is what the seller scans
              // this table for. Fraud stays red and outranks all of it - that
              // is a danger, the rest are states of a normal order.
              //   yellow  waiting on a transfer, do not pack
              //   blue    part paid, courier collects the rest
              //   green   paid in full, nothing to collect
              const paymentStatus = order.paymentStatus || "unpaid";
              const awaitsTransfer = paymentStatus === "pending-payment";
              const isPartlyPaid = paymentStatus === "partially-paid";
              const isFullyPaid = paymentStatus === "paid";
              const currentStatus = order.fulfilmentStatus || order.status || "pending";
              const availableStatuses = nextStatuses[currentStatus] ?? [];

              return (
              <Fragment key={order.id}>
              <Reveal as="tr" effect="fade" position={5 + rowIndex * 0.4} play={rowIndex < 12}
               className={[
                 isSelected ? "orders-table__row--selected" : "",
                 hasWarning ? "orders-table__row--warning" : "",
                 !hasWarning && awaitsTransfer ? "orders-table__row--deposit" : "",
                 !hasWarning && isPartlyPaid ? "orders-table__row--part-paid" : "",
                 !hasWarning && isFullyPaid ? "orders-table__row--paid" : "",
               ].filter(Boolean).join(" ")}
              >
                  <td>
                    <input
                      type="checkbox"
                      checked={isSelected}
                      onChange={() => toggleSelectedOrder(order.id)}
                      aria-label={`Select order ${order.orderNumber}`}
                    />
                  </td>

                  <td>
                    <button
                      className="orders-table__expand-button"
                      type="button"
                      onClick={() => toggleExpandedOrder(order.id)}
                      aria-expanded={isExpanded}
                      aria-label={
                        isExpanded
                          ? `Collapse order ${order.orderNumber}`
                          : `Expand order ${order.orderNumber}`
                      }
                    >
                      {isExpanded ? (
                        <ChevronDown size={18} />
                      ) : (
                        <ChevronRight size={18} />
                      )}
                    </button>
                  </td>

                  <td>
                    <strong className="orders-table__order-number">
                      #{order.orderNumber}
                    </strong>

                    <span className="orders-table__item-count">
                      {order.itemCount}{" "}
                      {order.itemCount === 1 ? "item" : "items"}
                    </span>
                  </td>

                  <td>
                    <strong>{order.customerName}</strong>
                    <span className="orders-table__secondary">
                      {order.phoneNumber}
                    </span>
                  </td>

                  <td>
                    <div className="orders-table__items">
                      {(order.items ?? []).slice(0, 3).map((item, index) => (
                        <span
                          className="orders-table__product-preview"
                          key={item.id ?? index}
                        >
                          {item.imageUrl ? (
                            <img src={item.imageUrl} alt="" />
                          ) : (
                            <Package size={18} aria-hidden="true" />
                          )}
                        </span>
                      ))}
                      {order.itemCount > 3 && <span className="orders-table__product-more">+{order.itemCount - 3}</span>}
                    </div>
                  </td>

                  <td className="orders-table__total">
                    <strong>{order.total}</strong>
                    <span className={`orders-table__payment orders-table__payment--${paymentLabel(order).toLowerCase().replace(/\s+/g, "-")}`}>
                      {paymentLabel(order)}
                    </span>
                  </td>

                  <td>
                    <strong>{order.courierCode || order.courier || "Not assigned"}</strong>
                  </td>

                  <td>
                    <span
                      className={`orders-table__status orders-table__status--${order.status}`}
                    >
                      {formatStatus(order.status)}
                    </span>
                  </td>

                  <td>
                    <span>{order.date}</span>
                    <span className="orders-table__secondary">
                      {order.time}
                    </span>
                  </td>

                  <td>{order.waybillNumber || "—"}</td>

                  <td>
                    <ActionMenu
                      label={`More actions for ${order.orderNumber}`}
                      items={[
                        {
                          label: "Edit order",
                          icon: <Pencil size={16} aria-hidden="true" />,
                          onClick: () => onEditOrder?.(order),
                        },
                        {
                          label: "Edit waybill number",
                          icon: <Hash size={16} aria-hidden="true" />,
                          onClick: () => editOrderWaybill(order),
                        },
                        {
                          label: "Print waybill",
                          icon: <Printer size={16} aria-hidden="true" />,
                          onClick: () => printOrderWaybill(order),
                        },
                        ...availableStatuses.map((status) => ({
                          label: `Mark as ${readableStatus(status)}`,
                          icon: <RefreshCw size={16} aria-hidden="true" />,
                          onClick: () => onStatusChange?.(order.id, status),
                        })),
                        {
                          label: "Report courier issue",
                          icon: <CircleAlert size={16} aria-hidden="true" />,
                          onClick: () => reportOrderCourierIssue(order),
                        },
                        ...(order.items?.length ? [{
                          label: "Warranty claim",
                          icon: <ShieldCheck size={16} aria-hidden="true" />,
                          onClick: () => onWarrantyClaim?.(order),
                        }] : []),
                        {
                          label: order.fraudReport ? "Fraud already reported" : "Report fake order",
                          icon: <Flag size={16} aria-hidden="true" />,
                          disabled: Boolean(order.fraudReport),
                          danger: true,
                          onClick: () => reportOrderAsFake(order),
                        },
                        {
                          label: "Remove order",
                          icon: <Trash2 size={16} aria-hidden="true" />,
                          danger: true,
                          onClick: () => onRemoveOrder?.(order),
                        },
                      ]}
                    />
                  </td>
                </Reveal>
                {/* Insert the detailed order information directly below its row. */}
                {isExpanded && (
  <tr className="orders-table__details-row">
    <td className="orders-table__details-cell" colSpan={11}>
                  <OrderDetails
                    businessId={businessId}
                    order={order}
                    onStatusChange={onStatusChange}
                    onGenerateWaybill={onGenerateWaybill}
                    onFraudReport={onFraudReport}
                    onRecordPayment={onRecordPayment}
                    onCourierIssue={onCourierIssue}
                    onWaybillSave={onWaybillSave}
                    onWarrantyClaim={onWarrantyClaim}
                  />
    </td>
  </tr>
)}
  </Fragment>

              );
            })}
          </tbody>
        </table>
      </div>

      <TablePagination pagination={pagination} label="orders" />
    </ScrollReveal>
  );
}

export default OrderTable;
