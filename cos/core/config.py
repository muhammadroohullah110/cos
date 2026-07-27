"""Layered configuration: built-in defaults <- config.yaml <- runtime overrides.

The whole config is a plain nested dict validated into `CosConfig`. The
dashboard Settings screen writes back to config.yaml so a non-technical
user never edits files by hand.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Optional

import yaml
from pydantic import BaseModel, Field, ValidationError

from cos.core.errors import ConfigError

APP_DIR = Path(__file__).resolve().parent.parent.parent   # repo root
CONFIG_PATH = APP_DIR / "config.yaml"
# COS_DATA_DIR lets hosted deployments (Render/VPS) point the database at a
# persistent disk mounted outside the repo.
DATA_DIR = Path(os.environ.get("COS_DATA_DIR") or (APP_DIR / "data"))


class PacingConfig(BaseModel):
    """Human-like pacing — single knob set every fetcher must obey."""
    min_delay_s: float = 1.5
    max_delay_s: float = 4.0
    detail_min_delay_s: float = 0.8
    detail_max_delay_s: float = 2.5
    backoff_base_s: float = 30.0        # after a block signal
    backoff_max_s: float = 600.0
    max_retries: int = 3


class FetcherConfig(BaseModel):
    implementation: str = "playwright"
    headless: bool = True
    locale: str = "en-US"
    timeout_s: float = 30.0
    max_scroll_rounds: int = 60         # per tile result feed


class StrategistConfig(BaseModel):
    max_tile_depth: int = 3             # max subdivision levels
    cap_threshold: int = 110            # results >= this => tile considered capped
    initial_grid: int = 1               # 1 => whole area as one tile first


class EnricherConfig(BaseModel):
    enabled: bool = True
    per_site_timeout_s: float = 15.0
    max_pages_per_site: int = 3         # home + contact/about pages
    concurrency: int = 4


class AiConfig(BaseModel):
    provider: str = "anthropic"         # see cos/ai/providers.py registry
    api_key: Optional[str] = None
    model: Optional[str] = None         # None => provider's default model
    base_url: Optional[str] = None      # only for "custom" OpenAI-compatible
    enabled: bool = False               # flips true when a key is present & tested


class ExportConfig(BaseModel):
    csv_dir: str = "exports"            # relative to repo root
    gsheets_credentials_file: Optional[str] = None
    gsheets_spreadsheet_url: Optional[str] = None


class DashboardConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8321
    auto_open_browser: bool = True
    # CORS origins allowed to reach the engine API. "*" suits a self-hosted
    # tool; tighten to the PWA's origin for a split (PWA on Hostinger,
    # engine on a VPS) deployment.
    allowed_origins: list[str] = Field(default_factory=lambda: ["*"])


class CosConfig(BaseModel):
    pacing: PacingConfig = Field(default_factory=PacingConfig)
    fetcher: FetcherConfig = Field(default_factory=FetcherConfig)
    strategist: StrategistConfig = Field(default_factory=StrategistConfig)
    enricher: EnricherConfig = Field(default_factory=EnricherConfig)
    ai: AiConfig = Field(default_factory=AiConfig)
    export: ExportConfig = Field(default_factory=ExportConfig)
    dashboard: DashboardConfig = Field(default_factory=DashboardConfig)


def _deep_merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def load_config(overrides: dict[str, Any] | None = None) -> CosConfig:
    data: dict[str, Any] = {}
    if CONFIG_PATH.exists():
        try:
            data = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:
            raise ConfigError(f"config.yaml is not valid YAML: {exc}") from exc
    if overrides:
        data = _deep_merge(data, overrides)
    try:
        return CosConfig.model_validate(data)
    except ValidationError as exc:
        raise ConfigError(str(exc)) from exc


def save_config(config: CosConfig) -> None:
    CONFIG_PATH.write_text(
        yaml.safe_dump(config.model_dump(mode="json"), sort_keys=False),
        encoding="utf-8",
    )
