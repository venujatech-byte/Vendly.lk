import PageLoader from "./PageLoader";
import { Reveal } from "./Motion";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  Bot,
  Languages,
  MessageCircle,
  PhoneCall,
  Search,
  Send,
  Sparkles,
  Trash2,
  UserRound,
  X,
} from "lucide-react";

import {
  getChatAttachmentLink,
  getChatMessages,
  getChatSessions,
  deleteChatSession,
  markChatRead,
  sendSellerMessage,
  setChatAiPaused,
} from "../services/messageService";
import ChatPaymentReport from "./ChatPaymentReport";
import PrivateChatAttachment from "./PrivateChatAttachment";
import { ref, onValue, query, limitToLast } from "firebase/database";
import { rtdb } from "../firebase/firebase";

import "./CustomerMessages.css";

// The customer reads their own language; the seller sees both so they
// know what was actually delivered on their behalf.
const LANGUAGE_NAMES = { en: "English", si: "Sinhala", ta: "Tamil" };

function ShoppingMetrics({ sessions }) {
  const rows = sessions.map((session) => session.shoppingMetrics).filter(Boolean);
  if (!rows.length) return null;
  const total = (key) => rows.reduce((sum, row) => sum + (row[key] || 0), 0);
  const times = rows.flatMap((row) => row.latencyMs || []).sort((a, b) => a - b);
  const orders = total("orders");
  const started = rows.filter((row) => row.checkout).length;
  const cost = total("microUSD") / 1e6;
  const priced = !total("unpriced") && !total("failed");
  return (
    <details className="customer-messages__metrics">
      <summary>Chat performance · {rows.length} loaded chats</summary>
      <dl>
        <dt>Bot replies</dt><dd>{total("turns")}</dd>
        <dt>AI calls / failed</dt><dd>{total("calls")} / {total("failed")}</dd>
        <dt>Reported tokens</dt><dd>{total("tokens").toLocaleString()}</dd>
        <dt>95th percentile reply time</dt><dd>{times[Math.ceil(times.length * 0.95) - 1]} ms</dd>
        <dt>Checkouts completed</dt><dd>{rows.filter((row) => row.orders).length} / {started}</dd>
        <dt>Chats needing seller help</dt><dd>{sessions.filter((s) => s.needsSellerAttention).length}</dd>
        <dt>AI cost per chat</dt><dd>{priced ? `$${(cost / rows.length).toFixed(4)}` : "Unavailable"}</dd>
        <dt>AI cost per order</dt><dd>{priced && orders ? `$${(cost / orders).toFixed(4)}` : "Unavailable"}</dd>
      </dl>
      <small>Estimated USD for text models only. Timing uses up to 30 recent replies per chat.</small>
    </details>
  );
}

function initials(name) {
  return String(name || "Guest")
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0])
    .join("")
    .toUpperCase();
}

function formatTime(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";

  const now = new Date();
  const isToday = date.toDateString() === now.toDateString();
  const yesterday = new Date();
  yesterday.setDate(now.getDate() - 1);
  const isYesterday = date.toDateString() === yesterday.toDateString();

  const timeStr = date.toLocaleTimeString("en-LK", {
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
  });

  if (isToday) return timeStr;
  if (isYesterday) return `Yesterday, ${timeStr}`;
  return date.toLocaleDateString("en-LK", {
    month: "short",
    day: "numeric",
  }) + `, ${timeStr}`;
}

function formatBubbleTime(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleTimeString("en-LK", {
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
  });
}

