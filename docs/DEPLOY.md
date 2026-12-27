# Deploy: VM ARM da Oracle Cloud Always Free

Passo a passo para colocar o TechCast no ar (ADR 0010). Tudo aqui é feito por você: o repositório só traz os arquivos (`Dockerfile`, `docker-compose.yml`, `deploy/Caddyfile`, `scripts/`). Custo recorrente esperado: zero.

> **Situação em 2026-12-26:** a produção roda numa VM **temporária** (`VM.Standard.E5.Flex`, AMD) paga com o crédito de teste da Oracle, que acaba em **2027-01-22**. Migre até **2027-01-20** (passo 12). Contexto e opções: "Situação do deploy" e D11 na [spec](specs/001-mvp-podcast-semanal.md).

Arquitetura: uma VM com Docker Compose rodando dois contêineres. O **caddy** recebe as portas 80/443, obtém o certificado HTTPS sozinho (Let's Encrypt) e repassa para o **app** (um processo `uvicorn`, com o agendador dentro). Banco, áudios, travas e backups ficam em `./data`, no disco da VM.

## 1. Conta Oracle e alerta de orçamento

1. Crie uma conta em <https://www.oracle.com/cloud/free/> (exige cartão; escolha a região "home" com cuidado, ela não muda depois).
2. Confirme que a conta está no plano **Always Free** e não faça upgrade para "Pay As You Go" sem necessidade.
3. **Alerta de orçamento de US$ 1:** menu Billing & Cost Management > Budgets > Create budget. Valor US$ 1, alerta em 100% do gasto real (e, se quiser, em 1% do previsto), com o seu e-mail como destinatário.

## 2. Criar a VM

1. Compute > Instances > Create instance. Imagem **Canonical Ubuntu 24.04 (aarch64)**, sem "Minimal" (pode vir sem o cron); shape **VM.Standard.A1.Flex** (Ampere) com 2 OCPUs e 12 GB (limite Always Free de 2026; conferir na página da Oracle) e disco de 50 GB.
2. Gere ou envie sua chave SSH pública e guarde a privada.
3. **Se aparecer "Out of host capacity" (sem capacidade ARM):** pare aqui. Não improvise: volte ao `/planejar` (tentar outra região ou outro horário, VM AMD menor, ou máquina própria), como diz a spec. Antes, tente os outros domínios de disponibilidade e uma VM menor.
4. Anote o **IP público** da VM. Ele é **efêmero** por padrão e continua o mesmo enquanto a VM existir (reiniciar mantém; apagar a VM perde). **Não crie um IP reservado** sem conferir o preço: a Oracle pode cobrar IP reservado fora do que está no Always Free (ver `FEASIBILITY.md`). O caminho sem custo é ficar com o IP efêmero e manter o cron do DuckDNS do passo 5, que reaponta o domínio se o IP mudar.
5. **VM que está em uso (temporária):** AMD > `VM.Standard.E5.Flex`, imagem Canonical Ubuntu 24.04 (sem "aarch64"), 50 GB, sub-rede pública com IPv4 público. **Não é Always Free:** gasta o crédito de teste (US$ 42,18 por mês com 1 OCPU e 12 GB, estimativa do console). Não aceite o upgrade para Pay As You Go: sem ele, o cartão não é cobrado e a Oracle toma a VM de volta no fim do crédito. Os passos seguintes são iguais em ARM e AMD.
6. **Ociosidade:** a Oracle pode recuperar VMs Always Free que passem 7 dias com CPU (percentil 95), rede e, na A1, memória abaixo de 20%. O TechCast usa pouco; prefira uma A1 com pouca memória e mantenha cópias do backup fora da VM.

### Acesso por SSH

Guarde a chave privada no WSL e crie um atalho em `~/.ssh/config`:

```bash
cp /mnt/c/Users/<usuario>/Downloads/<arquivo>.key ~/.ssh/techcast.key && chmod 600 ~/.ssh/techcast.key
```

```
Host techcast
    HostName <IP>
    User ubuntu
    IdentityFile ~/.ssh/techcast.key
    IdentitiesOnly yes
```

Depois, `ssh techcast`. **Trabalhe sempre como `ubuntu`, não como root** (`sudo su`): arquivos criados pelo root quebram o `git` e o acesso do app a `./data`.

## 3. Abrir as portas 80 e 443 (dois lugares)

**a) Na Oracle (security list da sub-rede):** Networking > Virtual cloud networks > sua VCN > sua sub-rede > Security list > Add ingress rules: origem `0.0.0.0/0`, protocolo TCP, porta de destino `80`; repita para `443`. Deixe a porta de **origem** vazia.

