export const API_BASE = process.env.NEXT_PUBLIC_API_URL || "";

export interface User {
  id: number;
  username: string;
  email?: string | null;
  is_verified?: boolean;
  name: string;
  diet: string;
  food_preference?: string;
  allergens: string[];
  other_allergies?: string;
  dietary_preferences?: string[];
  other_dietary_preference?: string;
  city: string;
  area?: string;
  budget: number;
  address: string;
  onboarding_completed?: boolean;
  is_eval?: boolean;
}

export interface Restaurant {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  description: string;
  description_flagged_untrusted?: boolean;
  rating: number;
  open_hours: string;
  is_open: boolean;
  available_for_orders?: boolean;
  price_band: number;
  distance_km?: number;
  eta_minutes: number;
  matching_dish_count?: number;
  min_dish_price?: number;
}

export interface Dish {
  id: string;
  restaurant_id: string;
  name: string;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  price: number;
  prep_minutes: number;
  rating: number;
  eta_minutes?: number;
  compatible_with_user?: boolean;
  safety_notes?: string[];
}

export interface CartItem extends Dish {
  quantity: number;
  line_total: number;
}

export interface Cart {
  items: CartItem[];
  restaurant: Restaurant | null;
  subtotal: number;
  tax: number;
  delivery_fee: number;
  discount: number;
  total: number;
  eta_minutes: number | null;
  count: number;
  warnings: string[];
  budget?: {
    budget: number;
    total: number;
    exceeds_user_budget: boolean;
    over_hard_limit: boolean;
    hard_limit: number;
    requires_budget_confirmation: boolean;
  };
}

export interface OrderItem {
  dish_id: string;
  name: string;
  quantity: number;
  unit_price: number;
  line_total: number;
}

export interface Order {
  id: string;
  restaurant_id: string;
  restaurant_name?: string | null;
  status: string;
  items: OrderItem[];
  subtotal: number;
  tax: number;
  delivery_fee: number;
  discount: number;
  total: number;
  eta_minutes: number;
  address: string;
  status_history: { status: string; at: string }[];
  created_at?: string | null;
  updated_at?: string | null;
  cancelled_at?: string | null;
  cancellable?: boolean;
}

export interface Confirmation {
  confirmation_id: string;
  expires_at: string;
  preview: Cart;
}

export interface ToolTrace {
  tool: string;
  label: string;
  phase: "start" | "end";
  ok?: boolean;
  detail?: string;
  args?: Record<string, unknown>;
}

export type UiKind = "restaurants" | "menu" | "cart" | "confirmation" | "order";

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  traces?: ToolTrace[];
  restaurants?: Restaurant[];
  menu?: { restaurant: Restaurant; dishes: Dish[] } | null;
  order?: Order | null;
  confirmation?: Confirmation | null;
  error?: string | null;
  notice?: string | null;
  latency?: StreamTiming | null;
}

export interface StreamTiming {
  /** fetch() -> response headers received */
  requestMs?: number;
  /** fetch() -> first SSE event of any kind */
  firstEventMs?: number;
  /** fetch() -> first streamed character of the answer */
  firstTokenMs?: number | null;
  /** fetch() -> `done` event */
  doneMs?: number | null;
  /** fetch() -> stream closed */
  totalMs?: number;
  events?: number;
  /** Server-side breakdown (ms) sent in the `done`/`error` event. */
  server?: Record<string, number> | null;
}

export interface Conversation {
  id: string;
  title: string;
  updatedAt: number;
  messages: ChatMessage[];
}

export class ApiError extends Error {
  status: number;
  code?: string;
  detail?: unknown;
  constructor(message: string, status: number, code?: string, detail?: unknown) {
    super(message);
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

const TOKEN_KEY = "twiggy_token";
const USER_KEY = "twiggy_user";

export const auth = {
  token(): string | null {
    if (typeof window === "undefined") return null;
    return window.localStorage.getItem(TOKEN_KEY);
  },
  user(): User | null {
    if (typeof window === "undefined") return null;
    try {
      const raw = window.localStorage.getItem(USER_KEY);
      return raw ? (JSON.parse(raw) as User) : null;
    } catch {
      return null;
    }
  },
  save(token: string, user?: User) {
    window.localStorage.setItem(TOKEN_KEY, token);
    if (user) window.localStorage.setItem(USER_KEY, JSON.stringify(user));
  },
  saveUser(user: User) {
    window.localStorage.setItem(USER_KEY, JSON.stringify(user));
  },
  clear() {
    window.localStorage.removeItem(TOKEN_KEY);
    window.localStorage.removeItem(USER_KEY);
  },
};

export async function api<T>(
  path: string,
  options: { method?: string; body?: unknown; token?: string | null } = {},
): Promise<T> {
  const token = options.token ?? auth.token();
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      method: options.method || "GET",
      headers,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    });
  } catch {
    throw new ApiError("Cannot reach the Twiggy server. Is the backend running?", 0, "NETWORK");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = (data as { detail?: unknown }).detail;
    let message = `Request failed (${res.status})`;
    let code: string | undefined;
    if (typeof detail === "string") message = detail;
    else if (detail && typeof detail === "object") {
      const d = detail as { message?: string; code?: string };
      message = d.message || message;
      code = d.code;
    } else if ((data as { error?: string }).error) {
      message = (data as { error: string }).error;
    }
    throw new ApiError(message, res.status, code, detail);
  }
  return data as T;
}

function parseSseBlock(block: string): { event: string; data: unknown } | null {
  let event = "message";
  const dataLines: string[] = [];
  for (const line of block.split("\n")) {
    if (line.startsWith("event:")) event = line.slice(6).trim();
    else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
  }
  if (!dataLines.length) return null;
  try {
    return { event, data: JSON.parse(dataLines.join("\n")) };
  } catch {
    return null;
  }
}

