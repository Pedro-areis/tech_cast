# Fase 5: revisão (geração de áudio)

Revisor sem acesso à implementação. Base: spec 001, "Contratos > Fase 5: áudio", critérios de aceite da Fase 5 e casos de borda de áudio; mudanças não commitadas da branch `fase-5-geracao-de-audio`.

## Veredito: reprovado

São dois bloqueantes, e os dois se corrigem com poucas linhas cada. O resto da fase está sólido: contratos seguidos, testes bons, a garantia de "nada gravado no storage em caso de falha" vale para os caminhos previstos no contrato, e o `split_text` passou num teste aleatório (fuzz) com 20 mil casos.

## Execução

| Comando | Resultado |
|---|---|
| `uv run pytest` | 208 passando, 0 falhando, 3 desmarcados (`live`, não rodados por instrução) |
| `uv run pytest tests/test_audio_assemble.py -v` (ffmpeg instalado em `/usr/bin`) | 6 de 6 passando |
| `uv run ruff check src tests` | limpo |
| `uv run ruff format --check .` | só `spikes/rss_probe.py` (já existia, fora do escopo) |
| `ffprobe` num MP3 montado de 3 partes (2 s + 3 s + 1 s, mono, 24 kHz) | `codec=mp3, channels=1, sample_rate=24000, bit_rate=64000, duration=6.168` |

Experimentos extras, com scripts no scratchpad e sem alterar o repositório:
- fuzz do `split_text` com 20 mil entradas aleatórias (pontuação, reticências, emojis, espaços, `\n`, `max_chars` de 1 a 60): nenhuma parte acima do limite, nenhuma parte vazia ou com espaço nas pontas. O invariante de junção só quebra quando há uma palavra maior que `max_chars` (ver O1);
- `LocalAudioStorage.save(".")`, `asyncio.run` com laço de eventos ativo, timeout do edge-tts, `FFMPEG_BIN` apontando para arquivo não executável e para uma pasta, e partes mp3 + wav misturadas na montagem.

## Bloqueantes

### B1. `assemble_mp3` deixa escapar `PermissionError` e outros `OSError`, e o episódio fica preso em `synthesizing`
`src/techcast/audio/assemble.py:46`. Só o `FileNotFoundError` vira `AudioAssemblyError`. Com `FFMPEG_BIN` apontando para um arquivo sem permissão de execução, ou para uma pasta (erro comum de configuração), o `subprocess.run` levanta `PermissionError`. Ele não é capturado em `assemble_mp3` nem em `run_synthesis` (`stage.py:77`). Resultado: a exceção sobe, o episódio continua em `synthesizing`, sem `failed_stage` nem mensagem de erro, e não pode ser reprocessado por `retry` (que exige `failed`).
- Contrato violado: "ffmpeg ausente ou com erro → AudioAssemblyError".
- Como reproduzir: `assemble_mp3([b"a"], "mp3", bitrate_kbps=64, sample_rate=24000, ffmpeg_bin="<arquivo sem +x>")` levanta `PermissionError`, não `AudioAssemblyError`. Passando uma pasta como `ffmpeg_bin`, o resultado é o mesmo.
- Correção: trocar `except FileNotFoundError` por `except OSError` (o `FileNotFoundError` é subclasse dele), mantendo a mensagem, e acrescentar um teste com um arquivo não executável em `tmp_path`.

### B2. `FallbackTTSProvider` não exige o mesmo `file_extension`, e a montagem perde áudio sem avisar
`src/techcast/audio/fallback.py:14-17`. O contrato diz: "Exige o mesmo file_extension nos dois ou converte na montagem". A implementação não faz nem uma coisa nem outra: adota a extensão do primário e aceita qualquer reserva. Testei o efeito: se uma parte vier do reserva em WAV e for gravada como `.mp3`, o demuxer `concat` do ffmpeg **descarta essa parte sem erro**. Num teste com 2 s em MP3 + 2 s em WAV, o MP3 final saiu com 2,06 s, o ffmpeg terminou com código 0 e não houve exceção. Na prática, um episódio sairia com trechos faltando e passaria por bom.
- Hoje não há impacto, porque só o edge-tts existe. Mas o `FallbackTTSProvider` "genérico" é entrega desta fase, e o Piper (D10) gera WAV.
- Correção: no `__init__`, `if primary.file_extension != fallback.file_extension: raise ValueError(...)`, com um teste. A conversão na montagem fica para quando o Piper entrar.

