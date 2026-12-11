"""Junta as partes de áudio num único MP3 mono com o ffmpeg."""

import subprocess
import tempfile
from pathlib import Path


class AudioAssemblyError(Exception):
    """O ffmpeg não existe, falhou ou não recebeu áudio."""


def assemble_mp3(
    parts: list[bytes],
    input_extension: str,
    *,
    bitrate_kbps: int,
    sample_rate: int,
    ffmpeg_bin: str = "ffmpeg",
    timeout: float = 600,
) -> bytes:
    if not parts:
        raise AudioAssemblyError("nenhuma parte de áudio para montar")
    # O ffmpeg trabalha com arquivos: as partes vão para uma pasta temporária, que o
    # `with` apaga ao sair, mesmo se der erro.
    with tempfile.TemporaryDirectory(prefix="techcast-") as tmp:
        workdir = Path(tmp)
        names = []
        for index, data in enumerate(parts):
            name = f"part{index:04d}.{input_extension}"
            (workdir / name).write_bytes(data)
            names.append(name)
        # Lista do demuxer `concat`: uma linha `file '<nome>'` por parte, na ordem.
        (workdir / "list.txt").write_text("".join(f"file '{n}'\n" for n in names))
        output = workdir / "out.mp3"
        command = [
            ffmpeg_bin, "-v", "error", "-y",
            "-f", "concat", "-safe", "0", "-i", "list.txt",
            "-vn", "-ac", "1", "-ar", str(sample_rate),
            "-codec:a", "libmp3lame", "-b:a", f"{bitrate_kbps}k",
            output.name,
        ]  # fmt: skip
        try:
            result = subprocess.run(
                command, cwd=workdir, capture_output=True, timeout=timeout, check=False
            )
        except OSError as exc:
            # Inclui FileNotFoundError, PermissionError e caminho que é uma pasta.
            raise AudioAssemblyError(
                f"ffmpeg não pôde ser executado ({ffmpeg_bin!r}): {exc}"
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise AudioAssemblyError(f"ffmpeg passou de {timeout:.0f} s") from exc
        if result.returncode != 0:
            stderr = result.stderr.decode("utf-8", errors="replace").strip()
            raise AudioAssemblyError(f"ffmpeg falhou (código {result.returncode}): {stderr[-500:]}")
        if not output.exists() or output.stat().st_size == 0:
            raise AudioAssemblyError("ffmpeg não gerou o MP3")
        return output.read_bytes()
