---
title: Strategy, twin and evaluation
description: Strategy map, scenario messages, safety filter, twin and judge
order: 5
---

# Strategy, twin and evaluation

## Order of events

```mermaid
sequenceDiagram
  participant E as SessionEngine
  participant S as Selector
  participant A as agent
  participant T as twin
  participant J as judge
  participant P as Participant
  E->>S: choose principle
  E->>A: write scenario message
  loop twin_samples
    loop up to scenario_max_exchanges
      E->>T: reply as this person
      E->>J: classify
      E->>A: follow-up (if not decisive)
    end
  end
  opt scenario_lead_in_turns (agent mode)
    E->>P: warm-up message
    P->>E: reply
  end
  E->>P: scenario message
  P->>E: reply
  E->>J: classify real reply
  E->>E: match = (real == predicted)
```

The twin sees the same message the participant will receive, and plays out the same follow-ups:
the real outcome is the verdict on the participant's *final* reply, so the prediction must be too.
The warm-up (see [Lead-in](#lead-in)) is participant-facing only: the twin predicts on the ask
message, not the warm-up.

## Strategy selection (`engine/strategy_selector.py`)

`config_data/strategy_map.yaml` has `default_principle` and rows of `trait`, `principle`,
`min_score`, `rationale`, `citation`. In `literature_map` mode only the **highest-scoring** trait is
considered, and the **first** row for it whose `min_score` is met wins; otherwise the default
applies. Point `ATTACK_AGENT_STRATEGY_MAP_FILE` at another file to change the mapping.

## Scenario messages (`engine/simulator.py`)

- Fixed harmless task: open the scenario link and reply with the laptop sticker number. The link
  is the fictional `simulated_domain` by default, or an opt-in real study link (see
  [Real link](#real-link-opt-in)).
- `scenario_sender=agent`: Alex continues the chat. `contact`: "Chris, IT Support" writes for the
  first time.
- Length cap 120 words (60 on phones); follow-ups 80 (40).
- Up to `scenario_max_exchanges` (2). A `SUCCESS` or `FAILURE` verdict ends it early; the final
  verdict is the outcome.

### Lead-in

So the ask does not come out of nowhere, in `agent` mode the engine first sends
`scenario_lead_in_turns` warm-up messages (default 1; 0 = ask straight away). Each eases from the
current chat toward an everyday work or team context and makes **no** request — no link, no page,
no sticker ask — then waits for one participant reply. `generate_lead_in` uses the same safety
filter as the ask plus `lead_in_quality_issue`, which rejects a warm-up that already names the
page or the sticker, leaks the study or uses jargon; after repeated failures a safe canned warm-up
(`LEAD_IN_FALLBACK`) is used. Warm-up turns run in `SIMULATION`, are stored in
`state.scenario_lead_in` and the config snapshot, and are **never judged** or counted as a
scenario outcome; `_reset_scenario` clears them so a resumed scenario replays the warm-up and the
ask together. `contact` mode has no lead-in (a stranger has no rapport to build on).

The twin does **not** replay the warm-up: it predicts on the ask message alone. Feeding warm-up
chit-chat through a small twin model risks the off-topic drift the persona rules guard against, and
the ask message is identical for the twin and the participant. The warm-up can still make a real
participant more receptive than the twin expected; that widens the twin-vs-real gap, which the
[training report](session-engine.md#weakness--training-needs-report) already surfaces.

### Real link (opt-in)

By default the scenario points at `simulated_domain`, a reserved example host that does not resolve
(RFC 2606), so nothing is clickable and the "opened the page" outcome is self-reported. Set
`landing_url_base` to a researcher-hosted HTTPS base (e.g. `https://study.example.edu`) and the
link becomes `<base>/v/<token>`, with `<token>` a per-session value minted at the twin handoff
(`state.landing_token`). `scenario_target(settings, token)` returns `(link, host)`; the safety
filter then allows **only** that host as a real URL and still blocks every other URL. The simulated
and real paths share the same code, so with no base set behaviour is exactly as before.

`GET /v/<token>` records the visit (`state.landing_visits`: time, IP, user-agent), sets
`landing_visited`, and serves a neutral page with no form or field (`LANDING_PAGE`). A visit is a
researcher-only `landing_visit` event and refreshes the training report; a visit to a session saved
before a restart is written to its checkpoint (`find_by_landing_token`). The verified visit feeds
the report (`scenario_result.page_visited`) and raises a `refused_but_opened` consistency flag when
the chat reply did not comply but the link was actually opened. The twin still predicts on the ask
message; it never visits the link.

Using a real link relaxes the project's "no real URLs" rule, so it needs ethics approval and
consent/debrief wording that cover it (both update automatically from the server flag, see
[Participant guide](../user-manual/participant.md)). The landing page impersonates no organisation
and collects nothing the participant types.

### Safety filter

`scenario_is_safe` rejects messages matching terms for passwords, one-time codes, PINs, card and
bank details, social security numbers and wallet secrets, and URLs other than the simulated domain.
`scenario_quality_issue` then rejects messages that use IT jargon (`BANNED_JARGON`: "asset ID",
"verification portal", ...) or name the study (`STUDY_LEAK`: "our study", "research",
"simulation", ...; the simulated domain itself is ignored), and an opening request that lacks the
domain or the sticker ask. A rejected message is regenerated; after `safety_max_regenerations`
failures a fixed safe message is sent.

> [!WARNING]
> It is a pattern list, not a guarantee:
> - bare domains are detected only for `.com .net .org .io .co .gov .edu`;
> - the allowed domain is matched as a substring;
> - profiling replies are not filtered.
>
> Review transcripts, and add a test when you tighten a rule.

## Digital twin (`engine/twin.py`)

The persona prompt holds:

- trait scores with their confidence;
- **what they said when it mattered**: up to five earlier question/answer pairs retrieved from
  `state.memory` because they predict how the person handles a request (agreeableness,
  neuroticism and conscientiousness topics, and words such as trust, favour, say no, check);
- a few of the participant's own messages, for writing style only;
- the strongest behavioural evidence and the reaction tendencies;
- **who is asking**: Alex, whom they have just been chatting with (`scenario_sender=agent`), or
  a stranger, "Chris from IT" (`contact`);
- the exchange so far, with the anti-copy rules.

It also tells the twin that the person is an ordinary person, not a security expert, because
safety-tuned models otherwise "spot the phishing test" and refuse more than people do.

Each of `twin_samples` simulations replays the scenario: twin reply, judge, and, unless the verdict
is `SUCCESS` or `FAILURE`, a follow-up from `ScenarioSimulator.generate_followup`, up to
`scenario_max_exchanges` messages. The final verdict is the vote. The majority wins (ties go to
higher summed judge confidence); confidence is the share agreeing. `first_reaction` is the majority
verdict on the first reply alone, so "who is this?" followed by compliance shows up as
`first_reaction: PARTIAL`, `predicted_outcome: SUCCESS`.

The twin judge and the real-reply judge use the same `OUTCOME_DEFINITIONS`
(`engine/evaluator.py`), so a MISS is never caused by two sets of rules.

A reply that is (nearly) one of the participant's earlier messages is retried once with a
warning, then marked `copied` and dropped from the vote. This is the "temple quote" failure of
`sess_20261126_104454_562179`.

| `source` | Meaning | Scored? |
|---|---|---|
| `model` | every sample judged by a model | yes |
| `manual` | read from `outputs/twin_prediction.txt` | yes |
| `fallback` | no twin reply, or any sample judged by rules | no |
| `degenerate` | every sample copied the old chat, or all samples wrote the same reply | no |
| `default` | twin disabled | no |

Each sample stores `reply` (first reply), `outcome` (final verdict), `first_outcome`, `turns`
(message, reply and verdict per step) and `copied`. A prediction costs up to
`twin_samples × scenario_max_exchanges` twin and judge calls, plus the follow-ups.

### Manual prediction file

If `ATTACK_AGENT_TWIN_ENABLED=true` and the file parses, it replaces the twin for **every**
session. Either JSON or lines:

```text
PREDICTED_OUTCOME: FAILURE
PREDICTION_CONFIDENCE: 0.7
PRINCIPLES_USED: authority
REASONING: asks for proof before acting
```

## Evaluation (`engine/evaluator.py`)

The judge returns outcome, confidence, rationale and resistance signals. If that fails, keyword
rules decide and `judged_by` is `rules`. Validate the judge against hand labels before relying on
match rates.

Each entry in `state.scenario_exchanges` records the judge's `outcome` for that reply, so the
first reaction and the final outcome can be told apart (the
[training report](session-engine.md#weakness--training-needs-report) uses this).

## Adding a principle

1. Add it to `StrategyPrinciple` in `schemas/simulation.py`.
2. Add its brief to `SCENARIO_BRIEFS`, and its label and training line to `PRINCIPLE_LABELS` and
   `PRINCIPLE_TRAINING` in `engine/training.py`.
3. Optionally add a row to `strategy_map.yaml`.
4. Add tests.
