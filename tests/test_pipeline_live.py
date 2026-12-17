"""Teste manual da Fase 6 (fora da suíte padrão): `pytest -m live tests/test_pipeline_live.py`.

Exige GEMINI_API_KEY, rede e ffmpeg. Roda a CLI com os provedores reais e o Telegram
desligado (sem distribuidores): o episódio deve ficar `published`, sem entregas e com MP3.
Os tokens de entrada da curadoria (esperado: perto de 40 mil) saem nos logs JSON; anote-os
no relatório da fase.
"""

import os
import subprocess

import pytest

from techcast.config import Settings

pytestmark = pytest.mark.live


# `Settings` lê também o `.env` (onde o dono guarda a chave), não só o ambiente.
@pytest.mark.skipif(Settings().gemini_api_key is None, reason="sem GEMINI_API_KEY")
def test_manual_episode_with_real_providers(tmp_path):
    env = {
        **os.environ,
        "SCHEDULER_ENABLED": "false",
        "DATABASE_URL": f"sqlite:///{tmp_path / 'live.db'}",
        "AUDIO_DIR": str(tmp_path / "audio"),
        "LOCKS_DIR": str(tmp_path / "locks"),
    }
    subprocess.run(["uv", "run", "alembic", "upgrade", "head"], env=env, check=True)

    result = subprocess.run(
        ["uv", "run", "techcast", "episode", "run", "--manual"],
        env=env,
        capture_output=True,
        text=True,
        timeout=1800,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "published" in result.stdout
    assert list((tmp_path / "audio").glob("*.mp3"))
