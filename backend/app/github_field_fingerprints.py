"""Small change markers for legacy GitHub conflict bindings."""

import hashlib
import json


def field_hashes(fields: dict) -> dict:
    return {"_fingerprints": {
        key: hashlib.sha256(json.dumps(value, ensure_ascii=False).encode("utf-8")).hexdigest()
        for key, value in fields.items()
    }}


def same_fields(stored: dict, fields: dict) -> bool:
    return stored == field_hashes(fields) if "_fingerprints" in stored else stored == fields


def field_changed(stored: dict, key: str, value: str | None) -> bool:
    if "_fingerprints" in stored:
        marker = stored["_fingerprints"].get(key)
        return marker != field_hashes({key: value})["_fingerprints"][key]
    return stored.get(key) != value
