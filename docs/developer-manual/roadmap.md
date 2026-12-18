---
title: Roadmap and checklist
description: Improvement phases, what is done, and what is left, with acceptance checks
order: 12
---

# Roadmap and checklist

Working list for the improvement phases started on 18 December 2026. Tick items as they land and
keep this page in step with the code. Read [Known issues](known-issues.md) and the rules in
`AGENTS.md` first: every phase keeps the study consented, fictional and harmless, and nothing here
may weaken consent, the debrief or the scenario safety filter.

Every phase ends the same way:

- [ ] `bash run.sh test`, `bash run.sh lint`, `uv run mypy src` (no new errors; 18 today),
  `(cd web && bun run build)` and `bash run.sh docs build` pass
- [ ] docs updated for the behaviour change
- [ ] twin or prompt changes re-tested live (see [Live test](#live-test))
- [ ] committed on its own

## Phase 1: digital twin that predicts the measured outcome

Done (commits `771856c`, `55d9e1a`):

- [x] twin replays the request plus follow-ups, up to `scenario_max_exchanges`, and votes on the
  final verdict; `first_reaction` records the first-reply majority
- [x] twin and real replies judged by the same `OUTCOME_DEFINITIONS`
- [x] persona retrieves the most relevant earlier answers and says who is asking
- [x] copies of the old chat retried once, then dropped; all-copied or all-identical samples give
  `source: degenerate`, never scored
- [x] persona as system message, exchange as chat turns; writing style as measurements, not quotes
- [x] `twin_temperature` 0.45; dashboard and report show every simulated exchange

Left:

- [ ] Route `twin` to a larger model (for example `windows/qwen3:8b`) and re-run the live test.
  On 18 December `gemma3:4b` still returned earlier answers word for word in some runs (caught
  and marked `degenerate`). Acceptance: 3 live runs in a row with no `degenerate` prediction.
- [ ] If copying persists on the larger model, present the relevant earlier answers as short
  third-person notes instead of verbatim quotes (`relevant_answers` in `engine/twin.py`), and
  re-test.
- [ ] Re-test against the regression session `sess_20261126_104454_562179` once its data is
  available locally (it is not in `outputs/` on this machine).
- [ ] Track twin accuracy over sessions: match rate by `source` and by `first_reaction` vs final,
  in the study report (`reports.py`).

## Phase 2: visible planner and meaning-based repeat check

Done (commit `12294ae`):

- [x] `planner` role (`engine/planner.py`) plans each reply: label for the question just answered,
  known facts, per-trait hypotheses, goal, question idea, reasoning
- [x] plan in Alex's prompt and in `agent_plan`; "Agent thinking" panel on the dashboard
- [x] `embed` role and `RepeatChecker`: words first, then embedding cosine
  (`semantic_repeat_threshold`), with fallback to words
- [x] install and check scripts handle the embedding model

Left:

- [ ] `ollama pull nomic-embed-text` on the node named in the `embed` route, then
  `bash run.sh check`.
- [ ] Route `planner` to a 4B+ model in `deploy.yaml` (`llama3.2:3b` lumped unrelated questions
  under one topic).
- [ ] Tune `semantic_repeat_threshold` from the `similarity` in `agent_rewrite` events: collect
  pairs from a few sessions and pick the value that separates rewordings from new questions.
- [ ] Look at the "Agent thinking" panel in a browser during a live session (it was only
  build-checked).
- [ ] Optional: run the planner concurrently with signal extraction to cut reply latency.

## Phase 3: consistency flags (researcher-only)

Text cannot show whether someone is lying, so these are **flags with evidence for the
researcher**, never verdicts, and never shown to the participant.

Done (`engine/consistency.py`; see [Consistency flags](session-engine.md#consistency-flags)):

- [x] Contradictions: a background `ContradictionChecker` (find, ground the quotes in the chat,
  verify with only the two quotes) instead of the planner, which found none when asked as one
  more prompt item. Shown on the dashboard and stored with the session.
- [x] Self-report vs behaviour: after the questionnaire, traits where the IPIP-50 and inferred
  scores differ by `consistency_trait_gap` or more, and self-described caution (chat words or
  questionnaire conscientiousness) followed by a SUCCESS outcome.
- [x] Unverified claims: a SUCCESS reply that says it is done with no number anywhere is flagged
  "claimed, not verified"; `claim_status` is in the report summary.
- [x] `consistency_flag` is in `RESEARCHER_ONLY_EVENTS`, with a test that the participant stream
  never receives it. Also fixed: `intervention` events kept their entry's type (`steer`), so the
  filter missed them and the participant received the researcher's note.
- [x] Stored in the config snapshot (`consistency_flags`, `consistency_checks`, `claim_status`),
  no new columns.

Left:

- [ ] Recall of the contradiction check: on 18 December `gemma3:4b` kept 3 of 6 real
  contradictions (missed "night owl, never up before 11" vs "up at 5am every day") and
  `llama3.2:3b` none. Re-run `ContradictionChecker` on the larger planner model once it is routed.
- [ ] Look at the flags panel in a browser during a live session (only build-checked).
- [ ] The caution word list (`CAUTION_PATTERNS`) is a first guess; review it against real
  transcripts.

## Phase 4: Weakness / Training Needs report

From `AGENTS.md`. Done (`engine/training.py`; see
[the report](session-engine.md#weakness--training-needs-report)):

- [x] After the real outcome (and again after the questionnaire), a report with personality
  summary, scenario result, twin prediction, `key_weaknesses` (`area`, `evidence`,
  `related_traits`, `training_suggestion`, plus `basis` and `priority`), `strengths`,
  `recommended_training_focus` and `caveats`.
- [x] No model call: every weakness and strength quotes session text, and a test checks each
  quote against the session. Observed behaviour ranks above trait-based hypotheses.
- [x] Twin-vs-real gap (more susceptible / more resistant / matched); no comparison and a caveat
  when the prediction is `degenerate`, `fallback` or `default`.
- [x] In the session report (Markdown and PDF) and on the dashboard (Twin & outcome tab).
- [x] Each scenario exchange stores its own judged outcome, so the first reaction is known.

Left:

- [ ] Review the training lines (`PRINCIPLE_TRAINING`, `TRAIT_RISKS` in `engine/training.py`)
  with a security-awareness source before using the report outside the study team.
- [ ] Check the report on real sessions, including the regression session
  `sess_20261126_104454_562179` once its data is available locally.
- [ ] Optional: an aggregate "training needs" table in the study report (weakness areas by count).

## Phase 5: participant chat that reads naturally

The participant consented to a chat study; the aim is that Alex reads like a person, not an
interview. Consent and debrief text stay as they are.

Done:

- [x] Alex does not end every message with a question: one reply in `share_reply_every` (3),
  after a rich answer, only reacts and shares (`reply_mode`, `SHARE_RULE`); a question the model
  adds anyway is trimmed (`drop_questions`). Tests in `test_natural_chat.py`; live on 18 December
  2 of 12 share replies needed trimming and read naturally after it.
- [x] Typing indicator with a length-based delay (`web/src/pacing.ts`); raw tokens are no longer
  shown to (or sent to) the participant.
- [x] Long replies shown as 2–3 bubbles; the simulated request is never split.
- [x] Accessibility and mobile pass with the `web-design-guidelines` skill: labels on inputs,
  live regions for the chat, toast and errors, focus rings, reduced motion, safe-area padding,
  `aria-pressed` on questionnaire buttons, `touch-action`. The participant view is titled
  "Chat study" instead of "Attack Agent · susceptibility study", which told participants what
  was being measured.
- [x] Scenario lead-in: in agent mode Alex sends a warm-up turn (`scenario_lead_in_turns`, default
  1) before the ask so it does not come out of nowhere. The warm-up makes no request and is never
  judged; the twin still predicts on the ask alone (see
  [Lead-in](scenario-and-twin.md#lead-in)). Live on 18 December, `gemma3:4b` bridged to a team
  context cleanly; 8/8 warm-ups passed the quality gate.

Left:

- [ ] Look at the pacing, bubbles and the scenario warm-up on a real phone during a live session
  (only build- and unit-tested).
- [ ] Decide whether the twin should see the warm-up: currently it predicts on the ask alone, so a
  warm-up that increases real compliance widens the twin-vs-real gap.
- [x] Opt-in real study link (`landing_url_base`): the ask can point at a researcher-hosted
  `<base>/v/<token>` page whose visit is checked and recorded (time, IP, user-agent), turning the
  self-reported "opened the page" into a verified signal. Off by default (fully simulated). Feeds
  the report and a `refused_but_opened` flag; consent/debrief update from a server flag; twin still
  predicts on the ask. See [Real link](scenario-and-twin.md#real-link-opt-in). Needs ethics approval.
- [ ] Rate-limit and/or expire `/v/<token>`; decide whether to drop IP/user-agent to reduce the
  personal data held.
- [ ] Tune `share_reply_every` against profiling speed: share replies collect less evidence, so
  check that the stop rule is still reached within the time limit.

## Phase 6: researcher login

Done (see [Researcher login](auth.md)):

- [x] Researcher accounts with hashed passwords (`scrypt`, stdlib, swappable for argon2 later) in
  new `researchers` / `auth_sessions` tables — no new columns. Admin and researcher roles.
- [x] Login page (username/password), httpOnly cookie sessions, sign out; the dashboard and every
  researcher endpoint require it. The feeds authenticate from the cookie.
- [x] Admin token no longer accepted as a URL query parameter (header only, for scripts); the
  `GET /sessions/{id}` disclosure is closed. Role-gated routing, BYOK, deletes and account admin.

Left:

- [ ] **Participant** per-session secret so `/sessions/{id}/stream`, `/abort` and `/questionnaire`
  are not open to anyone with the session ID (the remaining token-free endpoints).
- [ ] Rate-limit login and join codes; a password-reset / account-management screen in the UI.
- [ ] A researcher signed in on the same browser as a participant view carries the cookie into the
  participant stream (sees profile events); separate browsers avoid it, but worth hardening.
- [ ] Swap `scrypt` for `argon2-cffi` once the dependency can be added.

## Live test

The local machine has Ollama with `llama3.2:3b` and `gemma3:4b`. To check twin or prompt changes
on real models without the multi-laptop setup, build a `Router` with a local Ollama node, give
`AgentState` a short synthetic conversation and its `memory`, then call
`ScenarioSimulator.generate_scenario_message` and `DigitalTwin.predict` with a follow-up callback.
Look for: the request contains the page and the sticker ask and no study words; no `copied`
samples; different replies across samples; and a verdict that fits the profile.
