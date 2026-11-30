# Arquitetura e decisões técnicas

Visão de como as partes do ICN Capacidade Industrial se encaixam e por que foram
feitas assim. Para rodar e testar cada parte, veja os READMEs de
[`connector/`](../connector/README.md), [`backend/`](../backend/README.md) e
[`frontend/`](../frontend/README.md).

## Visão geral

```
                    ┌──────────────── nuvem (AWS sa-east-1) ────────────────┐
 navegador          │                                                       │
 site Next.js ──JWT (Clerk)──▶ API Gateway (HTTP API) ──▶ Lambda (FastAPI)  │
 (GitHub Pages)     │          limite de requisições          │      │      │
      │             │                                 DynamoDB ◀┘      │      │
      └── PUT/GET do G-code (URL pré-assinada) ──────────▶ S3 ◀────────┘      │
                    │                                                       │
 oficina            │                                                       │
 conector ──chave icn_ck_ (sempre de dentro para fora)──▶ /agent/*          │
   ├─ Klipper/Moonraker                                                     │
   ├─ OctoPrint                                                             │
   ├─ Creality K1 (firmware de fábrica)                                     │
   └─ simulador                                                             │
                    │                                                       │
 ERP do cliente/fornecedor ──chave icn_ek_──▶ /erp/*   ◀── webhooks assinados│
                    └───────────────────────────────────────────────────────┘
```

| Parte | Tecnologia | Onde roda |
|---|---|---|
| Conector | Python 3.12, executável PyInstaller (Windows/Linux) com tela Tk, ou modo sem tela | computador da oficina, ao lado das máquinas |
| API | FastAPI + Mangum | AWS Lambda arm64, 1024 MB, atrás de API Gateway HTTP |
| Dados | DynamoDB (sob demanda) e S3 | sa-east-1 |
| Site | Next.js 16 exportado como estático, Tailwind 4, Clerk | GitHub Pages |
| Infraestrutura | Terraform, estado remoto em S3 com trava em DynamoDB | `infra/` |

## Decisões principais

### O conector sempre chama a nuvem, nunca o contrário

As máquinas ficam em redes domésticas ou de oficina, atrás de roteador e NAT. Em
vez de exigir porta aberta, VPN ou IP fixo, o conector faz tudo de dentro para
fora: registra as impressoras, manda o status a cada poucos segundos
(heartbeat), pergunta se há trabalho (`GET /agent/jobs/next`) e envia o recibo.
Pedidos de cancelamento voltam na resposta do heartbeat. O backend nunca abre
conexão com a oficina.

### Um adapter por interface de máquina

Cada máquina expõe uma API diferente. O conector traduz todas para a mesma
interface (`adapters/base.py`): estado, temperaturas, progresso, enviar arquivo,
pausar, cancelar e, quando a máquina informa, os próprios limites (`info()`).

- **Klipper/Moonraker**: limites reais dos eixos, velocidade, aceleração e bico.
- **OctoPrint**: volume e modelo do perfil da impressora.
- **Creality K1 de fábrica**: modelo, lido pela porta 9999.
- **Simulador**: imprime um G-code em velocidade configurável, para demonstrar
  sem hardware.

Adicionar uma máquina nova é escrever um adapter; o resto do sistema não muda.

### Pareamento sem senha no conector

Fluxo parecido com o de login em TV: o conector pede um código curto
(`POST /pair/start`), a pessoa confirma o código no site já logada, e o conector
recebe uma chave própria (`icn_ck_<id>_<segredo>`) uma única vez. O backend guarda
só o SHA-256 do segredo. O conector nunca vê a senha da pessoa.

### Arquivo conferido antes de reservar

O consumidor envia o G-code direto para o S3 por uma URL pré-assinada (o arquivo
não passa pela Lambda). Antes de escolher o horário, a plataforma lê o arquivo
inteiro em streaming (`gcode.py`) e responde:

- **tempo**: o estimado pelo fatiador (Cura, PrusaSlicer, OrcaSlicer, Bambu
  Studio, Simplify3D) ou, se não houver, calculado pelos movimentos;
- **tamanho da peça**: limites dos movimentos que extrudam, com arcos G2/G3;
- **cabe na mesa?**: contra o volume da máquina, que vem, por ordem de
  preferência, do cadastro, dos limites lidos da máquina ou do catálogo;
