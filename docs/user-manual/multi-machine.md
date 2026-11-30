---
title: Multi-machine deployment
description: Running models on several laptops and monitoring them
order: 3
---

# Multi-machine deployment

The server, web UI and database are light, so run them on the machine without a discrete GPU and
let the GPU machines run models.

## Reference layout

| Node name | Machine | Runs | Models |
|---|---|---|---|
| `windows` | Windows, 16 GB + RTX 3050 4 GB | agent, extractor | `qwen3:8b` |
| `gpubox` | Linux, 8 GB + RTX 2050 4 GB | twin, simulated participants, backup | `gemma3:4b`, `llama3.2:3b` |
| `mac` | MacBook M3, 8 GB | **server, web UI, SQLite**, judge | `phi4-mini` |

Different model families for the agent, twin and judge stop a model from grading output from its own
family.

```mermaid
flowchart LR
  P[Participant browser] --> S
  R[Researcher browser] --> S
  subgraph mac
    S[attack-agent-serve :8000] --> DB[(SQLite)]
    S --> O1[Ollama: phi4-mini]
  end
  S --> O2[windows Ollama: qwen3:8b]
  S --> O3[gpubox Ollama: gemma3:4b]
```

`deploy.yaml` on the server decides which role uses which model. Each machine needs only its own
node's models.

## 1. Prepare each model machine

Install Ollama, pull the models, and let it listen on the network.

If the machine has the repository and a copy of `deploy.yaml`, one command installs Ollama and
pulls every model the roles and `fallback` route to it:

```bash
bash run.sh install            # finds this machine's node by its IP address
bash run.sh install gpubox     # or name the node
```

It does not change what Ollama listens on, so still follow the steps below for that. A node with a
`localhost` URL (the server) is never detected automatically; name it. Without `deploy.yaml` on the
machine, pull the models by hand as shown below.

**Linux**

```bash
sudo systemctl edit ollama        # add:  [Service]
                                  #       Environment="OLLAMA_HOST=0.0.0.0"
sudo systemctl restart ollama
ollama pull gemma3:4b && ollama pull llama3.2:3b
```

Without a systemd service, `bash run.sh node gemma3:4b llama3.2:3b` starts Ollama bound to the
network (if it is not already running) and pulls the models.

**Windows (admin PowerShell)**

```powershell
setx OLLAMA_HOST 0.0.0.0    # then quit Ollama from the tray and start it again
New-NetFirewallRule -DisplayName Ollama -Direction Inbound -Protocol TCP -LocalPort 11434 -Action Allow
ollama pull qwen3:8b
```

Set the network profile to **Private**.

Verify from the server machine:

```bash
curl http://<node-ip>:11434/api/tags
```

> [!CAUTION]
> Ollama has no authentication. Use it only on a network you control, or use Tailscale `100.x`
> addresses so the port is not exposed to shared Wi-Fi.

## 2. Configure the server machine

```bash
git clone https://github.com/Rahul-aithal/attack-agent.git && cd attack-agent
cp .env.example .env
cp deploy.example.yaml deploy.yaml    # edit the node URLs
bash run.sh install mac               # pulls this node's models (phi4-mini)
bash run.sh serve                     # prints the admin token
```

See [deploy.yaml](../reference/deploy-yaml.md) for every field. Participants and researchers browse
to `http://<server-ip>:8000`.

**Updating:** `git pull`, then `bash run.sh serve`. It updates dependencies, repairs a broken
`.venv` and rebuilds the web UI by itself.

> [!TIP]
> On macOS keep the repository outside iCloud-synced `Documents` or `Desktop`. On a phone hotspot
> use local IPs and turn off AP/client isolation.

## Check every model

Before a session, on the server machine:

```bash
bash run.sh check
```

It asks each model that any role or `fallback` routes to for a short reply, one at a time and
without falling back, and prints `OK` or `FAIL` with the reason. If any model fails it stops with
exit status 1, so `bash run.sh check && bash run.sh serve` starts the server only when everything
answers. Only Ollama nodes are tested; cloud nodes are shown as `SKIP`.

## Monitoring

Run the monitor on every laptop, with a different `--name` on each. It needs only
[uv](https://docs.astral.sh/uv/), which fetches Python and `psutil` by itself.

On a machine with the repository:

```bash
bash run.sh monitor --server http://<server-ip>:8000 --token <admin token> --name mac
```

Model-only laptops do not need the repository, just this one file:

```bash
curl -LO https://raw.githubusercontent.com/Rahul-aithal/attack-agent/main/scripts/node_monitor.py
uv run node_monitor.py --server http://<server-ip>:8000 --token <admin token> --name gpubox
```

```powershell
iwr https://raw.githubusercontent.com/Rahul-aithal/attack-agent/main/scripts/node_monitor.py -OutFile node_monitor.py
uv run node_monitor.py --server http://<server-ip>:8000 --token <admin token> --name windows
```

| Option | Default | Meaning |
|---|---|---|
| `--server` | required | server base URL |
| `--token` | required | admin token |
| `--name` | hostname | label on the dashboard; unique per machine |
| `--interval` | `2.0` | seconds between reports |
| `--ollama` | `http://localhost:11434` | local Ollama to query |

It sends CPU, RAM, swap, battery, network rate, NVIDIA GPU figures (through `nvidia-smi`) and the
models Ollama has loaded. A machine silent for more than 10 seconds is shown in red.

## What happens when a node fails

1. A failed call marks the node down and the next route in the list is tried.
2. Two failed health checks in a row also take a node out of rotation.
3. "Model not found" skips only that model; the node stays usable.
4. After the routes for a role come the global `fallback` routes.
5. If everything fails, the chat sends a stock line, the twin is marked as a fallback and the judge
   uses keyword rules.
