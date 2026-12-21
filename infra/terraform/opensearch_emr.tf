# 1. OpenSearch 2.15 (Upgraded from deprecated Elasticsearch 7.x / OpenSearch 1.x)
resource "aws_opensearch_domain" "platform_logs" {
  domain_name    = "platform-observability-logs"
  engine_version = "OpenSearch_2.15"

  cluster_config {
    instance_type            = "r6g.large.search"
    instance_count           = 2
    zone_awareness_enabled   = true
    dedicated_master_enabled = false
  }

  ebs_options {
    ebs_enabled = true
    volume_type = "gp3"
    volume_size = 50
  }

  encrypt_at_rest {
    enabled    = true
    kms_key_id = aws_kms_key.platform_cmk.arn
  }

  node_to_node_encryption {
    enabled = true
  }

  domain_endpoint_options {
    enforce_https       = true
    tls_security_policy = "Policy-Min-TLS-1-2-PFS-2023-10"
  }

  vpc_options {
    subnet_ids         = var.subnet_ids
    security_group_ids = [aws_security_group.data_tier_sg.id]
  }
}

# 2. EMR 7.2.0 Release Label (Upgraded from deprecated EMR 5.x / 6.x)
resource "aws_emr_security_configuration" "emr_sec_config" {
  name = "platform-emr-pci-sec-config"

  configuration = jsonencode({
    EncryptionConfiguration = {
      EnableInTransitEncryption = true
      EnableAtRestEncryption    = true
      AtRestEncryptionConfiguration = {
        S3EncryptionConfiguration = {
          EncryptionMode = "SSE-KMS"
          AwsKmsKey      = aws_kms_key.platform_cmk.arn
        }
        LocalDiskEncryptionConfiguration = {
          EncryptionKeyProviderType = "AwsKms"
          AwsKmsKey                 = aws_kms_key.platform_cmk.arn
        }
      }
      InTransitEncryptionConfiguration = {
        TLSCertificateConfiguration = {
          CertificateProviderType = "PEM"
          S3Object                = "s3://${aws_s3_bucket.settlement_archive.bucket}/certs/emr-tls.pem"
        }
      }
    }
  })
}

resource "aws_emr_cluster" "settlement_analytics" {
  name                   = "platform-settlement-analytics"
  release_label          = "emr-7.2.0"
  applications           = ["Spark", "Hadoop"]
  service_role           = var.emr_service_role_arn
  security_configuration = aws_emr_security_configuration.emr_sec_config.name

  ec2_attributes {
    subnet_id                         = var.subnet_ids[0]
    emr_managed_master_security_group = aws_security_group.data_tier_sg.id
    emr_managed_slave_security_group  = aws_security_group.data_tier_sg.id
    instance_profile                  = var.emr_instance_profile_arn
  }

  master_instance_group {
    instance_type = "m6g.xlarge"
  }

  core_instance_group {
    instance_type  = "m6g.xlarge"
    instance_count = 2
  }
}

