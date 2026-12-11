# TechCast

Podcast gerado por IA sobre as principais notícias da área tech, toda semana, em português brasileiro.

## Requisitos

- Python 3.12 e [`uv`](https://docs.astral.sh/uv/)
- `ffmpeg` (com `ffprobe`), para montar o MP3 a partir da Fase 5: `sudo apt install ffmpeg`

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
