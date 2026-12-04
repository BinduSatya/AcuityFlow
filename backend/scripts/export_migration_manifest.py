import json
from pathlib import Path

from app.config import Settings
from app.store import REFERENCE_TABLES, validate


def main():
    settings = Settings()
    seed = json.loads(settings.absolute(settings.seed_file).read_text(encoding="utf-8"))
    validate(seed)
    runtime_path = settings.absolute(settings.runtime_file)
    runtime = (
        json.loads(runtime_path.read_text(encoding="utf-8")) if runtime_path.exists() else None
    )
    if runtime:
        validate(runtime)
    manifest = {
        "schema_version": seed["metadata"]["schema_version"],
        "seed_counts": {name: len(rows) for name, rows in seed["tables"].items()},
        "runtime_counts": {name: len(rows) for name, rows in runtime["tables"].items()}
        if runtime
        else None,
        "validated_references": REFERENCE_TABLES,
        "notes": [
            "Logical JSON manifest only; no physical SQL schema",
            "Complete referential validation and tenant constraints remain pending",
        ],
    }
    target = Path(__file__).resolve().parents[2] / "docs/migration-manifest.json"
    target.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(target)


if __name__ == "__main__":
    main()
