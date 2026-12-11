"""Curadoria e roteiro: das notícias da semana a um roteiro validado (RF09 a RF13).

Fluxo de `generate(items, llm, ...)`:

1. **Curadoria** (chamada 1): todas as notícias vão no prompt; o LLM devolve as pautas
   (título, categoria, se é rumor e os ids das notícias de cada uma).
2. **Roteiro** (chamada 2): só as notícias das pautas escolhidas vão no prompt; o LLM
   devolve as seções do roteiro, cada pauta citada pelo número.

Cada chamada passa por `_ask`, que valida a resposta em duas camadas: o modelo Pydantic
(formato) e uma checagem com o contexto (ids existentes, palavras, toda pauta coberta,
trecho copiado). Se a resposta for recusada, `_ask` chama de novo, anexando ao prompt os
motivos da recusa, até `invalid_output_retries` vezes; depois levanta
`ScriptGenerationError`.

Este módulo não conhece o banco: recebe `SourceItem` e devolve `GenerationResult`.
Gravar o resultado e marcar o status do episódio é papel de `stage.py`.
"""

import logging
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Self

from pydantic import BaseModel, ValidationError

from techcast.config import Settings
from techcast.content.llm import LLMProvider, LLMResponse
from techcast.content.prompts import curation_prompt, format_period, retry_note, script_prompt
from techcast.content.schemas import (
    CuratedStory,
    Curation,
    Script,
    SectionKind,
    SourceItem,
)

logger = logging.getLogger(__name__)

# Uma sequência de tantas palavras iguais às de uma matéria conta como cópia. Nomes
# próprios e expressões comuns raramente chegam a 12 palavras; uma frase copiada, sim.
COPY_MIN_WORDS = 12
_WORD_RE = re.compile(r"\w+")


class ScriptGenerationError(Exception):
    """A curadoria ou o roteiro não produziram uma resposta válida dentro do limite de
    tentativas. `responses` guarda todas as chamadas feitas (para contar os tokens)."""

    def __init__(self, message: str, responses: Sequence[LLMResponse] = ()) -> None:
        super().__init__(message)
        self.responses = list(responses)


@dataclass(frozen=True)
class GenerationOptions:
    min_words: int = 1500
    max_words: int = 2250
    invalid_output_retries: int = 2

    @classmethod
    def from_settings(cls, settings: Settings) -> Self:
        return cls(
            min_words=settings.script_min_words,
            max_words=settings.script_max_words,
            invalid_output_retries=settings.llm_invalid_output_retries,
        )

    @property
    def target_words(self) -> tuple[int, int]:
        """Faixa pedida ao LLM, mais estreita que a aceita, para sobrar margem: com
        1.500 a 2.250 aceitos, pede 1.800 a 2.100."""
        span = self.max_words - self.min_words
        return self.min_words + round(span * 0.4), self.max_words - round(span * 0.2)


@dataclass
class GenerationResult:
    """`stories` está na ordem em que as pautas aparecem no roteiro, e os
    `story_numbers` do `script` apontam para essa ordem (1 = `stories[0]`)."""

    stories: list[CuratedStory]
    script: Script
    responses: list[LLMResponse] = field(default_factory=list)

    @property
    def input_tokens(self) -> int:
        return sum(r.input_tokens for r in self.responses)

    @property
    def output_tokens(self) -> int:
        return sum(r.output_tokens for r in self.responses)


