"use client";

import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  CheckCircle2,
  ChefHat,
  CircleAlert,
  Clock,
  Flame,
  Loader2,
  Menu as MenuIcon,
  Send,
  ShieldCheck,
  ShoppingBag,
  Sparkles,
  Square,
  UtensilsCrossed,
} from "lucide-react";
import CartPanel from "@/components/CartPanel";
import Sidebar from "@/components/Sidebar";
import { DishCard, RestaurantCard } from "@/components/Cards";
import type {
  Cart,
  ChatMessage,
  Confirmation,
  Conversation,
  Dish,
  Order,
  Restaurant,
  StreamTiming,
  ToolTrace,
  User,
} from "@/lib/api";
import { ApiError, api, auth, formatLatency, money, streamChat } from "@/lib/api";

const SUGGESTIONS = [
  "Order something spicy under ₹300 that arrives in 30 minutes, no peanuts, I'm vegetarian.",
  "Get me a light Jain lunch in Mumbai.",
  "Chicken biryani for two.",
  "A vegetarian dinner without dairy under ₹350.",
];

const TOOL_LABEL_FALLBACK: Record<string, string> = {
  search_restaurants: "Searching restaurants...",
  get_menu: "Retrieving menu...",
  add_to_cart: "Checking dietary restrictions and adding dish to cart...",
  view_cart: "Checking your cart...",
  preview_order: "Validating order and totals...",
  place_order: "Placing your confirmed order...",
  track_order: "Tracking your order...",
  cancel_order: "Cancelling your order...",
};

const ACTIVITY_LABELS: Record<string, string> = {
  search_restaurants: "Finding restaurants",
  get_menu: "Loading menu",
  add_to_cart: "Updating your cart",
  view_cart: "Checking your cart",
  preview_order: "Preparing your order",
  place_order: "Placing your order",
  track_order: "Tracking your order",
  cancel_order: "Cancelling your order",
};

function currentActivity(traces: ToolTrace[]): { label: string; active: boolean } {
  for (let i = traces.length - 1; i >= 0; i--) {
    const trace = traces[i];
    if (trace.phase === "start") {
      return { label: ACTIVITY_LABELS[trace.tool] || "Preparing your results", active: true };
    }
  }
  return { label: "Preparing your results", active: false };
}

const CONV_KEY = "twiggy_conversations";
// Bump when server-side restaurant/menu data changes so old cached cards are
// never shown as if they were current results.
const CONV_SCHEMA_VERSION = 2;

