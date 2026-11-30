# Conector de demonstração numa instância EC2 pequena, com data para desligar.
#
# Para que serve: manter a impressora simulada do marketplace online durante a
# avaliação do Hack Brasil sem depender de um computador pessoal ligado.
# É uma pilha separada de infra/app (estado próprio): criar ou destruir esta
# instância não toca na API. Passo a passo em README.md.
#
#   cd infra/demo-connector && terraform init && terraform apply

terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 5.70" }
  }
  backend "s3" {
    bucket         = "icn-tfstate-017851678763"
    key            = "demo-connector/terraform.tfstate"
    region         = "sa-east-1"
    dynamodb_table = "icn-tf-locks"
    encrypt        = true
  }
}

provider "aws" {
  region = var.region
  default_tags {
    # Projeto=3dprinttoken: as permissões da conta só liberam recursos com essa etiqueta
    tags = { Projeto = "3dprinttoken", Project = "icn-capacidade-industrial", ManagedBy = "terraform", Stack = "demo-connector" }
  }
}

data "aws_caller_identity" "current" {}

locals {
  name       = "icn-demo-connector"
  account_id = data.aws_caller_identity.current.account_id
  param_name = "/icn/demo-connector/home"
  # pasta ~/.icn-connector do conector atual (config.json + credentials.json), em tar.gz base64
  connector_home = var.connector_home_file == "" ? "" : trimspace(file(var.connector_home_file))
  has_home       = local.connector_home != ""
  subnet_id      = var.subnet_id != "" ? var.subnet_id : sort(data.aws_subnets.default.ids)[0]
}

# ---- rede: VPC padrão, sem nenhuma porta de entrada ---------------------------

data "aws_vpc" "default" {
  default = true
}

data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }
  filter {
    name   = "default-for-az"
    values = ["true"]
  }
}

# O conector só faz chamadas de saída (HTTPS para a API). Nada entra: nem SSH.
# O acesso para manutenção é pelo Session Manager (aws ssm start-session).
resource "aws_security_group" "connector" {
  name        = local.name
  description = "ICN conector de demonstracao: so saida"
  vpc_id      = data.aws_vpc.default.id

  egress {
    description = "saida para a API, GitHub e repositorios de pacotes"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

# ---- identidade do conector (opcional) ----------------------------------------

# Guardada cifrada no Parameter Store (nível padrão, sem custo). A instância lê
# no primeiro boot. Sem ela, o conector sobe sem conta e é ligado com `pair`.
resource "aws_ssm_parameter" "home" {
  count = local.has_home ? 1 : 0
  name  = local.param_name
  type  = "SecureString"
  value = local.connector_home

  lifecycle {
    precondition {
      condition     = length(local.connector_home) <= 4096
      error_message = "A pasta do conector passou de 4096 caracteres em base64 (limite do Parameter Store padrão). Empacote só config.json e credentials.json."
    }
  }
}

# ---- permissões da instância --------------------------------------------------

resource "aws_iam_role" "instance" {
  name = local.name
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ec2.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy_attachment" "ssm" {
  role       = aws_iam_role.instance.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_role_policy" "read_home" {
  count = local.has_home ? 1 : 0
  name  = "ler-identidade-do-conector"
  role  = aws_iam_role.instance.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = "ssm:GetParameter"
        Resource = "arn:aws:ssm:${var.region}:${local.account_id}:parameter${local.param_name}"
      },
      {
        Effect    = "Allow"
        Action    = "kms:Decrypt"
        Resource  = "arn:aws:kms:${var.region}:${local.account_id}:key/*"
        Condition = { StringEquals = { "kms:ViaService" = "ssm.${var.region}.amazonaws.com" } }
      },
    ]
  })
}

resource "aws_iam_instance_profile" "instance" {
  name = local.name
  role = aws_iam_role.instance.name
}

# ---- instância ----------------------------------------------------------------

data "aws_ssm_parameter" "ami" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64"
}

resource "aws_instance" "connector" {
  ami                         = data.aws_ssm_parameter.ami.value
  instance_type               = var.instance_type
  subnet_id                   = local.subnet_id
  vpc_security_group_ids      = [aws_security_group.connector.id]
  associate_public_ip_address = true # saída para a internet sem NAT (NAT custaria bem mais)
  iam_instance_profile        = aws_iam_instance_profile.instance.name

  # "standard": sem cobrança extra de CPU se a instância passar da cota de créditos
  credit_specification {
    cpu_credits = "standard"
  }

  metadata_options {
    http_tokens = "required"
  }

  root_block_device {
    volume_type = "gp3"
    volume_size = 8
    encrypted   = true
    tags        = { Projeto = "3dprinttoken", Name = "icn-demo-connector" } # default_tags não chega ao disco
  }

  user_data = templatefile("${path.module}/user_data.sh.tftpl", {
    region        = var.region
    connector_ref = var.connector_ref
    param_name    = local.has_home ? local.param_name : ""
  })
  user_data_replace_on_change = true

  tags = { Name = local.name }

  lifecycle {
    ignore_changes = [ami] # AMI nova não deve recriar a instância no meio da avaliação
  }

  depends_on = [aws_ssm_parameter.home, aws_iam_role_policy.read_home]
}

# ---- agenda: datas para desligar e ligar --------------------------------------

resource "aws_iam_role" "scheduler" {
  name = "${local.name}-agenda"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "scheduler.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = { StringEquals = { "aws:SourceAccount" = local.account_id } }
    }]
  })
}

resource "aws_iam_role_policy" "scheduler" {
  name = "ligar-e-desligar-o-conector"
  role = aws_iam_role.scheduler.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["ec2:StartInstances", "ec2:StopInstances"]
      Resource = aws_instance.connector.arn
    }]
  })
}

# Um agendamento de execução única por item de var.schedule. Parada: a instância
# deixa de cobrar hora de máquina e IP público; fica só o disco (centavos por dia).
resource "aws_scheduler_schedule" "power" {
  for_each = { for s in var.schedule : "${s.action}-${replace(replace(s.at, ":", ""), "-", "")}" => s }

  name                         = "${local.name}-${each.key}"
  description                  = "ICN conector de demonstracao: ${each.value.action} em ${each.value.at} (${var.timezone})"
  schedule_expression          = "at(${each.value.at})"
  schedule_expression_timezone = var.timezone

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = "arn:aws:scheduler:::aws-sdk:ec2:${each.value.action}Instances"
    role_arn = aws_iam_role.scheduler.arn
    input    = jsonencode({ InstanceIds = [aws_instance.connector.id] })
  }
}
