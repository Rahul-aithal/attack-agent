"""The shell reader behind `run.sh install` and `run.sh check` must agree with the router."""

import os
import subprocess
from pathlib import Path

import pytest
import yaml

from attack_agent.config import Settings
from attack_agent.engine.llm import Router

ROOT = Path(__file__).resolve().parent.parent

FLOW_STYLE = """
nodes:
  windows: {kind: ollama, url: "http://192.0.2.20:11434"}   # comment
  cloud: {kind: anthropic, api_key: test}
roles:
  agent: [windows/qwen3:8b, cloud/claude]
  judge:
    - windows/hf.co/org/model
fallback: [windows/llama3.2:3b, nowhere/m]
"""


@pytest.mark.parametrize("text", [(ROOT / "deploy.example.yaml").read_text(), FLOW_STYLE])
def test_shell_reader_matches_the_router(tmp_path, text):
    path = tmp_path / "deploy.yaml"
    path.write_text(text, encoding="utf-8")
    out = subprocess.run(
        ["bash", "-c", "source scripts/_models.sh && list_models"],
        cwd=ROOT,
        env={**os.environ, "ATTACK_AGENT_DEPLOY_FILE": str(path)},
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    rows = [line.split() for line in out.splitlines()]
    router = Router.from_config(yaml.safe_load(text), Settings())

    assert {r[1] for r in rows if r[0] == "node"} == set(router.nodes)
    shell = {(r[2], r[3]) for r in rows if r[0] == "route"}
    assert shell == {(r.node, r.model) for routes in router.roles.values() for r in routes}
