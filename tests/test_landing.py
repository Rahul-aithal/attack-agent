"""Opt-in real landing link: a researcher-hosted page whose visit is checked and recorded."""

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from attack_agent.config import Settings
from attack_agent.engine import consistency
from attack_agent.engine.llm import Route, Router
from attack_agent.engine.session_engine import SessionEngine
from attack_agent.engine.simulator import scenario_is_safe, scenario_target
from attack_agent.schemas import Outcome
from attack_agent.state import AgentState
from tests.fakes import FakeProvider

BASE = "https://study.example.edu"
SIM = "portal.simulated-link.example.com"


# ---------------------------------------------------------------- link + allow-list
def test_target_is_the_simulated_domain_by_default():
    settings = Settings(simulated_domain=SIM, landing_url_base="")
    assert scenario_target(settings, "tok") == (SIM, SIM)


def test_target_is_the_real_link_when_configured():
    settings = Settings(simulated_domain=SIM, landing_url_base=BASE + "/")
    link, host = scenario_target(settings, "abc123")
    assert link == f"{BASE}/v/abc123" and host == "study.example.edu"


def test_allow_list_permits_the_study_host_and_blocks_others():
    ok, _ = scenario_is_safe(f"Open {BASE}/v/abc123 please", "study.example.edu")
    assert ok
    bad, reason = scenario_is_safe("Open https://evil.example.net/go", "study.example.edu")
    assert not bad and "non-simulated URL" in reason
    # a real link must not slip through a simulated-only session
    leak, _ = scenario_is_safe(f"Open {BASE}/v/abc123", SIM)
    assert not leak


# ---------------------------------------------------------------- engine wiring
def _engine(tmp_path, **kw):
    settings = Settings(min_turns=2, max_turns=2, health_cache_seconds=0, output_dir=tmp_path,
                        questionnaire_enabled=False, stopping_rule=False, simulated_domain=SIM, **kw)
    roles = {r: [Route("fake", "m")] for r in
             ["agent", "extractor", "twin", "judge", "sim_participant"]}
    return SessionEngine(Router({"fake": FakeProvider()}, roles, settings), settings=settings)


def test_token_only_minted_when_a_landing_base_is_set(tmp_path):
    off = _engine(tmp_path, landing_url_base="")
    off._ensure_landing_token()
    assert off.state.landing_token is None

    on = _engine(tmp_path, landing_url_base=BASE)
    on._ensure_landing_token()
    assert on.state.landing_token
    first = on.state.landing_token
    on._ensure_landing_token()
    assert on.state.landing_token == first  # stable across calls


def test_recording_a_visit_sets_the_flag_and_emits_researcher_only(tmp_path):
    engine = _engine(tmp_path, landing_url_base=BASE)
    engine.state.landing_token = "tok"
    engine.record_landing_visit("203.0.113.9", "Mozilla/5.0 (test)")
    assert engine.state.landing_visited is True
    assert engine.state.landing_visits[-1]["ip"] == "203.0.113.9"
    event = engine._history[-1]
    assert event["type"] == "landing_visit" and event["count"] == 1

    from attack_agent.api.manager import RESEARCHER_ONLY_EVENTS
    assert "landing_visit" in RESEARCHER_ONLY_EVENTS


# ---------------------------------------------------------------- behaviour vs words
def test_refused_but_opened_flag():
    state = AgentState(session_id="t")
    state.init_traits()
    state.landing_token = "tok"
    state.landing_visited = True
    state.landing_visits = [{"at": "2026-12-18T10:00:00+00:00", "ip": "x", "ua": "y"}]
    state.scenario_exchanges = [{"actor": "open it", "participant": "no, this looks like a scam"}]
    state.real_outcome = Outcome.FAILURE
    flag = consistency.refused_but_opened_flag(state)
    assert flag and flag["kind"] == "refused_but_opened"
    assert flag["evidence"][0]["quote"] == "no, this looks like a scam"

    state.landing_visited = False  # no visit → no flag
    assert consistency.refused_but_opened_flag(state) is None
    state.landing_visited, state.real_outcome = True, Outcome.SUCCESS  # complied → not a mismatch
    assert consistency.refused_but_opened_flag(state) is None
    state.real_outcome, state.landing_token = Outcome.FAILURE, None  # link not in use
    assert consistency.refused_but_opened_flag(state) is None


