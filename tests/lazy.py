"""Import preguiçoso de módulos que ainda não existem (TDD da Fase 6).

`lazy("techcast.episodes.periods")` devolve um objeto que só importa o módulo no primeiro
acesso a um atributo, ou seja, dentro do teste. Assim, enquanto o módulo não existe, cada
teste falha sozinho com `ModuleNotFoundError`, e a coleta do pytest (e a suíte inteira)
não é derrubada por um import no topo do arquivo. Depois da implementação, funciona como
um `import` normal.
"""

import importlib
from typing import Any


class _LazyModule:
    def __init__(self, name: str) -> None:
        self._name = name

    def __getattr__(self, attr: str) -> Any:
        return getattr(importlib.import_module(self._name), attr)


def lazy(name: str) -> Any:
    return _LazyModule(name)
