# icn-connector

Agente que roda ao lado das máquinas (impressoras 3D ou CNCs) do fornecedor. Ele
liga as máquinas à conta na plataforma, recebe os trabalhos reservados e devolve
um **recibo verificável** de cada um. É com esse recibo que a plataforma libera os
créditos ao fornecedor.

```
 plataforma (backend na AWS)  ◀──HTTPS──  icn-connector  ──adapter──▶  máquinas
   pareamento, reservas,                   │  (várias)                ├─ simulator (sem hardware)
   G-code no S3, pagamento                 │                          ├─ moonraker (Klipper, K1 com root)
                                           │                          ├─ creality  (K1 de fábrica, experimental)
                                           │                          └─ octoprint (REST)
                                           └─ receipts/<id>.json  (prova de execução)
```

O conector sempre inicia a conexão com a plataforma. Funciona atrás de roteador,
sem abrir portas. Recibos que não puderam ser entregues ficam numa fila em disco
(`cloud_outbox.json`) e são reenviados quando a internet volta.

## App do conector (executável)

Baixe o `ICN-Conector.exe` (Windows) ou `ICN-Conector` (Linux) em
**Actions › connector-exe › Artifacts** ou na página de Releases do repositório e
abra. Para rodar a partir do código:

```bash
cd connector
uv sync
uv run icn-connector-gui
```

Na tela:

1. **Conta na plataforma**: o endereço da plataforma já vem preenchido. Clique em
   **Conectar à conta**. O app mostra um código e abre o site. Entre na sua conta,
   confirme o código e pronto. A chave do conector fica em
   `credentials.json`, com permissão só do seu usuário. **Desconectar** apaga a chave.
2. **Impressoras**: **Adicionar…** abre o cadastro (nome, tipo de conexão, IP).
   **Detectar** descobre se a impressora tem Moonraker, OctoPrint ou o firmware de
   fábrica da Creality e preenche a porta. Cadastre quantas quiser. Na primeira
   execução já vem um **Simulador**, que funciona sem hardware.
3. Com o conector ligado à conta, as impressoras aparecem no site, na área do
   fornecedor. O conector já envia o que a máquina informa sobre si: limites
   dos eixos, velocidade e bico (Klipper), volume e modelo do perfil
   (OctoPrint), modelo (Creality de fábrica). Lá você completa preço por hora,
   região, materiais e agenda, e publica no marketplace.
4. No horário de cada reserva, o conector baixa o G-code, confere o SHA-256,
   imprime e envia o recibo. Reservas aparecem com **[reserva]** na lista.
5. **Impressora selecionada** mostra estado, temperaturas e progresso. Também dá
   para enviar um G-code manualmente, pausar, retomar e cancelar.

