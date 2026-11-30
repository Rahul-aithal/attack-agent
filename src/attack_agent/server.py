"""Entry point for the HTTP/WebSocket API server (``attack-agent-serve``)."""

from __future__ import annotations

import uvicorn
from loguru import logger

from attack_agent.config import get_settings
from attack_agent.storage import get_engine


def main() -> None:
    settings = get_settings()
    # connect now: a wrong or unreachable database must not surface after a participant's session
    try:
        get_engine(settings)
    except Exception as exc:
        raise SystemExit(f"cannot open the {settings.database} database: {exc}") from None
    logger.info("database: {}", settings.database_label)
    uvicorn.run(
        "attack_agent.api.app:app",
        host=settings.api_host,
        port=settings.api_port,
        log_level="info",
    )


if __name__ == "__main__":
    main()
