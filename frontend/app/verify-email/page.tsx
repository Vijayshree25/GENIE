"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  CheckCircle2,
  CircleAlert,
  Loader2,
  Mail,
  RefreshCw,
  ShieldCheck,
  UtensilsCrossed,
} from "lucide-react";
import type { User } from "@/lib/api";
import { ApiError, api, auth } from "@/lib/api";

const OTP_LENGTH = 6;

export default function VerifyEmailPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [digits, setDigits] = useState<string[]>(Array(OTP_LENGTH).fill(""));
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [verifying, setVerifying] = useState(false);
  const [resending, setResending] = useState(false);
  const [cooldown, setCooldown] = useState(0);
  const [verified, setVerified] = useState(false);
  const inputsRef = useRef<Array<HTMLInputElement | null>>([]);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const initial = (params.get("email") || "").trim().toLowerCase();
    if (initial) {
      setEmail(initial);
      setCooldown(60);
    }
  }, []);

  useEffect(() => {
    if (cooldown <= 0) return;
    const timer = window.setInterval(() => {
      setCooldown((value) => (value <= 1 ? 0 : value - 1));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [cooldown]);

  function focusBox(index: number) {
    inputsRef.current[index]?.focus();
  }

  function setDigit(index: number, raw: string) {
    const value = raw.replace(/\D/g, "").slice(-1);
    setDigits((prev) => {
      const next = [...prev];
      next[index] = value;
      return next;
    });
    if (value) focusBox(Math.min(OTP_LENGTH - 1, index + 1));
  }

  function handleKeyDown(index: number, e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === "Backspace" && !digits[index] && index > 0) {
      focusBox(index - 1);
    } else if (e.key === "ArrowLeft") {
      e.preventDefault();
      focusBox(Math.max(0, index - 1));
    } else if (e.key === "ArrowRight") {
      e.preventDefault();
      focusBox(Math.min(OTP_LENGTH - 1, index + 1));
    } else if (e.key === "Enter") {
      e.preventDefault();
      void verify();
    }
  }

  function handlePaste(e: React.ClipboardEvent<HTMLInputElement>) {
    const paste = e.clipboardData.getData("text").replace(/\D/g, "").slice(0, OTP_LENGTH);
    if (!paste) return;
    e.preventDefault();
    const next = Array(OTP_LENGTH).fill("");
    paste.split("").forEach((char, i) => {
      next[i] = char;
    });
    setDigits(next);
    focusBox(Math.min(OTP_LENGTH - 1, paste.length - 1));
  }

  async function verify() {
    setError(null);
    setNotice(null);
    if (!email.trim()) {
      setError("Enter the email address you registered with.");
      return;
    }
    const otp = digits.join("");
    if (otp.length !== OTP_LENGTH) {
      setError("Enter all 6 digits from your verification email.");
      return;
    }
    setVerifying(true);
    try {
      const data = await api<{ token?: string; user?: User }>("/api/auth/verify-otp", {
        method: "POST",
        body: { email: email.trim().toLowerCase(), otp },
      });
      const nextPath = data.user?.onboarding_completed === false ? "/onboarding" : "/";
      if (data.token && data.user) {
        auth.save(data.token, data.user);
      }
      setVerified(true);
      setError(null);
      window.setTimeout(() => router.push(data.token ? nextPath : "/login"), 900);
    } catch (err) {
      const detail = err instanceof ApiError ? err.detail : undefined;
      const extra =
        detail && typeof detail === "object" && "attempts_remaining" in detail
          ? ` ${String((detail as { attempts_remaining?: number }).attempts_remaining)} attempt(s) left.`
          : "";
      setError(
        err instanceof ApiError
          ? `${err.message}${extra}`
          : "Could not verify your email. Please try again.",
      );
    } finally {
      setVerifying(false);
    }
  }

  async function resend() {
    if (cooldown > 0 || resending) return;
    setError(null);
    setNotice(null);
    if (!email.trim()) {
      setError("Enter the email address you registered with.");
      return;
    }
    setResending(true);
    try {
      const data = await api<{ resend_after_seconds?: number }>("/api/auth/resend-otp", {
        method: "POST",
        body: { email: email.trim().toLowerCase() },
      });
      setDigits(Array(OTP_LENGTH).fill(""));
      focusBox(0);
      setCooldown(data.resend_after_seconds || 60);
      setNotice("A new 6-digit code has been sent. The previous code is no longer valid.");
    } catch (err) {
      if (err instanceof ApiError) {
        const detail = err.detail as { retry_after_seconds?: number } | undefined;
        if (detail && typeof detail === "object" && detail.retry_after_seconds) {
          setCooldown(detail.retry_after_seconds);
        }
        setError(err.message);
      } else {
        setError("Could not resend the code. Please try again.");
      }
    } finally {
      setResending(false);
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
          {verified ? (
            <div className="py-6 text-center" role="status" aria-live="polite">
              <span className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-sage text-forest-700">
                <CheckCircle2 size={28} />
              </span>
              <h1 className="mt-4 text-xl font-bold tracking-tight text-charcoal">Email verified</h1>
              <p className="mt-1.5 text-sm text-charcoal/55">
                Your account is ready. Setting up your food profile…
              </p>
              <Link
                href="/onboarding"
                className="btn-primary mt-5 inline-flex w-full items-center justify-center gap-2"
              >
                Continue to food profile <ArrowRight size={14} />
              </Link>
            </div>
          ) : (
            <>
              <div className="mb-6">
                <span className="inline-flex items-center gap-1.5 rounded-full bg-sage/60 px-3 py-1 text-[11px] font-semibold text-forest-700">
                  <ShieldCheck size={12} className="text-gold-500" />
                  Email verification
                </span>
                <h1 className="mt-4 flex items-center gap-2 text-2xl font-bold tracking-tight text-charcoal">
                  <Mail size={21} className="text-forest-700" /> Check your inbox
                </h1>
                <p className="mt-1.5 text-sm leading-relaxed text-charcoal/55">
                  Enter the 6-digit code we sent to your email. It expires in 5 minutes.
                </p>
              </div>

              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void verify();
                }}
                className="space-y-5"
              >
                <div>
                  <label htmlFor="verify-email" className="mb-1.5 block text-xs font-semibold text-charcoal/75">
                    Email address
                  </label>
                  <input
                    id="verify-email"
                    type="email"
                    className="input"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@example.com"
                    autoComplete="email"
                    disabled={verifying}
                    required
                  />
                </div>

                <div>
                  <span className="mb-1.5 block text-xs font-semibold text-charcoal/75">
                    Verification code
                  </span>
                  <div className="flex justify-between gap-2" onPaste={handlePaste}>
                    {digits.map((digit, index) => (
                      <input
                        key={index}
                        ref={(el) => {
                          inputsRef.current[index] = el;
                        }}
                        inputMode="numeric"
                        autoComplete={index === 0 ? "one-time-code" : "off"}
                        pattern="[0-9]*"
                        maxLength={1}
                        aria-label={`Digit ${index + 1} of ${OTP_LENGTH}`}
                        className="h-12 w-full rounded-xl border border-charcoal/10 bg-white text-center text-lg font-bold text-charcoal outline-none transition focus:border-forest-500 focus:ring-2 focus:ring-forest-500/15 disabled:opacity-60"
                        value={digit}
                        onChange={(e) => setDigit(index, e.target.value)}
                        onKeyDown={(e) => handleKeyDown(index, e)}
                        disabled={verifying}
                      />
                    ))}
                  </div>
                </div>

                {error && (
                  <div
                    role="alert"
                    aria-live="assertive"
                    className="flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 px-3.5 py-3 text-xs font-medium leading-relaxed text-red-700"
                  >
                    <CircleAlert size={15} className="mt-0.5 shrink-0" />
                    <span>{error}</span>
                  </div>
                )}

                {notice && (
                  <div
                    role="status"
                    className="flex items-start gap-2.5 rounded-xl border border-forest-700/10 bg-sage/45 px-3.5 py-3 text-xs font-medium leading-relaxed text-forest-700"
                  >
                    <CheckCircle2 size={15} className="mt-0.5 shrink-0" />
                    <span>{notice}</span>
                  </div>
                )}

                <button type="submit" disabled={verifying} aria-busy={verifying} className="btn-primary w-full py-3">
                  {verifying ? (
                    <>
                      <Loader2 size={16} className="animate-spin" /> Verifying…
                    </>
                  ) : (
                    <>
                      <ShieldCheck size={16} /> Verify email
                    </>
                  )}
                </button>
              </form>

              <div className="mt-6 flex flex-wrap items-center justify-between gap-2 border-t border-charcoal/[0.06] pt-4 text-xs text-charcoal/55">
                <span>Didn&apos;t get the code?</span>
                <button
                  type="button"
                  onClick={resend}
                  disabled={resending || cooldown > 0}
                  className="inline-flex items-center gap-1.5 font-semibold text-forest-700 transition hover:text-forest-500 disabled:cursor-not-allowed disabled:text-charcoal/35"
                >
                  {resending ? (
                    <Loader2 size={13} className="animate-spin" />
                  ) : (
                    <RefreshCw size={13} />
                  )}
                  {cooldown > 0 ? `Resend in ${cooldown}s` : "Resend code"}
                </button>
              </div>
            </>
          )}
        </section>

        <p className="mt-6 text-center text-xs text-charcoal/45">
          <Link href="/login" className="font-semibold text-forest-700 hover:underline">
            Back to sign in
          </Link>{" "}
          ·{" "}
          <Link href="/register" className="font-semibold text-forest-700 hover:underline">
            Create an account
          </Link>
        </p>
      </div>
    </div>
  );
}
