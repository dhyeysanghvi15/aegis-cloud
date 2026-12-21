variable "api_image" {
  type        = string
  description = "Published Aegis API image with an immutable SHA-256 digest."
  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9./:_-]*@sha256:[0-9a-f]{64}$", var.api_image))
    error_message = "Use a registry image pinned by its lowercase SHA-256 digest."
  }
}

variable "namespace" {
  type        = string
  default     = "aegis"
  description = "Existing namespace with the database and the aegis-runtime Secret."
  validation {
    condition = (
      length(var.namespace) <= 63 && can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.namespace))
      && var.namespace != "default" && !startswith(var.namespace, "kube-")
    )
    error_message = "Use a dedicated non-system Kubernetes namespace."
  }
}

locals {
  name   = "aegis-api"
  labels = { "app.kubernetes.io/name" = local.name }
  rego   = file("${path.module}/../../policy/workflow.rego")
}

# A different policy produces a new immutable mount and a rolling deployment.
resource "kubernetes_config_map_v1" "policy" {
  metadata {
    namespace = var.namespace
    name      = "aegis-policy-${substr(sha256(local.rego), 0, 12)}"
  }
  immutable = true
  data      = { "workflow.rego" = local.rego }
  lifecycle {
    create_before_destroy = true
  }
}

resource "kubernetes_deployment_v1" "api" {
  depends_on = [kubernetes_network_policy_v1.api]
  metadata {
    namespace = var.namespace
    name      = local.name
    labels    = local.labels
  }

  spec {
    replicas          = var.autoscale.min
    min_ready_seconds = 5
    selector {
      match_labels = local.labels
    }
    strategy {
      type = "RollingUpdate"
      rolling_update {
        max_surge       = "1"
        max_unavailable = "0"
      }
    }

    template {
      metadata {
        labels = local.labels
      }
      spec {
        automount_service_account_token  = false
        enable_service_links             = false
        termination_grace_period_seconds = 30
        security_context {
          run_as_non_root = true
          run_as_user     = 10001
          run_as_group    = 10001
          seccomp_profile {
            type = "RuntimeDefault"
          }
        }
        topology_spread_constraint {
          max_skew           = 1
          topology_key       = "kubernetes.io/hostname"
          when_unsatisfiable = "ScheduleAnyway"
          label_selector {
            match_labels = local.labels
          }
        }

        container {
          name  = "api"
          image = var.api_image
          port {
            name           = "http"
            container_port = 8080
          }
          env_from {
            secret_ref {
              name = "aegis-runtime"
            }
          }
          env {
            name  = "OPA_URL"
            value = "http://127.0.0.1:8181"
          }
          security_context {
            allow_privilege_escalation = false
            read_only_root_filesystem  = true
            capabilities {
              drop = ["ALL"]
            }
          }
          resources {
            requests = { cpu = "250m", memory = "256Mi" }
            limits   = { cpu = "1", memory = "768Mi" }
          }
          volume_mount {
            name       = "scratch"
            mount_path = "/tmp"
          }
          startup_probe {
            tcp_socket {
              port = "http"
            }
            period_seconds    = 3
            failure_threshold = 40
          }
          readiness_probe {
            http_get {
              port = "http"
              path = "/healthz"
            }
            timeout_seconds = 4
            period_seconds  = 5
          }
          # A temporary PostgreSQL or OPA failure should drain traffic
          # without restarting every otherwise healthy API process.
          liveness_probe {
            tcp_socket {
              port = "http"
            }
            period_seconds    = 10
            failure_threshold = 3
          }
        }

        container {
          name = "opa"
          # Multi-architecture index for openpolicyagent/opa:1.12.3.
          image = "openpolicyagent/opa@sha256:d051ffbd818b36e46cfaaa3fd4770e0a2103813877bb77234f025e7e7f73a316"
          args  = ["run", "--server", "--addr=127.0.0.1:8181", "--disable-telemetry", "--log-level=error", "/policy/workflow.rego"]
          security_context {
            allow_privilege_escalation = false
            read_only_root_filesystem  = true
            capabilities {
              drop = ["ALL"]
            }
          }
          resources {
            requests = { cpu = "50m", memory = "64Mi" }
            limits   = { cpu = "250m", memory = "192Mi" }
          }
          volume_mount {
            name       = "policy"
            mount_path = "/policy"
            read_only  = true
          }
        }

        volume {
          name = "scratch"
          empty_dir {
            size_limit = "128Mi"
          }
        }
        volume {
          name = "policy"
          config_map {
            name = kubernetes_config_map_v1.policy.metadata[0].name
          }
        }
      }
    }
  }
  # After creation HPA owns the current replica count.
  lifecycle {
    ignore_changes = [spec[0].replicas]
  }
}
