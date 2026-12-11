# Fase 5: testes (escritor de testes)

Todos os arquivos falham na coleta por código ausente (módulos novos de `techcast.audio`:
`text`, `edge`, `fallback`, `factory`, `assemble`, `stage`, e `LocalAudioStorage`/`audio_key`
em `storage`). Sem erro de sintaxe; `ruff` limpo nos testes.

## Arquivos (59 funções de teste, vários parametrizados)
- `tests/test_audio_text.py` (13): `speech_paragraphs` (ordem, sem títulos, emojis) e `split_text`
  (limite, nenhuma parte vazia, quebra entre parágrafos, depois entre frases, frase maior que o
  limite quebrada no espaço, palavra gigante, normalização de espaços, invariante do join).
- `tests/test_audio_edge.py` (7): `EdgeTTSProvider` com `communicate_factory` falso: sucesso,
  nova tentativa, `TTSError` no limite, 1 tentativa, áudio vazio, emojis.
- `tests/test_audio_fallback.py` (5): primário, reserva + WARNING com `stage=synthesizing`, erro do
  reserva propaga, outras exceções não acionam o reserva, `max_chars` mínimo.
- `tests/test_audio_assemble.py` (6): ffmpeg ausente -> `AudioAssemblyError` (roda sem ffmpeg);
  os demais (mono, bitrate, taxa, wav, entrada inválida, lista vazia) pulam sem ffmpeg/ffprobe.
- `tests/test_audio_storage.py` (6): save/load/exists, sobrescrita, `FileNotFoundError`, path
  traversal (`/`, `\\`, `..`), criação da pasta, `audio_key`.
- `tests/test_audio_stage.py` (17, com parametrização): sucesso, só `text` lido, partes <=
  `max_chars`, falha de TTS (inclusive na 2a parte) sem arquivo parcial, falha de montagem, roteiro
  inválido, limites soft (WARNING) e hard (falha), status errado, sobrescrita, sem commit.
- `tests/test_audio_factory.py` (4): padrões e leitura das novas variáveis em `Settings`, factory
  `edge`, valor desconhecido -> `ValueError`.
- `tests/test_audio_live.py` (1, `@pytest.mark.live`): roteiro gravado -> MP3 de 12 a 15 min, < 10 MB.

## Suposições que a spec não fixa (o implementador deve seguir ou pedir ajuste)
1. `AudioOptions` (dataclass em `audio/stage.py`): campos `bitrate_kbps`, `sample_rate`,
   `soft_limit_mb`, `hard_limit_mb`, `ffmpeg_bin` e `from_settings(settings)`, como `GenerationOptions`.
2. `stage.py` importa `assemble_mp3` no nível do módulo (`from techcast.audio.assemble import
   assemble_mp3`), e os testes de etapa o trocam por `monkeypatch`, pois o `FakeTTSProvider`
   não gera áudio real. Chama `assemble_mp3(parts, ext, bitrate_kbps=, sample_rate=, ffmpeg_bin=)`.
3. `EdgeTTSProvider` usa `communicate_factory(text, voice, ...)` e consome `.stream()` (gerador
   assíncrono de dicts `{"type": "audio", "data": bytes}`), como o `edge_tts.Communicate`. Áudio
   vazio conta como falha. A espera dobrando entre tentativas não é verificada (só `retry_wait=0`).
4. `Settings`: campos em minúsculas (`tts_provider`, `tts_voice`, `tts_max_chars`, `tts_timeout`,
   `tts_max_attempts`, `tts_retry_wait`, `audio_bitrate_kbps`, `audio_sample_rate`,
   `audio_soft_limit_mb`, `audio_hard_limit_mb`, `ffmpeg_bin`).
5. `LocalAudioStorage` também recusa key inválida em `load` e `exists` (spec só cita `save`).
6. `Episode.audio_path` contém a string devolvida por `storage.save` (os testes só exigem que
   contenha a key).

## Critérios não testáveis nesta máquina
- Testes de `assemble_mp3` com ffmpeg real e o `live` ficam pulados/fora até instalar ffmpeg/ffprobe
  (não está instalado aqui). Nunca foram executados contra o ffmpeg.
- Critério "licença do `edge-tts` registrada no relatório": é do implementador, sem teste.
- Duração real de 12 a 15 min só no teste `live`.

## Resultado do teste `live` (orquestrador, 2026-12-10)
`uv run pytest -m live tests/test_audio_live.py -s`: **passou**. MP3 único de 13,0 min e 5,9 MB, síntese em 453 s (edge-tts, voz Thalita), gravado em `data/live/techcast-2026-W99.mp3` (fora do git). Rodou sobre a primeira implementação, antes das correções da revisão (B1, B2, R1 a R7), que não mudaram o caminho principal da síntese.
