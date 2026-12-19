import PageLoader from "../components/PageLoader";
import { PressButton, Reveal, ScrollReveal } from "../components/Motion";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  Bell,
  Bot,
  Building2,
  Check,
  ChevronDown,
  CheckCircle2,
  CircleUserRound,
  ClipboardList,
  Copy,
  Headset,
  HelpCircle,
  Mail,
  MapPin,
  Menu,
  MessageCircleQuestion,
  Mic,
  MicOff,
  Minus,
  Moon,
  Package,
  Paperclip,
  Phone,
  Plus,
  Search,
  Send,
  ShieldCheck,
  ShoppingBag,
  ShoppingCart,
  SlidersHorizontal,
  Sparkles,
  Star,
  Store,
  Sun,
  Trash2,
  UserRound,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import { useParams } from "react-router-dom";
import vendlyLogo from "../assets/vendly-logo.png";
import { SRI_LANKA_DISTRICTS } from "../data/districts";
import { splitMessageBlocks } from "../data/messageBlocks";
import { CHAT_SUGGESTIONS, storefrontText } from "../data/storefrontText";
import {
  createPublicChatOrder,
  createPublicChatSession,
  getPublicProduct,
  getPublicProductReviews,
  getPublicStore,
  getCustomerOrders,
  getPublicChatAttachmentLink,
  getPublicChatMessages,
  resumePublicChatSession,
  sendPublicChatImage,
  sendPublicChatMessage,
  submitPublicReview,
} from "../services/publicService";
import ChatPaymentForm from "../components/ChatPaymentForm";
import OrderReceipt from "../components/OrderReceipt";
import { compressUploadImage } from "../utils/compressUploadImage";
import PrivateChatAttachment from "../components/PrivateChatAttachment";
import CustomerAccountModal from "../components/CustomerAccountModal";
import StorefrontInstructionsModal from "../components/StorefrontInstructionsModal";
import { useAuth } from "../context/authContextValue";
import {
  chatSessionStorageKey, chatCartFromSummary, checkoutBasketKey, checkoutBasketMatches, checkoutButtonOptions,
  checkoutCartIsSupplied, checkoutHistoryCard, checkoutMessageFields, checkoutQuoteControls, checkoutScope,
  checkoutSessionIsRestored, pendingChatPostIsCurrent, sameChatReply,
} from "../services/storefrontChat";
import { useChatSessionRecovery } from "../hooks/useChatSessionRecovery";
import { claimPublicChatSession } from "../services/publicService";
import { ref as dbRef, onValue, query, limitToLast } from "firebase/database";
import { rtdb } from "../firebase/firebase";

import "./StorefrontPage.css";

function sameChatImage(message, other) {
  // Private images sync by their asset ID, even if the local caption is empty.
  if (other.privateAttachment) return message.privateAttachment?.id === other.privateAttachment.id;
  return Boolean(other.imageUrl && message.imageUrl === other.imageUrl);
}

// Later seller messages can close the payment form for the same order.
function closedChatPaymentOrder(metadata) {
  if (metadata?.paymentRequestClosed ||
    (metadata?.action === "order-status-update" && ["cancelled", "returned"].includes(metadata.status))) {
    return metadata.orderId;
  }
}

// Speech recognition and synthesis need a BCP 47 tag; the chat API answers with
// a plain language code. The chat is the source of truth, so a reply in Sinhala
// switches the microphone and the spoken reply to Sinhala too.
// Older cached cards may still carry the previous availability field.
const isAvailable = (item) => item?.inStock ?? ((item?.availableStock ?? 0) > 0);
// A public variant price can disprove the base display, but its summary
// may be stale and is not a replacement quote.
function hasPublicOptionPriceDisagreement(product) {
  return isAvailable(product) && Number.isSafeInteger(product.sellingPriceMinor) &&
    (product.variants || []).some((variant) =>
      isAvailable(variant) && Number.isSafeInteger(variant.sellingPriceMinor) &&
      variant.sellingPriceMinor > 0 && variant.sellingPriceMinor !== product.sellingPriceMinor,
    );
}
const availabilityText = (item) => isAvailable(item) ? "In stock" : "Out of stock";
const MAX_CART_QUANTITY = 99;

const VOICE_LANGUAGES = ["en-LK", "si-LK", "ta-LK"];

const VOICE_LANGUAGE_LABELS = {
  "en-LK": "EN",
  "si-LK": "සිං",
  "ta-LK": "தமி",
};

const CHAT_LANGUAGE_TO_VOICE = {
  en: "en-LK",
  si: "si-LK",
  ta: "ta-LK",
};

const VOICE_TO_CHAT_LANGUAGE = {
  "en-LK": "en",
  "si-LK": "si",
  "ta-LK": "ta",
};

// The speech locale is already persisted, so it doubles as the remembered
// conversation language. Without this a returning Sinhala customer would see
// English labels again until their next message came back.
// Empty when the visitor has never chosen one. The backend needs to tell that
// apart from a deliberate "en" so a first-time visitor gets the trilingual
// greeting instead of an English one.
function savedChatLanguage() {
  return (
    VOICE_TO_CHAT_LANGUAGE[
      localStorage.getItem("vendly-storefront-voice-language")
    ] || ""
  );
}

function nextVoiceLanguage(current) {
  const index = VOICE_LANGUAGES.indexOf(current);
  return VOICE_LANGUAGES[(index + 1) % VOICE_LANGUAGES.length];
}

const EMPTY_CUSTOMER = {
  name: "",
  phoneNumber: "",
  secondaryPhoneNumber: "",
  email: "",
  deliveryNote: "",
  address: {
    line1: "",
    line2: "",
    city: "",
    district: "",
    postalCode: "",
  },
};

function money(minor = 0) {
  return `Rs ${Number(minor / 100).toLocaleString("en-LK", {
    minimumFractionDigits: 0,
    maximumFractionDigits: 2,
  })}`;
}

function publicMediaUrl(item) {
  if (typeof item === "string") return item;

  return item?.secureUrl || item?.secure_url || item?.url || item?.downloadUrl || "";
}

// Per-variant photos arrive as a plain `imageUrl` string, not as a media
// array - that is the shape the seller's product form writes.
function variantImageUrl(variant) {
  return publicMediaUrl(variant?.imageUrl) || publicMediaUrl(variant?.media?.[0]);
}

function productMediaUrls(product) {
  const media = [
    ...(product?.media || []),
    ...(product?.variants || []).flatMap((variant) =>
      variantImageUrl(variant) ? [variantImageUrl(variant)] : [],
    ),
  ];

  return [...new Set(media.map(publicMediaUrl).filter(Boolean))];
}

function getInitialView() {
  const view = window.location.hash.replace("#", "");
  return ["catalog", "chatbot", "reviews", "contact", "orders"].includes(view)
    ? view
    : "catalog";
}

function getInitialTheme() {
  return localStorage.getItem("vendly-storefront-theme") === "dark"
    ? "dark"
    : "light";
}

function saveMessagesToSession(sessionId, msgs) {
  try {
    if (!sessionId) return;
    const trimmed = (msgs || []).slice(-30);
    sessionStorage.setItem(`vendly-chat-messages:${sessionId}`, JSON.stringify(trimmed));
  } catch {
    // Gracefully ignore storage quota or private-mode errors
  }
}

