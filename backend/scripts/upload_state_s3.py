"""Upload the local runtime JSON to a new private S3 object once."""

import argparse
import hashlib
import json
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

from app.store import validate

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def upload_state(source: Path, bucket: str, key: str, region: str, profile: str) -> str:
    payload = source.read_bytes()
    validate(json.loads(payload))
    client = boto3.Session(profile_name=profile, region_name=region).client("s3")
    try:
        client.put_object(
            Bucket=bucket,
            Key=key,
            Body=payload,
            ContentType="application/json",
            ServerSideEncryption="AES256",
            IfNoneMatch="*",
        )
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code")
        if code in {"PreconditionFailed", "ConditionalRequestConflict"}:
            raise SystemExit(f"s3://{bucket}/{key} already exists; upload refused") from exc
        raise
    response = client.get_object(Bucket=bucket, Key=key)
    body = response["Body"]
    try:
        uploaded = body.read()
    finally:
        body.close()
    if uploaded != payload:
        raise RuntimeError("Uploaded S3 object did not match the local JSON file")
    return hashlib.sha256(payload).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=BACKEND_ROOT / "data/runtime/state.json")
    parser.add_argument("--bucket", required=True)
    parser.add_argument("--key", default="acuityflow/state.json")
    parser.add_argument("--region", default="ap-south-2")
    parser.add_argument("--profile", required=True)
    args = parser.parse_args()
    digest = upload_state(args.source, args.bucket, args.key, args.region, args.profile)
    print(f"Uploaded and verified s3://{args.bucket}/{args.key} (SHA-256: {digest})")


if __name__ == "__main__":
    main()
