import { Reveal } from "./Motion";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  Clock,
  Upload,
  ChevronDown,
  CheckCircle2,
  CreditCard,
  Minus,
  Package,
  Plus,
  Search,
  ShoppingBag,
  Trash2,
  Truck,
  UserRound,
  X,
} from "lucide-react";

import { createCustomer, getCustomers } from "../services/customerService";
import { getCouriers, recommendCouriers } from "../services/courierService";
import { createStaffOrder } from "../services/orderService";
import { auth } from "../firebase/firebase";
import { getReadCacheSession } from "../services/readCache";
import { getProducts } from "../services/productService";
import {
  minorToSellerDecimal, readChangedStaffReview, sellerMinorLabel, sellerOrderMoneyMinor,
  sellerOrderPaymentReview, sellerOrderWeightGrams, usableSellerCourierQuotes,
} from "../services/sellerOrderQuote";
import ModalShell from "./ModalShell";
import OrderReceipt from "./OrderReceipt";
import "./AddOrderModal.css";

const emptyAddress = { line1: "", line2: "", city: "", district: "", postalCode: "" };
const emptyCustomer = { name: "", phoneNumber: "", secondaryPhoneNumber: "", email: "", address: { ...emptyAddress } };

function readAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(new Error("That image could not be read."));
    reader.readAsDataURL(file);
  });
}