## Não bloqueantes

### Recomendados

- **R1. `LocalAudioStorage` aceita a key `"."` e grava fora da pasta.** `storage.py:46`. `Path(base) / "."` é a própria `base`, então `save(".", b)` grava `<pai>/audio.tmp` **ao lado** de `AUDIO_DIR`, falha no `replace` com `IsADirectoryError` e deixa o `.tmp` para trás (reproduzido). `load(".")` levanta `IsADirectoryError` em vez de `FileNotFoundError`. Hoje a key de `save` só vem de `audio_key`, então não dá para explorar, mas na Fase 7 a rota `GET /audio/{key}` vai passar entrada do usuário para `load` e `exists`. Sugestão: recusar keys que comecem com `.` (ou validar com `re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", key)`) e conferir `path.resolve().parent == base_dir.resolve()`.
- **R2. `asyncio.run` com laço de eventos ativo vira "falha transitória".** `edge.py:47`. Chamado de dentro de uma rota `async`, cada tentativa levanta `RuntimeError: asyncio.run() cannot be called from a running event loop`. O código trata isso como erro de rede: espera 5 s e depois 10 s, levanta `TTSError` e, com o fallback, aciona o reserva. Além disso, gera `RuntimeWarning: coroutine ... was never awaited`. Esse é um erro de programação, que viola o ADR 0005, e devia aparecer na hora. Sugestão: antes do laço, `try: asyncio.get_running_loop()` e, se houver laço, levantar `RuntimeError` sem tentar de novo.
- **R3. Falha do `storage.save` deixa o episódio preso e um `.tmp` parcial.** `stage.py:94` e `storage.py:53-55`. `save` está fora do `try`: disco cheio ou falta de permissão em `AUDIO_DIR` levantam `OSError`, e o episódio continua em `synthesizing` sem erro registrado. Se o `write_bytes` falhar no meio, o `.tmp` parcial fica em `AUDIO_DIR`. Sugestão: capturar `OSError` do `save` e chamar `state.fail`; em `save`, apagar o `.tmp` num `except`/`finally`. Exceções inesperadas (bugs) também deixam o episódio preso; o pipeline da Fase 6 precisa de uma rede de segurança que chame `state.fail` (anotar no contrato da Fase 6).
- **R4. Logs do TTS sem `episode_id`.** `edge.py:50-58` e `fallback.py:23-26` registram só `stage`. A regra do `CLAUDE.md` pede o ID do episódio e a etapa. O provedor não conhece o episódio. Sugestão: um `contextvars.ContextVar` com o `log_extra`, definido em `run_synthesis` (ou pelo pipeline da Fase 6) e lido por um filtro de logging. A alternativa é registrar em `run_synthesis` o índice da parte que falhou.
- **R5. Lacunas nos testes do edge-tts.** O timeout (`asyncio.wait_for`) e a espera dobrando (`retry_wait`, 2x) não são testados: todos os testes usam `retry_wait=0` e streams instantâneos. Sugestão: um teste com `stream` que dorme mais que `timeout` (ex.: `timeout=0.05`) e outro que faz `monkeypatch` de `time.sleep` e confere `[w, 2w]`.
- **R6. Mensagem do timeout vazia.** Com timeout, o `error_message` fica `edge-tts falhou após 2 tentativa(s): TimeoutError: ` (reproduzido), sem texto depois dos dois-pontos. Sugestão: converter o `TimeoutError` numa mensagem do tipo "parte passou de {timeout} s".
- **R7. `Settings` sem validação cruzada.** Não há checagem de `audio_soft_limit_mb < audio_hard_limit_mb`, da faixa de bitrate de 64 a 96 (RNF) nem de `audio_sample_rate in {24000, 44100}`. Com uma configuração errada, a falha só aparece no ffmpeg ou passa calada. Sugestão: um `model_validator` ou `Literal`.

### Opcionais

