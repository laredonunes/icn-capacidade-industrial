# ICN Capacidade Industrial

> Um marketplace de capacidade produtiva: impressoras 3D paradas recebem trabalhos
> de quem precisa de peças, e cada impressão concluída gera um recibo verificável
> que libera o pagamento ao fornecedor.

Projeto do time **ICN Capacidade Industrial** para o [Hack Brasil 2026](https://hackbrasil.com/),
trilha **Logística & Automação**.

![O fluxo em 20 segundos: marketplace, Copiloto, envio do G-code e reserva, a máquina executando pelo conector e o recibo válido](docs/img/fluxo.gif)

*Do pedido ao recibo: marketplace, Copiloto, reserva com o G-code, execução pelo conector e prova de produção.*

## Para avaliar

| | |
|---|---|
| **Vídeo de apresentação** | https://youtu.be/sd1erXLq5VI · [cópia no repositório](docs/video/apresentacao.mp4) |
| **Roteiro de 5 minutos** | https://laredonunes.github.io/icn-capacidade-industrial/demo/ |
| Site no ar | https://laredonunes.github.io/icn-capacidade-industrial/ |
| Recibo público (sem login) | [recibo de uma impressão concluída](https://laredonunes.github.io/icn-capacidade-industrial/recibo/?id=b086fd46022943c4bfbef38f42caccad) · [o mesmo em JSON](https://f4036ox3o8.execute-api.sa-east-1.amazonaws.com/public/receipts/b086fd46022943c4bfbef38f42caccad) |
| Arquivos de exemplo | [`cubo.gcode`](https://laredonunes.github.io/icn-capacidade-industrial/exemplos/cubo.gcode) · [`nfse-invalida.xml`](https://laredonunes.github.io/icn-capacidade-industrial/exemplos/nfse-invalida.xml) |
| Integração com ERP | [API e webhooks (HMAC-SHA256)](https://laredonunes.github.io/icn-capacidade-industrial/integracao-erp/) |
| API (AWS, sa-east-1) | https://f4036ox3o8.execute-api.sa-east-1.amazonaws.com/health |
| ICN Conector (Windows e Linux) | [última versão](https://github.com/laredonunes/icn-capacidade-industrial/releases/latest) |

**Acesso de teste**: na tela [Entrar](https://laredonunes.github.io/icn-capacidade-industrial/entrar/),
crie uma conta em um minuto; a mesma conta reserva e oferece máquinas. A compra de
créditos é simulada, então qualquer conta consegue reservar. A NFS-e de exemplo válida é gerada para cada reserva,
na página da máquina do fornecedor.

**Por que Logística & Automação**: o projeto trata capacidade produtiva como um recurso
logístico. Ele localiza a máquina ociosa certa para cada peça (região, material, tamanho da
mesa, agenda), aloca o horário em blocos de 30 minutos e automatiza a execução de ponta a
ponta: o conector baixa o arquivo, confere o hash, opera a máquina e devolve um recibo com o
SHA-256 do arquivo e da telemetria. A liberação do pagamento também é automática, pelo recibo
e, para empresas, pela conferência do XML da NFS-e.

**O que são os créditos**: unidades pré-pagas de reserva operacional de hora-máquina. Servem
só para reservar horários nas máquinas da plataforma. Não são criptoativo nem token
negociável, não rendem e não podem ser negociados ou revendidos. Nesta versão a compra é
simulada.

## O problema

Muitas impressoras 3D passam a maior parte do tempo paradas, e quem precisa de uma
peça não sabe onde há capacidade disponível. Mesmo quando encontra, não sabe se a
peça cabe na máquina nem quanto tempo vai levar, e não tem como confirmar que o
trabalho foi executado como combinado.

### Em números

- A indústria brasileira usou **70%** da capacidade instalada em outubro de 2026 (Sondagem Industrial, CNI): quase um terço do parque ficou parado.
- A importação de impressoras 3D de plástico somou **US$ 98 milhões** em 12 meses, alta de **271%** (MDIC/Comex Stat): o número de máquinas cresce rápido.
- Só **4%** das empresas com dez ou mais pessoas fizeram impressão 3D, e 81% das que fazem imprimem para uso próprio (TIC Empresas 2025, Cetic.br): o acesso é concentrado.

Fontes, links, ressalvas e mais dados em [`docs/estudo-do-problema.md`](docs/estudo-do-problema.md).

## A solução

1. **Conector**: um app que roda ao lado da máquina, na rede local. Ele fala com a
   impressora pela API dela (Klipper/Moonraker, OctoPrint, Creality K1), lê os
   limites reais da máquina e mantém a plataforma informada. É sempre ele que
   chama a nuvem, então funciona atrás do roteador sem abrir porta.
2. **Marketplace**: o fornecedor publica a máquina com preço por hora, região,
   materiais e agenda. O consumidor envia o G-code **antes** de reservar: a
   plataforma diz se a peça cabe na mesa e quanto tempo vai levar, e sugere
   quantos blocos de 30 minutos reservar.
3. **Prova de execução**: cada impressão gera um recibo com o hash do arquivo
   executado e da telemetria coletada. O recibo não pode ser alterado sem que o
   hash mude, e qualquer pessoa pode conferi-lo pelo link público.
4. **Integração com ERP**: para clientes com ERP, o pagamento ao fornecedor só
   sai com a nota fiscal de serviço (NFS-e). A plataforma confere o XML da nota
   contra a reserva (CNPJs, valor e código da reserva) e avisa os ERPs por
   webhook. Veja a [documentação da integração](https://laredonunes.github.io/icn-capacidade-industrial/integracao-erp/).
5. **Copiloto de engenharia**: a pessoa escreve o pedido em texto livre ("peça
   de 15 × 8 × 4 cm em PETG em Campinas até sexta") e recebe as máquinas
   publicadas que servem, com o motivo e o primeiro horário livre. Um modelo de
   IA (Groq) só extrai medidas, material, lugar e prazo; quem escolhe as
   máquinas é a busca da plataforma, então nada é inventado. Pede login.
6. **Chat de dúvidas**: na página inicial, aberto a qualquer pessoa. Responde
   sobre reservas, pagamento, arquivos, NFS-e e copiloto com o mesmo modelo da
   Groq, mas só a partir de uma ficha de fatos da plataforma, sem dados de conta
   e com limite de perguntas por IP. Se a IA não responder, usa respostas prontas.
7. **Créditos de hora-máquina**: o consumidor reserva com créditos, que ficam
   bloqueados. Um recibo válido de impressão concluída paga o fornecedor;
   falha, cancelamento ou recibo inválido devolvem os créditos. Os créditos só
   servem para reservar: não são investimento, não rendem e não podem ser
   negociados. A compra de créditos é simulada nesta versão.

### Tempo e tamanho da peça

- **Análise do G-code**: lê o tempo estimado pelo fatiador (Cura, PrusaSlicer,
  OrcaSlicer, Bambu Studio, Simplify3D) ou calcula pelos movimentos, e mede a
  peça pelos movimentos que extrudam.
- **Catálogo de modelos**: 425 modelos de 75 fabricantes, com mesa e volume de
  impressão, importados dos perfis abertos do OrcaSlicer e atualizados por um
  workflow mensal.
- **Limites reais**: quando a máquina informa os próprios limites (Klipper,
  OctoPrint), eles valem mais que o catálogo.
- **Calibração**: cada recibo compara o tempo real com o estimado. Depois de 3
  impressões, as estimativas daquela máquina passam a ser corrigidas pelo
  histórico dela.

## Telas

Capturas do site no ar, com a máquina simulada e a empresa de teste da demonstração.

**Copiloto de engenharia**: o pedido em texto vira medidas, material, quantidade e prazo, e a
busca devolve as máquinas publicadas que servem, com o primeiro horário livre.

![Copiloto de engenharia indicando uma máquina para uma peça de 120 × 90 × 25 mm em PLA](docs/img/copiloto.jpg)

**Análise do G-code antes de reservar**: tempo estimado, tamanho da peça e se ela cabe na mesa.

![Página da máquina com o G-code analisado: cerca de 4 minutos, 20 × 20 × 20 mm, cabe na mesa](docs/img/analise-gcode.jpg)

**Pagamento liberado pela NFS-e**: a reserva concluída com a nota conferida (CNPJs, valor e código).

![Reserva concluída com a NFS-e conferida e o pagamento liberado ao fornecedor](docs/img/nfse-conferida.jpg)

**Prova de produção**: o recibo gerado pelo conector e conferido pela plataforma.

![Recibo válido com o hash do arquivo, horários e resultado da impressão](docs/img/recibo.jpg)

## Como funciona

Do pedido ao pagamento, sem intervenção manual entre a reserva e o recibo:

```mermaid
sequenceDiagram
    autonumber
    actor C as Cliente
    participant P as Plataforma
    participant K as ICN Conector
    participant M as Máquina
    actor F as Fornecedor

    F->>P: Publica a máquina com preço, região e agenda
    C->>P: Descreve a peça ao Copiloto ou busca no marketplace
    C->>P: Envia o G-code
    P-->>C: Tempo estimado, se cabe na mesa e blocos de 30 min
    C->>P: Reserva o horário
    Note over P: Créditos de hora-máquina bloqueados
    K->>P: Consulta os trabalhos, sempre de dentro para fora
    P-->>K: G-code e SHA-256 esperado
    K->>M: Confere o hash e executa
    M-->>K: Telemetria
    K->>P: Recibo com SHA-256 do arquivo e da telemetria
    alt Recibo válido
        P->>F: Créditos liberados, para empresas após conferir a NFS-e
    else Falha ou recibo inválido
        P->>C: Créditos devolvidos
    end
```

As peças e onde cada uma roda (detalhes em [`docs/arquitetura.md`](docs/arquitetura.md)):

```
 site (Next.js + Clerk) ──▶ API Gateway ──▶ Lambda (FastAPI) ──▶ DynamoDB
        │                                          │
        └── envio do G-code (URL pré-assinada) ──▶ S3
 conector (1..N impressoras) ──▶ /agent/*  (status, trabalhos, recibos)
 /copilot e /faq ──▶ Groq (só interpreta o texto; busca e respostas usam dados da plataforma)
```

## Estrutura

| Pasta | Conteúdo |
|---|---|
| [`connector/`](connector/) | app da máquina (Python): adapters Klipper/Moonraker, OctoPrint, Creality K1 e simulador; tela de status (.exe); recibos |
| [`backend/`](backend/) | API (FastAPI no AWS Lambda): pareamento, marketplace, reservas, análise do G-code, catálogo, créditos, NFS-e, copiloto e chat |
| [`frontend/`](frontend/) | site (Next.js estático no GitHub Pages): marketplace, copiloto, reservas, carteira, área do fornecedor, chat de dúvidas |
| [`infra/`](infra/) | Terraform da AWS (sa-east-1) |

## Experimente

**Sem login**: abra o [site](https://laredonunes.github.io/icn-capacidade-industrial/)
e pergunte no chat de dúvidas da página inicial, ou veja um
[recibo público](https://laredonunes.github.io/icn-capacidade-industrial/recibo/?id=b086fd46022943c4bfbef38f42caccad).
O [roteiro de avaliação](https://laredonunes.github.io/icn-capacidade-industrial/demo/) tem o passo a passo.

**Com login** (botão *Entrar*): veja o marketplace e peça uma máquina ao
*Copiloto de engenharia*, por exemplo "peça de 12 × 9 × 2,5 cm em PLA para BH".

**Sem hardware**, o conector com uma impressora simulada:

```bash
cd connector
uv sync
ICN_SIM_SPEED=10 uv run icn-connector run samples/cubo.gcode
```

**Com uma máquina**: baixe o [conector](https://github.com/laredonunes/icn-capacidade-industrial/releases/latest),
abra, entre no site com o código que ele mostra e publique a máquina em
*Fornecedor*. Detalhes em [`connector/README.md`](connector/README.md).

## Testes

```bash
cd backend && uv run pytest      # API
cd connector && uv run pytest    # conector
cd frontend && npm ci && npx tsc --noEmit && npx next build   # site
```

Os três rodam no GitHub Actions a cada push e pull request.

## Time

- Eduardo Barros: fundador, responsável pela parte industrial
- Luiza: fundadora, responsável pela parte de produto
- [Laredo Nunes](https://github.com/laredonunes): desenvolvedor
- [Roberto](https://github.com/otrebor-dev): desenvolvedor

## Licença

[MIT](LICENSE)
