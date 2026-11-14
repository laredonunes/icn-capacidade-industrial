output "api_url" {
  value = aws_apigatewayv2_stage.default.invoke_url
}

output "gcode_bucket" {
  value = aws_s3_bucket.gcode.bucket
}

output "tables" {
  value = [for t in aws_dynamodb_table.this : t.name]
}

output "lambda_function" {
  value = aws_lambda_function.api.function_name
}
