"""Trava de execução por episódio, em arquivo (P2, ADR 0008).

Impede que dois processos (ou duas threads) rodem o mesmo episódio ao mesmo tempo, por
exemplo o agendador e um `techcast episode retry` manual.
"""

import fcntl
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


class EpisodeBusyError(Exception):
    """O episódio já está sendo processado por outra execução."""


@contextmanager
def episode_lock(locks_dir: Path, episode_id: int) -> Iterator[None]:
    """Segura a trava do episódio durante o bloco `with`.

    Usa `flock` (trava consultiva do SO) em `<locks_dir>/episode-<id>.lock`. Sem esperar
    (`LOCK_NB`): se está travado, levanta `EpisodeBusyError` na hora. O arquivo nunca é
    apagado: apagá-lo abriria uma corrida (um processo trava o arquivo antigo e outro cria
    e trava um novo). Se o processo morrer, o SO solta a trava sozinho.
    """
    locks_dir = Path(locks_dir)
    locks_dir.mkdir(parents=True, exist_ok=True)
    path = locks_dir / f"episode-{episode_id}.lock"
    # Abre um descritor próprio a cada chamada: o `flock` é por "descrição de arquivo
    # aberto", então duas threads do mesmo processo também se excluem.
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise EpisodeBusyError(f"Episódio {episode_id} já está em execução") from None
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)
