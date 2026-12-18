import type { QItem, SessionEvent } from "./types";

const base = ""; // same origin (served by FastAPI) or proxied in dev

// Researcher auth: a login sets an httpOnly cookie, so requests just need credentials included.
// A legacy admin token (if the researcher pastes one) is sent as a header instead.
function authInit(token: string, init: RequestInit = {}): RequestInit {
  const headers: Record<string, string> = { ...(init.headers as Record<string, string>) };
  if (token) headers["X-Admin-Token"] = token;
  return { ...init, credentials: "include", headers };
}

export interface Identity { authenticated: boolean; username?: string; role?: string }

export async function login(username: string, password: string): Promise<Identity> {
  const res = await fetch(`${base}/auth/login`, authInit("", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  }));
  if (!res.ok) throw new Error(res.status === 401 ? "invalid username or password" : `login failed: ${res.status}`);
  return { authenticated: true, ...(await res.json()) };
}

export async function logout(): Promise<void> {
  await fetch(`${base}/auth/logout`, authInit("", { method: "POST" }));
}

export async function whoami(token = ""): Promise<Identity> {
  const res = await fetch(`${base}/auth/me`, authInit(token));
  if (!res.ok) return { authenticated: false };
  return await res.json();
}

export interface CreatedSession { session_id: string; join_code: string; }

export async function createSession(participantId?: string, experimentId?: string): Promise<CreatedSession> {
  const res = await fetch(`${base}/sessions`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ participant_id: participantId, experiment_id: experimentId, consent: true }),
  });
  if (!res.ok) throw new Error(`createSession failed: ${res.status}`);
  return await res.json();
}

export interface PastSession {
  session_id: string; join_code: string | null; started_at: string | null; phase: string | null;
  status: "live" | "complete" | "aborted" | "interrupted"; abort_reason?: string | null;
  participant_messages?: number; real_outcome?: string | null; match_flag?: boolean | null;
  device?: string | null; steered?: boolean; saved: boolean; resumable: boolean; live: boolean;
}

export async function getHistory(token: string): Promise<PastSession[]> {
  const res = await fetch(`${base}/sessions/history`, authInit(token));
  if (!res.ok) throw new Error("unauthorized");
  return (await res.json()).sessions;
}

export async function reopenSession(token: string, sessionId: string): Promise<{ join_code: string; phase: string }> {
  const res = await fetch(`${base}/sessions/${sessionId}/reopen`, authInit(token, { method: "POST" }));
  if (!res.ok) throw new Error((await res.json()).detail ?? "reopen failed");
  return await res.json();
}

/** Resolve a join code from the researcher to a session id (null if unknown). */
export async function joinByCode(code: string): Promise<{ session_id: string; join_code: string; finished: boolean; reason?: string | null; resumed?: boolean } | null> {
  const res = await fetch(`${base}/join/${encodeURIComponent(code.trim())}`);
  if (!res.ok) return null;
  return await res.json();
}

/**
 * Fetch a session report (or the study report when sessionId is null). The token goes in a
 * header, not the URL, and errors come back as readable messages instead of a JSON page.
 * PDF is rendered on the server only when asked for.
 */
export async function fetchReport(token: string, sessionId: string | null, format: "md" | "pdf"): Promise<Blob> {
  const path = sessionId ? `/sessions/${encodeURIComponent(sessionId)}/report` : "/report";
  const res = await fetch(`${base}${path}?format=${format}`, authInit(token));
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try { detail = (await res.json()).detail ?? detail; } catch { /* not JSON */ }
    throw new Error(res.status === 401 ? "admin token not accepted" : detail);
  }
  return await res.blob();
}

/** Save a blob as a file (works the same in Chrome, Safari and Firefox). */
export function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

export function participantLink(code: string): string {
  return `${location.origin}/?view=participant&code=${code}`;
}

/** True if the server saves sessions in a hosted database; the consent screen says so. */
export async function studyMeta(): Promise<{ cloudDatabase: boolean; realLink: boolean }> {
  const res = await fetch(`${base}/health`);
  if (!res.ok) throw new Error(`health failed: ${res.status}`);
  const j = await res.json();
  return { cloudDatabase: !!j.cloud_database, realLink: !!j.real_link };
}

export async function getQuestionnaire(): Promise<QItem[]> {
  const res = await fetch(`${base}/questionnaire`);
  return (await res.json()).items;
}

