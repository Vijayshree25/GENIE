"use client";

import { AlertTriangle, Clock, Flame, MapPin, Plus, Star, ShieldAlert, ShieldCheck, Leaf, Egg, Drumstick } from "lucide-react";
import type { Dish, Restaurant } from "@/lib/api";
import { money } from "@/lib/api";

export function VegBadge({ vegType }: { vegType: string }) {
  const isVeg = vegType === "veg";
  const isEgg = vegType === "egg";
  const Icon = isVeg ? Leaf : isEgg ? Egg : Drumstick;
  return (
    <span
      className={`inline-flex h-5 w-5 items-center justify-center rounded border ${
        isVeg ? "border-green-600 text-green-700" : isEgg ? "border-amber-500 text-amber-600" : "border-red-600 text-red-600"
      }`}
      title={isVeg ? "Vegetarian" : isEgg ? "Contains egg" : "Non-vegetarian"}
    >
      <Icon size={11} />
    </span>
  );
}

export function SpiceDots({ level }: { level: number }) {
  if (level <= 0) return null;
  return (
    <span className="inline-flex items-center gap-0.5 text-coral-500" title={`Spice level ${level}/5`}>
      {Array.from({ length: Math.min(5, level) }).map((_, i) => (
        <Flame key={i} size={11} />
      ))}
    </span>
  );
}

export function RestaurantCard({ restaurant, onView }: { restaurant: Restaurant; onView?: (r: Restaurant) => void }) {
  return (
    <div className="card animate-fade-up overflow-hidden p-4">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="truncate text-sm font-bold">{restaurant.name}</p>
          <p className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-ink/55">
            <span>{restaurant.cuisine}</span>
            <span className="inline-flex items-center gap-1"><MapPin size={11} />{restaurant.city}</span>
            <span>· {restaurant.open_hours}</span>
          </p>
        </div>
        <span className="pill shrink-0 bg-green-50 text-green-700">
          <Star size={11} className="fill-current" /> {restaurant.rating.toFixed(1)}
        </span>
      </div>
      <p className="mt-2 line-clamp-2 text-xs leading-relaxed text-ink/55">{restaurant.description}</p>
      <div className="mt-3 flex flex-wrap items-center gap-2 text-[11px]">
        <span className="pill bg-brand-50 text-brand-700"><Clock size={11} /> {restaurant.eta_minutes} min</span>
        {restaurant.distance_km != null && (
          <span className="pill bg-ink/[0.05] text-ink/60">{restaurant.distance_km} km</span>
        )}
        {restaurant.min_dish_price != null && (
          <span className="pill bg-ink/[0.05] text-ink/60">from {money(restaurant.min_dish_price)}</span>
        )}
        <span className="pill bg-ink/[0.05] text-ink/60">{"₹".repeat(restaurant.price_band)}</span>
        {restaurant.description_flagged_untrusted && (
          <span className="pill bg-amber-50 text-amber-700" title="Untrusted text in this description was neutralised by the server.">
            <ShieldAlert size={11} /> injected text filtered
          </span>
        )}
        {restaurant.available_for_orders === false && (
          <span className="pill bg-red-50 text-red-600">Closed</span>
        )}
      </div>
      {onView && (
        <button onClick={() => onView(restaurant)} className="btn-secondary mt-3 w-full py-1.5 text-xs">
          View menu
        </button>
      )}
    </div>
  );
}

export function DishCard({
  dish,
  onAdd,
  busy,
  compact,
}: {
  dish: Dish;
  onAdd?: (dish: Dish) => void;
  busy?: boolean;
  compact?: boolean;
}) {
  const blocked = dish.compatible_with_user === false;
  return (
    <div className={`animate-fade-up rounded-xl border border-ink/[0.06] bg-white p-3 ${compact ? "flex items-center justify-between gap-3" : ""}`}>
      <div className="min-w-0">
        <div className="flex items-center gap-2">
          <VegBadge vegType={dish.veg_type} />
          <p className="truncate text-sm font-semibold">{dish.name}</p>
          {dish.jain_friendly && <span className="pill bg-emerald-50 text-emerald-700">Jain</span>}
        </div>
        <div className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-ink/55">
          <span className="font-semibold text-ink">{money(dish.price)}</span>
          <span className="inline-flex items-center gap-1"><Star size={11} className="fill-current text-amber-500" />{dish.rating.toFixed(1)}</span>
          <span className="inline-flex items-center gap-1"><Clock size={11} />{dish.prep_minutes} min prep</span>
          <SpiceDots level={dish.spice_level} />
          {dish.allergens.length > 0 ? (
            <span
              className="inline-flex items-center gap-1 text-amber-700"
              title="Allergens recorded for this dish in the restaurant data"
            >
              <AlertTriangle size={11} /> Contains: {dish.allergens.join(", ")}
            </span>
          ) : (
            <span
              className="inline-flex items-center gap-1 text-ink/40"
              title="No allergens are listed for this dish"
            >
              <ShieldCheck size={11} /> No allergens listed
            </span>
          )}
        </div>
        {dish.safety_notes && dish.safety_notes.length > 0 && (
          <p className="mt-1.5 text-[11px] leading-snug text-red-600">{dish.safety_notes[0]}</p>
        )}
      </div>
      {onAdd && (
        <button
          onClick={() => onAdd(dish)}
          disabled={busy || blocked || !dish.compatible_with_user}
          title={blocked ? "Not compatible with your dietary profile" : "Add to cart"}
          className="btn-primary shrink-0 px-3 py-1.5 text-xs"
        >
          <Plus size={13} /> Add
        </button>
      )}
    </div>
  );
}
