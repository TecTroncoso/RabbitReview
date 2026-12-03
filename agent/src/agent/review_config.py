"""
Tiered review configuration (ported from ai-code-reviewer).

Precedence (lowest -> highest):
    built-in defaults  <  repo config file  <  action/env inputs

Unknown keys are surfaced as warnings (not silently ignored); invalid values
raise a clear error. `api_key`/secrets are NEVER read from repo config.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict, replace
from typing import Any, Dict, List, Optional

from agent.schemas.review_output import Severity
from agent.path_filter import DEFAULT_EXCLUDES

SEVERITIES = {"critical", "high", "medium", "low", "info"}
FAIL_ON = {"none", "critical"}


@dataclass
class ReviewConfig:
    language: str = "en"                     # en | zh-CN
    severity_threshold: str = "low"          # min severity to report
    confidence_floor: float = 0.5            # min confidence (0..1)
    max_comments: int = 20                   # honest cap (applied last)
    include: List[str] = field(default_factory=list)
    exclude: List[str] = field(default_factory=list)   # replaces defaults when set
    max_files: int = 50
    concurrency: int = 4                     # concurrent LLM calls
    max_tokens_per_call: int = 12000
    rules_file: Optional[str] = None         # markdown guidelines path (base branch)
    incremental: bool = True
    fail_on: str = "none"                    # none | critical
    enable_judge: bool = False               # adversarial second pass
    enable_security_pass: bool = False       # dedicated security pass


DEFAULT_CONFIG = ReviewConfig()
EFFECTIVE_DEFAULT_EXCLUDES = list(DEFAULT_EXCLUDES)

_KNOWN_KEYS = set(DEFAULT_CONFIG.__dataclass_fields__.keys())


def _validate(cfg: ReviewConfig) -> ReviewConfig:
    if cfg.severity_threshold not in SEVERITIES:
        raise ValueError(f"severity_threshold must be one of {sorted(SEVERITIES)}")
    if not (0.0 <= float(cfg.confidence_floor) <= 1.0):
        raise ValueError("confidence_floor must be in [0,1]")
    if cfg.max_comments < 0:
        raise ValueError("max_comments must be >= 0")
    if cfg.max_files < 1:
        raise ValueError("max_files must be >= 1")
    if cfg.concurrency < 1:
        raise ValueError("concurrency must be >= 1")
    if cfg.max_tokens_per_call < 1:
        raise ValueError("max_tokens_per_call must be >= 1")
    if cfg.fail_on not in FAIL_ON:
        raise ValueError(f"fail_on must be one of {sorted(FAIL_ON)}")
    if cfg.language not in ("en", "zh-CN"):
        raise ValueError("language must be 'en' or 'zh-CN'")
    return cfg


def severity_threshold_enum(cfg: ReviewConfig) -> Severity:
    return Severity(cfg.severity_threshold)


def _coerce_value(key: str, value: Any) -> Any:
    if key in ("include", "exclude"):
        if isinstance(value, str):
            return [v.strip() for v in value.replace(",", "\n").splitlines() if v.strip()]
        return list(value or [])
    if key in ("confidence_floor",):
        return float(value)
    if key in ("max_comments", "max_files", "concurrency", "max_tokens_per_call"):
        return int(value)
    if key in ("incremental", "enable_judge", "enable_security_pass"):
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on")
        return bool(value)
    return value


def merge_config(*layers: Dict[str, Any]) -> ReviewConfig:
    """Merge layers low->high. Unknown keys collected; secrets never read."""
    data: Dict[str, Any] = {}
    warnings: List[str] = []
    for layer in layers:
        if not layer:
            continue
        for key, value in layer.items():
            if key in ("api_key", "apikey", "token", "secret", "github_token"):
                warnings.append(f"ignoring secret key in config: {key!r}")
                continue
            if key not in _KNOWN_KEYS:
                warnings.append(f"unknown config key: {key!r}")
                continue
            if value in (None, ""):
                continue  # blank = unset
            data[key] = _coerce_value(key, value)
    cfg = replace(DEFAULT_CONFIG, **data)
    _validate(cfg)
    if warnings:
        import logging
        logging.getLogger("agent.review_config").warning("config warnings: %s", warnings)
    return cfg


def warnings_of(cfg_layers: List[Dict[str, Any]]) -> List[str]:
    """Return unknown-key + secret warnings for given layers (for surfacing)."""
    warns: List[str] = []
    for layer in cfg_layers:
        for key in (layer or {}):
            if key in ("api_key", "apikey", "token", "secret", "github_token"):
                warns.append(f"ignoring secret key in config: {key!r}")
            elif key not in _KNOWN_KEYS:
                warns.append(f"unknown config key: {key!r}")
    return warns


def to_dict(cfg: ReviewConfig) -> Dict[str, Any]:
    return asdict(cfg)
