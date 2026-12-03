import type { Grounding, MessageMeta } from "@/lib/types";

/** Compact, honest summary of how well the answer is grounded. */
export default function GroundingBar({ grounding: g, meta }: { grounding: Grounding; meta: MessageMeta }) {
  const generated = meta.provider?.generates !== false;
  const items: { text: string; tone: "ok" | "warn" | "info" }[] = [];

  if (generated) {
    items.push(
      g.citations_used.length
        ? { text: `${g.citations_used.length} source${g.citations_used.length > 1 ? "s" : ""} cited`, tone: "ok" }
        : { text: "No sources cited: treat as unsupported analysis", tone: "warn" },
    );
    if (g.quotes_checked > 0)
      items.push({
        text: `${g.quotes_verified}/${g.quotes_checked} quotation${g.quotes_checked > 1 ? "s" : ""} verified against sources`,
        tone: g.unverified_quotes.length ? "warn" : "ok",
      });
  }
  if (!g.evidence_sufficient)
    items.push({ text: "Limited evidence in the knowledge base for this question", tone: "warn" });
  if (g.invalid_citations_removed.length)
    items.push({ text: `${g.invalid_citations_removed.length} invalid citation(s) removed`, tone: "info" });
  if (g.anachronism_flags.length)
    items.push({ text: "Possible post-2015 attribution: check carefully", tone: "warn" });

  const tone = {
    ok: "border-emerald-700/50 text-emerald-300/90",
    warn: "border-rust-400/50 text-rust-400",
    info: "border-ink-600 text-slate-muted",
  };

  return (
    <div className="mt-3 space-y-1.5">
      <div className="flex flex-wrap gap-1.5">
        {items.map((it) => (
          <span key={it.text} className={`rounded-full border px-2 py-0.5 text-[11px] ${tone[it.tone]}`}>
            {it.text}
          </span>
        ))}
      </div>
      {g.unverified_quotes.length > 0 && (
        <p className="text-[11.5px] leading-snug text-rust-400">
          Unverified quotation{g.unverified_quotes.length > 1 ? "s" : ""} (not found verbatim in the retrieved
          sources): {g.unverified_quotes.map((q) => `“${q.slice(0, 120)}${q.length > 120 ? "…" : ""}”`).join("; ")}
        </p>
      )}
    </div>
  );
}
