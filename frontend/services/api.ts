import type { ChatEvent, Conversation, Health, Message } from "@/lib/types";

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (body?.detail) detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* non-JSON error body */
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => fetch("/api/health", { cache: "no-store" }).then(json<Health>),
  listConversations: () => fetch("/api/conversations", { cache: "no-store" }).then(json<Conversation[]>),
  getConversation: (id: string) =>
    fetch(`/api/conversations/${id}`, { cache: "no-store" }).then(json<Conversation & { messages: Message[] }>),
  renameConversation: (id: string, title: string) =>
    fetch(`/api/conversations/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title }),
    }).then(json<Conversation>),
  clearConversation: (id: string) => fetch(`/api/conversations/${id}/clear`, { method: "POST" }).then(json),
  deleteConversation: (id: string) => fetch(`/api/conversations/${id}`, { method: "DELETE" }).then(json),
};

/** POST /api/chat and parse the Server-Sent Events stream. */
export async function streamChat(
  question: string,
  conversationId: string | null,
  onEvent: (ev: ChatEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const res = await fetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify({ question, conversation_id: conversationId }),
    signal,
  });
  if (!res.ok || !res.body) {
    await json(res); // throws with server detail
    throw new Error("Empty response from server");
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let idx: number;
    while ((idx = buffer.indexOf("\n\n")) !== -1) {
      const block = buffer.slice(0, idx);
      buffer = buffer.slice(idx + 2);
      let type = "message";
      const data: string[] = [];
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) type = line.slice(6).trim();
        else if (line.startsWith("data:")) data.push(line.slice(5).trimStart());
      }
      if (!data.length) continue;
      try {
        onEvent({ type, data: JSON.parse(data.join("\n")) } as ChatEvent);
      } catch {
        /* ignore malformed event */
      }
    }
  }
}
