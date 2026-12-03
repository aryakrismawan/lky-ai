export type Role = "user" | "assistant";

export type Mode =
  | "historical"
  | "advice"
  | "geopolitical"
  | "hypothetical"
  | "critical"
  | "contemporary"
  | "general";

export interface Source {
  n: number;
  chunk_id: string;
  doc_id: string;
  title: string;
  date: string | null;
  doc_type: string | null;
  source_kind: "primary" | "secondary" | null;
  layer: string | null;
  url: string | null;
  section: string | null;
  page_start: number | null;
  page_end: number | null;
  label: string;
  excerpt: string;
  similarity: number | null;
}

export interface WebSource {
  n: number;
  title: string;
  url: string;
}

export interface Grounding {
  citations_used: number[];
  invalid_citations_removed: (number | string)[];
  web_citations_used: number[];
  quotes_checked: number;
  quotes_verified: number;
  unverified_quotes: string[];
  anachronism_flags: string[];
  uncited: boolean;
  evidence_sufficient: boolean;
}

export interface ProviderInfo {
  provider: string;
  model: string;
  generates: boolean;
}

export interface MessageMeta {
  mode?: Mode;
  contemporary?: boolean;
  sources?: Source[];
  web_sources?: WebSource[];
  grounding?: Grounding;
  provider?: ProviderInfo;
  evidence_sufficient?: boolean;
}

export interface Message {
  id: string;
  role: Role;
  content: string;
  meta?: MessageMeta;
  status?: "streaming" | "done" | "error";
  error?: string;
  created_at?: string;
}

export interface Conversation {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface Health {
  status: string;
  llm: ProviderInfo;
  llm_warning: string | null;
  embedding_model: string;
  knowledge_base: { documents: number; primary_documents: number; secondary_documents: number; chunks: number };
}

export type ChatEvent =
  | { type: "meta"; data: MessageMeta & { conversation_id: string; conversation_title: string; provider_warning?: string | null } }
  | { type: "token"; data: { text: string } }
  | { type: "done"; data: { message_id: string; conversation_id: string; final_text: string; grounding: Grounding } }
  | { type: "error"; data: { message: string; retryable?: boolean; conversation_id?: string } };
