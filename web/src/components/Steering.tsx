import { useEffect, useRef, useState } from "react";
import type { SessionState } from "../useSession";
import { Badge, Button, Input, Panel } from "./ui";

const TRAITS = ["openness", "conscientiousness", "extraversion", "agreeableness", "neuroticism"];
const TOPIC: Record<string, string> = {
  openness: "hobbies, new experiences, curiosity",
  conscientiousness: "planning, routines, deadlines",
  extraversion: "social life, groups, free time",
  agreeableness: "helping, trust, disagreements",
  neuroticism: "stress, pressure, setbacks",
};

/** Live transcript as the researcher sees it (includes the streaming reply). */
export function Transcript({ s, tall }: { s: SessionState; tall?: boolean }) {
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ block: "nearest" }); }, [s.chat.length, s.streaming]);
  return (
    <Panel title="Live conversation">
      <div className={`${tall ? "h-[50vh] min-h-[16rem]" : "max-h-80"} overflow-y-auto space-y-1.5 text-sm pr-1`}>
        {s.chat.length === 0 && <div className="text-xs text-slate-500">no messages yet</div>}
        {s.chat.map((m, i) => {
          const scn = m.who === "scenario" || m.scn;
          return (
            <div key={i} className={scn ? "border-l-2 border-rose-600 pl-2" : ""}>
              <span className={`text-xs font-mono mr-1 ${m.who === "participant" ? "text-blue-400" : scn ? "text-rose-400" : "text-emerald-400"}`}>
                {m.who === "participant" ? "P" : scn ? "SCN" : "A"}
              </span>
              <span className="whitespace-pre-wrap break-words">{m.text}</span>
            </div>
          );
        })}
        {s.streaming && (
          <div><span className="text-xs font-mono mr-1 text-emerald-400">A</span><span className="text-slate-300">{s.streaming}▍</span></div>
        )}
        <div ref={end} />
      </div>
    </Panel>
  );
}

/** The agent's memory: every question it asked with the participant's answer. */
export function Memory({ s }: { s: SessionState }) {
  return (
    <Panel title={`Question & answer memory (${s.memory.length})`}>
      <div className="text-[11px] text-slate-500 mb-2">
        Fed back to the agent each turn so it builds on answers instead of asking again.
        {s.rewrites > 0 && <span className="text-amber-300"> Repeats caught and rewritten: {s.rewrites}.</span>}
      </div>
      <div className="max-h-72 overflow-y-auto space-y-2 text-xs pr-1">
        {s.memory.length === 0 && <div className="text-slate-500">nothing yet</div>}
        {s.memory.map((m, i) => (
          <div key={i} className="border-l-2 border-line pl-2">
            <div className="text-slate-400">
              <span className="font-mono text-slate-500">#{m.turn}</span>{m.topic && <span className="text-slate-500"> · {m.topic}</span>} Q: {m.question}
            </div>
            <div className="text-slate-200">A: {m.answer}</div>
          </div>
        ))}
      </div>
    </Panel>
  );
}

/**
 * Topic coverage + optional researcher steering. Every action is logged with the session
 * (state.interventions) so steered sessions can be flagged or excluded in the analysis.
 */
