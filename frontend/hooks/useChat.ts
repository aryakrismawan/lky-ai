"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import type { Conversation, Health, Message } from "@/lib/types";
import { api, streamChat } from "@/services/api";

const uid = () => Math.random().toString(36).slice(2) + Date.now().toString(36);

export function useChat() {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [isStreaming, setIsStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const refreshConversations = useCallback(async () => {
    try {
      setConversations(await api.listConversations());
    } catch {
      /* sidebar stays as is; the banner reports connectivity */
    }
  }, []);

  useEffect(() => {
    api
      .health()
      .then(setHealth)
      .catch((e: Error) => setError(`Backend unavailable: ${e.message}`));
    refreshConversations();
  }, [refreshConversations]);

  const selectConversation = useCallback(
    async (id: string) => {
      if (isStreaming) abortRef.current?.abort();
      setError(null);
      setActiveId(id);
      try {
        const conv = await api.getConversation(id);
        setMessages(conv.messages.map((m) => ({ ...m, status: "done" as const })));
      } catch (e) {
        setError((e as Error).message);
        setMessages([]);
      }
    },
    [isStreaming],
  );

  const newConversation = useCallback(() => {
    abortRef.current?.abort();
    setActiveId(null);
    setMessages([]);
    setError(null);
  }, []);

  const clearConversation = useCallback(async () => {
    if (!activeId) {
      setMessages([]);
      return;
    }
    abortRef.current?.abort();
    await api.clearConversation(activeId).catch((e: Error) => setError(e.message));
    setMessages([]);
  }, [activeId]);

  const deleteConversation = useCallback(
    async (id: string) => {
      await api.deleteConversation(id).catch((e: Error) => setError(e.message));
      if (id === activeId) newConversation();
      refreshConversations();
    },
    [activeId, newConversation, refreshConversations],
  );

  const stop = useCallback(() => abortRef.current?.abort(), []);

  const send = useCallback(
    async (question: string) => {
      const q = question.trim();
      if (!q || isStreaming) return;
      setError(null);
      const userMsg: Message = { id: uid(), role: "user", content: q, status: "done" };
      const asstId = uid();
      const asstMsg: Message = { id: asstId, role: "assistant", content: "", status: "streaming", meta: {} };
      setMessages((prev) => [...prev, userMsg, asstMsg]);
      setIsStreaming(true);

      const ctrl = new AbortController();
      abortRef.current = ctrl;
      const patch = (fn: (m: Message) => Message) =>
        setMessages((prev) => prev.map((m) => (m.id === asstId ? fn(m) : m)));

      try {
        await streamChat(
          q,
          activeId,
          (ev) => {
            switch (ev.type) {
              case "meta":
                if (!activeId) setActiveId(ev.data.conversation_id);
                patch((m) => ({ ...m, meta: { ...m.meta, ...ev.data } }));
                break;
              case "token":
                patch((m) => ({ ...m, content: m.content + ev.data.text }));
                break;
              case "done":
                patch((m) => ({
                  ...m,
                  id: ev.data.message_id,
                  content: ev.data.final_text,
                  status: "done",
                  meta: { ...m.meta, grounding: ev.data.grounding },
                }));
                break;
              case "error":
                if (ev.data.conversation_id && !activeId) setActiveId(ev.data.conversation_id);
                patch((m) => ({ ...m, status: "error", error: ev.data.message }));
                break;
            }
          },
          ctrl.signal,
        );
      } catch (e) {
        const aborted = (e as Error).name === "AbortError";
        patch((m) => ({
          ...m,
          status: aborted ? "done" : "error",
          content: aborted && m.content ? m.content + "\n\n_[Stopped.]_" : m.content,
          error: aborted ? undefined : (e as Error).message,
        }));
      } finally {
        setIsStreaming(false);
        abortRef.current = null;
        refreshConversations();
      }
    },
    [activeId, isStreaming, refreshConversations],
  );

  return {
    conversations,
    activeId,
    messages,
    isStreaming,
    error,
    health,
    send,
    stop,
    newConversation,
    selectConversation,
    clearConversation,
    deleteConversation,
    dismissError: () => setError(null),
  };
}
