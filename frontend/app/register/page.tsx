"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, CircleAlert, Loader2, UserPlus, UtensilsCrossed } from "lucide-react";
import { ApiError, api } from "@/lib/api";

const STEPS = ["Create account", "Verify email", "Food profile", "Ready"];

export default function RegisterPage() {
  const router = useRouter();
  const [form, setForm] = useState({ name: "", email: "", password: "" });
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const data = await api<{ requires_verification: boolean; email: string }>(
        "/api/auth/register",
        {
          method: "POST",
          body: {
            name: form.name.trim(),
            email: form.email.trim().toLowerCase(),
            password: form.password,
          },
        },
      );
      router.push(`/verify-email?email=${encodeURIComponent(data.email || form.email)}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not create your account.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-ivory px-4 py-10">
      <div className="w-full max-w-md">
        <div className="mb-5 flex items-center justify-center gap-3">
          <span className="flex h-11 w-11 items-center justify-center rounded-2xl bg-forest-700 text-gold-300 shadow-soft">
            <UtensilsCrossed size={20} />
          </span>
          <div className="leading-tight">
            <p className="text-base font-bold tracking-tight text-charcoal">Twiggy Genie</p>
            <p className="text-xs text-charcoal/55">Good food, ordered by conversation.</p>
          </div>
        </div>

        <section className="rounded-3xl border border-charcoal/[0.06] bg-white p-7 shadow-card sm:p-9">
          <div className="mb-6">
            <div className="flex flex-wrap items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wide text-charcoal/35">
              {STEPS.map((step, index) => (
                <span key={step} className="inline-flex items-center gap-1.5">
                  {index > 0 && <span aria-hidden>→</span>}
                  <span className={index === 0 ? "text-forest-700" : undefined}>{step}</span>
                </span>
              ))}
            </div>
            <h1 className="mt-4 text-2xl font-bold tracking-tight text-charcoal">Create your account</h1>
            <p className="mt-1.5 text-sm text-charcoal/55">
              Start with your name, email and a password. Next we&apos;ll verify your email, then set up your food profile.
            </p>
          </div>

          <form onSubmit={submit} className="space-y-5">
            <div>
              <label htmlFor="reg-name" className="mb-1.5 block text-xs font-semibold text-charcoal/75">
                Full name
              </label>
              <input
                id="reg-name"
                className="input"
                value={form.name}
                onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
                required
                placeholder="Priya Sharma"
                autoComplete="name"
                disabled={loading}
              />
            </div>
            <div>
              <label htmlFor="reg-email" className="mb-1.5 block text-xs font-semibold text-charcoal/75">
                Email address
              </label>
              <input
                id="reg-email"
                type="email"
                className="input"
                value={form.email}
                onChange={(e) => setForm((f) => ({ ...f, email: e.target.value }))}
                required
                placeholder="you@example.com"
                autoComplete="email"
                disabled={loading}
              />
            </div>
            <div>
              <label htmlFor="reg-password" className="mb-1.5 block text-xs font-semibold text-charcoal/75">
                Password
              </label>
              <input
                id="reg-password"
                type="password"
                className="input"
                value={form.password}
                onChange={(e) => setForm((f) => ({ ...f, password: e.target.value }))}
                required
                minLength={6}
                placeholder="At least 6 characters"
                autoComplete="new-password"
                disabled={loading}
              />
            </div>

            {error && (
              <div
                role="alert"
                className="flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 px-3.5 py-3 text-xs font-medium text-red-700"
              >
                <CircleAlert size={15} className="mt-0.5 shrink-0" />
                <span>{error}</span>
              </div>
            )}

            <button type="submit" disabled={loading} aria-busy={loading} className="btn-primary w-full py-3">
              {loading ? (
                <>
                  <Loader2 size={15} className="animate-spin" /> Creating account…
                </>
              ) : (
                <>
                  <UserPlus size={15} /> Continue
                </>
              )}
            </button>
          </form>

          <p className="mt-6 text-center text-xs text-charcoal/55">
            Already have an account?{" "}
            <Link href="/login" className="inline-flex items-center gap-1 font-semibold text-forest-700 hover:underline">
              Sign in <ArrowRight size={12} />
            </Link>
          </p>
        </section>
      </div>
    </div>
  );
}