- **quantos blocos de 30 min reservar**, com 10% de folga.

Se a peça não cabe, a reserva é recusada antes de qualquer crédito ser
bloqueado. Arquivos enviados e não reservados expiram em 1 dia (regra de ciclo de
vida do S3).

### Catálogo de modelos aberto e atualizado sozinho

O volume de 425 modelos de 75 fabricantes vem dos perfis abertos do OrcaSlicer
(`backend/scripts/import_printer_models.py`). Um workflow mensal regera o
catálogo, roda os testes e abre um PR se algo mudou. O dono escolhe o modelo e o
cadastro se preenche sozinho.

### Tempo calibrado pelo histórico de cada máquina

Fatiadores erram de forma consistente numa mesma máquina. A cada recibo de
impressão concluída, a plataforma guarda a razão tempo real ÷ tempo estimado.
Depois de 3 impressões, a mediana das últimas razões corrige as próximas
estimativas daquela máquina. Razões fora de 0,5–3 são descartadas (pausa longa,
arquivo errado).

### Reserva sem dupla venda

Cada impressora tem um contador `booking_version`. A reserva grava, numa única
transação do DynamoDB: a reserva nova, o contador incrementado (só se ainda
estiver no valor lido), os créditos bloqueados na carteira (só se houver saldo) e
o lançamento no extrato. Duas pessoas reservando o mesmo horário ao mesmo tempo:
uma ganha, a outra recebe 409 e escolhe outro horário.

### Recibo de produção verificável

Ao terminar, o conector gera um recibo (`connector/src/icn_connector/proof.py`):

- SHA-256 do arquivo executado;
- SHA-256 encadeado de toda a telemetria coletada;
- duração, resultado (concluído, cancelado, falhou) e progresso final;
- `receipt_sha256`, o hash do próprio recibo em JSON canônico.

A plataforma recalcula o hash e cruza com a reserva que ela mesma despachou:
mesma impressora, mesmo arquivo (SHA-256 do G-code) e mesma reserva. Qualquer
divergência torna o recibo inválido e devolve os créditos. A página
`/recibo/?id=...` mostra a conferência para qualquer pessoa, sem login.

Limite conhecido: o recibo também leva uma assinatura HMAC com um segredo local
do conector, que o backend não confere. A autenticidade vem da chave do conector
usada no envio. O próximo passo é assinar com chave assimétrica (Ed25519) para
verificação pública.

### Créditos de hora-máquina, não token de investimento

Créditos são comprados (simulado nesta versão), bloqueados na reserva e pagos ao
fornecedor só com recibo válido. Falha, cancelamento, recibo inválido ou horário
perdido devolvem ao consumidor. Os créditos não rendem e não podem ser
negociados. Cada movimento é uma transação com lançamento no extrato.

### Integração com ERP: pagamento aprovado pela NFS-e

Para clientes que exigem nota fiscal, o recibo válido não paga na hora: a
reserva fica em `awaiting_invoice` e a plataforma monta o pedido de nota (CNPJs,
valor e código da reserva). O fornecedor envia o XML da NFS-e pelo site ou pela
API do ERP; a plataforma lê o leiaute da NFS-e Nacional e confere tudo contra o
pedido antes de pagar. Os ERPs recebem webhooks assinados com HMAC-SHA256.
Documentação completa no site, em `/integracao-erp`.

Na demonstração, a assinatura digital do XML não é conferida e notas de
homologação são aceitas. Em produção, a nota deve ser consultada pela chave de
acesso no Ambiente de Dados Nacional.

### Copiloto de engenharia: o modelo entende, a plataforma escolhe

`POST /copilot` recebe o pedido em texto livre. Um modelo da Groq
(`openai/gpt-oss-120b`, resposta em JSON, temperatura 0) só transforma o texto
em requisitos: medidas em mm, material, cidade, UF, quantidade e prazo. O
resultado é validado (Pydantic) e os campos em branco são completados por regras
fixas (expressões regulares). O prazo vem sempre das regras, porque contar dias
da semana é conta de calendário e o modelo erra.

A busca é código da plataforma, sem modelo: a peça cabe no volume em alguma
rotação de 90°, a máquina trabalha com o material e tem horário livre nos
próximos 7 dias (ou até o prazo). A ordem é mesma cidade, mesma UF, online,
horário mais cedo e preço. Máquinas, preços, motivos e links saem só do banco,
então o modelo não tem como inventá-los.

