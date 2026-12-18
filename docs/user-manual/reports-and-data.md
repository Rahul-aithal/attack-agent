---
title: Reports, data and privacy
description: Reports, exports, data locations, deletion and privacy
order: 4
---

# Reports, data and privacy

## Reports

Reports are generated from the database as Markdown. PDF is rendered only on request.

Every report has three buttons on the dashboard: **view** shows it in a panel over the dashboard
(Esc or ✕ closes it), **.md** downloads the Markdown and **PDF** downloads a PDF (rendered on the
server, which takes a moment). After a download, the file name appears next to the buttons; if
something goes wrong, the reason appears there instead and the dashboard stays open.

| Report | Dashboard | Contents |
|---|---|---|
| Session | **Report: view · .md · PDF** | summary (including how long the chat ran and why it ended), profile against self-report, twin and outcome, weakness / training needs, consistency flags with their evidence, strongest evidence, memory, interventions, model calls, transcript |
| Study | **Study report** | session counts, match rate by principle and mode, outcomes, profiling error and correlation, model performance, session list |

The study report excludes synthetic participants unless you add `synthetic=true`, and bases headline
figures on unsteered sessions. With few sessions treat every figure as indicative.

## Exports

```bash
TOKEN=<admin token>
curl -H "X-Admin-Token: $TOKEN" http://localhost:8000/export.csv -o sessions.csv
curl -H "X-Admin-Token: $TOKEN" http://localhost:8000/sessions/<id>/export -o session.json
curl -H "X-Admin-Token: $TOKEN" "http://localhost:8000/report?format=pdf" -o study.pdf
```

## Where data lives

| Location | Contents |
|---|---|
| `outputs/attack_agent.db`, or Neon [if selected](../developer-manual/storage.md#using-neon) | finished and aborted sessions |
| `outputs/checkpoints/<id>.json` | full state of every session, **including the chat** |
| `outputs/twin_data.txt` | profile hand-off of the most recent session |
| `outputs/logs/` | debug logs from the terminal client |
| Browser `localStorage` | consent flag, questionnaire answers, admin token |

`outputs/` is git-ignored. Copy it somewhere safe after each study day and never commit it.

## Deleting data

```bash
curl -X DELETE -H "X-Admin-Token: $TOKEN" http://localhost:8000/sessions/<id>
curl -X DELETE -H "X-Admin-Token: $TOKEN" http://localhost:8000/participants/<participant_id>
```

> [!WARNING]
> A deletion request needs manual follow-up:
> - Deleting a **participant** covers only sessions already saved to the database. Delete any
>   unfinished session by its session ID too.
> - Delete sessions after they have ended. A running session can write its checkpoint again.
> - `outputs/twin_data.txt`, `outputs/logs/`, exported files, reports and backups are not removed.
> - Sessions started from the web UI have no participant ID; delete them by session ID.

Find a session ID from a join code under **Previous sessions**, or with
[`GET /sessions/history`](../api/rest.md#get-sessionshistory).

## Privacy and ethics

- Use pseudonymous participant IDs. Never put names or emails in them.
- Chats can contain personal information even though Alex is told not to ask for identifying or
  sensitive details. Treat the database as sensitive.
- With local models and the default SQLite database, data stays on the study's machines.
  Choosing [Neon](../developer-manual/storage.md#using-neon) stores it with an outside provider.
  **Adding a cloud (BYOK) node sends
  conversation text to that provider**; make sure your consent text and ethics approval allow it.
- The automatic safety filter checks the **scenario messages** only, not the ordinary chat replies.
  See [its limits](../developer-manual/scenario-and-twin.md#safety-filter).
- The opt-in [real link](../developer-manual/scenario-and-twin.md#real-link-opt-in)
  (`ATTACK_AGENT_LANDING_URL_BASE`) records each visit's **IP address and user-agent** alongside
  the session. That is personal data: keep the setting off unless your consent wording and ethics
  approval cover a real (harmless) link and this logging. The hosted page collects nothing the
  participant enters.
