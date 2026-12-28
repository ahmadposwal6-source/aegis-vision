/** AI Investigation & Security Analytics Chatbot contract (decision D-027). Field names are the Core API's
 * (backend/services/core_api/src/application/dtos/assistant_dto.py). */

export type EntityType = "ALERT" | "INCIDENT" | "CAMERA" | "EVIDENCE" | "MANUAL_REPORT" | "LOCATION" | "POLICY";
export type Provider = "deterministic" | "ollama" | "openai_compatible";
export type ToolOutcome = "OK" | "EMPTY" | "DENIED" | "ERROR";

export interface Citation {
  entity_type: EntityType;
  id: string;
  label: string;
  /** Web app path of the record, e.g. /incidents/<id>. */
  route: string;
  /** CAMERA references: the location-based Camera ID (D-029), when the camera has one. */
  camera_code?: string | null;
}

export interface ToolCallSummary {
  tool: string;
  arguments: Record<string, unknown>;
  outcome: ToolOutcome;
  rows: number;
  latency_ms: number;
  error?: string | null;
  /** What the tool returned (user story F-10.5); absent in older answers. */
  output?: Record<string, unknown> | null;
}

export type Block =
  | { type: "metrics"; items: { label: string; value: string | number }[] }
  | { type: "table"; title: string; columns: string[]; rows: (string | number)[][] }
  | { type: "bars"; title: string; items: { label: string; value: number }[] }
  | {
      type: "timeline";
      title: string;
      items: { at: string; label: string; detail: string; entity_type?: EntityType; entity_id?: string }[];
    }
  | {
      type: "stages";
      title: string;
      items: { title: string; status: "DONE" | "NOTHING_FOUND" | "FAILED" | "WAITING"; summary: string }[];
    }
  | { type: "notice"; tone: "info" | "warning"; text: string };

export interface AssistantMessage {
  id: string;
  session_id: string;
  role: "USER" | "ASSISTANT";
  content: string;
  citations: Citation[];
  tool_calls: ToolCallSummary[];
  blocks: Block[];
  insufficient_evidence: boolean;
  provider: Provider | null;
  model_name: string | null;
  created_at: string;
  /** Decision D-032: the owner's thumbs on an answer (kept for the offline, admin-run export only). */
  user_feedback?: MessageFeedback | null;
  feedback_at?: string | null;
}

export type MessageFeedback = "UP" | "DOWN";

export interface AssistantSession {
  id: string;
  title: string;
  context_incident_id: string | null;
  context_incident_reference: string | null;
  created_at: string;
  updated_at: string;
  last_active_at: string;
  message_count: number;
}

export interface AssistantSessionDetail extends AssistantSession {
  messages: AssistantMessage[];
  proposals?: Proposal[];
}

/** An action the assistant prepared (user story F-10.2). Nothing happens until its owner approves it. */
export interface Proposal {
  id: string;
  incident_id: string;
  incident_reference: string;
  action: "ADD_NOTE" | "CHANGE_STATUS";
  note: string | null;
  to_status: string | null;
  status: "PENDING" | "APPROVED" | "REJECTED" | "REPLACED";
  created_at: string;
  decided_at: string | null;
}

/** An approved manual or policy the assistant quotes from (user story F-10.3). */
export interface PolicyDocument {
  id: string;
  title: string;
  file_name: string;
  page_count: number;
  uploaded_by_name: string;
  created_at: string;
}

export interface AssistantExchange {
  proposal?: Proposal | null;
  session: AssistantSession;
  user_message: AssistantMessage;
  assistant_message: AssistantMessage;
}

export interface Capability {
  key: string;
  title: string;
  description: string;
  examples: string[];
}

export interface AssistantStatus {
  provider: Provider;
  provider_label: string;
  model_name: string;
  available: boolean;
  detail: string;
  read_only: true;
  file_uploads: false;
  retention_days: number;
  role: "ADMIN" | "SUPERVISOR";
  capabilities: Capability[];
  tools: string[];
  safety_note: string;
}
