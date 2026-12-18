---
title: Researcher guide
description: Creating, watching and steering sessions
order: 2
---

# Researcher guide

## Sign in

Open `http://<server>:8000/?view=researcher` and **sign in** with your researcher username and
password. The first admin account comes from `ATTACK_AGENT_ADMIN_USERNAME` /
`ATTACK_AGENT_ADMIN_PASSWORD` in `.env`; an admin adds more accounts from the API
(`POST /auth/users`). Your login is a cookie that lasts `ATTACK_AGENT_AUTH_TTL_HOURS`; **sign out**
clears it. Admin accounts also manage routing and BYOK; researcher accounts do not. Behind HTTPS,
set `ATTACK_AGENT_AUTH_COOKIE_SECURE=true`.

For scripts, the legacy `ATTACK_AGENT_ADMIN_TOKEN` still works as the `X-Admin-Token` header; the
dashboard also offers *use an admin token instead* as a fallback. See
[Researcher login](../developer-manual/auth.md).

## Pre-session checklist

Before each session, check that:

- **Node status** shows every node `up`, with no `model missing`.
- each laptop appears under **Machines** (optional, see [monitoring](multi-machine.md#monitoring)).
- there is no leftover `outputs/twin_prediction.txt` (it overrides the twin in *every* session).
- `.env` has the intended turn limits, selection mode and scenario sender.
- ethics approval and the consent procedure are in place.

## Home screen

The header holds **+ New session** (creates a session and shows its join code and link) and
**Study report** (view, Markdown or PDF summary of all saved sessions). Below it are three tabs:

| Tab | Shows |
|---|---|
| **Sessions** | **Live now** (sessions in server memory: phase, replies, progress to the twin, time left, questionnaire count, online state) and **Previous sessions** (everything, including after restarts; filter by all / resumable / complete) |
| **Machines & models** | health of each model node and any missing models, model calls and per-model totals, live laptop load |
| **Routing & experiments** | routing and BYOK nodes, experiments |

> [!WARNING]
> **+ New session** uses the public session endpoint. If `ATTACK_AGENT_PUBLIC_SESSIONS=false`, it
> fails for researchers too.

## Running a session

1. Click **+ New session** and give the participant the code or the link.
2. Wait for **participant online**. The session starts when the participant connects; watching it
   from the dashboard does not start it.
3. Watch the session screen. The top stays visible whatever tab is open:

| Area | Shows |
|---|---|
| Stepper and activity bar | current phase and which model role is working |
| Progress to the twin | each stop condition, an *estimate* of replies and time left, and a live countdown of the chat time limit |
| Counts | participant replies, agent messages, questionnaire answers |

The rest is in tabs:

| Tab | Shows |
|---|---|
| **Conversation** | transcript (`A` agent, `P` participant, `SCN` scenario), question and answer memory, agent thinking, consistency flags, topic coverage and steering, live Big Five radar |
| **Personality** | Big Five radar (self-report overlaid after the questionnaire), how the scores settled reply by reply, evidence |
| **Twin & outcome** | prediction, agreement, every simulated reply, then MATCH or MISS; weakness / training needs; consistency flags; decision trace |
| **Models & machines** | this session's model calls, node status, laptop load |

## Weakness / training needs

Once the participant has answered the simulated request, the **Twin & outcome** tab shows the
training report: a personality summary, what happened in the scenario, how that compares with the
twin's prediction, key weaknesses, strengths and up to three recommended training points. It is
updated after the questionnaire.

Every weakness quotes the session. **Observed** weaknesses come from what the participant did in
the scenario and rank first. **Trait hypothesis** items come from confident trait scores and the
persuasion literature; they are unverified, and they drop to low priority when the participant
refused. If the twin's prediction was not a real one (for example `degenerate`), the report says
so instead of comparing.

## Consistency flags

The **Consistency flags** panel lists points worth a second look, each with its evidence: an
answer that conflicts with an earlier one (both quotes), a trait where the questionnaire and the
chat disagree, someone who described themselves as careful and then did the simulated task, and
a reply that says "done" without giving the sticker number (*claimed, not verified*). The header
shows **flags ×n** when there are any.

> [!IMPORTANT]
> These are flags, not verdicts. Text cannot show whether someone is lying, and people change
> their minds or describe different situations. Read the quotes before drawing any conclusion.
> The participant never sees them.

## When does profiling end?

The chat ends at the first of these:

1. **The profile is confident enough.** All four conditions hold:

   | Condition | Default |
   |---|---|
   | Replies | at least 8 |
   | Traits with confidence ≥ 0.5 | at least 4 of 5 |
   | Average confidence | at least 0.55 |
   | Profile stability | at least 0.75 |

2. **The reply limit** is reached: 30 replies.
3. **The time limit** runs out: 15 minutes (`ATTACK_AGENT_CHAT_TIME_LIMIT_MINUTES`, `0` for none).
4. **You end it** with **End chat → twin**.

The time limit is a hard stop. The clock starts with Alex's opening message and counts only while
the server is running, so a restart does not use up time (a participant who is away still does).
When it runs out, the chat ends even if the participant is in the middle of typing, and the session
moves straight on to the twin and the simulated request. A chat cut short by the clock can end
before the minimum of 8 replies, with a weaker profile; the session report shows why each chat
ended and how long it took. The dashboard shows the time left, turning amber in the last two
minutes.

## Steering (optional)

Available only during the profiling chat.

- **ask next** aims the next reply at one trait.
- **One-off instruction** adds guidance to the next reply only (up to 300 characters).
- **End chat → twin** finishes profiling immediately.

> [!IMPORTANT]
> Every intervention is stored with the session and marks it as *steered*. The study report leaves
> steered sessions out of its headline figures. Do not steer sessions you intend to count.

## Reading the prediction

- **Agreement** is the share of twin simulations (3 by default) that produced the winning outcome.
- A red **not a real prediction** badge means the twin or judge was unavailable. The session gets
  no MATCH/MISS score.
- **Outcome judged by keyword rules** means the judge model failed for the real reply. Check that
  outcome by hand.

## Previous sessions and resuming

| Status | Meaning |
|---|---|
| `live` | running now |
| `complete` | finished |
| `aborted` | participant left (`quit`) or timed out (`timeout`) |
| `interrupted` | the server stopped while it was running |

**Open** shows a session. **Resume** makes an aborted or interrupted one live again; the
participant rejoins with the same code. A participant who only timed out can rejoin without your
help. The **report** buttons appear once a session has been saved to the database, which happens when it
completes or aborts.

## Routing and BYOK from the dashboard

On the home screen, under **Routing & experiments → Routing & BYOK**:

1. **Add node**: name, kind, optional URL and API key. The key stays in server memory.
2. **Apply routing**: pick a role and list `node/model` routes in priority order.

Adding a node does **not** route anything to it; do step 2 as well. Changes are lost on restart.
Check spelling: routes naming an unknown node are silently dropped, which can leave a role with no
route at all.

## Experiments

An experiment is a named tag held in memory. The dashboard can create one, but sessions created
from the dashboard are **not** attached to it. To tag a live session, create it through the API with
`experiment_id` (see [`POST /sessions`](../api/rest.md#post-sessions)).
