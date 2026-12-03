"use client";

import { useEffect, useRef, useState } from "react";

const MAX = 4000;

export default function Composer({
  onSend,
  onStop,
  isStreaming,
}: {
  onSend: (q: string) => void;
  onStop: () => void;
  isStreaming: boolean;
}) {
  const [value, setValue] = useState("");
  const ref = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = Math.min(el.scrollHeight, 220) + "px";
  }, [value]);

  const submit = () => {
    const q = value.trim();
    if (!q || isStreaming || q.length > MAX) return;
    onSend(q);
    setValue("");
  };

  return (
    <div className="border-t border-ink-700/70 bg-ink-900 px-3 pb-3 pt-3 md:px-6">
      <div className="mx-auto max-w-3xl">
        <div className="flex items-end gap-2 rounded-xl border border-ink-600 bg-ink-850 p-2 focus-within:border-gold-600">
          <label htmlFor="question" className="sr-only">
            Ask a question
          </label>
          <textarea
            id="question"
            ref={ref}
            rows={1}
            value={value}
            maxLength={MAX}
            onChange={(e) => setValue(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                submit();
              }
            }}
            placeholder="Ask about leadership, history, geopolitics, economics…"
            className="max-h-[220px] flex-1 resize-none bg-transparent px-2 py-2 text-[15px] text-cream-50 placeholder:text-slate-muted focus:outline-none"
          />
          {isStreaming ? (
            <button
              onClick={onStop}
              className="rounded-lg border border-ink-600 px-4 py-2 text-sm text-cream-100 hover:border-rust-400 hover:text-rust-400"
            >
              Stop
            </button>
          ) : (
            <button
              onClick={submit}
              disabled={!value.trim()}
              className="rounded-lg bg-gold-500 px-4 py-2 text-sm font-medium text-ink-950 transition hover:bg-gold-400 disabled:cursor-not-allowed disabled:opacity-40"
            >
              Send
            </button>
          )}
        </div>
        <p className="mt-1.5 text-center text-[10.5px] text-slate-muted">
          AI-generated historical persona simulation; not authentic statements by Lee Kuan Yew. Verify facts against
          the cited sources.
          {value.length > MAX * 0.9 && (
            <span className="ml-2 text-rust-400">
              {value.length}/{MAX}
            </span>
          )}
        </p>
      </div>
    </div>
  );
}