- **O1.** Quando uma palavra é maior que `max_chars` (corte seco, `text.py:51`), `" ".join(partes)` insere um espaço no meio da palavra, e o invariante do contrato deixa de valer. O teste (`test_audio_text.py:89-92`) afrouxa a verificação de propósito. Com `max_chars=3000`, isso é irreal (uma URL de 3 mil caracteres). Basta documentar a exceção na docstring ou no contrato.
- **O2.** `audio_key` com um episódio manual ainda sem `id` (antes do flush) gera `techcast-manual-None.mp3`. No pipeline o episódio sempre estará persistido; um `assert episode.id is not None` deixaria isso explícito.
- **O3.** `assemble_mp3` ganhou o parâmetro `timeout=600`, que não está no contrato. Ele é compatível e foi declarado no relatório do implementador, mas não vem de `Settings` e `run_synthesis` não o repassa. Registrar na spec ou expor como `FFMPEG_TIMEOUT`.
- **O4.** `-safe 0` no concat é desnecessário: os nomes são relativos e gerados pelo próprio código.

## Pontos verificados sem problema

- **Nada gravado em caso de falha:** o `save` só roda depois de TTS, montagem e limite hard passarem. Há testes para TTS falhando no meio, montagem falhando, roteiro inválido e MP3 acima do limite, todos com `storage.files == {}` e `audio_path is None`. As exceções são as dos itens B1 e R3.
- **`split_text`:** quebra primeiro entre parágrafos, depois entre frases (`. ! ? …`) e, por último, no último espaço antes do limite. Nenhuma parte vazia e espaços normalizados. Uma frase só é quebrada se passar do limite (confirmado no fuzz).
- **Path traversal:** `/`, `\` e `..` são recusados em save, load e exists, com teste. Ver R1 para o caso `"."`.
- **ffmpeg:** comando montado como lista, sem shell; `TemporaryDirectory`; timeout com `TimeoutExpired` → `AudioAssemblyError`; stderr resumido nos últimos 500 caracteres. O MP3 saiu mono, com o bitrate e a taxa configurados (conferido com `ffprobe`), e os testes que precisam do ffmpeg são pulados com motivo claro.
- **Logs de `run_synthesis`:** levam `episode_id` e `stage`. Não há segredos no projeto de áudio (o edge-tts não usa chave); o texto do roteiro não vai para o log.
- **Contratos:** nomes, assinaturas, `STAGE`, `TTSError`, `AudioAssemblyError`, `audio_key`, factory com `ValueError` e variáveis de ambiente iguais à spec; `.env.example` e README atualizados.
- **Etapa não faz commit** (teste com `rollback`); status errado levanta `InvalidTransitionError` sem chamar o TTS.
- **Licença do edge-tts:** LGPL-3.0, registrada no relatório do implementador e no README. A dependência já estava no `pyproject.toml`.
- Nenhuma mudança fora do escopo.

## Critérios de aceite

| Critério | Situação |
|---|---|
| `split_text` (limite, sem vazias, ordem e texto, frase só quebrada se maior) | atendido (com a ressalva do O1) |
| `speech_paragraphs` na ordem, sem títulos | atendido |
| `EdgeTTSProvider` com fake: sucesso, nova tentativa e `TTSError` no limite | atendido (lacunas do R5) |
| `FallbackTTSProvider` usa o reserva e registra WARNING | atendido (contrato de extensão: B2) |
| `assemble_mp3` mono, bitrate e taxa conferidos com ffprobe; ffmpeg ausente → erro; skip com motivo | atendido (B1 cobre os demais `OSError`) |
| `LocalAudioStorage` save/load/exists, sobrescrita, `FileNotFoundError`, traversal | atendido (R1) |
| `run_synthesis` com TTS falso: sucesso, falha e status errado | atendido |
| teste `live` de 12 a 15 min e menos de 10 MB | **não verificado** (não rodado por instrução; fica para o dono) |
| licença registrada, `ruff` limpo, suíte passando | atendido |

Resumo: 8 de 9 atendidos; o teste `live` está pendente de execução manual.

## Segunda revisão

### Veredito: aprovado

### Execução

| Comando | Resultado |
|---|---|
| `uv run pytest` | 223 passando, 0 falhando, 3 desmarcados (`live`, não rodados por instrução) |
| `uv run ruff check src tests && uv run ruff format --check src tests` | limpo (66 arquivos formatados) |
| fuzz do `split_text` (30 mil casos, `max_chars` de 1 a 40, com palavras maiores que o limite) | nenhuma parte acima do limite, vazia ou com espaço nas pontas; texto sem espaços idêntico ao original |
| `LocalAudioStorage.save` com `.`, `..`, vazia, `.hidden`, `a/b`, `a..b`, `a\n`, `a\b`, `..a` | todas recusadas com `ValueError` |

### Bloqueantes da primeira revisão

- **B1, resolvido.** `assemble.py:46` captura `OSError` (inclui `FileNotFoundError`, `PermissionError` e `IsADirectoryError`) e levanta `AudioAssemblyError`. Há testes para arquivo sem `+x` e para pasta (`test_audio_assemble.py:106` e `:114`).
- **B2, resolvido.** `fallback.py:12-17` levanta `ValueError` quando as extensões diferem. Teste em `test_audio_fallback.py:60`.

### Recomendados da primeira revisão

- **R1, resolvido.** Regex `[A-Za-z0-9][A-Za-z0-9._-]*` com `fullmatch` e recusa de `..`. Testes para `.`, vazia e ocultos.
- **R2, resolvido.** Com um laço de eventos ativo, o `synthesize` levanta `TTSError` imediato, sem `sleep` e sem criar a corrotina (teste confere `sleeps == []` e `factory.calls == []`). Diferente da sugestão (`RuntimeError`), mas aceitável: a etapa marca `failed` com uma mensagem clara em vez de deixar o episódio preso. Efeito colateral menor: com `FallbackTTSProvider`, o reserva ainda é tentado (e registra um WARNING) antes da falha.
- **R3, resolvido.** `OSError` do `storage.save` vira `state.fail` (`stage.py`, teste `test_storage_oserror_fails_stage`), e o `save` apaga o `.tmp` parcial (teste `test_failed_write_removes_partial_tmp`). O `ValueError` de key inválida no `save` não é capturado, mas `audio_key` só gera keys válidas.
- **R4, adiado para a Fase 6.** Aceitável: o `TTSProvider` não conhece o episódio e o `run_synthesis` já registra `episode_id` no erro final da etapa, então a falha continua rastreável. Mudar a interface só para o log não vale a pena agora. **Porém o adiamento não está registrado na spec** (nada sobre `ContextVar` ou rede de segurança na Fase 6). Ver R8.
- **R5 e R6, resolvidos.** Testes do timeout com mensagem útil (`test_audio_edge.py:99`) e da espera dobrando `[2, 4]` (`:113`). A mensagem agora é `TTSError: parte passou de N s sem terminar`.
- **R7, resolvido.** `model_validator` com soft < hard, bitrate de 64 a 96 e taxa em {24000, 44100}. Teste com casos válidos e inválidos (`test_config.py:21`).

### O1 (palavra maior que `max_chars`)

A spec (linha 105) diz `" ".join(partes) == " ".join(paragraphs)` com espaços normalizados. Esse invariante é impossível de manter quando uma palavra precisa ser cortada, porque a junção por espaço sempre insere um espaço no corte. A solução adotada (cortar a palavra em pedaços de até `max_chars` e garantir o invariante sem espaços) é a única coerente com "nenhuma parte acima do limite", que é o requisito que importa para o TTS. Com `max_chars=3000`, o caso é irreal. Aceitável, desde que a exceção seja escrita no contrato (R9).

### Novos apontamentos

- **R8 (recomendado).** Registrar na spec, no contrato da Fase 6, as duas pendências herdadas: (a) `episode_id` nos logs do TTS (R4); (b) rede de segurança no pipeline que chame `state.fail` para exceções inesperadas de qualquer etapa. Sem isso, a troca de bastão perde essas pendências.
- **R9 (recomendado).** Acrescentar ao comentário do contrato do `split_text` (spec, linha 105) a exceção do O1: "exceto quando uma palavra maior que `max_chars` é cortada; nesse caso o texto é preservado ignorando espaços".
- **O5 (opcional).** O comentário em `text.py`, em `_break_long`, cita "ver `_JOIN` abaixo", mas não existe `_JOIN` no módulo. Comentário órfão.

### Critérios de aceite

8 de 9 atendidos. O teste `live` (12 a 15 min, menos de 10 MB) continua sem verificação por este revisor; ele está rodando em paralelo, conduzido pelo orquestrador.
