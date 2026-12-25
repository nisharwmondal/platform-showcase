# ==============================================================================
# PART A: AWS EKS IAM Roles for Service Accounts (IRSA)
# ==============================================================================

variable "eks_oidc_provider_arn" {
  description = "OIDC Provider ARN for the EKS cluster"
  type        = string
  default     = "arn:aws:iam::123456789012:oidc-provider/https://amazonaws.com"
}

variable "eks_oidc_provider_url" {
  description = "OIDC Issuer URL without https://"
  type        = string
  default     = "https://amazonaws.com"
}

data "aws_iam_policy_document" "backend_irsa_trust" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [var.eks_oidc_provider_arn]
    }

    # Strictly scope trust to the 'backend-sa' ServiceAccount in the 'platform' namespace
    condition {
      test     = "StringEquals"
      variable = "${var.eks_oidc_provider_url}:sub"
      values   = ["system:serviceaccount:platform:backend-sa"]
    }

    condition {
      test     = "StringEquals"
      variable = "${var.eks_oidc_provider_url}:aud"
      values   = ["https://amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "eks_backend_role" {
  name               = "eks-platform-backend-irsa-role"
  assume_role_policy = data.aws_iam_policy_document.backend_irsa_trust.json
}

resource "aws_iam_role_policy" "eks_backend_secrets_access" {
  name = "backend-read-rotated-secrets"
  role = aws_iam_role.eks_backend_role.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ReadMftAndDbSecretOnly"
        Effect   = "Allow"
        Action   = ["secretsmanager:GetSecretValue", "secretsmanager:DescribeSecret"]
        Resource = [aws_secretsmanager_secret.mft_db_credentials.arn]
      },
      {
        Sid      = "DecryptWithPlatformCMK"
        Effect   = "Allow"
        Action   = ["kms:Decrypt"]
        Resource = [aws_kms_key.platform_cmk.arn]
        Condition = {
          StringEquals = {
            "kms:ViaService" = "https://amazonaws.com"
          }
        }
      }
    ]
  })
}

# ==============================================================================
# PART B: GCP GKE Workload Identity Federation & Secret Manager Access
# ==============================================================================

variable "gcp_project_id" {
  description = "GCP Project ID hosting the GKE cluster"
  type        = string
  default     = "sre-platform-showcase-prod"
}

variable "gcp_project_number" {
  description = "Numeric GCP Project Number for Workload Identity pool"
  type        = string
  default     = "123456789012"
}

resource "google_service_account" "gke_backend_gsa" {
  account_id   = "gke-platform-backend"
  display_name = "GKE Backend Workload Identity Service Account"
  project      = var.gcp_project_id
}

resource "google_secret_manager_secret" "gke_mft_db_secret" {
  secret_id = "platform-mft-db-creds"
  project   = var.gcp_project_id

  replication {
    auto {}
  }
}

# Grant the GSA read-only access to the specific Secret Manager secret
resource "google_secret_manager_secret_iam_member" "backend_secret_accessor" {
  project   = var.gcp_project_id
  secret_id = google_secret_manager_secret.gke_mft_db_secret.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.gke_backend_gsa.email}"
}

# Bind the Kubernetes ServiceAccount (platform/backend-sa) to the GCP Service Account
resource "google_service_account_iam_member" "gke_workload_identity_binding" {
  service_account_id = google_service_account.gke_backend_gsa.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "serviceAccount:${var.gcp_project_id}.svc.id.goog[platform/backend-sa]"
}

