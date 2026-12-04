import io
from pathlib import Path
from types import SimpleNamespace

import boto3
import pytest
from botocore.exceptions import ClientError

from scripts.upload_state_s3 import upload_state

SEED = Path(__file__).resolve().parents[1] / "data/seed/acuityflow_demo_8_users.json"


def test_upload_verifies_bytes_and_refuses_overwrite(monkeypatch):
    objects = {}

    def put_object(**kwargs):
        assert kwargs["IfNoneMatch"] == "*"
        assert kwargs["ServerSideEncryption"] == "AES256"
        name = (kwargs["Bucket"], kwargs["Key"])
        if name in objects:
            raise ClientError({"Error": {"Code": "PreconditionFailed"}}, "PutObject")
        objects[name] = kwargs["Body"]

    def get_object(**kwargs):
        return {"Body": io.BytesIO(objects[(kwargs["Bucket"], kwargs["Key"])])}

    client = SimpleNamespace(put_object=put_object, get_object=get_object)
    monkeypatch.setattr(boto3, "Session", lambda **kwargs: SimpleNamespace(client=lambda _: client))

    digest = upload_state(SEED, "private-bucket", "acuityflow/state.json", "ap-south-2", "demo")
    assert len(digest) == 64
    assert objects[("private-bucket", "acuityflow/state.json")] == SEED.read_bytes()
    with pytest.raises(SystemExit, match="already exists"):
        upload_state(SEED, "private-bucket", "acuityflow/state.json", "ap-south-2", "demo")