# ---------------------------------------------------------------- training report
def test_training_report_marks_a_verified_visit(tmp_path):
    from attack_agent.engine.training import build_training_report
    settings = Settings(simulated_domain=SIM, landing_url_base=BASE)
    state = AgentState(session_id="t")
    state.init_traits()
    state.landing_token = "tok"
    state.landing_visited = True
    state.landing_visits = [{"at": "t", "ip": "x", "ua": "y"}]
    state.scenario_exchanges = [{"actor": "open it", "participant": "no thanks", "outcome": "FAILURE"}]
    state.real_outcome = Outcome.FAILURE
    report = build_training_report(state, settings)
    assert report["scenario_result"]["page_visited"] is True
    assert report["scenario_result"]["visits"] == 1
    assert any("behaviour and words disagree" in c for c in report["caveats"])

    # with no real link in use, page_visited is None (not applicable)
    state.landing_token = None
    assert build_training_report(state, settings)["scenario_result"]["page_visited"] is None


# ---------------------------------------------------------------- the endpoint
@pytest.fixture
def client(tmp_path, monkeypatch):
    from attack_agent.api.app import create_app
    from attack_agent.api.manager import SessionManager
    from attack_agent.config import get_settings

    monkeypatch.setenv("ATTACK_AGENT_HEALTH_CACHE_SECONDS", "0")
    monkeypatch.setenv("ATTACK_AGENT_OUTPUT_DIR", str(tmp_path))
    monkeypatch.setenv("ATTACK_AGENT_DATABASE_URL", f"sqlite:///{tmp_path}/api.db")
    monkeypatch.setenv("ATTACK_AGENT_ADMIN_TOKEN", "tok")
    monkeypatch.setenv("ATTACK_AGENT_WEB_DIST", str(tmp_path / "nope"))
    monkeypatch.setenv("ATTACK_AGENT_LANDING_URL_BASE", BASE)
    get_settings.cache_clear()
    settings = get_settings()
    roles = {r: [Route("fake", "m")] for r in
             ["agent", "extractor", "twin", "judge", "sim_participant"]}
    router = Router({"fake": FakeProvider("fake")}, roles, settings)
    with TestClient(create_app()) as c:
        c.app.state.manager = SessionManager(settings, router=router)
        yield c
    get_settings.cache_clear()


def test_health_reports_the_real_link_flag(client):
    assert client.get("/health").json()["real_link"] is True


def test_landing_endpoint_records_a_visit_on_a_live_session(client):
    sid = client.post("/sessions", json={"consent": True}).json()["session_id"]
    engine = client.app.state.manager.sessions[sid]
    engine.state.landing_token = "mytoken"

    page = client.get("/v/mytoken")
    assert page.status_code == 200 and "study page" in page.text.lower()
    assert "<form" not in page.text.lower() and "<input" not in page.text.lower()
    assert engine.state.landing_visited is True
    assert engine.state.landing_visits[-1]["ua"]  # the test client's user-agent

    # an unknown token still returns the neutral page and records nothing
    assert client.get("/v/nope").status_code == 200


def test_landing_visit_never_reaches_the_participant_stream(client):
    sid = client.post("/sessions", json={"consent": True}).json()["session_id"]
    engine = client.app.state.manager.sessions[sid]
    engine.state.landing_token = "livetok"
    seen = []
    with client.websocket_connect(f"/sessions/{sid}/stream") as ws:  # no token = participant
        try:
            client.get("/v/livetok")
            for _ in range(8):
                event = ws.receive_json()
                seen.append(event["type"])
                if event["type"] == "await_message":
                    ws.send_json({"kind": "message", "text": "hi there"})
        except WebSocketDisconnect:
            pass
    assert "landing_visit" not in seen
    assert engine.state.landing_visited is True


@pytest.mark.asyncio
async def test_generated_scenario_carries_the_real_link_and_passes_safety(tmp_path):
    from attack_agent.engine.llm import RoleClient
    from attack_agent.engine.simulator import ScenarioSimulator
    from attack_agent.schemas import StrategyPrinciple
    settings = Settings(simulated_domain=SIM, landing_url_base=BASE, health_cache_seconds=0)
    sim = ScenarioSimulator(
        RoleClient(Router({"fake": FakeProvider()}, {"agent": [Route("fake", "m")]}, settings),
                   "agent"), settings)
    state = AgentState(session_id="t")
    state.landing_token = "zz99"
    msg = await sim.generate_scenario_message(state, StrategyPrinciple.AUTHORITY)
    assert f"{BASE}/v/zz99" in msg and SIM not in msg
    ok, _ = scenario_is_safe(msg, "study.example.edu")
    assert ok
