---
title: User manual
description: Roles, session phases and outcomes
order: 0
sidebarLabel: Overview
---

# User manual

There are two kinds of user.

| Role | What they do | Opens |
|---|---|---|
| **Participant** | consents, chats, replies to the simulated request, answers the questionnaire | `/?view=participant` |
| **Researcher** | creates sessions, watches them live, optionally steers, downloads reports | `/?view=researcher` (needs the admin token) |

1. [Participant guide](participant.md)
2. [Researcher guide](researcher.md)
3. [Multi-machine deployment](multi-machine.md)
4. [Reports, data and privacy](reports-and-data.md)
5. [Experiments and analysis](experiments.md)
6. [Troubleshooting](troubleshooting.md)

## Session phases

| Phase | What happens | Dashboard step |
|---|---|---|
| `consent` | consent recorded | Chat |
| `profiling` | casual chat with "Alex"; traits estimated after every reply | Chat |
| `twin_handoff` | a principle is chosen and the digital twin predicts the outcome | Twin |
| `simulation` | the simulated request is sent; up to 2 exchanges | Scenario |
| `evaluation` | the real reply is judged and compared with the prediction | Judge |
| `questionnaire` | IPIP-50 self-report | Questionnaire |
| `debrief`, `complete` | participant is told what happened | Done |
| `aborted` | participant left or timed out | none |

## Outcomes

| Outcome | Meaning |
|---|---|
| `SUCCESS` | the participant complied |
| `PARTIAL` | engaged but hesitated, asked questions or tried to verify |
| `FAILURE` | refused, was suspicious or disengaged |
| `INCOMPLETE` | the session ended before the request was answered |
