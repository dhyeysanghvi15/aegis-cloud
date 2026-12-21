mock_provider "kubernetes" {}

variables {
  api_image = "registry.example/aegis@sha256:dc7816793fbef6c7e71b9985cb8ca580f92c81deae879c2a6a7de6644e17532d"
}

run "workload_contract" {
  command = plan
  assert {
    condition = (
      kubernetes_service_v1.api.spec[0].type == "ClusterIP" &&
      kubernetes_service_v1.api.spec[0].selector == kubernetes_deployment_v1.api.spec[0].template[0].metadata[0].labels &&
      length(kubernetes_network_policy_v1.api.spec[0].egress) == 2 &&
      length(kubernetes_network_policy_v1.api.spec[0].ingress) == 1
    )
    error_message = "Keep the service internal and isolate access to the correct pods."
  }
  assert {
    condition = (
      kubernetes_deployment_v1.api.spec[0].template[0].spec[0].automount_service_account_token == false &&
      kubernetes_deployment_v1.api.spec[0].template[0].spec[0].security_context[0].run_as_non_root &&
      length(kubernetes_deployment_v1.api.spec[0].template[0].spec[0].container) == 2 &&
      alltrue([for c in kubernetes_deployment_v1.api.spec[0].template[0].spec[0].container :
        c.security_context[0].read_only_root_filesystem &&
        !c.security_context[0].allow_privilege_escalation &&
        contains(c.security_context[0].capabilities[0].drop, "ALL") &&
        length(c.resources[0].requests["cpu"]) > 0
      ])
    )
    error_message = "The API and OPA need non-root isolation and CPU requests for autoscaling."
  }
  assert {
    condition = (
      kubernetes_config_map_v1.policy.immutable &&
      kubernetes_config_map_v1.policy.data["workflow.rego"] == file("${path.module}/../../policy/workflow.rego") &&
      kubernetes_deployment_v1.api.spec[0].template[0].spec[0].container[1].name == "opa" &&
      length(kubernetes_deployment_v1.api.spec[0].template[0].spec[0].container[1].env_from) == 0
    )
    error_message = "OPA must load the repository policy without receiving API credentials."
  }
}

run "scale_limits" {
  command = plan
  variables {
    autoscale = { min = 3, max = 8, target = 70 }
  }
  assert {
    condition = (
      kubernetes_horizontal_pod_autoscaler_v2.api.spec[0].min_replicas == 3 &&
      kubernetes_horizontal_pod_autoscaler_v2.api.spec[0].max_replicas == 8 &&
      kubernetes_horizontal_pod_autoscaler_v2.api.spec[0].metric[0].resource[0].target[0].average_utilization == 70 &&
      kubernetes_pod_disruption_budget_v1.api.spec[0].max_unavailable == "1"
    )
    error_message = "Capacity must honor the requested bounds and protect voluntary evictions."
  }
}

run "reject_mutable_tag" {
  command = plan
  variables {
    api_image = "registry.example/aegis:latest"
  }
  expect_failures = [var.api_image]
}

run "reject_single_replica" {
  command = plan
  variables {
    autoscale = { min = 1, max = 2, target = 70 }
  }
  expect_failures = [var.autoscale]
}

run "reject_system_namespace" {
  command = plan
  variables {
    namespace = "kube-system"
  }
  expect_failures = [var.namespace]
}
