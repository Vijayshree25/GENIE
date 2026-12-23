"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ClipboardList,
  LogOut,
  MessageSquare,
  Plus,
  Settings,
  UserRound,
  UtensilsCrossed,
  X,
} from "lucide-react";
import type { Conversation, User } from "@/lib/api";
import { auth, DIETS } from "@/lib/api";

export default function Sidebar({
  conversations,
  activeId,
  onNew,
  onSelect,
  user,
  onClose,
}: {
  conversations: Conversation[];
  activeId: string | null;
  onNew: () => void;
  onSelect: (id: string) => void;
  user: User | null;
  onClose?: () => void;
}) {
  const router = useRouter();
  const dietLabel = DIETS.find((d) => d.value === user?.diet)?.label || user?.diet || "";

  function logout() {
    auth.clear();
    router.push("/login");
  }

  return (
    <aside className="flex h-full w-72 shrink-0 flex-col border-r border-ink/[0.06] bg-white">
      <div className="flex items-center justify-between px-5 pb-3 pt-5">
        <Link href="/" className="flex items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-coral-500 to-brand-500 text-white shadow-soft">
            <UtensilsCrossed size={18} />
          </span>
          <span>
            <span className="block text-base font-extrabold leading-none tracking-tight">Twiggy Genie</span>
            <span className="mt-0.5 block text-[11px] font-medium text-ink/45">MCP-powered food ordering</span>
          </span>
        </Link>
        {onClose && (
          <button onClick={onClose} className="rounded-lg p-1.5 text-ink/50 hover:bg-ink/5 md:hidden" aria-label="Close menu">
            <X size={18} />
          </button>
        )}
      </div>

      <div className="px-4 pb-3">
        <button onClick={onNew} className="btn-primary w-full">
          <Plus size={16} /> New conversation
        </button>
      </div>

      <div className="thin-scroll flex-1 overflow-y-auto px-3 pb-3">
        <p className="px-2 pb-1.5 pt-2 text-[11px] font-semibold uppercase tracking-wider text-ink/40">Recent chats</p>
        {conversations.length === 0 && (
          <p className="px-2 py-3 text-xs text-ink/45">No conversations yet. Ask Genie for something delicious.</p>
        )}
        <div className="space-y-1">
          {conversations.map((c) => (
            <button
              key={c.id}
              onClick={() => {
                onSelect(c.id);
                onClose?.();
              }}
              className={`flex w-full items-center gap-2 rounded-xl px-2.5 py-2 text-left text-sm transition ${
                activeId === c.id ? "bg-brand-50 font-semibold text-brand-700" : "text-ink/75 hover:bg-ink/[0.04]"
              }`}
            >
              <MessageSquare size={14} className="shrink-0 opacity-60" />
              <span className="truncate">{c.title || "New conversation"}</span>
            </button>
          ))}
        </div>
      </div>

      <div className="border-t border-ink/[0.06] p-3">
        {user && (
          <div className="mb-2 rounded-xl bg-cream px-3 py-2.5">
            <div className="flex items-center gap-2">
              <span className="flex h-8 w-8 items-center justify-center rounded-full bg-brand-100 text-brand-700">
                <UserRound size={15} />
              </span>
              <div className="min-w-0">
                <p className="truncate text-sm font-semibold leading-tight">{user.name || user.username}</p>
                <p className="truncate text-[11px] text-ink/50">
                  {dietLabel} · {user.city} · {user.allergens.length ? user.allergens.join(", ") : "no allergies"}
                </p>
              </div>
            </div>
          </div>
        )}
        <nav className="space-y-0.5 text-sm">
          <Link href="/orders" className="flex items-center gap-2 rounded-lg px-2.5 py-2 text-ink/75 hover:bg-ink/[0.04]">
            <ClipboardList size={15} /> My orders
          </Link>
          <Link href="/profile" className="flex items-center gap-2 rounded-lg px-2.5 py-2 text-ink/75 hover:bg-ink/[0.04]">
            <Settings size={15} /> Profile & settings
          </Link>
          <button onClick={logout} className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-ink/75 hover:bg-ink/[0.04]">
            <LogOut size={15} /> Sign out
          </button>
        </nav>
      </div>
    </aside>
  );
}