def generate(
    items: Sequence[SourceItem],
    llm: LLMProvider,
    *,
    period_start: datetime,
    period_end: datetime,
    options: GenerationOptions | None = None,
    log_extra: dict[str, Any] | None = None,
) -> GenerationResult:
    """Faz a curadoria e o roteiro. Levanta `ScriptGenerationError` se uma das etapas
    esgotar as tentativas, e deixa passar o `LLMError` do provedor (que já tentou de
    novo por conta própria)."""
    options = options or GenerationOptions()
    log_extra = log_extra or {}
    if not items:
        raise ScriptGenerationError("nenhuma notícia no período para a curadoria")
    items_by_id = {item.id: item for item in items}
    responses: list[LLMResponse] = []

    stories = _ask(
        llm,
        curation_prompt(items),
        Curation,
        lambda curation: _clean_curation(curation, items_by_id, log_extra),
        step="curadoria",
        options=options,
        responses=responses,
        log_extra=log_extra,
    )

    target_min, target_max = options.target_words
    sources_text = [f"{i.title} {i.summary}" for s in stories for i in _items(s, items_by_id)]
    script = _ask(
        llm,
        script_prompt(
            stories,
            items_by_id,
            period=format_period(period_start, period_end),
            min_words=target_min,
            max_words=target_max,
        ),
        Script,
        lambda script: _check_script(script, len(stories), sources_text, options),
        step="roteiro",
        options=options,
        responses=responses,
        log_extra=log_extra,
    )

    ordered_stories, script = _order_by_script(stories, script)
    return GenerationResult(stories=ordered_stories, script=script, responses=responses)


def _ask[ParsedT: BaseModel, ResultT](
    llm: LLMProvider,
    prompt: str,
    model: type[ParsedT],
    check: Callable[[ParsedT], tuple[ResultT, list[str]]],
    *,
    step: str,
    options: GenerationOptions,
    responses: list[LLMResponse],
    log_extra: dict[str, Any],
) -> ResultT:
    """Chama o LLM até ter uma resposta válida. `check` devolve o valor final e a
    lista de problemas (vazia = aceito).

    `[ParsedT: BaseModel, ResultT]` são parâmetros de tipo (genéricos, Python 3.12):
    dizem que `check` recebe o mesmo modelo passado em `model` e que a função devolve
    o que `check` devolver. Não mudam a execução; documentam e ajudam o editor.
    """
    schema = model.model_json_schema()
    attempts = options.invalid_output_retries + 1
    problems: list[str] = []
    for attempt in range(1, attempts + 1):
        full_prompt = prompt + retry_note(problems) if problems else prompt
        response = llm.complete(full_prompt, json_schema=schema)
        responses.append(response)
        try:
            parsed = model.model_validate_json(response.text)
        except ValidationError as exc:
            problems = _describe_validation_error(exc)
        else:
            value, problems = check(parsed)
            if not problems:
                logger.info(
                    f"resposta do LLM aceita ({step})",
                    extra={
                        **log_extra,
                        "step": step,
                        "attempt": attempt,
                        "model": response.model,
                        "input_tokens": response.input_tokens,
                        "output_tokens": response.output_tokens,
                    },
                )
                return value
        logger.warning(
            f"resposta do LLM recusada ({step})",
            extra={**log_extra, "step": step, "attempt": attempt, "problems": problems},
        )
    raise ScriptGenerationError(
        f"{step}: resposta inválida em {attempts} tentativas: " + "; ".join(problems)[:500],
        responses,
    )


def _describe_validation_error(exc: ValidationError) -> list[str]:
    """Transforma o erro do Pydantic em frases curtas, para o log e para o prompt."""
    problems = []
    for error in exc.errors()[:5]:
        location = ".".join(str(part) for part in error["loc"])
        problems.append(f"{location}: {error['msg']}" if location else error["msg"])
    return problems or ["JSON inválido"]


def _items(story: CuratedStory, items_by_id: dict[int, SourceItem]) -> list[SourceItem]:
    return [items_by_id[i] for i in story.item_ids]


def _clean_curation(
    curation: Curation, items_by_id: dict[int, SourceItem], log_extra: dict[str, Any]
) -> tuple[list[CuratedStory], list[str]]:
    """Tira ids inexistentes e ids repetidos entre pautas (uma notícia fica em uma só
    pauta por episódio, decisão da Fase 2), e descarta pautas que ficarem vazias.

    É tolerante de propósito: um id inventado custa só aquele id, e não uma nova
    chamada. Só recusa se nenhuma pauta sobrar.
    """
    used: set[int] = set()
    stories: list[CuratedStory] = []
    dropped_ids = 0
    for story in curation.stories:
        ids = []
        for item_id in story.item_ids:
            if item_id in items_by_id and item_id not in used:
                ids.append(item_id)
                used.add(item_id)
            else:
                dropped_ids += 1
        if ids:
            stories.append(story.model_copy(update={"item_ids": ids}))
    if dropped_ids or len(stories) < len(curation.stories):
        logger.warning(
            "curadoria com ids inválidos ou repetidos descartados",
            extra={
                **log_extra,
                "dropped_ids": dropped_ids,
                "dropped_stories": len(curation.stories) - len(stories),
            },
        )
    if not stories:
        return [], ["nenhuma pauta usa ids que existem na lista de notícias"]
    return stories, []


