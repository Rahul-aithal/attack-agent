---
title: Experiments and analysis
description: Synthetic personas, analysis scripts and selection modes
sidebar:
  order: 5
---

## Synthetic participants

The evaluation runner plays full sessions against personas whose Big Five scores are known, using
the `sim_participant` role. Model nodes must be running.

```bash
uv run attack-agent-eval --repeats 3 --experiment accuracy
uv run attack-agent-eval --persona p_skeptic --selection-mode fixed:authority
uv run attack-agent-eval --profiler v1 --experiment ablation_v1
uv run attack-agent-eval --extractor keyword --experiment ablation_keyword
uv run attack-agent-eval --no-stopping-rule --experiment ablation_stop
```

All flags are listed under [Command line](../api/cli.md#attack-agent-eval).

| ID | Persona | Character |
|---|---|---|
| `p_organizer` | Priya the organiser | methodical, calm |
| `p_social` | Sam the socialite | outgoing, spontaneous |
| `p_skeptic` | Riya the skeptic | distrustful, blunt |
| `p_anxious` | Arjun the anxious | worried, pressure-sensitive |
| `p_explorer` | Mia the explorer | curious, imaginative |
| `p_agreeable` | Leo the agreeable | warm, accommodating |
| `p_reserved` | Noor the reserved | quiet, solitary |
| `p_balanced` | Dev the balanced | midpoint control |

## Analysis scripts

Run from the repository root. They read the configured database.

| Command | Question | Output |
|---|---|---|
| `uv run python -m analysis.accuracy` | Pearson r and MAE per trait | `outputs/analysis/accuracy.csv` |
| `uv run python -m analysis.calibration` | does higher confidence mean lower error? | `outputs/analysis/calibration.csv` |
| `uv run python -m analysis.twin_match` | match rate and confusion matrix | `outputs/analysis/twin_confusion.csv` |
| `uv run python -m analysis.ablations --key profiler_version` | compare configurations | printed table |

`--key` accepts any stored configuration key, such as `extractor_mode`, `stopping_rule` or
`selection_mode`.

Ground truth is the persona's known traits for synthetic runs, otherwise the questionnaire. Scores
here are on the **0–1** scale; reports use **1–5**.

> [!NOTE]
> The analysis scripts include **all** sessions: synthetic and real, steered and aborted. Use a
> separate database per study (`ATTACK_AGENT_DATABASE_URL`) when you need them apart.

## Selection modes

| Mode | Behaviour |
|---|---|
| `literature_map` | picks a principle from the highest-scoring trait (default) |
| `random` | uniform random principle, as a control |
| `fixed:<principle>` | always one principle |
| `twin_driven` | takes the twin's recommended principle |

Principles: `reciprocity`, `commitment_consistency`, `social_proof`, `liking`, `authority`,
`scarcity`.

> [!WARNING]
> With model-generated predictions, `twin_driven` currently selects the same principle as
> `literature_map`. It differs only when a manual prediction file names another one. Do not report
> the two as separate conditions. See [Known issues](../developer-manual/known-issues.md).

The trait-to-principle citations in `strategy_map.yaml` are **hypotheses**. Verify every reference
before citing it in the write-up.
