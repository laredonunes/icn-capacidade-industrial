# ICN Capacidade Industrial

> Uma rede de capacidade produtiva distribuída: impressoras 3D e CNCs ociosas
> recebem trabalhos, e cada peça produzida gera um recibo verificável que lastreia
> o token de capacidade.

Projeto do time **ICN Capacidade Industrial** para o [Hack Brasil 2026](https://hackbrasil.com/),
trilha **Logística & automação**.

## O problema

Muitas impressoras 3D e CNCs passam a maior parte do tempo paradas, e quem
precisa de uma peça não sabe onde há capacidade disponível. Mesmo quando encontra,
não tem como confirmar que o trabalho foi executado como combinado.

## A solução

1. **Conector**: um agente que roda ao lado da máquina, fala com ela pela API do
   fabricante (OctoPrint e outros) e expõe uma interface única para a plataforma.
2. **Prova de execução**: cada job gera um recibo com o hash do arquivo executado e
   da telemetria coletada. O recibo não pode ser alterado sem que o hash mude.
3. **Tokenização da capacidade**: horas-máquina e trabalhos concluídos viram tokens
   lastreados nesses recibos. O token representa **capacidade produtiva e produção
   comprovada**. Não é participação, investimento nem promessa de rendimento.

## Estrutura

| Pasta | Conteúdo | Estado |
|---|---|---|
| [`connector/`](connector/) | agente da máquina (Python): adapters, API e recibos | ✅ tela de status (.exe), simulador, Creality K1, Klipper, OctoPrint |
| [`backend/`](backend/) | plataforma: cadastro de máquinas, fila de pedidos | a fazer |
| [`contracts/`](contracts/) | registro on-chain dos recibos / token de capacidade | a fazer |
| [`frontend/`](frontend/) | painel de máquinas e pedidos | a fazer |
| [`docs/`](docs/) | arquitetura e pitch | — |

## Início rápido (sem hardware)

```bash
cd connector
uv sync
ICN_SIM_SPEED=10 uv run icn-connector run samples/cubo.gcode
```

Veja [`connector/README.md`](connector/README.md) para a API completa e como
conectar uma impressora real.

## Time

- _nome_: conector e infraestrutura
- _nome_: ...

## Licença

[MIT](LICENSE)
