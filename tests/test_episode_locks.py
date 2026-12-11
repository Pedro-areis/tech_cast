"""Trava de execução por arquivo (`episodes/locks.py`, ADR 0008)."""

import subprocess
import sys
import threading
import time

import pytest

from tests.lazy import lazy

locks = lazy("techcast.episodes.locks")

HOLDER = """
import fcntl, sys, time
f = open(sys.argv[1], "a+")
fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
print("locked", flush=True)
time.sleep(60)
"""


def test_creates_folder_and_leaves_the_file_on_disk(tmp_path):
    locks_dir = tmp_path / "novo" / "locks"

    with locks.episode_lock(locks_dir, 7):
        assert (locks_dir / "episode-7.lock").exists()

    assert (locks_dir / "episode-7.lock").exists()  # apagar abriria uma corrida


def test_second_acquisition_while_held_raises_immediately(tmp_path):
    with locks.episode_lock(tmp_path, 1):
        started = time.monotonic()
        with pytest.raises(locks.EpisodeBusyError):
            with locks.episode_lock(tmp_path, 1):
                pass
        assert time.monotonic() - started < 1  # sem esperar


def test_different_episodes_do_not_block_each_other(tmp_path):
    with locks.episode_lock(tmp_path, 1), locks.episode_lock(tmp_path, 2):
        pass


def test_lock_is_released_on_exit_and_after_exception(tmp_path):
    with pytest.raises(RuntimeError):
        with locks.episode_lock(tmp_path, 1):
            raise RuntimeError("falha dentro do bloco")

    with locks.episode_lock(tmp_path, 1):  # adquire de novo
        pass


def test_lock_held_by_another_thread(tmp_path):
    acquired, release = threading.Event(), threading.Event()

    def hold():
        with locks.episode_lock(tmp_path, 3):
            acquired.set()
            release.wait(10)

    thread = threading.Thread(target=hold)
    thread.start()
    try:
        assert acquired.wait(5)
        with pytest.raises(locks.EpisodeBusyError):
            with locks.episode_lock(tmp_path, 3):
                pass
    finally:
        release.set()
        thread.join(5)

    with locks.episode_lock(tmp_path, 3):
        pass


def test_lock_held_by_another_process_and_released_when_it_dies(tmp_path):
    tmp_path.mkdir(exist_ok=True)
    lock_file = tmp_path / "episode-5.lock"
    proc = subprocess.Popen(
        [sys.executable, "-c", HOLDER, str(lock_file)],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert proc.stdout.readline().strip() == "locked"
        with pytest.raises(locks.EpisodeBusyError):
            with locks.episode_lock(tmp_path, 5):
                pass
    finally:
        proc.kill()
        proc.wait(10)

    with locks.episode_lock(tmp_path, 5):  # o SO soltou a trava do processo morto
        pass