**b) No firewall da própria VM.** As imagens Ubuntu da Oracle vêm com regras `iptables` que barram o resto; sem esta etapa a porta continua fechada mesmo com a security list liberada:

```bash
ssh techcast
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
sudo apt-get install -y iptables-persistent   # aceite salvar as regras atuais
sudo netfilter-persistent save
sudo iptables -L INPUT -n --line-numbers      # confira: 80 e 443 ACCEPT antes do REJECT final
```

(O número `6` é a posição antes da regra REJECT padrão; se a sua lista for diferente, insira acima do `REJECT`.)

## 4. Instalar o Docker

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker "$USER"     # saia e entre de novo no SSH
docker compose version              # precisa do plugin "compose" v2
```

## 5. Domínio gratuito com DuckDNS

1. Entre em <https://www.duckdns.org> (login com conta Google/GitHub etc.) e crie um subdomínio, ex.: `meutechcast` (vira `meutechcast.duckdns.org`).
2. Preencha o campo "current ip" com o IP público da VM e clique em update. Anote o **token** (fica no topo da página).
3. O IP efêmero pode mudar se a VM for recriada; crie um cron de atualização na VM (`crontab -e`):

```
*/10 * * * * curl -fsS "https://www.duckdns.org/update?domains=meutechcast&token=SEU_TOKEN&ip=" >/dev/null
```

   (guarde o token como segredo; não o coloque no repositório).
4. Confira: `dig +short meutechcast.duckdns.org` deve devolver o IP da VM. O Caddy só consegue o certificado depois que o DNS aponta para a VM e as portas 80/443 estão abertas.

## 6. Baixar o projeto e configurar o `.env`

```bash
git clone -b fase-9-deploy <URL do repositório> techcast && cd techcast   # sem o -b depois do merge na main
ls Dockerfile docker-compose.yml   # se não existirem, a branch está errada
mkdir -p data                  # criada por você, para o dono ser o seu usuário
id -u; id -g                   # anote (1001 na VM atual); se der 0, você está como root: saia dele
cp .env.example .env && chmod 600 .env
```

Edite com `nano .env`: **uma variável por linha**, sem repetir nomes (vale a última). Valores de produção:

| Variável | Valor |
|---|---|
| `TECHCAST_DOMAIN` | `meutechcast.duckdns.org` (sem `https://`) |
| `APP_UID`, `APP_GID` | saída de `id -u` e `id -g` |
| `PUBLIC_BASE_URL` | `https://meutechcast.duckdns.org` (https, sem `/` final) |
| `ADMIN_PASSWORD` | forte, 12+ caracteres (ex.: `python3 -c "import secrets; print(secrets.token_urlsafe(24))"`) |
| `SESSION_SECRET` | `python3 -c "import secrets; print(secrets.token_urlsafe(48))"` (mín. 32) |
| `GEMINI_API_KEY` | sua chave do Gemini |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_BOT_USERNAME` | do BotFather (username sem `@`) |
| `PODCAST_TITLE`, `PODCAST_DESCRIPTION`, `PODCAST_IMAGE_URL`, `PODCAST_OWNER_NAME`, `PODCAST_OWNER_EMAIL` | dados do podcast. O e-mail aparece no feed público. Capa: `https://<domínio>/static/cover.jpg` |
| `SCHEDULER_ENABLED` | `true` |

