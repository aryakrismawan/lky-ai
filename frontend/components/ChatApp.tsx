"use client";

import { useEffect, useRef, useState } from "react";

import Composer from "@/components/Composer";
import Disclosure from "@/components/Disclosure";
import MessageBubble from "@/components/MessageBubble";
import Sidebar from "@/components/Sidebar";
import WelcomeScreen from "@/components/WelcomeScreen";
import { useChat } from "@/hooks/useChat";

export default function ChatApp() {
  const chat = useChat();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);
  const stickToBottom = useRef(true);

  // Auto-scroll while streaming, unless the user has scrolled up to read.
  useEffect(() => {
    const el = scrollRef.current;
    if (el && stickToBottom.current) el.scrollTop = el.scrollHeight;
  }, [chat.messages]);

  const onScroll = () => {
    const el = scrollRef.current;
    if (el) stickToBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 120;
  };

  const empty = chat.messages.length === 0;

  return (
    <div className="flex h-dvh overflow-hidden">
      <Sidebar
        open={sidebarOpen}
        onClose={() => setSidebarOpen(false)}
        conversations={chat.conversations}
        activeId={chat.activeId}
        onSelect={(id) => {
          chat.selectConversation(id);
          setSidebarOpen(false);
        }}
        onNew={() => {
          chat.newConversation();
          setSidebarOpen(false);
        }}
        onDelete={chat.deleteConversation}
        health={chat.health}
      />

      <main className="flex min-w-0 flex-1 flex-col">
        {/* Header */}
        <header className="flex items-center gap-3 border-b border-ink-700/70 bg-ink-900/95 px-4 py-3 backdrop-blur md:px-6">
          <button
            className="rounded-md p-1.5 text-cream-200 hover:bg-ink-800 md:hidden"
            onClick={() => setSidebarOpen(true)}
            aria-label="Open conversation history"
          >
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6">
              <path d="M4 6h16M4 12h16M4 18h16" />
            </svg>
          </button>
          <div className="min-w-0 flex-1">
            <h1 className="truncate font-display text-xl font-semibold tracking-wide text-cream-50">
              Lee Kuan Yew <span className="text-gold-400">AI</span>
            </h1>
            <p className="truncate text-[11px] uppercase tracking-[0.18em] text-slate-muted">
              An interactive historical persona · AI simulation
            </p>
          </div>
          {!empty && (
            <div className="flex gap-2">
              <button
                onClick={chat.clearConversation}
                disabled={chat.isStreaming}
                className="rounded-md border border-ink-600 px-3 py-1.5 text-xs text-cream-200 transition hover:border-gold-500 hover:text-gold-300 disabled:opacity-40"
              >
                Clear chat
              </button>
              <button
                onClick={chat.newConversation}
                className="hidden rounded-md bg-gold-500 px-3 py-1.5 text-xs font-medium text-ink-950 transition hover:bg-gold-400 sm:block"
              >
                New conversation
              </button>
            </div>
          )}
        </header>

        <Disclosure warning={chat.health?.llm_warning ?? null} />

        {/* Messages */}
        <div ref={scrollRef} onScroll={onScroll} className="flex-1 overflow-y-auto">
          {empty ? (
            <WelcomeScreen onAsk={chat.send} disabled={chat.isStreaming} />
          ) : (
            <div className="mx-auto w-full max-w-3xl space-y-8 px-4 py-8 md:px-6">
              {chat.messages.map((m) => (
                <MessageBubble key={m.id} message={m} />
              ))}
            </div>
          )}
        </div>

        {chat.error && (
          <div role="alert" className="mx-auto mb-2 flex w-full max-w-3xl items-start gap-3 rounded-md border border-rust-400/50 bg-rust-400/10 px-4 py-2 text-sm text-cream-100">
            <span className="flex-1">{chat.error}</span>
            <button onClick={chat.dismissError} className="text-slate-muted hover:text-cream-50" aria-label="Dismiss">
              ✕
            </button>
          </div>
        )}

        <Composer onSend={chat.send} onStop={chat.stop} isStreaming={chat.isStreaming} />
      </main>
    </div>
  );
}
