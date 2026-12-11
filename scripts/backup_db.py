"""Backup online do banco SQLite, com rodízio de cópias.

Usa a API de backup do módulo `sqlite3` (a mesma do comando `.backup` do CLI): a cópia é
consistente mesmo com o banco em uso, ao contrário de copiar o arquivo com `cp`. Só usa a
biblioteca padrão, então roda dentro do container sem instalar nada.

Uso (no host, via cron):  docker compose exec -T app python /app/scripts/backup_db.py
Lê DATABASE_URL do ambiente; grava em <pasta do banco>/backups/ e mantém as KEEP mais novas.
"""

import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

KEEP = 7
PREFIX = "techcast-"


def db_path_from_url(url: str) -> Path:
    prefix = "sqlite:///"
    if not url.startswith(prefix):
        raise SystemExit(f"DATABASE_URL não é SQLite: {url!r}")
    return Path(url[len(prefix) :])


def backup(db_path: Path, keep: int = KEEP) -> Path:
    if not db_path.is_file():
        raise SystemExit(f"banco não encontrado: {db_path}")
    out_dir = db_path.parent / "backups"
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"{PREFIX}{datetime.now():%Y%m%d-%H%M%S}.db"
    tmp = target.with_suffix(".db.tmp")

    source = sqlite3.connect(db_path)
    dest = sqlite3.connect(tmp)
    try:
        source.backup(dest)
        if dest.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise SystemExit("cópia corrompida (integrity_check falhou)")
    finally:
        dest.close()
        source.close()
    tmp.replace(target)  # só aparece com o nome final se estiver completa

    for old in sorted(out_dir.glob(f"{PREFIX}*.db"))[:-keep]:
        old.unlink()
    return target


def main() -> int:
    url = os.environ.get("DATABASE_URL", "sqlite:///./data/techcast.db")
    print(f"backup criado: {backup(db_path_from_url(url))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
