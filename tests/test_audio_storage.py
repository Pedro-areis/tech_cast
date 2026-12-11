"""`LocalAudioStorage` (RF17) e `audio_key`."""

from datetime import UTC, datetime
from pathlib import Path

import pytest

from techcast.audio.storage import AudioStorage, LocalAudioStorage, audio_key
from techcast.episodes.models import Episode


def test_creates_missing_directory(tmp_path):
    base = tmp_path / "a" / "b"
    LocalAudioStorage(base)
    assert base.is_dir()


def test_save_load_exists(tmp_path):
    storage = LocalAudioStorage(tmp_path)
    assert isinstance(storage, AudioStorage)
    assert storage.exists("techcast-2026-W46.mp3") is False

    where = storage.save("techcast-2026-W46.mp3", b"abc")

    assert storage.exists("techcast-2026-W46.mp3") is True
    assert storage.load("techcast-2026-W46.mp3") == b"abc"
    assert (tmp_path / "techcast-2026-W46.mp3").read_bytes() == b"abc"
    assert "techcast-2026-W46.mp3" in where


def test_save_overwrites(tmp_path):
    storage = LocalAudioStorage(tmp_path)
    storage.save("a.mp3", b"old")
    storage.save("a.mp3", b"new")
    assert storage.load("a.mp3") == b"new"


def test_load_missing_raises_file_not_found(tmp_path):
    with pytest.raises(FileNotFoundError):
        LocalAudioStorage(tmp_path).load("nao-existe.mp3")


@pytest.mark.parametrize("key", ["../fora.mp3", "a/b.mp3", "a\\b.mp3", "..", "/etc/passwd"])
def test_path_traversal_is_refused(tmp_path, key):
    storage = LocalAudioStorage(tmp_path / "audio")
    with pytest.raises(ValueError):
        storage.save(key, b"x")
    with pytest.raises(ValueError):
        storage.load(key)
    with pytest.raises(ValueError):
        storage.exists(key)
    assert not (tmp_path / "fora.mp3").exists()


def test_audio_key_for_scheduled_and_manual_episodes():
    when = datetime(2026, 11, 9, tzinfo=UTC)
    scheduled = Episode(period_key="2026-W46", period_start=when, period_end=when)
    manual = Episode(id=7, period_key=None, period_start=when, period_end=when)

    assert audio_key(scheduled) == "techcast-2026-W46.mp3"
    assert audio_key(manual) == "techcast-manual-7.mp3"


@pytest.mark.parametrize("key", [".", "", ".oculto", ".tmp", " "])
def test_dot_empty_and_hidden_keys_are_refused(tmp_path, key):
    storage = LocalAudioStorage(tmp_path / "audio")
    for call in (
        lambda: storage.save(key, b"x"),
        lambda: storage.load(key),
        lambda: storage.exists(key),
    ):
        with pytest.raises(ValueError):
            call()
    assert list(tmp_path.glob("*.tmp")) == []


def test_failed_write_removes_partial_tmp(tmp_path, monkeypatch):
    storage = LocalAudioStorage(tmp_path / "audio")
    original = Path.write_bytes

    def partial_write(self, data):
        original(self, data[:1])
        raise OSError("disco cheio")

    monkeypatch.setattr(Path, "write_bytes", partial_write)
    with pytest.raises(OSError):
        storage.save("a.mp3", b"abc")
    assert list((tmp_path / "audio").iterdir()) == []
