# TechCast

Podcast gerado por IA sobre as principais notícias da área tech, toda semana, em português brasileiro.

## Requisitos

- Python 3.12 e [`uv`](https://docs.astral.sh/uv/)
- `ffmpeg` (com `ffprobe`), para montar o MP3 a partir da Fase 5: `sudo apt install ffmpeg`

O `ffmpeg` junta as partes do áudio num MP3 único. Sem ele, a etapa de áudio falha com `AudioAssemblyError`; se o binário não estiver no `PATH`, aponte `FFMPEG_BIN`. O TTS usa o `edge-tts` (licença LGPL-3.0, usado como biblioteca, sem modificá-la; sem chave de API, mas precisa de internet).

Variáveis de áudio (todas opcionais, padrões em `.env.example`): `TTS_PROVIDER`, `TTS_VOICE`, `TTS_MAX_CHARS`, `TTS_TIMEOUT`, `TTS_MAX_ATTEMPTS`, `TTS_RETRY_WAIT`, `AUDIO_BITRATE_KBPS`, `AUDIO_SAMPLE_RATE`, `AUDIO_SOFT_LIMIT_MB`, `AUDIO_HARD_LIMIT_MB`, `FFMPEG_BIN`, `AUDIO_DIR`. Teste com serviços reais: `uv run pytest -m live tests/test_audio_live.py -s`.

```bash
uv sync
cp .env.example .env        # preencha as chaves
uv run alembic upgrade head
uv run pytest
```

## Como o projeto é desenvolvido

O plano inteiro está numa spec só: [`docs/specs/001-mvp-podcast-semanal.md`](docs/specs/001-mvp-podcast-semanal.md). Ela é executada fase a fase pelo fluxo de agentes do Claude Code:

1. `/planejar 001 <o que decidir>`: fecha as decisões em aberto da spec, conversando com o dono.
2. `/executar docs/specs/001-mvp-podcast-semanal.md [fase N] [sem-pausas]`: testes, implementação, revisão, commit e push de cada fase.

Relatórios de cada fase em [`docs/relatorios/001/`](docs/relatorios/001/). Regras para os agentes em [`.claude/CLAUDE.md`](.claude/CLAUDE.md).
