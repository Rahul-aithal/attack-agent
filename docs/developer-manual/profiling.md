---
title: Conversation and profiling
description: Conversation, signal extraction, trait maths and stop rule
order: 4
---

# Conversation and profiling

## Conversation (`engine/conversation.py`)

"Alex" is a friendly newcomer. Most replies react to something specific and ask one open,
situational question; some only react and share (see [Share replies](#share-replies)). The prompt
bans mentioning the study and asking about sensitive or identifying topics. These bans are prompt
instructions, not an enforced filter.

| Behaviour | Rule |
|---|---|
| Topic planning | none after the first reply; then stay on a trait for up to 2 replies while its confidence is below 0.55, else move to the least-covered trait |
| Planner | before each reply the `planner` role labels the question just answered, notes known facts and per-trait hypotheses, and proposes a goal and a fresh question with its reasoning; see below |
| Angles | `TRAIT_ANGLES`: example angles per trait, each suggested once |
| Share replies | one reply in `share_reply_every` (3) reacts and shares instead of asking; see below |
| Length | 1–3 sentences; under 30 words on phones |
| History | last 10 messages, up to 20 memory entries, and the covered topics |
| Repeat guard | shared-word similarity ≥ 0.5, or embedding cosine ≥ `semantic_repeat_threshold` (0.8), triggers one regeneration |
| Emojis | removed unless the participant uses them |
| Total failure | rotating stock replies |

### Planner (`engine/planner.py`)

The plan is the agent's visible reasoning. It goes into Alex's prompt ("your plan for this reply",
"topics already covered, never ask again in any wording") and to researchers as `agent_plan`;
it is stored in `AgentState.plans` and the session snapshot. Each turn the planner labels only
the **newest** question (`last_topic`, reusing an earlier label for the same subject), which is
added to `AgentState.covered_topics` and the memory entry's `subject`. Asked to relabel the whole
history, 3–4B models invented topics and dropped others. If the planner fails, `planned_by` is
`unavailable` and the reply is written as before.

### Share replies

People chatting do not end every message with a question, so `reply_mode` (`conversation.py`)
picks `share` for one reply in `share_reply_every`: Alex reacts and shares something ordinary of
their own (`SHARE_RULE`) and the planner's question idea is left out of the prompt. The choice
is made by rule, not by the model, and only when it costs little evidence:

- not before reply 3, and never after an answer under 12 words (a short answer gets an easy
  question instead);
- only after `share_reply_every - 1` asking replies in a row, so never two shares close together;
- never when a researcher note steers the reply. `share_reply_every` 0 or 1 turns it off.

Small models add a question anyway (2 of 12 share replies on `gemma3:4b` and `llama3.2:3b` in live
tests on 18 December 2026), so `drop_questions` removes question sentences from a share reply,
before the repeat guard, unless fewer than 4 words would be left. `agent_plan` records
`reply_mode` and, when a question was removed, `question_trimmed`. The participant's next answer
after a share reply pairs with no question, so it adds nothing to the memory.

### Repeat guard

`RepeatChecker` (`conversation.py`) compares each question in a draft with every earlier question,
first by shared words and then by meaning using the `embed` role, with embeddings cached per
question. Shared words miss rewordings such as "what's your favourite song?" and "what music do you
like?"; embeddings catch them. If embedding fails once, the checker switches to words for the rest
of the session.

## Signal extraction (`engine/signal_extractor.py`)

The `extractor` role returns, per message:

```json
{"signals": [{"trait": "conscientiousness", "signal": "plans ahead", "direction": "high",
              "evidence_strength": 0.7, "interpretation": "mentions planning"}],
 "tone": "friendly", "engagement": 0.6, "resistance": []}
```

Signals weaker than `min_evidence_strength` (0.4) are dropped. If no usable JSON comes back, or
`extractor_mode=keyword`, a keyword heuristic is used: a trait and direction need at least 2 keyword
hits, with strength `min(0.7, 0.45 + 0.1 × hits)`. Matching is by substring, so short keywords such
as `no` and `we` also match inside other words.

## Profiler (`engine/profiler.py`)

Each trait has a score from 0 to 1 (`score_1_5 = score × 4 + 1`).

**Beta (default).** With weight `w = beta_evidence_weight (1.5) × strength`:

```text
high evidence: alpha += w        low evidence: beta += w
score      = alpha / (alpha + beta)          # starts at 1 / (1 + 1) = 0.5
mass       = total weight, H and L = high and low weight
count      = 1 − exp(−v1_confidence_rate × mass)
agreement  = 1 − (1 − |H − L| / mass) × beta_contradiction_penalty × 2   (clamped to 0..1)
confidence = min(max_confidence, count × agreement)
```

So contradicting evidence lowers confidence.

**v1 (ablation).** `score` moves towards 1 or 0 by `strength × v1_step` of the remaining distance;
`confidence = 1 − exp(−v1_confidence_rate × evidence_count)`.

**Stability.** For each trait with evidence, `max(0, 1 − std(last 4 scores) × 5)`, or 0.5 with
fewer than two scores; profile stability is the average.

## Stop rule (`engine/validator.py`)

```text
complete = (turns ≥ min_turns AND traits_above ≥ min_traits_above_threshold
            AND avg_confidence ≥ avg_confidence_threshold
            AND stability ≥ stability_threshold)
           OR turns ≥ max_turns
```

`stopping_rule=false` runs to `max_turns`. The dashboard's "expected replies left" is a planning
estimate from recent confidence gain.

### Time limit (`session_engine.py`)

Independently of the rule above, `chat_time_limit_minutes` (default 15, `0` = off) ends the chat.
The engine keeps a clock that runs from the opening message to the end of profiling while the
engine is live, saved in `AgentState.chat_seconds` so it survives checkpoints. It waits for each
reply with `asyncio.wait_for` and the time left, so a silent participant cannot hold the session;
a turn that finishes after the deadline gets no follow-up question. Why the chat ended is stored in
`AgentState.profiling_end`: `stop_rule`, `max_turns`, `time_limit` or `researcher`. The evaluation
runner sets the limit to 0, because synthetic participants make wall-clock time meaningless.

## Questionnaire

`data/ipip50.py` holds the 50 public-domain IPIP items, 10 per trait, some reverse-keyed
(`6 − raw`). A trait score is the mean of answered items. The API does not expose the keying. Note
that `neuroticism` is keyed so that higher means more neurotic.
