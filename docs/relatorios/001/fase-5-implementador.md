# Fase 5: implementação (geração de áudio)

## Arquivos
Novos em `src/techcast/audio/`: `text.py`, `edge.py`, `fallback.py`, `factory.py`, `assemble.py`, `stage.py`.
Alterados: `audio/tts.py` (`TTSError`), `audio/storage.py` (`LocalAudioStorage`, `audio_key`), `config.py`, `.env.example`, `README.md`.

## Resultado
- `uv run pytest`: 203 passando, 5 pulados (montagem com ffmpeg real: ffmpeg/ffprobe não instalados), 3 desmarcados (`live`, não rodados).
- `ruff format --check` limpo. `ruff check src` limpo. `ruff check .` falha em: (a) 7 arquivos de teste novos do escritor (I001, ordem de imports; corrigível com `ruff check --fix tests/test_audio_*.py`, não alterei os testes); (b) E501 em `spikes/rss_probe.py`, anterior a esta fase.
- A montagem real (`assemble_mp3`) nunca rodou contra o ffmpeg; só o caso "ffmpeg ausente" foi exercitado. Reexecutar `uv run pytest tests/test_audio_assemble.py` quando o ffmpeg for instalado.

## Licença do edge-tts
edge-tts 7.3.1: LGPL-3.0 (metadados do pacote, `License :: OSI Approved :: GNU Lesser General Public License v3`). Usado como biblioteca instalada, sem modificar o código; compatível com o uso do projeto (sem redistribuição do pacote modificado). Registrado também no README.

## Decisões
- Seguidas as suposições do escritor de testes (AudioOptions, `assemble_mp3` importado no módulo, `communicate_factory`, áudio vazio = falha, key inválida recusada em save/load/exists).
- `split_text`: primeiro vira "unidades" (parágrafo inteiro se couber; senão frases; frase grande quebrada no último espaço; palavra gigante, corte seco) e depois empacota unidades de forma gulosa até `max_chars`. Alternativa descartada: nunca juntar parágrafos (mais chamadas ao TTS).
- `assemble_mp3` usa o demuxer `concat` do ffmpeg com reencode (`libmp3lame`, `-ac 1`, `-ar`, `-b:a`): garante mono, taxa e bitrate mesmo com partes heterogêneas. Timeout de 600 s (parâmetro extra opcional, não muda o contrato).
- `LocalAudioStorage.save` grava em `.tmp` e renomeia (sem arquivo pela metade); devolve o caminho completo, que vai para `audio_path`.
- `run_synthesis` captura `TTSError`, `AudioAssemblyError`, `ValidationError` e `ValueError` (roteiro vazio). Outras exceções (bug) propagam. Estouro do limite hard levanta `AudioAssemblyError` internamente, e só então o storage é gravado.
- `AudioOptions` tem padrões iguais aos de `Settings`; limites em MB aceitam decimal (`float`).
- `Settings`: campos com validação (`gt`/`ge`) como as outras fases.

## Fora do escopo
Nada. Piper não implementado (D10). Spec e PROJECT.md não atualizados (é do orquestrador).

## Conceitos novos
- **`asyncio.run()` dentro de código síncrono (edge.py):** o edge-tts só tem API `async`. `asyncio.run(corotina)` cria um laço de eventos, executa até terminar e o fecha. Por isso o provedor mantém o contrato síncrono, e o pipeline tem de rodar em thread (não dentro de rota `async`, onde já existe um laço ativo).
- **Geradores assíncronos e `async for` (edge.py, `_synthesize_once`):** `Communicate.stream()` produz mensagens aos poucos; `async for` as consome enquanto chegam. Só as `type == "audio"` carregam bytes.
- **`asyncio.wait_for` (timeout):** cancela a corotina se passar de `TTS_TIMEOUT`; o `TimeoutError` entra no mesmo caminho de nova tentativa.
- **Tentativas com espera exponencial (edge.py):** `time.sleep(wait)` e `wait *= 2` entre tentativas, até `TTS_MAX_ATTEMPTS`, depois `TTSError` com `raise ... from` (preserva a causa).
- **`subprocess.run` e ffmpeg (assemble.py):** executa o binário externo capturando stderr; `FileNotFoundError` (binário ausente) e `returncode != 0` viram `AudioAssemblyError`. Comando como lista (sem shell) evita injeção.
- **`tempfile.TemporaryDirectory` (assemble.py):** pasta temporária apagada ao sair do `with`, mesmo com erro; guarda as partes e a saída do ffmpeg.
- **Demuxer `concat` do ffmpeg:** arquivo `list.txt` com `file 'nome'` por parte; o ffmpeg lê na ordem e reencoda num MP3 só.
- **Injeção de dependência por parâmetro (`communicate_factory`):** o teste passa um falso no lugar de `edge_tts.Communicate`, sem rede.
- **Path traversal (storage.py):** `key` virando caminho de arquivo poderia sair da pasta com `..` ou `/`; é validada antes de qualquer acesso. Gravação atômica com `Path.replace`.
- **`dataclass(frozen=True)` + `classmethod from_settings` (stage.py):** mesmo padrão de `GenerationOptions`.

## Correções da revisão
- **B1** `assemble.py`: `except OSError` (inclui `PermissionError`, pasta como binário) → `AudioAssemblyError`. Testes: arquivo sem `+x` e pasta.
- **B2** `fallback.py`: `ValueError` se `file_extension` difere. Teste novo.
- **R1** storage: key validada por regex (`[A-Za-z0-9][A-Za-z0-9._-]*`, sem `..`); recusa `.`, vazia e ocultos. Testes.
- **R2** `edge.py`: laço de eventos ativo → `TTSError` imediato, sem retentativas. Teste.
- **R3** `stage.py`: `OSError` do `storage.save` → `state.fail`; `save` apaga o `.tmp` parcial. Testes.
- **R5/R6** testes do timeout e da espera dobrando (monkeypatch em `time.sleep`); timeout vira `TTSError("parte passou de N s sem terminar")`.
- **R7** `Settings`: `model_validator` (soft < hard; bitrate 64 a 96; taxa 24000 ou 44100). Teste.
- **O1** `split_text`: palavra maior que `max_chars` é cortada em pedaços de até `max_chars`, sem laço infinito. Observação: se a palavra é cortada, o `" ".join` insere um espaço no corte; o invariante vale ignorando espaços (como no teste). Um invariante literal é impossível com junção por espaço.
- **R4 (pendência)**: logs do TTS continuam sem `episode_id`; exige contexto compartilhado (ex.: `ContextVar` + filtro de logging) ou mudar a interface `TTSProvider`. Não feito; tratar na Fase 6 junto com a rede de segurança que chama `state.fail` para exceções inesperadas.
- Testes: 223 passando (ffmpeg incluído), ruff limpo em `src` e `tests`.
