"""Run the independent 3B catalog checks against live PostgreSQL."""
import json

from services.analytics.catalog_service import validate_catalog


result = validate_catalog(live=True)
print(json.dumps(result, indent=2))
if not result["valid"]:
    raise SystemExit(1)
