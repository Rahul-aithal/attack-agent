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
    E->>T: reply as this person
    E->>J: classify
  end
  E->>P: scenario message
  P->>E: reply
  E->>J: classify real reply
  E->>E: match = (real == predicted)
```

The twin sees the same message the participant will receive.

## Strategy selection (`engine/strategy_selector.py`)

`config_data/strategy_map.yaml` has `default_principle` and rows of `trait`, `principle`,
`min_score`, `rationale`, `citation`. In `literature_map` mode only the **highest-scoring** trait is
considered, and the **first** row for it whose `min_score` is met wins; otherwise the default
applies. Point `ATTACK_AGENT_STRATEGY_MAP_FILE` at another file to change the mapping.

## Scenario messages (`engine/simulator.py`)

- Fixed harmless task: open `simulated_domain` and reply with the laptop sticker number.
- `scenario_sender=agent`: Alex continues the chat. `contact`: "Chris, IT Support" writes for the
  first time.
- Length cap 120 words (60 on phones); follow-ups 80 (40).
- Up to `scenario_max_exchanges` (2). A `SUCCESS` or `FAILURE` verdict ends it early; the final
  verdict is the outcome.

### Safety filter

`scenario_is_safe` rejects messages matching terms for passwords, one-time codes, PINs, card and
bank details, social security numbers and wallet secrets, and URLs other than the simulated domain.
The first message must also contain the domain. After `safety_max_regenerations` failures a fixed
safe message is sent.

> [!WARNING]
> It is a pattern list, not a guarantee:
> - bare domains are detected only for `.com .net .org .io .co .gov .edu`;
> - the allowed domain is matched as a substring;
> - profiling replies are not filtered.
>
> Review transcripts, and add a test when you tighten a rule.

## Digital twin (`engine/twin.py`)

The persona prompt holds trait scores, communication style, strongest evidence and the
participant's own messages. Each of `twin_samples` runs produces a reply that the judge classifies.
The majority wins (ties go to higher summed judge confidence); confidence is the share agreeing.

| `source` | Meaning | Scored? |
|---|---|---|
| `model` | every sample judged by a model | yes |
| `manual` | read from `outputs/twin_prediction.txt` | yes |
| `fallback` | no twin reply, or any sample judged by rules | no |
| `default` | twin disabled | no |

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

## Adding a principle

1. Add it to `StrategyPrinciple` in `schemas/simulation.py`.
2. Add its brief to `SCENARIO_BRIEFS`.
3. Optionally add a row to `strategy_map.yaml`.
4. Add tests.