export function Steering({ s, steer, finishProfiling }: {
  s: SessionState;
  steer: (focus: string[] | null, note: string | null) => boolean;
  finishProfiling: () => boolean;
}) {
  const [note, setNote] = useState("");
  const [pending, setPending] = useState<string | null>(null);
  const profiling = s.phase === "profiling";
  // a steer is consumed by the next reply; clear the "queued" hint when a new plan arrives
  useEffect(() => { setPending(null); }, [s.plan?.turn, s.plan?.steered]);

  const send = (focus: string[] | null, text: string | null, label: string) => {
    if (steer(focus, text)) setPending(label);
  };

  return (
    <Panel title="Topic coverage & steering">
      <div className="text-[11px] text-slate-500 mb-2">
        Optional. Interventions change what the agent asks and are recorded with the session ({s.interventions.length} so far).
      </div>
      <div className="space-y-1.5">
        {TRAITS.map((t) => {
          const info = s.traits[t];
          const conf = info?.confidence ?? 0;
          const n = info?.evidence_count ?? 0;
          const next = s.plan?.focus?.includes(t);
          return (
            <div key={t} className="flex items-center gap-2 text-xs">
              <div className="w-28 shrink-0">
                <div className="capitalize text-slate-200">{t}</div>
                <div className="text-[10px] text-slate-500 truncate">{TOPIC[t]}</div>
              </div>
              <div className="flex-1">
                <div className="h-1.5 bg-ink rounded overflow-hidden">
                  <div className={`h-full ${conf >= 0.5 ? "bg-emerald-500" : conf > 0.2 ? "bg-amber-500" : "bg-rose-500"}`} style={{ width: `${Math.round(conf * 100)}%` }} />
                </div>
                <div className="text-[10px] text-slate-500 mt-0.5">
                  {n === 0 ? "not covered yet" : `${n} signal${n > 1 ? "s" : ""} · conf ${conf.toFixed(2)}`}
                  {next && <span className="text-amber-300"> · next reply</span>}
                </div>
              </div>
              <Button variant="ghost" className="!px-2 !py-1 text-xs" disabled={!profiling}
                onClick={() => send([t], null, `ask about ${t}`)}>ask next</Button>
            </div>
          );
        })}
      </div>

      {s.plan && (
        <div className="mt-3 text-xs text-slate-400">
          Last reply aimed at: <span className="text-slate-200">{s.plan.focus.join(", ") || "free conversation"}</span>
          {s.plan.steered && <Badge color="amber">steered</Badge>}
          {s.plan.note && <div className="text-slate-500">note: “{s.plan.note}”</div>}
        </div>
      )}
      {pending && <div className="mt-1 text-xs text-amber-300">queued for the next reply: {pending}</div>}

      <form className="mt-3 flex gap-2" onSubmit={(e) => {
        e.preventDefault();
        if (note.trim()) { send(null, note.trim(), `“${note.trim()}”`); setNote(""); }
      }}>
        <Input value={note} onChange={(e) => setNote(e.target.value)} disabled={!profiling}
          placeholder="One-off instruction for the next reply, e.g. ask what they do when plans change" />
        <Button type="submit" variant="ghost" disabled={!profiling || !note.trim()}>Send</Button>
      </form>

      <div className="mt-3 flex items-center gap-2">
        <Button variant="danger" disabled={!profiling}
          onClick={() => { if (confirm("End the chat now and move on to the twin + scenario?")) finishProfiling(); }}>
          End chat → twin
        </Button>
        {!profiling && <span className="text-xs text-slate-500">steering is available during the profiling chat</span>}
      </div>
    </Panel>
  );
}

/**
 * The agent's visible reasoning: the planner's notes for the latest reply (goal, question idea,
 * why, what it knows, which topics are covered) and the history of earlier plans.
 */
