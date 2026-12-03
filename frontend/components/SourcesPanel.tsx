"use client";

import { useEffect, useState } from "react";

import type { Source, WebSource } from "@/lib/types";

function KindBadge({ kind }: { kind: Source["source_kind"] }) {
  return kind === "primary" ? (
    <span className="rounded bg-gold-500/15 px-1.5 py-px text-[10px] font-semibold uppercase tracking-wider text-gold-300">
      Primary · his words
    </span>
  ) : (
    <span className="rounded bg-ink-700 px-1.5 py-px text-[10px] font-semibold uppercase tracking-wider text-slate-muted">
      Secondary
    </span>
  );
}

export default function SourcesPanel({
  msgId,
  sources,
  webSources,
  cited,
}: {
  msgId: string;
  sources: Source[];
  webSources: WebSource[];
  cited?: number[];
}) {
  const [open, setOpen] = useState(false);
  const [expanded, setExpanded] = useState<number | null>(null);

  // Citation chips in the answer ask this panel to open and reveal a source.
  useEffect(() => {
    const handler = (e: Event) => {
      const { msgId: target, anchor } = (e as CustomEvent<{ msgId: string; anchor: string }>).detail;
      if (target !== msgId) return;
      setOpen(true);
      const n = Number(anchor.split("-").pop());
      if (anchor.startsWith("src-")) setExpanded(n);
      setTimeout(() => {
        const el = document.getElementById(anchor);
        el?.scrollIntoView({ behavior: "smooth", block: "center" });
        el?.classList.add("ring-1", "ring-gold-400");
        setTimeout(() => el?.classList.remove("ring-1", "ring-gold-400"), 1600);
      }, 50);
    };
    window.addEventListener("lky:show-source", handler);
    return () => window.removeEventListener("lky:show-source", handler);
  }, [msgId]);
  const citedSet = new Set(cited ?? []);
  const nCited = cited?.length ?? 0;

  return (
    <section className="mt-4 rounded-lg border border-ink-700 bg-ink-850/70">
      <button
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="flex w-full items-center justify-between px-4 py-2.5 text-left text-xs uppercase tracking-[0.14em] text-cream-300 hover:text-gold-300"
      >
        <span>
          Sources · {sources.length} retrieved{nCited ? ` · ${nCited} cited` : ""}
          {webSources.length ? ` · ${webSources.length} web` : ""}
        </span>
        <span className={`transition ${open ? "rotate-180" : ""}`}>▾</span>
      </button>

      {/* Always render anchors so citation chips can scroll to them; hide the list when collapsed. */}
      <ol className={`${open ? "block" : "hidden"} space-y-2 border-t border-ink-700 px-3 py-3`}>
        {sources.map((s) => (
          <li
            key={s.chunk_id}
            id={`src-${msgId}-${s.n}`}
            className={`rounded-md px-3 py-2 transition ${citedSet.has(s.n) ? "bg-ink-800" : "bg-transparent opacity-80"}`}
          >
            <div className="flex flex-wrap items-baseline gap-2">
              <span className="font-sans text-xs font-semibold text-gold-400">[{s.n}]</span>
              <span className="flex-1 text-sm leading-snug text-cream-100">{s.title}</span>
              <KindBadge kind={s.source_kind} />
            </div>
            <div className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 pl-6 text-[11.5px] text-slate-muted">
              {s.date && <span>{s.doc_type === "encyclopedia" ? `rev. ${s.date}` : s.date}</span>}
              {s.doc_type && <span className="capitalize">{s.doc_type}</span>}
              {s.page_start && (
                <span>{s.page_end && s.page_end !== s.page_start ? `pp. ${s.page_start}–${s.page_end}` : `p. ${s.page_start}`}</span>
              )}
              {s.section && s.section !== "Introduction" && <span>§ {s.section}</span>}
              {s.url && (
                <a href={s.url} target="_blank" rel="noopener noreferrer" className="text-gold-400 underline-offset-2 hover:underline">
                  Open original ↗
                </a>
              )}
              <button onClick={() => setExpanded(expanded === s.n ? null : s.n)} className="text-cream-300 hover:text-gold-300">
                {expanded === s.n ? "Hide excerpt" : "Show excerpt"}
              </button>
            </div>
            {expanded === s.n && (
              <blockquote className="mt-2 ml-6 border-l border-gold-600/60 pl-3 font-serif text-[13.5px] leading-relaxed text-cream-200">
                {s.excerpt}
              </blockquote>
            )}
          </li>
        ))}
        {webSources.map((w) => (
          <li key={w.url} id={`web-${msgId}-${w.n}`} className="rounded-md px-3 py-2">
            <span className="mr-2 text-xs font-semibold text-gold-400">[W{w.n}]</span>
            <a href={w.url} target="_blank" rel="noopener noreferrer" className="text-sm text-cream-100 hover:text-gold-300">
              {w.title}
            </a>
            <span className="ml-2 text-[10px] uppercase tracking-wider text-slate-muted">Contemporary web source</span>
          </li>
        ))}
      </ol>
    </section>
  );
}
