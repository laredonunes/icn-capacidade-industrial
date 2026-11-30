variable "region" {
  type    = string
  default = "sa-east-1"
}

variable "instance_type" {
  description = "Tipo da instância. t4g.micro (ARM, 1 GB): o menor tipo ARM que as permissões da conta liberam."
  type        = string
  default     = "t4g.micro"
}

variable "extra_tags" {
  description = "Etiquetas a mais em todos os recursos, para contas cujas permissões só liberam recursos com uma etiqueta específica. Defina num arquivo local *.auto.tfvars (fora do git)."
  type        = map(string)
  default     = {}
}

variable "subnet_id" {
  description = "Sub-rede pública. Vazio: a primeira sub-rede da VPC padrão."
  type        = string
  default     = ""
}

variable "connector_ref" {
  description = "Tag ou commit do repositório de onde o conector é instalado."
  type        = string
  default     = "v0.3.2"
}

variable "connector_home_file" {
  description = "Arquivo local com a pasta ~/.icn-connector do conector atual (tar.gz em base64), para a instância assumir a mesma máquina do marketplace. Vazio: o conector sobe sem conta e é ligado com `icn-connector pair`. Ver README.md."
  type        = string
  default     = ""
}

variable "timezone" {
  description = "Fuso das datas de var.schedule."
  type        = string
  default     = "America/Sao_Paulo"
}

variable "schedule" {
  description = "Datas para desligar (stop) e ligar (start) a instância, no fuso de var.timezone, formato AAAA-MM-DDTHH:MM:SS. A instância já nasce ligada no apply."
  type = list(object({
    action = string
    at     = string
  }))
  # Padrão: desliga depois do anúncio dos finalistas (2/12). Se o time for à final,
  # acrescente pela linha de comando (sem commit) a janela de 12/12; ver README.md.
  default = [
    { action = "stop", at = "2026-12-03T00:00:00" },
  ]

  validation {
    condition     = alltrue([for s in var.schedule : contains(["start", "stop"], s.action)])
    error_message = "action deve ser \"start\" ou \"stop\"."
  }
  validation {
    condition     = alltrue([for s in var.schedule : can(regex("^\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2}$", s.at))])
    error_message = "at deve estar no formato AAAA-MM-DDTHH:MM:SS, sem fuso."
  }
}
