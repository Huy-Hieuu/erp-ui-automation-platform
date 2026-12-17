"""Runtime settings, read once from the environment.

Defaults target the local docker-compose stack so `uv run ...` works without any setup.
"""

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    database_url: str
    erp_base_url: str
    erp_username: str
    erp_password: str
    robot_concurrency: int
    robot_step_timeout_ms: int
    llm_provider: str
    artifacts_dir: Path
    log_format: str


@lru_cache
def get_settings() -> Settings:
    env = os.environ.get
    return Settings(
        database_url=env("DATABASE_URL", "postgresql://erp:erp@localhost:5433/erp_automation"),
        erp_base_url=env("ERP_BASE_URL", "http://localhost:8100").rstrip("/"),
        erp_username=env("ERP_USERNAME", "robot"),
        erp_password=env("ERP_PASSWORD", "robot-demo-password"),
        robot_concurrency=int(env("ROBOT_CONCURRENCY", "3")),
        robot_step_timeout_ms=int(env("ROBOT_STEP_TIMEOUT_MS", "8000")),
        llm_provider=env("LLM_PROVIDER", "fake"),
        artifacts_dir=Path(env("ARTIFACTS_DIR", "artifacts")),
        log_format=env("LOG_FORMAT", "text"),
    )