function newId() {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

function emptyCart(): Cart {
  return {
    items: [], restaurant: null, subtotal: 0, tax: 0, delivery_fee: 0, discount: 0,
    total: 0, eta_minutes: null, count: 0, warnings: [],
  };
}

export default function HomePage() {
  const router = useRouter();
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<User | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [cart, setCart] = useState<Cart | null>(null);
  const [bannerError, setBannerError] = useState<string | null>(null);
  const [cartNotice, setCartNotice] = useState<string | null>(null);
  const [geminiReady, setGeminiReady] = useState<boolean | null>(null);
  const [busyDish, setBusyDish] = useState<string | null>(null);
  const [showSidebar, setShowSidebar] = useState(false);
  const [showCart, setShowCart] = useState(false);
  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const initialized = useRef(false);
  // Token coalescing: streamed text is buffered and applied at most once per frame.
  const pendingTokenRef = useRef<{ id: string; text: string } | null>(null);
  const flushHandleRef = useRef<number | null>(null);
  const lastScrollRef = useRef(0);

  useEffect(() => {
    if (!cartNotice) return;
    const handle = window.setTimeout(() => setCartNotice(null), 3500);
    return () => window.clearTimeout(handle);
  }, [cartNotice]);

  const refreshCart = useCallback(async () => {
    try {
      const data = await api<{ cart: Cart }>("/api/cart");
      setCart(data.cart);
    } catch {
      /* cart refresh is best-effort; errors are shown on actions */
    }
  }, []);

  useEffect(() => {
    if (initialized.current) return;
    initialized.current = true;
    const t = auth.token();
    if (!t) {
      router.replace("/login");
      return;
    }
    setToken(t);
    setUser(auth.user());
    try {
      const raw = window.localStorage.getItem(CONV_KEY);
      const parsed = raw ? JSON.parse(raw) : null;
      if (
        parsed &&
        !Array.isArray(parsed) &&
        parsed.version === CONV_SCHEMA_VERSION &&
        Array.isArray(parsed.conversations)
      ) {
        const saved: Conversation[] = parsed.conversations;
        if (saved.length) {
          setConversations(saved);
          setActiveId(saved[0].id);
          setMessages(saved[0].messages || []);
        }
      } else if (parsed) {
        // Legacy cache may contain restaurant/menu cards from before a data
        // correction. Drop it so the UI reloads live results.
        window.localStorage.removeItem(CONV_KEY);
      }
    } catch {
      /* ignore corrupt local history */
    }
    api<{ user: User }>("/api/profile", { token: t })
      .then((d) => {
        setUser(d.user);
        auth.saveUser(d.user);
        if (d.user.onboarding_completed === false) {
          router.replace("/onboarding");
        }
      })
      .catch((e) => {
        if (e instanceof ApiError && e.status === 401) {
          auth.clear();
          router.replace("/login");
        }
      });
    api<{ gemini_configured: boolean }>("/api/config", { token: t })
      .then((d) => setGeminiReady(d.gemini_configured))
      .catch(() => setGeminiReady(null));
    refreshCart();
  }, [router, refreshCart]);

  useEffect(() => {
    // Throttle autoscroll: smooth scrolling on every token is a main-thread sink.
    const now = Date.now();
    if (streaming && now - lastScrollRef.current < 200) return;
    lastScrollRef.current = now;
    bottomRef.current?.scrollIntoView({ behavior: streaming ? "auto" : "smooth", block: "end" });
  }, [messages, streaming]);

  // Persist the active conversation locally, debounced while tokens stream in.
  useEffect(() => {
    if (!activeId || !initialized.current) return;
    const handle = window.setTimeout(() => {
      setConversations((prev) => {
        const title =
          prev.find((c) => c.id === activeId)?.title ||
          messages.find((m) => m.role === "user")?.content.slice(0, 48) ||
          "New conversation";
        const next = prev.some((c) => c.id === activeId)
          ? prev.map((c) => (c.id === activeId ? { ...c, messages, title, updatedAt: Date.now() } : c))
          : [{ id: activeId, title, messages, updatedAt: Date.now() }, ...prev];
        try {
          window.localStorage.setItem(
            CONV_KEY,
            JSON.stringify({ version: CONV_SCHEMA_VERSION, conversations: next.slice(0, 30) }),
          );
        } catch {
          /* storage may be full or unavailable */
        }
        return next;
      });
    }, 400);
    return () => window.clearTimeout(handle);
  }, [messages, activeId]);

  const updateAssistant = useCallback((id: string, updater: (m: ChatMessage) => ChatMessage) => {
    setMessages((prev) => prev.map((m) => (m.id === id ? updater(m) : m)));
  }, []);

  /** Apply buffered streamed text in a single state update. */
  const flushTokens = useCallback(() => {
    if (flushHandleRef.current != null) {
      cancelAnimationFrame(flushHandleRef.current);
      flushHandleRef.current = null;
    }
    const pending = pendingTokenRef.current;
    pendingTokenRef.current = null;
    if (!pending || !pending.text) return;
    updateAssistant(pending.id, (m) => ({ ...m, content: m.content + pending.text }));
  }, [updateAssistant]);

  const queueToken = useCallback(
    (id: string, text: string) => {
      const pending = pendingTokenRef.current;
      if (pending && pending.id === id) pending.text += text;
      else {
        flushTokens();
        pendingTokenRef.current = { id, text };
      }
      if (flushHandleRef.current == null) {
        flushHandleRef.current = requestAnimationFrame(() => {
          flushHandleRef.current = null;
          flushTokens();
        });
      }
    },
    [flushTokens],
  );

  const handleEvent = useCallback(
    (assistantId: string, event: string, data: Record<string, unknown>) => {
      if (event === "token") {
        queueToken(assistantId, String(data.text ?? ""));
        return;
      }
      // Any non-token event must see the text that arrived before it.
      flushTokens();
      if (event === "done") {
        // The request succeeded: clear any temporary slow-service warning so a
        // finished answer never keeps showing a stale "still working" state.
        updateAssistant(assistantId, (m) => ({ ...m, notice: null }));
      } else if (event === "notice") {
        updateAssistant(assistantId, (m) => ({ ...m, notice: String(data.message || "") }));
      } else if (event === "trace") {
        updateAssistant(assistantId, (m) => {
          const traces: ToolTrace[] = [...(m.traces || [])];
          const tool = String(data.tool || "");
          const label = String(data.label || TOOL_LABEL_FALLBACK[tool] || `Running ${tool}...`);
          if (data.phase === "start") {
            traces.push({ tool, label, phase: "start", args: (data.args as Record<string, unknown>) || undefined });
          } else {
            for (let i = traces.length - 1; i >= 0; i--) {
              if (traces[i].tool === tool && traces[i].phase === "start") {
                traces[i] = { ...traces[i], phase: "end", ok: Boolean(data.ok), detail: String(data.detail || "") };
                break;
              }
            }
          }
          return { ...m, traces };
        });
      } else if (event === "ui") {
        const kind = String(data.kind || "");
        const payload = data.data as unknown;
        if (kind === "restaurants") {
          updateAssistant(assistantId, (m) => ({ ...m, restaurants: payload as Restaurant[] }));
        } else if (kind === "menu") {
          updateAssistant(assistantId, (m) => ({ ...m, menu: payload as { restaurant: Restaurant; dishes: Dish[] } }));
        } else if (kind === "cart") {
          setCart(payload as Cart);
        } else if (kind === "confirmation") {
          updateAssistant(assistantId, (m) => ({ ...m, confirmation: payload as Confirmation }));
        } else if (kind === "order") {
          updateAssistant(assistantId, (m) => ({ ...m, order: payload as Order, confirmation: null }));
          refreshCart();
        }
      } else if (event === "error") {
        const text = String(data.message || "The agent ran into an error.");
        updateAssistant(assistantId, (m) => ({ ...m, error: text, notice: null }));
      }
    },
    [flushTokens, queueToken, refreshCart, updateAssistant],
  );

  const send = useCallback(
    async (rawText: string, opts?: { confirmationId?: string; confirmOrder?: boolean }) => {
      if (!token || streaming) return;
      const text = rawText.trim();
      if (!text) return;
      setBannerError(null);
      setInput("");
      setShowCart(false);

      const userMessage: ChatMessage = {
        id: newId(),
        role: "user",
        content: opts?.confirmOrder ? "Yes, I confirm — please place my order." : text,
      };
      const assistantMessage: ChatMessage = {
        id: newId(), role: "assistant", content: "", traces: [], error: null,
      };
      const history = messages
        .filter((m) => m.content.trim())
        .map((m) => ({ role: m.role, content: m.content }));
      setMessages((prev) => [...prev, userMessage, assistantMessage]);
      setStreaming(true);

      const controller = new AbortController();
      abortRef.current = controller;
      let completed = false;
      try {
        await streamChat({
          message: opts?.confirmOrder ? "Yes, I confirm. Please place my order now." : text,
          history,
          confirmationId: opts?.confirmationId ?? null,
          confirmOrder: Boolean(opts?.confirmOrder),
          token,
          signal: controller.signal,
          onEvent: (event, data) => {
            if (event === "done") completed = true;
            handleEvent(assistantMessage.id, event, data);
          },
          onTiming: (timing: StreamTiming) => {
            updateAssistant(assistantMessage.id, (m) => ({ ...m, latency: timing }));
            if (process.env.NODE_ENV !== "production") {
              console.debug("[twiggy] chat latency", timing);
            }
          },
        });
      } catch (e) {
        let failure: string;
        if (e instanceof DOMException && e.name === "AbortError") {
          failure = "Generation stopped.";
        } else if (e instanceof ApiError) {
          failure = e.message;
        } else {
          failure = "Something went wrong while streaming the response.";
        }
        updateAssistant(assistantMessage.id, (m) => ({ ...m, error: failure, notice: null }));
      } finally {
        // Always render whatever text we buffered before the stream ended.
        flushTokens();
        setStreaming(false);
        abortRef.current = null;
        // Tool-driven cart changes arrive as `ui` events; only an interrupted
        // stream can leave the panel stale, so avoid a request per message.
        if (!completed) refreshCart();
      }
    },
    [flushTokens, handleEvent, messages, refreshCart, streaming, token, updateAssistant],
  );

  function stop() {
    abortRef.current?.abort();
  }

  function startNewConversation() {
    if (streaming) stop();
    setActiveId(null);
    setMessages([]);
    setShowSidebar(false);
    setInput("");
  }

  function selectConversation(id: string) {
    if (streaming) stop();
    const conv = conversations.find((c) => c.id === id);
    setActiveId(id);
    setMessages(conv?.messages || []);
    refreshCart();
  }

  function ensureActiveConversation(): string {
    if (activeId) return activeId;
    const id = newId();
    setActiveId(id);
    return id;
  }

  async function handleFormSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!input.trim() || streaming) return;
    ensureActiveConversation();
    await send(input);
  }

  function handleSuggestion(text: string) {
    ensureActiveConversation();
    send(text);
  }

  async function confirmFromCard(confirmation: Confirmation) {
    if (streaming) return;
    ensureActiveConversation();
    await send("Yes, I confirm. Please place my order.", {
      confirmationId: confirmation.confirmation_id,
      confirmOrder: true,
    });
  }

  async function addDishToCart(dish: Dish) {
    setBusyDish(dish.id);
    setBannerError(null);
    try {
      const data = await api<{ cart: Cart; message: string }>("/api/cart/items", {
        method: "POST",
        body: { dish_id: dish.id, quantity: 1 },
      });
      setCart(data.cart);
      setShowCart(true);
      setCartNotice(data.message || `${dish.name} added to your cart.`);
    } catch (e) {
      setBannerError(e instanceof Error ? e.message : "Could not add that dish.");
    } finally {
      setBusyDish(null);
    }
  }

  async function viewMenu(restaurant: Restaurant) {
    if (streaming) return;
    ensureActiveConversation();
    await send(`Show me the menu for ${restaurant.name}.`);
  }

  const hasConversation = messages.length > 0;
  const cartCount = cart?.count || 0;
  const sidebarConversations = useMemo(() => [...conversations].sort((a, b) => b.updatedAt - a.updatedAt), [conversations]);

  return (
    <div className="flex h-screen overflow-hidden bg-cream">
      <div className="hidden md:flex">
        <Sidebar
          conversations={sidebarConversations}
          activeId={activeId}
          onNew={startNewConversation}
          onSelect={selectConversation}
          user={user}
        />
      </div>

      {showSidebar && (
        <div className="fixed inset-0 z-40 flex md:hidden">
          <div className="absolute inset-0 bg-ink/35" onClick={() => setShowSidebar(false)} />
          <div className="relative z-10 h-full">
            <Sidebar
              conversations={sidebarConversations}
              activeId={activeId}
              onNew={startNewConversation}
              onSelect={selectConversation}
              user={user}
              onClose={() => setShowSidebar(false)}
            />
          </div>
        </div>
      )}

      <main className="flex min-w-0 flex-1 flex-col">
        {/* Mobile top bar */}
        <div className="flex items-center justify-between border-b border-ink/[0.06] bg-white px-3 py-2.5 md:hidden">
          <button onClick={() => setShowSidebar(true)} className="rounded-lg p-2 text-ink/70 hover:bg-ink/5" aria-label="Open menu">
            <MenuIcon size={19} />
          </button>
          <span className="flex items-center gap-1.5 text-sm font-extrabold">
            <UtensilsCrossed size={15} className="text-coral-500" /> Twiggy Genie
          </span>
          <button onClick={() => setShowCart(true)} className="relative rounded-lg p-2 text-ink/70 hover:bg-ink/5" aria-label="Open cart">
            <ShoppingBag size={19} />
            {cartCount > 0 && (
              <span className="absolute -right-0.5 -top-0.5 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-coral-500 px-1 text-[9px] font-bold text-white">
                {cartCount}
              </span>
            )}
          </button>
        </div>

        <div className="thin-scroll flex-1 overflow-y-auto">
          {!hasConversation ? (
            <div className="mx-auto flex min-h-full max-w-3xl flex-col items-center justify-center px-5 py-10 text-center">
              <span className="flex h-16 w-16 items-center justify-center rounded-3xl bg-gradient-to-br from-coral-500 to-brand-500 text-white shadow-soft">
                <ChefHat size={30} />
              </span>
              <h1 className="mt-5 text-2xl font-extrabold tracking-tight sm:text-3xl">
                Hey{user?.name ? ` ${user.name.split(" ")[0]}` : ""}, what are we eating today?
              </h1>
              <p className="mt-2 max-w-lg text-sm leading-relaxed text-ink/55">
                I search real restaurants, respect your diet and allergies, watch your budget and always confirm before
                placing an order. Every action runs through Twiggy&apos;s secure MCP tools.
              </p>
              {user && (
                <div className="mt-4 flex flex-wrap items-center justify-center gap-2 text-[11px]">
                  <span className="pill bg-white text-ink/60 shadow-sm">Diet: {user.diet}</span>
                  <span className="pill bg-white text-ink/60 shadow-sm">City: {user.city}</span>
                  <span className="pill bg-white text-ink/60 shadow-sm">
                    {user.allergens.length ? `Avoids: ${user.allergens.join(", ")}` : "No allergies saved"}
                  </span>
                  <span className="pill bg-white text-ink/60 shadow-sm">Budget: {money(user.budget)}</span>
                </div>
              )}
              {geminiReady === false && (
                <div className="mt-5 flex max-w-lg items-start gap-2.5 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-left text-xs text-amber-800">
                  <CircleAlert size={15} className="mt-0.5 shrink-0" />
                  <span>
                    The AI agent needs <code className="rounded bg-white/70 px-1">GEMINI_API_KEY</code> on the backend.
                    Add it to your environment and restart the server. You can still chat below — you&apos;ll see a
                    clear message until the key is set.
                  </span>
                </div>
              )}
              <div className="mt-7 grid w-full gap-2.5 sm:grid-cols-2">
                {SUGGESTIONS.map((s) => (
                  <button
                    key={s}
                    onClick={() => handleSuggestion(s)}
                    className="group flex items-center justify-between gap-3 rounded-2xl border border-ink/[0.07] bg-white px-4 py-3 text-left text-xs font-medium leading-relaxed text-ink/75 shadow-card transition hover:border-coral-400 hover:text-ink"
                  >
                    <span>{s}</span>
                    <ArrowRight size={14} className="shrink-0 text-ink/30 transition group-hover:translate-x-0.5 group-hover:text-coral-500" />
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="mx-auto max-w-3xl space-y-5 px-4 py-6 sm:px-6">
              {messages.map((m) => (
                <MessageBubble
                  key={m.id}
                  message={m}
                  streaming={streaming}
                  busyDish={busyDish}
                  onConfirm={confirmFromCard}
                  onAddDish={addDishToCart}
                  onViewMenu={viewMenu}
                />
              ))}
              <div ref={bottomRef} />
            </div>
          )}
        </div>

        {/* Composer */}
        <div className="border-t border-ink/[0.06] bg-white/85 px-3 py-3 backdrop-blur sm:px-6">
          <div className="mx-auto max-w-3xl">
            {cartNotice && (
              <div
                role="status"
                className="mb-2 flex items-center gap-2 rounded-xl border border-green-200 bg-green-50 px-3 py-2 text-xs font-medium text-green-800"
              >
                <CheckCircle2 size={14} className="shrink-0" /> {cartNotice}
              </div>
            )}
            {bannerError && (
              <div className="mb-2 flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
                <CircleAlert size={14} className="mt-0.5 shrink-0" /> {bannerError}
              </div>
            )}
            <form onSubmit={handleFormSubmit} className="flex items-end gap-2">
              <div className="relative flex-1">
                <textarea
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      if (!streaming && input.trim()) {
                        ensureActiveConversation();
                        send(input);
                      }
                    }
                  }}
                  rows={1}
                  placeholder="Ask Genie for a dish, a budget meal, or “what's in my cart?”"
                  disabled={!token}
                  className="input max-h-32 min-h-[46px] resize-none py-3 pr-3"
                />
              </div>
              {streaming ? (
                <button type="button" onClick={stop} className="btn-secondary h-[46px] px-4" aria-label="Stop generating">
                  <Square size={14} /> Stop
                </button>
              ) : (
                <button type="submit" disabled={!input.trim() || !token} className="btn-primary h-[46px] px-4" aria-label="Send message">
                  <Send size={15} />
                  <span className="hidden sm:inline">Send</span>
                </button>
              )}
            </form>
            <p className="mt-1.5 text-center text-[10px] text-ink/35">
              Genie never places an order without your explicit confirmation. Prices and safety checks are enforced by the server.
            </p>
          </div>
        </div>
      </main>

      <div className="hidden w-[360px] shrink-0 border-l border-ink/[0.06] lg:block">
        <CartPanel
          cart={cart}
          onCartChange={setCart}
          onOrderPlaced={() => {
            refreshCart();
          }}
        />
      </div>

      {showCart && (
        <div className="fixed inset-0 z-40 flex justify-end lg:hidden">
          <div className="absolute inset-0 bg-ink/35" onClick={() => setShowCart(false)} />
          <div className="relative z-10 h-full w-[370px] max-w-[94vw]">
            <CartPanel
              cart={cart}
              onCartChange={setCart}
              onOrderPlaced={() => {
                refreshCart();
              }}
              onClose={() => setShowCart(false)}
            />
          </div>
        </div>
      )}
    </div>
  );
}

