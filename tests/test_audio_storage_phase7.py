"""`AudioStorage.size` e `LocalAudioStorage.path` (acréscimos da Fase 7, decisão 42)."""

import pytest

from techcast.audio.storage import LocalAudioStorage
from tests.fakes import InMemoryAudioStorage


@pytest.fixture
def storage(tmp_path) -> LocalAudioStorage:
    return LocalAudioStorage(tmp_path / "audio")


def test_save_returns_the_key(storage):
    assert storage.save("techcast-2026-W49.mp3", b"abc") == "techcast-2026-W49.mp3"


def test_size_is_in_bytes(storage):
    storage.save("a.mp3", b"x" * 1234)
    assert storage.size("a.mp3") == 1234


def test_size_of_missing_file_raises_file_not_found(storage):
    with pytest.raises(FileNotFoundError):
        storage.size("nao-existe.mp3")


@pytest.mark.parametrize("key", ["../x.mp3", "a/b.mp3", "..", ".oculto", "/etc/passwd"])
def test_size_and_path_reject_invalid_keys(storage, key):
    with pytest.raises(ValueError):
        storage.path(key)
    with pytest.raises((ValueError, FileNotFoundError)):
        storage.size(key)


def test_path_points_inside_base_dir_to_the_saved_file(storage, tmp_path):
    storage.save("a.mp3", b"abc")

    path = storage.path("a.mp3")

    assert path.read_bytes() == b"abc"
    assert path.parent == (tmp_path / "audio")


def test_in_memory_fake_implements_size():
    fake = InMemoryAudioStorage()
    fake.save("k.mp3", b"123")
    assert fake.size("k.mp3") == 3
