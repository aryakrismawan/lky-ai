"use client";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import GroundingBar from "@/components/GroundingBar";
import SourcesPanel from "@/components/SourcesPanel";
import type { Message, Mode } from "@/lib/types";

const MODE_LABEL: Record<Mode, string> = {
  historical: "Historical",
  advice: "Personal guidance",
  geopolitical: "Geopolitical analysis",
  hypothetical: "Hypothetical · speculation",
  critical: "Critical discussion",
  contemporary: "Post-2015 · analysis only",
  general: "General",
};

/** Turn [n] / [Wn] citation markers into in-page links rendered as chips. */
function linkCitations(text: string, msgId: string): string {
  return text
    .replace(/\[(\d{1,2})\](?!\()/g, (_, n) => `[${n}](#src-${msgId}-${n})`)
    .replace(/\[W(\d{1,2})\](?!\()/g, (_, n) => `[W${n}](#web-${msgId}-${n})`);
}

export default function MessageBubble({ message }: { message: Message }) {
  if (message.role === "user") {
    return (
      <div className="flex justify-end">
        <div className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-sm bg-ink-700 px-4 py-2.5 text-[15px] leading-relaxed text-cream-50">
          {message.content}
        </div>
      </div>
    );
  }

  const meta = message.meta ?? {};
  const streaming = message.status === "streaming";
  const waiting = streaming && !message.content;

  return (
    <article className="group">
      <div className="mb-2 flex flex-wrap items-center gap-2 text-[11px] uppercase tracking-[0.14em]">
        <span className="font-display text-sm normal-case tracking-normal text-gold-400">LKY·AI</span>
        {meta.mode && (
          <span className="rounded-full border border-ink-600 px-2 py-0.5 text-slate-muted">{MODE_LABEL[meta.mode]}</span>
        )}
        {meta.provider && !meta.provider.generates && (
          <span className="rounded-full border border-rust-400/50 px-2 py-0.5 text-rust-400">Retrieval only</span>
        )}
      </div>

      {waiting ? (
        <div className="flex items-center gap-2 py-2 text-sm text-slate-muted" aria-live="polite">
          <span className="flex gap-1 text-gold-400">
            <span className="dot">●</span>
            <span className="dot">●</span>
            <span className="dot">●</span>
          </span>
          {meta.sources ? `Consulting ${meta.sources.length} sources…` : "Searching the archive…"}
        </div>
      ) : (
        <div className={`prose-answer ${streaming ? "caret" : ""}`}>
          <ReactMarkdown
            remarkPlugins={[remarkGfm]}
            components={{
              a: ({ href, children }) => {
                if (href?.startsWith("#src-") || href?.startsWith("#web-")) {
                  return (
                    <a
                      href={href}
                      onClick={(e) => {
                        e.preventDefault();
                        window.dispatchEvent(
                          new CustomEvent("lky:show-source", { detail: { msgId: message.id, anchor: href.slice(1) } }),
                        );
                      }}
                      className="mx-0.5 inline-flex -translate-y-[2px] items-center rounded bg-ink-700 px-1.5 py-px align-baseline font-sans text-[0.68rem] font-semibold text-gold-300 no-underline hover:bg-gold-500 hover:text-ink-950"
                    >
                      {children}
                    </a>
                  );
                }
                return (
                  <a href={href} target="_blank" rel="noopener noreferrer">
                    {children}
                  </a>
                );
              },
            }}
          >
            {linkCitations(message.content, message.id)}
          </ReactMarkdown>
        </div>
      )}

      {message.status === "error" && (
        <div role="alert" className="mt-2 rounded-md border border-rust-400/50 bg-rust-400/10 px-3 py-2 text-sm text-cream-100">
          {message.error || "Something went wrong."}
        </div>
      )}

      {message.status === "done" && meta.grounding && <GroundingBar grounding={meta.grounding} meta={meta} />}
      {meta.sources && meta.sources.length > 0 && !waiting && (
        <SourcesPanel msgId={message.id} sources={meta.sources} webSources={meta.web_sources ?? []} cited={meta.grounding?.citations_used} />
      )}
    </article>
  );
}