export interface LiveSession {
  session_id: string; join_code: string | null; participant_connected: boolean;
  phase: string; turn_count: number; finished: boolean; participant_id?: string | null;
  participant_messages: number; agent_messages: number; max_turns: number;
  questionnaire_answered: number; questionnaire_submitted: boolean; questionnaire_total: number;
  interventions: number;
  device?: string | null;
  progress?: { overall: number; expected_turns_left: number; expected_seconds_left: number; deadline_at?: string | null; seconds_left?: number | null } | null;
}

export async function listSessions(token: string): Promise<LiveSession[]> {
  const res = await fetch(`${base}/sessions`, authInit(token));
  if (!res.ok) throw new Error("unauthorized");
  return (await res.json()).sessions;
}

export async function getNodes(token: string) {
  const res = await fetch(`${base}/nodes`, authInit(token));
  if (!res.ok) throw new Error("unauthorized");
  return (await res.json()).nodes;
}

export async function putRouting(token: string, role: string, routes: string[]) {
  const res = await fetch(`${base}/routing`, authInit(token, {
    method: "PUT", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ role, routes }),
  }));
  return res.ok;
}

export async function postByok(token: string, name: string, kind: string, url: string, apiKey: string) {
  const res = await fetch(`${base}/byok`, authInit(token, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, kind, url: url || null, api_key: apiKey || null }),
  }));
  return res.ok;
}

export async function listExperiments(token: string) {
  const res = await fetch(`${base}/experiments`, authInit(token));
  if (!res.ok) return [];
  return (await res.json()).experiments;
}

export async function createExperiment(token: string, name: string) {
  await fetch(`${base}/experiments`, authInit(token, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  }));
}

export type ConnState = "connecting" | "open" | "reconnecting" | "closed";

export type Handlers = {
  onEvent: (e: SessionEvent) => void;
  /** Called on every (re)connect, before the server replays the session history. */
  onOpen?: () => void;
  onState?: (s: ConnState) => void;
};

/**
 * WebSocket that reconnects on its own (hotspot blips, laptop sleep). On each reconnect the
 * server replays the whole session, so the caller resets its view in `onOpen`.
 */
class ReconnectingSocket {
  private ws: WebSocket | null = null;
  private stopped = false;
  private attempt = 0;
  private timer: number | undefined;

  constructor(private path: string, private h: Handlers) { this.open(); }

  private open() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    this.h.onState?.(this.attempt ? "reconnecting" : "connecting");
    const ws = new WebSocket(`${proto}://${location.host}${this.path}`);
    this.ws = ws;
    ws.onopen = () => { this.attempt = 0; this.h.onOpen?.(); this.h.onState?.("open"); };
    ws.onmessage = (ev) => this.h.onEvent(JSON.parse(ev.data));
    ws.onclose = () => {
      if (this.ws !== ws) return;
      if (this.stopped) { this.h.onState?.("closed"); return; }
      this.attempt += 1;
      this.h.onState?.("reconnecting");
      const delay = Math.min(10000, 500 * 2 ** Math.min(this.attempt, 5));
      this.timer = window.setTimeout(() => this.open(), delay);
    };
  }

  send(obj: any) {
    if (this.ws?.readyState === WebSocket.OPEN) { this.ws.send(JSON.stringify(obj)); return true; }
    return false;
  }

  /** Stop for good (session finished, or the view was closed on purpose). */
  close() { this.stopped = true; window.clearTimeout(this.timer); this.ws?.close(); }
}

export class SessionSocket extends ReconnectingSocket {
  constructor(sessionId: string, token: string | null, h: Handlers, device?: string) {
    const q = token ? `?admin_token=${encodeURIComponent(token)}` : device ? `?device=${device}` : "";
    super(`/sessions/${sessionId}/stream${q}`, h);
  }
  message(text: string) { return this.send({ kind: "message", text }); }
  questionnaire(responses: Record<number, number>) { return this.send({ kind: "questionnaire", responses }); }
  abort() { return this.send({ kind: "abort" }); }
  progress(answered: number) { return this.send({ kind: "questionnaire_progress", answered }); }
  // researcher only (the server ignores these from participant sockets)
  steer(focus: string[] | null, note: string | null) { return this.send({ kind: "steer", focus, note }); }
  finishProfiling() { return this.send({ kind: "finish_profiling" }); }
}

/** Researcher feed: live session list + node health, pushed by the server. */
export class AdminSocket extends ReconnectingSocket {
  constructor(token: string, h: Handlers) {
    super(`/admin/stream${token ? `?admin_token=${encodeURIComponent(token)}` : ""}`, h);
  }
}
