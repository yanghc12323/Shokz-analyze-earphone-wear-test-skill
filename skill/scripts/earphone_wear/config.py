"""Load and validate the Agent's frozen request contract."""

from pathlib import Path

import yaml
from pydantic import ValidationError

from .models import ResolvedRequest


def load_resolved_request(path: Path) -> ResolvedRequest:
    """Read a UTF-8 YAML request and present validation failures as ValueError."""

    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        return ResolvedRequest.model_validate(raw)
    except (OSError, UnicodeError, yaml.YAMLError, ValidationError) as exc:
        raise ValueError(str(exc)) from exc
