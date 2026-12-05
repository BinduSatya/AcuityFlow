import json

from app.config import Settings
from app.store import validate


def main():
    settings = Settings()
    path = settings.absolute(settings.seed_file)
    data = json.loads(path.read_text(encoding="utf-8"))
    validate(data)
    tables = data["tables"]
    print(
        f"schema={data['metadata']['schema_version']} collections={len(tables)} records={sum(len(rows) for rows in tables.values())}"
    )


if __name__ == "__main__":
    main()
