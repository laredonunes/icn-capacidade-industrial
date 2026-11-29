variable "region" {
  type    = string
  default = "sa-east-1" # São Paulo
}

variable "env" {
  type    = string
  default = "demo"
}

variable "clerk_publishable_key" {
  type        = string
  description = "Publishable key do Clerk (pública; o backend deriva dela o issuer dos tokens)."
}

variable "groq_api_key" {
  type        = string
  description = "Chave da Groq para o copiloto entender o pedido. Vazia: o copiloto usa só as regras."
  default     = ""
  sensitive   = true
}

variable "cors_origins" {
  type        = list(string)
  description = "Origens do frontend autorizadas (CORS, azp do Clerk e upload no S3)."
  # GitHub Pages: a origem é só o domínio, sem o caminho do repositório
  default = ["https://laredonunes.github.io", "http://localhost:3000"]
}

variable "frontend_url" {
  type        = string
  description = "URL do site; usada no link de pareamento do conector."
  default     = "https://laredonunes.github.io/icn-capacidade-industrial"
}

variable "gcode_retention_days" {
  type    = number
  default = 30
}

variable "throttle_burst" {
  type    = number
  default = 50
}

variable "throttle_rate" {
  type    = number
  default = 20
}

variable "budget_email" {
  type        = string
  description = "E-mail que recebe os alertas de custo. Vazio = não cria o orçamento."
  default     = ""
}

variable "budget_limit_usd" {
  type    = number
  default = 10
}
