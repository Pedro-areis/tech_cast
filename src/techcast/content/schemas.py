"""Formato das respostas do LLM, em modelos Pydantic.

Os modelos têm dois papéis:

1. **Pedido:** `Curation.model_json_schema()` vira o `responseJsonSchema` da chamada, e o
   Gemini gera só JSON nesse formato. As `description` dos campos chegam ao modelo como
   instruções, por isso estão em português.
2. **Validação:** `Curation.model_validate_json(texto)` converte o texto em objetos e
   levanta `ValidationError` se faltar campo, sobrar lista vazia, vier uma categoria fora
   da lista etc. O esquema enviado não é garantia; a validação é.

As regras que dependem do contexto (ids que existem, palavras do roteiro, toda pauta
coberta) não cabem num modelo isolado e ficam em `generation.py`.
"""

import enum
from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel, Field


@dataclass(frozen=True)
class SourceItem:
    """Notícia como entra no prompt. `id` é um número local (1, 2, 3...) só desta
    geração: é curto (economiza tokens) e não depende dos ids do banco. Quem chama
    guarda a correspondência entre o `id` local e a notícia de verdade."""

    id: int
    title: str
    source_name: str
    published_at: datetime
    summary: str


class Category(enum.StrEnum):
    """Categorias das pautas. Os valores ficam em português porque aparecem na
    interface; o `enum` no esquema impede o modelo de inventar outras."""

    AI = "ia"
    SECURITY = "seguranca"
    MOBILE = "mobile"
    BUSINESS = "negocios"
    INFRASTRUCTURE = "infraestrutura"
    DEVELOPMENT = "desenvolvimento"
    PRODUCTS = "produtos"
    SCIENCE = "ciencia"
    CULTURE = "cultura"
    OTHER = "outra"


class CuratedStory(BaseModel):
    title: str = Field(min_length=1, max_length=200, description="Título curto, em português")
    category: Category
    is_rumor: bool = Field(
        description="true se a pauta depende de vazamento, rumor, fonte anônima ou "
        "informação ainda não confirmada"
    )
    item_ids: list[int] = Field(
        min_length=1, description="ids [n] das notícias da lista que tratam deste fato"
    )


class Curation(BaseModel):
    stories: list[CuratedStory] = Field(
        min_length=1, max_length=15, description="Pautas escolhidas, da mais para a menos relevante"
    )


class SectionKind(enum.StrEnum):
    OPENING = "opening"
    STORY = "story"
    CLOSING = "closing"


class ScriptSection(BaseModel):
    kind: SectionKind = Field(
        description="opening (abertura, a primeira seção), story (pautas) ou closing "
        "(encerramento, a última seção)"
    )
    heading: str = Field(min_length=1, max_length=200, description="Título da seção")
    text: str = Field(min_length=1, description="Texto corrido, para ser lido em voz alta")
    story_numbers: list[int] = Field(
        default_factory=list,
        description="Números das PAUTAS tratadas nesta seção; vazio na abertura e no encerramento",
    )


class Script(BaseModel):
    title: str = Field(min_length=1, max_length=200, description="Título do episódio")
    sections: list[ScriptSection] = Field(min_length=3)

    @property
    def word_count(self) -> int:
        """Palavras faladas (só o texto das seções; títulos não são lidos)."""
        return sum(len(section.text.split()) for section in self.sections)