function loadMessagesFromSession(sessionId) {
  try {
    if (!sessionId) return null;
    const raw = sessionStorage.getItem(`vendly-chat-messages:${sessionId}`);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function StorefrontPage({ linkType, onVerificationRequired }) {
  const { user, isAuthLoading } = useAuth();
  const { storeCode, productCode } = useParams();
  const storefrontQuery = new URLSearchParams(window.location.search);
  const linkedProductCode = storefrontQuery.get("product")?.trim() || "";
  const initialChatPrompt = storefrontQuery.get("prompt")?.trim()
    || (linkedProductCode ? "Tell me about this product" : "");
  const activeProductCode = linkType === "product" ? productCode : linkedProductCode;
  const [business, setBusiness] = useState(null);
  const [products, setProducts] = useState([]);
  const [session, setSession] = useState(null);
  // Persist renewed credentials under the same account/store key without clearing history.
  const sessionStorageKey = chatSessionStorageKey(storeCode, activeProductCode, user, business?.id);
  const browserCheckoutScope = checkoutScope(sessionStorageKey, session);
  const checkoutScopeRef = useRef(browserCheckoutScope);
  checkoutScopeRef.current = browserCheckoutScope;
  const chatRoute = JSON.stringify([sessionStorageKey, linkType, storeCode, activeProductCode]);
  const chatRouteRef = useRef(chatRoute);
  chatRouteRef.current = chatRoute;
  const checkoutRead = useRef(0);
  const pendingChatPost = useRef(null);
  const pendingChatHistory = useRef({ older: null, resume: null });

  function isCurrentChatHistory(kind, read) {
    return Boolean(read && pendingChatHistory.current[kind] === read
      && read.route === chatRouteRef.current && read.scopes.has(checkoutScopeRef.current));
  }

  function beginChatHistory(kind, sessionId) {
    if (checkoutScopeRef.current !== browserCheckoutScope || chatRouteRef.current !== chatRoute) return null;
    const previous = pendingChatHistory.current[kind];
    if (isCurrentChatHistory(kind, previous) && !previous.done
        && (kind === "older" || previous.sessionId === sessionId)) return null;
    const read = {
      route: chatRoute, sessionId, startingSessionId: session?.sessionId,
      scopes: new Set([browserCheckoutScope]), done: false,
    };
    pendingChatHistory.current[kind] = read;
    return read;
  }

  function retireChatHistory(kind) {
    if (!pendingChatHistory.current[kind]) return;
    pendingChatHistory.current[kind] = null;
    const setLoading = kind === "older" ? setIsLoadingOlderMessages : setIsResumingChat;
    setLoading((current) => pendingChatHistory.current[kind] ? current : false);
  }
  function isCurrentChatPost(post) {
    return pendingChatPostIsCurrent(post, pendingChatPost.current, chatRouteRef.current, checkoutScopeRef.current);
  }

  function beginChatPost() {
    const pending = pendingChatPost.current;
    if (isSending || checkoutScopeRef.current !== browserCheckoutScope || chatRouteRef.current !== chatRoute
        || (isCurrentChatPost(pending) && !pending.done)) return null;
    const post = {
      route: chatRoute, sessionId: session?.sessionId,
      scopes: new Set([browserCheckoutScope]), done: false,
    };
    pendingChatPost.current = post;
    setIsSending((current) => isCurrentChatPost(post) ? true : current);
    setErrorMessage((current) => isCurrentChatPost(post) ? "" : current);
    return post;
  }

  function acceptChatPostSession(post, active) {
    const scope = checkoutScope(sessionStorageKey, active);
    if (!scope || !isCurrentChatPost(post) || (post.sessionId && post.sessionId !== active.sessionId)) return false;
    post.sessionId = active.sessionId;
    post.scopes.add(scope);
    return true;
  }

  function canSendChatPost(post, active) {
    const scope = checkoutScope(sessionStorageKey, active);
    return Boolean(scope) && isCurrentChatPost(post) && post.scopes.has(scope);
  }

  function finishChatPost(post) {
    post.done = true;
    if (isCurrentChatPost(post)) setIsSending((current) => isCurrentChatPost(post) ? false : current);
  }
  const [checkoutAuthority, setCheckoutAuthority] = useState(null);
  const [checkoutRecoveryScope, setCheckoutRecoveryScope] = useState("");
  const liveCheckoutAuthority = checkoutAuthority?.scope === browserCheckoutScope ? checkoutAuthority : null;
  function acceptChatRenewal(renewed) {
    if (chatRouteRef.current !== chatRoute || session?.sessionId !== renewed.sessionId) return;
    const post = pendingChatPost.current;
    const renewedScope = checkoutScope(sessionStorageKey, renewed);
    // The recovery hook already verified this is the same authorized chat.
    if (isCurrentChatPost(post) && post.sessionId === renewed.sessionId) post.scopes.add(renewedScope);
    for (const kind of ["older", "resume"]) {
      const read = pendingChatHistory.current[kind];
      if (isCurrentChatHistory(kind, read) && (
        read.sessionId === renewed.sessionId
        || (kind === "resume" && !read.resumed && read.startingSessionId === renewed.sessionId)
      )) read.scopes.add(renewedScope);
    }
    localStorage.setItem(sessionStorageKey, JSON.stringify(renewed));
    setSession((current) => chatRouteRef.current === chatRoute && current?.sessionId === renewed.sessionId
      ? renewed : current);
  }
  const runChatRequest = useChatSessionRecovery(session, user, chatRoute, acceptChatRenewal);
  // Wait for server ownership metadata before attaching the private chat listener.
  const [realtimeChatKey, setRealtimeChatKey] = useState("");
  const [messages, setMessages] = useState([]);
  const [messageCursor, setMessageCursor] = useState(null);
  const [hasMoreMessages, setHasMoreMessages] = useState(false);
  const [isLoadingOlderMessages, setIsLoadingOlderMessages] = useState(false);
  const receivedSellerMessageIds = useRef(new Set());
  const messagesCacheRef = useRef(new Map());
  const [messageText, setMessageText] = useState("");
  const [isListening, setIsListening] = useState(false);
  const [speechEnabled, setSpeechEnabled] = useState(
    () => localStorage.getItem("vendly-storefront-spoken-replies") === "true",
  );
  const [voiceLanguage, setVoiceLanguage] = useState(
    () => localStorage.getItem("vendly-storefront-voice-language") || "en-LK",
  );
  // The language the backend decided this conversation is in. Chat replies are
  // translated by the model; these fixed labels come from a table.
  const [chatLanguage, setChatLanguage] = useState(() => savedChatLanguage() || "en");
  // Every sub-component declares its own; the top bar sits in this component
  // and had none, so the notification panel referenced an undefined `text` and
  // took the whole page down the moment it opened.
  const text = storefrontText(chatLanguage);
  const [cart, setCart] = useState([]);
  const browserCartRef = useRef(cart);
  browserCartRef.current = cart;
  // Untouched shared carts stay on the server until the customer edits them locally.
  const cartEditedRef = useRef(false);
  const cartEditVersion = useRef(0);
  function markBrowserCartEdited() {
    cartEditedRef.current = true;
    cartEditVersion.current += 1;
  }
  const [customer, setCustomer] = useState(EMPTY_CUSTOMER);
  const [activeView, setActiveView] = useState(getInitialView);
  const [theme, setTheme] = useState(getInitialTheme);
  const [searchText, setSearchText] = useState("");
  const [activeCategory, setActiveCategory] = useState("All");
  const [isMobileMenuOpen, setIsMobileMenuOpen] = useState(false);
  const [isCartOpen, setIsCartOpen] = useState(false);
  const [isCheckoutOpen, setIsCheckoutOpen] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const [isResumingChat, setIsResumingChat] = useState(false);
  const [isSending, setIsSending] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");
  const [confirmedOrder, setConfirmedOrder] = useState(null);
  const [copiedField, setCopiedField] = useState("");
  const [reviews, setReviews] = useState([]);
  const [catalogSort, setCatalogSort] = useState("featured");
  const [catalogFilters, setCatalogFilters] = useState({
    inStockOnly: false,
    brand: "",
    maxPrice: "",
  });
  const [isFilterOpen, setIsFilterOpen] = useState(false);
  const [isDraftOpen, setIsDraftOpen] = useState(false);
  const [paymentChoice, setPaymentChoice] = useState("cod");
  const [detailProduct, setDetailProduct] = useState(null);
  const [detailReviews, setDetailReviews] = useState([]);
  const [isLoadingDetailReviews, setIsLoadingDetailReviews] = useState(false);
  const [customerOrders, setCustomerOrders] = useState([]);
  const [notifications, setNotifications] = useState([]);
  const [isNotificationsOpen, setIsNotificationsOpen] = useState(false);
  const [readNotificationCount, setReadNotificationCount] = useState(0);
  const orderStatusRef = useRef(new Map());
  // The poller runs on its own timer, so it reads the view through a ref
  // rather than closing over a value that was current when it started.
  const viewRef = useRef("catalog");
  const [storefrontReviewDraft, setStorefrontReviewDraft] = useState({
    orderNumber: "",
    phoneNumber: "",
    productId: "",
    type: "product",
    rating: "5",
    reviewText: "",
  });
  const [storefrontReviewMessage, setStorefrontReviewMessage] = useState("");
  const [storefrontReviewFiles, setStorefrontReviewFiles] = useState([]);
  const [reviewForm, setReviewForm] = useState({
    orderNumber: "",
    phoneNumber: "",
    rating: "5",
    reviewText: "",
  });
  const [reviewMessage, setReviewMessage] = useState("");
  const [isAccountOpen, setIsAccountOpen] = useState(false);
  const [isInstructionsOpen, setIsInstructionsOpen] = useState(false);
  const messagesEndRef = useRef(null);
  const latestMessageRef = useRef(null);
  const paymentMessageRef = useRef(null);
  const scrollToPaymentRef = useRef(false);
  const recognitionRef = useRef(null);
  const voiceHoldTimerRef = useRef(null);
  const skipNextVoiceClickRef = useRef(false);
  const voiceStopRequestedRef = useRef(false);
  const initialChatPromptHandledRef = useRef("");
  const [isHoldingVoiceButton, setIsHoldingVoiceButton] = useState(false);
  const [voiceTranscript, setVoiceTranscript] = useState("");

  useEffect(() => {
    let requestIsCurrent = true;
    const catalogAbort = new AbortController();

    async function loadStorefront() {
      if (isAuthLoading) return;
      setIsLoading(true);
      setErrorMessage("");

      try {
        const catalogRequest =
          linkType === "product"
            ? getPublicProduct(productCode)
            : getPublicStore(storeCode, { signal: catalogAbort.signal });
        const reviewRequest =
          linkType === "product"
            ? getPublicProductReviews(productCode)
            : Promise.resolve({ reviews: [] });
        const [catalog, reviewResponse] = await Promise.all([
          catalogRequest,
          reviewRequest,
        ]);

        if (!requestIsCurrent) return;

        setBusiness(catalog.business);
        const customerOrderResponse = await getCustomerOrders(catalog.business.shortCode).catch(() => ({ orders: [] }));
        // Do not resolve or adopt a saved conversation after this account/link has changed.
        if (!requestIsCurrent) return;
        setCustomerOrders(customerOrderResponse.orders || []);
        setProducts(
          linkType === "product" ? [catalog.product] : catalog.products,
        );
        setReviews(reviewResponse.reviews);

        const linkedProduct = linkType === "product"
          ? catalog.product
          : (catalog.products || []).find((product) => product.shortCode === linkedProductCode);

        const sessionKey = chatSessionStorageKey(
          storeCode,
          activeProductCode,
          user,
          catalog.business.id,
        );
        let savedSession = JSON.parse(
          localStorage.getItem(sessionKey) || localStorage.getItem(chatSessionStorageKey(storeCode, activeProductCode, user)) || "null",
        );

        // Upgrade a legacy browser key through the server's transactional store-wide lookup.
        if (savedSession?.sessionId && user?.uid && !user.isAnonymous && !savedSession.sharedConversation) {
          savedSession = await createPublicChatSession({
            storeCode: catalog.business.shortCode, productCode: activeProductCode || undefined,
            language: savedChatLanguage(),
          });
          if (!requestIsCurrent) return;
          localStorage.setItem(sessionKey, JSON.stringify(savedSession));
        }
        cartEditedRef.current = false;
        // A restored conversation must not inherit another conversation's paging boundary.
        setMessageCursor(null);
        if (savedSession?.sharedConversation && savedSession.cartSummary) {
          setCart((current) => chatCartFromSummary(savedSession.cartSummary, current, catalog.products || [catalog.product]));
        }
        if (savedSession?.sessionId && savedSession?.sessionToken) {
          setSession(savedSession);
          const cached =
            messagesCacheRef.current.get(savedSession.sessionId) ||
            loadMessagesFromSession(savedSession.sessionId);
          if (cached && cached.length > 0) {
            setMessages(cached);
            messagesCacheRef.current.set(savedSession.sessionId, cached);
            cached.forEach((m) => {
              if (m.id && m.role === "seller") {
                receivedSellerMessageIds.current.add(m.id);
              }
            });
            setHasMoreMessages(true);
          } else {
            setMessages([{
              role: "assistant",
              text: `Welcome back to ${catalog.business.name}. Ask me about your order or say "another order" to shop again.`,
              action: "show-order-info",
            }]);
            setHasMoreMessages(true);
          }
        } else {
          setSession(null);
          setMessages([{
            role: "assistant",
            text: `Welcome to ${catalog.business.name}. How can I help you today?`,
            action: linkedProduct ? "show-product" : "prompt-product",
            product: linkedProduct || null,
            products: linkedProduct ? [linkedProduct] : [],
          }]);
        }
      } catch (error) {
        if (requestIsCurrent) setErrorMessage(error.message);
      } finally {
        if (requestIsCurrent) setIsLoading(false);
      }
    }

    loadStorefront();
    return () => {
      requestIsCurrent = false;
      catalogAbort.abort();
    };
  }, [activeProductCode, isAuthLoading, linkType, linkedProductCode, productCode, storeCode, user]);

  useEffect(() => {
    if (!isLoading && business && !errorMessage) {
      try {
        const isDismissed = localStorage.getItem("vendly_storefront_guide_dismissed");
        const hasShownSession = sessionStorage.getItem("vendly_storefront_guide_session");
        if (!isDismissed && !hasShownSession) {
          const timer = setTimeout(() => {
            setIsInstructionsOpen(true);
          }, 600);
          return () => clearTimeout(timer);
        }
      } catch {
        // ignore
      }
    }
  }, [isLoading, business, errorMessage]);

  useEffect(() => {
    if (user && !user.isAnonymous && user.email) {
      setCustomer((current) => ({
        ...current,
        email: current.email || user.email,
        name: current.name || user.displayName || "",
      }));
    }
  }, [user]);

  function retireChatPost() {
    const post = pendingChatPost.current;
    pendingChatPost.current = null;
    if (post && !post.done) setIsSending(false);
  }

  useEffect(() => {
    const post = pendingChatPost.current;
    if (post && !isCurrentChatPost(post)) retireChatPost();
    for (const kind of ["older", "resume"]) {
      const read = pendingChatHistory.current[kind];
      if (read && !isCurrentChatHistory(kind, read)) retireChatHistory(kind);
    }
  }, [chatRoute, browserCheckoutScope]);

  useEffect(() => () => {
    // In-flight completions must not speak or update after unmount.
    pendingChatPost.current = null;
    pendingChatHistory.current = { older: null, resume: null };
    checkoutRead.current += 1;
  }, []);

  async function refreshCheckoutQuote(snapshot, { report = false } = {}) {
    if (!snapshot?.sessionId || !snapshot.sessionToken || chatRouteRef.current !== chatRoute) return;
    const initialScope = checkoutScope(sessionStorageKey, snapshot);
    try {
      // Account/store changes can render briefly with the previous session.
      // Do not use a token restored from another storage context.
      const saved = JSON.parse(localStorage.getItem(sessionStorageKey) || "null");
      if (initialScope !== checkoutScopeRef.current
          || !checkoutSessionIsRestored(sessionStorageKey, snapshot, saved)) return;
    } catch {
      return;
    }
    const operation = ++checkoutRead.current;
    try {
      const { active, history } = await runChatRequest(snapshot, async (usable) => ({
        active: usable,
        history: await getPublicChatMessages(usable.sessionId, usable.sessionToken, { limit: 25, checkout: true }),
      }));
      const scope = checkoutScope(sessionStorageKey, active);
      const isCurrentRead = () => checkoutRead.current === operation
        && checkoutScopeRef.current === scope && chatRouteRef.current === chatRoute;
      if (!isCurrentRead()) return;
      const status = history.checkout;
      const revision = status?.quoteRevision || null;
      const basket = status?.basket || null;
      setCheckoutAuthority((prior) => isCurrentRead() ? { scope, revision, basket } : prior);
      if (status?.state) {
        setSession((current) => isCurrentRead() && checkoutScope(sessionStorageKey, current) === scope
          ? { ...current, state: status.state } : current);
      }
      const matchingCard = checkoutHistoryCard(history);
      const cachedCard = (messagesCacheRef.current.get(active.sessionId) || []).findLast((message) =>
        revision && message.role === "assistant" && message.action === "confirm-order"
          && message.checkoutQuoteRevision === revision);
      if (matchingCard || cachedCard) {
        const shownItems = matchingCard?.cartSummary || cachedCard?.cartSummary;
        if (!cartEditedRef.current && Array.isArray(shownItems)) {
          setCart((previous) => isCurrentRead() && !cartEditedRef.current
            ? chatCartFromSummary(shownItems, previous, products) : previous);
        }
        setMessages((previous) => {
          if (!isCurrentRead()) return previous;
          const matched = previous.findLastIndex((message) => revision && message.checkoutQuoteRevision === revision);
          const card = { ...matchingCard, ...cachedCard, checkoutQuoteRejected: false };
          const next = matched >= 0
            ? previous.map((message, index) => index === matched
              ? { ...card, ...message, checkoutQuoteRejected: false } : message)
            : [...previous, card];
          messagesCacheRef.current.set(active.sessionId, next);
          saveMessagesToSession(active.sessionId, next);
          return next;
        });
      }
      if (history.hasMore) setHasMoreMessages((value) => isCurrentRead() ? true : value);
      if (report) {
        setCheckoutRecoveryScope((prior) => isCurrentRead() ? (matchingCard || cachedCard ? "" : scope) : prior);
        const editsDiffer = revision && cartEditedRef.current && !checkoutBasketMatches(browserCartRef.current, basket);
        let message = "There’s no current checkout quote to confirm. This refresh didn’t place an order.";
        if (editsDiffer) {
          message = "Your edits are still here. They don’t match the saved quote, and this refresh didn’t place an order.";
        } else if (matchingCard || cachedCard) {
          message = "Latest checkout quote loaded. Review it before confirming. This refresh didn’t place an order.";
        } else if (status?.state === "completed") {
          message = "This checkout is already complete. This refresh didn’t place another order.";
        } else if (revision) {
          message = "The current quote is not in the latest messages. Load older history to review it.";
        }
        setErrorMessage((prior) => isCurrentRead() ? message : prior);
      }
    } catch {
      if (report && checkoutRead.current === operation && checkoutScopeRef.current === initialScope
          && chatRouteRef.current === chatRoute) {
        setCheckoutRecoveryScope(initialScope);
        setErrorMessage("I couldn’t load the latest quote. Try loading it again to check before placing an order.");
      }
    }
  }

  useEffect(() => {
    if (browserCheckoutScope) void refreshCheckoutQuote(session);
  }, [browserCheckoutScope]);

  async function loadOlderChatMessages() {
    if (!session?.sessionId || !session?.sessionToken || isLoadingOlderMessages) return;
    const resume = pendingChatHistory.current.resume;
    if (isCurrentChatHistory("resume", resume) && !resume.done) return;
    const read = beginChatHistory("older", session.sessionId);
    if (!read) return;
    const isCurrent = () => isCurrentChatHistory("older", read);
    setIsLoadingOlderMessages((current) => isCurrent() ? true : current);
    try {
      const earliestId = messages.find((m) => m.id)?.id;
      const result = await runChatRequest(session, (active) => (
        isCurrent() && read.scopes.has(checkoutScope(sessionStorageKey, active))
          ? getPublicChatMessages(active.sessionId, active.sessionToken, {
            // Prefer the server boundary over the first timestamp-sorted message on screen.
            before: messageCursor || earliestId || undefined,
            limit: 10,
          }) : null
      ));
      if (!result || !isCurrent()) return;
      const olderMessages = (result.messages || []).map((message) => ({
        id: message.id,
        role: message.role,
        text: message.message,
        action: message.metadata?.action,
        ...checkoutMessageFields(message.metadata),
        cartSummary: message.metadata?.cartSummary,
        imageUrl: message.metadata?.imageUrl,
        privateAttachment: message.metadata?.privateAttachment,
        paymentRequest: message.metadata?.paymentRequest,
        closedPaymentOrderId: closedChatPaymentOrder(message.metadata),
      }));
      setMessages((current) => {
        if (!isCurrent()) return current;
        olderMessages.forEach((m) => {
          if (m.id && m.role === "seller") receivedSellerMessageIds.current.add(m.id);
        });
        const existingIds = new Set(current.map((m) => m.id).filter(Boolean));
        const newOlder = olderMessages.filter((m) => !existingIds.has(m.id));
        const updated = [...newOlder, ...current];
        messagesCacheRef.current.set(read.sessionId, updated);
        saveMessagesToSession(read.sessionId, updated);
        return updated;
      });
      setMessageCursor((current) => isCurrent() ? result.nextCursor || null : current);
      setHasMoreMessages((current) => isCurrent() ? Boolean(result.hasMore) : current);
    } catch (error) {
      setErrorMessage((current) => isCurrent() ? error.message : current);
    } finally {
      read.done = true;
      if (isCurrent()) setIsLoadingOlderMessages((current) => isCurrent() ? false : current);
    }
  }

  useEffect(() => {
    // Legacy guest chats need a verified claim before their RTDB subscription can read.
    let isCurrent = true;
    setRealtimeChatKey("");
    if (!user || !session?.sessionId || !session?.sessionToken) return;
    const userEmail = (!user.isAnonymous && user.email) ? user.email : "";
    runChatRequest(session, (active) => claimPublicChatSession(active.sessionId, active.sessionToken, { email: userEmail }))
      .then(() => {
        if (isCurrent) setRealtimeChatKey(`${user.uid}:${session.sessionId}`);
      })
      .catch((error) => {
        if (isCurrent) setErrorMessage(error.message);
      });
    return () => { isCurrent = false; };
  }, [session?.sessionId, session?.sessionToken, user]);


  // Orders are loaded once at startup, so a status the seller changes minutes
  // later never reaches the customer. Polled separately from seller replies:
  // a status moves at human speed, and asking every five seconds would be a
  // request per customer per five seconds for information that rarely changes.
  useEffect(() => {
    if (!business?.shortCode) return undefined;

    let isCurrent = true;
    let unsubscribeRtdb = null;

    async function loadCustomerOrders() {
      if (!user) return;
      try {
        const response = await getCustomerOrders(business.shortCode);
        if (!isCurrent) return;

        const orders = response.orders || [];
        orders.forEach((order) =>
          orderStatusRef.current.set(order.id, order.fulfilmentStatus),
        );
        setCustomerOrders(orders);
      } catch {
        // Silent: initial order load failure must not break the storefront
      }
    }

    loadCustomerOrders();

    try {
      const customerKey = user?.uid || session?.sessionId;
      if (customerKey) {
        const orderUpdatesRef = dbRef(
          rtdb,
          `customerOrderUpdates/${business.shortCode}/${customerKey}`,
        );
        unsubscribeRtdb = onValue(orderUpdatesRef, (snapshot) => {
          if (!isCurrent || !snapshot.exists()) return;
          const val = snapshot.val();
          if (!val) return;

          const updates = val.orderId ? [val] : Object.values(val);
          updates.forEach((update) => {
            if (!update?.orderId) return;

            const previous = orderStatusRef.current.get(update.orderId);
            if (previous && previous !== update.fulfilmentStatus) {
              setNotifications((current) => [
                {
                  id: `${update.orderId}-${update.fulfilmentStatus}-${Date.now()}`,
                  kind: "order",
                  title: update.orderNumber || "Your order",
                  body: `Status: ${String(update.fulfilmentStatus || "").replace(/-/g, " ")}`,
                },
                ...current,
              ].slice(0, 20));
            }

            orderStatusRef.current.set(update.orderId, update.fulfilmentStatus);

            setCustomerOrders((current) =>
              current.map((o) =>
                o.id === update.orderId
                  ? { ...o, fulfilmentStatus: update.fulfilmentStatus, note: update.note || o.note }
                  : o,
              ),
            );
          });
        }, (err) => {
          console.error("RTDB order subscription error:", err);
        });
      }
    } catch (err) {
      console.warn("RTDB order subscription could not be established:", err);
    }

    return () => {
      isCurrent = false;
      if (typeof unsubscribeRtdb === "function") {
        unsubscribeRtdb();
      }
    };
  }, [business?.shortCode, user?.uid, session?.sessionId]);

  // Real-time listener on RTDB for incoming seller, customer, and AI messages
  useEffect(() => {
    if (!session?.sessionId || realtimeChatKey !== `${user?.uid}:${session.sessionId}`) return undefined;

    let isCurrent = true;
    let unsubscribe = null;

    try {
      const chatQuery = query(
        dbRef(rtdb, `chatMessages/${session.sessionId}`),
        limitToLast(30),
      );

      unsubscribe = onValue(
        chatQuery,
        (snapshot) => {
          if (!isCurrent) return;
          const val = snapshot.val();
          if (!val) return;

          const rtdbMessages = Object.entries(val).map(([id, item]) => {
            const meta = item.metadata || {};
            return {
              id,
              role: item.role,
              text: item.message || item.text || "",
              action: meta.action || item.action,
              ...checkoutMessageFields(meta),
              imageUrl: meta.imageUrl || item.imageUrl,
              privateAttachment: meta.privateAttachment,
              paymentRequest: meta.paymentRequest,
              closedPaymentOrderId: closedChatPaymentOrder(meta),
              suggestions: (meta.suggestions && meta.suggestions.length > 0) ? meta.suggestions : (item.suggestions || []),
              product: meta.product || item.product,
              products: (meta.products && meta.products.length > 0) ? meta.products : (item.products || []),
              categories: (meta.categories && meta.categories.length > 0) ? meta.categories : (item.categories || []),
              reviews: (meta.reviews && meta.reviews.length > 0) ? meta.reviews : (item.reviews || []),
              reviewSummary: meta.reviewSummary || item.reviewSummary,
              sellerRating: meta.sellerRating || item.sellerRating,
              cartSummary: meta.cartSummary || item.cartSummary,
              customerDraft: meta.customerDraft || item.customerDraft,
              createdAt: item.createdAt,
            };
          });

          rtdbMessages.sort(
            (a, b) => new Date(a.createdAt || 0) - new Date(b.createdAt || 0),
          );

          setMessages((current) => {
            const prev = current || [];
            const rtdbIds = new Set(rtdbMessages.map((m) => m.id));

            // Check if there are newly arrived seller messages that need notification
            rtdbMessages.forEach((m) => {
              if (m.role === "seller" && m.id && !receivedSellerMessageIds.current.has(m.id)) {
                receivedSellerMessageIds.current.add(m.id);
                // Push a notification to the customer if they are browsing another view
                setNotifications((notifs) => [
                  {
                    id: `seller-msg-${m.id}-${Date.now()}`,
                    kind: "chat",
                    title: business?.name ? `${business.name} (Seller)` : "New message from seller",
                    body: m.text,
                  },
                  ...notifs,
                ].slice(0, 20));
              }
            });

            // If an incoming RTDB message matches an existing message in prev (by ID or by text+role without ID),
            // preserve any rich UI properties (action, suggestions, product, products, reviews, etc.) attached locally
            const enrichedRtdbMessages = rtdbMessages.map((rtdbMsg) => {
              const matchedPrev = prev.find(
                (p) => p.id === rtdbMsg.id || (!p.id && p.role === rtdbMsg.role && (
                  rtdbMsg.privateAttachment ? sameChatImage(p, rtdbMsg) : sameChatReply(p, rtdbMsg)
                ))
              );
              if (matchedPrev) {
                return {
                  ...rtdbMsg,
                  ...matchedPrev,
                  id: rtdbMsg.id,
                  role: rtdbMsg.role || matchedPrev.role,
                  text: rtdbMsg.text || matchedPrev.text,
                  action: matchedPrev.action || rtdbMsg.action,
                  privateAttachment: rtdbMsg.privateAttachment || matchedPrev.privateAttachment,
                  paymentRequest: rtdbMsg.paymentRequest || matchedPrev.paymentRequest,
                  closedPaymentOrderId: rtdbMsg.closedPaymentOrderId || matchedPrev.closedPaymentOrderId,
                  product: matchedPrev.product || rtdbMsg.product,
                  products: (matchedPrev.products && matchedPrev.products.length > 0) ? matchedPrev.products : rtdbMsg.products,
                  categories: (matchedPrev.categories && matchedPrev.categories.length > 0) ? matchedPrev.categories : rtdbMsg.categories,
                  reviews: (matchedPrev.reviews && matchedPrev.reviews.length > 0) ? matchedPrev.reviews : rtdbMsg.reviews,
                  suggestions: (matchedPrev.suggestions && matchedPrev.suggestions.length > 0) ? matchedPrev.suggestions : rtdbMsg.suggestions,
                  reviewSummary: matchedPrev.reviewSummary || rtdbMsg.reviewSummary,
                  sellerRating: matchedPrev.sellerRating || rtdbMsg.sellerRating,
                  cartSummary: matchedPrev.cartSummary || rtdbMsg.cartSummary,
                  customerDraft: matchedPrev.customerDraft || rtdbMsg.customerDraft,
                  createdAt: rtdbMsg.createdAt || matchedPrev.createdAt,
                };
              }
              return rtdbMsg;
            });

            // Keep any older paginated messages that came before the last 30
            const olderLoaded = prev.filter((m) => m.id && !rtdbIds.has(m.id));

            // Keep only un-synced local messages (e.g. initial greeting or pending optimistic customer msg) that have no text match in RTDB
            const unsyncedLocal = prev.filter(
              (m) => !m.id && !enrichedRtdbMessages.some((r) => r.role === m.role && (
                m.privateAttachment ? sameChatImage(r, m) : sameChatReply(r, m)
              ))
            );

            const combined = [...olderLoaded, ...enrichedRtdbMessages, ...unsyncedLocal];
            combined.sort(
              (a, b) => new Date(a.createdAt || 0) - new Date(b.createdAt || 0),
            );

            // Avoid re-rendering if identical
            if (
              prev.length === combined.length &&
              prev.every((p, i) => {
                const next = combined[i];
                return (p.id || "") === (next?.id || "") && p.text === next?.text && p.role === next?.role
                  && p.checkoutQuoteRevision === next?.checkoutQuoteRevision
                  && p.checkoutQuoteInvalidated === next?.checkoutQuoteInvalidated
                  && p.invalidatedCheckoutQuoteRevision === next?.invalidatedCheckoutQuoteRevision
                  && p.checkoutQuoteRejected === next?.checkoutQuoteRejected && p.state === next?.state;
              })
            ) {
              return current;
            }

            messagesCacheRef.current.set(session.sessionId, combined);
            saveMessagesToSession(session.sessionId, combined);
            return combined;
          });
        },
        (error) => {
          console.warn("RTDB chatMessages listener error:", error);
        },
      );
    } catch (error) {
      console.warn("Failed to subscribe to RTDB chatMessages:", error);
    }

    return () => {
      isCurrent = false;
      if (typeof unsubscribe === "function") {
        unsubscribe();
      }
    };
  }, [session?.sessionId, business?.name, user?.uid, realtimeChatKey]);

  useEffect(() => {
    localStorage.setItem("vendly-storefront-theme", theme);
  }, [theme]);

  useEffect(() => {
    const { orderId, sessionId, sessionToken, state } = session || {};
    if (!sessionId || !state) return;

    // A first guest checkout has no orderId yet. Keep its state, but never
    // promote a persisted card to live authority before the server read.
    try {
      const saved = JSON.parse(localStorage.getItem(sessionStorageKey) || "null");
      if (saved?.sessionId === sessionId && saved.sessionToken === sessionToken) {
        localStorage.setItem(sessionStorageKey, JSON.stringify({ ...saved, state, orderId }));
      }
    } catch {
      // The current chat continues if browser storage is unavailable.
    }
  }, [session, sessionStorageKey]);

  useEffect(() => {
    localStorage.setItem(
      "vendly-storefront-spoken-replies",
      String(speechEnabled),
    );
  }, [speechEnabled]);

  useEffect(() => {
    localStorage.setItem("vendly-storefront-voice-language", voiceLanguage);
  }, [voiceLanguage]);

  useEffect(() => () => {
    window.clearTimeout(voiceHoldTimerRef.current);
    recognitionRef.current?.abort();
    window.speechSynthesis?.cancel();
  }, []);

  useEffect(() => () => {
    recognitionRef.current?.abort();
    window.speechSynthesis?.cancel();
  }, []);

  useEffect(() => {
    const newest = messages[messages.length - 1];
    const latest = latestMessageRef.current;
    const list = latest?.parentElement;

    if (!list) return;

    // Scroll THIS list, never `scrollIntoView`. That walks every scrollable
    // ancestor, so it also scrolled the page and dragged the whole chat panel
    // up under the sticky top bar. Setting scrollTop moves one element.
    const scrollList = (top) =>
      list.scrollTo({ top: Math.max(0, top), behavior: "smooth" });

    if (scrollToPaymentRef.current && paymentMessageRef.current) {
      scrollToPaymentRef.current = false;
      scrollList(list.scrollTop + paymentMessageRef.current.getBoundingClientRect().top -
        list.getBoundingClientRect().top - 12);
      return;
    }

    // A reply carrying a product card, a comparison table or a cart runs
    // taller than the window. Stopping at its bottom left the customer at the
    // end of an answer they had not read; its top lets them read downwards.
    // Only when it will not fit - pinning a one-line answer to the top strands
    // it above a screen of blank space.
    const replyOverflows = latest.offsetHeight > list.clientHeight * 0.7;

    if (newest?.role === "assistant" && !isSending && replyOverflows) {
      scrollList(latest.offsetTop - list.offsetTop - 12);
      return;
    }

    // Their own message, or the typing indicator: the newest thing is short
    // and at the bottom, so that is where to be.
    scrollList(list.scrollHeight);
  }, [messages, isSending, activeView, confirmedOrder]);

  useEffect(() => {
    function closeOnEscape(event) {
      if (event.key === "Escape") {
        setIsCheckoutOpen(false);
        setIsCartOpen(false);
        setIsMobileMenuOpen(false);
      }
    }

    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, []);

  const categories = useMemo(
    () => [
      "All",
      ...new Set(
        products.map((product) => product.categoryName).filter(Boolean),
      ),
    ],
    [products],
  );

  const visibleProducts = useMemo(() => {
    const query = searchText.trim().toLowerCase();
    const maxPriceMinor = Number(catalogFilters.maxPrice) * 100;

    const matching = products.filter((product) => {
      const matchesCategory =
        activeCategory === "All" || product.categoryName === activeCategory;
      const matchesSearch =
        !query ||
        [product.name, product.brand, product.categoryName, product.description]
          .join(" ")
          .toLowerCase()
          .includes(query);
      const matchesStock =
        !catalogFilters.inStockOnly || isAvailable(product);
      const matchesBrand =
        !catalogFilters.brand || product.brand === catalogFilters.brand;
      // An empty box means "no limit", not "nothing under zero".
      const matchesPrice =
        !maxPriceMinor || product.sellingPriceMinor <= maxPriceMinor;

      return (
        matchesCategory &&
        matchesSearch &&
        matchesStock &&
        matchesBrand &&
        matchesPrice
      );
    });

    const byPrice = (first, second) =>
      first.sellingPriceMinor - second.sellingPriceMinor;

    // Sorted copies only. Sorting `matching` in place would reorder the array
    // the filter just produced and, through it, the memo's own result.
    if (catalogSort === "price-asc") return [...matching].sort(byPrice);
    if (catalogSort === "price-desc") return [...matching].sort((a, b) => byPrice(b, a));
    if (catalogSort === "name")
      return [...matching].sort((first, second) =>
        first.name.localeCompare(second.name),
      );
    if (catalogSort === "stock")
      return [...matching].sort(
        (first, second) => Number(isAvailable(second)) - Number(isAvailable(first)),
      );

    return matching;
  }, [activeCategory, catalogFilters, catalogSort, products, searchText]);

  const catalogBrands = useMemo(
    () =>
      [...new Set(products.map((product) => product.brand).filter(Boolean))]
        .sort(),
    [products],
  );

  useEffect(() => {
    viewRef.current = activeView;
  }, [activeView]);

  const unreadNotifications = Math.max(
    0,
    notifications.length - readNotificationCount,
  );

  const cartQuantity = useMemo(
    () => cart.reduce((total, item) => total + item.quantity, 0),
    [cart],
  );

  const cartSubtotal = useMemo(
    () =>
      cart.reduce(
        (total, item) => total + item.sellingPriceMinor * item.quantity,
        0,
      ),
    [cart],
  );

  function changeView(view) {
    setActiveView(view);
    setIsMobileMenuOpen(false);
    window.history.replaceState(
      null,
      "",
      `${window.location.pathname}#${view}`,
    );
  }

  function addToCart(product, variant) {
    if (!isAvailable(variant)) return;

    markBrowserCartEdited();
    setCart((current) => {
      const existing = current.find((item) => item.variantId === variant.id);

      if (existing) {
        if (existing.quantity >= MAX_CART_QUANTITY) return current;
        return current.map((item) =>
          item.variantId === variant.id
            ? { ...item, quantity: item.quantity + 1 }
            : item,
        );
      }

      return [
        ...current,
        {
          variantId: variant.id,
          productName: product.name,
          size: variant.size,
          sku: variant.sku,
          imageUrl:
            variantImageUrl(variant) || publicMediaUrl(product.media?.[0]),
          sellingPriceMinor:
            variant.sellingPriceMinor ?? product.sellingPriceMinor,
          quantity: 1,
        },
      ];
    });
  }

  function updateCartQuantity(variantId, amount) {
    markBrowserCartEdited();
    setCart((current) =>
      current
        .map((item) => {
          if (item.variantId !== variantId) return item;
          const quantity = Math.min(
            MAX_CART_QUANTITY,
            Math.max(0, item.quantity + amount),
          );
          return { ...item, quantity };
        })
        .filter((item) => item.quantity > 0),
    );
  }

  async function ensureChatSession(accept = () => true) {
    if (session?.sessionId && session?.sessionToken) return accept(session) ? session : null;
    const newSession = await createPublicChatSession({
      storeCode: linkType === "store" ? storeCode : undefined,
      productCode: activeProductCode || undefined,
      language: savedChatLanguage(),
    });
    if (!accept(newSession)) return null;
    setSession((current) => accept(newSession) ? newSession : current);
    if (newSession.sharedConversation && newSession.cartSummary && !cartEditedRef.current) {
      setCart((current) => accept(newSession) && !cartEditedRef.current
        ? chatCartFromSummary(newSession.cartSummary, current, products) : current);
    }
    const sessionKey = chatSessionStorageKey(storeCode, activeProductCode, user, business?.id);
    localStorage.setItem(sessionKey, JSON.stringify(newSession));
    return newSession;
  }

  // Reuse the private chat attachment upload for the bank transfer form.
  async function sendChatImage(file, payment) {
    if (!file) return false;
    const post = beginChatPost();
    if (!post) return false;
    try {
      const activeSession = await ensureChatSession((active) => acceptChatPostSession(post, active));
      if (!canSendChatPost(post, activeSession)) return false;
      const { url } = await compressUploadImage(file);
      if (!canSendChatPost(post, activeSession)) return false;
      const response = await runChatRequest(activeSession, (active) => canSendChatPost(post, active)
        ? sendPublicChatImage(active.sessionId, active.sessionToken, url, "", payment) : null);
      if (!response || !isCurrentChatPost(post)) return false;
      setMessages((current) => {
        if (!isCurrentChatPost(post)) return current;
        const list = current || [];
        const customerImg = {
          role: "customer", text: response.caption || "",
          imageUrl: response.imageUrl, privateAttachment: response.privateAttachment,
        };
        const assistantMsg = { role: "assistant", text: response.message, products: response.products };

        let updated = [...list];
        if (!response.photoSearch && !updated.some((m) => m.role === "customer" && sameChatImage(m, customerImg))) {
          updated.push(customerImg);
        }
        if (response.message && !updated.some((m) => m.role === "assistant" && m.text === response.message)) {
          updated.push(assistantMsg);
        }

        if (post.sessionId) {
          messagesCacheRef.current.set(post.sessionId, updated);
          saveMessagesToSession(post.sessionId, updated);
        }
        return updated;
      });
      return true;
    } catch (error) {
      setErrorMessage((current) => isCurrentChatPost(post) ? error.message : current);
      return false;
    } finally {
      finishChatPost(post);
    }
  }

  function restoreCheckoutBasket(card) {
    if (checkoutScopeRef.current !== browserCheckoutScope || chatRouteRef.current !== chatRoute) return;
    const { quote, canRestore } = checkoutQuoteControls(
      messages, session?.state, liveCheckoutAuthority?.revision, liveCheckoutAuthority?.basket,
      browserCartRef.current, cartEditedRef.current,
    );
    if (!canRestore || card !== quote) return;
    // The buyer explicitly chose to replace local edits, not to submit.
    markBrowserCartEdited();
    setCart((current) => checkoutScopeRef.current === browserCheckoutScope && chatRouteRef.current === chatRoute
      ? chatCartFromSummary(card.cartSummary, current, products) : current);
    setErrorMessage("");
  }

  async function requestChatMessage(cleanMessage, overviewProductId, options = {}) {
    if (!cleanMessage || isSending || checkoutScopeRef.current !== browserCheckoutScope
        || chatRouteRef.current !== chatRoute) return;
    if (options.checkoutQuoteRevision && (
      checkoutScopeRef.current !== browserCheckoutScope
      || liveCheckoutAuthority?.revision !== options.checkoutQuoteRevision
      || (cartEditedRef.current && !checkoutBasketMatches(browserCartRef.current, liveCheckoutAuthority.basket))
    )) return;
    const post = {
      route: chatRoute, sessionId: session?.sessionId,
      scopes: new Set([browserCheckoutScope]), done: false,
    };
    pendingChatPost.current = post;
    ++checkoutRead.current;
    let usedSession = null;
    let sentCartVersion = cartEditVersion.current;
    function acceptSession(active) {
      if (!isCurrentChatPost(post) || (post.sessionId && post.sessionId !== active.sessionId)) return false;
      post.sessionId = active.sessionId;
      post.scopes.add(checkoutScope(sessionStorageKey, active));
      return true;
    }

    setMessages((current) => {
      if (!isCurrentChatPost(post)) return current;
      const updated = [
        ...current,
        { role: "customer", text: cleanMessage },
      ];
      if (session?.sessionId) {
        messagesCacheRef.current.set(session.sessionId, updated);
        saveMessagesToSession(session.sessionId, updated);
      }
      return updated;
    });
    setMessageText((current) => isCurrentChatPost(post) ? "" : current);
    setIsSending((current) => isCurrentChatPost(post) ? true : current);
    setErrorMessage((current) => isCurrentChatPost(post) ? "" : current);

    try {
      const activeSession = await ensureChatSession(acceptSession);
      if (!activeSession || !isCurrentChatPost(post)) return;
      usedSession = activeSession;
      const userEmail = (!user?.isAnonymous && user?.email) ? user.email : "";
      const currentEmail = customer.email || userEmail || "";
      const response = await runChatRequest(activeSession, (active) => {
        if (!isCurrentChatPost(post) || !post.scopes.has(checkoutScope(sessionStorageKey, active))) return null;
        usedSession = active;
        const pendingCart = browserCartRef.current;
        if (options.checkoutQuoteRevision && cartEditedRef.current
          && !checkoutBasketMatches(pendingCart, liveCheckoutAuthority?.basket)) return null;
        sentCartVersion = cartEditVersion.current;
        const sendCart = checkoutCartIsSupplied(
          Boolean(options.checkoutQuoteRevision), active.sharedConversation, cartEditedRef.current,
        );
        return sendPublicChatMessage(active.sessionId, active.sessionToken, cleanMessage, {
          overviewProductId,
          ...(options.checkoutQuoteRevision ? { checkoutQuoteRevision: options.checkoutQuoteRevision } : {}),
          ...(sendCart ? { cart: pendingCart.map((item) => ({ variantId: item.variantId, quantity: item.quantity })) } : {}),
          productCode: activeProductCode || undefined,
          customerEmail: currentEmail,
          customer: { ...customer, email: currentEmail },
        });
      });

      const responseScope = checkoutScope(sessionStorageKey, usedSession);
      if (!response || !isCurrentChatPost(post) || !post.scopes.has(responseScope)) return;
      ++checkoutRead.current;
      if (response.checkoutQuoteRevision) {
        setCheckoutAuthority((prior) => isCurrentChatPost(post) ? {
          scope: responseScope, revision: response.checkoutQuoteRevision,
          basket: checkoutBasketKey(response.cart || response.cartSummary),
        } : prior);
      } else if (response.checkoutQuoteInvalidated || response.state !== "awaiting-confirmation") {
        setCheckoutAuthority((prior) => isCurrentChatPost(post) ? { scope: responseScope, revision: null } : prior);
      }
      setCheckoutRecoveryScope((prior) => isCurrentChatPost(post) ? "" : prior);

      if (response.customerDraft) {
        setCustomer((current) => isCurrentChatPost(post) ? ({
          ...current,
          ...response.customerDraft,
          address: {
            ...current.address,
            ...response.customerDraft.address,
          },
        }) : current);
      }

      const canApplyCart = () => isCurrentChatPost(post) && cartEditVersion.current === sentCartVersion;
      if (response.order) {
        setConfirmedOrder((current) => isCurrentChatPost(post) ? response.order : current);
        setCart((current) => canApplyCart() ? [] : current);
      } else if (response.cartSummary) {
        // Adopt the server's basket only if the buyer hasn't edited it since sending.
        setCart((current) => canApplyCart()
          ? chatCartFromSummary(response.cartSummary, current, products) : current);
      }

      setSession((current) => (
        isCurrentChatPost(post) && current?.sessionId === post.sessionId
          && post.scopes.has(checkoutScope(sessionStorageKey, current))
          ? { ...current, state: response.state, orderId: response.order?.id || current.orderId } : current
      ));
      // The backend decided which language this conversation is in, including
      // for romanised Sinhala the browser cannot detect. Follow it.
      if (CHAT_LANGUAGE_TO_VOICE[response.language]) {
        setChatLanguage((current) => isCurrentChatPost(post) ? response.language : current);
        setVoiceLanguage((current) => isCurrentChatPost(post) ? CHAT_LANGUAGE_TO_VOICE[response.language] : current);
      }
      if (response.message) {
        setMessages((current) => {
          if (!isCurrentChatPost(post)) return current;
          const list = current || [];
          const assistantMsg = {
            role: "assistant",
            text: response.message,
            action: response.action,
            ...checkoutMessageFields(response),
            createdAt: new Date().toISOString(),
            suggestions: response.suggestions,
            product: response.product,
            products: response.products,
            reviews: response.reviews,
            categories: response.categories,
            reviewSummary: response.reviewSummary,
            sellerRating: response.sellerRating,
            cartSummary: response.cartSummary,
            customerDraft: response.customerDraft,
          };

          // If RTDB listener already pushed this assistant reply, enrich it rather than duplicating
          let foundIndex = -1;
          for (let i = list.length - 1; i >= 0; i--) {
            if (list[i].role === "assistant" && sameChatReply(list[i], assistantMsg)) {
              foundIndex = i;
              break;
            }
          }

          let updated;
          if (foundIndex >= 0) {
            updated = list.map((m, idx) => (idx === foundIndex
              ? { ...m, ...assistantMsg, createdAt: m.createdAt || assistantMsg.createdAt } : m));
          } else {
            updated = [...list, assistantMsg];
          }

          if (post.sessionId) {
            messagesCacheRef.current.set(post.sessionId, updated);
            saveMessagesToSession(post.sessionId, updated);
          }
          return updated;
        });
        speakAssistantReply(response.message);
      }
    } catch (error) {
      if (!isCurrentChatPost(post)) return;
      if (error.code === "checkout_quote_stale" && options.checkoutQuoteRevision) {
        const scope = checkoutScope(sessionStorageKey, usedSession);
        if (!scope || !post.scopes.has(scope)) return;
        setCheckoutAuthority((prior) => isCurrentChatPost(post) ? { scope, revision: null } : prior);
        setMessages((previous) => isCurrentChatPost(post) ? previous.map((message) => (
          message.checkoutQuoteRevision === options.checkoutQuoteRevision
            ? { ...message, checkoutQuoteRejected: true } : message
        )) : previous);
        setErrorMessage((prior) => isCurrentChatPost(post) ? error.message : prior);
        setCheckoutRecoveryScope((prior) => isCurrentChatPost(post) ? scope : prior);
        await refreshCheckoutQuote(usedSession, { report: true });
      } else {
        setErrorMessage((prior) => isCurrentChatPost(post) ? error.message : prior);
      }
    } finally {
      post.done = true;
      if (isCurrentChatPost(post)) setIsSending((current) => isCurrentChatPost(post) ? false : current);
    }
  }

  // Product share links include a prompt and the chatbot hash. Once the
  // product/store data is ready, send that prompt through the normal chat
  // flow so the backend has the product context and the reply is persisted.
  useEffect(() => {
    if (isLoading || isResumingChat || !business || !initialChatPrompt) return;

    const promptKey = `${linkType}:${storeCode || productCode}:${activeProductCode}:${initialChatPrompt}`;
    if (initialChatPromptHandledRef.current === promptKey) return;
    initialChatPromptHandledRef.current = promptKey;
    requestChatMessage(initialChatPrompt);
  }, [activeProductCode, business, initialChatPrompt, isLoading, isResumingChat, linkType, productCode, storeCode]);

  async function sendMessage(event) {
    event.preventDefault();
    await requestChatMessage(messageText.trim());
  }

  function speakAssistantReply(text) {
    if (!speechEnabled || !text || !window.speechSynthesis) return;

    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = voiceLanguage;
    utterance.rate = 1;
    window.speechSynthesis.speak(utterance);
  }

  function voiceErrorMessage(errorName) {
    if (!window.isSecureContext) {
      return "Voice input needs HTTPS or localhost. You can still type your message.";
    }
    if (errorName === "not-allowed" || errorName === "service-not-allowed") {
      return "Microphone access was blocked. Allow microphone permission and try again.";
    }
    if (errorName === "audio-capture") {
      return "No microphone was found on this device.";
    }
    if (errorName === "no-speech") {
      return "I could not hear anything. Please try speaking again.";
    }
    return "Voice input could not start. Please try again or type your message.";
  }

  function startVoiceInput() {
    // Do not let the assistant's spoken reply feed back into the microphone.
    // This stops only the current utterance; spoken replies remain enabled.
    window.speechSynthesis?.cancel();

    const SpeechRecognition =
      window.SpeechRecognition || window.webkitSpeechRecognition;

    if (!SpeechRecognition) {
      setErrorMessage(
        "Voice input is not supported by this browser. Try Chrome on HTTPS or localhost.",
      );
      return;
    }

    if (!window.isSecureContext) {
      setErrorMessage(voiceErrorMessage("insecure-context"));
      return;
    }

    recognitionRef.current?.abort();
    voiceStopRequestedRef.current = false;
    setVoiceTranscript("");
    const recognition = new SpeechRecognition();
    recognition.lang = voiceLanguage;
    // Interim text powers the hold-to-talk overlay. Only final text is sent
    // to the chatbot, so partial words never create accidental messages.
    recognition.interimResults = true;
    recognition.maxAlternatives = 1;
    recognitionRef.current = recognition;

    recognition.onstart = () => {
      setErrorMessage("");
      setIsListening(true);
    };
    recognition.onend = () => setIsListening(false);
    recognition.onerror = (event) => {
      setIsListening(false);
      if (voiceStopRequestedRef.current) return;
      setErrorMessage(voiceErrorMessage(event.error));
    };
    recognition.onresult = (event) => {
      let transcript = "";
      let finalTranscript = "";

      for (let index = event.resultIndex; index < event.results.length; index += 1) {
        const phrase = event.results[index]?.[0]?.transcript || "";
        transcript += phrase;
        if (event.results[index].isFinal) finalTranscript += phrase;
      }

      setVoiceTranscript(transcript.trim());
      if (finalTranscript.trim()) {
        setMessageText(finalTranscript.trim());
        // A transcript is a draft. The shopper reviews it before sending.
      }
    };

    try {
      recognition.start();
    } catch {
      setIsListening(false);
      setErrorMessage(voiceErrorMessage("start-failed"));
    }
  }

  function stopVoiceInput() {
    window.speechSynthesis?.cancel();
    voiceStopRequestedRef.current = true;
    recognitionRef.current?.stop();
    setIsListening(false);
  }

  function startHeldVoiceCommand(event) {
    if (event.button !== undefined && event.button !== 0) return;

    skipNextVoiceClickRef.current = false;
    window.clearTimeout(voiceHoldTimerRef.current);
    voiceHoldTimerRef.current = window.setTimeout(() => {
      skipNextVoiceClickRef.current = true;
      setIsHoldingVoiceButton(true);
      startVoiceInput();
    }, 280);
  }

  function finishHeldVoiceCommand() {
    window.clearTimeout(voiceHoldTimerRef.current);
    if (!skipNextVoiceClickRef.current) return;

    setIsHoldingVoiceButton(false);
    stopVoiceInput();
  }

  function cancelHeldVoiceCommand() {
    finishHeldVoiceCommand();
    skipNextVoiceClickRef.current = false;
  }

  async function openProductDetails(product) {
    setDetailProduct(product);
    setDetailReviews([]);

    if (!product.shortCode) return;

    setIsLoadingDetailReviews(true);
    try {
      const response = await getPublicProductReviews(product.shortCode);
      setDetailReviews(response.reviews || []);
    } catch {
      // A product with no reviews yet answers 404. The panel already reads
      // correctly with an empty list, so there is nothing to report.
      setDetailReviews([]);
    } finally {
      setIsLoadingDetailReviews(false);
    }
  }

  function addFromChat(product, variant) {
    if (!isAvailable(variant)) return;

    const selectedItem = cart.find((item) => item.variantId === variant.id);

    if (selectedItem?.quantity >= MAX_CART_QUANTITY) return;

    addToCart(product, variant);
    setMessages((current) => {
      const updated = [
        ...current,
        {
          role: "assistant",
          text: `${product.name}${variant.size ? `, size ${variant.size}` : ""} was added to your cart. Do you want to add any other item?`,
          action: "cart-updated",
        },
      ];
      if (session?.sessionId) {
        messagesCacheRef.current.set(session.sessionId, updated);
        saveMessagesToSession(session.sessionId, updated);
      }
      return updated;
    });
  }

  function updateCustomer(event) {
    const { name, value } = event.target;

    if (name.startsWith("address.")) {
      const addressField = name.replace("address.", "");
      setCustomer((current) => ({
        ...current,
        address: { ...current.address, [addressField]: value },
      }));
      return;
    }

    setCustomer((current) => ({ ...current, [name]: value }));
  }

  async function checkout(event) {
    event.preventDefault();
    if (!browserCheckoutScope || cart.length === 0) return;
    const post = beginChatPost();
    if (!post) return;
    const sentCartVersion = cartEditVersion.current;

    try {
      const response = await runChatRequest(session, (active) => canSendChatPost(post, active) ? createPublicChatOrder(
        active.sessionId,
        active.sessionToken,
        {
          customer: {
            name: customer.name,
            phoneNumber: customer.phoneNumber,
            secondaryPhoneNumber: customer.secondaryPhoneNumber,
            email: customer.email || (!user?.isAnonymous ? user?.email : "") || "",
            address: customer.address,
          },
          deliveryNote: customer.deliveryNote,
          // "paid" and "deposit" record what the customer intends to transfer;
          // paymentPending says the money has not arrived. The seller records
          // it when it does - nothing here may mark an order as paid.
          paymentMethod:
            paymentChoice === "cod"
              ? "cod"
              : paymentChoice === "bank-full"
                ? "paid"
                : "deposit",
          paymentPending: paymentChoice !== "cod",
          items: cart.map((item) => ({
            variantId: item.variantId,
            quantity: item.quantity,
          })),
        },
      ) : null);
      if (!response?.order || !isCurrentChatPost(post)) return;
      ++checkoutRead.current;
      setConfirmedOrder((current) => isCurrentChatPost(post) ? response.order : current);
      setSession((current) => canSendChatPost(post, current)
        ? { ...current, state: "completed", orderId: response.order.id } : current);
      setIsCheckoutOpen((current) => isCurrentChatPost(post) ? false : current);
      setIsCartOpen((current) => isCurrentChatPost(post) && cartEditVersion.current === sentCartVersion ? false : current);
      setCart((current) => isCurrentChatPost(post) && cartEditVersion.current === sentCartVersion ? [] : current);
    } catch (error) {
      setErrorMessage((current) => isCurrentChatPost(post) ? error.message : current);
    } finally {
      finishChatPost(post);
    }
  }

  async function submitReview(event) {
    event.preventDefault();
    if (!business?.shortCode || products.length !== 1) return;

    setIsSending(true);
    setErrorMessage("");
    setReviewMessage("");

    try {
      await submitPublicReview(business.shortCode, {
        ...reviewForm,
        rating: Number(reviewForm.rating),
        productId: products[0].id,
      });
      setReviewMessage(
        "Thank you. Your verified review is waiting for approval.",
      );
      setReviewForm({
        orderNumber: "",
        phoneNumber: "",
        rating: "5",
        reviewText: "",
      });
    } catch (error) {
      setErrorMessage(error.message);
    } finally {
      setIsSending(false);
    }
  }

  async function handleResumeChat(chat) {
    if (!chat?.id) return;
    const read = beginChatHistory("resume", chat.id);
    if (!read) return;
    const isCurrent = () => isCurrentChatHistory("resume", read);
    retireChatHistory("older");
    if (session?.sessionId !== chat.id) retireChatPost();
    setIsAccountOpen(false);
    changeView("chatbot");
    setIsResumingChat((current) => isCurrent() ? true : current);
    try {
      const resumedSession = await resumePublicChatSession(chat.id);
      if (!isCurrent()) return;
      const scope = checkoutScope(sessionStorageKey, resumedSession);
      if (!scope || resumedSession.sessionId !== read.sessionId) {
        throw new Error("Failed to resume chat session.");
      }
      read.scopes.add(scope);
      read.resumed = true;
      if (read.startingSessionId !== resumedSession.sessionId) {
        cartEditedRef.current = false;
        setCart((current) => isCurrent() ? chatCartFromSummary(resumedSession.cartSummary || [], [], products) : current);
        // The selected chat must not show the previous chat if its history fetch fails.
        const cached = messagesCacheRef.current.get(read.sessionId) || [];
        setMessages((current) => isCurrent() ? cached : current);
        setMessageCursor((current) => isCurrent() ? null : current);
        setHasMoreMessages((current) => isCurrent() ? false : current);
      }
      setSession((current) => isCurrent() && read.scopes.has(checkoutScope(sessionStorageKey, current))
        ? resumedSession : current);
      localStorage.setItem(sessionStorageKey, JSON.stringify(resumedSession));

      const result = await getPublicChatMessages(
        resumedSession.sessionId,
        resumedSession.sessionToken,
        { limit: 25 },
      );
      if (!isCurrent()) return;
      const formatted = (result.messages || []).map((message) => ({
        id: message.id,
        role: message.role,
        text: message.message,
        action: message.metadata?.action,
        ...checkoutMessageFields(message.metadata),
        cartSummary: message.metadata?.cartSummary,
        imageUrl: message.metadata?.imageUrl,
        privateAttachment: message.metadata?.privateAttachment,
        paymentRequest: message.metadata?.paymentRequest,
        closedPaymentOrderId: closedChatPaymentOrder(message.metadata),
      }));

      setMessages((current) => {
        if (!isCurrent()) return current;
        if (!formatted.length) return [{
          role: "assistant",
          text: `Welcome back to ${business?.name || "Vendly"}. How can I assist you with this chat?`,
        }];
        messagesCacheRef.current.set(read.sessionId, formatted);
        saveMessagesToSession(read.sessionId, formatted);
        formatted.forEach((m) => {
          if (m.id && m.role === "seller") receivedSellerMessageIds.current.add(m.id);
        });
        return formatted;
      });
      const nextCursor = formatted.length ? result.nextCursor || null : null;
      setMessageCursor((current) => isCurrent() ? nextCursor : current);
      setHasMoreMessages((current) => isCurrent() ? Boolean(nextCursor) : current);
    } catch (err) {
      if (!isCurrent()) return;
      console.error("Failed to resume chat session:", err);
      setErrorMessage((current) => isCurrent() ? err.message || "Failed to resume chat session." : current);
    } finally {
      read.done = true;
      if (isCurrent()) setIsResumingChat((current) => isCurrent() ? false : current);
    }
  }

  async function submitStorefrontReview(event) {
    event.preventDefault();
    if (!business?.shortCode || !storefrontReviewDraft.orderNumber) return;

    setIsSending(true);
    setErrorMessage("");
    setStorefrontReviewMessage("");
    try {
      await submitPublicReview(business.shortCode, {
        orderNumber: storefrontReviewDraft.orderNumber,
        productId: storefrontReviewDraft.type === "product"
          ? storefrontReviewDraft.productId
          : "",
        rating: Number(storefrontReviewDraft.rating),
        reviewText: storefrontReviewDraft.reviewText,
        media: storefrontReviewFiles,
      });
      setStorefrontReviewMessage("Thank you. Your review is waiting for approval.");
      setStorefrontReviewDraft((current) => ({ ...current, productId: "", reviewText: "" }));
      setStorefrontReviewFiles([]);
    } catch (error) {
      setErrorMessage(error.message);
    } finally {
      setIsSending(false);
    }
  }

  async function copyContact(value, field) {
    if (!value) return;
    await navigator.clipboard.writeText(value);
    setCopiedField(field);
    window.setTimeout(() => setCopiedField(""), 1600);
  }

  // Preserve the account dialog and its in-memory guest proof during sign-in refreshes.
  if ((isLoading || isResumingChat) && !(isAccountOpen && business)) {
    return <PageLoader fullScreen label="Opening storefront…" />;
  }

  if (!business) {
    return (
      <main className="storefront-loading storefront-loading--error">
        <Package size={38} />
        <strong>{errorMessage || "This store is unavailable."}</strong>
      </main>
    );
  }

  const storefrontClass = `storefront storefront--${theme}`;

  return (
    <main className={storefrontClass}>
      <aside
        className={`storefront-sidebar ${isMobileMenuOpen ? "storefront-sidebar--open" : ""}`}
      >
        <button
          className="storefront-sidebar__close"
          type="button"
          onClick={() => setIsMobileMenuOpen(false)}
          aria-label="Close menu"
        >
          <X size={21} />
        </button>

          <div>
            <img className="sidebar__logo-image" src={vendlyLogo} alt="Vendly.lk"/>
            <small align ="center">Customer Storefront</small>
          </div>

        <nav className="storefront-nav" aria-label="Storefront navigation">
          <PressButton
            className={activeView === "catalog" ? "is-active" : ""}
            type="button"
            onClick={() => changeView("catalog")}
          >
            <Store size={20} /> Catalog
          </PressButton>
          <PressButton
            className={activeView === "chatbot" ? "is-active" : ""}
            type="button"
            onClick={() => changeView("chatbot")}
          >
            <Bot size={21} /> Chatbot
          </PressButton>
          <PressButton
            className={activeView === "contact" ? "is-active" : ""}
            type="button"
            onClick={() => changeView("contact")}
          >
            <MessageCircleQuestion size={20} /> Contact
          </PressButton>
          <PressButton
            className={activeView === "reviews" ? "is-active" : ""}
            type="button"
            onClick={() => changeView("reviews")}
          >
            <Star size={20} /> Reviews
          </PressButton>
          <PressButton
            className={activeView === "orders" ? "is-active" : ""}
            type="button"
            onClick={() => {
              setIsMobileMenuOpen(false);
              // Orders are a page, not a modal. They are read, compared and
              // acted on - a dialog that covers the shop is the wrong shape
              // for that, and it cannot be linked to or returned to.
              if (user) changeView("orders");
              else setIsAccountOpen(true);
            }}
          >
            <UserRound size={20} /> {user ? text.myOrders : text.loginGuest}
          </PressButton>
        </nav>
      </aside>

      {isMobileMenuOpen && (
        <button
          className="storefront-sidebar-backdrop"
          type="button"
          aria-label="Close menu"
          onClick={() => setIsMobileMenuOpen(false)}
        />
      )}

      <section className="storefront-workspace">
        <header className="storefront-topbar">
          <div className="storefront-topbar__title">
            <button
              className="storefront-icon-button storefront-topbar__menu"
              type="button"
              onClick={() => setIsMobileMenuOpen(true)}
              aria-label="Open menu"
            >
              <Menu size={21} />
            </button>
            <div className="storefront-topbar__title-wrapper">
              <strong className="storefront-topbar__store-title">
                {business.name}
              </strong>
              {activeView === "chatbot" ? (
                <span className="storefront-topbar__ai-pill">
                  <span className="storefront-topbar__ai-dot" />
                  <Sparkles size={12} className="storefront-topbar__ai-sparkle" />
                  AI Ordering Assistant
                </span>
              ) : (
                <span className="storefront-topbar__view-pill">
                  {activeView === "catalog" && "Catalog"}
                  {activeView === "reviews" && "Reviews"}
                  {activeView === "orders" && text.myOrders}
                  {activeView === "contact" && "Contact"}
                </span>
              )}
            </div>
          </div>

          <div className="storefront-topbar__actions">
            {/* Voice controls belong to the chat, so they appear only there -
                and in the top bar, where the composer has room for typing. */}
            {activeView === "chatbot" && (
              <>
                <button
                  className="storefront-icon-button storefront-topbar__language"
                  type="button"
                  onClick={() =>
                    setVoiceLanguage((current) => {
                      const next = nextVoiceLanguage(current);
                      setChatLanguage(VOICE_TO_CHAT_LANGUAGE[next] || "en");
                      return next;
                    })
                  }
                  aria-label="Change voice language"
                  title="Change voice language"
                >
                  {VOICE_LANGUAGE_LABELS[voiceLanguage] ?? "EN"}
                </button>
                <button
                  className="storefront-icon-button"
                  type="button"
                  onClick={() => {
                    if (speechEnabled) window.speechSynthesis?.cancel();
                    setSpeechEnabled((current) => !current);
                  }}
                  aria-label={
                    speechEnabled
                      ? "Turn spoken replies off"
                      : "Turn spoken replies on"
                  }
                  aria-pressed={speechEnabled}
                  title={speechEnabled ? "Spoken replies on" : "Spoken replies off"}
                >
                  {speechEnabled ? <Volume2 size={20} /> : <VolumeX size={20} />}
                </button>
              </>
            )}
            <div className="storefront-notifications">
              <button
                className="storefront-icon-button storefront-topbar__notifications"
                type="button"
                aria-label={`Notifications${unreadNotifications ? ` (${unreadNotifications} unread)` : ""}`}
                aria-expanded={isNotificationsOpen}
                onClick={() => {
                  setIsNotificationsOpen((open) => !open);
                  // Opening is what marks them read - a badge that clears on
                  // its own leaves the customer wondering what they missed.
                  setReadNotificationCount(notifications.length);
                }}
              >
                <Bell size={20} />
                {unreadNotifications > 0 && (
                  <span className="storefront-notifications__badge">
                    {unreadNotifications}
                  </span>
                )}
              </button>

              {isNotificationsOpen && (
                <Reveal effect="menu" className="storefront-notifications__panel">
                  <header>{text.notifications}</header>
                  {notifications.length === 0 ? (
                    <p>{text.noNotifications}</p>
                  ) : (
                    notifications.map((note) => (
                      <button
                        type="button"
                        key={note.id}
                        onClick={() => {
                          setIsNotificationsOpen(false);
                          changeView(note.kind === "order" ? "reviews" : "chatbot");
                        }}
                      >
                        <span className="storefront-notifications__icon">
                          {note.kind === "order" ? (
                            <Package size={15} />
                          ) : (
                            <Headset size={15} />
                          )}
                        </span>
                        <span>
                          <strong>{note.title}</strong>
                          <small>{note.body}</small>
                        </span>
                      </button>
                    ))
                  )}
                </Reveal>
              )}
            </div>
            <button
              className="storefront-icon-button"
              type="button"
              onClick={() =>
                setTheme((current) => (current === "light" ? "dark" : "light"))
              }
              aria-label={`Switch to ${theme === "light" ? "dark" : "light"} mode`}
            >
              {theme === "light" ? <Moon size={20} /> : <Sun size={20} />}
            </button>
            <button
              className="storefront-icon-button"
              type="button"
              aria-label="How to use storefront"
              title="Customer Guide"
              onClick={() => setIsInstructionsOpen(true)}
            >
              <HelpCircle size={20} />
            </button>
            <button
              className="storefront-icon-button"
              type="button"
              aria-label="Customer account"
              onClick={() => setIsAccountOpen(true)}
            >
              {user ? (
                <span className="storefront-customer-avatar">
                  {user.isAnonymous ? "G" : (user.displayName || user.email || "C").charAt(0).toUpperCase()}
                </span>
              ) : <CircleUserRound size={21} />}
            </button>
            <PressButton
              className="storefront-cart-button"
              type="button"
              onClick={() => {
                // In the chat, the cart IS the order draft, and on a phone the
                // draft panel is hidden for space. Opening a separate cart
                // there shows the same items in a second place with none of
                // the checkout context beside them.
                if (
                  activeView === "chatbot"
                  && window.matchMedia("(max-width: 820px)").matches
                ) {
                  setIsDraftOpen(true);
                  return;
                }

                setIsCartOpen(true);
              }}
              aria-label={`Open cart with ${cartQuantity} items`}
            >
              <ShoppingCart size={21} />
              {cartQuantity > 0 && <span>{cartQuantity}</span>}
            </PressButton>
          </div>
        </header>

        {errorMessage && (
          <div className="storefront-error" role="alert">
            <span>{errorMessage}</span>
            {checkoutRecoveryScope && checkoutRecoveryScope === browserCheckoutScope && (
              <button type="button" className="storefront-error-refresh" disabled={isSending}
                onClick={() => refreshCheckoutQuote(session, { report: true })}>
                Load latest quote
              </button>
            )}
            <button
              type="button"
              onClick={() => setErrorMessage("")}
              aria-label="Dismiss error"
            >
              <X size={17} />
            </button>
          </div>
        )}

        {activeView === "catalog" && (
          <CatalogView
            business={business}
            chatLanguage={chatLanguage}
            cart={cart}
            products={visibleProducts}
            categories={categories}
            activeCategory={activeCategory}
            searchText={searchText}
            sort={catalogSort}
            filters={catalogFilters}
            brands={catalogBrands}
            isFilterOpen={isFilterOpen}
            activeFilterCount={
              (catalogFilters.inStockOnly ? 1 : 0) +
              (catalogFilters.brand ? 1 : 0) +
              (catalogFilters.maxPrice ? 1 : 0) +
              // One button now stands for both, so a non-default sort has to
              // show on the badge or it is a change with no visible trace.
              (catalogSort === "featured" ? 0 : 1)
            }
            onSortChange={setCatalogSort}
            onFiltersChange={setCatalogFilters}
            onToggleFilters={() => setIsFilterOpen((open) => !open)}
            onClearFilters={() =>
              setCatalogFilters({ inStockOnly: false, brand: "", maxPrice: "" })
            }
            linkType={linkType}
            reviews={reviews}
            reviewForm={reviewForm}
            reviewMessage={reviewMessage}
            isSending={isSending}
            onSearchChange={setSearchText}
            onCategoryChange={setActiveCategory}
            onAddToCart={addToCart}
            onOpenChat={() => changeView("chatbot")}
            onOpenDetails={openProductDetails}
            onReviewFormChange={setReviewForm}
            onSubmitReview={submitReview}
          />
        )}

        {activeView === "chatbot" && (
          <ChatbotView
            business={business}
            cart={cart}
            customer={customer}
            chatState={session?.state || "browsing"}
            checkoutQuoteRevision={liveCheckoutAuthority?.revision}
            checkoutQuoteBasket={liveCheckoutAuthority?.basket}
            cartEdited={cartEditedRef.current}
            onReviewEditedBasket={() => setIsDraftOpen(true)}
            onRestoreCheckoutBasket={restoreCheckoutBasket}
            chatOrderId={session?.orderId}
            chatLanguage={chatLanguage}
            messages={messages}
            hasMoreMessages={hasMoreMessages}
            isLoadingOlderMessages={isLoadingOlderMessages}
            onLoadOlderMessages={loadOlderChatMessages}
            messageText={messageText}
            isSending={isSending}
            messagesEndRef={messagesEndRef}
            latestMessageRef={latestMessageRef}
            paymentMessageRef={paymentMessageRef}
            onMessageTextChange={setMessageText}
            onSendMessage={sendMessage}
            isListening={isListening}
            isHoldingVoiceButton={isHoldingVoiceButton}
            voiceTranscript={voiceTranscript}
            onToggleListening={isListening ? stopVoiceInput : startVoiceInput}
            onStartHeldVoiceCommand={startHeldVoiceCommand}
            onFinishHeldVoiceCommand={finishHeldVoiceCommand}
            onCancelHeldVoiceCommand={cancelHeldVoiceCommand}
            onQuickMessage={requestChatMessage}
            onSendImage={sendChatImage}
            attachmentScope={session?.sessionId ? `${session.sessionId}:${user?.uid || ""}` : ""}
            onLoadAttachment={(asset, signal) => runChatRequest(session, (active) =>
              getPublicChatAttachmentLink(active.sessionId, active.sessionToken, asset, signal)
            )}
            onAddFromChat={addFromChat}
            onDecreaseItem={(variantId) => updateCartQuantity(variantId, -1)}
            onIncreaseItem={(variantId) => updateCartQuantity(variantId, 1)}
            onRemoveItem={(variantId) => {
              markBrowserCartEdited();
              setCart((current) => current.filter((item) => item.variantId !== variantId));
            }}
            isDraftOpen={isDraftOpen}
            onCloseDraft={() => setIsDraftOpen(false)}
            onOpenCheckout={() => setIsCheckoutOpen(true)}
            onOpenReviews={() => changeView("reviews")}
          />
        )}

        {activeView === "orders" && (
          <StorefrontOrdersView
            business={business}
            chatLanguage={chatLanguage}
            orders={customerOrders}
            isSignedIn={Boolean(user)}
            onOpenAccount={() => setIsAccountOpen(true)}
            onCancelOrder={(order) => {
              // Routed through the chat on purpose. The rule for what may be
              // cancelled, the confirmation step and the stock release all
              // live there already; a second implementation would be a second
              // set of rules to keep in step.
              changeView("chatbot");
              requestChatMessage(`Cancel order ${order.orderNumber}`);
            }}
            onOpenChat={(order) => {
              changeView("chatbot");
              requestChatMessage(`About order ${order.orderNumber}`);
            }}
          />
        )}

        {activeView === "reviews" && (
          <StorefrontReviewCenter
            chatLanguage={chatLanguage}
            orders={customerOrders}
            draft={storefrontReviewDraft}
            message={storefrontReviewMessage}
            isSending={isSending}
            onChange={setStorefrontReviewDraft}
            onSubmit={submitStorefrontReview}
            onFilesChange={async (event) => {
              try {
                setErrorMessage("");
                const selectedFiles = Array.from(event.target.files || []).slice(0, 4);
                const encodedFiles = await Promise.all(
                  selectedFiles.map(compressUploadImage),
                );
                setStorefrontReviewFiles(encodedFiles);
              } catch (error) {
                setStorefrontReviewFiles([]);
                setErrorMessage(error.message);
              }
            }}
          />
        )}

        {activeView === "contact" && (
          <ContactView
            chatLanguage={chatLanguage}
            business={business}
            copiedField={copiedField}
            onCopyContact={copyContact}
          />
        )}
      </section>

      <CartDrawer
        isOpen={isCartOpen}
        chatLanguage={chatLanguage}
        cart={cart}
        subtotal={cartSubtotal}
        onClose={() => setIsCartOpen(false)}
        onUpdateQuantity={updateCartQuantity}
        onCheckout={() => {
          setIsCartOpen(false);
          setIsCheckoutOpen(true);
        }}
      />

      {detailProduct && (
        <ProductDetailModal
          product={detailProduct}
          reviews={detailReviews}
          isLoadingReviews={isLoadingDetailReviews}
          chatLanguage={chatLanguage}
          cart={cart}
          onAddToCart={addToCart}
          onOpenChat={() => {
            setDetailProduct(null);
            changeView("chatbot");
          }}
          onClose={() => setDetailProduct(null)}
        />
      )}

      {isCheckoutOpen && (
        <CheckoutModal
          chatLanguage={chatLanguage}
          cart={cart}
          customer={customer}
          subtotal={cartSubtotal}
          isSending={isSending}
          onClose={() => setIsCheckoutOpen(false)}
          onCustomerChange={updateCustomer}
          bankDetails={business?.bankDetails}
          paymentChoice={paymentChoice}
          onPaymentChoiceChange={setPaymentChoice}
          onSubmit={checkout}
        />
      )}

      {confirmedOrder && (
        <OrderSuccess
          business={business}
          order={confirmedOrder}
          chatSession={session}
          onOpenAccount={() => setIsAccountOpen(true)}
          chatLanguage={chatLanguage}
          closeLabel={storefrontText(chatLanguage).returnToStorefront}
          onClose={() => {
            setConfirmedOrder(null);
            setCustomer(EMPTY_CUSTOMER);
            if (confirmedOrder.paymentRequest) {
              // Show the instructions immediately, even before realtime chat syncs.
              const { message, ...paymentRequest } = confirmedOrder.paymentRequest;
              scrollToPaymentRef.current = true;
              setMessages((current) => {
                if (current.some((m) => m.paymentRequest?.orderId === paymentRequest.orderId)) return current;
                const updated = [...current, {
                  role: "assistant", text: message, paymentRequest, createdAt: new Date().toISOString(),
                }];
                if (session?.sessionId) {
                  messagesCacheRef.current.set(session.sessionId, updated);
                  saveMessagesToSession(session.sessionId, updated);
                }
                return updated;
              });
              changeView("chatbot");
              return;
            }
            window.location.reload();
          }}
        />
      )}

      <CustomerAccountModal
        isOpen={isAccountOpen}
        onClose={() => setIsAccountOpen(false)}
        user={user}
        storeCode={business.shortCode}
        onOpenChat={handleResumeChat}
        onVerificationRequired={onVerificationRequired}
      />

      <StorefrontInstructionsModal
        isOpen={isInstructionsOpen}
        onClose={() => setIsInstructionsOpen(false)}
        businessName={business?.name}
        onOpenChat={() => changeView("chatbot")}
      />
    </main>
  );
}

// A customer may cancel only while the shop has not started on the order.
// Once it is packed, the parcel exists and the stock has moved with it. The
// server enforces this too - this list only decides whether to offer a button
// that would be refused.
const CUSTOMER_CANCELLABLE_STATUSES = ["needs-confirmation", "confirmed"];

function StorefrontOrdersView({
  business,
  chatLanguage,
  orders,
  isSignedIn,
  onCancelOrder,
  onOpenAccount,
  onOpenChat,
}) {
  const text = storefrontText(chatLanguage);

  if (!isSignedIn) {
    return (
      <Reveal effect="fade" className="storefront-page storefront-orders-page">
        <div className="storefront-empty-state">
          <Package size={34} />
          <h2>{text.signInToSeeOrders}</h2>
          <p>{text.signInToSeeOrdersHint}</p>
          <button type="button" onClick={onOpenAccount}>
            {text.loginGuest}
          </button>
        </div>
      </Reveal>
    );
  }

  return (
    <Reveal effect="fade" className="storefront-page storefront-orders-page">
      <Reveal as="header" className="storefront-orders-page__header">
        <h1>{text.myOrders}</h1>
        <p>{business.name}</p>
      </Reveal>

      {orders.length === 0 && (
        <div className="storefront-empty-state">
          <Package size={34} />
          <h2>{text.noOrdersYet}</h2>
          <p>{text.noOrdersYetHint}</p>
        </div>
      )}

      {orders.map((order) => {
        const status = order.fulfilmentStatus || "needs-confirmation";
        const canCancel = CUSTOMER_CANCELLABLE_STATUSES.includes(status);

        return (
          <article className="storefront-order-card" key={order.id}>
            <header>
              <div>
                <strong>{order.orderNumber}</strong>
                <small>
                  {order.itemCount} {text.reviewYourItems.toLowerCase()}
                </small>
              </div>
              <span className={`storefront-order-card__status is-${status}`}>
                {String(status).replace(/-/g, " ")}
              </span>
            </header>

            <div className="storefront-order-card__items">
              {(order.items || []).map((item) => (
                <div key={item.variantId || item.productId}>
                  <span className="storefront-order-card__image">
                    {item.mediaUrl ? (
                      <img src={item.mediaUrl} alt="" />
                    ) : (
                      <Package size={16} />
                    )}
                  </span>
                  <span>
                    <strong>{item.name}</strong>
                    {item.size ? <small>{item.size}</small> : null}
                  </span>
                  <span className="storefront-order-card__quantity">
                    × {item.quantity}
                  </span>
                  <strong>{money(item.lineTotalMinor)}</strong>
                </div>
              ))}
            </div>

            <dl className="storefront-order-card__totals">
              <div>
                <dt>{text.itemsTotal}</dt>
                <dd>{money(order.subtotalMinor)}</dd>
              </div>
              <div>
                <dt>{text.deliveryFee}</dt>
                <dd>{money(order.deliveryFeeMinor)}</dd>
              </div>
              <div>
                <dt>{text.total}</dt>
                <dd>{money(order.totalAmountMinor)}</dd>
              </div>
            </dl>

            <footer>
              <button type="button" onClick={() => onOpenChat(order)}>
                {text.askAboutOrder}
              </button>
              {canCancel ? (
                <button
                  type="button"
                  className="storefront-order-card__cancel"
                  onClick={() => onCancelOrder(order)}
                >
                  <X size={15} /> {text.cancelOrder}
                </button>
              ) : (
                // Saying why beats a button that fails, and beats no button at
                // all - the customer would otherwise keep looking for one.
                <small className="storefront-order-card__locked">
                  {text.cannotCancelNow}
                </small>
              )}
            </footer>
          </article>
        );
      })}
    </Reveal>
  );
}

function CatalogView({
  business,
  chatLanguage,
  cart,
  products,
  categories,
  activeCategory,
  searchText,
  linkType,
  reviews,
  reviewForm,
  reviewMessage,
  isSending,
  sort,
  filters,
  brands,
  isFilterOpen,
  activeFilterCount,
  onSearchChange,
  onSortChange,
  onFiltersChange,
  onToggleFilters,
  onClearFilters,
  onCategoryChange,
  onAddToCart,
  onOpenChat,
  onOpenDetails,
  onReviewFormChange,
  onSubmitReview,
}) {
  const text = storefrontText(chatLanguage);

  return (
    <Reveal effect="fade" className="storefront-page storefront-catalog-page">
      <Reveal as="section" className="storefront-catalog-hero">
        <h1>
          Welcome to <span>{business.name}</span>
        </h1>
        <p>{text.storeTagline}</p>
      </Reveal>

      <Reveal position={1} className="storefront-search-row">
        <div className="storefront-search">
          <Search size={21} />
          <input
            value={searchText}
            onChange={(event) => onSearchChange(event.target.value)}
            placeholder={text.searchPlaceholder}
            aria-label="Search products"
          />
        </div>

        {/* One control. Sorting and filtering are the same act - narrowing
            what is on screen - and two labelled buttons crowded the search
            box on a phone for no gain. */}
        <button
          type="button"
          className={`storefront-refine-button ${activeFilterCount ? "is-active" : ""}`}
          onClick={onToggleFilters}
          aria-label={text.filters}
          title={text.filters}
          aria-expanded={isFilterOpen}
        >
          <SlidersHorizontal size={18} />
          {activeFilterCount > 0 && <span>{activeFilterCount}</span>}
        </button>
      </Reveal>

      {isFilterOpen && (
        <Reveal className="storefront-refine">
          <div className="storefront-refine__group">
            <small>{text.sortBy}</small>
            <div className="storefront-refine__options">
              {[
                ["featured", text.sortFeatured],
                ["price-asc", text.sortPriceLow],
                ["price-desc", text.sortPriceHigh],
                ["name", text.sortName],
                ["stock", text.sortStock],
              ].map(([value, label]) => (
                <button
                  type="button"
                  key={value}
                  className={sort === value ? "is-selected" : ""}
                  aria-pressed={sort === value}
                  onClick={() => onSortChange(value)}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          <div className="storefront-refine__group">
            <small>{text.filters}</small>
            <div className="storefront-refine__fields">
              <label className="storefront-refine__toggle">
                <input
                  type="checkbox"
                  checked={filters.inStockOnly}
                  onChange={(event) =>
                    onFiltersChange({
                      ...filters,
                      inStockOnly: event.target.checked,
                    })
                  }
                />
                {text.inStockOnly}
              </label>

              {brands.length > 0 && (
                <label>
                  <span>{text.specBrand}</span>
                  <select
                    value={filters.brand}
                    onChange={(event) =>
                      onFiltersChange({ ...filters, brand: event.target.value })
                    }
                  >
                    <option value="">{text.allBrands}</option>
                    {brands.map((brand) => (
                      <option key={brand} value={brand}>
                        {brand}
                      </option>
                    ))}
                  </select>
                </label>
              )}

              <label>
                <span>{text.maxPrice}</span>
                <input
                  type="number"
                  min="0"
                  inputMode="numeric"
                  value={filters.maxPrice}
                  placeholder={text.anyPrice}
                  onChange={(event) =>
                    onFiltersChange({ ...filters, maxPrice: event.target.value })
                  }
                />
              </label>
            </div>
          </div>

          <footer>
            <button type="button" onClick={onClearFilters}>
              {text.clearFilters}
            </button>
            <button
              type="button"
              className="storefront-refine__done"
              onClick={onToggleFilters}
            >
              {text.done}
            </button>
          </footer>
        </Reveal>
      )}

      <Reveal position={2} className="storefront-categories" aria-label="Product categories">
        {categories.map((category) => (
          <PressButton
            className={activeCategory === category ? "is-active" : ""}
            type="button"
            key={category}
            onClick={() => onCategoryChange(category)}
          >
            {category}
          </PressButton>
        ))}
      </Reveal>

      <section className="storefront-product-grid">
        {products.map((product, position) => (
          <ProductCard
            position={position}
            product={product}
            key={product.id}
            cart={cart}
            chatLanguage={chatLanguage}
            onAddToCart={onAddToCart}
            onOpenChat={onOpenChat}
            onOpenDetails={onOpenDetails}
          />
        ))}
        {products.length === 0 && (
          <div className="storefront-empty-state">
            <Search size={38} />
            <h2>{text.noMatchingProducts}</h2>
            <p>{text.tryDifferentSearch}</p>
            {(searchText || activeCategory !== "All" || activeFilterCount > 0) && (
              <button
                type="button"
                className="storefront-empty-state__reset"
                onClick={() => {
                  onSearchChange("");
                  onCategoryChange("All");
                  onClearFilters();
                }}
              >
                Reset all filters
              </button>
            )}
          </div>
        )}
      </section>

      {linkType === "product" && (
        <ProductReviews
          reviews={reviews}
          reviewForm={reviewForm}
          reviewMessage={reviewMessage}
          isSending={isSending}
          chatLanguage={chatLanguage}
          onReviewFormChange={onReviewFormChange}
          onSubmitReview={onSubmitReview}
        />
      )}
    </Reveal>
  );
}

function ProductDetailModal({
  product,
  reviews,
  isLoadingReviews,
  chatLanguage,
  cart,
  onAddToCart,
  onOpenChat,
  onClose,
}) {
  const text = storefrontText(chatLanguage);
  const priceDisagrees = hasPublicOptionPriceDisagreement(product);
  const mediaUrls = productMediaUrls(product);
  const [activeImage, setActiveImage] = useState(mediaUrls[0] || "");
  const firstVariant = product.variants?.[0];
  const hasVariantPhotos = (product.variants || []).some(variantImageUrl);
  const hasChoice = (product.variants || []).length > 1;
  // With one option there is nothing to choose. With several, nothing is
  // chosen until the customer says so - picking for them is how the wrong
  // colour ends up in a real order.
  const [selectedVariant, setSelectedVariant] = useState(
    hasChoice ? null : firstVariant,
  );
  const cartQuantity = (cart || [])
    .filter((item) =>
      (product.variants || []).some((variant) => variant.id === item.variantId),
    )
    .reduce((total, item) => total + item.quantity, 0);

  // The catalogue carries a review count but no average, and the reviews are
  // already here - averaging them beats a second round trip.
  const averageRating = reviews.length
    ? reviews.reduce((total, review) => total + (Number(review.rating) || 0), 0) /
      reviews.length
    : 0;

  const specs = [
    !priceDisagrees && [text.specPrice, money(product.sellingPriceMinor)],
    product.brand && [text.specBrand, product.brand],
    product.categoryName && [text.specCategory, product.categoryName],
    product.warrantyPeriodMonths > 0 && [
      text.specWarranty,
      `${product.warrantyPeriodMonths} months`,
    ],
    product.productSize && [text.specSize, product.productSize],
    [text.specAvailability, availabilityText(product)],
  ].filter(Boolean);

  useEffect(() => {
    function closeOnEscape(event) {
      if (event.key === "Escape") onClose();
    }

    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [onClose]);

  return (
    <Reveal effect="fade"
      className="storefront-product-modal"
      role="dialog"
      aria-modal="true"
      aria-label={product.name}
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <Reveal as="article" effect="pop" className="storefront-product-modal__panel">
        <button
          type="button"
          className="storefront-product-modal__close"
          onClick={onClose}
          aria-label={text.close}
        >
          <X size={18} />
        </button>

        <div className="storefront-product-modal__gallery">
          <div className="storefront-product-modal__stage">
            {activeImage ? (
              <img src={activeImage} alt={product.name} />
            ) : (
              <Package size={54} />
            )}
          </div>
          {mediaUrls.length > 1 && (
            <div className="storefront-product-modal__thumbs">
              {mediaUrls.map((url) => (
                <button
                  type="button"
                  key={url}
                  className={url === activeImage ? "is-active" : ""}
                  onClick={() => setActiveImage(url)}
                  aria-label={`${product.name} photo`}
                >
                  <img src={url} alt="" loading="lazy" />
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="storefront-product-modal__info">
          <span className="storefront-product-modal__eyebrow">
            {product.categoryName || product.brand || "Product"}
          </span>
          <h2>{product.name}</h2>

          <div className="storefront-product-modal__price">
            <strong>{priceDisagrees ? text.priceNotShown : money(product.sellingPriceMinor)}</strong>
            {!priceDisagrees && product.compareAtPriceMinor > product.sellingPriceMinor && (
              <small>{money(product.compareAtPriceMinor)}</small>
            )}
          </div>

          {reviews.length > 0 && (
            <div className="storefront-product-modal__rating">
              <ReviewStars rating={averageRating} size={15} />
              <b>{averageRating.toFixed(1)}</b>
              <small>
                {reviews.length} {text.reviews}
              </small>
            </div>
          )}

          <dl className="storefront-product-modal__specs">
            {specs.map(([label, value]) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>

          {(product.description || product.aiDescription) && (
            <div className="storefront-product-modal__description">
              <h3>{text.description}</h3>
              <p>{product.description || product.aiDescription}</p>
            </div>
          )}

          {product.variants?.length > 1 && (
            hasVariantPhotos ? (
              <VariantGallery
                product={product}
                chatLanguage={chatLanguage}
                selectedId={selectedVariant?.id}
                onChoose={setSelectedVariant}
              />
            ) : (
              <div className="storefront-product-modal__variants">
                <h3>{text.chooseOption}</h3>
                <div>
                  {product.variants.map((variant) => (
                    <button
                      type="button"
                      key={variant.id}
                      className={
                        variant.id === selectedVariant?.id ? "is-selected" : ""
                      }
                      aria-pressed={variant.id === selectedVariant?.id}
                      disabled={!isAvailable(variant)}
                      onClick={() => setSelectedVariant(variant)}
                    >
                      {variant.size || variant.sku}
                    </button>
                  ))}
                </div>
              </div>
            )
          )}

          {cartQuantity > 0 && (
            <span className="storefront-product-modal__added">
              <Check size={15} /> {text.addedToCart} ({cartQuantity})
            </span>
          )}

          <div className="storefront-product-modal__actions">
            <button
              type="button"
              disabled={!selectedVariant}
              onClick={() => onAddToCart(product, selectedVariant)}
            >
              <ShoppingCart size={17} />{" "}
              {selectedVariant || !hasChoice ? text.addToCart : text.chooseOption}
            </button>
            <button type="button" onClick={() => onOpenChat(product)}>
              <Bot size={17} />
            </button>
          </div>
        </div>

        {(isLoadingReviews || reviews.length > 0) && (
          <div className="storefront-product-modal__reviews">
            <h3>{text.verifiedReviews}</h3>
            {isLoadingReviews ? (
              <p className="chat-reviews__empty">{text.loadingReviews}</p>
            ) : (
              <ChatReviewCards reviews={reviews} limit={20} />
            )}
          </div>
        )}
      </Reveal>
    </Reveal>
  );
}

function ProductCard({
  position,
  product,
  cart,
  chatLanguage,
  onAddToCart,
  onOpenChat,
  onOpenDetails,
}) {
  const text = storefrontText(chatLanguage);
  const firstVariant = product.variants?.[0];
  const hasMultipleVariants = product.variants?.length > 1;
  const inCart = (cart || []).filter((item) =>
    (product.variants || []).some((variant) => variant.id === item.variantId),
  );
  const cartQuantity = inCart.reduce((total, item) => total + item.quantity, 0);
  const productImage =
    variantImageUrl(firstVariant) ||
    publicMediaUrl(product.media?.[0]);

  const priceDisagrees = hasPublicOptionPriceDisagreement(product);
  const hasDiscount = !priceDisagrees &&
    Number(product.compareAtPriceMinor) > Number(product.sellingPriceMinor);
  const discountPercent = hasDiscount
    ? Math.round(
        ((product.compareAtPriceMinor - product.sellingPriceMinor) /
          product.compareAtPriceMinor) *
          100,
      )
    : 0;

  const isOutOfStock = !isAvailable(product);

  return (
    <ScrollReveal as="article" lift dimmed={isOutOfStock} position={3 + position * 0.55} className={`storefront-product-card ${isOutOfStock ? "is-out-of-stock" : ""}`}>
      <div className="storefront-product-card__media">
        <button
          type="button"
          className="storefront-product-card__open"
          onClick={() => onOpenDetails(product)}
          aria-label={`View details for ${product.name}`}
        >
          {productImage ? (
            <img src={productImage} alt={product.name} loading="lazy" />
          ) : (
            <Package size={52} />
          )}
        </button>

        <div className="storefront-product-card__badges">
          {hasDiscount && (
            <span className="storefront-product-card__discount">
              -{discountPercent}%
            </span>
          )}
          {isOutOfStock ? (
            <span className="storefront-product-card__stock-badge is-out">
              Out of stock
            </span>
          ) : null}
        </div>

        <button
          type="button"
          className="storefront-product-card__quick-view"
          onClick={() => onOpenDetails(product)}
          title={text.viewDetails || "Quick view"}
          aria-label={`Quick view ${product.name}`}
        >
          <Search size={15} />
        </button>
      </div>

      <div className="storefront-product-card__body">
        <div className="storefront-product-card__header">
          <span className="storefront-product-card__category">
            {product.categoryName || product.brand || "Product"}
          </span>
          {product.approvedReviewCount > 0 ? (
            <span className="storefront-product-card__rating">
              <Star size={13} fill="currentColor" /> {product.approvedReviewCount}
            </span>
          ) : !isOutOfStock && (
            <span className="storefront-product-card__stock-tag">
              <CheckCircle2 size={12} /> In stock
            </span>
          )}
        </div>

        <h2 className="storefront-product-card__title">
          <button type="button" onClick={() => onOpenDetails(product)}>
            {product.name}
          </button>
        </h2>

        <div className="storefront-product-card__pricing">
          <strong className="storefront-product-card__price">
            {priceDisagrees ? text.priceNotShown : money(product.sellingPriceMinor)}
          </strong>
          {hasDiscount && (
            <small className="storefront-product-card__compare-price">
              {money(product.compareAtPriceMinor)}
            </small>
          )}
        </div>

        <div className="storefront-product-card__actions">
          <button
            type="button"
            className={`storefront-product-card__cart-btn ${cartQuantity > 0 ? "is-added" : ""}`}
            disabled={!firstVariant || isOutOfStock}
            onClick={() =>
              hasMultipleVariants
                ? onOpenDetails(product)
                : onAddToCart(product, firstVariant)
            }
          >
            {cartQuantity > 0 ? (
              <>
                <Check size={16} />
                <span>{text.addedToCart} ({cartQuantity})</span>
              </>
            ) : (
              <>
                <ShoppingCart size={16} />
                <span>{hasMultipleVariants ? (text.chooseOption || "Select Option") : text.addToCart}</span>
              </>
            )}
          </button>
          <button
            type="button"
            className="storefront-product-card__chat-btn"
            onClick={onOpenChat}
            aria-label={`Ask AI about ${product.name}`}
            title="Ask AI Shopping Assistant"
          >
            <Sparkles size={16} />
          </button>
        </div>
      </div>
    </ScrollReveal>
  );
}

// The model answers a "which is better" question with a markdown pipe table.
// Rendering it as text shows raw pipes, so it is parsed into real rows here
// rather than pulling in a markdown library for one shape.
function MessageBody({ text }) {
  const blocks = splitMessageBlocks(text);

  if (!blocks.some((block) => block.type === "table" || block.type === "list")) {
    return <p>{text}</p>;
  }

  return (
    <>
      {blocks.map((block, index) =>
        block.type === "text" ? (
          <p key={index}>{block.text}</p>
        ) : block.type === "list" ? (
          // Named products, one per line. Read as a run-on sentence when the
          // lines were collapsed into a paragraph.
          block.ordered ? (
            <ol className="storefront-chat-list" key={index}>
              {block.items.map((item, itemIndex) => (
                <li key={itemIndex}>{item}</li>
              ))}
            </ol>
          ) : (
            <ul className="storefront-chat-list" key={index}>
              {block.items.map((item, itemIndex) => (
                <li key={itemIndex}>{item}</li>
              ))}
            </ul>
          )
        ) : (
          <div className="storefront-chat-table" key={index}>
            <table>
              <thead>
                <tr>
                  {block.head.map((cell, cellIndex) => (
                    <th key={cellIndex}>{cell}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {block.rows.map((row, rowIndex) => (
                  <tr key={rowIndex}>
                    {row.map((cell, cellIndex) =>
                      cellIndex === 0 ? (
                        <th scope="row" key={cellIndex}>{cell}</th>
                      ) : (
                        <td key={cellIndex}>{cell === "-" ? "—" : cell}</td>
                      ),
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ),
      )}
    </>
  );
}

function ChatCatalogCard({ product, isOrderMode, choosingComparison, chatLanguage, cart, onQuickMessage, onAddFromChat, onDecreaseItem, onIncreaseItem }) {
  const text = storefrontText(chatLanguage);
  const variant = product.variants?.[0];
  const selectedItem = cart.find((item) => item.variantId === variant?.id);
  const quantity = selectedItem?.quantity ?? 0;
  const inStock = isAvailable(variant ?? product);
  const imageUrl =
    variantImageUrl(variant) ||
    publicMediaUrl(product.media?.[0]);
  const sellingPriceMinor =
    variant?.sellingPriceMinor ?? product.sellingPriceMinor;

  const cartButton = (
    <button
      type="button"
      className="storefront-chat-catalog-card__cart"
      title={quantity ? text.addedToCart : text.addToCart}
      aria-label={`${quantity ? text.addedToCart : text.addToCart}: ${product.name}`}
      disabled={!inStock}
      onClick={() => onQuickMessage(`I want to order ${product.name}`)}
    >
      {quantity ? <Check size={14} /> : <ShoppingCart size={14} />}
    </button>
  );

  if (!isOrderMode) {
    return (
      <Reveal as="article" className={`storefront-chat-catalog-card ${quantity ? "is-selected" : ""}`}>
        {cartButton}
        <div className="storefront-chat-catalog-card__image">
          {imageUrl ? <img src={imageUrl} alt={product.name} /> : <Package size={28} />}
        </div>
        <div className="storefront-chat-catalog-card__details">
          <strong>{product.name}</strong>
          <span>{money(sellingPriceMinor)}</span>
          <small>{inStock ? "In stock" : "Out of stock"}</small>
        </div>
        <button
          type="button"
          onClick={() => onQuickMessage(
            choosingComparison ? `${text.compareThis} · ${product.name}` : `Tell me about ${product.name}`,
            product.id,
          )}
        >
          {choosingComparison ? text.compareThis : text.viewDetails}
        </button>
      </Reveal>
    );
  }

  return (
    <Reveal as="article" className={`storefront-chat-catalog-card ${quantity ? "is-selected" : ""}`}>
      <div className="storefront-chat-catalog-card__image">
        {imageUrl ? <img src={imageUrl} alt={product.name} /> : <Package size={28} />}
      </div>
      <div className="storefront-chat-catalog-card__details">
        <strong>{product.name}</strong>
        <span>{money(sellingPriceMinor)}</span>
        <small>{inStock ? "In stock" : "Out of stock"}</small>
      </div>
      {quantity === 0 ? (
        <button
          className="storefront-chat-catalog-card__select"
          type="button"
          disabled={!variant || !inStock}
          onClick={() => onAddFromChat(product, variant)}
        >
          <Plus size={14} /> {inStock ? "Add" : "Out of stock"}
        </button>
      ) : null}
      {!quantity && (
        <button
          type="button"
          className="storefront-chat-catalog-card__details-link"
          onClick={() => onQuickMessage(`Tell me about ${product.name}`, product.id)}
        >
          {text.viewDetails}
        </button>
      )}
      {quantity ? (
        <>
          <span className="storefront-chat-catalog-card__added">
            <Check size={13} /> {text.addedToCart}
          </span>
          <div className="storefront-chat-catalog-card__quantity" aria-label={`Quantity for ${product.name}`}>
            <button type="button" aria-label={`Remove one ${product.name}`} onClick={() => onDecreaseItem(variant.id)}>-</button>
            <strong>{quantity}</strong>
            <button type="button" aria-label={`Add one ${product.name}`} disabled={quantity >= MAX_CART_QUANTITY} onClick={() => onIncreaseItem(variant.id)}>+</button>
          </div>
        </>
      ) : null}
    </Reveal>
  );
}

function ReviewStars({ rating = 0, size = 14 }) {
  const roundedRating = Math.round(Number(rating) || 0);
  return (
    <span className="chat-reviews__stars" aria-label={`${rating} out of 5 stars`}>
      {Array.from({ length: 5 }, (_, index) => (
        <Star
          key={index}
          size={size}
          fill={index < roundedRating ? "currentColor" : "none"}
        />
      ))}
    </span>
  );
}

function reviewInitials(name = "Customer") {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0])
    .join("")
    .toUpperCase();
}

function reviewDate(value) {
  if (!value) return "Verified purchase";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Verified purchase"
    : date.toLocaleDateString("en-LK", {
        year: "numeric",
        month: "short",
        day: "numeric",
      });
}

function ChatReviewCards({ reviews = [], limit = 6 }) {
  const visibleReviews = reviews.slice(0, limit);

  return (
    <>
      {visibleReviews.map((review) => (
        <article className="chat-review-card" key={review.id}>
          <header>
            <span className="chat-review-card__avatar">
              {reviewInitials(review.customerName)}
            </span>
            <div>
              <strong>{review.customerName || "Customer"}</strong>
              {review.verifiedPurchase && (
                <small><ShieldCheck size={12} /> Verified purchase</small>
              )}
            </div>
            <ReviewStars rating={review.rating} size={13} />
          </header>
          <p>{review.reviewText || "The customer left a rating for this product."}</p>
          {review.media?.some((item) => publicMediaUrl(item)) && (
            <div className="chat-review-card__media">
              {review.media
                .filter((item) => publicMediaUrl(item))
                .slice(0, 4)
                .map((item, index) => (
                  <a
                    href={publicMediaUrl(item)}
                    target="_blank"
                    rel="noopener noreferrer"
                    key={`${review.id}-media-${index}`}
                    aria-label={`Open review image ${index + 1}`}
                  >
                    <img src={publicMediaUrl(item)} alt="Customer review" loading="lazy" />
                  </a>
                ))}
            </div>
          )}
          <time>{reviewDate(review.createdAt)}</time>
        </article>
      ))}
      {visibleReviews.length === 0 && (
        <p className="chat-reviews__empty">No approved product reviews yet.</p>
      )}
    </>
  );
}

function ChatCartLines({
  lines = [],
  chatLanguage,
  onDecreaseItem,
  onIncreaseItem,
  onRemoveItem,
}) {
  const text = storefrontText(chatLanguage);
  // Read-only is the default. At the final confirmation the totals have
  // already been quoted with delivery, and an edit there would submit an order
  // that does not match the figures the customer just agreed to.
  const isEditable = Boolean(onIncreaseItem);
  const subtotal = lines.reduce(
    (total, line) => total + (line.lineTotalMinor || 0),
    0,
  );

  return (
    <div className="storefront-chat-cart">
      <ul>
        {lines.map((line) => (
          <li key={line.variantId}>
            <span className="storefront-chat-cart__image">
              {line.imageUrl ? (
                <img src={line.imageUrl} alt="" />
              ) : (
                <Package size={18} />
              )}
            </span>
            <span className="storefront-chat-cart__name">
              <strong>{line.productName}</strong>
              {line.size ? <small>{line.size}</small> : null}
            </span>
            {isEditable ? (
              <span className="storefront-chat-cart__quantity">
                <button
                  type="button"
                  aria-label={`Remove one ${line.productName}`}
                  onClick={() => onDecreaseItem(line.variantId)}
                >
                  -
                </button>
                <b>{line.quantity}</b>
                <button
                  type="button"
                  aria-label={`Add one ${line.productName}`}
                  disabled={line.quantity >= MAX_CART_QUANTITY}
                  onClick={() => onIncreaseItem(line.variantId)}
                >
                  +
                </button>
              </span>
            ) : (
              <span className="storefront-chat-cart__fixed-quantity">
                × {line.quantity}
              </span>
            )}
            <strong className="storefront-chat-cart__total">
              {money(line.lineTotalMinor)}
            </strong>
            {isEditable && (
              <button
                type="button"
                className="storefront-chat-cart__remove"
                aria-label={`Remove ${line.productName}`}
                onClick={() => onRemoveItem(line.variantId)}
              >
                <Trash2 size={14} />
              </button>
            )}
          </li>
        ))}
      </ul>
      <div className="storefront-chat-cart__subtotal">
        <span>{text.itemsTotal}</span>
        <strong>{money(subtotal)}</strong>
      </div>
    </div>
  );
}

function VariantGallery({ product, chatLanguage, onChoose, selectedId }) {
  const text = storefrontText(chatLanguage);
  const shown = (product?.variants || []).filter(variantImageUrl);

  // Nothing to add when the seller photographed the product but not each
  // option - the main gallery already shows those pictures.
  if (shown.length === 0) return null;

  return (
    <div className="storefront-variant-gallery">
      <small>{text.chooseOption}</small>
      <div>
        {shown.map((variant) => {
          const inStock = isAvailable(variant);

          return (
            <button
              type="button"
              key={variant.id}
              className={variant.id === selectedId ? "is-selected" : ""}
              aria-pressed={variant.id === selectedId}
              disabled={!inStock || !onChoose}
              onClick={() => onChoose?.(variant)}
            >
              <span>
                <img
                  src={variantImageUrl(variant)}
                  alt={variant.size || variant.sku}
                  loading="lazy"
                />
              </span>
              <strong>{variant.size || variant.sku}</strong>
              <small>
                {inStock ? "In stock" : "Out of stock"}
              </small>
            </button>
          );
        })}
      </div>
    </div>
  );
}

function ChatProductDetails({ product, reviews = [], summary, chatLanguage, onChooseVariant }) {
  const mediaUrls = productMediaUrls(product);
  const text = storefrontText(chatLanguage);

  const variantPrices = (product?.variants || [])
    .map((variant) => variant.sellingPriceMinor)
    .filter((price) => price > 0);
  const lowestPrice = variantPrices.length
    ? Math.min(...variantPrices)
    : product?.sellingPriceMinor;
  // Variants can be priced differently, so a single figure would be wrong for
  // some of them. "From X" is honest; the exact price follows on selection.
  const pricesDiffer = new Set(variantPrices).size > 1;
  const specs = [
    product?.warrantyPeriodMonths > 0 && [
      text.specWarranty,
      `${product.warrantyPeriodMonths} months`,
    ],
    product?.productSize && [text.specSize, product.productSize],
    [text.specAvailability, availabilityText(product)],
  ].filter(Boolean);

  return (
    <section className="chat-product-details" aria-label={`Details for ${product?.name || "product"}`}>
      <header className="chat-product-details__header">
        <span className="chat-product-details__eyebrow">
          {product?.categoryName || product?.brand || "Product"}
        </span>
        <strong className="chat-product-details__name">{product?.name}</strong>
        <span className="chat-product-details__price">
          <b>
            {pricesDiffer ? `${text.priceFrom} ` : ""}
            {money(lowestPrice)}
          </b>
          {product?.compareAtPriceMinor > (product?.sellingPriceMinor || 0) && (
            <small>{money(product.compareAtPriceMinor)}</small>
          )}
        </span>
        <dl className="chat-product-details__specs">
          {specs.map(([label, value]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
        {(product?.description || product?.aiDescription) && (
          <p className="chat-product-details__description">
            {product.description || product.aiDescription}
          </p>
        )}
      </header>

      <div className="chat-product-details__gallery">
        {mediaUrls.slice(0, 6).map((url, index) => (
          <a
            href={url}
            target="_blank"
            rel="noopener noreferrer"
            key={url}
            aria-label={`Open ${product?.name || "product"} photo ${index + 1}`}
          >
            <img src={url} alt={`${product?.name || "Product"} view ${index + 1}`} loading="lazy" />
          </a>
        ))}
        {mediaUrls.length === 0 && (
          <span className="chat-product-details__no-photo"><Package size={34} /> {text.noProductPhotos}</span>
        )}
      </div>

      <VariantGallery
        product={product}
        chatLanguage={chatLanguage}
        onChoose={onChooseVariant}
      />

      {/* A heading, an empty star row and "no reviews yet" is three lines
          telling the customer nothing. With none to show, the photos are the
          answer. */}
      {reviews.length > 0 && (
        <>
          <div className="chat-product-details__reviews-heading">
            <strong>{text.verifiedReviews}</strong>
            <span>
              <ReviewStars rating={summary?.averageRating} size={13} />
              <b>{Number(summary?.averageRating || 0).toFixed(1)}</b>
              <small>{summary?.reviewCount || 0} reviews</small>
            </span>
          </div>
          <div className="chat-product-details__reviews">
            <ChatReviewCards reviews={reviews} limit={3} />
          </div>
        </>
      )}
    </section>
  );
}

function ChatReviewCollection({
  chatLanguage,
  product,
  reviews,
  summary,
  sellerRating,
  onOpenReviews,
  onAskProduct,
}) {
  const productImage = publicMediaUrl(product?.media?.[0]);

  return (
    <section className="chat-reviews" aria-label={`Reviews for ${product?.name || "product"}`}>
      <header className="chat-reviews__product">
        <span className="chat-reviews__product-image">
          {productImage ? <img src={productImage} alt="" /> : <Package size={28} />}
        </span>
        <div>
          <strong>{product?.name || "Product"}</strong>
          <span className="chat-reviews__rating-line">
            <ReviewStars rating={summary?.averageRating} />
            <b>{Number(summary?.averageRating || 0).toFixed(1)}</b>
            <small>{summary?.reviewCount || 0} reviews</small>
          </span>
        </div>
      </header>

      <div className="chat-reviews__list">
        <ChatReviewCards reviews={reviews} />
      </div>

      <article className="chat-reviews__seller">
        <span className="chat-reviews__seller-avatar">
          {reviewInitials(sellerRating?.businessName || "Seller")}
        </span>
        <div>
          <small>{storefrontText(chatLanguage).sellerRating}</small>
          <strong>{sellerRating?.businessName || "Seller"}</strong>
          <span className="chat-reviews__rating-line">
            <ReviewStars rating={sellerRating?.averageRating} size={13} />
            <b>{Number(sellerRating?.averageRating || 0).toFixed(1)}</b>
            <small>{sellerRating?.reviewCount || 0} ratings</small>
          </span>
          <div className="chat-reviews__tags">
            <span>{storefrontText(chatLanguage).verifiedSeller}</span>
            <span>{storefrontText(chatLanguage).goodService}</span>
            <span>{storefrontText(chatLanguage).reliableOrders}</span>
          </div>
        </div>
      </article>

      <footer>
        <button type="button" onClick={onOpenReviews}>View all reviews</button>
        <button type="button" onClick={onAskProduct}>Ask about this product</button>
      </footer>
    </section>
  );
}

function ChatbotView({
  business,
  cart,
  customer,
  chatState,
  checkoutQuoteRevision,
  checkoutQuoteBasket,
  cartEdited,
  onReviewEditedBasket,
  onRestoreCheckoutBasket,
  chatOrderId,
  chatLanguage,
  messages,
  hasMoreMessages,
  isLoadingOlderMessages,
  onLoadOlderMessages,
  messageText,
  isSending,
  isListening,
  isHoldingVoiceButton,
  voiceTranscript,
  messagesEndRef,
  latestMessageRef,
  paymentMessageRef,
  onMessageTextChange,
  onSendMessage,
  onToggleListening,
  onStartHeldVoiceCommand,
  onFinishHeldVoiceCommand,
  onCancelHeldVoiceCommand,
  onQuickMessage,
  onSendImage,
  attachmentScope,
  onLoadAttachment,
  onAddFromChat,
  onDecreaseItem,
  onIncreaseItem,
  onRemoveItem,
  isDraftOpen,
  onCloseDraft,
  onOpenCheckout,
  onOpenReviews,
}) {
  const text = storefrontText(chatLanguage);
  const listRef = useRef(null);
  const [isAwayFromLatest, setIsAwayFromLatest] = useState(false);
  const { quote, actionable: currentQuote, mismatch, canRestore } = checkoutQuoteControls(
    messages, chatState, checkoutQuoteRevision, checkoutQuoteBasket, cart, cartEdited,
  );
  function sendQuoteAction(command, message) {
    if (!currentQuote || message !== currentQuote) return;
    return onQuickMessage(command, undefined, checkoutButtonOptions(command, message));
  }
  const paymentMessage = chatState === "completed" && chatOrderId &&
    !messages.some((message) => message.closedPaymentOrderId === chatOrderId) &&
    messages.findLast((message) => message.paymentRequest?.orderId === chatOrderId);

  // Reading back through a long conversation, the way down is otherwise a lot
  // of scrolling - and new replies arrive while they read.
  function trackScrollPosition(event) {
    const list = event.currentTarget;
    const distanceFromBottom =
      list.scrollHeight - list.scrollTop - list.clientHeight;

    setIsAwayFromLatest(distanceFromBottom > 240);
  }

  // The editable panel reads the live browser cart, not the summary frozen
  // into the message, so quantities change as the customer adjusts them. The
  // next message uploads this cart, which is what makes the edit stick.
  const cartLines = cart.map((item) => ({
    ...item,
    lineTotalMinor: (item.sellingPriceMinor || 0) * item.quantity,
  }));

  function handleVoiceButtonClick() {
    onToggleListening?.();
  }

  return (
    <Reveal effect="fade" className="storefront-page storefront-chat-page">
      <section className="storefront-chat-panel">
        <div
          className="storefront-chat-messages"
          aria-live="polite"
          ref={listRef}
          onScroll={trackScrollPosition}
        >
          {hasMoreMessages && (
            <button
              className="storefront-chat-history-button"
              type="button"
              onClick={onLoadOlderMessages}
              disabled={isLoadingOlderMessages}
            >
              {isLoadingOlderMessages ? "Loading..." : "Show more history"}
            </button>
          )}
          {messages.map((message, index) => (
            <Reveal effect="message" play={index === messages.length - 1}
              className={`storefront-chat-message storefront-chat-message--${message.role}`}
              key={message.paymentRequest
                ? `payment-request:${message.paymentRequest.orderId}`
                : message.privateAttachment?.id || message.id || `${message.role}-${index}`}
              ref={index === messages.length - 1 ? latestMessageRef : undefined}
            >
              <span className="storefront-chat-message__avatar">
                {message.role === "assistant" ? (
                  <Bot size={18} />
                ) : message.role === "seller" ? (
                  <Headset size={18} />
                ) : (
                  <UserRound size={18} />
                )}
              </span>
              <div className="storefront-chat-message__content" ref={message === paymentMessage ? paymentMessageRef : undefined}>
                {message.privateAttachment ? attachmentScope && (
                  <PrivateChatAttachment
                    key={`${attachmentScope}:${message.privateAttachment.id}`}
                    className="storefront-chat-message__image"
                    alt={text.sentImage}
                    loadLink={(signal) => onLoadAttachment(message.privateAttachment, signal)}
                  />
                ) : message.imageUrl && (
                  <a
                    className="storefront-chat-message__image"
                    href={message.imageUrl}
                    target="_blank"
                    rel="noreferrer"
                  >
                    <img src={message.imageUrl} alt={text.sentImage} />
                  </a>
                )}
                {message.text && <MessageBody text={message.text} />}
                {message === paymentMessage && (
                  <ChatPaymentForm
                    key={`${attachmentScope}:${chatOrderId}`}
                    paymentRequest={message.paymentRequest}
                    text={text}
                    isSending={isSending}
                    onSendImage={onSendImage}
                  />
                )}

                {/* Only under the newest reply: older chips would stack up and
                    keep offering actions that no longer make sense. */}
                {message.role === "assistant"
                  && index === messages.length - 1
                  && (message.suggestions || []).length > 0 && (
                  <div className="storefront-chat-suggestions">
                    {message.suggestions
                      .filter((id) => CHAT_SUGGESTIONS[id]
                        && (!["confirm-order", "change-order"].includes(id) || message === currentQuote))
                      .map((id) => (
                        <button
                          key={id}
                          type="button"
                          disabled={isSending}
                          onClick={() => (["confirm-order", "change-order"].includes(id)
                            ? sendQuoteAction(CHAT_SUGGESTIONS[id].message, message)
                            : onQuickMessage(CHAT_SUGGESTIONS[id].message))}
                        >
                          {text[CHAT_SUGGESTIONS[id].labelKey]}
                        </button>
                      ))}
                  </div>
                )}


                {message.role === "assistant" &&
                  [
                    "show-catalog",
                    "start-order",
                    "start-another-order",
                    "show-category",
                    "choose-comparison",
                    "suggest-alternatives",
                  ].includes(message.action) &&
                  message.products?.length > 0 && (
                    <div className="storefront-chat-catalog">
                      {message.products.map((product) => (
                        <ChatCatalogCard
                          key={product.id}
                          product={product}
                          chatLanguage={chatLanguage}
                          choosingComparison={message.action === "choose-comparison" && index === messages.length - 1}
                          isOrderMode={[
                            "start-order",
                            "start-another-order",
                          ].includes(message.action)}
                          cart={cart}
                          onQuickMessage={onQuickMessage}
                          onAddFromChat={onAddFromChat}
                          onDecreaseItem={onDecreaseItem}
                          onIncreaseItem={onIncreaseItem}
                        />
                      ))}
                    </div>
                  )}

                {message.role === "assistant" &&
                  message.categories?.length > 0 && (
                    <div className="storefront-chat-categories">
                      {message.categories.map((category) => (
                        <button
                          key={category}
                          type="button"
                          onClick={() => onQuickMessage(category)}
                          disabled={isSending}
                        >
                          {category}
                        </button>
                      ))}
                    </div>
                  )}

                {message.role === "assistant" &&
                  message.action === "select-variant" &&
                  message.product?.variants?.length > 0 && (
                    <div className="storefront-chat-variants">
                      <small>{text.chooseOption}</small>
                      <div className="storefront-chat-variants__list">
                        {message.product.variants.map((variant) => {
                          const variantImage =
                            variantImageUrl(variant) ||
                            publicMediaUrl(message.product.media?.[0]);
                          const inStock = isAvailable(variant);

                          return (
                            <button
                              key={variant.id}
                              type="button"
                              className="storefront-chat-variant"
                              disabled={isSending || !inStock}
                              onClick={() => onQuickMessage(variant.size)}
                            >
                              <span className="storefront-chat-variant__image">
                                {variantImage ? (
                                  <img src={variantImage} alt={variant.size} />
                                ) : (
                                  <Package size={20} />
                                )}
                              </span>
                              <strong>{variant.size}</strong>
                              <small>
                                {inStock
                                  ? "In stock"
                                  : "Out of stock"}
                              </small>
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  )}

                {message.role === "assistant" &&
                  message.action === "show-product" &&
                  message.product && (
                    <div className="storefront-chat-product-decision">
                      <ChatProductDetails
                        chatLanguage={chatLanguage}
                        product={message.product}
                        reviews={message.reviews || []}
                        summary={message.reviewSummary}
                        onChooseVariant={(variant) =>
                          onQuickMessage(
                            `I want to order ${message.product.name} ${variant.size || variant.sku}`,
                          )
                        }
                      />

                      <div className="storefront-chat-product-decision__actions">
                        <button
                          type="button"
                          onClick={() =>
                            onQuickMessage(`I want to order ${message.product.name}`)
                          }
                          disabled={isSending}
                        >
                          <ShoppingCart size={14} /> {text.orderThisProduct}
                        </button>
                        <button
                          type="button"
                          disabled={isSending}
                          onClick={() =>
                            onQuickMessage(
                              `I want to order ${message.product.name}`,
                            )
                          }
                        >
                          <Plus size={14} /> {text.addToCart}
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            onQuickMessage(
                              `Show similar products to ${message.product.name}`,
                            )
                          }
                          disabled={isSending}
                        >
                          {text.compareSimilar}
                        </button>
                      </div>

                      {message.products?.length > 0 && (
                        <div className="storefront-chat-product-decision__related">
                          <small>{text.youMayAlsoLike}</small>
                          <div className="storefront-chat-catalog">
                            {message.products.map((product) => (
                              <ChatCatalogCard
                                key={product.id}
                                product={product}
                          chatLanguage={chatLanguage}
                                isOrderMode={false}
                                cart={cart}
                                onQuickMessage={onQuickMessage}
                                onAddFromChat={onAddFromChat}
                                onDecreaseItem={onDecreaseItem}
                                onIncreaseItem={onIncreaseItem}
                              />
                            ))}
                          </div>
                        </div>
                      )}
                    </div>
                  )}

                {message.role === "assistant" &&
                  message.action === "show-reviews" && (
                    <ChatReviewCollection
                      chatLanguage={chatLanguage}
                      product={message.product}
                      reviews={message.reviews || []}
                      summary={message.reviewSummary}
                      sellerRating={message.sellerRating}
                      onOpenReviews={onOpenReviews}
                      onAskProduct={() =>
                        onQuickMessage(`Tell me more about ${message.product?.name || "this product"}`, message.product?.id)
                      }
                    />
                  )}

                {message.role === "assistant" &&
                  ["collect-name", "show-cart"].includes(message.action) &&
                  cart.length > 0 && (
                    <div className="storefront-chat-cart-review">
                      <header>
                        <strong>{text.reviewYourItems}</strong>
                        <span>
                          {cartLines.reduce(
                            (total, line) => total + line.quantity,
                            0,
                          )}
                        </span>
                      </header>
                      <ChatCartLines
                        lines={cartLines}
                        chatLanguage={chatLanguage}
                        onDecreaseItem={onDecreaseItem}
                        onIncreaseItem={onIncreaseItem}
                        onRemoveItem={onRemoveItem}
                      />
                      <small>{text.deliveryAddedLater}</small>
                      {/* Only while still shopping. Mid-checkout the next
                          question is already on screen, and a second way to
                          start what has started is just a wrong turn. */}
                      {chatState === "browsing" && (
                        <PressButton
                          type="button"
                          className="storefront-chat-cart-review__checkout"
                          disabled={isSending}
                          onClick={() => onQuickMessage("that is everything")}
                        >
                          <ShoppingCart size={15} /> {text.checkout}
                        </PressButton>
                      )}
                    </div>
                  )}

                {message.role === "assistant" &&
                  message.action === "confirm-order" && (
                    <div className="storefront-chat-confirmation">
                      <strong>{message === currentQuote ? "Confirm order before submission"
                        : message === quote ? "Saved checkout quote" : "Previous checkout summary"}</strong>
                      <ChatCartLines
                        lines={message.cartSummary || []}
                        chatLanguage={chatLanguage}
                      />
                      <div className="storefront-chat-confirmation__customer">
                        <span>{message.customerDraft?.name}</span>
                        <span>{message.customerDraft?.phoneNumber}</span>
                        <span>
                          {[
                            message.customerDraft?.address?.line1,
                            message.customerDraft?.address?.city,
                            message.customerDraft?.address?.district,
                          ]
                            .filter(Boolean)
                            .join(", ")}
                        </span>
                      </div>
                      {message === quote && mismatch && (
                        <div>
                          <p>Your edits don’t match this saved quote. Reviewing or restoring the basket won’t place an order.</p>
                          <div className="storefront-chat-confirmation__actions">
                            <button type="button" disabled={isSending} onClick={onReviewEditedBasket}>
                              Review my edited basket
                            </button>
                            {canRestore && (
                              <button type="button" disabled={isSending} onClick={() => onRestoreCheckoutBasket(message)}>
                                Replace my edits with the saved basket
                              </button>
                            )}
                          </div>
                        </div>
                      )}
                      {message === currentQuote && (
                        <div className="storefront-chat-confirmation__actions">
                          <button
                            type="button"
                            onClick={() => sendQuoteAction("change order", message)}
                            disabled={isSending}
                          >
                            Change details
                          </button>
                          <button
                            type="button"
                            onClick={() => sendQuoteAction("confirm order", message)}
                            disabled={isSending}
                          >
                            <Check size={15} /> Confirm order
                          </button>
                        </div>
                      )}
                    </div>
                  )}
              </div>
            </Reveal>
          ))}

          {isSending && (
            <Reveal effect="message" className="storefront-chat-message storefront-chat-message--assistant">
              <span className="storefront-chat-message__avatar">
                <Bot size={18} />
              </span>
              <div
                className="storefront-typing"
                aria-label="Assistant is typing"
              >
                <i />
                <i />
                <i />
              </div>
            </Reveal>
          )}
          <div ref={messagesEndRef} />
        </div>

        <div className="storefront-chat-composer">
          <form className="storefront-chat-input" onSubmit={onSendMessage}>
          <button
            className={`storefront-chat-input__voice ${isListening || isHoldingVoiceButton ? "is-listening" : ""}`}
            type="button"
            onClick={handleVoiceButtonClick}
            onPointerDown={onStartHeldVoiceCommand}
            onPointerUp={onFinishHeldVoiceCommand}
            onPointerLeave={onCancelHeldVoiceCommand}
            onPointerCancel={onCancelHeldVoiceCommand}
            disabled={isSending}
            aria-label={isListening || isHoldingVoiceButton ? "Stop voice input" : "Use voice input"}
            aria-pressed={isListening || isHoldingVoiceButton}
            title="Click to toggle. Press and hold to speak."
          >
            {isListening ? <MicOff size={18} /> : <Mic size={18} />}
          </button>
          <label
            className="storefront-chat-input__attach"
            title={text.attachImage}
            aria-label={text.attachImage}
          >
            <Paperclip size={18} />
            <input
              type="file"
              accept="image/*"
              disabled={isSending}
              onChange={(event) => {
                const [file] = event.target.files || [];
                // Reset so choosing the same file twice still fires onChange.
                event.target.value = "";
                if (file) onSendImage?.(file);
              }}
            />
          </label>
          <input
            value={messageText}
            onChange={(event) => onMessageTextChange(event.target.value)}
            placeholder={text.typeMessage}
            aria-label="Chat message"
            disabled={isSending}
            autoComplete="off"
          />
          <PressButton
            className="storefront-chat-input__send"
            type="submit"
            disabled={isSending || !messageText.trim()}
            aria-label="Send message"
          >
            <Send size={20} />
          </PressButton>
          </form>
        </div>

        {/* Inside the panel. As a sibling of it the button was positioned
            against the chat PAGE, whose right-hand column is the draft, so on
            a desktop it appeared over the draft instead of the conversation. */}
        {isAwayFromLatest && (
          <button
            type="button"
            className="storefront-chat-jump"
            aria-label={text.jumpToLatest}
            title={text.jumpToLatest}
            onClick={() =>
              listRef.current?.scrollTo({
                top: listRef.current.scrollHeight,
                behavior: "smooth",
              })
            }
          >
            <ChevronDown size={20} />
          </button>
        )}
      </section>

      {(isListening || isHoldingVoiceButton) && (
        <Reveal effect="fade" className="storefront-voice-overlay" aria-live="polite">
          <div className="storefront-voice-overlay__orb"><Mic aria-hidden="true" /></div>
          <p className="storefront-voice-overlay__label">{text.listening}</p>
          <p className="storefront-voice-overlay__transcript">
            {voiceTranscript || text.speakYourMessage}
          </p>
          <p className="storefront-voice-overlay__hint">{text.releaseToFinish}</p>
        </Reveal>
      )}

      {isDraftOpen && (
        <button
          className="storefront-draft-backdrop"
          type="button"
          aria-label={text.close}
          onClick={onCloseDraft}
        />
      )}

      <aside className={`storefront-draft ${isDraftOpen ? "is-open" : ""}`}>
        <button
          type="button"
          className="storefront-draft__close"
          onClick={onCloseDraft}
          aria-label={text.close}
        >
          <X size={18} />
        </button>


        <section>
          <h3>{text.productsAndQuantity}</h3>
          <div className="storefront-draft__items">
            {cart.map((item) => (
              <article key={item.variantId}>
                <div className="storefront-draft__item-image">
                  {item.imageUrl ? (
                    <img src={item.imageUrl} alt="" />
                  ) : (
                    <Package size={22} />
                  )}
                </div>
                <div className="storefront-draft__item-details">
                  <strong>{item.productName}</strong>
                  <span>
                    Qty: {item.quantity}
                    {item.size ? ` · ${item.size}` : ""}
                  </span>
                  <small>{money(item.sellingPriceMinor * item.quantity)}</small>
                </div>
                <button
                  type="button"
                  onClick={() => onRemoveItem(item.variantId)}
                  aria-label={`Remove ${item.productName}`}
                >
                  <Trash2 size={16} />
                </button>
              </article>
            ))}
            {cart.length === 0 && <p>{text.noProductsSelected}</p>}
          </div>
        </section>

        <section>
          <h3>{text.customerDetails}</h3>
          <DraftField label={text.customerName} value={customer.name} />
          <DraftField label={text.phoneNo} value={customer.phoneNumber} />
          {customer.secondaryPhoneNumber && (
            <DraftField
              label={text.secondPhoneNo}
              value={customer.secondaryPhoneNumber}
            />
          )}
          <DraftField
            label={text.address}
            value={[
              customer.address.line1,
              customer.address.city,
              customer.address.district,
            ]
              .filter(Boolean)
              .join(", ")}
          />
        </section>

        <div className="storefront-draft__bottom">
          <section>
            <h3>{text.status}</h3>
            <div
              className={`storefront-draft__status ${cart.length ? "is-active" : ""}`}
            >
              <span />{" "}
              {chatState === "awaiting-confirmation"
                ? text.awaitingConfirmation
                : chatState.startsWith("collecting-")
                  ? text.collectingDetails
                  : cart.length
                    ? text.readyToOrder
                    : text.waitingForSelection}
            </div>
          </section>
          <button
            type="button"
            disabled={cart.length === 0}
            onClick={onOpenCheckout}
          >
            Continue to checkout <Check size={17} />
          </button>
          <small>{text.orderingFrom} {business.name}</small>
        </div>
      </aside>
    </Reveal>
  );
}

function DraftField({ label, value }) {
  return (
    <div className="storefront-draft__field">
      <span>{label}</span>
      <strong className={value ? "" : "is-empty"}>
        {value || "Awaiting input…"}
      </strong>
    </div>
  );
}

function ContactView({ business, chatLanguage, copiedField, onCopyContact }) {
  const text = storefrontText(chatLanguage);
  const phone = business.phone || text.notProvided;
  const email = business.email || text.notProvided;

  return (
    <Reveal effect="fade" className="storefront-page storefront-contact-page">
      <Reveal as="section" className="storefront-contact-hero">
        <h1>
          Welcome to <span>{business.name}</span>
        </h1>
        <p>{text.contactHelp}</p>
      </Reveal>

      <Reveal position={2} className="storefront-contact-grid">
        <ContactCard
          icon={<Phone size={25} />}
          title="Contact No."
          description="Call us directly for assistance with your orders or enquiries."
          value={phone}
          canCopy={Boolean(business.phone)}
          copied={copiedField === "phone"}
          onCopy={() => onCopyContact(business.phone, "phone")}
        />
        <ContactCard
          icon={<Mail size={25} />}
          title="Email"
          description="Drop us an email anytime. The seller will reply as soon as possible."
          value={email}
          canCopy={Boolean(business.email)}
          copied={copiedField === "email"}
          onCopy={() => onCopyContact(business.email, "email")}
        />
      </Reveal>

      <ScrollReveal as="section" position={4} className="storefront-contact-note">
        <Building2 size={22} />
        <div>
          <strong>{business.name}</strong>
          <span>{text.poweredBy}</span>
        </div>
      </ScrollReveal>
    </Reveal>
  );
}

function ContactCard({
  icon,
  title,
  description,
  value,
  canCopy,
  copied,
  onCopy,
}) {
  return (
    <article className="storefront-contact-card">
      <span className="storefront-contact-card__icon">{icon}</span>
      <h2>{title}</h2>
      <p>{description}</p>
      <button type="button" disabled={!canCopy} onClick={onCopy}>
        <strong>{value}</strong>
        {canCopy && (copied ? <Check size={17} /> : <Copy size={16} />)}
      </button>
    </article>
  );
}

function CartDrawer({
  isOpen,
  chatLanguage,
  cart,
  subtotal,
  onClose,
  onUpdateQuantity,
  onCheckout,
}) {
  const text = storefrontText(chatLanguage);

  return (
    <>
      {isOpen && (
        <button
          className="storefront-modal-backdrop"
          type="button"
          aria-label="Close cart"
          onClick={onClose}
        />
      )}
      <aside
        className={`storefront-cart ${isOpen ? "storefront-cart--open" : ""}`}
        aria-hidden={!isOpen}
      >
        <header>
          <div>
            <ShoppingCart size={22} />
            <h2>{text.yourCart}</h2>
            <span>
              {cart.reduce((total, item) => total + item.quantity, 0)}
            </span>
          </div>
          <button type="button" onClick={onClose} aria-label="Close cart">
            <X size={20} />
          </button>
        </header>

        <div className="storefront-cart__items">
          {cart.map((item) => (
            <article key={item.variantId}>
              <div className="storefront-cart__image">
                {item.imageUrl ? (
                  <img src={item.imageUrl} alt="" />
                ) : (
                  <Package size={28} />
                )}
              </div>
              <div className="storefront-cart__details">
                <strong>{item.productName}</strong>
                <span>
                  {item.size ? `${item.size} · ` : ""}
                  {money(item.sellingPriceMinor)}
                </span>
                <div>
                  <button
                    type="button"
                    onClick={() => onUpdateQuantity(item.variantId, -1)}
                  >
                    <Minus size={14} />
                  </button>
                  <strong>{item.quantity}</strong>
                  <button
                    type="button"
                    onClick={() => onUpdateQuantity(item.variantId, 1)}
                  >
                    <Plus size={14} />
                  </button>
                </div>
              </div>
              <button
                type="button"
                onClick={() => onUpdateQuantity(item.variantId, -item.quantity)}
                aria-label={`Remove ${item.productName}`}
              >
                <Trash2 size={16} />
              </button>
            </article>
          ))}
          {cart.length === 0 && (
            <div className="storefront-cart__empty">
              <ShoppingBag size={38} />
              <h3>{text.cartEmpty}</h3>
              <p>{text.cartEmptyHint}</p>
            </div>
          )}
        </div>

        <footer>
          <div>
            <span>{text.subtotal}</span>
            <strong>{money(subtotal)}</strong>
          </div>
          <div>
            <span>{text.total}</span>
            <strong>{money(subtotal)}</strong>
          </div>
          <small>
            {text.deliveryNotice}
          </small>
          <button
            type="button"
            disabled={cart.length === 0}
            onClick={onCheckout}
          >
            {text.checkout} <Check size={18} />
          </button>
        </footer>
      </aside>
    </>
  );
}

function CheckoutModal({
  chatLanguage,
  cart,
  customer,
  subtotal,
  isSending,
  paymentChoice,
  onPaymentChoiceChange,
  onClose,
  onCustomerChange,
  onSubmit,
}) {
  const text = storefrontText(chatLanguage);

  return (
    <div className="storefront-modal-layer" role="presentation">
      <button
        className="storefront-modal-backdrop"
        type="button"
        aria-label="Close checkout"
        onClick={onClose}
      />
      <Reveal as="form" effect="pop" className="storefront-checkout-modal" onSubmit={onSubmit}>
        <header>
          <span>
            <ShoppingBag size={22} />
          </span>
          <div>
            <h2>{text.contactAndDelivery}</h2>
            <p>{text.accurateShipping}</p>
          </div>
          <button type="button" onClick={onClose} aria-label="Close checkout">
            <X size={21} />
          </button>
        </header>

        <div className="storefront-checkout-modal__body">
          <label>
            <span>{text.fullNameRequired}</span>
            <div>
              <UserRound size={17} />
              <input
                name="name"
                value={customer.name}
                onChange={onCustomerChange}
                placeholder={text.yourFullNamePlaceholder}
                required
              />
            </div>
          </label>
          <label>
            <span>{text.phoneRequired}</span>
            <div>
              <Phone size={17} />
              <input
                name="phoneNumber"
                value={customer.phoneNumber}
                onChange={onCustomerChange}
                placeholder="077 123 4567"
                required
              />
            </div>
          </label>
          <label>
            <span>{text.secondPhoneOptional}</span>
            <div>
              <Phone size={17} />
              <input
                name="secondaryPhoneNumber"
                value={customer.secondaryPhoneNumber}
                onChange={onCustomerChange}
                placeholder="071 234 5678"
              />
            </div>
          </label>
          <label className="is-wide">
            <span>{text.streetAddressRequired}</span>
            <div>
              <MapPin size={17} />
              <input
                name="address.line1"
                value={customer.address.line1}
                onChange={onCustomerChange}
                placeholder={text.streetAddressPlaceholder}
                required
              />
            </div>
          </label>
          <label>
            <span>{text.districtRequired}</span>
            <div>
              <MapPin size={17} />
              <select
                name="address.district"
                value={customer.address.district}
                onChange={onCustomerChange}
                required
              >
                <option value="">{text.selectDistrict}</option>
                {SRI_LANKA_DISTRICTS.map((district) => (
                  <option key={district} value={district}>{district}</option>
                ))}
              </select>
            </div>
          </label>
          <label>
            <span>{text.nearestCityRequired}</span>
            <div>
              <Building2 size={17} />
              <input
                name="address.city"
                value={customer.address.city}
                onChange={onCustomerChange}
                placeholder="e.g. Nugegoda"
                required
              />
            </div>
          </label>
          <label>
            <span>{text.emailOptional}</span>
            <div>
              <Mail size={17} />
              <input
                name="email"
                type="email"
                value={customer.email}
                onChange={onCustomerChange}
                placeholder="you@example.com"
              />
            </div>
          </label>
          <label>
            <span>{text.postalCodeOptional}</span>
            <div>
              <Building2 size={17} />
              <input
                name="address.postalCode"
                value={customer.address.postalCode}
                onChange={onCustomerChange}
                placeholder="10250"
              />
            </div>
          </label>
          <label className="is-wide">
            <span>{text.deliveryNoteOptional}</span>
            <div>
              <ClipboardList size={17} />
              <textarea
                name="deliveryNote"
                value={customer.deliveryNote}
                onChange={onCustomerChange}
                placeholder={text.deliveryNotePlaceholder}
                rows="2"
              />
            </div>
          </label>
        </div>

        <div className="storefront-checkout-payment">
          <strong>{text.paymentMethod}</strong>
          <div>
            {[
              ["cod", text.payCod, text.payCodHint],
              ["bank-full", text.payBankFull, text.payBankFullHint],
              ["bank-half", text.payBankHalf, text.payBankHalfHint],
            ].map(([value, label, hint]) => (
              <label
                key={value}
                className={paymentChoice === value ? "is-selected" : ""}
              >
                <input
                  type="radio"
                  name="storefront-payment"
                  value={value}
                  checked={paymentChoice === value}
                  onChange={() => onPaymentChoiceChange(value)}
                />
                <span>
                  <strong>{label}</strong>
                  <small>{hint}</small>
                </span>
              </label>
            ))}
          </div>
          {paymentChoice !== "cod" && (
            // Said before the order is placed, not after. The bank details
            // themselves arrive with the confirmation, since publishing them
            // on the storefront would expose them to anyone who loads it.
            <p className="storefront-checkout-payment__notice">
              {text.bankDetailsAfterOrder}
            </p>
          )}
        </div>

        <div className="storefront-checkout-summary">
          <span>
            {cart.reduce((total, item) => total + item.quantity, 0)} {text.items}
          </span>
          <span>
            {text.subtotal}: <strong>{money(subtotal)}</strong>
          </span>
          <small>
            {text.deliveryCalculatedNotice}
          </small>
        </div>

        <footer>
          <span>
            <ShieldCheck size={16} />{" "}
            {/* The reassurance has to match the choice, or it reads as a
                promise about a payment method the customer did not pick. */}
            {paymentChoice === "cod" ? text.secureCod : text.securePrepaid}
          </span>
          <div>
            <button type="button" onClick={onClose}>
              {text.cancel}
            </button>
            <button type="submit" disabled={isSending}>
              {isSending ? "Placing order…" : "Place Order"} <Check size={17} />
            </button>
          </div>
        </footer>
      </Reveal>
    </div>
  );
}

// Keep the original guest credentials available when sending the receipt email.
function OrderSuccess({ business, order, onClose, closeLabel, chatLanguage, chatSession, onOpenAccount }) {
  return <OrderReceipt business={business} order={order} onClose={onClose} closeLabel={closeLabel} chatLanguage={chatLanguage} chatSession={chatSession} onOpenAccount={onOpenAccount} />;
}

function StorefrontReviewCenter({
  chatLanguage,
  orders,
  draft,
  message,
  isSending,
  onChange,
  onSubmit,
  onFilesChange,
}) {
  const selectedOrder = orders.find(
    (order) => order.orderNumber === draft.orderNumber,
  );
  const productItems = selectedOrder?.items || [];

  return (
    <Reveal effect="fade" className="storefront-page storefront-review-center">
      <Reveal as="section" className="storefront-review-center__hero">
        <h1>{storefrontText(chatLanguage).reviewsTitle}</h1>
        <p>{storefrontText(chatLanguage).reviewsSubtitle}</p>
      </Reveal>
      <Reveal as="form" position={2} className="storefront-review-center__form" onSubmit={onSubmit}>
        <h2>{storefrontText(chatLanguage).reviewAnOrder}</h2>
        <label>
          Order
          <select
            value={draft.orderNumber}
            onChange={(event) => onChange((current) => ({
              ...current,
              orderNumber: event.target.value,
              productId: "",
            }))}
            required
          >
            <option value="">Select an order</option>
            {orders.map((order) => (
              <option key={order.id} value={order.orderNumber}>
                {order.orderNumber} ({order.fulfilmentStatus || "processing"})
              </option>
            ))}
          </select>
        </label>
        <label>
          What would you like to review?
          <select
            value={draft.type}
            onChange={(event) => onChange((current) => ({
              ...current,
              type: event.target.value,
              productId: "",
            }))}
          >
            <option value="product">A product</option>
            <option value="seller">The seller</option>
          </select>
        </label>
        {draft.type === "product" && (
          <label>
            Product
            <select
              value={draft.productId}
              onChange={(event) => onChange((current) => ({
                ...current,
                productId: event.target.value,
              }))}
              required
            >
              <option value="">Select a product</option>
              {productItems.map((item) => (
                <option key={item.productId} value={item.productId}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
        )}
        <label>
          Rating
          <select
            value={draft.rating}
            onChange={(event) => onChange((current) => ({
              ...current,
              rating: event.target.value,
            }))}
          >
            <option value="5">★★★★★ Excellent</option>
            <option value="4">★★★★ Good</option>
            <option value="3">★★★ Average</option>
            <option value="2">★★ Poor</option>
            <option value="1">★ Very poor</option>
          </select>
        </label>
        <label>
          Your review
          <textarea
            value={draft.reviewText}
            onChange={(event) => onChange((current) => ({
              ...current,
              reviewText: event.target.value,
            }))}
            placeholder={storefrontText(chatLanguage).experiencePlaceholder}
            rows={5}
            required
          />
        </label>
        <label>
          Review images (optional)
          <input
            type="file"
            accept="image/*"
            multiple
            onChange={onFilesChange}
          />
          <small>{storefrontText(chatLanguage).reviewImagesHint}</small>
        </label>
        <button type="submit" disabled={isSending || orders.length === 0}>
          {isSending ? "Submitting..." : "Submit review"}
        </button>
        {orders.length === 0 && (
          <p className="storefront-review-center__hint">
            Your signed-in delivered orders will appear here.
          </p>
        )}
        {message && <p className="storefront-reviews__success">{message}</p>}
      </Reveal>
    </Reveal>
  );
}

function ProductReviews({
  reviews,
  reviewForm,
  reviewMessage,
  isSending,
  chatLanguage,
  onReviewFormChange,
  onSubmitReview,
}) {
  const text = storefrontText(chatLanguage);

  return (
    <section className="storefront-reviews">
      <div>
        <h2>{text.verifiedReviews}</h2>
        <div className="storefront-reviews__list">
          {reviews.map((review) => (
            <article key={review.id}>
              <header>
                <strong>{review.customerName}</strong>
                <span>
                  <Star size={14} fill="currentColor" /> {review.rating}/5
                </span>
              </header>
              <p>{review.reviewText}</p>
              <small>{text.verifiedPurchase}</small>
            </article>
          ))}
          {reviews.length === 0 && <p>{text.noApprovedReviews}</p>}
        </div>
      </div>
      <form onSubmit={onSubmitReview}>
        <h3>{text.reviewAnOrder}</h3>
        <input
          value={reviewForm.orderNumber}
          onChange={(event) =>
            onReviewFormChange((current) => ({
              ...current,
              orderNumber: event.target.value,
            }))
          }
          placeholder={text.orderNumberPlaceholder}
          required
        />
        <input
          value={reviewForm.phoneNumber}
          onChange={(event) =>
            onReviewFormChange((current) => ({
              ...current,
              phoneNumber: event.target.value,
            }))
          }
          placeholder={text.orderPhonePlaceholder}
          required
        />
        <select
          value={reviewForm.rating}
          onChange={(event) =>
            onReviewFormChange((current) => ({
              ...current,
              rating: event.target.value,
            }))
          }
        >
          <option value="5">{text.rating5}</option>
          <option value="4">{text.rating4}</option>
          <option value="3">{text.rating3}</option>
          <option value="2">{text.rating2}</option>
          <option value="1">{text.rating1}</option>
        </select>
        <textarea
          value={reviewForm.reviewText}
          onChange={(event) =>
            onReviewFormChange((current) => ({
              ...current,
              reviewText: event.target.value,
            }))
          }
          placeholder={text.writeYourReview}
          rows="4"
          required
        />
        <button type="submit" disabled={isSending}>
          {text.submitReview}
        </button>
        {reviewMessage && (
          <p className="storefront-reviews__success">{reviewMessage}</p>
        )}
      </form>
    </section>
  );
}

export default StorefrontPage;
