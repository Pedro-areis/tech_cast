"""Configuração da aplicação, lida de variáveis de ambiente (e do arquivo .env).

`pydantic-settings` lê as variáveis, converte para o tipo declarado e valida.
Se algo estiver errado (ex.: um número inválido), a aplicação falha ao subir,
em vez de falhar no meio de uma execução.
"""

from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Cada campo corresponde a uma variável de ambiente de mesmo nome (sem
    # diferenciar maiúsculas): `database_url` <- `DATABASE_URL`.
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "sqlite:///./data/techcast.db"
    audio_dir: str = "./data/audio"
    log_level: str = "INFO"

    # Pesquisa de notícias (Fase 3). A lista de feeds fica num arquivo TOML, e não no
    # código, para poder ser revisada sem deploy de código novo (RF08, ADR 0003).
    news_feeds_file: str = "./config/feeds.toml"
    # Tamanho máximo do resumo de cada notícia. Alguns feeds (Canaltech) trazem a
    # matéria inteira, e o limite de entrada do LLM é o gargalo da curadoria.
    news_summary_max_chars: int = Field(default=500, gt=0)
    # Tempo máximo, em segundos, para baixar cada feed.
    news_fetch_timeout: float = Field(default=20.0, gt=0)

    # LLM (Fase 4, ADR 0004 e 0006). `SecretStr` guarda a chave sem mostrá-la: num
    # `print(settings)` ou num log ela aparece como `**********`; o valor real só sai
    # com `.get_secret_value()`, no momento da chamada. Sem chave, a aplicação sobe
    # (os testes não precisam dela), e a falta só é acusada ao montar o provedor.
    gemini_api_key: SecretStr | None = None
    llm_model: str = "gemini-3.5-flash"
    # Modelo de reserva, usado quando o principal esgota as tentativas. Vazio = sem reserva.
    llm_fallback_model: str = ""
    # Tempo máximo de uma chamada, em segundos. O roteiro levou até 82 s no spike.
    llm_timeout: float = Field(default=180.0, gt=0)
    # Tentativas por chamada em erros passageiros (503, 429, timeout), e a espera base
    # entre elas, em segundos (dobra a cada tentativa: 15, 30, 60...).
    llm_max_attempts: int = Field(default=4, ge=1)
    llm_retry_wait: float = Field(default=15.0, ge=0)
    # Novas tentativas quando a resposta chega mas é inválida (JSON quebrado, roteiro
    # curto demais, sem fonte...). 2 novas tentativas = até 3 chamadas por etapa.
    llm_invalid_output_retries: int = Field(default=2, ge=0)

    # Roteiro (RF13): ~1.500 a ~2.250 palavras, 10 a 15 min de áudio.
    script_min_words: int = Field(default=1500, gt=0)
    script_max_words: int = Field(default=2250, gt=0)


@lru_cache
def get_settings() -> Settings:
    """Devolve sempre a mesma instância (cache), para ler o ambiente uma vez só."""
    return Settings()
