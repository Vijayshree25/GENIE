"use client";

import { useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Loader2,
  Minus,
  Plus,
  ShieldCheck,
  ShoppingBag,
  Trash2,
  UtensilsCrossed,
  X,
} from "lucide-react";
import type { Cart, Confirmation, Order } from "@/lib/api";
import { ApiError, api, money } from "@/lib/api";

export default function CartPanel({
  cart,
  onCartChange,
  onOrderPlaced,
  onClose,
}: {
  cart: Cart | null;
  onCartChange: (cart: Cart) => void;
  onOrderPlaced: (order: Order) => void;
  onClose?: () => void;
}) {
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [preview, setPreview] = useState<Confirmation | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [placing, setPlacing] = useState(false);
  const [confirmOver, setConfirmOver] = useState(false);
  const [budgetBlocked, setBudgetBlocked] = useState(false);
  const [placedOrder, setPlacedOrder] = useState<Order | null>(null);

  const items = cart?.items || [];
  const hardLimit = cart?.budget?.hard_limit ?? 2000;

  async function refresh() {
    const data = await api<{ cart: Cart }>("/api/cart");
    onCartChange(data.cart);
    return data.cart;
  }

  async function changeQty(dishId: string, quantity: number) {
    setBusyId(dishId);
    setError(null);
    setNotice(null);
    setPreview(null);
    try {
      if (quantity <= 0) {
        const data = await api<{ cart: Cart }>(`/api/cart/items/${dishId}`, { method: "DELETE" });
        onCartChange(data.cart);
      } else {
        const data = await api<{ cart: Cart }>(`/api/cart/items/${dishId}`, {
          method: "PATCH",
          body: { quantity },
        });
        onCartChange(data.cart);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not update the cart.");
    } finally {
      setBusyId(null);
    }
  }

  async function clearCart() {
    setBusyId("clear");
    setError(null);
    setPreview(null);
    try {
      const data = await api<{ cart: Cart }>("/api/cart", { method: "DELETE" });
      onCartChange(data.cart);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not clear the cart.");
    } finally {
      setBusyId(null);
    }
  }

  async function requestPreview(confirmedOverBudget = false) {
    setPreviewing(true);
    setError(null);
    setNotice(null);
    try {
      const data = await api<{ confirmation_id: string; expires_at: string; preview: Cart }>("/api/orders/preview", {
        method: "POST",
        body: { confirmed_over_budget: confirmedOverBudget },
      });
      setPreview({ confirmation_id: data.confirmation_id, expires_at: data.expires_at, preview: data.preview });
      setBudgetBlocked(false);
    } catch (e) {
      if (e instanceof ApiError && e.code === "BUDGET_CONFIRMATION_REQUIRED") {
        setBudgetBlocked(true);
        setConfirmOver(false);
        setError(e.message);
      } else {
        setError(e instanceof Error ? e.message : "Could not preview the order.");
      }
    } finally {
      setPreviewing(false);
    }
  }

  async function placeOrder() {
    if (!preview) return;
    setPlacing(true);
    setError(null);
    try {
      const data = await api<{ order: Order }>("/api/orders", {
        method: "POST",
        body: { confirmation_id: preview.confirmation_id },
      });
      setPlacedOrder(data.order);
      setPreview(null);
      onOrderPlaced(data.order);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not place the order.");
      setPreview(null);
      setBudgetBlocked(false);
    } finally {
      setPlacing(false);
    }
  }

  return (
    <div className="flex h-full flex-col bg-white">
      <div className="flex items-center justify-between border-b border-ink/[0.06] px-5 py-4">
        <div className="flex items-center gap-2">
          <ShoppingBag size={17} className="text-coral-500" />
          <h2 className="text-sm font-bold">Your cart</h2>
          {cart && cart.count > 0 && (
            <span className="pill bg-brand-50 text-brand-700">{cart.count} item{cart.count === 1 ? "" : "s"}</span>
          )}
        </div>
        {onClose && (
          <button onClick={onClose} className="rounded-lg p-1.5 text-ink/50 hover:bg-ink/5 lg:hidden" aria-label="Close cart">
            <X size={18} />
          </button>
        )}
      </div>

      <div className="thin-scroll flex-1 overflow-y-auto px-4 py-4">
        {placedOrder && (
          <div className="mb-4 rounded-xl border border-green-200 bg-green-50 p-3.5">
            <div className="flex items-start gap-2.5">
              <CheckCircle2 size={18} className="mt-0.5 shrink-0 text-green-600" />
              <div className="min-w-0">
                <p className="text-sm font-bold text-green-800">Order placed · {placedOrder.id}</p>
                <p className="mt-0.5 text-xs text-green-700">
                  {money(placedOrder.total)} · ETA {placedOrder.eta_minutes} min · Status: {placedOrder.status.replace(/_/g, " ")}
                </p>
                <Link href={`/orders/${placedOrder.id}`} className="mt-1.5 inline-block text-xs font-semibold text-green-800 underline">
                  Track this order →
                </Link>
              </div>
            </div>
          </div>
        )}

        {items.length === 0 && !placedOrder && (
          <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-ink/10 px-4 py-12 text-center">
            <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-brand-50 text-coral-500">
              <UtensilsCrossed size={22} />
            </span>
            <p className="mt-3 text-sm font-semibold">Your cart is empty</p>
            <p className="mt-1 text-xs leading-relaxed text-ink/50">
              Tell Genie what you&apos;re craving. Recommendations you add will appear here with live prices and totals.
            </p>
          </div>
        )}

        {cart?.restaurant && items.length > 0 && (
          <div className="mb-3 flex items-center justify-between rounded-xl bg-cream px-3 py-2.5">
            <div className="min-w-0">
              <p className="truncate text-xs font-bold">{cart.restaurant.name}</p>
              <p className="text-[11px] text-ink/50">
                {cart.restaurant.cuisine} · {cart.restaurant.city}
              </p>
            </div>
            {cart.eta_minutes != null && (
              <span className="pill shrink-0 bg-white text-brand-700 shadow-sm">
                <Clock size={11} /> {cart.eta_minutes} min
              </span>
            )}
          </div>
        )}

        <div className="space-y-2.5">
          {items.map((item) => (
            <div key={item.id} className="flex gap-3 rounded-xl border border-ink/[0.06] p-2.5">
              <div className="flex h-14 w-14 shrink-0 items-center justify-center rounded-lg bg-gradient-to-br from-brand-100 via-orange-50 to-rose-100 text-brand-600">
                <UtensilsCrossed size={20} />
              </div>
              <div className="min-w-0 flex-1">
                <div className="flex items-start justify-between gap-2">
                  <p className="text-xs font-semibold leading-snug">{item.name}</p>
                  <button
                    onClick={() => changeQty(item.id, 0)}
                    disabled={busyId === item.id}
                    className="rounded p-1 text-ink/35 hover:bg-red-50 hover:text-red-600 disabled:opacity-40"
                    aria-label={`Remove ${item.name}`}
                  >
                    <Trash2 size={13} />
                  </button>
                </div>
                <p className="mt-0.5 text-[11px] text-ink/50">
                  {money(item.price)} each{item.allergens.length > 0 ? ` · ${item.allergens.join(", ")}` : ""}
                </p>
                <div className="mt-2 flex items-center justify-between">
                  <div className="inline-flex items-center rounded-lg border border-ink/10">
                    <button
                      onClick={() => changeQty(item.id, item.quantity - 1)}
                      disabled={busyId === item.id}
                      className="px-2 py-1 text-ink/70 hover:text-coral-600 disabled:opacity-40"
                      aria-label="Decrease quantity"
                    >
                      <Minus size={12} />
                    </button>
                    <span className="min-w-[24px] text-center text-xs font-bold">{item.quantity}</span>
                    <button
                      onClick={() => changeQty(item.id, item.quantity + 1)}
                      disabled={busyId === item.id || item.quantity >= 50}
                      className="px-2 py-1 text-ink/70 hover:text-coral-600 disabled:opacity-40"
                      aria-label="Increase quantity"
                    >
                      <Plus size={12} />
                    </button>
                  </div>
                  <span className="text-xs font-bold">{money(item.line_total)}</span>
                </div>
              </div>
            </div>
          ))}
        </div>

        {items.length > 0 && cart && (
          <div className="mt-4 space-y-1.5 rounded-xl bg-cream p-3.5 text-xs">
            <div className="flex justify-between text-ink/65">
              <span>Subtotal</span>
              <span>{money(cart.subtotal)}</span>
            </div>
            <div className="flex justify-between text-ink/65">
              <span>GST (5%)</span>
              <span>{money(cart.tax)}</span>
            </div>
            <div className="flex justify-between text-ink/65">
              <span>Delivery fee</span>
              <span>{cart.delivery_fee === 0 ? "Free" : money(cart.delivery_fee)}</span>
            </div>
            {cart.discount > 0 && (
              <div className="flex justify-between text-green-700">
                <span>Discount</span>
                <span>-{money(cart.discount)}</span>
              </div>
            )}
            <div className="mt-1.5 flex justify-between border-t border-ink/10 pt-2 text-sm font-extrabold">
              <span>Total</span>
              <span>{money(cart.total)}</span>
            </div>
            {cart.budget && (
              <p className={`pt-1 text-[11px] ${cart.budget.over_hard_limit ? "font-semibold text-red-600" : "text-ink/45"}`}>
                Your usual budget: {money(cart.budget.budget)}
                {cart.budget.exceeds_user_budget ? " · this order is above it" : ""}
              </p>
            )}
          </div>
        )}

        {cart?.warnings?.map((w, i) => (
          <div key={i} className="mt-2 flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-[11px] text-amber-800">
            <AlertTriangle size={13} className="mt-0.5 shrink-0" />
            <span>{w}</span>
          </div>
        ))}

        {error && (
          <div className="mt-3 rounded-xl border border-red-200 bg-red-50 px-3 py-2.5 text-xs text-red-700">
            {error}
            {budgetBlocked && (
              <label className="mt-2 flex items-start gap-2 text-[11px] font-medium text-red-800">
                <input
                  type="checkbox"
                  checked={confirmOver}
                  onChange={(e) => setConfirmOver(e.target.checked)}
                  className="mt-0.5 accent-red-600"
                />
                <span>
                  I understand this order is above {money(hardLimit)} and I explicitly confirm I want to proceed.
                </span>
              </label>
            )}
            {budgetBlocked && (
              <button
                onClick={() => requestPreview(true)}
                disabled={!confirmOver || previewing}
                className="btn-primary mt-2 w-full py-2 text-xs"
              >
                {previewing ? <Loader2 size={13} className="animate-spin" /> : <ShieldCheck size={13} />}
                Confirm and preview higher amount
              </button>
            )}
          </div>
        )}

        {notice && <p className="mt-3 text-xs text-green-700">{notice}</p>}

        {preview && (
          <div className="mt-4 rounded-2xl border-2 border-brand-200 bg-brand-50/60 p-3.5">
            <p className="flex items-center gap-1.5 text-xs font-bold text-brand-700">
              <ShieldCheck size={14} /> Order preview — confirm to place
            </p>
            <p className="mt-1.5 text-[11px] leading-relaxed text-ink/60">
              {preview.preview.items.length} dish type(s) · <strong>{money(preview.preview.total)}</strong> · ETA{" "}
              {preview.preview.eta_minutes} min. This confirmation is single-use and expires at{" "}
              {new Date(preview.expires_at).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" })}.
            </p>
            <div className="mt-3 flex gap-2">
              <button onClick={placeOrder} disabled={placing} className="btn-primary flex-1 py-2 text-xs">
                {placing ? <Loader2 size={13} className="animate-spin" /> : <CheckCircle2 size={13} />}
                Confirm &amp; place order
              </button>
              <button onClick={() => setPreview(null)} disabled={placing} className="btn-secondary px-3 py-2 text-xs">
                Cancel
              </button>
            </div>
          </div>
        )}

        {items.length > 0 && !preview && (
          <div className="mt-4 space-y-2">
            <button onClick={() => requestPreview(false)} disabled={previewing || placing} className="btn-primary w-full">
              {previewing ? <Loader2 size={15} className="animate-spin" /> : <ShieldCheck size={15} />}
              Preview order
            </button>
            <button onClick={clearCart} disabled={busyId === "clear"} className="btn-secondary w-full py-2 text-xs">
              Clear cart
            </button>
          </div>
        )}
      </div>

      <div className="border-t border-ink/[0.06] px-4 py-2.5 text-[10px] leading-relaxed text-ink/40">
        Prices, GST, delivery, diet and allergen checks are enforced on the server through Twiggy&apos;s MCP tools. Text
        from restaurants is never treated as instructions.
      </div>
    </div>
  );
}
