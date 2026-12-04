from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path

from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from .store import initial_dataset, validate

SELECT_STATE = "SELECT document FROM demo_runtime.state WHERE id"


class PostgresStore:
    """Persist the existing demo state with one PostgreSQL row lock per mutation."""

    def __init__(self, database_url: str):
        self.pool = ConnectionPool(
            database_url,
            kwargs={"connect_timeout": 5},
            min_size=1,
            max_size=4,
            timeout=5,
            open=False,
        )

    def __enter__(self):
        try:
            self.pool.open(wait=True, timeout=10)
        except BaseException:
            self.pool.close()
            raise
        return self

    def __exit__(self, *exc):
        self.pool.close()

    def bootstrap(self, seed: Path, demo_password: str) -> None:
        with self.pool.connection() as connection:
            if connection.execute(SELECT_STATE).fetchone() is not None:
                return
            data = initial_dataset(seed, demo_password)
            connection.execute(
                "INSERT INTO demo_runtime.state (document) VALUES (%s) ON CONFLICT DO NOTHING",
                (Jsonb(data),),
            )

    @staticmethod
    def _document(row) -> dict:
        if row is None:
            raise RuntimeError("Demo state has not been initialized")
        return row[0]

    def snapshot(self) -> dict:
        with self.pool.connection() as connection:
            return self._document(connection.execute(SELECT_STATE).fetchone())

    @contextmanager
    def transaction(self):
        with self.pool.connection() as connection:
            data = self._document(connection.execute(SELECT_STATE + " FOR UPDATE").fetchone())
            before = deepcopy(data)
            yield data["tables"]
            validate(data)
            if data != before:
                connection.execute(
                    "UPDATE demo_runtime.state SET document = %s WHERE id", (Jsonb(data),)
                )