def _check_script(
    script: Script, story_count: int, sources_text: Sequence[str], options: GenerationOptions
) -> tuple[Script, list[str]]:
    problems: list[str] = []
    sections = script.sections
    if sections[0].kind is not SectionKind.OPENING:
        problems.append("a primeira seção precisa ser a abertura (kind = opening)")
    if sections[-1].kind is not SectionKind.CLOSING:
        problems.append("a última seção precisa ser o encerramento (kind = closing)")
    if any(s.kind is not SectionKind.STORY for s in sections[1:-1]):
        problems.append("entre a abertura e o encerramento só pode haver seções de pauta")

    covered: set[int] = set()
    for section in sections:
        if section.kind is not SectionKind.STORY:
            continue
        if not section.story_numbers:
            problems.append(f"a seção '{section.heading}' não indica a pauta (story_numbers)")
        invalid = [n for n in section.story_numbers if not 1 <= n <= story_count]
        if invalid:
            problems.append(f"a seção '{section.heading}' cita pautas que não existem: {invalid}")
        covered.update(n for n in section.story_numbers if 1 <= n <= story_count)
    missing = sorted(set(range(1, story_count + 1)) - covered)
    if missing:
        problems.append(f"pautas sem seção no roteiro: {missing}")

    # RF13: tamanho. A regra "toda pauta tem fonte" já vale pela curadoria (cada pauta
    # tem ao menos uma notícia) somada à cobertura acima.
    words = script.word_count
    if not options.min_words <= words <= options.max_words:
        target_min, target_max = options.target_words
        problems.append(
            f"o roteiro tem {words} palavras; precisa ter entre {target_min} e {target_max}"
        )

    for passage in _copied_passages(" ".join(s.text for s in sections), sources_text)[:2]:
        problems.append(f"trecho copiado de uma matéria, reescreva: '{passage}'")
    return script, problems


def _copied_passages(text: str, sources: Sequence[str]) -> list[str]:
    """Sequências de `COPY_MIN_WORDS` palavras do roteiro que aparecem iguais (sem
    diferenciar maiúsculas e pontuação) no título ou no resumo de alguma notícia."""
    source_windows: set[tuple[str, ...]] = set()
    for source in sources:
        words = _WORD_RE.findall(source.lower())
        for start in range(len(words) - COPY_MIN_WORDS + 1):
            source_windows.add(tuple(words[start : start + COPY_MIN_WORDS]))
    words = _WORD_RE.findall(text.lower())
    found: list[str] = []
    start = 0
    while start <= len(words) - COPY_MIN_WORDS:
        window = tuple(words[start : start + COPY_MIN_WORDS])
        if window in source_windows:
            found.append(" ".join(window))
            start += COPY_MIN_WORDS  # não relata a mesma cópia várias vezes
        else:
            start += 1
    return found


def _order_by_script(
    stories: list[CuratedStory], script: Script
) -> tuple[list[CuratedStory], Script]:
    """Põe as pautas na ordem em que o roteiro as trata e renumera os `story_numbers`
    do roteiro para essa ordem. Assim `Story.position` no banco é a ordem de fala, e o
    número guardado no roteiro bate com ela."""
    new_number: dict[int, int] = {}
    for section in script.sections:
        if section.kind is not SectionKind.STORY:
            continue
        for number in section.story_numbers:
            new_number.setdefault(number, len(new_number) + 1)
    ordered = [stories[old - 1] for old in sorted(new_number, key=new_number.get)]
    sections = [
        section.model_copy(
            update={
                "story_numbers": [new_number[n] for n in section.story_numbers if n in new_number]
            }
        )
        for section in script.sections
    ]
    return ordered, script.model_copy(update={"sections": sections})
