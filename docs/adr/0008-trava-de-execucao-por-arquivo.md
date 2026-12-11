# 0008. Trava de execução do episódio por arquivo (`fcntl.flock`)

- **Status:** Aceito
- **Data:** 2026-12-10

## Contexto

O mesmo episódio não pode rodar duas vezes ao mesmo tempo: duas execuções chamariam o LLM e o TTS em dobro, gravariam pautas e áudio por cima uma da outra e poderiam enviar o episódio duas vezes. Há três caminhos que disparam o pipeline: o agendador (dentro do servidor), a área admin (no servidor, em `BackgroundTasks`) e a CLI `uv run techcast` (**outro processo**). O `UNIQUE` de `period_key` impede dois episódios agendados na mesma semana, mas não impede duas execuções do mesmo episódio.

## Decisão

`episodes/locks.py` oferece o gerenciador de contexto `episode_lock(locks_dir, episode_id)`, que abre `<LOCKS_DIR>/episode-<id>.lock` e pede `fcntl.flock(LOCK_EX | LOCK_NB)`. Se outro processo ou outra thread já tiver a trava, levanta `EpisodeBusyError` na hora, sem esperar. O `run_episode` roda inteiro dentro da trava. O arquivo não é apagado ao sair: apagá-lo abriria uma corrida entre quem solta e quem pega.

## Alternativas consideradas

### `threading.Lock` por episódio, em memória
- **Prós:** o mais simples; portável.
- **Contras:** só vale dentro de um processo. A CLI e o servidor poderiam rodar o mesmo episódio ao mesmo tempo.

### Coluna no banco (`running_since`) com `UPDATE` atômico
- **Prós:** vale até entre máquinas diferentes.
- **Contras:** exige migration e uma regra de expiração para quando o processo morre no meio (senão o episódio fica travado para sempre). Mais código e mais casos de borda.

## Consequências

- Se o processo morrer, o sistema operacional solta a trava sozinho; não há trava "presa".
- `fcntl` só existe em Linux e macOS. Basta: o desenvolvimento é no WSL e o deploy em container Linux. No Windows nativo o módulo não importa.
- A trava vale para processos na mesma máquina e no mesmo sistema de arquivos. Mais de uma máquina exigiria trocar por uma trava no banco.
- `LOCKS_DIR` (padrão `./data/locks`) fica no volume de dados do container e fora do git (`data/` já está no `.gitignore`).
