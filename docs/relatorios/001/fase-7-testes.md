# Fase 7: testes

Arquivos: tests/test_telegram_distributor.py (sendAudio, 403, vazamento de token/chat, build_caption), tests/test_telegram_link.py (poller), tests/test_phase7_wiring.py (settings, build_distributors, job telegram_link), tests/test_audio_storage_phase7.py (size, path, save devolve key), tests/test_web_feed.py (feed.xml e /audio/{key}), tests/telegram_helpers.py (FakeTelegram sobre MockTransport). tests/fakes: InMemoryAudioStorage passou a devolver a key (decisão 48) e ganhou `size`.

Falham por módulo/atributo ausente (techcast.distribution.telegram, telegram_link, web.feed, Settings.telegram_*, storage.size/path). Dois testes passam hoje por serem guardas de regressão (token vazio -> [], job ausente sem token).

Pontos de injeção que os testes exigem:
- `techcast.web.feed.get_storage` (dependência FastAPI, devolve LocalAudioStorage); feed usa `Depends(techcast.db.session.get_session)` e `Depends(techcast.config.get_settings)`.
- `TelegramLinkPoller(token, session_factory, transport=)`; build_scheduler registra o job "telegram_link" (IntervalTrigger) sem novos parâmetros.
- Settings: telegram_bot_token, telegram_bot_username, telegram_poll_seconds=60, public_base_url, podcast_title="TechCast", podcast_description, podcast_image_url, podcast_owner_name, podcast_owner_email.

Ambiguidades: formato de parâmetros do getUpdates/sendMessage (query, JSON ou form: o helper aceita os três); texto exato da ajuda; "… e mais 1 fontes" (singular) não testado; legenda sem fontes não testada; itunes:author não tem valor fixado; duração tolerância de 1 s; live manual (Telegram real e validador de podcast) não automatizado.
