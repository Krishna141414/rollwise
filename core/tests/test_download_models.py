import hashlib
import io

import pytest
from django.core.management import CommandError, call_command

from core.management.commands import download_models


@pytest.fixture
def one_model(settings, tmp_path, monkeypatch):
    settings.PRIVATE_DIR = tmp_path
    monkeypatch.setattr(download_models, "MODELS", {"a/model.onnx": hashlib.sha256(b"good").hexdigest()})
    return tmp_path / "models" / "model.onnx"


def serve(monkeypatch, content):
    monkeypatch.setattr(download_models, "urlopen", lambda *args, **kwargs: io.BytesIO(content))


def test_file_with_the_right_hash_is_kept(one_model, monkeypatch):
    serve(monkeypatch, b"good")
    call_command("download_models")
    assert one_model.read_bytes() == b"good"


def test_file_with_the_wrong_hash_is_deleted(one_model, monkeypatch):
    serve(monkeypatch, b"tampered")
    with pytest.raises(CommandError, match="wrong SHA-256"):
        call_command("download_models")
    assert not one_model.exists()


def test_failed_download_leaves_nothing_behind(one_model, monkeypatch):
    def fail(*args, **kwargs):
        raise OSError("no network")

    monkeypatch.setattr(download_models, "urlopen", fail)
    with pytest.raises(CommandError, match="Could not download"):
        call_command("download_models")
    assert list(one_model.parent.iterdir()) == []