O compose já força, por cima do `.env`: `DATABASE_URL`, `AUDIO_DIR`, `LOCKS_DIR` (todos em `/app/data`) e `SESSION_HTTPS_ONLY=true`. As demais variáveis (`LLM_*`, `TTS_*`, `SCHEDULE_*`, `NEWS_*`, `AUDIO_*`, `TELEGRAM_POLL_SECONDS`, `SESSION_MAX_AGE`, `LOG_LEVEL`) têm padrão sensato; veja o `.env.example`. `PODCAST_IMAGE_URL`: o Spotify exige uma imagem de capa quadrada (conferir os requisitos de tamanho no Spotify for Creators), hospedada em URL pública.

Valide sem mostrar os segredos: `docker compose config --quiet && echo OK`.

## 7. Primeiro deploy

```bash
docker compose up -d --build     # o primeiro build leva alguns minutos
docker compose ps                # app deve ficar "healthy"
docker compose logs -f app caddy # alembic upgrade, uvicorn, e o Caddy obtendo o certificado
```

## 8. Conferir

```bash
curl -I https://meutechcast.duckdns.org/health       # 200, certificado válido
curl -s https://meutechcast.duckdns.org/feed.xml | head   # XML do feed (503 se PUBLIC_BASE_URL vazio)
```

- Abra `https://<domínio>/` (cadastro) e `https://<domínio>/admin/login`; entre com `ADMIN_PASSWORD`. O login e os botões do admin (POST) precisam funcionar: isso confirma que o Caddy mantém o `Host` (decisão 66).
- Dispare um episódio manual no admin e confira o status, o áudio e o Telegram.
- Teste a reinicialização: `sudo reboot`; depois do boot, `docker compose ps` deve mostrar os dois serviços de pé (`restart: unless-stopped`; o Docker sobe com o sistema).
- Quando o feed tiver pelo menos um episódio `published`, valide-o em um validador de podcast antes de cadastrar.

## 9. Cadastrar o feed no Spotify for Creators

Feito em 2026-12-26. O Spotify consulta o feed periodicamente; não é preciso avisar quando sai um episódio.

