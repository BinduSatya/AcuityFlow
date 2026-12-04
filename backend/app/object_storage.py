"""Private object storage for documents and verified provider payloads."""

import base64
import gzip
import hashlib
import logging
import os
import tempfile
from contextlib import closing
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict

from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import HTTPException, Response
from fastapi.responses import FileResponse

if TYPE_CHECKING:
    from .config import Settings

MISSING = {"404", "NoSuchKey", "NoSuchVersion", "NotFound"}
logger = logging.getLogger(__name__)


class ObjectReference(TypedDict):
    bucket: str
    key: str
    version_id: str | None
    sha256: str
    size_bytes: int


class S3Storage:
    def __init__(self, client, bucket: str, kms_key_id: str = ""):
        self.client = client
        self.bucket = bucket
        self.kms_key_id = kms_key_id

    def put(
        self, key: str, content: bytes, media_type: str, *, encoding: str | None = None
    ) -> ObjectReference:
        digest = hashlib.sha256(content)
        params = {
            "Bucket": self.bucket,
            "Key": key,
            "Body": content,
            "ContentType": media_type,
            "CacheControl": "private, no-store",
            "IfNoneMatch": "*",
            "ChecksumSHA256": base64.b64encode(digest.digest()).decode("ascii"),
            "Metadata": {"sha256": digest.hexdigest()},
        }
        if encoding:
            params["ContentEncoding"] = encoding
        if self.kms_key_id:
            params.update(ServerSideEncryption="aws:kms", SSEKMSKeyId=self.kms_key_id)
        try:
            result = self.client.put_object(**params)
        except ClientError as exc:
            if exc.response["Error"]["Code"] not in {"412", "PreconditionFailed"}:
                raise HTTPException(503, "Object storage write unavailable") from exc
            result = self._call(self.client.head_object, {"Bucket": self.bucket, "Key": key})
            if result.get("Metadata", {}).get("sha256") != digest.hexdigest() or result.get(
                "ContentLength"
            ) != len(content):
                raise HTTPException(409, "Object already exists with different content") from exc
        except BotoCoreError as exc:
            raise HTTPException(503, "Object storage write unavailable") from exc
        return {
            "bucket": self.bucket,
            "key": key,
            "version_id": result.get("VersionId"),
            "sha256": digest.hexdigest(),
            "size_bytes": len(content),
        }

    def archive_json(self, key: str, content: bytes) -> ObjectReference:
        return self.put(key, gzip.compress(content, mtime=0), "application/json", encoding="gzip")

    def check(self, reference: ObjectReference) -> None:
        self._call(self.client.head_object, self._location(reference))

    def read(self, reference: ObjectReference) -> bytes:
        result = self._call(self.client.get_object, self._location(reference))
        try:
            with closing(result["Body"]) as body:
                data = body.read(reference["size_bytes"] + 1)
        except (BotoCoreError, OSError) as exc:
            raise HTTPException(503, "Object storage read unavailable") from exc
        if (
            len(data) != reference["size_bytes"]
            or hashlib.sha256(data).hexdigest() != reference["sha256"]
        ):
            raise HTTPException(503, "Object failed its integrity check")
        return data

    def delete(self, reference: ObjectReference) -> None:
        try:
            self._call(self.client.delete_object, self._location(reference))
        except HTTPException as exc:
            if exc.status_code != 404:
                raise

    def discard(self, reference: ObjectReference) -> None:
        """Best-effort cleanup after a transaction conclusively rejects an object."""
        try:
            self.delete(reference)
        except HTTPException:
            logger.warning("Could not remove an unreferenced private object")

    def _location(self, reference: ObjectReference) -> dict:
        if reference["bucket"] != self.bucket:
            raise HTTPException(503, "Object storage bucket does not match the stored reference")
        params = {"Bucket": self.bucket, "Key": reference["key"]}
        if reference["version_id"]:
            params["VersionId"] = reference["version_id"]
        return params

    @staticmethod
    def _call(method, params: dict) -> dict:
        try:
            return method(**params)
        except ClientError as exc:
            if exc.response["Error"]["Code"] in MISSING:
                raise HTTPException(404, "Stored file unavailable") from exc
            raise HTTPException(503, "Object storage unavailable") from exc
        except BotoCoreError as exc:
            raise HTTPException(503, "Object storage unavailable") from exc


def build_s3_storage(settings: "Settings") -> S3Storage | None:
    if not settings.s3_enabled:
        return None
    if not settings.s3_bucket:
        raise RuntimeError("S3_BUCKET is required when S3_ENABLED is true")
    key = settings.aws_access_key_id
    secret = settings.aws_secret_access_key
    token = settings.aws_session_token
    if bool(key) != bool(secret) or (token and not key):
        raise RuntimeError("Supply both AWS access credentials, or use the AWS credential chain")

    import boto3

    credentials = {}
    if key and secret:
        credentials = {
            "aws_access_key_id": key.get_secret_value(),
            "aws_secret_access_key": secret.get_secret_value(),
            "aws_session_token": token.get_secret_value() if token else None,
        }
    client = boto3.client(
        "s3",
        region_name=settings.aws_region or None,
        config=Config(
            connect_timeout=3,
            read_timeout=10,
            retries={"mode": "standard", "total_max_attempts": 3},
        ),
        **credentials,
    )
    return S3Storage(client, settings.s3_bucket, settings.s3_kms_key_id)


def record_reference(tables: dict, row: dict, reference: ObjectReference) -> None:
    tables.setdefault("object_references", []).append(
        {"id": row["id"], "organisation_id": row["organisation_id"], "object": reference}
    )


def object_reference(tables: dict, row_id: str) -> dict | None:
    return next(
        (item for item in tables.get("object_references", []) if item["id"] == row_id), None
    )


def require_s3(object_storage: S3Storage | None) -> S3Storage:
    if object_storage is None:
        raise HTTPException(503, "Object storage is not configured")
    return object_storage


def write_local_file(directory: Path, filename: str, content: bytes) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / filename
    fd, temporary = tempfile.mkstemp(dir=directory, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return target


def find_local_file(directory: Path, filename: str, allowed_suffixes) -> Path | None:
    path = (directory / filename).resolve()
    if path.parent != directory.resolve() or path.suffix not in allowed_suffixes:
        return None
    return path if path.is_file() else None


def stored_file_response(content: Path | bytes, *, media_type: str, filename: str) -> Response:
    headers = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}
    if isinstance(content, Path):
        return FileResponse(content, media_type=media_type, filename=filename, headers=headers)
    headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    return Response(content, media_type=media_type, headers=headers)
