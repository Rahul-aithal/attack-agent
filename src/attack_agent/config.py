"""Runtime settings.

Every tunable constant lives here so experiments can sweep them. Values come from (in order of
precedence) environment variables prefixed ``ATTACK_AGENT_``, a ``.env`` file, then the defaults
below. Model routing across machines is configured separately in ``deploy.yaml`` (see
``deploy.example.yaml``); when that file is absent every role uses ``ollama_host`` + ``model_name``.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ATTACK_AGENT_", env_file=".env", extra="ignore")

    # ---- single-machine defaults (used when deploy.yaml is absent) ----
    model_name: str = "llama3.2:3b"
    # embedding model for the "embed" role (meaning-based repeat check); `ollama pull` it
    embed_model: str = "nomic-embed-text"
    ollama_host: str = "http://localhost:11434"
    deploy_file: Path = Path("deploy.yaml")

    # ---- LLM call behaviour ----
    temperature: float = 0.7
    analysis_temperature: float = 0.2
    request_timeout: float = 180.0
    health_timeout: float = 4.0
    health_cache_seconds: float = 20.0
    json_repair_retries: int = 1

    # ---- profiling stop rule ----
    min_turns: int = 8
    max_turns: int = 30
    trait_confidence_threshold: float = 0.5
    min_traits_above_threshold: int = 4
    avg_confidence_threshold: float = 0.55
    stability_threshold: float = 0.75
    stopping_rule: bool = True  # False => always run to max_turns (ablation)
    # Hard time limit for the profiling chat, in minutes (0 = no limit). Counts from the opening
    # message while the session is live (server downtime is not counted). When it runs out the
    # chat ends, even mid-wait, and the session moves on to the twin and the scenario.
    chat_time_limit_minutes: float = 15.0

    # ---- profiler (v2 Beta posterior) ----
    profiler_version: Literal["beta", "v1"] = "beta"
    beta_prior_alpha: float = 2.0
    beta_prior_beta: float = 2.0
    beta_evidence_weight: float = 1.5
    beta_contradiction_penalty: float = 0.5
    max_confidence: float = 0.95
    stability_window: int = 4
    stability_scale: float = 5.0
    # v1 (legacy, kept for ablation)
    v1_step: float = 0.18
    v1_confidence_rate: float = 0.35

    # ---- conversation planning ----
    # Before each profiling reply the "planner" role writes a plan (known facts, covered topics,
    # goal, question idea, reasoning) that Alex follows and the dashboard shows.
    planner_enabled: bool = True
    # cosine similarity at which a new question counts as a repeat of an earlier one (embeddings)
    semantic_repeat_threshold: float = 0.8
    # one profiling reply in this many only reacts and shares (no question), after a rich answer;
    # 0 or 1 = Alex always asks
    share_reply_every: int = 3

    # ---- consistency flags (researcher-only, never verdicts) ----
    # check each chat answer against earlier ones in the background (planner role, 1-2 calls)
    consistency_check_enabled: bool = True
    # flag a trait when the IPIP-50 score and the chat-based score differ by this much (0-1 scale)
    consistency_trait_gap: float = 0.3
    # questionnaire conscientiousness at or above this counts as "describes themselves as careful"
    consistency_caution_score: float = 0.7

    # ---- weakness / training needs report ----
    # a confident trait score at or above this is "high", at or below 1 - this is "low" (0-1)
    training_trait_level: float = 0.65

    # ---- signal extraction ----
    extractor_mode: Literal["llm", "keyword"] = "llm"
    min_evidence_strength: float = 0.4
    keyword_min_hits: int = 2

    # ---- strategy / scenario ----
    strategy_map_file: Path | None = None  # None => packaged config/strategy_map.yaml
    selection_mode: str = "literature_map"  # literature_map | twin_driven | random | fixed:<principle>
    # Who presents the simulated request: "agent" = the chat assistant itself continues the
    # conversation and makes the ask (participants consent to exactly this at the consent screen);
    # "contact" = a separate fictional contact messages the participant.
    scenario_sender: Literal["agent", "contact"] = "agent"
    scenario_max_exchanges: int = 2
    # warm-up messages Alex sends before the ask so it does not come out of nowhere (agent mode
    # only; 0 = ask straight away, the old behaviour). Each warm-up gets one participant reply and
    # is not judged. The twin still predicts on the ask message alone.
    scenario_lead_in_turns: int = 1
    safety_max_regenerations: int = 3
    simulated_domain: str = "portal.simulated-link.example.com"
    # OPT-IN real landing link (researcher-hosted). Empty (default) = the request is fully
    # simulated and nothing is clickable: the scenario uses `simulated_domain` and the outcome is
    # self-reported. Set to YOUR OWN HTTPS base (e.g. "https://study.example.edu") to give a real
    # link "<base>/v/<token>": that host becomes the ONLY real URL the safety filter allows, and
    # opening it records a visit (timestamp, IP, user-agent) as researcher-only data, verifying
    # the "opened the page" part of the task. A real link needs ethics approval and consent/
    # debrief wording that cover it (see docs/user-manual/participant.md and reports-and-data.md).
    landing_url_base: str = ""

    # ---- session flow ----
    questionnaire_enabled: bool = True
    twin_enabled: bool = True
    # independent twin simulations per prediction (majority vote; confidence = agreement)
    twin_samples: int = 3
    twin_temperature: float = 0.45  # higher makes small models drift off-topic

    # ---- storage / outputs ----
    output_dir: Path = Path("outputs")
    log_dir: Path = Path("outputs/logs")
    # Which database to use: "sqlite" (database_url) or "neon" (neon_url, hosted Postgres).
    database: Literal["sqlite", "neon"] = "sqlite"
    database_url: str = "sqlite:///outputs/attack_agent.db"
    # Neon connection string. It holds a password: keep it in .env and never log it.
    neon_url: str = Field(default="", repr=False)

    # ---- API ----
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    admin_token: str = ""  # empty => random token generated and printed at startup
    # Researcher login (Phase 6). The first admin account is seeded from these when the account
    # table is empty; set admin_password in .env for a stable login. Cookie sessions last
    # auth_ttl_hours. auth_cookie_secure must be True behind HTTPS.
    admin_username: str = "admin"
    admin_password: str = Field(default="", repr=False)
    auth_ttl_hours: float = 12.0
    auth_cookie_secure: bool = False
    # A participant whose connection drops (hotspot blip, sleep, refresh) can rejoin within this
    # many seconds before the session is aborted.
    participant_grace_seconds: float = 120.0
    public_sessions: bool = True  # participants may start a session without the admin token
    cors_origins: str = "*"
    web_dist: Path = Path("web/dist")

    @property
    def active_database_url(self) -> str:
        """The SQLAlchemy URL of the selected database."""
        url = self.database_url
        if self.database == "neon":
            url = self.neon_url.strip()
            if not url:
                raise ValueError("ATTACK_AGENT_DATABASE=neon needs ATTACK_AGENT_NEON_URL")
        # Neon hands out postgresql:// URLs; use the installed psycopg (v3) driver for them
        for prefix in ("postgresql://", "postgres://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url[len(prefix) :]
        return url

    @property
    def database_label(self) -> str:
        """The selected database, safe to show: no user name, password or query string."""
        url = self.active_database_url
        if url.startswith("sqlite"):
            return url
        parts = urlsplit(url)
        return f"{parts.scheme.split('+')[0]}://{parts.hostname or ''}{parts.path}"

    @property
    def stores_data_remotely(self) -> bool:
        """True if saved sessions leave this machine (participants are told at consent)."""
        url = self.active_database_url
        local_hosts = (None, "localhost", "127.0.0.1", "::1")
        return not url.startswith("sqlite") and urlsplit(url).hostname not in local_hosts


@lru_cache
def get_settings() -> Settings:
    return Settings()
