"""Canonical JSON for decision states and identities, without losing field names."""
from __future__ import annotations

from hashlib import sha256
import json
from typing import Any, Mapping

STATE_ENCODING_VERSION = "reflex-state/2"


def _json_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        if any(not isinstance(key, str) for key in value):
            raise TypeError("JSON object keys must be strings.")
        return {key: _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    return value


def canonical_json(value: Any) -> str:
    """Preserve JSON types and Unicode; reject non-finite values and key coercion."""
    return json.dumps(_json_value(value), ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def canonical_digest(value: Any) -> str:
    """Hash the canonical UTF-8 JSON form of a value."""
    return sha256(canonical_json(value).encode("utf-8")).hexdigest()