function MessageBubbleImpl({
  message,
  streaming,
  busyDish,
  onConfirm,
  onAddDish,
  onViewMenu,
}: {
  message: ChatMessage;
  streaming: boolean;
  busyDish: string | null;
  onConfirm: (c: Confirmation) => void;
  onAddDish: (d: Dish) => void;
  onViewMenu: (r: Restaurant) => void;
}) {
  if (message.role === "user") {
    return (
      <div className="flex justify-end">
        <div className="max-w-[85%] rounded-2xl rounded-br-md bg-gradient-to-br from-coral-500 to-brand-500 px-4 py-2.5 text-sm leading-relaxed text-white shadow-soft">
          {message.content}
        </div>
      </div>
    );
  }

  const traces = message.traces || [];
  const activity = currentActivity(traces);
  const showActivity = streaming && !message.error && (activity.active || !message.content.trim());
  const hasConfirmation = Boolean(message.confirmation) && !message.order;

  return (
    <div className="flex gap-2.5">
      <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-coral-500 to-brand-500 text-white shadow-soft">
        <Sparkles size={15} />
      </span>
      <div className="min-w-0 flex-1 space-y-3">
        {showActivity && (
          <div
            role="status"
            aria-live="polite"
            className="inline-flex items-center gap-2 rounded-full border border-brand-200/70 bg-white px-3 py-1.5 text-xs font-medium text-ink/70 shadow-sm animate-fade-up"
          >
            <Loader2 size={13} className="shrink-0 animate-spin text-coral-500" />
            <span>{activity.label}</span>
          </div>
        )}

        {message.notice && (
          <div className="inline-flex items-start gap-1.5 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-[11px] leading-snug text-amber-800">
            <Clock size={12} className="mt-0.5 shrink-0" />
            <span>{message.notice}</span>
          </div>
        )}

        {message.content && (
          <div className="whitespace-pre-wrap text-sm leading-relaxed text-ink/85">{message.content}</div>
        )}

        {message.latency && (
          <p
            className="text-[10px] text-ink/30"
            title={
              message.latency.server
                ? Object.entries(message.latency.server)
                    .map(([key, value]) => `${key}: ${value}ms`)
                    .join("\n")
                : undefined
            }
          >
            {formatLatency(message.latency)}
          </p>
        )}

        {message.restaurants && message.restaurants.length > 0 && (
          <div className="grid gap-2.5 sm:grid-cols-2">
            {message.restaurants.slice(0, 6).map((r) => (
              <RestaurantCard key={r.id} restaurant={r} onView={onViewMenu} />
            ))}
          </div>
        )}

        {message.menu && (
          <div className="card p-3.5">
            <div className="mb-2.5 flex items-center justify-between gap-2">
              <div className="min-w-0">
                <p className="truncate text-sm font-bold">{message.menu.restaurant.name}</p>
                <p className="text-[11px] text-ink/50">
                  {message.menu.restaurant.cuisine} · {message.menu.restaurant.city} ·{" "}
                  {message.menu.restaurant.eta_minutes} min · ⭐ {message.menu.restaurant.rating.toFixed(1)}
                </p>
              </div>
              <span className="pill shrink-0 bg-brand-50 text-brand-700">
                <ShieldCheck size={11} /> Filtered for your profile
              </span>
            </div>
            <div className="grid gap-2 sm:grid-cols-2">
              {message.menu.dishes.slice(0, 12).map((d) => (
                <DishCard key={d.id} dish={d} onAdd={onAddDish} busy={busyDish === d.id} />
              ))}
            </div>
            <p className="mt-2 text-[10px] text-ink/40">
              Dishes incompatible with your diet or allergies are hidden or disabled by the server.
            </p>
          </div>
        )}

        {hasConfirmation && message.confirmation && (
          <div className="rounded-2xl border-2 border-brand-200 bg-gradient-to-br from-brand-50 to-white p-4">
            <p className="flex items-center gap-2 text-sm font-bold text-brand-700">
              <ShieldCheck size={16} /> Ready to place — confirm your order
            </p>
            <div className="mt-2.5 grid gap-1.5 text-xs text-ink/70">
              {message.confirmation.preview.items.map((it) => (
                <div key={it.id} className="flex justify-between gap-2">
                  <span className="truncate">
                    {it.quantity} × {it.name}
                  </span>
                  <span className="shrink-0 font-medium">{money(it.line_total)}</span>
                </div>
              ))}
              <div className="mt-1 flex justify-between border-t border-ink/10 pt-1.5 text-sm font-extrabold text-ink">
                <span>Total (incl. GST &amp; delivery)</span>
                <span>{money(message.confirmation.preview.total)}</span>
              </div>
              <div className="flex justify-between text-[11px] text-ink/50">
                <span>Restaurant</span>
                <span>{message.confirmation.preview.restaurant?.name}</span>
              </div>
              <div className="flex justify-between text-[11px] text-ink/50">
                <span>Estimated delivery</span>
                <span className="inline-flex items-center gap-1">
                  <Clock size={11} /> {message.confirmation.preview.eta_minutes} min
                </span>
              </div>
            </div>
            <p className="mt-3 text-[11px] leading-relaxed text-ink/50">
              Nothing has been ordered yet. Clicking confirm sends your explicit confirmation and Genie will place the order
              with this single-use confirmation ID.
            </p>
            <div className="mt-3 flex flex-wrap gap-2">
              <button onClick={() => onConfirm(message.confirmation as Confirmation)} disabled={streaming} className="btn-primary">
                <CheckCircle2 size={15} /> Confirm &amp; place order
              </button>
            </div>
          </div>
        )}

        {message.order && (
          <div className="rounded-2xl border border-green-200 bg-green-50 p-4">
            <p className="flex items-center gap-2 text-sm font-bold text-green-800">
              <CheckCircle2 size={16} /> Order {message.order.id} is {message.order.status.replace(/_/g, " ").toLowerCase()}
            </p>
            <p className="mt-1 text-xs text-green-700">
              {message.order.restaurant_name} · {money(message.order.total)} · ETA {message.order.eta_minutes} min
            </p>
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <Link href={`/orders/${message.order.id}`} className="btn-secondary py-1.5 text-xs">
                Track order <ArrowRight size={13} />
              </Link>
              <span className="pill bg-white text-green-700">Flame-fresh</span>
            </div>
          </div>
        )}

        {message.error && (
          <div className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2.5 text-xs text-red-700">
            <CircleAlert size={14} className="mt-0.5 shrink-0" />
            <div>
              <p>{message.error}</p>
              {message.error.toLowerCase().includes("api key") && (
                <p className="mt-1 text-[11px] text-red-600/80">
                  Add <code className="rounded bg-white/70 px-1">GEMINI_API_KEY</code> to the backend environment
                  (Settings → Project settings → Secrets in Freebuff) and restart the API server.
                </p>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

// Memoised so streamed tokens only re-render the assistant bubble that changed.
const MessageBubble = memo(MessageBubbleImpl);
