"""Catch migration graph errors before they block deployment."""

import ast
from pathlib import Path

VERSIONS = Path(__file__).resolve().parents[1] / "migrations" / "versions"


def test_migrations_have_one_head_and_fit_alembic_version_column() -> None:
    revisions = {}
    for path in VERSIONS.glob("*.py"):
        assignments = {}
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id in {"revision", "down_revision"}:
                        assignments[target.id] = ast.literal_eval(node.value)
        if "revision" in assignments:
            revision = assignments["revision"]
            assert len(revision) <= 32, f"{path.name}: revision exceeds varchar(32)"
            assert revision not in revisions, f"Duplicate revision: {revision}"
            revisions[revision] = assignments["down_revision"]

    parents = {
        parent
        for down_revision in revisions.values()
        for parent in (
            (down_revision,) if isinstance(down_revision, str) else (down_revision or ())
        )
    }
    assert parents <= revisions.keys(), f"Missing revisions: {parents - revisions.keys()}"
    assert len(revisions.keys() - parents) == 1, "Expected exactly one migration head"
