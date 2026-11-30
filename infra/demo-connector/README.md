# Conector de demonstração na AWS, com data para desligar

Uma instância EC2 pequena que roda o ICN Conector com a impressora simulada, para
o marketplace ter uma máquina online durante a avaliação sem depender de um
computador pessoal ligado. Ela nasce ligada no `terraform apply` e é desligada
sozinha na data marcada.

É uma pilha separada de `infra/app`: criar ou destruir a instância não toca na API.

> Aplicada em 30/11/2026: é esta instância que mantém a máquina simulada da
> demonstração online.

## O que é criado

| Recurso | Para quê |
|---|---|
| EC2 `t4g.micro` (ARM, 1 GB, Amazon Linux 2023), disco de 8 GB | roda o conector como serviço `systemd`, com reinício automático |
| Grupo de segurança sem nenhuma porta de entrada | o conector só faz chamadas de saída; manutenção pelo Session Manager |
| Agendamentos do EventBridge Scheduler | desligam (e, se quiser, religam) a instância nas datas de `schedule` |
| Parâmetro cifrado no Parameter Store (opcional) | leva a identidade do conector atual para a instância |

## Custo

Estimativa para `sa-east-1`, a conferir na [tabela de preços da AWS](https://aws.amazon.com/ec2/pricing/on-demand/):
a instância, o IP público e o disco somam cerca de US$ 0,45 por dia ligada. De 30/11
a 3/12 fica perto de US$ 1,50. Desligada, cobra só o disco (cerca de US$ 0,04 por dia).
O agendador e o parâmetro ficam dentro do nível gratuito. Para zerar: `terraform destroy`.

Escolhas que seguram o custo: menor tipo de instância, créditos de CPU no modo
`standard` (sem cobrança extra), IP público em vez de NAT, sem IP fixo, sem
balanceador e sem monitoramento detalhado.

## Passo a passo

Requer Terraform 1.6+ e credenciais da AWS com permissão para EC2, IAM, SSM e
EventBridge Scheduler. A política de `infra/iam-deployer-policy.json` **não** cobre
esses serviços: use um usuário administrador.

### 1. Empacotar a identidade do conector atual (recomendado)

Assim a instância assume a **mesma** máquina que já está publicada no marketplace,
com o mesmo endereço e o mesmo histórico. No computador onde o conector roda hoje:

```bash
# Linux / macOS / Git Bash no Windows (a pasta no Windows é C:\Users\<você>\.icn-connector)
tar czf - -C ~/.icn-connector config.json credentials.json | base64 -w0 > connector-home.b64
```

O arquivo contém a chave do conector: **não faça commit dele** (o `.gitignore` já
ignora `*.b64` nesta pasta) e apague depois do `apply`.

Sem esse passo, a instância sobe com um simulador novo, sem conta. Nesse caso, abra
um terminal nela (saída `abrir_terminal`) e ligue o conector à conta:

```bash
cd /opt/icn/connector
sudo -u icn env HOME=/home/icn ICN_HOME=/var/lib/icn-connector uv run --frozen --no-dev icn-connector pair
sudo systemctl restart icn-connector
```

Depois publique a máquina nova em *Fornecedor › Minhas máquinas*.

### 2. Desligar o conector do computador

Nunca deixe dois conectores com a mesma identidade ligados ao mesmo tempo: eles
disputam os mesmos trabalhos. Feche o app (ou pare o `agent`) antes do `apply`.

### 3. Etiquetas exigidas pela conta (se houver)

Se as permissões da conta só liberam recursos com uma etiqueta específica, crie
nesta pasta um arquivo local `etiquetas.auto.tfvars` (o `.gitignore` ignora
`*.tfvars`). O Terraform lê o arquivo sozinho em todo `plan`, `apply` e `destroy`:

```hcl
extra_tags = { Projeto = "valor-exigido-pela-conta" }
```

### 4. Aplicar

```bash
cd infra/demo-connector
terraform init
terraform plan  -var connector_home_file=connector-home.b64
terraform apply -var connector_home_file=connector-home.b64
```

A instalação leva alguns minutos. Confira no marketplace que a máquina voltou a
ficar "Pronta" e faça uma reserva de teste até o recibo.

### 5. Datas para desligar e ligar

O padrão desliga em **3/12/2026 às 00:00** (horário de Brasília), depois do anúncio
dos finalistas. As datas vêm da variável `schedule` e podem ser trocadas na linha
de comando, sem commit (importante no congelamento do repositório):

```bash
# finalista: desliga em 3/12, religa na manhã da final e desliga de novo à meia-noite
terraform apply -var connector_home_file=connector-home.b64 -var 'schedule=[
  { action = "stop",  at = "2026-12-03T00:00:00" },
  { action = "start", at = "2026-12-12T06:00:00" },
  { action = "stop",  at = "2026-12-13T00:00:00" },
]'
```

Use datas futuras. Cada item é um agendamento de execução única.

### 6. Ver o que está acontecendo

```bash
aws ssm start-session --region sa-east-1 --target <instance_id>   # saída abrir_terminal
sudo journalctl -u icn-connector -f      # log do conector
sudo cat /var/log/icn-setup.log          # log da instalação
```

### 7. Encerrar

```bash
terraform destroy -var connector_home_file=connector-home.b64
```

Se o arquivo `.b64` já foi apagado, `terraform destroy` sem a variável também funciona.

## Hack Brasil: congelamento

O regulamento permite manter a demo no ar, sem mudanças, entre 30/11 às 23h59 e a
final. Suba a instância e troque o conector de lugar **antes** do prazo; depois
dele, só as datas de ligar e desligar mudam, pela linha de comando.
