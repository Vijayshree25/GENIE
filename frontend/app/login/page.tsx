"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, CircleAlert, Loader2, LogIn, UtensilsCrossed } from "lucide-react";
import type { User } from "@/lib/api";
import { ApiError, api, auth } from "@/lib/api";

export default function LoginPage() {
  const router = useRouter();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const data = await api<{ token: string; user: User }>("/api/auth/login", {
        method: "POST",
        body: { username, password },
      });
      auth.save(data.token, data.user);
      router.push("/");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not sign in.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-cream px-4 py-10">
      <div className="grid w-full max-w-4xl overflow-hidden rounded-3xl border border-ink/[0.06] bg-white shadow-card md:grid-cols-2">
        <div className="relative hidden flex-col justify-between bg-gradient-to-br from-coral-500 via-brand-500 to-amber-400 p-8 text-white md:flex">
          <div className="flex items-center gap-2 font-extrabold">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-white/20">
              <UtensilsCrossed size={18} />
            </span>
            Twiggy Genie
          </div>
          <div>
            <h2 className="text-2xl font-extrabold leading-tight">Good food, ordered by conversation.</h2>
            <p className="mt-2 text-sm leading-relaxed text-white/85">
              Tell Genie your cravings, budget, diet and allergies. It searches real restaurants through secure MCP tools
              and always confirms before placing an order.
            </p>
            <div className="mt-5 flex flex-wrap gap-2 text-[11px] font-semibold">
              <span className="rounded-full bg-white/20 px-3 py-1">Allergen-safe</span>
              <span className="rounded-full bg-white/20 px-3 py-1">Diet-aware</span>
              <span className="rounded-full bg-white/20 px-3 py-1">Two-step confirmation</span>
            </div>
          </div>
          <p className="text-[11px] text-white/70">120 restaurants · 3,000 dishes · 6 cities</p>
        </div>

        <div className="p-7 sm:p-9">
          <h1 className="text-xl font-extrabold tracking-tight">Welcome back</h1>
          <p className="mt-1 text-sm text-ink/55">Sign in to continue to your Twiggy Genie account.</p>

          <form onSubmit={submit} className="mt-6 space-y-4">
            <div>
              <label className="mb-1.5 block text-xs font-semibold text-ink/70" htmlFor="username">Username</label>
              <input id="username" className="input" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" required placeholder="demo" />
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-semibold text-ink/70" htmlFor="password">Password</label>
              <input id="password" type="password" className="input" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required placeholder="••••••••" />
            </div>
            {error && (
              <div className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
                <CircleAlert size={14} className="mt-0.5 shrink-0" /> {error}
              </div>
            )}
            <button type="submit" disabled={loading} className="btn-primary w-full">
              {loading ? <Loader2 size={15} className="animate-spin" /> : <LogIn size={15} />}
              Sign in
            </button>
          </form>

          <div className="mt-5 rounded-xl bg-cream px-3.5 py-3 text-xs text-ink/60">
            <p className="font-semibold text-ink/75">Try the demo account</p>
            <p className="mt-0.5">Username <code className="rounded bg-white px-1">demo</code> · Password <code className="rounded bg-white px-1">demo1234</code></p>
          </div>

          <p className="mt-6 text-center text-xs text-ink/55">
            New to Twiggy Genie?{" "}
            <Link href="/register" className="inline-flex items-center gap-1 font-semibold text-coral-600 hover:underline">
              Create an account <ArrowRight size={12} />
            </Link>
          </p>
        </div>
      </div>
    </div>
  );
}
