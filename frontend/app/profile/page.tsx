"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, CheckCircle2, CircleAlert, Loader2, Save, ShieldCheck } from "lucide-react";
import type { User } from "@/lib/api";
import { ALLERGEN_OPTIONS, ApiError, CITIES, DIETS, api, auth, money } from "@/lib/api";

const FOOD_PREFERENCES = DIETS.filter((diet) => diet.value !== "jain");
const DIETARY_OPTIONS = [
  { value: "jain", label: "Jain" },
  { value: "no_onion_garlic", label: "No onion/garlic" },
  { value: "gluten_free", label: "Gluten-free" },
  { value: "dairy_free", label: "Dairy-free" },
  { value: "other", label: "Other" },
];

export default function ProfilePage() {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [form, setForm] = useState({
    name: "",
    city: "Bengaluru",
    area: "",
    food_preference: "veg",
    budget: 500,
    address: "",
    other_allergies: "",
    other_dietary_preference: "",
  });
  const [allergens, setAllergens] = useState<string[]>([]);
  const [dietaryPreferences, setDietaryPreferences] = useState<string[]>([]);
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
        const u = d.user;
        setUser(u);
        const pref = u.food_preference || (u.diet === "jain" ? "veg" : u.diet);
        setForm({
          name: u.name,
          city: u.city,
          area: u.area || "",
          food_preference: FOOD_PREFERENCES.some((option) => option.value === pref) ? pref : "veg",
          budget: u.budget,
          address: u.address,
          other_allergies: u.other_allergies || "",
          other_dietary_preference: u.other_dietary_preference || "",
        });
        setAllergens(u.allergens || []);
        const prefs = [...(u.dietary_preferences || [])];
        if (u.diet === "jain" && !prefs.includes("jain")) prefs.push("jain");
        setDietaryPreferences(prefs);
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

  function toggleDietary(value: string) {
    setDietaryPreferences((prev) =>
      prev.includes(value) ? prev.filter((item) => item !== value) : [...prev, value],
    );
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    setSaved(false);
    try {
      const data = await api<{ user: User }>("/api/profile", {
        method: "PUT",
        body: {
          ...form,
          budget: Number(form.budget),
          allergens,
          dietary_preferences: dietaryPreferences,
        },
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
    <div className="min-h-screen bg-ivory">
      <header className="border-b border-charcoal/[0.06] bg-white">
        <div className="mx-auto flex max-w-3xl items-center justify-between px-5 py-3.5">
          <Link href="/" className="inline-flex items-center gap-1.5 text-sm font-semibold text-charcoal/70 hover:text-forest-700">
            <ArrowLeft size={15} /> Back to Genie
          </Link>
          <span className="text-sm font-extrabold">Profile &amp; settings</span>
          <span className="w-20" />
        </div>
      </header>

      <main className="mx-auto max-w-3xl px-5 py-8">
        {!user && !error && (
          <div className="flex items-center justify-center py-20 text-charcoal/40">
            <Loader2 size={22} className="animate-spin" />
          </div>
        )}

        {user && (
          <div className="grid gap-5 md:grid-cols-[1fr_260px]">
            <form onSubmit={save} className="card space-y-5 p-6">
              <div>
                <h1 className="text-lg font-extrabold tracking-tight">Your preferences</h1>
                <p className="mt-0.5 text-xs text-charcoal/50">
                  Genie and the backend guardrails use these values on every search and order.
                </p>
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label className="mb-1.5 block text-xs font-semibold text-charcoal/70">Full name</label>
                  <input className="input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
                </div>
                <div>
                  <label className="mb-1.5 block text-xs font-semibold text-charcoal/70">Email</label>
                  <input className="input bg-ivory text-charcoal/50" value={user.email || ""} readOnly />
                </div>
                <div>
                  <label className="mb-1.5 block text-xs font-semibold text-charcoal/70">City</label>
                  <select className="input" value={form.city} onChange={(e) => setForm({ ...form, city: e.target.value })}>
                    {CITIES.map((c) => <option key={c} value={c}>{c}</option>)}
                  </select>
                </div>
                <div>
                  <label className="mb-1.5 block text-xs font-semibold text-charcoal/70">Area / locality</label>
                  <input className="input" value={form.area} onChange={(e) => setForm({ ...form, area: e.target.value })} />
                </div>
                <div>
                  <label className="mb-1.5 block text-xs font-semibold text-charcoal/70">Food preference</label>
                  <select
                    className="input"
                    value={form.food_preference}
                    onChange={(e) => setForm({ ...form, food_preference: e.target.value })}
                  >
                    {FOOD_PREFERENCES.map((d) => <option key={d.value} value={d.value}>{d.label}</option>)}
                  </select>
                </div>
                <div>
                  <label className="mb-1.5 block text-xs font-semibold text-charcoal/70">Default budget (₹)</label>
                  <input type="number" min={0} className="input" value={form.budget} onChange={(e) => setForm({ ...form, budget: Number(e.target.value) })} />
                </div>
                <div className="sm:col-span-2">
                  <label className="mb-1.5 block text-xs font-semibold text-charcoal/70">Delivery address</label>
                  <input className="input" value={form.address} onChange={(e) => setForm({ ...form, address: e.target.value })} />
                </div>
              </div>

              <div>
                <label className="mb-2 block text-xs font-semibold text-charcoal/70">Allergens (strictly blocked)</label>
                <div className="flex flex-wrap gap-2">
                  {ALLERGEN_OPTIONS.map((a) => (
                    <button
                      type="button"
                      key={a}
                      onClick={() => toggleAllergen(a)}
                      className={`rounded-full border px-3 py-1.5 text-xs font-medium capitalize transition ${
                        allergens.includes(a)
                          ? "border-forest-500 bg-forest-50 text-forest-700"
                          : "border-charcoal/10 text-charcoal/60 hover:border-charcoal/25"
                      }`}
                    >
                      {a.replace("_", " ")}
                    </button>
                  ))}
                </div>
                <div className="mt-3">
                  <label className="mb-1.5 block text-xs font-semibold text-charcoal/70">Other allergies</label>
                  <input
                    className="input"
                    value={form.other_allergies}
                    onChange={(e) => setForm({ ...form, other_allergies: e.target.value })}
                    placeholder="e.g. sesame, mustard"
                  />
                </div>
              </div>

              <div>
                <label className="mb-2 block text-xs font-semibold text-charcoal/70">Dietary preferences</label>
                <div className="flex flex-wrap gap-2">
                  {DIETARY_OPTIONS.map((option) => (
                    <button
                      type="button"
                      key={option.value}
                      onClick={() => toggleDietary(option.value)}
                      className={`rounded-full border px-3 py-1.5 text-xs font-medium transition ${
                        dietaryPreferences.includes(option.value)
                          ? "border-forest-500 bg-forest-50 text-forest-700"
                          : "border-charcoal/10 text-charcoal/60 hover:border-charcoal/25"
                      }`}
                    >
                      {option.label}
                    </button>
                  ))}
                </div>
                {dietaryPreferences.includes("other") && (
                  <div className="mt-3">
                    <label className="mb-1.5 block text-xs font-semibold text-charcoal/70">Other dietary preference</label>
                    <input
                      className="input"
                      value={form.other_dietary_preference}
                      onChange={(e) => setForm({ ...form, other_dietary_preference: e.target.value })}
                      placeholder="e.g. pescatarian, low-carb"
                    />
                  </div>
                )}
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
                  <ShieldCheck size={16} className="text-forest-600" /> Active guardrails
                </p>
                <ul className="mt-3 space-y-2 text-xs text-charcoal/60">
                  <li>Food preference: <strong className="text-charcoal">{FOOD_PREFERENCES.find((d) => d.value === user.food_preference)?.label || user.food_preference || user.diet}</strong></li>
                  <li>Allergens: <strong className="text-charcoal">{user.allergens.length ? user.allergens.join(", ") : "none"}</strong></li>
                  <li>Dietary: <strong className="text-charcoal">{(user.dietary_preferences || []).length ? (user.dietary_preferences || []).join(", ") : "none"}</strong></li>
                  <li>Budget: <strong className="text-charcoal">{money(user.budget)}</strong> (orders over ₹2,000 need explicit confirmation)</li>
                  <li>City: <strong className="text-charcoal">{user.city}{user.area ? ` · ${user.area}` : ""}</strong></li>
                </ul>
                <p className="mt-3 text-[11px] leading-relaxed text-charcoal/45">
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
