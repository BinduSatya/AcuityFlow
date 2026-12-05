"""Explicit local demo reset with a timestamped backup."""

import argparse
import shutil
from datetime import UTC, datetime

from app.config import Settings
from app.store import JsonStore


def main() -> None:
    parser = argparse.ArgumentParser(description="Reset the local JSON demo runtime")
    parser.add_argument("--confirm", required=True, help="Must be RESET_DEMO")
    args = parser.parse_args()
    if args.confirm != "RESET_DEMO":
        parser.error("Pass --confirm RESET_DEMO after stopping the backend")
    config = Settings()
    config.validate_deployment()
    if config.database_url:
        parser.error("Use a separate Compose project for a fresh PostgreSQL demo")
    runtime = config.absolute(config.runtime_file).resolve()
    allowed = (config.absolute(config.seed_file).parent.parent / "runtime").resolve()
    if runtime.parent != allowed or runtime.name != "state.json":
        parser.error("Reset is limited to the default demo runtime state.json")
    if runtime.exists():
        timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        backup = runtime.with_name(f"state.backup.{timestamp}.json")
        if backup.exists():
            parser.error("Backup filename already exists; retry after one second")
        shutil.copy2(runtime, backup)
        runtime.unlink()
        print(f"Backup: {backup}")
    JsonStore(config.absolute(config.seed_file), runtime, config.demo_password)
    print(f"Fresh demo runtime: {runtime}")


if __name__ == "__main__":
    main()
