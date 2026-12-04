"""Shared JSON state for serverless instances, stored as one private S3 object."""

import copy
import json
import os
import threading
from contextlib import contextmanager
from pathlib import Path

from botocore.exceptions import ClientError
from fastapi import HTTPException

from .security import hash_password
from .store import validate


def _error_code(exc: ClientError) -> str:
    return str(exc.response.get("Error", {}).get("Code", ""))


class S3JsonStore:
    def __init__(
        self,
        seed: Path,
        bucket: str,
        key: str,
        region: str,
        demo_password: str,
        *,
        profile: str = "",
        client=None,
    ):
        if client is None:
            import boto3

            # Deployment credentials take precedence over a local profile that may
            # have been copied into the serverless environment.
            has_env_credentials = bool(
                os.environ.get("AWS_ACCESS_KEY_ID") and os.environ.get("AWS_SECRET_ACCESS_KEY")
            )
            if profile and not has_env_credentials:
                client = boto3.Session(profile_name=profile, region_name=region).client("s3")
            else:
                client = boto3.client("s3", region_name=region)
        self.client = client
        self.bucket = bucket
        self.key = key
        self.lock = threading.RLock()

        try:
            self._read()
        except ClientError as exc:
            if _error_code(exc) not in {"NoSuchKey", "404"}:
                raise
            with seed.open(encoding="utf-8") as stream:
                data = json.load(stream)
            validate(data)
            for user in data["tables"]["users"]:
                if user["status"] == "ACTIVE" and user["password_hash"] is None:
                    user["password_hash"] = hash_password(demo_password)
            try:
                self.client.put_object(
                    Bucket=bucket,
                    Key=key,
                    Body=self._encode(data),
                    ContentType="application/json",
                    IfNoneMatch="*",
                )
            except ClientError as write_exc:
                if _error_code(write_exc) not in {
                    "PreconditionFailed",
                    "ConditionalRequestConflict",
                }:
                    raise
            self._read()

    @staticmethod
    def _encode(data: dict) -> bytes:
        return json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")

    def _read(self) -> tuple[dict, str]:
        response = self.client.get_object(Bucket=self.bucket, Key=self.key)
        body = response["Body"]
        try:
            data = json.load(body)
        finally:
            body.close()
        validate(data)
        return data, response["ETag"]

    def snapshot(self) -> dict:
        with self.lock:
            data, _ = self._read()
            return copy.deepcopy(data)

    @contextmanager
    def transaction(self):
        with self.lock:
            working, etag = self._read()
            yield working["tables"]
            validate(working)
            try:
                self.client.put_object(
                    Bucket=self.bucket,
                    Key=self.key,
                    Body=self._encode(working),
                    ContentType="application/json",
                    IfMatch=etag,
                )
            except ClientError as exc:
                if _error_code(exc) in {"PreconditionFailed", "ConditionalRequestConflict"}:
                    raise HTTPException(409, "State changed; retry the request") from exc
                raise
