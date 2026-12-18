import { useEffect, useMemo, useRef, useState } from "react";
import type { ChatMsg } from "./useSession";

/**
 * Participant chat pacing: Alex "types" before each message (a delay based on its length) and a
 * long reply arrives as 2-3 bubbles, like a person texting. The simulated request is never split,
 * so every participant sees the same stimulus. Presentation only: nothing here changes what the
 * server records.
 */

export interface PacedBubble { who: ChatMsg["who"]; text: string; scn?: boolean; msg: number }

const BUBBLE_CHARS = 110; // roughly one phone-screen line pair per bubble
const MAX_BUBBLES = 3;
// History replayed after a (re)connect arrives in a burst: show it at once, never "type" it again.
const REPLAY_WINDOW_MS = 800;

/** Split a message into up to `max` bubbles at sentence ends (never inside "example.com"). */
export function splitBubbles(text: string, max = MAX_BUBBLES): string[] {
  const clean = text.trim();
  if (clean.length <= BUBBLE_CHARS) return [clean];
  const raw = clean.split(/(?<=[.!?…]["'”’)]?)\s+(?=\S)|\n+/).map((s) => s.trim()).filter(Boolean);
  // a fragment of one or two words ("e.g.", "Ha!") stays with the sentence after it
  const parts: string[] = [];
  for (const piece of raw) {
    const prev = parts[parts.length - 1];
    if (prev !== undefined && prev.split(/\s+/).length <= 2) parts[parts.length - 1] = `${prev} ${piece}`;
    else parts.push(piece);
  }
  const n = Math.min(max, parts.length, Math.ceil(clean.length / BUBBLE_CHARS));
  if (n <= 1) return [clean];
  const target = clean.length / n;
  const out: string[] = [];
  let cur = "";
  parts.forEach((p, i) => {
    cur = cur ? `${cur} ${p}` : p;
    if (out.length < n - 1 && cur.length >= target * 0.8 && i < parts.length - 1) {
      out.push(cur);
      cur = "";
    }
  });
  if (cur) out.push(cur);
  return out;
}

/** How long Alex "types" a bubble, minus what the participant already waited for the model. */
export function typingDelay(text: string, waitedMs = 0): number {
  const typing = Math.min(2400, Math.max(600, text.length * 20));
  return Math.max(250, typing - waitedMs);
}

export function toBubbles(chat: ChatMsg[]): PacedBubble[] {
  return chat.flatMap((m, msg) =>
    m.who === "agent" && !m.scn
      ? splitBubbles(m.text).map((text) => ({ who: m.who, text, msg }))
      : [{ who: m.who, text: m.text, scn: m.scn, msg }],
  );
}

/** The bubbles to show now, and whether Alex (or the contact) is still "typing" the next one. */
export function usePacedChat(chat: ChatMsg[]): { bubbles: PacedBubble[]; typing: boolean } {
  const all = useMemo(() => toBubbles(chat), [chat]);
  const [shown, setShown] = useState(0);
  const resetAt = useRef(Date.now());
  const lastReveal = useRef(Date.now());

  useEffect(() => {
    if (all.length < shown || all.length === 0) {
      resetAt.current = Date.now(); // reconnect: the history is about to be replayed
      setShown(all.length);
      return;
    }
    if (shown >= all.length) return;
    const now = Date.now();
    if (now - resetAt.current < REPLAY_WINDOW_MS) {
      lastReveal.current = now;
      setShown(all.length);
      return;
    }
    const next = all[shown];
    if (next.who === "participant") {
      lastReveal.current = now;
      setShown(shown + 1);
      return;
    }
    const timer = setTimeout(() => {
      lastReveal.current = Date.now();
      setShown((s) => s + 1);
    }, typingDelay(next.text, now - lastReveal.current));
    return () => clearTimeout(timer);
  }, [all, shown]);

  return { bubbles: all.slice(0, shown), typing: shown < all.length };
}
