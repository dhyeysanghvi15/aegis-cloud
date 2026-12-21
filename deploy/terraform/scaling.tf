variable "autoscale" {
  description = "Total API pods and target CPU utilization across API and policy containers."
  type        = object({ min = number, max = number, target = number })
  default     = { min = 2, max = 6, target = 65 }
  validation {
    condition = (
      alltrue([for n in values(var.autoscale) : n == floor(n)]) &&
      var.autoscale.min >= 2 && var.autoscale.min <= var.autoscale.max &&
      var.autoscale.max <= 20 && var.autoscale.target >= 20 && var.autoscale.target <= 90
    )
    error_message = "Use 2 to 20 replicas in ascending order and a CPU target from 20 to 90 percent, all whole numbers."
  }
}

resource "kubernetes_horizontal_pod_autoscaler_v2" "api" {
  metadata {
    namespace = var.namespace
    name      = local.name
  }
  spec {
    min_replicas = var.autoscale.min
    max_replicas = var.autoscale.max
    scale_target_ref {
      api_version = "apps/v1"
      kind        = "Deployment"
      name        = kubernetes_deployment_v1.api.metadata[0].name
    }
    metric {
      type = "Resource"
      resource {
        name = "cpu"
        target {
          type                = "Utilization"
          average_utilization = var.autoscale.target
        }
      }
    }
    behavior {
      scale_down {
        stabilization_window_seconds = 300
        policy {
          type           = "Pods"
          value          = 1
          period_seconds = 60
        }
      }
    }
  }
}

resource "kubernetes_pod_disruption_budget_v1" "api" {
  metadata {
    namespace = var.namespace
    name      = local.name
  }
  spec {
    max_unavailable = "1"
    selector {
      match_labels = local.labels
    }
  }
}
