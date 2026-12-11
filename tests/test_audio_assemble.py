"""`assemble_mp3` (ffmpeg). Os testes com ffmpeg real são pulados se ele não existir."""

import json
import shutil
import subprocess

import pytest

from techcast.audio.assemble import AudioAssemblyError, assemble_mp3

needs_ffmpeg = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe não instalados (sudo apt install ffmpeg); teste de montagem real pulado",
)


def tone(seconds: float, ext: str = "mp3", freq: int = 440) -> bytes:
    """Gera um trecho de áudio estéreo de 44,1 kHz, bem diferente da saída esperada."""
    result = subprocess.run(
        [
            "ffmpeg", "-v", "error", "-f", "lavfi",
            "-i", f"sine=frequency={freq}:duration={seconds}:sample_rate=44100",
            "-ac", "2", "-f", ext, "pipe:1",
        ],
        capture_output=True,
        check=True,
    )  # fmt: skip
    return result.stdout


def probe(data: bytes, tmp_path) -> dict:
    path = tmp_path / "out.mp3"
    path.write_bytes(data)
    out = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries",
            "stream=codec_name,channels,sample_rate,bit_rate:format=duration,format_name",
            "-of", "json", str(path),
        ],
        capture_output=True,
        check=True,
        text=True,
    )  # fmt: skip
    return json.loads(out.stdout)


def test_missing_ffmpeg_raises_assembly_error():
    with pytest.raises(AudioAssemblyError):
        assemble_mp3(
            [b"a", b"b"],
            "mp3",
            bitrate_kbps=64,
            sample_rate=24000,
            ffmpeg_bin="/nao/existe/ffmpeg-inexistente",
        )


@needs_ffmpeg
def test_invalid_audio_raises_assembly_error_with_stderr():
    with pytest.raises(AudioAssemblyError) as info:
        assemble_mp3([b"isto nao e audio"], "mp3", bitrate_kbps=64, sample_rate=24000)
    assert str(info.value)


@needs_ffmpeg
def test_empty_parts_list_raises_assembly_error():
    with pytest.raises(AudioAssemblyError):
        assemble_mp3([], "mp3", bitrate_kbps=64, sample_rate=24000)


@needs_ffmpeg
def test_joins_parts_into_single_mono_mp3_with_configured_bitrate_and_rate(tmp_path):
    parts = [tone(1.0), tone(1.5, freq=880), tone(0.5)]

    mp3 = assemble_mp3(parts, "mp3", bitrate_kbps=64, sample_rate=24000)

    info = probe(mp3, tmp_path)
    stream = info["streams"][0]
    assert stream["codec_name"] == "mp3"
    assert stream["channels"] == 1
    assert int(stream["sample_rate"]) == 24000
    assert 60_000 <= int(stream["bit_rate"]) <= 68_000
    assert 2.8 <= float(info["format"]["duration"]) <= 3.4


@needs_ffmpeg
def test_other_bitrate_and_sample_rate(tmp_path):
    mp3 = assemble_mp3([tone(1.0)], "mp3", bitrate_kbps=96, sample_rate=44100)

    stream = probe(mp3, tmp_path)["streams"][0]
    assert int(stream["sample_rate"]) == 44100
    assert 90_000 <= int(stream["bit_rate"]) <= 102_000


@needs_ffmpeg
def test_accepts_wav_input(tmp_path):
    parts = [tone(1.0, ext="wav"), tone(1.0, ext="wav")]

    mp3 = assemble_mp3(parts, "wav", bitrate_kbps=64, sample_rate=24000)

    info = probe(mp3, tmp_path)
    assert info["streams"][0]["codec_name"] == "mp3"
    assert 1.8 <= float(info["format"]["duration"]) <= 2.4


def test_non_executable_file_raises_assembly_error(tmp_path):
    fake_bin = tmp_path / "ffmpeg"
    fake_bin.write_text("#!/bin/sh\n")
    fake_bin.chmod(0o644)  # sem permissão de execução -> PermissionError
    with pytest.raises(AudioAssemblyError):
        assemble_mp3([b"a"], "mp3", bitrate_kbps=64, sample_rate=24000, ffmpeg_bin=str(fake_bin))


def test_directory_as_ffmpeg_raises_assembly_error(tmp_path):
    with pytest.raises(AudioAssemblyError):
        assemble_mp3([b"a"], "mp3", bitrate_kbps=64, sample_rate=24000, ffmpeg_bin=str(tmp_path))
