output "instance_id" {
  value = aws_instance.connector.id
}

output "abrir_terminal" {
  description = "Terminal na instância pelo Session Manager (não há SSH)."
  value       = "aws ssm start-session --region ${var.region} --target ${aws_instance.connector.id}"
}

output "agenda" {
  description = "Agendamentos criados."
  value       = { for k, s in aws_scheduler_schedule.power : k => s.schedule_expression }
}
