"""File storage: the local backend on disk, the S3 backend against botocore's Stubber."""

import io

import boto3
import pytest
from botocore.response import StreamingBody
from botocore.stub import Stubber

from app.modules.integrations.file_storage import (
    LocalFileStorage,
    S3FileStorage,
    StorageError,
    StoredFileNotFound,
    check_key,
    get_file_storage,
)


def test_local_storage_round_trip(tmp_path):
    storage = LocalFileStorage(tmp_path)
    storage.put("agencies/a1/resumes/r1", b"%PDF-1.4 data", "application/pdf")
    assert storage.get("agencies/a1/resumes/r1") == b"%PDF-1.4 data"
    assert not list(tmp_path.rglob(".upload-*"))  # the temp file was renamed into place
    storage.delete("agencies/a1/resumes/r1")
    with pytest.raises(StoredFileNotFound):
        storage.get("agencies/a1/resumes/r1")
    storage.delete("agencies/a1/resumes/r1")  # deleting twice is fine


@pytest.mark.parametrize(
    "key", ["../etc/passwd", "agencies/../../x", "/abs/path", "a//b", r"a/b\c", "a/b c", ""]
)
def test_keys_cannot_escape_the_storage_root(tmp_path, key):
    with pytest.raises(ValueError):
        LocalFileStorage(tmp_path).put(key, b"x", "text/plain")
    with pytest.raises(ValueError):
        check_key(key)


def _s3() -> tuple[S3FileStorage, Stubber]:
    client = boto3.client(
        "s3", region_name="us-east-1", aws_access_key_id="k", aws_secret_access_key="s"
    )
    return S3FileStorage(client, "resumes-bucket"), Stubber(client)


def test_s3_put_encrypts_and_get_reads_the_body():
    storage, stub = _s3()
    stub.add_response(
        "put_object",
        {},
        {
            "Bucket": "resumes-bucket",
            "Key": "agencies/a1/resumes/r1",
            "Body": b"data",
            "ContentType": "application/pdf",
            "ServerSideEncryption": "AES256",
        },
    )
    stub.add_response(
        "get_object",
        {"Body": StreamingBody(io.BytesIO(b"data"), 4)},
        {"Bucket": "resumes-bucket", "Key": "agencies/a1/resumes/r1"},
    )
    with stub:
        storage.put("agencies/a1/resumes/r1", b"data", "application/pdf")
        assert storage.get("agencies/a1/resumes/r1") == b"data"


def test_s3_errors_are_classified():
    storage, stub = _s3()
    stub.add_client_error("get_object", service_error_code="NoSuchKey", http_status_code=404)
    stub.add_client_error("get_object", service_error_code="SlowDown", http_status_code=503)
    stub.add_client_error("put_object", service_error_code="InternalError", http_status_code=500)
    with stub:
        with pytest.raises(StoredFileNotFound):
            storage.get("agencies/a1/resumes/r1")
        with pytest.raises(StorageError):
            storage.get("agencies/a1/resumes/r1")
        with pytest.raises(StorageError):
            storage.put("agencies/a1/resumes/r1", b"x", "application/pdf")


def test_the_backend_follows_settings(configure, tmp_path):
    configure(storage_backend="local", storage_local_dir=str(tmp_path))
    assert isinstance(get_file_storage(), LocalFileStorage)
    configure(storage_backend="s3", s3_bucket="b", s3_region="us-east-1")
    assert isinstance(get_file_storage(), S3FileStorage)
