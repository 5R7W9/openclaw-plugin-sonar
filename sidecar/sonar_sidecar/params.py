from __future__ import annotations

import math
from typing import Any, Mapping

from sonar_sidecar.errors import InvalidRequest


def optional_float(
    values: Mapping[str, Any] | None,
    key: str,
    *,
    default: float | None,
) -> float | None:
    if values is None or key not in values:
        return default
    value = last_value(values[key], default)
    if value is None:
        return default
    if isinstance(value, bool):
        raise InvalidRequest(f"{key} must be numeric")
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise InvalidRequest(f"{key} must be numeric") from exc
    if not math.isfinite(parsed):
        raise InvalidRequest(f"{key} must be finite")
    return parsed


def last_value(value: Any, default: Any) -> Any:
    if isinstance(value, list):
        return value[-1] if value else default
    return value