export function AgentThinking({ s }: { s: SessionState }) {
  const p = s.plan;
  const earlier = s.plans.filter((x) => x.turn !== p?.turn).slice().reverse();
  return (
    <Panel title="Agent thinking">
      {!p && <div className="text-xs text-slate-500">The agent plans each reply once the participant answers.</div>}
      {p && p.planned_by !== "model" && (
        <div className="text-xs text-amber-300 mb-2">
          {p.planned_by === "off" ? "Planner is switched off" : "Planner unavailable for this reply"}: the reply followed the topic only
          ({p.focus.join(", ") || "free conversation"}).
        </div>
      )}
      {p && p.planned_by === "model" && (
        <div className="space-y-2 text-xs">
          <div className="flex items-center gap-2 text-slate-500">
            <span className="font-mono">reply #{p.turn}</span>
            {p.focus.length > 0 && <span>· topic: <span className="text-slate-300">{p.focus.join(", ")}</span></span>}
            {p.steered && <Badge color="amber">steered</Badge>}
          </div>
          <div><span className="text-slate-500">Goal: </span><span className="text-slate-100">{p.goal}</span></div>
          {p.next_question && <div><span className="text-slate-500">Plans to ask: </span><span className="text-emerald-300">“{p.next_question}”</span></div>}
          {p.reasoning && <div className="text-slate-400 italic">Why: {p.reasoning}</div>}
          {!!p.hypotheses && Object.keys(p.hypotheses).length > 0 && (
            <div className="space-y-0.5">
              <div className="text-slate-500">What the answers suggest</div>
              {Object.entries(p.hypotheses).map(([t, h]) => (
                <div key={t}><span className="capitalize text-slate-300">{t}</span><span className="text-slate-400">: {h}</span></div>
              ))}
            </div>
          )}
          {!!p.known?.length && (
            <details>
              <summary className="cursor-pointer text-slate-500">Known so far ({p.known.length})</summary>
              <ul className="mt-1 list-disc pl-4 text-slate-300 space-y-0.5">{p.known.map((k, i) => <li key={i}>{k}</li>)}</ul>
            </details>
          )}
        </div>
      )}
      {!!p?.covered_topics?.length && (
        <div className="mt-3">
          <div className="text-[11px] text-slate-500 mb-1">Topics covered: not asked again in any wording</div>
          <div className="flex flex-wrap gap-1">{p.covered_topics.map((t) => <Badge key={t}>{t}</Badge>)}</div>
        </div>
      )}
      {earlier.length > 0 && (
        <details className="mt-3 text-xs">
          <summary className="cursor-pointer text-slate-500">Earlier plans ({earlier.length})</summary>
          <div className="mt-1 space-y-1.5 max-h-56 overflow-y-auto pr-1">
            {earlier.map((x) => (
              <div key={x.turn} className="border-l-2 border-line pl-2">
                <span className="font-mono text-slate-500">#{x.turn} </span>
                <span className="text-slate-300">{x.goal || (x.focus.join(", ") || "free conversation")}</span>
                {x.next_question && <div className="text-slate-500">asked about: “{x.next_question}”</div>}
              </div>
            ))}
          </div>
        </details>
      )}
    </Panel>
  );
}

const FLAG_LABEL: Record<string, string> = {
  contradiction: "contradiction",
  self_report_gap: "self-report vs chat",
  caution_vs_outcome: "caution vs outcome",
  unverified_claim: "claimed, not verified",
};

/**
 * Consistency flags: points worth a second look, each with the participant's own words or the
 * scores that disagree. Flags, never verdicts, and never shown to the participant.
 */
export function ConsistencyFlags({ s }: { s: SessionState }) {
  return (
    <Panel title={`Consistency flags (${s.flags.length})`}>
      <div className="text-[11px] text-slate-500 mb-2">
        Evidence to look at, not a judgement: text cannot show whether someone is lying.
      </div>
      {s.flags.length === 0 && <div className="text-xs text-slate-500">none so far</div>}
      <div className="max-h-80 overflow-y-auto space-y-2 text-xs pr-1">
        {s.flags.map((f) => (
          <div key={f.id} className="border-l-2 border-amber-600 pl-2 space-y-1">
            <div className="flex items-center gap-2 flex-wrap">
              <Badge color="amber">{FLAG_LABEL[f.kind] ?? f.kind}</Badge>
              <span className="font-mono text-slate-500">turn {f.turn}</span>
              {f.traits.map((t) => <span key={t} className="capitalize text-slate-400">{t}</span>)}
            </div>
            <div className="text-slate-200">{f.summary}</div>
            {f.evidence.map((ev, i) => (
              <div key={i} className="text-slate-400">
                <span className="text-slate-500">{ev.label}: </span>
                <span className="text-slate-300">“{ev.quote}”</span>
              </div>
            ))}
          </div>
        ))}
      </div>
    </Panel>
  );
}
