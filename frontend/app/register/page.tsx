"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, CircleAlert, Loader2, UserPlus, UtensilsCrossed } from "lucide-react";
import type { User } from "@/lib/api";
import { ALLERGEN_OPTIONS, ApiError, CITIES, DIETS, api, auth } from "@/lib/api";

export default function RegisterPage() {
  const router = useRouter();
  const [form, setForm] = useState({
    username: "", password: "", name: "", city: "Bengaluru", diet: "veg", budget: 500, address: "",
  });
  const [allergens, setAllergens] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  function set<K extends keyof typeof form>(key: K, value: (typeof form)[K]) {
    setForm((f) => ({ ...f, [key]: value }));
  }

  function toggleAllergen(a: string) {
    setAllergens((prev) => (prev.includes(a) ? prev.filter((x) => x !== a) : [...prev, a]));
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const data = await api<{ token: string; user: User }>("/api/auth/register", {
        method: "POST",
        body: { ...form, budget: Number(form.budget), allergens },
      });
      auth.save(data.token, data.user);
      router.push("/");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not create your account.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-cream px-4 py-10">
      <div className="w-full max-w-2xl rounded-3xl border border-ink/[0.06] bg-white p-7 shadow-card sm:p-9">
        <div className="flex items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-coral-500 to-brand-500 text-white shadow-soft">
            <UtensilsCrossed size={18} />
          </span>
          <div>
            <h1 className="text-xl font-extrabold tracking-tight">Create your Twiggy Genie account</h1>
            <p className="text-xs text-ink/50">Your diet, allergies and budget keep every recommendation safe.</p>
          </div>
        </div>

        <form onSubmit={submit} className="mt-6 grid gap-4 sm:grid-cols-2">
          <div>
            <label className="mb-1.5 block text-xs font-semibold text-ink/70">Username</label>
            <input className="input" value={form.username} onChange={(e) => set("username", e.target.value)} required minLength={3} placeholder="e.g. priya_foodie" autoComplete="username" />
          </div>
          <div>
            <label className="mb-1.5 block text-xs font-semibold text-ink/70">Password</label>
            <input type="password" className="input" value={form.password} onChange={(e) => set("password", e.target.value)} required minLength={6} placeholder="At least 6 characters" autoComplete="new-password" />
          </div>
          <div>
            <label className="mb-1.5 block text-xs font-semibold text-ink/70">Full name</label>
            <input className="input" value={form.name} onChange={(e) => set("name", e.target.value)} placeholder="Priya Sharma" />
          </div>
          <div>
            <label className="mb-1.5 block text-xs font-semibold text-ink/70">City</label>
            <select className="input" value={form.city} onChange={(e) => set("city", e.target.value)}>
              {CITIES.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </div>
          <div>
            <label className="mb-1.5 block text-xs font-semibold text-ink/70">Dietary preference</label>
            <select className="input" value={form.diet} onChange={(e) => set("diet", e.target.value)}>
              {DIETS.map((d) => <option key={d.value} value={d.value}>{d.label}</option>)}
            </select>
          </div>
          <div>
            <label className="mb-1.5 block text-xs font-semibold text-ink/70">Default budget (₹)</label>
            <input type="number" min={0} className="input" value={form.budget} onChange={(e) => set("budget", Number(e.target.value))} />
          </div>
          <div className="sm:col-span-2">
            <label className="mb-1.5 block text-xs font-semibold text-ink/70">Delivery address</label>
            <input className="input" value={form.address} onChange={(e) => set("address", e.target.value)} placeholder="Flat / street / area" />
          </div>
          <div className="sm:col-span-2">
            <label className="mb-2 block text-xs font-semibold text-ink/70">Allergens to avoid</label>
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
            <div className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700 sm:col-span-2">
              <CircleAlert size={14} className="mt-0.5 shrink-0" /> {error}
            </div>
          )}

          <div className="sm:col-span-2">
            <button type="submit" disabled={loading} className="btn-primary w-full">
              {loading ? <Loader2 size={15} className="animate-spin" /> : <UserPlus size={15} />}
              Create account
            </button>
          </div>
        </form>

        <p className="mt-5 text-center text-xs text-ink/55">
          Already have an account?{" "}
          <Link href="/login" className="inline-flex items-center gap-1 font-semibold text-coral-600 hover:underline">
            Sign in <ArrowRight size={12} />
          </Link>
        </p>
      </div>
    </div>
  );
}
