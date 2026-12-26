"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  CheckCircle2,
  CircleAlert,
  Eye,
  EyeOff,
  Leaf,
  Loader2,
  Lock,
  LogIn,
  ShieldCheck,
  User as UserIcon,
  UtensilsCrossed,
} from "lucide-react";
import type { User } from "@/lib/api";
import { ApiError, api, auth } from "@/lib/api";

const DEMO_USERNAME = "demo";
const DEMO_PASSWORD = "demo1234";

const FEATURES = [
  {
    icon: ShieldCheck,
    title: "Allergen-safe",
    copy: "Every dish is checked against your allergen profile before it reaches your plate.",
  },
  {
    icon: Leaf,
    title: "Diet-aware",
    copy: "Veg, Jain, eggetarian or non-veg — Genie respects your diet in every suggestion.",
  },
  {
    icon: CheckCircle2,
    title: "Two-step confirmation",
    copy: "Nothing is ordered until you review the cart and confirm it yourself.",
  },
];

export default function LoginPage() {
  const router = useRouter();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [needsVerification, setNeedsVerification] = useState(false);
  const [loading, setLoading] = useState(false);

  function applyDemo() {
    setUsername(DEMO_USERNAME);
    setPassword(DEMO_PASSWORD);
    setError(null);
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setNeedsVerification(false);
    if (!username.trim() || !password) {
      setError("Please enter your email/username and password.");
      return;
    }
    setLoading(true);
    try {
      const data = await api<{ token: string; user: User }>("/api/auth/login", {
        method: "POST",
        body: { username, password },
      });
      auth.save(data.token, data.user);
      router.push(data.user.onboarding_completed === false ? "/onboarding" : "/");
    } catch (err) {
      const apiErr = err instanceof ApiError ? err : null;
      setError(apiErr ? apiErr.message : "Could not sign in.");
      setNeedsVerification(Boolean(apiErr && apiErr.code === "EMAIL_NOT_VERIFIED"));
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen bg-ivory lg:grid lg:grid-cols-[1.08fr_0.92fr]">
      {/* Brand panel */}
      <aside className="relative hidden overflow-hidden bg-forest-700 text-white lg:flex lg:flex-col lg:justify-between lg:p-12 xl:p-16">
        {/* Soft decorative glows */}
        <div aria-hidden className="pointer-events-none absolute -left-24 top-24 h-72 w-72 rounded-full bg-forest-500/40 blur-3xl" />
        <div aria-hidden className="pointer-events-none absolute -right-20 bottom-10 h-80 w-80 rounded-full bg-gold-400/10 blur-3xl" />

        {/* Decorative plate / leaf illustration */}
        <svg
          aria-hidden
          viewBox="0 0 360 360"
          className="pointer-events-none absolute -right-16 bottom-16 h-80 w-80 opacity-[0.16] xl:h-96 xl:w-96"
          fill="none"
        >
          <circle cx="180" cy="180" r="140" stroke="#FAF8F2" strokeWidth="2" />
          <circle cx="180" cy="180" r="104" stroke="#C6A66B" strokeWidth="2" strokeDasharray="6 8" />
          <circle cx="180" cy="180" r="66" stroke="#FAF8F2" strokeWidth="2" />
          <path d="M180 114c22 18 34 42 34 66s-12 48-34 66c-22-18-34-42-34-66s12-48 34-66Z" stroke="#C6A66B" strokeWidth="2" />
          <path d="M180 132v96" stroke="#FAF8F2" strokeWidth="2" strokeLinecap="round" />
          <path d="M140 60c14 4 22 16 22 30-14-4-22-16-22-30Z" fill="#C6A66B" />
          <path d="M226 264c-14-4-22-16-22-30 14 4 22 16 22 30Z" fill="#C6A66B" />
        </svg>

        {/* Logo */}
        <div className="relative flex items-center gap-3">
          <span className="flex h-11 w-11 items-center justify-center rounded-2xl bg-white/10 ring-1 ring-inset ring-white/15">
            <UtensilsCrossed size={20} className="text-gold-300" />
          </span>
          <div className="leading-tight">
            <p className="text-[15px] font-bold tracking-tight">Twiggy Genie</p>
            <p className="text-[11px] font-medium tracking-wide text-sage/70">Conversational food ordering</p>
          </div>
        </div>

        {/* Headline & description */}
        <div className="relative max-w-xl py-10">
          <div className="flex items-center gap-2.5 text-[11px] font-semibold uppercase tracking-[0.18em] text-gold-300">
            <span className="h-px w-8 bg-gold-400/70" />
            MCP-powered food concierge
          </div>
          <h1 className="mt-5 font-display text-4xl font-semibold leading-[1.12] tracking-tight xl:text-[3.25rem]">
            Good food, ordered by conversation.
          </h1>
          <p className="mt-5 max-w-lg text-[15px] leading-relaxed text-sage/85">
            Tell Genie your cravings, budget, diet and allergies. It searches real restaurants through secure MCP tools
            and always confirms before placing an order.
          </p>

          <ul className="mt-9 space-y-4">
            {FEATURES.map((f) => (
              <li key={f.title} className="flex items-start gap-3.5">
                <span className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-white/[0.08] ring-1 ring-inset ring-white/10">
                  <f.icon size={17} className="text-gold-300" />
                </span>
                <div>
                  <p className="text-sm font-semibold text-white">{f.title}</p>
                  <p className="mt-0.5 text-[13px] leading-snug text-sage/70">{f.copy}</p>
                </div>
              </li>
            ))}
          </ul>
        </div>

        {/* Stats */}
        <div className="relative flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-white/10 pt-6 text-[12px] font-medium text-sage/80">
          <span><strong className="font-semibold text-white">120</strong> restaurants</span>
          <span className="h-1 w-1 rounded-full bg-gold-400/70" />
          <span><strong className="font-semibold text-white">3,000</strong> dishes</span>
          <span className="h-1 w-1 rounded-full bg-gold-400/70" />
          <span><strong className="font-semibold text-white">6</strong> cities</span>
        </div>
      </aside>

      {/* Form panel */}
      <main className="flex min-h-screen flex-col items-center justify-center px-5 py-10 sm:px-8 lg:px-12">
        {/* Compact branding for mobile / tablet */}
        <div className="mb-6 flex w-full max-w-md items-center gap-3 lg:hidden">
          <span className="flex h-11 w-11 items-center justify-center rounded-2xl bg-forest-700 text-gold-300 shadow-soft">
            <UtensilsCrossed size={20} />
          </span>
          <div className="leading-tight">
            <p className="text-base font-bold tracking-tight text-charcoal">Twiggy Genie</p>
            <p className="text-xs text-charcoal/55">Good food, ordered by conversation.</p>
          </div>
        </div>

        <section
          aria-labelledby="login-heading"
          className="w-full max-w-md rounded-3xl border border-charcoal/[0.06] bg-white p-7 shadow-card sm:p-9"
        >
          <div className="mb-7">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-sage/60 px-3 py-1 text-[11px] font-semibold text-forest-700">
              <span className="h-1.5 w-1.5 rounded-full bg-gold-400" />
              Account sign in
            </span>
            <h2 id="login-heading" className="mt-4 text-2xl font-bold tracking-tight text-charcoal">
              Welcome back
            </h2>
            <p className="mt-1.5 text-sm text-charcoal/55">Sign in to continue to your Twiggy Genie account.</p>
          </div>

          <form onSubmit={submit} className="space-y-5" noValidate>
            <div>
              <label htmlFor="username" className="mb-1.5 block text-xs font-semibold text-charcoal/75">
                Email or username
              </label>
              <div className="relative">
                <UserIcon
                  size={16}
                  aria-hidden
                  className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-charcoal/35"
                />
                <input
                  id="username"
                  name="username"
                  type="text"
                  className="input pl-10"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  autoComplete="username"
                  placeholder="you@example.com or demo"
                  aria-invalid={error ? true : undefined}
                  disabled={loading}
                  required
                />
              </div>
            </div>

            <div>
              <label htmlFor="password" className="mb-1.5 block text-xs font-semibold text-charcoal/75">
                Password
              </label>
              <div className="relative">
                <Lock
                  size={16}
                  aria-hidden
                  className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-charcoal/35"
                />
                <input
                  id="password"
                  name="password"
                  type={showPassword ? "text" : "password"}
                  className="input pl-10 pr-11"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  autoComplete="current-password"
                  placeholder="••••••••"
                  aria-invalid={error ? true : undefined}
                  disabled={loading}
                  required
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((v) => !v)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  aria-pressed={showPassword}
                  className="absolute right-2 top-1/2 flex h-8 w-8 -translate-y-1/2 items-center justify-center rounded-lg text-charcoal/45 transition hover:bg-sage/50 hover:text-forest-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-forest-500/30"
                >
                  {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
            </div>

            {error && (
              <div
                role="alert"
                aria-live="assertive"
                className="flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 px-3.5 py-3 text-xs font-medium leading-relaxed text-red-700"
              >
                <CircleAlert size={15} className="mt-0.5 shrink-0" aria-hidden />
                <div className="min-w-0">
                  <span>{error}</span>
                  {needsVerification && (
                    <Link
                      href="/verify-email"
                      className="mt-1.5 inline-flex items-center gap-1 font-semibold text-forest-700 underline underline-offset-2 transition hover:text-forest-500"
                    >
                      Verify your email <ArrowRight size={12} aria-hidden />
                    </Link>
                  )}
                </div>
              </div>
            )}

            <button type="submit" disabled={loading} aria-busy={loading} className="btn-primary w-full py-3">
              {loading ? (
                <>
                  <Loader2 size={16} className="animate-spin" aria-hidden />
                  Signing in…
                </>
              ) : (
                <>
                  <LogIn size={16} aria-hidden />
                  Sign in
                </>
              )}
            </button>
          </form>

          {/* Demo account */}
          <div className="mt-6 rounded-2xl border border-forest-700/10 bg-sage/45 px-4 py-3.5">
            <div className="flex items-center justify-between gap-3">
              <p className="text-xs font-semibold text-forest-700">Try the demo account</p>
              <button
                type="button"
                onClick={applyDemo}
                disabled={loading}
                className="text-[11px] font-semibold text-forest-700 underline decoration-gold-400/70 decoration-2 underline-offset-2 transition hover:text-forest-500 disabled:opacity-50"
              >
                Fill credentials
              </button>
            </div>
            <dl className="mt-2.5 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-charcoal/65">
              <div className="flex items-center gap-1.5">
                <dt className="font-medium text-charcoal/55">Username</dt>
                <dd><code className="rounded-md bg-white px-1.5 py-0.5 font-mono text-[11px] text-charcoal">{DEMO_USERNAME}</code></dd>
              </div>
              <div className="flex items-center gap-1.5">
                <dt className="font-medium text-charcoal/55">Password</dt>
                <dd><code className="rounded-md bg-white px-1.5 py-0.5 font-mono text-[11px] text-charcoal">{DEMO_PASSWORD}</code></dd>
              </div>
            </dl>
          </div>

          <p className="mt-7 text-center text-xs text-charcoal/55">
            New to Twiggy Genie?{" "}
            <Link
              href="/register"
              className="inline-flex items-center gap-1 font-semibold text-forest-700 underline-offset-2 transition hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-forest-500/30"
            >
              Create an account <ArrowRight size={12} aria-hidden />
            </Link>
          </p>
        </section>

        <p className="mt-6 text-center text-[11px] text-charcoal/40">
          Secure MCP tools · Allergen-aware · Order confirmation built in
        </p>
      </main>
    </div>
  );
}
