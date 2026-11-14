# icn-connector

Agente que roda ao lado da máquina (impressora 3D ou CNC), expõe uma API HTTP
padronizada para a plataforma e gera um **recibo verificável** de cada trabalho
executado.

```
 plataforma (backend)  ──HTTP──▶  icn-connector  ──adapter──▶  máquina
                                   │                          ├─ simulator (sem hardware)
                                   │                          └─ OctoPrint (REST)
                                   └─ receipts/<job_id>.json  (prova de execução)
```

## Rodando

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

Candidatos: Klipper/Moonraker, Bambu Lab (MQTT local), PrusaLink e GRBL (serial).

## Testes

```bash
uv run pytest
```