export default function CustomerMessages({
  businessId,
  onSummaryChange,
  initialSessionId = "",
}) {
  const [sessions, setSessions] = useState([]);
  const [chatCursor, setChatCursor] = useState(null);
  const [hasMoreChats, setHasMoreChats] = useState(false);
  const [isLoadingMoreChats, setIsLoadingMoreChats] = useState(false);
  const [selectedId, setSelectedId] = useState("");
  const [conversation, setConversation] = useState(null);
  const [search, setSearch] = useState("");
  const [reply, setReply] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [isSending, setIsSending] = useState(false);
  const [isUpdatingAi, setIsUpdatingAi] = useState(false);
  const [canVerifyPaymentReports, setCanVerifyPaymentReports] = useState(false);
  const [error, setError] = useState("");

  const messagesContainerRef = useRef(null);
  const sessionsRef = useRef(sessions);
  sessionsRef.current = sessions;
  const selectedIdRef = useRef(selectedId);
  selectedIdRef.current = selectedId;
  const isUserNearBottomRef = useRef(true);
  const lastSelectedIdRef = useRef(selectedId);
  const previousMessagesCountRef = useRef(0);
  const isLoadingOlderRef = useRef(false);
  const conversationCacheRef = useRef(new Map());

  const loadSessions = useCallback(async () => {
    if (!businessId) return;
    try {
      const result = await getChatSessions(businessId);
      const rows = result.sessions;
      setSessions(rows);
      setCanVerifyPaymentReports(result.canVerifyPaymentReports === true);
      setChatCursor(result.nextCursor || null);
      setHasMoreChats(Boolean(result.hasMore));
      onSummaryChange?.({
        count: rows.length,
        unread: rows.reduce((sum, row) => sum + (row.unreadCount || 0), 0),
      });
      setSelectedId((current) =>
        current ||
        (initialSessionId && rows.some((row) => row.id === initialSessionId)
          ? initialSessionId
          : rows[0]?.id || ""),
      );
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setIsLoading(false);
    }
  }, [businessId, initialSessionId, onSummaryChange]);

  async function loadMoreChats() {
    if (!chatCursor || isLoadingMoreChats) return;
    setIsLoadingMoreChats(true);
    try {
      const result = await getChatSessions(businessId, { before: chatCursor });
      setSessions((current) => [...current, ...(result.sessions || [])]);
      setChatCursor(result.nextCursor || null);
      setHasMoreChats(Boolean(result.hasMore));
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setIsLoadingMoreChats(false);
    }
  }

  useEffect(() => {
    if (initialSessionId) setSelectedId(initialSessionId);
  }, [initialSessionId]);

  useEffect(() => {
    loadSessions();
    const interval = setInterval(loadSessions, 20000);
    return () => clearInterval(interval);
  }, [loadSessions]);

  useEffect(() => {
    // Keep a draft scoped to the conversation it was written for.
    setReply("");
    if (!businessId || !selectedId) {
      setConversation(null);
      return;
    }
    // Never retain the previous chat while the new chat is loading. Otherwise
    // the realtime callback can mistake the previous chat's messages for
    // older history and merge two conversations together.
    setConversation(conversationCacheRef.current.get(selectedId) || null);
    markChatRead(businessId, selectedId).catch(() => {});
    setSessions((current) =>
      current.map((item) =>
        item.id === selectedId ? { ...item, unreadCount: 0 } : item,
      ),
    );
  }, [businessId, selectedId]);

  // The backend writes this lightweight RTDB signal whenever a customer or
  // seller message is saved. Refresh the inbox immediately without waiting
  // for the polling interval.
  useEffect(() => {
    if (!businessId) return undefined;

    const activityRef = ref(rtdb, `businessChatActivity/${businessId}`);
    const unsubscribe = onValue(activityRef, (snapshot) => {
      const activity = snapshot.val();
      if (activity?.lastUpdated) loadSessions();
    });

    return () => unsubscribe();
  }, [businessId, loadSessions]);

  function handleScroll(event) {
    const element = event.currentTarget;
    const distanceToBottom = element.scrollHeight - element.scrollTop - element.clientHeight;
    isUserNearBottomRef.current = distanceToBottom < 80;
  }

  // Real-time listener on RTDB for instant message sync with 0 Firestore reads
  useEffect(() => {
    if (!selectedId) return undefined;

    let isListenerActive = true;

    const chatQuery = query(
      ref(rtdb, `chatMessages/${selectedId}`),
      limitToLast(10),
    );
    const unsubscribe = onValue(
      chatQuery,
      (snapshot) => {
        if (!isListenerActive || selectedIdRef.current !== selectedId) return;
        const val = snapshot.val();
        if (!val) {
          setConversation((current) => {
            if (current) return current;
            const sessionMeta = sessionsRef.current.find((s) => s.id === selectedId);
            const emptyConv = {
              session: {
                id: selectedId,
                customer: sessionMeta?.customer,
                orderId: sessionMeta?.orderId,
                state: sessionMeta?.state || "browsing",
                status: sessionMeta?.status || "active",
                aiPaused: sessionMeta?.aiPaused || false,
                needsSellerAttention: sessionMeta?.needsSellerAttention || false,
              },
              messages: [],
              hasMore: false,
            };
            conversationCacheRef.current.set(selectedId, emptyConv);
            return emptyConv;
          });
          return;
        }

        const rtdbMessages = Object.entries(val).map(([id, item]) => ({
          id,
          ...item,
        }));
        rtdbMessages.sort(
          (a, b) => new Date(a.createdAt || 0) - new Date(b.createdAt || 0),
        );

        setConversation((current) => {
          const prev = current?.messages || [];
          // Preserve older messages if user paginated backwards
          const rtdbIds = new Set(rtdbMessages.map((m) => m.id));
          const olderLoaded = prev.filter((m) => !rtdbIds.has(m.id));
          const combined = [...olderLoaded, ...rtdbMessages];
          combined.sort(
            (a, b) => new Date(a.createdAt || 0) - new Date(b.createdAt || 0),
          );

          // If identical messages are already rendered, bail out to avoid re-render and scroll triggers
          if (
            prev.length === combined.length &&
            prev[prev.length - 1]?.id === combined[combined.length - 1]?.id &&
            prev[0]?.id === combined[0]?.id
          ) {
            return current;
          }

          const sessionMeta = sessionsRef.current.find((s) => s.id === selectedId);
          const updated = {
            session: current?.session || {
              id: selectedId,
              customer: sessionMeta?.customer,
              orderId: sessionMeta?.orderId,
              state: sessionMeta?.state || "browsing",
              status: sessionMeta?.status || "active",
              aiPaused: sessionMeta?.aiPaused || false,
              needsSellerAttention: sessionMeta?.needsSellerAttention || false,
            },
            messages: combined,
            hasMore: current?.hasMore ?? (rtdbMessages.length >= 10),
            // Incoming messages must not discard the server's older-page boundary.
            nextCursor: current?.nextCursor || null,
          };
          conversationCacheRef.current.set(selectedId, updated);
          return updated;
        });

        if (rtdbMessages.length > 0) {
          const last = rtdbMessages[rtdbMessages.length - 1];
          setSessions((current) =>
            current.map((item) =>
              item.id === selectedId
                ? {
                    ...item,
                    lastMessage: last.message || last.sellerMessage || item.lastMessage,
                    lastMessageRole: last.role || item.lastMessageRole,
                    lastMessageAt: last.createdAt || item.lastMessageAt,
                  }
                : item,
            ),
          );
        }
      },
      (err) => {
        if (!isListenerActive) return;
        console.error("RTDB onValue error in CustomerMessages:", err);
      },
    );

    return () => {
      isListenerActive = false;
      unsubscribe();
    };
  }, [selectedId]);

  // Reset scroll tracker whenever user switches to a different conversation
  useEffect(() => {
    if (selectedId !== lastSelectedIdRef.current) {
      lastSelectedIdRef.current = selectedId;
      isUserNearBottomRef.current = true;
      previousMessagesCountRef.current = 0;
    }
  }, [selectedId]);

  // User-friendly scrolling: never force-scroll if the user scrolled up to read history
  useEffect(() => {
    const container = messagesContainerRef.current;
    if (!container) return;

    const currentCount = conversation?.messages?.length || 0;
    const prevCount = previousMessagesCountRef.current;
    previousMessagesCountRef.current = currentCount;

    if (isLoadingOlderRef.current) {
      isLoadingOlderRef.current = false;
      return;
    }

    // Initial conversation open: scroll down to the newest message
    if (prevCount === 0 && currentCount > 0) {
      requestAnimationFrame(() => {
        if (messagesContainerRef.current) {
          messagesContainerRef.current.scrollTop = messagesContainerRef.current.scrollHeight;
        }
      });
      return;
    }

    // New incoming message: only auto-scroll if the user is already near the bottom
    if (currentCount > prevCount && isUserNearBottomRef.current) {
      requestAnimationFrame(() => {
        if (messagesContainerRef.current) {
          messagesContainerRef.current.scrollTo({
            top: messagesContainerRef.current.scrollHeight,
            behavior: "smooth",
          });
        }
      });
    }
  }, [conversation?.messages]);

  const listingGaps = useMemo(() => {
    const counts = new Map();
    for (const { listingGap, listingGaps } of sessions) {
      for (const gap of listingGaps?.length ? listingGaps : [listingGap]) {
        if (gap) counts.set(gap, (counts.get(gap) ?? 0) + 1);
      }
    }
    return [...counts].sort((a, b) => b[1] - a[1]);
  }, [sessions]);

  const visibleSessions = useMemo(() => {
    const value = search.trim().toLowerCase();
    if (!value) return sessions;
    return sessions.filter((session) =>
      [session.customer?.name, session.customer?.phoneNumber,
        session.customer?.whatsappNumber && `+${session.customer.whatsappNumber}`, session.lastMessage, session.listingGap, ...(session.listingGaps || [])]
        .some((field) => String(field || "").toLowerCase().includes(value)),
    );
  }, [search, sessions]);

  async function handleSubmit(event) {
    event.preventDefault();
    const message = reply.trim();
    if (!message || !selectedId || isSending) return;
    const sessionId = selectedId;
    setIsSending(true);
    setError("");
    try {
      const savedMessage = await sendSellerMessage(businessId, sessionId, message);
      // A reply may complete after the seller has opened another conversation.
      if (selectedIdRef.current !== sessionId) {
        await loadSessions();
        return;
      }
      isUserNearBottomRef.current = true;
      setConversation((current) => {
        if (!current) return current;
        const exists = (current.messages || []).some((m) => m.id === savedMessage.id);
        return {
          ...current,
          messages: exists ? current.messages : [...(current.messages || []), savedMessage],
        };
      });
      setReply("");
      requestAnimationFrame(() => {
        const container = messagesContainerRef.current;
        if (container) {
          container.scrollTo({ top: container.scrollHeight, behavior: "smooth" });
        }
      });
      await loadSessions();
    } catch (requestError) {
      if (selectedIdRef.current === sessionId) setError(requestError.message);
    } finally {
      setIsSending(false);
    }
  }

  async function handleAiToggle() {
    if (!selectedId || isUpdatingAi) return;
    const sessionId = selectedId;
    const nextPaused = !(
      conversation?.session?.aiPaused ?? selectedSession?.aiPaused
    );
    setIsUpdatingAi(true);
    setError("");
    try {
      await setChatAiPaused(businessId, sessionId, nextPaused);
      // Update the chat that owns the request even if the seller selected another meanwhile.
      const updated = (current) => current?.session?.id === sessionId
        ? { ...current, session: { ...current.session, aiPaused: nextPaused } }
        : current;
      const cached = conversationCacheRef.current.get(sessionId);
      if (cached) conversationCacheRef.current.set(sessionId, updated(cached));
      setConversation(updated);
      setSessions((current) =>
        current.map((session) =>
          session.id === sessionId
            ? { ...session, aiPaused: nextPaused }
            : session,
        ),
      );
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setIsUpdatingAi(false);
    }
  }

  async function handleDeleteChat() {
    if (!selectedId || !window.confirm("Remove this chat from the seller inbox? The customer keeps their messages. The chat returns when they send a new message.")) return;
    const sessionId = selectedId;
    try {
      await deleteChatSession(businessId, sessionId);
      // Evict the removed chat without resetting access to older inbox pages.
      conversationCacheRef.current.delete(sessionId);
      const remaining = sessionsRef.current.filter((session) => session.id !== sessionId);
      setSessions(remaining);
      if (selectedIdRef.current === sessionId) {
        setConversation(null);
        setSelectedId(remaining[0]?.id || "");
      }
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  const selectedSession = sessions.find((session) => session.id === selectedId);
  const customer = conversation?.session?.customer || selectedSession?.customer;
  const channel = conversation?.session?.channel ?? selectedSession?.channel;
  const isWhatsApp = channel === "whatsapp";
  const isMessenger = channel === "messenger";
  const whatsappNumber = customer?.whatsappNumber || selectedSession?.customer?.whatsappNumber;
  const isAiPaused = Boolean(
    conversation?.session?.aiPaused ?? selectedSession?.aiPaused,
  );
  const contactPhone = customer?.phoneNumber || (isWhatsApp && whatsappNumber ? `+${whatsappNumber}` : "");
  const callPhone = String(contactPhone).replace(/[^+\d]/g, "");
  const chatbotLabel = isWhatsApp || isMessenger ? "bot" : "AI";

  if (isLoading && businessId) return <PageLoader label="Loading conversations…" />;

  return (
    <section className={`customer-messages ${selectedId ? "customer-messages--selected" : ""}`}>
      <aside className="customer-messages__sidebar">
        <Reveal className="customer-messages__search-box">
          <div className="customer-messages__search">
            <Search size={15} aria-hidden="true" />
            <input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search conversations..."
            />
            {search && (
              <button
                type="button"
                className="customer-messages__search-clear"
                onClick={() => setSearch("")}
                aria-label="Clear search"
              >
                <X size={14} />
              </button>
            )}
          </div>
        </Reveal>

        <Reveal position={2} className="customer-messages__conversation-list">
          <ShoppingMetrics sessions={sessions} />
          {listingGaps.length > 0 && (
            <details>
              <summary>Unanswered product questions</summary>
              <small>Up to 20 recent gaps per loaded chat. Select a topic to review conversations, then update the product description with verified details.</small>
              {listingGaps.map(([gap, count]) => (
                <button key={gap} type="button" className="customer-messages__conversation" onClick={() => setSearch(gap)}>
                  {gap} ({count})
                </button>
              ))}
            </details>
          )}
          {visibleSessions.map((session) => {
            const isActive = session.id === selectedId;
            return (
              <button
                key={session.id}
                type="button"
                className={`customer-messages__conversation ${isActive ? "is-active" : ""}`}
                onClick={() => setSelectedId(session.id)}
              >
                <span className="customer-messages__avatar">
                  {initials(session.customer?.name)}
                </span>
                <span className="customer-messages__conversation-copy">
                  <span className="customer-messages__conversation-name-row">
                    <strong>{session.customer?.name || "Guest customer"}</strong>
                    <time>{formatTime(session.lastMessageAt)}</time>
                  </span>
                  <small>{session.channel === "whatsapp"
                    ? (session.customer?.whatsappNumber ? `WhatsApp +${session.customer.whatsappNumber}` : "WhatsApp chat")
                    : session.channel === "messenger" ? "Messenger chat" : session.customer?.phoneNumber || "Storefront visitor"}</small>
                  <span className="customer-messages__snippet">{session.lastMessage || "No messages yet"}</span>
                </span>
                {session.unreadCount > 0 && (
                  <span className="customer-messages__unread-badge">{session.unreadCount}</span>
                )}
              </button>
            );
          })}
          {!isLoading && visibleSessions.length === 0 && (
            <div className="customer-messages__empty-sidebar">
              <MessageCircle size={28} />
              <p>No conversations found</p>
            </div>
          )}
          {hasMoreChats && !search.trim() && (
            <button
              className="customer-messages__load-more"
              type="button"
              onClick={loadMoreChats}
              disabled={isLoadingMoreChats}
            >
              {isLoadingMoreChats ? "Loading..." : "Show more chats"}
            </button>
          )}
        </Reveal>
      </aside>

      <div className="customer-messages__chat">
        {selectedId && customer ? (
          <>
            <Reveal as="header" className="customer-messages__header">
              <button
                className="customer-messages__back"
                type="button"
                onClick={() => setSelectedId("")}
                aria-label="Back to conversations"
              >
                <ArrowLeft size={18} />
              </button>

              <div className="customer-messages__header-profile">
                <span className="customer-messages__avatar is-header">
                  {initials(customer.name)}
                </span>
                <div className="customer-messages__header-info">
                  <strong>{customer.name || "Guest customer"}</strong>
                  <span>{isWhatsApp
                    ? (whatsappNumber ? `+${whatsappNumber}` : "WhatsApp chat")
                    : customer.phoneNumber || customer.email || (isMessenger ? "Messenger chat" : "Storefront visitor")}</span>
                </div>
              </div>

              <div className="customer-messages__header-actions">
                <button
                  className={`customer-messages__ai-toggle ${isAiPaused ? "is-paused" : "is-active"}`}
                  type="button"
                  onClick={handleAiToggle}
                  disabled={isUpdatingAi}
                  aria-pressed={!isAiPaused}
                  title={`${isAiPaused ? "Resume" : "Pause"} ${isWhatsApp || isMessenger ? "bot replies" : "AI chatbot responses"}`}
                >
                  <span className={`customer-messages__ai-dot ${isAiPaused ? "is-paused" : "is-active"}`} />
                  <Bot size={14} />
                  <span>{isAiPaused ? "Resume" : "Pause"} {chatbotLabel}</span>
                </button>

                {callPhone && (
                  <a
                    className="customer-messages__call"
                    href={`tel:${callPhone}`}
                    aria-label={`Call ${customer.name || "customer"}`}
                    title={`Call ${contactPhone}`}
                  >
                    <PhoneCall size={14} />
                  </a>
                )}

                <span className="customer-messages__channel">
                  <Sparkles size={13} />
                  <span>{isWhatsApp ? "WhatsApp" : isMessenger ? "Messenger" : "Chatbot"}</span>
                </span>

                <button
                  className="customer-messages__delete"
                  type="button"
                  onClick={handleDeleteChat}
                  title="Delete chat"
                >
                  <Trash2 size={14} />
                  <span>Delete</span>
                </button>
              </div>
            </Reveal>

            <div
              ref={messagesContainerRef}
              onScroll={handleScroll}
              className="customer-messages__messages"
              aria-live="polite"
            >
              {conversation?.hasMore && (
                <button
                  className="customer-messages__load-history"
                  type="button"
                  onClick={async () => {
                    const container = messagesContainerRef.current;
                    const prevScrollHeight = container ? container.scrollHeight : 0;
                    const prevScrollTop = container ? container.scrollTop : 0;
                    isLoadingOlderRef.current = true;
                    try {
                      const earliestId = conversation?.messages?.[0]?.id;
                      const older = await getChatMessages(businessId, selectedId, {
                        // The server cursor tracks key order even when displayed timestamps differ.
                        before: conversation?.nextCursor || earliestId,
                        limit: 10,
                      });
                      setConversation((current) => {
                        const prev = current?.messages || [];
                        const existingIds = new Set(prev.map((m) => m.id));
                        const newOlder = (older.messages || []).filter((m) => !existingIds.has(m.id));
                        const updated = {
                          ...current,
                          messages: [...newOlder, ...prev],
                          nextCursor: older.nextCursor,
                          hasMore: Boolean(older.hasMore),
                        };
                        conversationCacheRef.current.set(selectedId, updated);
                        return updated;
                      });
                      requestAnimationFrame(() => {
                        if (container) {
                          const delta = container.scrollHeight - prevScrollHeight;
                          container.scrollTop = prevScrollTop + delta;
                        }
                      });
                    } catch {
                      isLoadingOlderRef.current = false;
                    }
                  }}
                >
                  Load older messages
                </button>
              )}

              {(conversation?.messages || []).map((message) => {
                const outgoing = ["seller", "assistant"].includes(message.role);
                const isAi = message.role === "assistant";
                return (
                  <Reveal effect="message" play={message === conversation.messages.at(-1)}
                    key={message.id}
                    className={`customer-messages__bubble-row ${outgoing ? "is-outgoing" : "is-incoming"}`}
                  >
                    <article className={`customer-messages__bubble ${outgoing ? "is-outgoing" : "is-incoming"}`}>
                      {outgoing && (
                        <div className="customer-messages__bubble-sender">
                          {isAi ? (
                            <span className="customer-messages__role-tag is-ai">
                              <Bot size={11} /> AI Assistant
                            </span>
                          ) : (
                            <span className="customer-messages__role-tag is-seller">
                              <UserRound size={11} /> Store Team
                            </span>
                          )}
                        </div>
                      )}

                      {message.metadata?.privateAttachment ? (
                        <PrivateChatAttachment
                          key={`${businessId}:${selectedId}:${message.metadata.privateAttachment.id}`}
                          className="customer-messages__image"
                          alt="Sent attachment"
                          loadLink={(signal) => getChatAttachmentLink(
                            businessId, selectedId, message.metadata.privateAttachment, signal,
                          )}
                        />
                      ) : message.metadata?.imageUrl && (
                        <a
                          className="customer-messages__image"
                          href={message.metadata.imageUrl}
                          target="_blank"
                          rel="noreferrer"
                        >
                          <img src={message.metadata.imageUrl} alt="Sent attachment" />
                        </a>
                      )}

                      <p>{message.sellerMessage || message.message}</p>

                      {canVerifyPaymentReports && message.metadata?.paymentReport && (
                        <ChatPaymentReport
                          key={`${businessId}:${selectedId}:${message.metadata.paymentReport.id}`}
                          businessId={businessId}
                          sessionId={selectedId}
                          summary={message.metadata.paymentReport}
                        />
                      )}

                      {message.metadata?.translated && (
                        <small className="customer-messages__translated">
                          <Languages size={12} aria-hidden="true" />
                          Sent in {LANGUAGE_NAMES[message.metadata.language] || message.metadata.language}:
                          {" "}{message.message}
                        </small>
                      )}

                      <div className="customer-messages__bubble-footer">
                        <time>{formatBubbleTime(message.createdAt)}</time>
                      </div>
                    </article>
                  </Reveal>
                );
              })}
            </div>

            <footer className="customer-messages__composer-footer">
              <form className="customer-messages__composer" onSubmit={handleSubmit}>
                <input
                  value={reply}
                  onChange={(event) => setReply(event.target.value)}
                  placeholder={isWhatsApp ? "Reply on WhatsApp..." : "Type a reply to customer..."}
                  aria-label="Reply message"
                />
                <button
                  type="submit"
                  disabled={!reply.trim() || isSending}
                  aria-label="Send reply"
                >
                  <Send size={16} />
                </button>
              </form>
            </footer>
          </>
        ) : (
          <div className="customer-messages__placeholder">
            <div className="customer-messages__placeholder-icon">
              <MessageCircle size={36} />
            </div>
            <strong>Select a conversation</strong>
            <span>Customer chatbot messages and inquiries will appear here.</span>
          </div>
        )}
        {error && <p className="customer-messages__error" role="alert">{error}</p>}
      </div>
    </section>
  );
}
