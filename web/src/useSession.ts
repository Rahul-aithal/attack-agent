import { useCallback, useRef, useState } from "react";
import { SessionSocket } from "./api";
import type { ConnState } from "./api";
import type { SessionEvent, TraitInfo } from "./types";

export interface Check { value: number; target: number; progress: number; per_trait_target?: number }
export interface Progress {
  overall: number;
  checks: { turns: Check; traits_ready: Check; confidence: Check; stability: Check };
  max_turns: number; stopping_rule: boolean; converging: boolean;
  expected_turns_left: number; expected_seconds_left: number; seconds_per_turn: number;
  // chat time limit (null when there is none)
  time_limit_seconds?: number | null; seconds_elapsed?: number; seconds_left?: number | null;
  deadline_at?: string | null; time_bound?: boolean;
}

export interface ChatMsg { who: "agent" | "participant" | "scenario"; text: string; scn?: boolean; }

export interface TwinTurn { message: string; reply: string; outcome: string; confidence: number; reasoning: string; judged_by: string }
// One twin simulation: `reply` is the first reply, `outcome` the final verdict after any follow-ups.
export interface TwinSample {
  reply: string; outcome?: string; confidence?: number; reasoning?: string; judged_by?: string;
  first_outcome?: string; turns?: TwinTurn[]; copied?: boolean;
}

// The planner's notes for one reply (researcher-only `agent_plan` event).
export interface AgentPlan {
  turn: number; focus: string[]; auto_focus: string[]; note?: string | null; steered: boolean;
  planned_by?: "model" | "unavailable" | "off"; goal?: string; next_question?: string;
  reasoning?: string; known?: string[]; covered_topics?: string[];
  hypotheses?: Record<string, string>;
}

// A researcher-only consistency flag (`consistency_flag` event): evidence to look at, never a verdict.
export interface ConsistencyFlag {
  id: number; kind: "contradiction" | "self_report_gap" | "caution_vs_outcome" | "unverified_claim";
  turn: number; summary: string; evidence: { label: string; quote: string }[];
  traits: string[]; source: string;
}

export interface Quote { label: string; quote: string }
// Weakness / Training Needs report (researcher-only `training_report` event).
export interface TrainingReport {
  personality_summary: { text: string; traits: Record<string, { score_1_5: number; level: string; confidence: number; uncertain: boolean; self_report_1_5: number | null }> };
  scenario_result: { principle: string | null; principle_label: string | null; outcome: string | null; first_reaction: string | null; exchanges: number; claim_status: string | null; judged_by: string | null; summary: string; page_visited: boolean | null; visits: number };
  twin_prediction: { predicted: string | null; first_reaction?: string | null; source: string | null; reliable: boolean; match: boolean | null; gap: string };
  key_weaknesses: { area: string; evidence: Quote[]; related_traits: string[]; training_suggestion: string; basis: "observed" | "trait_hypothesis"; priority: "high" | "medium" | "low"; note?: string }[];
  strengths: { area: string; evidence: Quote[] }[];
  recommended_training_focus: string[];
  caveats: string[];
  includes_self_report: boolean;
}

export interface SessionState {
  phase: string;
  chat: ChatMsg[];
  streaming: string;
  traits: Record<string, TraitInfo>;
  stability: number;
  avgConfidence: number;
  convergence: { turn: number;[k: string]: number }[];
  evidence: { trait: string; signal: string; delta: number }[];
  trace: string[];
  scenario?: { message: string; principle: string; reason: string; fromAgent?: boolean };
  twin?: {
    predicted_outcome: string; confidence: number; reasoning: string; source?: string;
    first_reaction?: string | null;
    samples?: TwinSample[];
  };
  outcome?: { real_outcome: string; twin_outcome: string; match_flag: boolean | null; judged_by?: string | null; rationale?: string | null };
  questionnaireResult?: { answered: number; mae: number | null };
  debrief?: string;
  awaiting?: string;
  awaitQuestionnaire: boolean;
  selfReport?: Record<string, number>;
  error?: string;
  plan?: AgentPlan;
  plans: AgentPlan[];
  memory: { turn: number; topic: string | null; question: string; answer: string }[];
  rewrites: number;
  flags: ConsistencyFlag[];
  training?: TrainingReport;
  landingVisits: { at?: string; ip?: string | null; ua?: string | null }[];
  progress?: Progress;
  /** why the profiling chat ended: stop_rule | max_turns | time_limit | researcher */
  profilingEnd?: { reason: string | null; replies: number; seconds: number };
  interventions: { type: string; turn: number; phase: string; at: string; focus?: string[] | null; note?: string | null }[];
}

