import type { SessionState } from "../useSession";
import { Badge, Panel } from "./ui";

const PRIORITY_COLOR: Record<string, string> = { high: "red", medium: "amber", low: "slate" };

/**
 * Weakness / Training Needs report: built from the session once the real outcome is known.
 * Every weakness and strength quotes the session; trait-based items are unverified hypotheses.
 */
export function TrainingReportPanel({ s }: { s: SessionState }) {
  const r = s.training;
  return (
    <Panel title="Weakness / training needs">
      {!r && <div className="text-xs text-slate-500">Appears once the participant has answered the simulated request.</div>}
      {r && (
        <div className="space-y-3 text-xs">
          <div className="space-y-1">
            <div><span className="text-slate-500">Personality: </span><span className="text-slate-200">{r.personality_summary.text}</span></div>
            <div><span className="text-slate-500">Scenario{r.scenario_result.principle_label ? ` (${r.scenario_result.principle_label} appeal)` : ""}: </span><span className="text-slate-200">{r.scenario_result.summary}</span></div>
            {r.scenario_result.page_visited !== null && (
              <div>
                <span className="text-slate-500">Real study page: </span>
                {r.scenario_result.page_visited
                  ? <Badge color="red">opened (verified) ×{r.scenario_result.visits}</Badge>
                  : <Badge color="slate">not opened</Badge>}
              </div>
            )}
            <div>
              <span className="text-slate-500">Twin vs real: </span>
              {!r.twin_prediction.reliable && <Badge color="amber">not a real prediction</Badge>}{" "}
              <span className="text-slate-300">{r.twin_prediction.gap}</span>
            </div>
          </div>

          <div>
            <div className="text-slate-400 font-semibold mb-1">Key weaknesses ({r.key_weaknesses.length})</div>
            {r.key_weaknesses.length === 0 && <div className="text-slate-500">none observed</div>}
            <div className="space-y-2">
              {r.key_weaknesses.map((w, i) => (
                <div key={i} className="border-l-2 border-rose-700 pl-2 space-y-0.5">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="text-slate-100 font-medium">{w.area}</span>
                    <Badge color={PRIORITY_COLOR[w.priority]}>{w.priority}</Badge>
                    <Badge color={w.basis === "observed" ? "blue" : "slate"}>{w.basis === "observed" ? "observed" : "trait hypothesis"}</Badge>
                    {w.related_traits.map((t) => <span key={t} className="capitalize text-slate-500">{t}</span>)}
                  </div>
                  {w.evidence.map((ev, j) => (
                    <div key={j} className="text-slate-400"><span className="text-slate-500">{ev.label}: </span>“{ev.quote}”</div>
                  ))}
                  {w.note && <div className="text-slate-500 italic">{w.note}</div>}
                  <div className="text-emerald-300">Training: {w.training_suggestion}</div>
                </div>
              ))}
            </div>
          </div>

          {r.strengths.length > 0 && (
            <div>
              <div className="text-slate-400 font-semibold mb-1">Strengths</div>
              <div className="space-y-1.5">
                {r.strengths.map((st, i) => (
                  <div key={i} className="border-l-2 border-emerald-700 pl-2">
                    <div className="text-slate-100">{st.area}</div>
                    {st.evidence.map((ev, j) => (
                      <div key={j} className="text-slate-400"><span className="text-slate-500">{ev.label}: </span>“{ev.quote}”</div>
                    ))}
                  </div>
                ))}
              </div>
            </div>
          )}

          <div>
            <div className="text-slate-400 font-semibold mb-1">Recommended training focus</div>
            <ol className="list-decimal pl-4 space-y-0.5 text-slate-200">
              {r.recommended_training_focus.map((f, i) => <li key={i}>{f}</li>)}
            </ol>
          </div>

          {r.caveats.length > 0 && (
            <ul className="list-disc pl-4 space-y-0.5 text-slate-500">
              {r.caveats.map((c, i) => <li key={i}>{c}</li>)}
            </ul>
          )}
        </div>
      )}
    </Panel>
  );
}