A configuração fica em `~/.icn-connector/` (no Windows,
`C:\Users\<você>\.icn-connector\`): `config.json`, `credentials.json`, os
recibos e o log `connector.log`. Na primeira execução o app gera um segredo
próprio para assinar os recibos. A variável `ICN_HOME` troca essa pasta.

> O Windows pode mostrar o aviso do SmartScreen porque o executável não é
> assinado. Clique em *Mais informações › Executar assim mesmo*.

### Sem tela (servidor, Raspberry Pi)

Usa o mesmo `config.json` do app:

```bash
uv run icn-connector pair                                           # mostra o código
uv run icn-connector printers                                       # lista as impressoras
uv run icn-connector agent                                          # roda e sincroniza
uv run icn-connector unpair
```

### Gerando o executável

```bash
uv sync --group build
uv run python packaging/build.py     # saída em connector/dist/
```

O PyInstaller só gera executável para o sistema em que roda. O `.exe` do Windows é
gerado pelo workflow `connector-exe` a cada push na `main`, e é anexado a um
Release quando há uma tag `v*`.

## Creality K1

A K1 roda o Creality OS, que é baseado em Klipper. Há dois caminhos:

| Modo | Adapter | O que funciona |
|---|---|---|
| **Root + Moonraker** (recomendado) | `moonraker`, porta 7125 | status, envio de G-code, pausar/retomar/cancelar |
| **Firmware de fábrica** | `creality`, porta 9999 | status e pausar/retomar/cancelar. **Não envia arquivos.** |

O root é habilitado na própria tela da K1 (*Configurações › Root*, em firmwares
recentes). Depois é preciso instalar o Moonraker, por exemplo com o
[Creality Helper Script](https://github.com/Guilouz/Creality-Helper-Script).

O adapter `creality` é **experimental**: o protocolo da porta 9999 não é
documentado pela Creality, e os nomes dos campos vêm de projetos da comunidade.
Antes de confiar nele, rode o comando abaixo com a K1 imprimindo e confira os campos:

```bash
uv run icn-connector probe 192.168.0.50     # mostra tudo o que a K1 envia
uv run icn-connector detect 192.168.0.50    # mostra quais interfaces respondem
```

## Uma impressora só, pela linha de comando

Para testes e desenvolvimento, configurada por variáveis de ambiente.

Requer [uv](https://docs.astral.sh/uv/) e Python 3.12+.

```bash
cd connector
uv sync
cp .env.example .env          # ajuste se quiser
set -a; source .env; set +a

uv run icn-connector serve    # API em http://127.0.0.1:8080/docs
```

Sem servidor, direto pela linha de comando:

```bash
uv run icn-connector status                     # estado da máquina
ICN_SIM_SPEED=10 uv run icn-connector run samples/cubo.gcode   # executa e imprime o recibo
uv run icn-connector verify receipts/<id>.json  # confere o recibo
```

### Usando uma impressora real com OctoPrint

1. No OctoPrint: *Settings › Application Keys* e gere uma chave.
2. Configure:
   ```bash
   export ICN_ADAPTER=octoprint
   export OCTOPRINT_URL=http://octopi.local
   export OCTOPRINT_API_KEY=...
   ```
3. `uv run icn-connector status` deve mostrar `"state": "idle"`.

## API local (opcional)

A API abaixo serve para testes locais com `icn-connector serve`. A plataforma não
usa: ela conversa com o conector pelo modo `agent`/app.

| Método | Rota | O que faz |
|---|---|---|
| GET | `/health` | conector no ar |
| GET | `/status` | estado, temperaturas, métricas e progresso |
| GET | `/job` | job em andamento (ou `null`) |
| POST | `/jobs` | envia G-code (multipart `file`) e inicia |
| POST | `/job/pause` · `/job/resume` · `/job/cancel` | controle |
| GET | `/receipts` · `/receipts/{id}` | recibos emitidos |
| GET | `/receipts/{id}/verify` | confere hash/assinatura |

Se `ICN_API_TOKEN` estiver definido, todas as rotas exigem
`Authorization: Bearer <token>`.

Estados normalizados: `offline`, `idle`, `working`, `paused`, `error`.

## Recibo de produção

Ao fim de cada job (concluído, cancelado ou com falha) o conector grava
`receipts/<job_id>.json`, que contém:

- `file_sha256`: hash do G-code executado;
- `telemetry_sha256`: hash de toda a telemetria coletada durante o job;
- `outcome`, `duration_s` e `final_progress`;
- `receipt_sha256`: hash do JSON canônico do recibo. É esse valor que vai
  on-chain ou serve de lastro para o token de capacidade/produção;
- `signature`: HMAC-SHA256 com `ICN_RECEIPT_SECRET`, se definido.

> Próximo passo: trocar o HMAC por assinatura Ed25519/ECDSA com uma chave por
> máquina, para que qualquer pessoa verifique o recibo sem conhecer o segredo.

## Adicionando uma máquina nova

1. Crie `src/icn_connector/adapters/<nome>.py` com uma subclasse de
   `MachineAdapter` (`status`, `start_job`, `pause`, `resume`, `cancel` e,
   opcional, `info` com modelo, limites e bico).
2. Registre em `adapters/__init__.py` (`ADAPTERS` e `build_adapter`).
3. Escreva testes com `httpx.MockTransport` (veja `tests/test_octoprint.py`).

Candidatos: Bambu Lab (MQTT local), PrusaLink e GRBL (serial, para CNC).

## Testes

```bash
uv run pytest
```