const initial: SessionState = {
  phase: "", chat: [], streaming: "", traits: {}, stability: 0, avgConfidence: 0,
  convergence: [], evidence: [], trace: [], awaitQuestionnaire: false, interventions: [], memory: [], plans: [], rewrites: 0, flags: [], landingVisits: [],
};

export function detectDevice(): "mobile" | "desktop" {
  const coarse = window.matchMedia?.("(pointer: coarse)").matches;
  return coarse && Math.min(window.innerWidth, window.innerHeight) < 820 ? "mobile" : "desktop";
}

export function useSession() {
  const [state, setState] = useState<SessionState>(initial);
  const [conn, setConn] = useState<ConnState>("closed");
  const sockRef = useRef<SessionSocket | null>(null);

  const handle = useCallback((e: SessionEvent) => {
    setState((s) => {
      const ns = { ...s };
      switch (e.type) {
        case "phase_change":
          ns.phase = e.phase;
          ns.awaiting = undefined; // a new phase always starts with the agent working
          ns.trace = [...s.trace, `→ phase: ${e.phase}`];
          break;
        case "agent_token":
          ns.streaming = s.streaming + e.token;
          break;
        case "memory":
          ns.memory = [...s.memory, { turn: e.turn, topic: e.topic, question: e.question, answer: e.answer }];
          break;
        case "agent_rewrite":
          ns.rewrites = s.rewrites + 1;
          ns.trace = [...s.trace, `repeat caught by ${e.method ?? "words"}${e.similarity != null ? ` (${e.similarity})` : ""} (turn ${e.turn}): “${e.repeated}” → ${e.fixed ? "rewritten" : "could not rewrite"}`];
          break;
        case "agent_plan":
        {
          const plan = e as unknown as AgentPlan;
          ns.plan = plan;
          // a resumed session replays only its last plan; don't duplicate a turn already shown
          ns.plans = s.plans.some((p) => p.turn === plan.turn) ? s.plans : [...s.plans, plan];
        }
          break;
        case "intervention":
          // the event's own type is always "intervention"; what was done is in `kind`
          ns.interventions = [...s.interventions, { ...(e as any), type: e.kind }];
          ns.trace = [...s.trace, `researcher: ${e.kind}${e.focus ? ` → ${e.focus.join(", ")}` : ""}${e.note ? ` (“${e.note}”)` : ""}`];
          break;
        case "consistency_flag":
        {
          const flag = e as unknown as ConsistencyFlag;
          ns.flags = s.flags.some((f) => f.id === flag.id) ? s.flags : [...s.flags, flag];
        }
          break;
        case "landing_visit":
          // researcher-only: the real study link was opened. `count` is the running total.
          ns.landingVisits = (e.count ?? s.landingVisits.length + 1) <= s.landingVisits.length
            ? s.landingVisits
            : [...s.landingVisits, { at: e.at, ip: e.ip, ua: e.ua }];
          ns.trace = [...s.trace, `real study link opened (visit ${e.count ?? s.landingVisits.length + 1})`];
          break;
        case "training_report":
        {
          const { type: _t, session_id: _s, ...report } = e;
          ns.training = report as unknown as TrainingReport;
        }
          break;
        case "participant_message":
          ns.chat = [...s.chat, { who: "participant", text: e.text }];
          break;
        case "error":
          ns.error = e.message;
          break;
        case "replaced":
          ns.error = "replaced";
          break;
        case "agent_message":
          ns.chat = [...s.chat, { who: "agent", text: e.text }];
          ns.streaming = "";
          break;
        case "trait_update":
          ns.evidence = [{ trait: e.trait, signal: `Δ ${e.delta > 0 ? "+" : ""}${e.delta}`, delta: e.delta }, ...s.evidence].slice(0, 40);
          break;
        case "profile": {
          ns.traits = e.traits;
          ns.stability = e.stability;
          ns.avgConfidence = e.avg_confidence;
          if (e.progress) ns.progress = e.progress;
          const row: any = { turn: e.turn };
          for (const [k, v] of Object.entries(e.traits as Record<string, TraitInfo>)) row[k] = v.score;
          ns.convergence = [...s.convergence, row];
          break;
        }
        case "profiling_end":
          ns.profilingEnd = { reason: e.reason, replies: e.replies, seconds: e.seconds };
          break;
        case "scenario_message":
          // from_agent: delivered by the chat assistant itself; renders as its own next message,
          // so only the separate-contact variant keeps the "scenario" presentation.
          ns.scenario = { message: e.message, principle: e.principle, reason: e.reason, fromAgent: !!e.from_agent };
          ns.chat = [...s.chat, e.from_agent
            ? { who: "agent", text: e.message, scn: true }
            : { who: "scenario", text: e.message }];
          break;
        case "twin_prediction":
          ns.twin = { predicted_outcome: e.predicted_outcome, confidence: e.confidence, reasoning: e.reasoning, source: e.source, first_reaction: e.first_reaction, samples: e.samples };
          ns.trace = [...s.trace, `twin predicts ${e.predicted_outcome} (${e.confidence})`];
          break;
        case "outcome":
          ns.outcome = { real_outcome: e.real_outcome, twin_outcome: e.twin_outcome, match_flag: e.match_flag, judged_by: e.judged_by, rationale: e.rationale };
          break;
        case "questionnaire_result":
          ns.questionnaireResult = { answered: e.answered, mae: e.comparison?.mae ?? null };
          ns.awaitQuestionnaire = false;
          if (e.comparison?.per_trait) {
            const sr: Record<string, number> = {};
            for (const [k, v] of Object.entries<any>(e.comparison.per_trait)) sr[k] = v.self_report;
            ns.selfReport = sr;
          }
          break;
        case "debrief":
          ns.debrief = e.message;
          break;
        case "await_message":
          ns.awaiting = e.context;
          break;
        case "await_questionnaire":
          ns.awaitQuestionnaire = true;
          break;
      }
      return ns;
    });
    // A finished (or unknown) session is closed by the server on purpose: stop reconnecting.
    if (e.type === "complete" || e.type === "aborted" || e.type === "replaced" || (e.type === "error" && e.message === "session not found")) {
      sockRef.current?.close();
    }
  }, []);

  const connect = useCallback((sessionId: string, token: string | null) => {
    sockRef.current?.close();
    // Every (re)connect replays the full session, so start from a clean view each time.
    sockRef.current = new SessionSocket(sessionId, token, {
      onEvent: handle,
      onOpen: () => {
        setState(initial);
        // participant only: lets the agent keep messages short on phones
        if (!token) sockRef.current?.send({ kind: "client_info", device: detectDevice() });
      },
      onState: setConn,
    }, token ? undefined : detectDevice());
  }, [handle]);

  // The server echoes the message back as `participant_message`, which adds it to the chat (and
  // restores it after a reconnect), so nothing is appended locally here.
  const sendMessage = useCallback((text: string): boolean => {
    const sent = sockRef.current?.message(text) ?? false;
    if (sent) setState((s) => ({ ...s, awaiting: undefined }));
    return sent;
  }, []);

  const sendQuestionnaire = useCallback((r: Record<number, number>) => sockRef.current?.questionnaire(r), []);
  const abort = useCallback(() => sockRef.current?.abort(), []);
  const sendProgress = useCallback((answered: number) => sockRef.current?.progress(answered), []);
  const steer = useCallback((focus: string[] | null, note: string | null) => sockRef.current?.steer(focus, note) ?? false, []);
  const finishProfiling = useCallback(() => sockRef.current?.finishProfiling() ?? false, []);
  const disconnect = useCallback(() => { sockRef.current?.close(); sockRef.current = null; }, []);
  const reset = useCallback(() => setState(initial), []);

  return { state, conn, connect, disconnect, sendMessage, sendQuestionnaire, sendProgress, steer, finishProfiling, abort, reset };
}
