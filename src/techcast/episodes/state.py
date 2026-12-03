"""Máquina de estados do episódio (RF19, RF20).

O caminho feliz é linear:

    pending → researching → scripting → synthesizing → distributing → published

Qualquer etapa (`researching` a `distributing`) pode ir para `failed`, guardando a etapa
e o erro. O reprocessamento (`retry`) volta de `failed` para a etapa que falhou, sem
refazer as anteriores. `published` é terminal.

As funções só alteram o objeto `Episode` em memória e não fazem commit. Quem grava é o
pipeline (Fase 6), que decide quando abrir e fechar a transação. Assim a máquina pode ser
testada sem banco, e uma transição inválida não deixa nada gravado pela metade: ela
levanta `InvalidTransitionError` antes de mudar qualquer campo.
"""

from techcast.episodes.models import Episode, EpisodeStage, EpisodeStatus

# Próximo estado de cada etapa no caminho feliz.
_NEXT: dict[EpisodeStatus, EpisodeStatus] = {
    EpisodeStatus.PENDING: EpisodeStatus.RESEARCHING,
    EpisodeStatus.RESEARCHING: EpisodeStatus.SCRIPTING,
    EpisodeStatus.SCRIPTING: EpisodeStatus.SYNTHESIZING,
    EpisodeStatus.SYNTHESIZING: EpisodeStatus.DISTRIBUTING,
    EpisodeStatus.DISTRIBUTING: EpisodeStatus.PUBLISHED,
}

# Estados que são etapas de trabalho: só eles podem falhar.
_STAGES = frozenset(EpisodeStatus(stage.value) for stage in EpisodeStage)


# Tabela completa das transições válidas. Serve de documentação e de checagem única:
# toda mudança de status passa por `_move`, que consulta esta tabela.
def _allowed_from(status: EpisodeStatus) -> frozenset[EpisodeStatus]:
    allowed: set[EpisodeStatus] = set()
    if status in _NEXT:
        allowed.add(_NEXT[status])  # caminho feliz
    if status in _STAGES:
        allowed.add(EpisodeStatus.FAILED)  # toda etapa pode falhar
    if status is EpisodeStatus.FAILED:
        allowed |= _STAGES  # reprocessamento volta para uma etapa
    return frozenset(allowed)


ALLOWED_TRANSITIONS: dict[EpisodeStatus, frozenset[EpisodeStatus]] = {
    status: _allowed_from(status) for status in EpisodeStatus
}


class InvalidTransitionError(ValueError):
    """Operação não permitida no status atual do episódio."""

    def __init__(self, episode: Episode, action: str) -> None:
        super().__init__(f"Não é possível {action} o episódio {episode.id} em '{episode.status}'")
        self.status = episode.status
        self.action = action


def _move(episode: Episode, target: EpisodeStatus, action: str) -> None:
    if target not in ALLOWED_TRANSITIONS[episode.status]:
        raise InvalidTransitionError(episode, action)
    episode.status = target


def start(episode: Episode) -> None:
    """Começa o pipeline: `pending` → `researching`."""
    if episode.status is not EpisodeStatus.PENDING:
        raise InvalidTransitionError(episode, "iniciar")
    _move(episode, EpisodeStatus.RESEARCHING, "iniciar")


def advance(episode: Episode) -> None:
    """Conclui a etapa atual e passa para a próxima (a última leva a `published`).

    Só vale numa etapa: `pending` usa `start`, `failed` usa `retry`, e `published` não
    tem próximo.
    """
    if episode.status not in _STAGES:
        raise InvalidTransitionError(episode, "avançar")
    _move(episode, _NEXT[episode.status], "avançar")


def fail(episode: Episode, error: str) -> None:
    """Marca a falha na etapa atual, guardando a etapa e a mensagem de erro."""
    stage = episode.status
    _move(episode, EpisodeStatus.FAILED, "marcar falha em")
    episode.failed_stage = EpisodeStage(stage.value)
    episode.error_message = error


def retry(episode: Episode) -> None:
    """Reprocessa: `failed` → a etapa que falhou. Limpa a etapa e o erro, que só têm
    valor enquanto o episódio está em `failed` (o histórico fica nos logs)."""
    if episode.status is not EpisodeStatus.FAILED or episode.failed_stage is None:
        raise InvalidTransitionError(episode, "reprocessar")
    _move(episode, EpisodeStatus(episode.failed_stage.value), "reprocessar")
    episode.failed_stage = None
    episode.error_message = None
