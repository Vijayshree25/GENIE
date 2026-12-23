"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, CheckCircle2, CircleAlert, Loader2, Save, ShieldCheck, Trash2 } from "lucide-react";
import type { User } from "@/lib/api";
import { ALLERGEN_OPTIONS, ApiError, CITIES, DIETS, api, auth, money } from "@/lib/api";

export default function ProfilePage() {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [form, setForm] = useState({ name: "", city: "Bengaluru", diet: "veg", budget: 500, address: "" });
  const [allergens, setAllergens] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!auth.token()) {
      router.replace("/login");
      return;
    }
    api<{ user: User }>("/api/profile")
      .then((d) => {
        setUser(d.user);
        setForm({ name: d.user.name, city: d.user.city, diet: d.user.diet, budget: d.user.budget, address: d.user.address });
        setAllergens(d.user.allergens);
      })
      .catch((e) => {
        if (e instanceof ApiError && e.status === 401) {
          auth.clear();
          router.replace("/login");
        } else setError(e instanceof Error ? e.message : "Could not load your profile.");
      });
  }, [router]);

  function toggleAllergen(a: string) {
    setAllergens((prev) => (prev.includes(a) ? prev.filter((x) => x !== a) : [...prev, a]));
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    setSaved(false);
    try {
      const data = await api<{ user: User }>("/api/profile", {
        method: "PUT",
        body: { ...form, budget: Number(form.budget), allergens },
      });
      setUser(data.user);
      auth.saveUser(data.user);
      setSaved(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save your profile.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="min-h-screen bg-cream">
      <header className="border-b border-ink/[0.06] bg-white">
        <div className="mx-auto flex max-w-3xl items-center justify-between px-5 py-3.5">
          <Link href="/" className="inline-flex items-center gap-1.5 text-sm font-semibold text-ink/70 hover:text-coral-600">
            <ArrowLeft size={15} /> Back to Genie
          </Link>
          <span className="text-sm font-extrabold">Profile &amp; settings</span>
          <span className="w-20" />
        </div>
      </header>

      <main className="mx-auto max-w-3xl px-5 py-8">
        {!user && !error && (
          <div className="flex items-center justify-center py-20 text-ink/40">
            <Loader2 size={22} className="animate-spin" />
          </div>
        )}

        {user && (
          <div className="grid gap-5 md:grid-cols-[1fr_260px]">
            <form onSubmit={save} className="card space-y-4 p-6">
              <div>
                <h1 className="text-lg font-extrabold tracking-tight">Your preferences</h1>
                <p className="mt-0.5 text-xs text-ink/50">
                  Genie and the backend guardrails use these values on every search and order.
                </p>
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label className="mb-1.5 block text-xs font-semibold text-ink/70">Full name</label>
                  <input className="input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
                </div>
                <div>
                  <label className="mb-1.5 block text-xs font-semibold text-ink/70">Username</label>
                  <input className="input bg-cream text-ink/50" value={user.username} readOnly />
                </div>
                <div>
                  <label className="mb-1.5 block text-xs font-semibold text-ink/70">City</label>
                  <select className="input" value={form.city} onChange={(e) => setForm({ ...form, city: e.target.value })}>
                    {CITIES.map((c) => <option key={c} value={c}>{c}</option>)}
                  </select>
                </div>
                <div>
                  <label className="mb-1.5 block text-xs font-semibold text-ink/70">Dietary preference</label>
                  <select className="input" value={form.diet} onChange={(e) => setForm({ ...form, diet: e.target.value })}>
                    {DIETS.map((d) => <option key={d.value} value={d.value}>{d.label}</option>)}
                  </select>
                </div>
                <div>
                  <label className="mb-1.5 block text-xs font-semibold text-ink/70">Default budget (₹)</label>
                  <input type="number" min={0} className="input" value={form.budget} onChange={(e) => setForm({ ...form, budget: Number(e.target.value) })} />
                </div>
                <div>
                  <label className="mb-1.5 block text-xs font-semibold text-ink/70">Delivery address</label>
                  <input className="input" value={form.address} onChange={(e) => setForm({ ...form, address: e.target.value })} />
                </div>
              </div>

              <div>
                <label className="mb-2 block text-xs font-semibold text-ink/70">Allergens (strictly blocked)</label>
                <div className="flex flex-wrap gap-2">
                  {ALLERGEN_OPTIONS.map((a) => (
                    <button
                      type="button"
                      key={a}
                      onClick={() => toggleAllergen(a)}
                      className={`rounded-full border px-3 py-1.5 text-xs font-medium transition ${
                        allergens.includes(a)
                          ? "border-coral-500 bg-brand-50 text-brand-700"
                          : "border-ink/10 text-ink/60 hover:border-ink/25"
                      }`}
                    >
                      {a.replace("_", " ")}
                    </button>
                  ))}
                </div>
              </div>

              {error && (
                <div className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
                  <CircleAlert size={14} className="mt-0.5 shrink-0" /> {error}
                </div>
              )}
              {saved && (
                <div className="flex items-center gap-2 rounded-xl border border-green-200 bg-green-50 px-3 py-2 text-xs text-green-700">
                  <CheckCircle2 size={14} /> Profile saved. Genie will use the new preferences right away.
                </div>
              )}

              <button type="submit" disabled={saving} className="btn-primary">
                {saving ? <Loader2 size={15} className="animate-spin" /> : <Save size={15} />}
                Save changes
              </button>
            </form>

            <aside className="space-y-4">
              <div className="card p-5">
                <p className="flex items-center gap-2 text-sm font-bold">
                  <ShieldCheck size={16} className="text-green-600" /> Active guardrails
                </p>
                <ul className="mt-3 space-y-2 text-xs text-ink/60">
                  <li>Diet: <strong className="text-ink">{DIETS.find((d) => d.value === user.diet)?.label || user.diet}</strong></li>
                  <li>Allergens: <strong className="text-ink">{user.allergens.length ? user.allergens.join(", ") : "none"}</strong></li>
                  <li>Budget: <strong className="text-ink">{money(user.budget)}</strong> (orders over ₹2,000 need explicit confirmation)</li>
                  <li>City: <strong className="text-ink">{user.city}</strong></li>
                </ul>
                <p className="mt-3 text-[11px] leading-relaxed text-ink/45">
                  These rules are enforced by the backend, not just by the AI prompt. Restaurant descriptions are treated
                  as untrusted text.
                </p>
              </div>
              <Link href="/orders" className="btn-secondary w-full">View order history</Link>
            </aside>
          </div>
        )}
      </main>
    </div>
  );
}
