# icn-connector

Agente que roda ao lado da máquina (impressora 3D ou CNC), expõe uma API HTTP
padronizada para a plataforma e gera um **recibo verificável** de cada trabalho
executado.

```
 plataforma (backend)  ──HTTP──▶  icn-connector  ──adapter──▶  máquina
                                   │                          ├─ simulator (sem hardware)
                                   │                          ├─ moonraker (Klipper, K1 com root)
                                   │                          ├─ creality  (K1 de fábrica, experimental)
                                   │                          └─ octoprint (REST)
                                   └─ receipts/<job_id>.json  (prova de execução)
```

## Tela de status (executável)

Baixe o `ICN-Conector.exe` (Windows) ou `ICN-Conector` (Linux) em
**Actions › connector-exe › Artifacts** ou na página de Releases do repositório e
abra. Para rodar a partir do código:

```bash
cd connector
uv sync
uv run icn-connector-gui
```

Na tela:

1. Escolha o **Tipo** de conexão. O **Simulador** funciona sem hardware.
2. Para uma impressora real, digite o **IP** e clique em **Detectar**. O conector
   descobre se ela tem Moonraker, OctoPrint ou o firmware de fábrica da Creality e
   preenche a porta.
3. Clique em **Conectar**. O status atualiza a cada 2 s: estado, temperaturas,
   progresso e tempo restante.
4. **Enviar G-code…** inicia um trabalho. Ao final, o recibo aparece na lista e
   pode ser verificado ou ter o hash copiado.

A configuração fica em `~/.icn-connector/config.json` (no Windows,
`C:\Users\<você>\.icn-connector\`), junto com os recibos e o log
`connector.log`. Na primeira execução o app gera um segredo próprio para assinar
os recibos.

Com **Expor API** marcado, a mesma API HTTP descrita abaixo fica disponível em
`http://127.0.0.1:8080`.

> O Windows pode mostrar o aviso do SmartScreen porque o executável não é
> assinado. Clique em *Mais informações › Executar assim mesmo*.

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

## Rodando pela linha de comando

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

## API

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
   `MachineAdapter` (`status`, `start_job`, `pause`, `resume`, `cancel`).
2. Registre em `adapters/__init__.py` (`ADAPTERS` e `build_adapter`).
3. Escreva testes com `httpx.MockTransport` (veja `tests/test_octoprint.py`).

Candidatos: Bambu Lab (MQTT local), PrusaLink e GRBL (serial, para CNC).

## Testes

```bash
uv run pytest
```
