"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, ArrowRight, Clock, Loader2, Package, ReceiptText } from "lucide-react";
import type { Order } from "@/lib/api";
import { ApiError, STATUS_LABELS, api, auth, money } from "@/lib/api";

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

export default function OrdersPage() {
  const router = useRouter();
  const [orders, setOrders] = useState<Order[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!auth.token()) {
      router.replace("/login");
      return;
    }
    api<{ orders: Order[] }>("/api/orders")
      .then((d) => setOrders(d.orders))
      .catch((e) => {
        if (e instanceof ApiError && e.status === 401) {
          auth.clear();
          router.replace("/login");
        } else setError(e instanceof Error ? e.message : "Could not load your orders.");
      });
  }, [router]);

  return (
    <div className="min-h-screen bg-cream">
      <header className="border-b border-ink/[0.06] bg-white">
        <div className="mx-auto flex max-w-3xl items-center justify-between px-5 py-3.5">
          <Link href="/" className="inline-flex items-center gap-1.5 text-sm font-semibold text-ink/70 hover:text-coral-600">
            <ArrowLeft size={15} /> Back to Genie
          </Link>
          <span className="text-sm font-extrabold">Order history</span>
          <span className="w-20" />
        </div>
      </header>

      <main className="mx-auto max-w-3xl px-5 py-8">
        <h1 className="text-xl font-extrabold tracking-tight">Your orders</h1>
        <p className="mt-1 text-sm text-ink/50">Track live status or revisit a past meal.</p>

        {error && <div className="mt-5 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>}

        {orders === null && !error && (
          <div className="flex justify-center py-20 text-ink/40"><Loader2 size={22} className="animate-spin" /></div>
        )}

        {orders && orders.length === 0 && (
          <div className="mt-8 flex flex-col items-center rounded-3xl border border-dashed border-ink/10 bg-white px-6 py-14 text-center">
            <span className="flex h-14 w-14 items-center justify-center rounded-2xl bg-brand-50 text-coral-500"><Package size={24} /></span>
            <p className="mt-4 text-sm font-bold">No orders yet</p>
            <p className="mt-1 max-w-sm text-xs leading-relaxed text-ink/50">
              Ask Genie for a recommendation, confirm the preview, and your orders will appear here with live tracking.
            </p>
            <Link href="/" className="btn-primary mt-5">Start chatting <ArrowRight size={14} /></Link>
          </div>
        )}

        <div className="mt-6 space-y-3">
          {orders?.map((o) => (
            <Link key={o.id} href={`/orders/${o.id}`} className="card block p-4 transition hover:border-coral-300">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="text-sm font-bold">{o.id}</p>
                    <StatusPill status={o.status} />
                  </div>
                  <p className="mt-1 truncate text-xs font-medium text-ink/70">{o.restaurant_name}</p>
                  <p className="mt-0.5 text-[11px] text-ink/50">
                    {o.items.map((i) => `${i.quantity}× ${i.name}`).join(", ")}
                  </p>
                  <p className="mt-1.5 flex items-center gap-1.5 text-[11px] text-ink/45">
                    <Clock size={11} /> ETA {o.eta_minutes} min · {o.created_at ? new Date(o.created_at).toLocaleString("en-IN") : ""}
                  </p>
                </div>
                <div className="shrink-0 text-right">
                  <p className="text-sm font-extrabold">{money(o.total)}</p>
                  <p className="mt-1 inline-flex items-center gap-1 text-[11px] font-semibold text-coral-600">
                    <ReceiptText size={12} /> Details <ArrowRight size={11} />
                  </p>
                </div>
              </div>
            </Link>
          ))}
        </div>
      </main>
    </div>
  );
}
