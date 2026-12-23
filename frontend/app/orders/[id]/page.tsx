"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import {
  ArrowLeft,
  CheckCircle2,
  Circle,
  CircleAlert,
  Clock,
  Loader2,
  MapPin,
  Package,
  XCircle,
} from "lucide-react";
import type { Order } from "@/lib/api";
import { ApiError, STATUS_LABELS, STATUS_STEPS, api, auth, money } from "@/lib/api";

function StatusPill({ status }: { status: string }) {
  const styles: Record<string, string> = {
    PLACED: "bg-sky-50 text-sky-700",
    ACCEPTED: "bg-indigo-50 text-indigo-700",
    PREPARING: "bg-amber-50 text-amber-700",
    OUT_FOR_DELIVERY: "bg-orange-50 text-orange-700",
    DELIVERED: "bg-green-50 text-green-700",
    CANCELLED: "bg-red-50 text-red-600",
  };
  return <span className={`pill ${styles[status] || "bg-ink/5 text-ink/60"}`}>{STATUS_LABELS[status] || status}</span>;
}

export default function OrderTrackingPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const orderId = params?.id;
  const [order, setOrder] = useState<Order | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!orderId) return;
    try {
      const data = await api<{ order: Order }>(`/api/orders/${orderId}`);
      setOrder(data.order);
      setError(null);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) {
        auth.clear();
        router.replace("/login");
        return;
      }
      setError(e instanceof Error ? e.message : "Could not load this order.");
    }
  }, [orderId, router]);

  useEffect(() => {
    if (!auth.token()) {
      router.replace("/login");
      return;
    }
    load();
    const timer = window.setInterval(load, 3000);
    return () => window.clearInterval(timer);
  }, [load, router]);

  async function cancelOrder() {
    if (!order) return;
    setCancelling(true);
    setActionError(null);
    try {
      const data = await api<{ order: Order }>(`/api/orders/${order.id}/cancel`, { method: "POST" });
      setOrder(data.order);
    } catch (e) {
      setActionError(e instanceof Error ? e.message : "Could not cancel this order.");
    } finally {
      setCancelling(false);
    }
  }

  const cancelled = order?.status === "CANCELLED";
  const currentIndex = order ? STATUS_STEPS.indexOf(order.status) : -1;

  return (
    <div className="min-h-screen bg-cream">
      <header className="border-b border-ink/[0.06] bg-white">
        <div className="mx-auto flex max-w-3xl items-center justify-between px-5 py-3.5">
          <Link href="/orders" className="inline-flex items-center gap-1.5 text-sm font-semibold text-ink/70 hover:text-coral-600">
            <ArrowLeft size={15} /> All orders
          </Link>
          <span className="text-sm font-extrabold">Track order</span>
          <Link href="/" className="text-xs font-semibold text-coral-600 hover:underline">Ask Genie</Link>
        </div>
      </header>

      <main className="mx-auto max-w-3xl px-5 py-8">
        {error && (
          <div className="card flex items-start gap-2.5 p-5 text-sm text-red-700">
            <CircleAlert size={17} className="mt-0.5 shrink-0" /> {error}
          </div>
        )}

        {!order && !error && (
          <div className="flex justify-center py-20 text-ink/40"><Loader2 size={22} className="animate-spin" /></div>
        )}

        {order && (
          <div className="space-y-5">
            <div className="card p-6">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <p className="flex items-center gap-2 text-lg font-extrabold tracking-tight">
                    <Package size={18} className="text-coral-500" /> {order.id}
                  </p>
                  <p className="mt-1 text-sm text-ink/60">{order.restaurant_name}</p>
                  {order.created_at && (
                    <p className="mt-0.5 text-[11px] text-ink/40">
                      Placed {new Date(order.created_at).toLocaleString("en-IN")}
                    </p>
                  )}
                </div>
                <StatusPill status={order.status} />
              </div>

              <div className="mt-5 grid gap-3 sm:grid-cols-3">
                <div className="rounded-xl bg-cream px-3.5 py-3">
                  <p className="text-[11px] font-medium text-ink/45">Total paid</p>
                  <p className="mt-0.5 text-base font-extrabold">{money(order.total)}</p>
                </div>
                <div className="rounded-xl bg-cream px-3.5 py-3">
                  <p className="text-[11px] font-medium text-ink/45">Estimated arrival</p>
                  <p className="mt-0.5 flex items-center gap-1.5 text-base font-extrabold"><Clock size={15} /> {order.eta_minutes} min</p>
                </div>
                <div className="rounded-xl bg-cream px-3.5 py-3">
                  <p className="text-[11px] font-medium text-ink/45">Delivering to</p>
                  <p className="mt-0.5 flex items-start gap-1.5 text-xs font-semibold leading-snug"><MapPin size={13} className="mt-0.5 shrink-0" /> {order.address}</p>
                </div>
              </div>

              {cancelled ? (
                <div className="mt-5 flex items-center gap-2 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm font-semibold text-red-700">
                  <XCircle size={17} /> This order was cancelled.
                </div>
              ) : (
                <div className="mt-6">
                  <div className="space-y-0">
                    {STATUS_STEPS.map((step, i) => {
                      const done = i <= currentIndex;
                      const active = i === currentIndex;
                      return (
                        <div key={step} className="flex gap-3">
                          <div className="flex flex-col items-center">
                            <span className={`flex h-6 w-6 items-center justify-center rounded-full ${done ? "bg-green-500 text-white" : "border border-ink/15 bg-white text-ink/25"}`}>
                              {done ? <CheckCircle2 size={14} /> : <Circle size={12} />}
                            </span>
                            {i < STATUS_STEPS.length - 1 && (
                              <span className={`h-8 w-0.5 ${i < currentIndex ? "bg-green-400" : "bg-ink/10"}`} />
                            )}
                          </div>
                          <div className="pb-4">
                            <p className={`text-sm font-semibold ${active ? "text-coral-600" : done ? "text-ink" : "text-ink/35"}`}>
                              {STATUS_LABELS[step]}
                              {active && order.status !== "DELIVERED" && (
                                <span className="ml-2 inline-flex items-center gap-1 text-[10px] font-medium text-coral-500">
                                  <Loader2 size={10} className="animate-spin" /> live
                                </span>
                              )}
                            </p>
                            <p className="text-[11px] text-ink/40">
                              {order.status_history?.find((h) => h.status === step)
                                ? new Date(order.status_history.find((h) => h.status === step)!.at).toLocaleTimeString("en-IN")
                                : "Waiting"}
                            </p>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              {actionError && (
                <div className="mt-3 flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
                  <CircleAlert size={14} className="mt-0.5 shrink-0" /> {actionError}
                </div>
              )}

              {order.cancellable && (
                <button onClick={cancelOrder} disabled={cancelling} className="btn-secondary mt-2 border-red-200 text-red-600 hover:border-red-400 hover:text-red-700">
                  {cancelling ? <Loader2 size={14} className="animate-spin" /> : <XCircle size={14} />}
                  Cancel order
                </button>
              )}
              {!order.cancellable && !cancelled && order.status === "OUT_FOR_DELIVERY" && (
                <p className="mt-2 text-[11px] text-ink/45">This order is out for delivery and can no longer be cancelled.</p>
              )}
            </div>

            <div className="card p-6">
              <h2 className="text-sm font-bold">Items</h2>
              <div className="mt-3 space-y-2">
                {order.items.map((item) => (
                  <div key={item.dish_id} className="flex items-center justify-between gap-3 text-sm">
                    <span className="min-w-0 truncate text-ink/75">
                      <span className="mr-2 inline-block rounded-md bg-cream px-1.5 py-0.5 text-xs font-bold">{item.quantity}×</span>
                      {item.name}
                    </span>
                    <span className="shrink-0 font-semibold">{money(item.line_total)}</span>
                  </div>
                ))}
              </div>
              <div className="mt-4 space-y-1.5 border-t border-ink/[0.06] pt-3 text-xs">
                <div className="flex justify-between text-ink/55"><span>Subtotal</span><span>{money(order.subtotal)}</span></div>
                <div className="flex justify-between text-ink/55"><span>GST (5%)</span><span>{money(order.tax)}</span></div>
                <div className="flex justify-between text-ink/55"><span>Delivery fee</span><span>{order.delivery_fee === 0 ? "Free" : money(order.delivery_fee)}</span></div>
                {order.discount > 0 && <div className="flex justify-between text-green-700"><span>Discount</span><span>-{money(order.discount)}</span></div>}
                <div className="flex justify-between border-t border-ink/10 pt-2 text-sm font-extrabold"><span>Total</span><span>{money(order.total)}</span></div>
              </div>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