function money(amount) {
  return `LKR ${Number(amount || 0).toLocaleString("en-LK", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function paidAmountInMinorUnits(value, totalMinor) {
  const amount = sellerOrderMoneyMinor(value);
  return Number.isSafeInteger(totalMinor) && amount !== null && amount > 0 && amount <= totalMinor ? amount : null;
}

function AddOrderModal({ isOpen, businessId, business, onClose, onCreated, onCheckOrders = onClose }) {
  const [customers, setCustomers] = useState([]);
  const [products, setProducts] = useState([]);
  const [couriers, setCouriers] = useState([]);
  const [customerId, setCustomerId] = useState("");
  const [customer, setCustomer] = useState(emptyCustomer);
  const [selectedProductId, setSelectedProductId] = useState("");
  const [variantQuantities, setVariantQuantities] = useState({});
  const [items, setItems] = useState([]);
  const [search, setSearch] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [source, setSource] = useState("dashboard");
  const [privateNote, setPrivateNote] = useState("");
  const [courierId, setCourierId] = useState("");
  const [isCourierPickerOpen, setIsCourierPickerOpen] = useState(false);
  const [quoteResult, setQuoteResult] = useState(null);
  const [quoteAttempt, setQuoteAttempt] = useState(0);
  const [discountAmount, setDiscountAmount] = useState("0");
  const [paymentMethod, setPaymentMethod] = useState("cod");
  const [depositAmount, setDepositAmount] = useState("0");
  const [receiptFile, setReceiptFile] = useState(null);
  const [isCheckoutOpen, setIsCheckoutOpen] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");
  const [receiptOrder, setReceiptOrder] = useState(null);
  const [loadedScope, setLoadedScope] = useState(null);
  const [posting, setPosting] = useState(null);
  const courierPickerRef = useRef(null);
  const currentSubmission = useRef(null);
  const submitting = useRef(null);
  // React may not have rendered the result yet. A captured old button
  // cannot start a second request during that gap.
  const submittedAttempt = useRef(null);
  const activeScope = useRef(null);
  const actorUid = auth.currentUser?.uid;
  const authEpoch = getReadCacheSession();
  const modalScope = useMemo(() => (isOpen && businessId && actorUid
    ? { businessId, actorUid, authEpoch } : null), [isOpen, businessId, actorUid, authEpoch]);

  useLayoutEffect(() => {
    activeScope.current = modalScope;
    return () => { activeScope.current = null; };
  }, [modalScope]);

  const isActiveScope = () => Boolean(modalScope && activeScope.current === modalScope
    && auth.currentUser?.uid === modalScope.actorUid && getReadCacheSession() === modalScope.authEpoch);
  const activePosting = modalScope && posting?.scope === modalScope ? posting : null;
  const savedReceipt = modalScope && receiptOrder?.scope === modalScope ? receiptOrder : null;
  const draftReady = Boolean(modalScope && loadedScope === modalScope);

  useEffect(() => {
    if (!modalScope) return undefined;
    let current = true;
    setIsLoading(true); setIsSaving(false); setLoadedScope(null); setPosting(null);
    setCustomers([]); setProducts([]); setCouriers([]);
    setCustomerId(""); setCustomer(emptyCustomer); setItems([]); setSearch("");
    setCategoryId(""); setSelectedProductId(""); setVariantQuantities({});
    setSource("dashboard"); setPrivateNote(""); setCourierId(""); setQuoteResult(null);
    setDiscountAmount("0"); setPaymentMethod("cod"); setDepositAmount("0"); setReceiptFile(null);
    setIsCheckoutOpen(false); setReceiptOrder(null); setErrorMessage("");

    Promise.all([getCustomers(businessId), getProducts(businessId), getCouriers(businessId)])
      .then(([customerRows, productRows, courierRows]) => {
        if (!current || !isActiveScope()) return;
        setLoadedScope(modalScope);
        setCustomers(customerRows);
        setProducts(productRows);
        setCouriers(courierRows.filter((courier) => courier.status === "active"));
      })
      .catch((error) => {
        if (!current || !isActiveScope()) return;
        setLoadedScope(modalScope);
        setErrorMessage(error.message);
      })
      .finally(() => current && isActiveScope() && setIsLoading(false));
    return () => { current = false; };
  }, [modalScope]);

  // Close the courier popover on an outside click.
  useEffect(() => {
    if (!isCourierPickerOpen) return undefined;
    function handleClick(event) {
      if (courierPickerRef.current && !courierPickerRef.current.contains(event.target)) {
        setIsCourierPickerOpen(false);
      }
    }
    document.addEventListener("mousedown", handleClick);
    return () => document.removeEventListener("mousedown", handleClick);
  }, [isCourierPickerOpen]);

  const categories = useMemo(() => Array.from(new Map(products.filter((product) => product.categoryId)
    .map((product) => [product.categoryId, product.categoryName || product.category]))), [products]);
  const matchingProducts = useMemo(() => {
    const query = search.trim().toLowerCase();
    return products.filter((product) => !categoryId || product.categoryId === categoryId)
      .filter((product) => !query || [product.name, product.sku, product.barcode, ...(product.sizes || []).flatMap((variant) => [variant.sku, variant.barcode])]
        .some((value) => String(value || "").toLowerCase().includes(query))).slice(0, 8);
  }, [products, search, categoryId]);

  const selectedProduct = products.find((product) => product.id === selectedProductId);
  const subtotal = items.reduce((sum, item) => sum + item.sellingPrice * item.quantity, 0);
  const discount = Math.min(Math.max(0, Number(discountAmount) || 0), subtotal);
  const totalWeightGrams = sellerOrderWeightGrams(items);
  const matrixTotal = Object.entries(variantQuantities).reduce((sum, [variantId, quantity]) => {
    const variant = selectedProduct?.sizes?.find((row) => String(row.id || row.sku) === String(variantId));
    const price = variant ? (variant.sellingPrice ?? selectedProduct.sellingPrice ?? 0) : 0;
    return sum + price * quantity;
  }, 0);
  const matrixUnitCount = Object.values(variantQuantities).reduce((sum, quantity) => sum + quantity, 0);

  const district = customer.address.district.trim();
  // Identity belongs to this rendered basket, district and payment choice,
  // not just the total weight. A→B→A still needs a new response for A.
  const quoteScope = useMemo(() => (
    draftReady && !isLoading && district && totalWeightGrams > 0
      ? { businessId, district, totalWeightGrams, items, paymentMethod, quoteAttempt }
      : null
  ), [draftReady, isLoading, businessId, district, totalWeightGrams, items, paymentMethod, quoteAttempt]);

  // Revoke the old result handler as soon as the changed form commits.
  useLayoutEffect(() => {
    if (!quoteScope) return undefined;
    let current = true;
    const timeout = setTimeout(() => {
      recommendCouriers(quoteScope.businessId, quoteScope.totalWeightGrams, quoteScope.district)
        .then((recommendations) => {
          if (!current) return;
          const quotes = usableSellerCourierQuotes(recommendations);
          setQuoteResult({ scope: quoteScope, quotes });
          setCourierId((previous) => quotes.some((row) => row.courier.id === previous)
            ? previous : quotes[0]?.courier.id || "");
        })
        .catch(() => {
          if (!current) return;
          setQuoteResult({ scope: quoteScope, quotes: [] });
          setCourierId("");
        });
    }, 300);
    return () => { current = false; clearTimeout(timeout); };
  }, [quoteScope]);

  const matchingQuoteResult = quoteScope && quoteResult?.scope === quoteScope ? quoteResult : null;
  const courierQuotes = matchingQuoteResult?.quotes ?? [];
  const selectedQuote = courierQuotes.find((row) => row.courier.id === courierId);
  const isLoadingQuotes = Boolean(quoteScope && !matchingQuoteResult);
  const canRetryQuote = Boolean(matchingQuoteResult && !courierQuotes.length);
  const retryQuote = () => setQuoteAttempt((attempt) => attempt + 1);
  const quoteLabel = isLoadingQuotes ? "Fetching rates…"
    : canRetryQuote ? "Delivery quote unavailable"
      : items.length > 0 && !(totalWeightGrams > 0) ? "Item weight unavailable"
        : couriers.length === 0 ? "No couriers configured" : "Needs items & district";

  const deliveryFee = selectedQuote ? selectedQuote.deliveryFeeMinor / 100 : null;
  const total = deliveryFee === null ? null : Math.max(0, subtotal - discount + deliveryFee);
  const paidReview = useMemo(() => (paymentMethod === "paid"
    ? sellerOrderPaymentReview(items, selectedQuote, district, discountAmount)
    : null), [paymentMethod, items, selectedQuote, district, discountAmount]);
  const totalMinor = paymentMethod === "paid" ? paidReview?.totalMinor ?? null : null;
  const recordedAmountMinor = paidAmountInMinorUnits(depositAmount, totalMinor);
  const partialPayment = recordedAmountMinor !== null && recordedAmountMinor < totalMinor;
  const invalidPaidAmount = paymentMethod === "paid" && recordedAmountMinor === null;
  const canConfirm = Boolean(selectedQuote) && !invalidPaidAmount;
  const balanceDueMinor = totalMinor === null ? null : totalMinor - (recordedAmountMinor ?? 0);

  // Keep the exact submitted controls current while file/customer requests
  // are pending. A closed/reopened form is a different submission.
  const submission = useMemo(() => (
    draftReady && isCheckoutOpen && selectedQuote
      ? { selectedQuote, paidReview, customer, customerId, discountAmount, depositAmount, receiptFile, privateNote, source }
      : null
  ), [modalScope, draftReady, isCheckoutOpen, selectedQuote, paidReview, customer, customerId, discountAmount, depositAmount, receiptFile, privateNote, source]);
  useLayoutEffect(() => {
    currentSubmission.current = submission;
    return () => { currentSubmission.current = null; };
  }, [submission]);

  function choosePaymentMethod(method) {
    if (method !== "paid") setReceiptFile(null);
    setPaymentMethod(method);
  }

  function clearBuyerPayment() {
    setReceiptFile(null);
    setDepositAmount("0");
  }

  function chooseCustomer(event) {
    const id = event.target.value;
    if (id !== customerId) clearBuyerPayment();
    setCustomerId(id);
    const selected = customers.find((row) => row.id === id);
    if (!selected) return;
    setCustomer({
      name: selected.name || "",
      phoneNumber: selected.phoneNumber || selected.normalizedPhone || "",
      secondaryPhoneNumber: selected.secondaryPhoneNumber || selected.normalizedSecondaryPhone || "",
      email: selected.email || "",
      address: { ...emptyAddress, ...selected.defaultAddress },
    });
  }

  function startNewCustomer() {
    clearBuyerPayment();
    setCustomerId("");
    setCustomer(emptyCustomer);
  }

  function updateCustomer(event) {
    const { name, value } = event.target;
    if (["name", "phoneNumber", "secondaryPhoneNumber", "email"].includes(name) && customer[name] !== value) {
      clearBuyerPayment();
    }
    if (name.startsWith("address.")) {
      const field = name.slice(8);
      setCustomer((current) => ({ ...current, address: { ...current.address, [field]: value } }));
    } else setCustomer((current) => ({ ...current, [name]: value }));
  }

  function chooseProduct(product) {
    setSelectedProductId(product.id);
    const availableSizes = product.sizes || [];
    // If product has only 1 variant in stock, auto-select quantity 1 for instant add
    if (availableSizes.length === 1 && ((availableSizes[0].stock ?? availableSizes[0].stockAvailable ?? 0) > 0)) {
      const vId = availableSizes[0].id || availableSizes[0].sku || `${product.id}-0`;
      setVariantQuantities({ [vId]: 1 });
    } else {
      setVariantQuantities({});
    }
  }

  function changeVariantQuantity(variant, delta) {
    const vId = variant.id || variant.sku;
    const maxStock = variant.stock ?? variant.stockAvailable ?? 999;
    setVariantQuantities((current) => {
      const next = Math.max(0, Math.min(maxStock, (current[vId] || 0) + delta));
      const updated = { ...current, [vId]: next };
      if (next === 0) delete updated[vId];
      return updated;
    });
  }

  function addMatrixToOrder() {
    if (!selectedProduct || matrixUnitCount === 0) return;
    setItems((current) => {
      let next = current;
      for (const variant of (selectedProduct.sizes || [])) {
        const vId = variant.id || variant.sku;
        const quantity = variantQuantities[vId];
        if (!quantity) continue;
        const existing = next.find((item) => item.variantId === vId);
        const row = {
          ...variant,
          variantId: vId,
          productId: selectedProduct.id,
          productName: selectedProduct.name,
          sellingPrice: variant.sellingPrice ?? selectedProduct.sellingPrice ?? 0,
          image: variant.imageUrl || selectedProduct.images?.[0] || "",
          weightGrams: selectedProduct.weightGrams,
        };
        next = existing
          ? next.map((item) => item.variantId === vId ? { ...item, quantity: item.quantity + quantity } : item)
          : [...next, { ...row, quantity }];
      }
      return next;
    });
    setSelectedProductId("");
    setVariantQuantities({});
    setErrorMessage("");
  }

  function changeItemQuantity(variantId, amount) {
    setItems((current) => current.map((item) => item.variantId === variantId
      ? { ...item, quantity: Math.max(1, Math.min(item.stock, item.quantity + amount)) }
      : item));
  }

  function openCheckout(event) {
    event.preventDefault();
    if (!isActiveScope() || activePosting || savedReceipt) return;
    if (!customer.name || !customer.phoneNumber || !customer.address.line1 || !customer.address.city || !customer.address.district) return setErrorMessage("Complete the required customer and delivery fields.");
    if (!items.length) return setErrorMessage("Add at least one item to the order.");
    if (!selectedQuote) return setErrorMessage("Get a current delivery quote before checking out.");
    setErrorMessage("");
    setIsCheckoutOpen(true);
  }

  function checkOrdersAfterAttempt() {
    if (!isActiveScope()) return;
    // Revoke the old scope immediately, before a pending token/read can finish.
    activeScope.current = null;
    onCheckOrders();
  }

  function askToLeavePendingOrder() {
    const attempt = submittedAttempt.current;
    if (!isActiveScope() || attempt?.scope !== modalScope) return;
    // The network phase can advance before the old modal button rerenders.
    if (attempt.phase === "customer") {
      attempt.phase = "customer-unknown";
      currentSubmission.current = null;
      setReceiptFile(null);
      setPosting({ scope: modalScope, status: "customer-unknown" });
    } else if (attempt.phase === "order") {
      attempt.phase = "leaving-order";
      setPosting({ scope: modalScope, status: "leaving-order" });
    }
  }

  async function createConfirmedOrder() {
    const isCurrent = () => isActiveScope() && submission && submission === currentSubmission.current;
    if (!canConfirm || !isCurrent() || activePosting || savedReceipt
      || submitting.current?.scope === modalScope || submittedAttempt.current?.scope === modalScope) return;
    const run = { scope: modalScope, phase: "file" };
    submitting.current = run;
    setIsSaving(true);
    setErrorMessage("");
    let stage = "file";
    let createdCustomer;
    let saved;
    function stopForUnconfirmedResult() {
      if (!isActiveScope()) return;
      run.phase = stage === "customer" ? "customer-unknown" : "order-unknown";
      setReceiptFile(null);
      setPosting({ scope: modalScope, status: run.phase });
      setIsCheckoutOpen(false);
    }
    try {
      // Read before any mutation, and recheck the same review and login after each await.
      const receiptDataUrl = recordedAmountMinor !== null && receiptFile ? await readAsDataUrl(receiptFile) : "";
      if (!isCurrent()) return;
      submittedAttempt.current = run;
      let finalCustomerId = customerId;
      if (!finalCustomerId) {
        stage = "customer";
        run.phase = stage;
        setPosting({ scope: modalScope, status: "sending-customer" });
        createdCustomer = await createCustomer(businessId, customer, isCurrent);
        if (!isCurrent()) {
          stopForUnconfirmedResult();
          return;
        }
        if (typeof createdCustomer?.id !== "string" || !createdCustomer.id) throw new Error("Customer outcome unknown.");
        finalCustomerId = createdCustomer.id;
      }
      stage = "order";
      run.phase = stage;
      setPosting({ scope: modalScope, status: "sending-order" });
      saved = await createStaffOrder(businessId, {
        customerId: finalCustomerId,
        customerEmail: customer.email,
        email: customer.email,
        secondaryPhoneNumber: customer.secondaryPhoneNumber,
        items: items.map((item) => ({ variantId: item.variantId, quantity: item.quantity })),
        deliveryAddress: customer.address,
        courierId: submission.selectedQuote.courier.id,
        paymentMethod: paymentMethod === "pending"
          ? "paid"
          : partialPayment ? "deposit" : paymentMethod,
        paymentPending: paymentMethod === "pending",
        ...(recordedAmountMinor !== null
          ? { staffPaymentReview: { ...submission.paidReview, receivedMinor: recordedAmountMinor } }
          : { depositAmount: 0, discountAmount }),
        ...(receiptDataUrl ? { receiptImage: receiptDataUrl } : {}),
        source,
        privateNote,
      }, isCurrent);
    } catch (error) {
      if (!isCurrent()) {
        if (stage !== "file") stopForUnconfirmedResult();
        return;
      }
      const customerRejected = stage === "customer" && (
        (error?.status === 422 && error.code === "validation_error")
        || (error?.status === 409 && error.code === "customer_phone_already_exists")
      );
      if (stage === "file" || customerRejected || (stage === "order" && error?.details?.staffOrderRejected === true)) {
        if (submittedAttempt.current === run) submittedAttempt.current = null;
        currentSubmission.current = null; // correction must come from a newly rendered review.
        if (createdCustomer?.id) {
          // That separate, known customer creation already completed. Fix the
          // order without attempting to recreate its customer.
          setCustomers((current) => [createdCustomer, ...current.filter((row) => row.id !== createdCustomer.id)]);
          setCustomerId(createdCustomer.id);
        }
        const reviewChanged = error?.status === 409 && error?.code === "staff_payment_review_changed";
        const changedReview = reviewChanged
          ? readChangedStaffReview(error.details.currentReview, submission.paidReview) : null;
        setPosting(null);
        if (reviewChanged) {
          setReceiptFile(null);
          setDepositAmount("0");
          retryQuote();
        }
        if (changedReview) {
          // A drifted review is not authority to re-use a received amount,
          // a slip, or a prior Create button. Get rates for the current units
          // and require a fresh, explicit review of the amount received.
          const changedLines = new Map(changedReview.lines.map((line) => [line.variantId, line]));
          setItems((current) => current !== items ? current : current.map((item) => {
            const line = changedLines.get(item.variantId);
            return {
              ...item, sellingPriceMinor: line.unitPriceMinor, sellingPrice: line.unitPriceMinor / 100,
              weightGrams: line.unitWeightGrams,
            };
          }));
          setErrorMessage("The order was not saved. Review the updated amounts and enter what you actually received.");
        } else {
          setErrorMessage(error?.message || "Check the details and try again.");
          setIsCheckoutOpen(false);
        }
      } else {
        stopForUnconfirmedResult();
      }
      return;
    } finally {
      if (submitting.current === run) {
        submitting.current = null;
        if (isActiveScope()) setIsSaving(false);
      }
    }
    if (!isCurrent()) {
      stopForUnconfirmedResult();
      return;
    }
    run.phase = "saved";
    const { order, receiptStatus } = saved;
    const finalOrder = {
      ...order,
      customerEmail: customer.email || order.customerEmail || order.customerSnapshot?.email,
      customerSnapshot: {
        ...order.customerSnapshot,
        email: customer.email || order.customerSnapshot?.email || "",
      },
    };
    setReceiptFile(null);
    setReceiptOrder({ scope: modalScope, order: finalOrder, receiptStatus });
    setPosting(null);
    setIsCheckoutOpen(false);
    onCreated(finalOrder);
  }

  return <>
    <ModalShell
      isOpen={isOpen && !activePosting && !savedReceipt && (!draftReady || !isCheckoutOpen)}
      title="Add Order"
      description="Create and dispatch a customer order with courier routing."
      icon={ShoppingBag}
      iconTone="order"
      onClose={onClose}
      size="full"
    >
      {!draftReady || isLoading ? (
        <div className="order-dialog__loading">
          <Package size={28} />
          <span>Loading catalogue and couriers...</span>
        </div>
      ) : (
        <form className="order-dialog order-dialog--modern" onSubmit={openCheckout}>
          <div className="order-dialog__body">
            {/* Customer Details Column */}
            <section className="order-dialog__customer">
              <header className="order-dialog__section-header">
                <div className="order-dialog__section-title">
                  <span className="order-dialog__section-icon"><UserRound size={15} /></span>
                  <div>
                    <strong>Customer details</strong>
                    <small>Customer profile & delivery destination</small>
                  </div>
                </div>
                <button type="button" className="order-dialog__btn-new" onClick={startNewCustomer}>
                  <Plus size={13} /> New customer
                </button>
              </header>

              <label className="order-dialog__search">
                <Search size={15} />
                <select value={customerId} onChange={chooseCustomer}>
                  <option value="">Search existing customer or enter below...</option>
                  {customers.map((row) => (
                    <option key={row.id} value={row.id}>{row.name} — {row.normalizedPhone}</option>
                  ))}
                </select>
              </label>

              <div className="order-dialog__customer-fields">
                <label>
                  Full name
                  <input name="name" value={customer.name} onChange={updateCustomer} placeholder="e.g. Kasun Perera" required />
                </label>
                <label>
                  Email address
                  <input name="email" type="email" value={customer.email} onChange={updateCustomer} placeholder="name@example.com" />
                </label>
                <label>
                  1st Phone number
                  <input name="phoneNumber" value={customer.phoneNumber} onChange={updateCustomer} placeholder="07XXXXXXXX" required />
                </label>
                <label>
                  2nd Phone number
                  <input name="secondaryPhoneNumber" value={customer.secondaryPhoneNumber} onChange={updateCustomer} placeholder="Optional" />
                </label>
                <label className="order-dialog__wide">
                  Street address
                  <textarea name="address.line1" value={customer.address.line1} onChange={updateCustomer} placeholder="House / street address" rows={2} required />
                </label>
                <label>
                  City
                  <input name="address.city" value={customer.address.city} onChange={updateCustomer} placeholder="City" required />
                </label>
                <label>
                  District
                  <input name="address.district" value={customer.address.district} onChange={updateCustomer} placeholder="District" required />
                </label>
                <label className="order-dialog__wide">
                  Order note
                  <textarea value={privateNote} onChange={(event) => setPrivateNote(event.target.value)} placeholder="Delivery instructions or private notes..." rows={2} />
                </label>
              </div>
            </section>

            {/* Products & Items Column */}
            <section className="order-dialog__items">
              <header className="order-dialog__section-header">
                <div className="order-dialog__section-title">
                  <span className="order-dialog__section-icon"><Package size={15} /></span>
                  <div>
                    <strong>Select products</strong>
                    <small>Browse catalogue and pick sizes</small>
                  </div>
                </div>
              </header>

              <div className="order-dialog__filters">
                <label className="order-dialog__search">
                  <Search size={15} />
                  <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search product name, SKU, or barcode..." />
                </label>
                <select value={categoryId} onChange={(event) => setCategoryId(event.target.value)}>
                  <option value="">All Categories</option>
                  {categories.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
                </select>
              </div>

              {!selectedProduct ? (
                <div className="order-dialog__results">
                  {!search && !categoryId ? (
                    <div className="order-dialog__empty-prompt">
                      <Search size={22} />
                      <p>Type above or select a category to view products.</p>
                    </div>
                  ) : matchingProducts.length === 0 ? (
                    <div className="order-dialog__empty-prompt">
                      <p>No products match your search.</p>
                    </div>
                  ) : (
                    <div className="order-dialog__product-grid">
                      {matchingProducts.map((product) => {
                        const inStock = product.stock > 0;
                        return (
                          <button
                            type="button"
                            key={product.id}
                            className={`order-dialog__product-card${!inStock ? " is-out-of-stock" : ""}`}
                            onClick={() => chooseProduct(product)}
                          >
                            <div className="order-dialog__product-thumb">
                              {product.images?.[0] ? <img src={product.images[0]} alt="" /> : <Package size={20} />}
                            </div>
                            <div className="order-dialog__product-info">
                              <strong>{product.name}</strong>
                              <span className="order-dialog__product-meta">
                                {product.colour ? `${product.colour} · ` : ""}
                                {product.sizes.length > 1 ? `${product.sizes.length} sizes` : "1 size"}
                              </span>
                              <div className="order-dialog__product-stock-tag">
                                {inStock ? (
                                  <span className={product.stock <= 5 ? "tag-low" : "tag-in"}>
                                    {product.stock} in stock
                                  </span>
                                ) : (
                                  <span className="tag-out">Sold out</span>
                                )}
                              </div>
                            </div>
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
              ) : (
                <div className="order-dialog__matrix">
                  <header>
                    <div className="order-dialog__matrix-thumb">
                      {selectedProduct.images?.[0] ? <img src={selectedProduct.images[0]} alt="" /> : <Package size={18} />}
                    </div>
                    <span>
                      <strong>{selectedProduct.name}{selectedProduct.colour ? ` · ${selectedProduct.colour}` : ""}</strong>
                      <small>{selectedProduct.sizes?.length || 1} size(s) · {selectedProduct.stock} in stock</small>
                    </span>
                    <button type="button" className="order-dialog__change-btn" onClick={() => { setSelectedProductId(""); setVariantQuantities({}); }}>
                      Change
                    </button>
                  </header>
                  <div className="order-dialog__matrix-rows">
                    {(selectedProduct.sizes || []).map((variant, index) => {
                      const vId = variant.id || variant.sku || `${selectedProduct.id}-${index}`;
                      const quantity = variantQuantities[vId] || 0;
                      const stockVal = variant.stock ?? variant.stockAvailable ?? 0;
                      const soldOut = stockVal <= 0;
                      const unitPrice = variant.sellingPrice ?? selectedProduct.sellingPrice ?? 0;
                      return (
                        <div className={`order-dialog__matrix-row${soldOut ? " is-sold-out" : ""}${quantity > 0 ? " is-selected" : ""}`} key={vId}>
                          <span className="order-dialog__variant-main">
                            <small>Variant</small>
                            <strong>{variant.size ? `Size ${variant.size}` : "Standard option"}</strong>
                            <small className="mono">{variant.sku}{variant.barcode ? ` · ${variant.barcode}` : ""}</small>
                          </span>
                          <span className="order-dialog__variant-stat">
                            <small>Stock</small>
                            <strong>{soldOut ? <em className="order-dialog__soldout-tag">Sold out</em> : stockVal <= 5 ? <em className="order-dialog__low-tag">{stockVal} left</em> : `${stockVal} in stock`}</strong>
                          </span>
                          <span className="order-dialog__variant-stat">
                            <small>Price</small>
                            <strong>{money(unitPrice)}</strong>
                          </span>
                          <span className="order-dialog__quantity">
                            <button type="button" disabled={soldOut || quantity <= 0} onClick={() => changeVariantQuantity(variant, -1)} aria-label="Decrease quantity"><Minus size={12} /></button>
                            <b>{quantity}</b>
                            <button type="button" disabled={soldOut || quantity >= stockVal} onClick={() => changeVariantQuantity(variant, 1)} aria-label="Increase quantity"><Plus size={12} /></button>
                          </span>
                          <span className="order-dialog__variant-stat order-dialog__variant-total">
                            <small>Line total</small>
                            <strong>{quantity > 0 ? money(unitPrice * quantity) : "—"}</strong>
                          </span>
                        </div>
                      );
                    })}
                  </div>
                  <footer>
                    <span>{matrixUnitCount > 0 ? `${matrixUnitCount} unit(s) selected · ${money(matrixTotal)}` : "Select quantity to add to order"}</span>
                    <button type="button" className="order-dialog__add-item" disabled={matrixUnitCount === 0} onClick={addMatrixToOrder}>
                      <Plus size={13} /> Add to order
                    </button>
                  </footer>
                </div>
              )}

              <header className="order-dialog__section-header order-dialog__items-header">
                <div className="order-dialog__section-title">
                  <span className="order-dialog__section-icon"><ShoppingBag size={15} /></span>
                  <div>
                    <strong>Order items ({items.length})</strong>
                    <small>Items to be packed and fulfilled</small>
                  </div>
                </div>
              </header>

              <div className="order-dialog__table">
                <div className="order-dialog__table-head">
                  <span>ITEM</span>
                  <span>QTY</span>
                  <span>PRICE</span>
                  <span />
                </div>
                <div className="order-dialog__table-body">
                  {items.length === 0 && (
                    <div className="order-dialog__empty-cart">
                      <ShoppingBag size={22} />
                      <p>No items added yet.<br />Select products from above to add them.</p>
                    </div>
                  )}
                  {items.map((item) => (
                    <div className="order-dialog__table-row" key={item.variantId}>
                      <div className="order-dialog__table-item">
                        {item.image ? <img src={item.image} alt="" /> : <div className="order-dialog__item-placeholder"><Package size={16} /></div>}
                        <span>
                          <strong>{item.productName}</strong>
                          <small>{item.size ? `Size ${item.size}` : item.sku}</small>
                        </span>
                      </div>
                      <span className="order-dialog__quantity">
                        <button type="button" onClick={() => changeItemQuantity(item.variantId, -1)}><Minus size={13} /></button>
                        <b>{item.quantity}</b>
                        <button type="button" onClick={() => changeItemQuantity(item.variantId, 1)}><Plus size={13} /></button>
                      </span>
                      <strong className="order-dialog__item-price">{money(item.sellingPrice * item.quantity)}</strong>
                      <button type="button" className="order-dialog__btn-delete" title="Remove item" onClick={() => setItems((current) => current.filter((row) => row.variantId !== item.variantId))}>
                        <Trash2 size={15} />
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            </section>
          </div>

          {errorMessage && <p className="order-dialog__error">{errorMessage}</p>}
          <footer className="order-dialog__footer">
            <div className="order-dialog__footer-total">
              <span>Items subtotal ({items.length} item{items.length !== 1 ? "s" : ""})</span>
              <strong>{money(subtotal)}</strong>
            </div>

            <div className="order-dialog__courier" ref={courierPickerRef}>
              <span className="order-dialog__footer-label">Courier:</span>
              <button
                type="button"
                className="order-dialog__courier-chip"
                onClick={() => setIsCourierPickerOpen((open) => !open)}
                disabled={courierQuotes.length === 0}
                title="District sets the courier surcharge, so it must be entered before a delivery quote."
              >
                <span className="order-dialog__courier-dot" />
                <span className="order-dialog__courier-name">
                  {selectedQuote ? selectedQuote.courier.name : quoteLabel}
                </span>
                {selectedQuote && <span className="order-dialog__courier-fee">{money(deliveryFee)}</span>}
                <ChevronDown size={14} />
              </button>

              {canRetryQuote && <button type="button" className="order-dialog__change-btn" onClick={retryQuote}>Retry rates</button>}
              {isCourierPickerOpen && courierQuotes.length > 0 && (
                <Reveal effect="menu" className="order-dialog__courier-popover">
                  <div className="order-dialog__courier-popover-title">Select Courier Service</div>
                  {courierQuotes.map((quote, index) => (
                    <button
                      type="button"
                      key={quote.courier.id}
                      className={`order-dialog__courier-option${quote.courier.id === courierId ? " is-active" : ""}`}
                      onClick={() => { setCourierId(quote.courier.id); setIsCourierPickerOpen(false); }}
                    >
                      <span className="order-dialog__courier-radio" />
                      <span className="order-dialog__courier-info">
                        <strong>{quote.courier.name}</strong>
                        <small>
                          {quote.courier.averageDeliveryDays ? `${quote.courier.averageDeliveryDays} day(s)` : "Standard delivery"}
                          {index === 0 ? " · Recommended" : ""}
                        </small>
                      </span>
                      <b className="order-dialog__courier-option-price">{money(quote.deliveryFeeMinor / 100)}</b>
                    </button>
                  ))}
                </Reveal>
              )}
            </div>

            <div className="order-dialog__footer-actions">
              <button type="button" className="order-dialog__btn-cancel" onClick={onClose}>Cancel</button>
              <button className="order-dialog__checkout" type="submit" disabled={!selectedQuote}>
                Review & Checkout →
              </button>
            </div>
          </footer>
        </form>
      )}
    </ModalShell>

    {draftReady && isCheckoutOpen && !activePosting && <Reveal effect="fade" className="order-summary__backdrop" role="presentation">
      <Reveal as="section" effect="pop" className="order-summary" role="dialog" aria-modal="true" aria-labelledby="order-summary-title">
        <header>
          <div className="order-summary__heading">
            <span className="order-summary__heading-icon"><ShoppingBag size={18} /></span>
            <span><h2 id="order-summary-title">Review order</h2><small>Check the details before creating this order.</small></span>
          </div>
          <button type="button" aria-label="Close order summary" onClick={() => setIsCheckoutOpen(false)}><X size={19} /></button>
        </header>
        <div className="order-summary__body">
          <div className="order-summary__recap">
            <div className="order-summary__recap-card">
              <span className="order-summary__card-label"><UserRound size={12} /> Customer</span>
              <strong>{customer.name}</strong>
              <small>{customer.phoneNumber}</small>
              <small>{[customer.address.line1, customer.address.city, customer.address.district].filter(Boolean).join(", ")}</small>
            </div>
            <div className="order-summary__recap-card">
              <span className="order-summary__card-label"><Truck size={12} /> Delivery</span>
              <strong>{selectedQuote?.courier.name || "No courier"}</strong>
              <small>{totalWeightGrams !== null ? `${(totalWeightGrams / 1000).toFixed(3)} kg` : "Weight unavailable"} · {district}</small>
              <small>{selectedQuote?.courier.averageDeliveryDays ? `${selectedQuote.courier.averageDeliveryDays} day(s)` : ""}</small>
            </div>
          </div>

          <div className="order-summary__items">
            <strong className="order-summary__section-title"><Package size={13} /> Order items <em>{items.length}</em></strong>
            {items.map((item, index) => {
              const reviewedLine = paidReview?.lines[index];
              return (
                <div key={item.variantId} className="order-summary__item-row">
                  <span><strong>{item.productName}{item.size ? ` · ${item.size}` : ""}</strong><small className="mono">{item.sku} · {item.quantity} × {reviewedLine ? sellerMinorLabel(reviewedLine.unitPriceMinor) : money(item.sellingPrice)}</small></span>
                  <strong>{reviewedLine ? sellerMinorLabel(reviewedLine.unitPriceMinor * item.quantity) : money(item.sellingPrice * item.quantity)}</strong>
                </div>
              );
            })}
          </div>

          <div className="order-summary__totals">
            <div><span>Items subtotal</span><strong>{paidReview ? sellerMinorLabel(paidReview.subtotalMinor) : money(subtotal)}</strong></div>
            <label><span>Discount</span><span className="order-summary__discount">− <input aria-label="Discount amount" type="number" min="0" max={subtotal} step={paymentMethod === "paid" ? "0.01" : undefined} value={discountAmount} onChange={(event) => setDiscountAmount(event.target.value)} /></span></label>
            <div><span>Delivery fee {selectedQuote && <small className="order-summary__confirmed"><CheckCircle2 size={10} /> Quoted</small>}</span><strong>{selectedQuote ? sellerMinorLabel(selectedQuote.deliveryFeeMinor) : "Unavailable"}</strong></div>
            <div className="order-summary__total"><strong>Order total</strong><strong>{paymentMethod === "paid"
              ? (paidReview ? sellerMinorLabel(totalMinor) : "Unavailable")
              : (selectedQuote ? money(total) : "Unavailable")}</strong></div>
          </div>

          {/* The same three states the storefront uses, so an order typed in
              by the seller and one placed by a customer behave identically
              from here on - one set of rules, one row colour, one way to
              record the money when it lands. */}
          {/* A div, not a fieldset. A fieldset laid out as a grid inside a
              grid paints taller than the track it is given, so the panel below
              was drawn over its own radio cards - measured at 73px painted
              against a 33px track. */}
          <div className="order-summary__payment" role="radiogroup" aria-label="Payment method">
            <span className="order-summary__payment-legend">Payment method</span>
            <label><input type="radio" name="payment" checked={paymentMethod === "cod"} onChange={() => choosePaymentMethod("cod")} /><CreditCard size={16} /><span><strong>Cash on delivery</strong><small>The courier collects the whole total</small></span></label>
            <label><input type="radio" name="payment" checked={paymentMethod === "pending"} onChange={() => choosePaymentMethod("pending")} /><Clock size={16} /><span><strong>To be paid</strong><small>Waiting on a transfer - record it when it lands</small></span></label>
            <label><input type="radio" name="payment" checked={paymentMethod === "paid"} onChange={() => choosePaymentMethod("paid")} /><CheckCircle2 size={16} /><span><strong>Paid</strong><small>Money already received - enter how much</small></span></label>
          </div>

          {paymentMethod === "pending" && (
            <p className="order-summary__pending-note">
              This order will show in yellow until the payment is recorded, and
              cannot be confirmed before then.
            </p>
          )}

          {/* Exactly the fields of the Record payment popup, because it is the
              same act: what arrived, and the proof of it. Anything short of the
              total becomes the amount the courier collects. */}
          {paymentMethod === "paid" && (
            <div className="order-summary__paid">
              <label>
                <span>Amount received (LKR)</span>
                <input
                  type="number"
                  min="0.01"
                  max={totalMinor === null ? undefined : minorToSellerDecimal(totalMinor)}
                  disabled={!paidReview}
                  aria-describedby={selectedQuote && invalidPaidAmount ? "seller-paid-amount-help" : undefined}
                  step="0.01"
                  value={depositAmount}
                  onChange={(event) => setDepositAmount(event.target.value)}
                />
              </label>
              <button type="button" disabled={!selectedQuote || !(totalMinor > 0)}
                onClick={() => totalMinor > 0 && setDepositAmount(minorToSellerDecimal(totalMinor))}>
                Paid in full
              </button>
              {selectedQuote && invalidPaidAmount && (
                <small id="seller-paid-amount-help">{totalMinor > 0
                  ? "Enter the amount received, up to the order total, with no more than two decimal places."
                  : paidReview ? "There is no amount to record as paid for this order."
                    : "Check the item prices, delivery fee and discount before recording payment."}</small>
              )}
              <label className="order-summary__receipt">
                <span>Payment receipt</span>
                <div>
                  <Upload size={15} />
                  {receiptFile ? receiptFile.name : "Attach the slip or screenshot"}
                  <input
                    type="file"
                    accept="image/*"
                    onChange={(event) => setReceiptFile(event.target.files?.[0] || null)}
                  />
                </div>
              </label>
            </div>
          )}

          {recordedAmountMinor !== null && (
            <div className="order-summary__balance">
              <span>Balance to collect</span>
              <strong>{sellerMinorLabel(balanceDueMinor)}</strong>
              <small>{sellerMinorLabel(totalMinor)} total less {sellerMinorLabel(recordedAmountMinor)} already paid</small>
            </div>
          )}
          {errorMessage && <p role="alert" className="order-dialog__error">{errorMessage}</p>}
        </div>
        <footer>
          <button type="button" onClick={() => setIsCheckoutOpen(false)}>Back to items</button>
          <div className="order-summary__submit">
            <span role={selectedQuote ? undefined : "status"}>{selectedQuote
              ? (recordedAmountMinor !== null ? `Collect ${sellerMinorLabel(balanceDueMinor)}`
                : paymentMethod === "paid" ? (paidReview ? sellerMinorLabel(totalMinor) : "Review unavailable")
                  : money(total)) : quoteLabel}</span>
            {canRetryQuote && <button type="button" onClick={retryQuote}>Retry rates</button>}
            <button type="button" onClick={createConfirmedOrder} disabled={isSaving || !canConfirm}>{isSaving ? "Creating..." : "Create order"}</button>
          </div>
        </footer>
      </Reveal>
    </Reveal>}
    {activePosting && <ModalShell isOpen size="medium"
      title={activePosting.status === "sending-order" ? "Saving order" : activePosting.status === "sending-customer"
        ? "Saving customer details" : "Check before continuing"}
      onClose={activePosting.status.startsWith("sending-") ? askToLeavePendingOrder : checkOrdersAfterAttempt}>
      {activePosting.status.startsWith("sending-") ? (
        <p role="status">Waiting for the {activePosting.status === "sending-order" ? "order" : "customer"} result…</p>
      ) : (
        <>
          <p role="alert">{activePosting.status === "customer-unknown"
            ? "Couldn’t confirm whether the customer was saved. No order was submitted. Check Customers before adding the same customer again."
            : activePosting.status === "leaving-order"
              ? "The order may already be saved. Check Orders before creating it again."
              : "Couldn’t confirm whether the order was saved. Check Orders before creating it again."}</p>
          <button className="page__add-button" type="button" onClick={checkOrdersAfterAttempt}>
            {activePosting.status === "customer-unknown" ? "Return to Orders" : "Check Orders"}
          </button>
        </>
      )}
    </ModalShell>}
    {savedReceipt && <OrderReceipt business={business} order={savedReceipt.order} staffReceiptStatus={savedReceipt.receiptStatus}
      closeLabel="Return to Orders" onClose={onClose} />}
  </>;
}

export default AddOrderModal;
