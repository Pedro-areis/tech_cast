# 0010. Hospedagem: VM ARM da Oracle Cloud Always Free

- **Status:** Aceito
- **Data:** 2026-12-10

## Contexto

A Fase 9 coloca o TechCast na internet. Os requisitos são: rodar 24 horas por dia (o agendador vive no processo e a coleta é diária), disco persistente para o SQLite e os MP3 (~400 MB por ano), HTTPS público para o feed do Spotify (ADR 0009) e custo recorrente zero. O `FEASIBILITY.md` (seção 5) comparou a Oracle Always Free, o GitHub Actions com Pages e os free tiers do Render e do Fly.io. A pergunta D7 era se o dono cadastraria cartão no Google Cloud e na Oracle.

## Decisão

- **VM ARM (Ampere A1) da Oracle Cloud Always Free**, com Docker Compose: o app (um processo `uvicorn`) e o Caddy para o HTTPS (Let's Encrypt), com um subdomínio gratuito (DuckDNS, a confirmar na fase).
- **Cartão só na Oracle**, numa conta Always Free, com alerta de orçamento de US$ 1.
- **Sem cartão no Google Cloud:** o TTS Chirp 3 HD continua fora (ADR 0002), e o Gemini usa o plano gratuito, que não pede cartão.
- A criação da conta, da VM, do alerta e do DNS é feita pelo dono. O `/executar` prepara os arquivos e o passo a passo (`docs/DEPLOY.md`) e para antes de qualquer ação em serviço externo.

## Alternativas consideradas

### Máquina própria (PC ou Raspberry Pi) com Cloudflare Tunnel
- **Prós:** sem cartão; HTTPS grátis pelo túnel.
- **Contras:** só funciona com a máquina ligada; a coleta diária e o episódio de segunda falham se ela estiver desligada.

### GitHub Actions (cron) e GitHub Pages
- **Prós:** nenhum servidor para manter.
- **Contras:** sem banco nem área admin dinâmica; o cadastro web não funciona.

### Render, Fly.io e similares
- **Contras:** os planos gratuitos dormem ou foram removidos, e o agendador não roda com a instância dormindo.

### Decidir depois
- **Contras:** deixaria a Fase 9 bloqueada; o Dockerfile e o compose são os mesmos em qualquer VM, mas o passo a passo não.

## Consequências

- Risco de "Out of host capacity" ao criar a VM ARM. Se acontecer, a Fase 9 para e volta ao `/planejar` (tentar outra região, VM AMD menor ou máquina própria).
- A imagem precisa buildar para `linux/arm64`.
- A Oracle pode mudar os termos do Always Free de novo (já reduziu em 2026); o alerta de orçamento avisa antes de qualquer cobrança.
- O `docker-compose.yml` fica portátil: trocar de VM é refazer o DNS e copiar o volume `data/`.
