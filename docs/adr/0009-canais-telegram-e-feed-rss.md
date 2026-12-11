# 0009. Canais do MVP: Telegram com vínculo por polling e feed RSS de podcast

- **Status:** Aceito
- **Data:** 2026-12-10

## Contexto

O `FEASIBILITY.md` (seção 4) comparou o Telegram e o Spotify. O Spotify não tem API de upload: o único caminho automatizável é publicar um feed RSS de podcast e cadastrá-lo uma vez no Spotify for Creators. Para isso o servidor precisa estar na internet com HTTPS (Fase 9), o podcast fica público e o e-mail do feed fica visível. O Telegram tem Bot API gratuita, entrega individual com status (RF24), é privado e funciona sem servidor público. O dono prefere ouvir no Spotify, mas quer o Telegram para fechar o MVP sem depender do deploy.

O bot precisa receber o `/start <token>` do usuário para ligar o chat ao cadastro (RF03). O Telegram oferece duas formas: polling (`getUpdates`) e webhook (o Telegram chama uma URL HTTPS nossa).

## Decisão

1. **Os dois canais no MVP.** A Fase 7 entrega o `TelegramDistributor` (canal por usuário, com `Delivery`) e o feed RSS (`GET /feed.xml` e `GET /audio/{key}`), testados localmente. O cadastro do feed no Spotify fica para depois do deploy (Fase 9). O feed é uma rota web, não um `Distributor` (ADR 0005).
2. **Vínculo por polling.** Um job do APScheduler chama `getUpdates` a cada 60 s (`TELEGRAM_POLL_SECONDS`). O offset fica em memória; ao reiniciar, o Telegram reentrega os updates não confirmados e o vínculo é idempotente.
3. **Sem dependência nova:** o Telegram usa `httpx` (já em uso) e o feed usa `xml.etree.ElementTree`, da biblioteca padrão. Para o `enclosure`, o `AudioStorage` ganha `size(key)`; para servir o áudio com `Range`, o `LocalAudioStorage` ganha `path(key)`.

## Alternativas consideradas

### Só Telegram
- **Prós:** Fase 7 menor.
- **Contras:** o dono prefere ouvir num app de podcast; o feed sairia do MVP.

### Só feed RSS
- **Prós:** sem bot nem vínculo.
- **Contras:** nada testável de ponta a ponta antes do deploy; sem entrega por usuário nem status (RF24); o podcast fica público.

### Webhook em vez de polling
- **Prós:** vínculo instantâneo, sem requisições periódicas.
- **Contras:** exige HTTPS público, então só funciona depois da Fase 9; mais configuração (registrar a URL, validar o segredo do webhook).

### Biblioteca de feed (`feedgen`) ou de bot (`python-telegram-bot`)
- **Prós:** menos código próprio.
- **Contras:** dependências novas para pouca coisa (um XML e duas chamadas HTTP); o `python-telegram-bot` é assíncrono, e o projeto é síncrono (ADR 0005).

## Consequências

- O usuário espera até ~1 min pelo vínculo depois do `/start`.
- O podcast no Spotify é público. O `itunes:email` do feed também: usar um e-mail dedicado ao podcast.
- O Spotify recomenda MP3 de 128 kbps ou mais; o episódio sai com 64 kbps (RNF de 64 a 96). É aceito pelo Spotify; se a qualidade incomodar, basta subir `AUDIO_BITRATE_KBPS` até 96.
- O Spotify só baixa de novo um áudio se o nome do arquivo mudar. A key `techcast-<period_key>.mp3` é única por semana e só é sobrescrita por reprocessamento antes da publicação.
- `itunes:duration` é estimado pelo tamanho do arquivo e pelo bitrate (MP3 de bitrate constante), sem migration.
