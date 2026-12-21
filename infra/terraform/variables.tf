variable "vpc_id" {
  description = "VPC ID for isolated data tier security groups"
  type        = string
  default     = "vpc-0a1b2c3d4e5f67890"
}

variable "vpc_cidr" {
  description = "Primary VPC CIDR block for restricted egress rules"
  type        = string
  default     = "10.0.0.0/16"
}

variable "backend_sg_id" {
  description = "Security Group ID attached to the backend ECS/EKS workload"
  type        = string
  default     = "sg-0backend123456789"
}

variable "subnet_ids" {
  description = "Private subnet IDs for OpenSearch and EMR clusters"
  type        = list(string)
  default     = ["subnet-01111111111111111", "subnet-02222222222222222"]
}

variable "rotator_role_arn" {
  description = "Least-privilege IAM role ARN for Secrets Manager rotation Lambda"
  type        = string
  default     = "arn:aws:iam::123456789012:role/platform-secret-rotator-role"
}

variable "emr_service_role_arn" {
  description = "EMR service IAM role ARN"
  type        = string
  default     = "arn:aws:iam::123456789012:role/EMR_DefaultRole"
}

variable "emr_instance_profile_arn" {
  description = "EMR EC2 instance profile ARN"
  type        = string
  default     = "arn:aws:iam::123456789012:instance-profile/EMR_EC2_DefaultRole"
}

