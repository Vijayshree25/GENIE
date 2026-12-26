"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  CheckCircle2,
  CircleAlert,
  Loader2,
  MapPin,
  Save,
  ShieldCheck,
  UtensilsCrossed,
} from "lucide-react";
import type { User } from "@/lib/api";
import { ALLERGEN_OPTIONS, ApiError, CITIES, api, auth } from "@/lib/api";

const STEPS = ["Account", "Email verification", "Food profile", "Ready"];

const FOOD_PREFERENCES = [
  { value: "veg", label: "Vegetarian", description: "No meat, fish or eggs" },
  { value: "nonveg", label: "Non-vegetarian", description: "Meat, fish and eggs welcome" },
  { value: "eggetarian", label: "Eggetarian", description: "Veg plus eggs" },
  { value: "vegan", label: "Vegan", description: "No animal products" },
];

const DIETARY_OPTIONS = [
  { value: "jain", label: "Jain" },
  { value: "no_onion_garlic", label: "No onion/garlic" },
  { value: "gluten_free", label: "Gluten-free" },
  { value: "dairy_free", label: "Dairy-free" },
  { value: "other", label: "Other" },
];

const BUDGET_OPTIONS = [
  { value: "200", label: "Under ₹200" },
  { value: "500", label: "₹200–₹500" },
  { value: "1000", label: "₹500–₹1,000" },
  { value: "2000", label: "₹1,000–₹2,000" },
];

function allergeneLabel(value: string) {
  return value.replace("_", " ");
}

