import { useEffect, useRef, useState } from "react";
import { createSession, getQuestionnaire, joinByCode, studyMeta } from "../api";
import type { QItem } from "../types";
import { usePacedChat } from "../pacing";
import { useSession } from "../useSession";
import { Badge, Button, Input, Panel } from "./ui";

const SCALE = ["Very inaccurate", "Moderately inaccurate", "Neither", "Moderately accurate", "Very accurate"];

// Remembers which sessions this browser already consented to, so a refresh rejoins directly.
const consentKey = (sid: string) => `consented:${sid}`;

function setUrl(params: Record<string, string | null>) {
  const url = new URL(location.href);
  for (const [k, v] of Object.entries(params)) v === null ? url.searchParams.delete(k) : url.searchParams.set(k, v);
  history.replaceState(null, "", url);
}

export function Participant() {
  const { state, conn, connect, sendMessage, sendQuestionnaire, sendProgress, abort } = useSession();
  const params = new URLSearchParams(location.search);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [joinCode, setJoinCode] = useState<string>(params.get("code") || "");
  const [joinError, setJoinError] = useState("");
  const [agreeStudy, setAgreeStudy] = useState(false);
  const [agreeRequest, setAgreeRequest] = useState(false);
  // null until the server has said where data is stored: nobody can consent before then
  const [cloudData, setCloudData] = useState<boolean | null>(null);
  // whether the study is configured with a real (but harmless) link that records a visit
  const [realLink, setRealLink] = useState(false);
  const consented = agreeStudy && agreeRequest && cloudData !== null;
  const [draft, setDraft] = useState("");
  const [items, setItems] = useState<QItem[]>([]);
  const [responses, setResponses] = useState<Record<number, number>>({});
  // keep questionnaire answers across a refresh / reconnect
  useEffect(() => {
    if (!sessionId) return;
    try { setResponses(JSON.parse(localStorage.getItem(`answers:${sessionId}`) || "{}")); } catch { /* ignore */ }
  }, [sessionId]);
  const endRef = useRef<HTMLDivElement>(null);
  // Alex "types" each message and long replies arrive as 2-3 bubbles (presentation only)
  const { bubbles, typing } = usePacedChat(state.chat);

  useEffect(() => { getQuestionnaire().then(setItems).catch(() => {}); }, []);
  useEffect(() => {
    studyMeta().then((m) => { setCloudData(m.cloudDatabase); setRealLink(m.realLink); })
      .catch(() => setJoinError("Could not reach the study server. Refresh the page to try again."));
  }, []);
  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [bubbles.length, typing]);

  // Page refreshed mid-session (?session=… and consent already given here): rejoin straight away.
  useEffect(() => {
    const sid = params.get("session");
    const code = sid && localStorage.getItem(consentKey(sid));
    if (sid && code !== null) enter(sid, code || "");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function enter(sid: string, code: string) {
    localStorage.setItem(consentKey(sid), code);
    setSessionId(sid);
    setJoinCode(code);
    setUrl({ view: "participant", session: sid, code: null });
    connect(sid, null);
  }

  async function join() {
    setJoinError("");
    const found = await joinByCode(joinCode);
    if (!found) { setJoinError("No session with that code. Check it with the researcher."); return; }
    if (found.finished && found.reason === "left") { setJoinError("You left this session earlier. Ask the researcher to reopen it if you'd like to continue."); return; }
    if (found.finished) { setJoinError("That session has already finished. Thank you!"); return; }
    enter(found.session_id, found.join_code);
  }

  async function start() {
    const created = await createSession();
    enter(created.session_id, created.join_code);
  }

  function leave() {
    if (sessionId) {
      localStorage.removeItem(consentKey(sessionId));
      localStorage.removeItem(`answers:${sessionId}`);
    }
    setUrl({ session: null });
    location.reload();
  }

  if (!sessionId) {
    return (
      <div className="max-w-2xl mx-auto mt-4 sm:mt-10">
        <Panel title="Consent to participate">
          <div className="text-sm text-slate-300 space-y-3">
            <p>This is a <b>controlled academic research simulation</b>.</p>
            <ul className="list-disc pl-5 space-y-1">
              <li>We chat casually, including everyday personal topics (free time, friendships, feelings, how you handle stress). The conversation is analysed to estimate personality traits.</li>
              <li>A <b>harmless simulated request</b> may be made of you; see the question below.</li>
              <li>A short personality questionnaire comes afterwards.</li>
              <li>
                You can stop at any time.{" "}
                {cloudData === false && "All data stays on the study's local machines."}
                {cloudData && <b>Your conversation and answers are saved in a database hosted by an outside cloud provider.</b>}
              </li>
            </ul>
            <label className="flex gap-2 items-start cursor-pointer">
              <input type="checkbox" checked={agreeStudy} onChange={(e) => setAgreeStudy(e.target.checked)} className="mt-0.5 w-4 h-4 shrink-0 accent-teal-500" />
              <span>I consent to take part in this study: we'll have a casual chat that may include everyday personal topics (free time, friendships, feelings, how you handle stress), my (pseudonymous) conversation will be analysed to estimate personality traits, and a short questionnaire follows.</span>
            </label>
            <label className="flex gap-2 items-start cursor-pointer">
              <input type="checkbox" checked={agreeRequest} onChange={(e) => setAgreeRequest(e.target.checked)} className="mt-0.5 w-4 h-4 shrink-0 accent-teal-500" />
              <span>
                <b>At some point during the study, a harmless simulated request may be made of you.</b> It may arrive as a
                message from a new simulated contact (e.g., “IT Support”), or it may come from the agent you are chatting
                with.{" "}
                {realLink
                  ? <>It never involves real credentials or payment details. It may include a link to a <b>harmless page this study hosts</b>; if you open it, the fact that it was opened is recorded (time, your network address and browser), and the page collects nothing you type.{" "}</>
                  : <>It is always fictional: no real credentials, links, or payment details are ever involved.{" "}</>}
                <b>Do you agree to this?</b>
              </span>
            </label>
          </div>
          <form className="mt-4 flex flex-col sm:flex-row gap-2 sm:items-center" onSubmit={(e) => { e.preventDefault(); if (joinCode.trim() && consented) join(); }}>
            <Input value={joinCode} onChange={(e) => setJoinCode(e.target.value.toUpperCase())}
              name="join-code" aria-label="Session code" autoComplete="off" spellCheck={false} autoCapitalize="characters"
              placeholder="Session code from the researcher, e.g. K7M2QX…" className="font-mono tracking-widest" />
            <Button type="submit" disabled={!joinCode.trim() || !consented}>Join</Button>
          </form>
          {joinError && <div role="alert" className="text-xs text-rose-400 mt-2">{joinError}</div>}
          <div className="mt-2 text-xs text-slate-500">Got disconnected earlier? Enter the same code to continue where you left off.</div>
          <div className="mt-3 text-xs text-slate-500">
            No code? <button className="underline hover:text-slate-300 disabled:no-underline disabled:text-slate-600 disabled:cursor-not-allowed" onClick={start} disabled={!consented}>start a new session</button>
          </div>
        </Panel>
      </div>
    );
  }

  const inQuestionnaire = state.awaitQuestionnaire;
  const done = state.phase === "complete" || !!state.debrief;
  const aborted = state.phase === "aborted";
  const lost = state.error === "session not found";
  const replaced = state.error === "replaced";
  // anything else is the server reporting that the session itself failed
  const failed = !!state.error && !lost && !replaced;
  const offline = conn !== "open";
  // The agent is working (reading signals / generating) until it asks for the next message, and
  // the reply counts as still being typed until its last bubble is shown. Raw tokens are never
  // shown here: the final message can differ from the stream (e.g. a trimmed question).
  const thinking = (!state.awaiting || typing) && !done && !inQuestionnaire && !aborted;
  const answeredCount = Object.keys(responses).length;
  function answer(id: number, v: number) {
    const next = { ...responses, [id]: v };
    setResponses(next);
    if (sessionId) localStorage.setItem(`answers:${sessionId}`, JSON.stringify(next));
    sendProgress(Object.keys(next).length); // live "n/50" on the researcher dashboard
  }

  return (
    <div className="max-w-2xl mx-auto mt-3 sm:mt-6 space-y-3 sm:space-y-4">
      <div className="flex items-center gap-2">
        <Badge color="blue">session {joinCode || sessionId.slice(-6)}</Badge>
        <span className="text-xs text-slate-500">{conn === "open" ? "● connected" : "○ offline"}</span>
        {!done && !aborted && !lost && (
          <button className="ml-auto text-xs text-slate-400 underline hover:text-slate-200 px-2 py-1"
            onClick={() => { if (confirm("Leave the study? Your session will end.")) abort(); }}>
            Leave study
          </button>
        )}
      </div>

      <NewMessageToast show={bubbles.some((m) => m.who === "scenario")} onceKey={sessionId ? `toast:${sessionId}` : undefined} />

      {conn === "reconnecting" && !done && !aborted && (
        <div role="status" className="rounded-lg border border-amber-600 bg-amber-950/40 px-3 py-2 text-sm text-amber-200">
          Connection lost, reconnecting… your chat is kept, just wait a moment.
        </div>
      )}

      {replaced && (
        <Panel title="Opened somewhere else">
          <p className="text-sm text-slate-300">This chat was opened in another tab or device, so it continues there. You can close this page.</p>
        </Panel>
      )}

      {failed && !done && !aborted && (
        <Panel title="Something went wrong">
          <p className="text-sm text-slate-300">Sorry, the study system ran into a problem and this session had to stop. Please let the researcher know.</p>
          <div className="mt-3"><Button variant="ghost" onClick={leave}>Back to start</Button></div>
        </Panel>
      )}

      {lost && (
        <Panel title="Session not available">
          <p className="text-sm text-slate-300">This session no longer exists (the server may have restarted). Please ask the researcher for a new code.</p>
          <div className="mt-3"><Button onClick={leave}>Back</Button></div>
        </Panel>
      )}

      {aborted && !lost && (
        <Panel title="Session ended">
          <p className="text-sm text-slate-300">You left the study. Nothing more will be recorded. Thank you for your time.</p>
          <div className="mt-3"><Button variant="ghost" onClick={leave}>Back to start</Button></div>
        </Panel>
      )}

      {!inQuestionnaire && !done && !aborted && !lost && !replaced && !failed && (
        <Panel className="!p-2 sm:!p-4 flex flex-col h-[calc(100dvh-8.5rem)] sm:h-[70vh] min-h-[20rem]">
          <div role="log" aria-live="polite" aria-relevant="additions" aria-label="Chat"
            className="flex-1 overflow-y-auto space-y-3 px-1 overscroll-contain">
            {bubbles.map((m, i) => {
              const prev = bubbles[i - 1];
              const firstScenario = m.who === "scenario" && prev?.who !== "scenario";
              // bubbles of one message sit closer together, like a chat app
              const sameMessage = prev?.msg === m.msg;
              return (
                <div key={i} className={`space-y-1.5 ${sameMessage ? "!-mt-2" : ""}`}>
                  {firstScenario && <NewContactDivider />}
                  <Bubble who={m.who} text={m.text}
                    showHeader={m.who === "scenario" ? !firstScenario : m.who !== "participant" && prev?.who !== m.who} />
                </div>
              );
            })}
            {thinking && <Typing />}
            <div ref={endRef} />
          </div>
          <form
            className="mt-2 sm:mt-3 flex gap-2 pb-[env(safe-area-inset-bottom)]"
            onSubmit={(e) => {
              e.preventDefault();
              if (draft.trim() && !thinking && sendMessage(draft.trim())) setDraft("");
            }}
          >
            <Input value={draft} onChange={(e) => setDraft(e.target.value)} enterKeyHint="send" autoComplete="off" maxLength={2000}
              name="message" aria-label="Your reply"
              placeholder={offline ? "Reconnecting…" : thinking ? "Waiting for reply…" : "Type your reply…"} />
            <Button type="submit" disabled={thinking || offline || !draft.trim()}>Send</Button>
          </form>
        </Panel>
      )}

      {inQuestionnaire && !replaced && (
        <Panel className="!p-3 sm:!p-4">
          <div className="sticky top-14 z-[5] -mx-3 sm:-mx-4 -mt-3 sm:-mt-4 mb-3 px-3 sm:px-4 pt-3 pb-2 bg-panel border-b border-line rounded-t-xl">
            <div className="flex items-baseline justify-between">
              <span className="text-sm font-semibold text-slate-200">A quick personality questionnaire</span>
              <span className="text-xs font-mono text-slate-400">{answeredCount}/{items.length}</span>
            </div>
            <div className="h-1 bg-ink rounded mt-1 overflow-hidden">
              <div className="h-full bg-accent transition-[width] motion-reduce:transition-none" style={{ width: `${items.length ? (100 * answeredCount) / items.length : 0}%` }} />
            </div>
            <div className="flex justify-between text-[10px] text-slate-500 mt-1">
              <span>1 = very inaccurate</span><span>3 = neither</span><span>5 = very accurate</span>
            </div>
          </div>
          <div className="space-y-4">
            {items.map((it, n) => (
              <div key={it.id} className={`pb-3 border-b border-line/60 ${responses[it.id] ? "" : "border-l-2 border-l-amber-600/60 pl-2"}`}>
                <div className="text-sm mb-2"><span className="text-slate-500 mr-1">{n + 1}.</span>I {it.text}</div>
                <div className="grid grid-cols-5 gap-1.5">
                  {SCALE.map((lbl, idx) => {
                    const v = idx + 1;
                    const on = responses[it.id] === v;
                    return (
                      <button key={v} title={lbl} aria-label={lbl} aria-pressed={on} onClick={() => answer(it.id, v)}
                        className={`py-2.5 rounded-lg text-sm border transition ${on ? "bg-accent text-white border-accent" : "bg-ink border-line text-slate-300 active:bg-line"}`}>
                        {v}
                      </button>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
          <div className="sticky bottom-0 -mx-3 sm:-mx-4 -mb-3 sm:-mb-4 mt-3 px-3 sm:px-4 py-3 bg-panel border-t border-line rounded-b-xl">
            <Button className="w-full" onClick={() => sendQuestionnaire(responses)} disabled={offline || items.length === 0 || answeredCount < items.length}>
              {answeredCount < items.length ? `Answer all statements (${items.length - answeredCount} left)` : "Submit"}
            </Button>
          </div>
        </Panel>
      )}

      {done && (
        <Panel title="Thank you">
          <p className="text-sm text-slate-300">{state.debrief}</p>
          <div className="mt-4"><Button variant="ghost" onClick={leave}>Finish (ready for the next participant)</Button></div>
        </Panel>
      )}
    </div>
  );
}

function Typing() {
  const dot = "w-1.5 h-1.5 rounded-full bg-slate-400 animate-bounce motion-reduce:animate-none";
  return (
    <div className="flex justify-start pl-9">
      <div className="rounded-2xl px-3 py-2.5 text-sm bg-panel2 text-slate-400 flex gap-1 items-center">
        <span className="sr-only">typing…</span>
        <span aria-hidden="true" className={dot} />
        <span aria-hidden="true" className={`${dot} [animation-delay:150ms]`} />
        <span aria-hidden="true" className={`${dot} [animation-delay:300ms]`} />
      </div>
    </div>
  );
}

/** Marks the simulated contact's first message, the way a chat app introduces a new conversation. */
function NewContactDivider() {
  return (
    <div className="flex items-center gap-2 py-1">
      <span className="flex-1 h-px bg-line" />
      <span className="text-[10px] uppercase tracking-wider text-teal-300/80 whitespace-nowrap">
        new contact · Chris, IT Support
      </span>
      <span className="flex-1 h-px bg-line" />
    </div>
  );
}

// The simulated request must look like an ordinary message from another person. Anything that
// marks it as special (colour, "incoming", "test") would tell the participant it's the experiment.
const ACTOR = { name: "Chris", role: "IT Support", initial: "C" };

function Avatar({ letter, tone }: { letter: string; tone: string }) {
  return <div className={`w-7 h-7 rounded-full flex items-center justify-center text-xs font-semibold shrink-0 ${tone}`}>{letter}</div>;
}

function Bubble({ who, text, showHeader }: { who: string; text: string; showHeader?: boolean }) {
  const me = who === "participant";
  const actor = who === "scenario";
  const body = (
    <div className={`max-w-[85%] sm:max-w-[80%] rounded-2xl px-3 py-2 text-[15px] sm:text-sm leading-snug whitespace-pre-wrap break-words ${me ? "bg-accent text-white" : "bg-panel2 text-slate-100"}`}>
      {text}
    </div>
  );
  if (me) return <div className="flex justify-end">{body}</div>;
  return (
    <div>
      {showHeader && (
        <div className="flex items-center gap-2 mb-1 mt-1">
          <Avatar letter={actor ? ACTOR.initial : "A"} tone={actor ? "bg-teal-700 text-teal-100" : "bg-indigo-700 text-indigo-100"} />
          <span className="text-xs text-slate-300">{actor ? ACTOR.name : "Alex"}</span>
          {actor && <span className="text-[11px] text-slate-500">· {ACTOR.role}</span>}
        </div>
      )}
      <div className="flex justify-start pl-9">{body}</div>
    </div>
  );
}

/** Small "new message" notice, like a chat app shows when a different contact writes. */
function NewMessageToast({ show, onceKey }: { show: boolean; onceKey?: string }) {
  const [visible, setVisible] = useState(false);
  useEffect(() => {
    if (!show) return;
    if (onceKey) {
      if (sessionStorage.getItem(onceKey)) return; // already shown (reconnect replays history)
      sessionStorage.setItem(onceKey, "1");
    }
    setVisible(true);
    const t = setTimeout(() => setVisible(false), 4000);
    return () => clearTimeout(t);
  }, [show]);
  if (!visible) return null;
  return (
    <div role="status" aria-live="polite" className="fixed top-14 inset-x-0 z-20 flex justify-center px-3 pointer-events-none">
      <div className="flex items-center gap-2 rounded-xl bg-panel border border-line shadow-lg px-3 py-2 text-sm">
        <Avatar letter={ACTOR.initial} tone="bg-teal-700 text-teal-100" />
        <div><div className="text-slate-200">{ACTOR.name} · {ACTOR.role}</div><div className="text-xs text-slate-400">sent you a message</div></div>
      </div>
    </div>
  );
}