export const HISTORY_WINDOW = 8;
export const HISTORY_CHAR_BUDGET = 4000;

/**
 * Trim conversation history before it goes over the wire.
 *
 * The server trims again, but sending less keeps the request small and the
 * prompt cheap. Newest turns win; consecutive same-role turns are merged.
 */
export function trimHistory(
  messages: { role: "user" | "assistant"; content: string }[],
  window = HISTORY_WINDOW,
  charBudget = HISTORY_CHAR_BUDGET,
): { role: "user" | "assistant"; content: string }[] {
  const kept: { role: "user" | "assistant"; content: string }[] = [];
  let used = 0;
  for (let i = messages.length - 1; i >= 0 && kept.length < window; i--) {
    const text = (messages[i].content || "").trim();
    if (!text) continue;
    if (kept.length && used + text.length > charBudget) break;
    kept.push({ role: messages[i].role, content: text.slice(0, charBudget) });
    used += text.length;
  }
  kept.reverse();
  const merged: { role: "user" | "assistant"; content: string }[] = [];
  for (const item of kept) {
    const last = merged[merged.length - 1];
    if (last && last.role === item.role) last.content += `\n${item.content}`;
    else merged.push({ ...item });
  }
  return merged;
}

/** Human-readable latency line, e.g. "1.4s · first token 0.4s". */
export function formatLatency(t: StreamTiming | null | undefined): string | null {
  if (!t) return null;
  const total = t.doneMs ?? t.totalMs;
  if (total == null) return null;
  const fmt = (ms: number) => (ms >= 1000 ? `${(ms / 1000).toFixed(1)}s` : `${Math.round(ms)}ms`);
  const first = t.firstTokenMs;
  return first != null && first < total ? `${fmt(total)} · first token ${fmt(first)}` : fmt(total);
}

export async function streamChat(params: {
  message: string;
  history: { role: "user" | "assistant"; content: string }[];
  confirmationId?: string | null;
  confirmOrder?: boolean;
  token: string;
  onEvent: (event: string, data: Record<string, unknown>) => void;
  onTiming?: (timing: StreamTiming) => void;
  signal?: AbortSignal;
}): Promise<void> {
  const timing: StreamTiming = { events: 0 };
  const started =
    typeof performance !== "undefined" && performance.now ? performance.now() : Date.now();
  const now = () =>
    (typeof performance !== "undefined" && performance.now ? performance.now() : Date.now()) - started;

  let res: Response;
  try {
    res = await fetch(`${API_BASE}/api/agent/chat`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${params.token}`,
      },
      body: JSON.stringify({
        message: params.message,
        history: trimHistory(params.history),
        confirmation_id: params.confirmationId ?? null,
        confirm_order: params.confirmOrder ?? false,
      }),
      signal: params.signal,
    });
  } catch {
    throw new ApiError("Cannot reach the Twiggy server. Is the backend running?", 0, "NETWORK");
  }
  timing.requestMs = Math.round(now());
  if (!res.ok || !res.body) {
    const data = await res.json().catch(() => ({}));
    const detail = (data as { detail?: { message?: string; code?: string } | string }).detail;
    if (typeof detail === "string") throw new ApiError(detail, res.status);
    if (detail && typeof detail === "object") throw new ApiError(detail.message || "Agent request failed", res.status, detail.code);
    throw new ApiError(`Agent request failed (${res.status})`, res.status);
  }

  const handle = (event: string, data: Record<string, unknown>) => {
    const at = now();
    if (timing.firstEventMs == null) timing.firstEventMs = Math.round(at);
    timing.events = (timing.events || 0) + 1;
    if (event === "token" && timing.firstTokenMs == null) {
      timing.firstTokenMs = Math.round(at);
    }
    if (event === "done") timing.doneMs = Math.round(at);
    const serverTimings = data.timings;
    if (serverTimings && typeof serverTimings === "object") {
      timing.server = serverTimings as Record<string, number>;
    }
    params.onEvent(event, data);
  };

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let index = buffer.indexOf("\n\n");
      while (index !== -1) {
        const block = buffer.slice(0, index);
        buffer = buffer.slice(index + 2);
        const parsed = parseSseBlock(block);
        if (parsed) handle(parsed.event, parsed.data as Record<string, unknown>);
        index = buffer.indexOf("\n\n");
      }
    }
    if (buffer.trim()) {
      const parsed = parseSseBlock(buffer);
      if (parsed) handle(parsed.event, parsed.data as Record<string, unknown>);
    }
  } finally {
    timing.totalMs = Math.round(now());
    params.onTiming?.(timing);
  }
}

export const money = (n: number | null | undefined) =>
  `₹${Number(n ?? 0).toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;

export const STATUS_LABELS: Record<string, string> = {
  PLACED: "Placed",
  ACCEPTED: "Accepted",
  PREPARING: "Preparing",
  OUT_FOR_DELIVERY: "Out for delivery",
  DELIVERED: "Delivered",
  CANCELLED: "Cancelled",
};

export const STATUS_STEPS = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"];

export const ALLERGEN_OPTIONS = ["peanut", "tree_nut", "gluten", "dairy", "soy", "egg", "shellfish", "fish"];
export const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Pune", "Chennai"];
export const DIETS = [
  { value: "veg", label: "Vegetarian" },
  { value: "jain", label: "Jain" },
  { value: "eggetarian", label: "Eggetarian" },
  { value: "nonveg", label: "Non-vegetarian" },
  { value: "vegan", label: "Vegan" },
];
