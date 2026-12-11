"""Configuração da aplicação, lida de variáveis de ambiente (e do arquivo .env).

`pydantic-settings` lê as variáveis, converte para o tipo declarado e valida.
Se algo estiver errado (ex.: um número inválido), a aplicação falha ao subir,
em vez de falhar no meio de uma execução.
"""

import re
from functools import lru_cache
from zoneinfo import ZoneInfo

from pydantic import Field, SecretStr, model_validator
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

    # Áudio (Fase 5, ADR 0002 e 0005). `TTS_PROVIDER` escolhe a implementação na factory.
    tts_provider: str = "edge"
    tts_voice: str = "pt-BR-ThalitaMultilingualNeural"
    # Tamanho máximo de cada parte enviada ao TTS (RF16).
    tts_max_chars: int = Field(default=3000, gt=0)
    # Tempo máximo, em segundos, de cada parte, e tentativas com espera inicial dobrando.
    tts_timeout: float = Field(default=60.0, gt=0)
    tts_max_attempts: int = Field(default=3, ge=1)
    tts_retry_wait: float = Field(default=5.0, ge=0)
    audio_bitrate_kbps: int = Field(default=64, gt=0)
    audio_sample_rate: int = Field(default=24000, gt=0)
    # Acima do limite "soft" só há aviso; acima do "hard" (limite do Telegram) a etapa falha.
    audio_soft_limit_mb: float = Field(default=10, gt=0)
    audio_hard_limit_mb: float = Field(default=50, gt=0)
    ffmpeg_bin: str = "ffmpeg"

    # Pipeline e agendamento (Fase 6, ADR 0007 e 0008). O agendador (APScheduler) roda
    # dentro do processo web; testes e CLI o desligam com `SCHEDULER_ENABLED=false`.
    scheduler_enabled: bool = True
    schedule_day_of_week: str = "mon"  # job semanal do episódio (D5)
    schedule_hour: int = Field(default=6, ge=0, le=23)
    schedule_minute: int = Field(default=0, ge=0, le=59)
    schedule_timezone: str = "America/Sao_Paulo"  # fuso dos jobs e do período do episódio
    # Coleta diária de notícias (D9): acumula a semana, para o episódio não depender
    # de uma única busca na segunda de manhã.
    news_collect_enabled: bool = True
    news_collect_hour: int = Field(default=23, ge=0, le=23)
    # Pré-filtro sem LLM: máximo de notícias que vão para a curadoria (~40 mil tokens).
    news_max_items: int = Field(default=450, gt=0)
    # Similaridade mínima (Jaccard, 0 a 1) entre títulos para contar "cobertura".
    news_coverage_threshold: float = Field(default=0.5, gt=0, le=1)
    # Pasta das travas de execução por episódio (arquivos .lock).
    locks_dir: str = "./data/locks"

    # Distribuição (Fase 7, ADR 0009). Sem token, o Telegram fica desligado (só o feed RSS).
    telegram_bot_token: SecretStr | None = None
    telegram_bot_username: str = ""  # sem "@"; monta o link t.me/<username>?start=<token>
    telegram_poll_seconds: int = Field(default=60, gt=0)  # intervalo do job de vínculo
    # Feed RSS (Spotify). `PUBLIC_BASE_URL` é a URL pública do servidor (sem "/" final);
    # vazio = `/feed.xml` responde 503. O e-mail do dono aparece no feed, que é público.
    public_base_url: str = ""
    podcast_title: str = "TechCast"
    podcast_description: str = "As principais notícias de tecnologia da semana."
    podcast_image_url: str = ""
    podcast_owner_name: str = ""
    podcast_owner_email: str = ""

    # Interface web (Fase 8). Senha ou segredo vazios = área do admin desligada (503).
    admin_password: SecretStr = SecretStr("")
    # Chave que assina o cookie de sessão (use um valor longo e aleatório).
    session_secret: SecretStr = SecretStr("")
    session_max_age: int = Field(default=28800, gt=0)  # segundos; 8 h
    session_https_only: bool = False  # `true` no deploy (cookie só por HTTPS)

    @model_validator(mode="after")
    def _check_schedule_settings(self) -> "Settings":
        try:
            ZoneInfo(self.schedule_timezone)
        except Exception as exc:  # ZoneInfoNotFoundError, ValueError (chave inválida)
            raise ValueError(f"SCHEDULE_TIMEZONE inválido: {self.schedule_timezone!r}") from exc
        day = r"(mon|tue|wed|thu|fri|sat|sun)"
        if not re.fullmatch(rf"{day}([,-]{day})*", self.schedule_day_of_week.strip().lower()):
            raise ValueError(
                "SCHEDULE_DAY_OF_WEEK deve usar mon, tue, wed, thu, fri, sat ou sun "
                f"(recebido {self.schedule_day_of_week!r})"
            )
        return self

    @model_validator(mode="after")
    def _check_admin_settings(self) -> "Settings":
        # Vazio = admin desligado; preenchido, precisa ser forte o bastante.
        password = self.admin_password.get_secret_value()
        secret = self.session_secret.get_secret_value()
        if password and len(password) < 12:
            raise ValueError("ADMIN_PASSWORD deve ter pelo menos 12 caracteres")
        if secret and len(secret) < 32:
            raise ValueError("SESSION_SECRET deve ter pelo menos 32 caracteres")
        return self

    @model_validator(mode="after")
    def _check_audio_settings(self) -> "Settings":
        if self.audio_soft_limit_mb >= self.audio_hard_limit_mb:
            raise ValueError("AUDIO_SOFT_LIMIT_MB deve ser menor que AUDIO_HARD_LIMIT_MB")
        if not 64 <= self.audio_bitrate_kbps <= 96:
            raise ValueError("AUDIO_BITRATE_KBPS deve ficar entre 64 e 96")
        if self.audio_sample_rate not in (24000, 44100):
            raise ValueError("AUDIO_SAMPLE_RATE deve ser 24000 ou 44100")
        return self


@lru_cache
def get_settings() -> Settings:
    """Devolve sempre a mesma instância (cache), para ler o ambiente uma vez só."""
    return Settings()
