"""Choosing between SQLite and Neon (hosted Postgres)."""

import pytest
from sqlalchemy import event

from attack_agent.config import Settings
from attack_agent.schemas import Phase, TurnLog
from attack_agent.state import AgentState
from attack_agent.storage import (
    delete_participant_data,
    export_session,
    get_engine,
    persist_session,
)

NEON = "postgresql://user:s3cret@ep-x.aws.neon.tech/neondb?sslmode=require"


def test_sqlite_is_the_default_and_stays_local():
    settings = Settings(_env_file=None, neon_url=NEON)
    assert settings.active_database_url.startswith("sqlite:///")
    assert not settings.stores_data_remotely


def test_neon_uses_psycopg_and_never_shows_the_password():
    settings = Settings(_env_file=None, database="neon", neon_url=NEON)
    assert settings.active_database_url.startswith("postgresql+psycopg://user:s3cret@")
    assert settings.stores_data_remotely
    assert settings.database_label == "postgresql://ep-x.aws.neon.tech/neondb"
    assert "s3cret" not in repr(settings)


def test_neon_without_a_url_is_an_error():
    with pytest.raises(ValueError, match="ATTACK_AGENT_NEON_URL"):
        _ = Settings(_env_file=None, database="neon", neon_url="").active_database_url


def test_save_and_delete_respect_foreign_keys(tmp_path):
    """Postgres enforces foreign keys; make SQLite do the same so the write order is tested."""
    settings = Settings(_env_file=None, database_url=f"sqlite:///{tmp_path}/fk.db",
                        output_dir=tmp_path)
    event.listen(get_engine(settings), "connect",
                 lambda conn, _: conn.execute("PRAGMA foreign_keys=ON"))
    state = AgentState(session_id="s1")
    state.turn_logs.append(TurnLog(turn=1, speaker="participant", message="hello", phase=Phase.PROFILING))
    for _ in range(2):  # saving again replaces the rows
        persist_session(state, participant_id="p1", settings=settings)
    assert len(export_session("s1", settings)["turns"]) == 1
    assert delete_participant_data("p1", settings) == 1
    assert export_session("s1", settings) is None
