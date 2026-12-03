"use client";

import type { Conversation, Health } from "@/lib/types";

export default function Sidebar({
  open,
  onClose,
  conversations,
  activeId,
  onSelect,
  onNew,
  onDelete,
  health,
}: {
  open: boolean;
  onClose: () => void;
  conversations: Conversation[];
  activeId: string | null;
  onSelect: (id: string) => void;
  onNew: () => void;
  onDelete: (id: string) => void;
  health: Health | null;
}) {
  return (
    <>
      {/* mobile backdrop */}
      <div
        className={`fixed inset-0 z-30 bg-black/50 transition md:hidden ${open ? "opacity-100" : "pointer-events-none opacity-0"}`}
        onClick={onClose}
        aria-hidden
      />
      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-72 flex-col border-r border-ink-700 bg-ink-950 transition-transform md:static md:translate-x-0 ${
          open ? "translate-x-0" : "-translate-x-full"
        }`}
        aria-label="Conversation history"
      >
        <div className="px-4 pb-3 pt-5">
          <div className="font-display text-2xl font-semibold text-cream-50">
            LKY<span className="text-gold-500">·</span>AI
          </div>
          <p className="mt-0.5 text-[11px] text-slate-muted">Historical persona simulation</p>
          <button
            onClick={onNew}
            className="mt-4 w-full rounded-md border border-gold-600/70 px-3 py-2 text-sm text-gold-300 transition hover:bg-gold-500 hover:text-ink-950"
          >
            + New conversation
          </button>
        </div>

        <div className="px-4 pb-1 pt-2 text-[10.5px] uppercase tracking-[0.18em] text-slate-muted">History</div>
        <nav className="flex-1 overflow-y-auto px-2 pb-3">
          {conversations.length === 0 && <p className="px-2 py-2 text-xs text-slate-muted">No conversations yet.</p>}
          <ul className="space-y-0.5">
            {conversations.map((c) => (
              <li key={c.id} className="group relative">
                <button
                  onClick={() => onSelect(c.id)}
                  className={`w-full truncate rounded-md py-2 pl-3 pr-8 text-left text-[13px] transition ${
                    c.id === activeId ? "bg-ink-800 text-cream-50" : "text-cream-200 hover:bg-ink-850"
                  }`}
                  title={c.title}
                >
                  {c.title}
                </button>
                <button
                  onClick={() => {
                    if (confirm("Delete this conversation?")) onDelete(c.id);
                  }}
                  className="absolute right-1.5 top-1/2 -translate-y-1/2 rounded px-1.5 text-xs text-slate-muted opacity-0 hover:text-rust-400 group-hover:opacity-100 focus:opacity-100"
                  aria-label={`Delete conversation ${c.title}`}
                >
                  ✕
                </button>
              </li>
            ))}
          </ul>
        </nav>

        <div className="border-t border-ink-700 px-4 py-3 text-[11px] leading-relaxed text-slate-muted">
          {health ? (
            <>
              <div>
                Knowledge base: {health.knowledge_base.documents} documents ({health.knowledge_base.primary_documents}{" "}
                primary), {health.knowledge_base.chunks.toLocaleString()} passages
              </div>
              <div>
                Model: {health.llm.generates ? `${health.llm.provider} · ${health.llm.model}` : "none (retrieval-only mode)"}
              </div>
            </>
          ) : (
            <div>Connecting to backend…</div>
          )}
        </div>
      </aside>
    </>
  );
}