1. Em <https://creators.spotify.com>, escolha **Find an existing show** > **Somewhere else**.
2. Informe `https://<domínio>/feed.xml`. O Spotify envia um código de verificação para o `PODCAST_OWNER_EMAIL` do feed: confirme o e-mail.
3. Aguarde a aprovação; novos episódios entram sozinhos quando o feed é atualizado. Os passos exatos da interface mudam; consulte a ajuda do Spotify (link no `FEASIBILITY.md`).
4. Se o endereço do feed mudar, [atualize o link no Spotify](https://support.spotify.com/us/creators/article/updating-an-rss-feed-link-or-hosting-provider/). Para trocar a capa, use outro nome de arquivo: o Spotify só baixa de novo se o endereço mudar.

## 10. Backup diário do SQLite

O script `scripts/backup_db.py` usa a API de backup do `sqlite3` (cópia consistente com o banco em uso) e guarda as 7 mais novas em `data/backups/`. Ele roda dentro do contêiner, chamado pelo cron **do host**:

```bash
crontab -e
# todo dia às 03:30 (horário da VM)
30 3 * * * cd /home/ubuntu/techcast && docker compose exec -T app python /app/scripts/backup_db.py >> data/backup.log 2>&1
```

(ajuste o caminho; na VM atual a pasta é `/home/ubuntu/tech_cast`). Teste agora: `docker compose exec -T app python /app/scripts/backup_db.py` e confira `ls -l data/backups/`. Os backups ficam no mesmo disco da VM: de tempos em tempos copie `data/backups/` para outro lugar (`scp` para o seu computador).

### Restaurar (teste manual, faça uma vez)

```bash
cd ~/techcast
docker compose stop app          # obrigatório: com o app parado o SQLite fecha e descarrega o -wal
mkdir -p data/antes-restore
mv data/techcast.db* data/antes-restore/   # guarda o atual (banco, -wal e -shm juntos)
# o backup é um arquivo único e completo: não existe -wal/-shm dele, e os antigos
# não podem ficar ao lado do banco restaurado (seriam aplicados sobre ele)
cp data/backups/techcast-AAAAMMDD-HHMMSS.db data/techcast.db
docker compose start app
docker compose logs --tail 20 app                         # alembic sem erro
```

Confira no admin que os episódios e usuários estão lá. Os áudios não entram no backup do banco: estão em `data/audio/`.

## 11. Atualizar

```bash
cd ~/techcast
git pull
docker compose up -d --build     # reconstrói e recria só o que mudou; migrations rodam na subida
docker compose logs --tail 30 app
```

Dados, certificados e backups ficam nos volumes e sobrevivem. Para voltar uma versão: `git checkout <commit>` e o mesmo `up -d --build` (se houve migration, restaure o backup anterior).

Mudou só o `.env`? Rode `docker compose up -d`. O `docker compose restart` **não** relê o arquivo. Não atualize durante a geração de um episódio: o app reinicia.

## 12. Migrar para outra máquina

Leve a pasta `data/` inteira: o `guid` de cada episódio no feed vem do ID no banco, e um banco novo faria o Spotify confundir episódios.

1. Na VM antiga, pare tudo e empacote (com o app parado, o banco fica completo):

   ```bash
   cd ~/tech_cast
   docker compose down
   tar czf ~/techcast-migracao.tgz data .env && chmod 600 ~/techcast-migracao.tgz
   crontab -l        # remova o cron do DuckDNS: ele reapontaria o domínio para esta VM
   ```

   Se o cron foi criado como root, confira também `sudo crontab -l`.
2. No seu PC: `scp techcast:techcast-migracao.tgz ~/`. O arquivo tem segredos e dados pessoais: guarde fora do repositório e apague depois.
3. Na máquina nova, siga os passos 3 a 6 e, na pasta do projeto, extraia com `tar xzf ~/techcast-migracao.tgz`. Ajuste `APP_UID` e `APP_GID` no `.env` e o dono da pasta (`sudo chown -R "$(id -u):$(id -g)" data`).
4. Aponte o DuckDNS para o IP novo, suba com `docker compose up -d --build` e refaça o passo 8 e o cron do backup.
5. Só depois de conferir, apague a VM antiga. Nunca deixe as duas rodando: elas disputariam as mensagens do bot e gerariam episódios em dobro.

## 13. Enviar um episódio já publicado a quem se vinculou depois

Não há botão para isso (decisão 73). Reabra só a entrega; quem já recebeu não recebe de novo, e o roteiro e o áudio não são refeitos. Troque o `1` pelo ID do episódio:

```bash
docker compose exec -T app python /app/scripts/backup_db.py
docker compose exec -T app python -c "
import sqlite3
c = sqlite3.connect('/app/data/techcast.db', timeout=30)
print(c.execute(\"UPDATE episodes SET status='distributing' WHERE id=1 AND status='published'\").rowcount)
c.commit()
"                                                     # deve mostrar 1
docker compose exec -T app techcast episode resume 1  # termina em "published"
```

## Problemas comuns

- **`dubious ownership` ou `Permission denied` no git:** a pasta é do root. `sudo chown -R ubuntu:ubuntu ~/<pasta>`.
- **`useradd: invalid user ID` no build:** `APP_UID` e `APP_GID` estão na mesma linha do `.env`.
- **Domínio com timeout, app `healthy`:** faltam as regras de entrada 80/443 na Oracle (passo 3a).
- **Bot não responde:** o log da subida deve ter três linhas `Added job`; com duas, `TELEGRAM_BOT_TOKEN` está vazio.
- **"START BOT" não abre nada:** o link precisa do Telegram instalado. Sem ele, envie ao bot `/start <código>`, com o que vem depois de `start=` no link.
- **Caddy não obtém o certificado:** DNS ainda não aponta para a VM, ou a porta 80/443 está fechada na security list ou no `iptables` (passo 3). `docker compose logs caddy`. Evite ficar reiniciando em loop: o Let's Encrypt tem limites de tentativas (ver `FEASIBILITY.md`).
- **`permission denied` em `/app/data`:** `APP_UID`/`APP_GID` do `.env` não batem com o dono de `./data`; ajuste e rode `docker compose up -d --build`.
- **Admin responde 503:** `ADMIN_PASSWORD` ou `SESSION_SECRET` vazios. **403 num POST:** o `Host` foi alterado por algum proxy.
- **App não sobe e o log reclama de `ADMIN_PASSWORD`/`SESSION_SECRET`:** tamanhos mínimos 12 e 32.