Sem chave, com erro ou com demora acima de 8 s, o copiloto continua funcionando
só com as regras e diz isso na tela. A rota exige login e tem limite de 20
pedidos por pessoa por hora.

### Chat de dúvidas da página inicial

`POST /faq` é público, porque a página inicial não pede login. O modelo da Groq
responde só a partir de uma ficha de fatos da plataforma (`backend/src/icn_backend/faq.py`),
sem ferramentas e sem dados de conta, em até 3 frases. A pergunta tem até 300
caracteres e o histórico até 6 mensagens. O limite é de 15 perguntas por IP por
hora e 300 por hora por instância. Sem chave, com erro ou no limite, o site usa as
respostas prontas por palavra-chave.

## Dados

DynamoDB, sob demanda, uma tabela por entidade:

| Tabela | Chave | Índices | Observação |
|---|---|---|---|
| `pairings` | `device_hash` | `user_code` | expira em 10 min (TTL) |
| `connectors` | `connector_id` | `owner_id` | guarda só o hash da chave |
| `printers` | `printer_id` | `connector_id`, `owner_id`, `published` | cadastro em `doc`; telemetria e histórico de tempo em atributos à parte, para o heartbeat não sobrescrever edições do dono |
| `reservations` | `reservation_id` | `printer_id`, `consumer_id`, `connector_id` (com `start`) | mudança de estado condicionada ao estado anterior |
| `wallets` | `user_id` | — | saldo, bloqueado, dados da empresa e hash da chave do ERP; recuperação no tempo ligada |
| `ledger` | `user_id` + `entry_id` | — | extrato; recuperação no tempo ligada |

S3: G-code das reservas (`reservations/`) e envios antes de reservar
(`uploads/`, expiram em 1 dia). Bucket privado, criptografado, acesso só por URL
pré-assinada.

## Segurança

- **Pessoas**: JWT do Clerk validado pela chave pública da instância. O backend
  não guarda senha nem usa a chave secreta do Clerk.
- **Conectores e ERPs**: chaves próprias, guardadas só como SHA-256, comparadas
  em tempo constante, trocáveis pelo dono.
- **Isolamento**: cada rota confere se o recurso é da conta (reserva, impressora,
  conector); recurso de outra conta responde 404.
- **Arquivos**: sem passar pela Lambda; URLs pré-assinadas com validade curta;
  limite de 50 MB.
- **Webhooks**: só HTTPS para nomes públicos (sem IP, `localhost` ou nomes
  internos), uma tentativa de 3 s, nunca derruba a operação principal.
- **XML da NFS-e**: recusa DOCTYPE e ENTITY, limite de 200 kB.
- **Copiloto**: só o texto do pedido vai para a Groq (nada da conta), até 500
  caracteres; a tela avisa para não escrever dados pessoais. A chave fica em
  segredo do GitHub e chega à Lambda pelo Terraform.
- **Custo**: limite de requisições no API Gateway e, quando configurado, alerta de orçamento na AWS.
- **Dependências**: Dependabot mensal para ações, backend, conector e site, com
  testes rodando em cada PR.

## Entrega contínua

| Workflow | Quando | O que faz |
|---|---|---|
| `backend` | push e PR | testes (pytest com moto, sem AWS); deploy com Terraform só disparado na mão |
| `connector` | push e PR | testes do conector |
| `connector-exe` | push, PR e tag `v*` | gera os executáveis de Windows e Linux; na tag, publica o Release |
| `frontend-pages` | push e PR | tipos e build; no push na `main`, publica no GitHub Pages |
| `printer-models` | todo dia 1 | regera o catálogo e abre PR se mudou |

## Limites conhecidos e próximos passos

- Pagamento real dos créditos (hoje simulado), com Pix.
- Assinatura assimétrica do recibo, para que qualquer pessoa confira a autoria
  sem precisar do segredo da máquina.
- NFS-e: consulta pela chave no Ambiente de Dados Nacional, assinatura conferida,
  prazo para a nota e fila com novas tentativas para os webhooks.
- Expiração das reservas vencidas roda quando alguém consulta; em escala, trocar
  por um agendador.
- CNCs: o modelo de dados já prevê o tipo de máquina, mas ainda não há adapter.