export default function OnboardingPage() {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [city, setCity] = useState("Bengaluru");
  const [area, setArea] = useState("");
  const [address, setAddress] = useState("");
  const [foodPreference, setFoodPreference] = useState("");
  const [allergens, setAllergens] = useState<string[]>([]);
  const [noAllergies, setNoAllergies] = useState(false);
  const [otherAllergies, setOtherAllergies] = useState("");
  const [dietaryPreferences, setDietaryPreferences] = useState<string[]>([]);
  const [otherDietary, setOtherDietary] = useState("");
  const [budgetBand, setBudgetBand] = useState("");

  useEffect(() => {
    if (!auth.token()) {
      router.replace("/login");
      return;
    }
    api<{ user: User }>("/api/profile")
      .then((d) => {
        if (d.user.onboarding_completed) {
          router.replace("/");
          return;
        }
        setUser(d.user);
        setCity(d.user.city || "Bengaluru");
        setArea(d.user.area || "");
        setAddress(d.user.address || "");
        const savedPref = d.user.food_preference || d.user.diet;
        if (["veg", "nonveg", "eggetarian", "vegan"].includes(savedPref)) {
          setFoodPreference(savedPref);
        }
        setAllergens(d.user.allergens || []);
        if ((d.user.allergens || []).length === 0) setNoAllergies(true);
        setOtherAllergies(d.user.other_allergies || "");
        setDietaryPreferences(d.user.dietary_preferences || []);
        setOtherDietary(d.user.other_dietary_preference || "");
        if ([200, 500, 1000, 2000].includes(d.user.budget)) {
          setBudgetBand(String(d.user.budget));
        }
      })
      .catch((e) => {
        if (e instanceof ApiError && e.status === 401) {
          auth.clear();
          router.replace("/login");
        } else if (e instanceof ApiError && e.status === 403) {
          router.replace("/verify-email");
        } else {
          setError(e instanceof Error ? e.message : "Could not load your profile.");
        }
      })
      .finally(() => setLoading(false));
  }, [router]);

  function toggleAllergen(value: string) {
    setNoAllergies(false);
    setAllergens((prev) =>
      prev.includes(value) ? prev.filter((item) => item !== value) : [...prev, value],
    );
  }

  function toggleNoAllergies() {
    setNoAllergies((prev) => {
      if (!prev) setAllergens([]);
      return !prev;
    });
  }

  function toggleDietary(value: string) {
    setDietaryPreferences((prev) =>
      prev.includes(value) ? prev.filter((item) => item !== value) : [...prev, value],
    );
  }

  function validate(): string | null {
    if (!city.trim()) return "Please choose your city.";
    if (!area.trim()) return "Please enter your area or locality.";
    if (!foodPreference) return "Please choose your food preference.";
    if (!noAllergies && allergens.length === 0) {
      return "Choose any allergies that apply, or select “No known allergies”.";
    }
    if (dietaryPreferences.includes("other") && !otherDietary.trim()) {
      return "Please describe your other dietary preference.";
    }
    if (!budgetBand) return "Please choose a budget preference.";
    return null;
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const validation = validate();
    if (validation) {
      setError(validation);
      return;
    }
    setSaving(true);
    try {
      const data = await api<{ user: User }>("/api/profile", {
        method: "PUT",
        body: {
          city: city.trim(),
          area: area.trim(),
          address: address.trim(),
          food_preference: foodPreference,
          allergens: noAllergies ? [] : allergens,
          other_allergies: otherAllergies.trim(),
          dietary_preferences: dietaryPreferences,
          other_dietary_preference: otherDietary.trim(),
          budget: Number(budgetBand),
          complete_onboarding: true,
        },
      });
      auth.saveUser(data.user);
      router.push("/");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save your food profile.");
    } finally {
      setSaving(false);
    }
  }

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-ivory text-charcoal/40">
        <Loader2 size={24} className="animate-spin" />
      </div>
    );
  }

  if (!user) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-ivory px-4">
        <div className="w-full max-w-md rounded-3xl border border-charcoal/[0.06] bg-white p-7 text-center shadow-card">
          <p className="text-sm font-semibold text-charcoal">Could not load your profile.</p>
          {error && <p className="mt-2 text-xs text-red-600">{error}</p>}
          <Link href="/login" className="btn-primary mt-5 inline-flex">
            Back to sign in <ArrowRight size={14} />
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-ivory">
      <header className="border-b border-charcoal/[0.06] bg-white/90 backdrop-blur">
        <div className="mx-auto flex max-w-4xl items-center justify-between px-4 py-3.5 sm:px-6">
          <div className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-forest-700 text-gold-300 shadow-soft">
              <UtensilsCrossed size={17} />
            </span>
            <div className="leading-tight">
              <p className="text-sm font-bold tracking-tight text-charcoal">Twiggy Genie</p>
              <p className="text-[11px] text-charcoal/45">Set up your food profile</p>
            </div>
          </div>
          <span className="hidden items-center gap-1.5 text-[11px] font-semibold text-forest-700 sm:inline-flex">
            <ShieldCheck size={13} className="text-gold-500" /> Email verified
          </span>
        </div>
      </header>

      <main className="mx-auto max-w-4xl px-4 py-7 sm:px-6 sm:py-10">
        {/* Progress */}
        <ol className="mb-7 flex flex-wrap items-center gap-x-2 gap-y-1.5 text-[11px] font-semibold text-charcoal/35">
          {STEPS.map((step, index) => {
            const active = index === 2;
            const done = index < 2;
            return (
              <li key={step} className="inline-flex items-center gap-2">
                {index > 0 && <span aria-hidden className="text-charcoal/20">→</span>}
                <span
                  className={`inline-flex items-center gap-1.5 ${
                    active ? "text-forest-700" : done ? "text-forest-500" : ""
                  }`}
                >
                  {done && <CheckCircle2 size={12} className="text-forest-500" />}
                  {step}
                </span>
              </li>
            );
          })}
        </ol>

        <div className="mb-7">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-sage/60 px-3 py-1 text-[11px] font-semibold text-forest-700">
            <MapPin size={12} className="text-gold-500" /> Almost there
          </span>
          <h1 className="mt-4 font-display text-3xl font-semibold tracking-tight text-charcoal sm:text-4xl">
            Welcome{user.name ? `, ${user.name.split(" ")[0]}` : ""}. Let&apos;s personalise your food.
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-charcoal/55">
            These preferences are saved to your account and enforced by Twiggy&apos;s backend and MCP guardrails — not
            just the chat model. You can edit them later from your profile.
          </p>
        </div>

        <form onSubmit={submit} className="space-y-5">
          {/* Location */}
          <section className="rounded-2xl border border-charcoal/[0.06] bg-white p-5 shadow-card sm:p-6">
            <div className="flex items-center gap-2">
              <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-sage/60 text-forest-700">
                <MapPin size={15} />
              </span>
              <div>
                <h2 className="text-sm font-bold text-charcoal">Where should we deliver?</h2>
                <p className="text-[11px] text-charcoal/45">City is required; delivery address can be added later.</p>
              </div>
            </div>
            <div className="mt-4 grid gap-4 sm:grid-cols-3">
              <div>
                <label htmlFor="onboard-city" className="mb-1.5 block text-xs font-semibold text-charcoal/75">
                  City
                </label>
                <select
                  id="onboard-city"
                  className="input"
                  value={city}
                  onChange={(e) => setCity(e.target.value)}
                  disabled={saving}
                >
                  {CITIES.map((option) => (
                    <option key={option} value={option}>{option}</option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="onboard-area" className="mb-1.5 block text-xs font-semibold text-charcoal/75">
                  Area / locality
                </label>
                <input
                  id="onboard-area"
                  className="input"
                  value={area}
                  onChange={(e) => setArea(e.target.value)}
                  placeholder="e.g. Indiranagar"
                  required
                  disabled={saving}
                />
              </div>
              <div>
                <label htmlFor="onboard-address" className="mb-1.5 block text-xs font-semibold text-charcoal/75">
                  Delivery address <span className="font-normal text-charcoal/40">(optional)</span>
                </label>
                <input
                  id="onboard-address"
                  className="input"
                  value={address}
                  onChange={(e) => setAddress(e.target.value)}
                  placeholder="Flat / street"
                  disabled={saving}
                />
              </div>
            </div>
          </section>

          {/* Food preference */}
          <section className="rounded-2xl border border-charcoal/[0.06] bg-white p-5 shadow-card sm:p-6">
            <div>
              <h2 className="text-sm font-bold text-charcoal">Food preference</h2>
              <p className="mt-0.5 text-[11px] text-charcoal/45">Choose one. This controls which dishes can be added to your cart.</p>
            </div>
            <div className="mt-4 grid gap-2.5 sm:grid-cols-2">
              {FOOD_PREFERENCES.map((option) => {
                const selected = foodPreference === option.value;
                return (
                  <button
                    type="button"
                    key={option.value}
                    onClick={() => setFoodPreference(option.value)}
                    aria-pressed={selected}
                    className={`rounded-xl border px-4 py-3 text-left transition ${
                      selected
                        ? "border-forest-500 bg-forest-50 ring-2 ring-forest-500/10"
                        : "border-charcoal/10 hover:border-forest-300"
                    }`}
                  >
                    <span className="block text-sm font-semibold text-charcoal">{option.label}</span>
                    <span className="mt-0.5 block text-[11px] text-charcoal/50">{option.description}</span>
                  </button>
                );
              })}
            </div>
          </section>

          {/* Allergies */}
          <section className="rounded-2xl border border-charcoal/[0.06] bg-white p-5 shadow-card sm:p-6">
            <div>
              <h2 className="text-sm font-bold text-charcoal">Allergies</h2>
              <p className="mt-0.5 text-[11px] text-charcoal/45">Select all that apply. These are strictly blocked by the backend.</p>
            </div>
            <div className="mt-4 flex flex-wrap gap-2">
              <button
                type="button"
                onClick={toggleNoAllergies}
                aria-pressed={noAllergies}
                className={`rounded-full border px-3 py-1.5 text-xs font-medium transition ${
                  noAllergies
                    ? "border-forest-500 bg-forest-50 text-forest-700"
                    : "border-charcoal/10 text-charcoal/60 hover:border-charcoal/25"
                }`}
              >
                No known allergies
              </button>
              {ALLERGEN_OPTIONS.map((allergen) => {
                const selected = allergens.includes(allergen);
                return (
                  <button
                    type="button"
                    key={allergen}
                    onClick={() => toggleAllergen(allergen)}
                    aria-pressed={selected}
                    className={`rounded-full border px-3 py-1.5 text-xs font-medium capitalize transition ${
                      selected
                        ? "border-amber-500 bg-amber-50 text-amber-800"
                        : "border-charcoal/10 text-charcoal/60 hover:border-charcoal/25"
                    }`}
                  >
                    {allergeneLabel(allergen)}
                  </button>
                );
              })}
            </div>
            <div className="mt-4">
              <label htmlFor="onboard-other-allergies" className="mb-1.5 block text-xs font-semibold text-charcoal/75">
                Other allergies <span className="font-normal text-charcoal/40">(optional)</span>
              </label>
              <input
                id="onboard-other-allergies"
                className="input"
                value={otherAllergies}
                onChange={(e) => setOtherAllergies(e.target.value)}
                placeholder="e.g. sesame, mustard"
                disabled={saving}
              />
            </div>
          </section>

          {/* Dietary preferences */}
          <section className="rounded-2xl border border-charcoal/[0.06] bg-white p-5 shadow-card sm:p-6">
            <div>
              <h2 className="text-sm font-bold text-charcoal">Dietary preferences</h2>
              <p className="mt-0.5 text-[11px] text-charcoal/45">Optional. Multiple selections allowed.</p>
            </div>
            <div className="mt-4 flex flex-wrap gap-2">
              {DIETARY_OPTIONS.map((option) => {
                const selected = dietaryPreferences.includes(option.value);
                return (
                  <button
                    type="button"
                    key={option.value}
                    onClick={() => toggleDietary(option.value)}
                    aria-pressed={selected}
                    className={`rounded-full border px-3 py-1.5 text-xs font-medium transition ${
                      selected
                        ? "border-forest-500 bg-forest-50 text-forest-700"
                        : "border-charcoal/10 text-charcoal/60 hover:border-charcoal/25"
                    }`}
                  >
                    {option.label}
                  </button>
                );
              })}
            </div>
            {dietaryPreferences.includes("other") && (
              <div className="mt-4">
                <label htmlFor="onboard-other-dietary" className="mb-1.5 block text-xs font-semibold text-charcoal/75">
                  Other dietary preference
                </label>
                <input
                  id="onboard-other-dietary"
                  className="input"
                  value={otherDietary}
                  onChange={(e) => setOtherDietary(e.target.value)}
                  placeholder="e.g. pescatarian, low-carb"
                  disabled={saving}
                />
              </div>
            )}
          </section>

          {/* Budget */}
          <section className="rounded-2xl border border-charcoal/[0.06] bg-white p-5 shadow-card sm:p-6">
            <div>
              <h2 className="text-sm font-bold text-charcoal">Budget preference</h2>
              <p className="mt-0.5 text-[11px] text-charcoal/45">Orders above ₹2,000 still require explicit confirmation.</p>
            </div>
            <div className="mt-4 grid gap-2.5 sm:grid-cols-4">
              {BUDGET_OPTIONS.map((option) => {
                const selected = budgetBand === option.value;
                return (
                  <button
                    type="button"
                    key={option.value}
                    onClick={() => setBudgetBand(option.value)}
                    aria-pressed={selected}
                    className={`rounded-xl border px-3 py-3 text-center text-xs font-semibold transition ${
                      selected
                        ? "border-forest-500 bg-forest-50 text-forest-700 ring-2 ring-forest-500/10"
                        : "border-charcoal/10 text-charcoal/65 hover:border-forest-300"
                    }`}
                  >
                    {option.label}
                  </button>
                );
              })}
            </div>
          </section>

          {error && (
            <div
              role="alert"
              aria-live="assertive"
              className="flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 px-3.5 py-3 text-xs font-medium text-red-700"
            >
              <CircleAlert size={15} className="mt-0.5 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          <div className="flex flex-col-reverse gap-2.5 sm:flex-row sm:items-center sm:justify-between">
            <Link href="/login" className="text-center text-xs font-semibold text-charcoal/45 hover:text-forest-700">
              Back to sign in
            </Link>
            <button type="submit" disabled={saving} aria-busy={saving} className="btn-primary px-6 py-3">
              {saving ? (
                <>
                  <Loader2 size={16} className="animate-spin" /> Saving your profile…
                </>
              ) : (
                <>
                  <Save size={16} /> Save profile &amp; start ordering
                </>
              )}
            </button>
          </div>
        </form>
      </main>
    </div>
  );
}
