package aegis.workflow_test

import rego.v1

import data.aegis.workflow

submission := {
	"operation": "submit",
	"role": "analyst",
	"blocked": null,
	"required": ["security", "finance"],
}

vote := object.union(submission, {
	"operation": "review",
	"role": "security",
	"decision": "approve",
	"submitted_by": "analyst",
	"votes": {},
})

test_submit if {
	workflow.allow with input as submission
	not workflow.allow with input as object.union(submission, {"role": "finance"})
	not workflow.allow with input as object.union(submission, {"blocked": "frozen"})
	not workflow.allow with input as object.union(submission, {"required": []})
	not workflow.allow with input as object.union(submission, {"required": ["unknown"]})
}

test_approval_quorum if {
	workflow.allow with input as vote
	not workflow.complete with input as vote
	not workflow.complete with input as object.union(vote, {"votes": {"security": "approve"}})
	workflow.complete with input as object.union(vote, {"votes": {"finance": "approve"}})
	workflow.complete with input as object.union(vote, {"required": ["security"]})
}

test_review_restrictions if {
	not workflow.allow with input as object.union(vote, {"role": "analyst"})
	not workflow.allow with input as object.union(vote, {"required": ["finance"]})
	not workflow.allow with input as object.union(vote, {"submitted_by": "security"})
	not workflow.allow with input as object.union(vote, {"blocked": "frozen"})
	rejection := object.union(vote, {"decision": "reject", "votes": {"finance": "approve"}})
	workflow.allow with input as rejection
	not workflow.complete with input as rejection
}

test_default_deny if {
	not workflow.allow with input as {"operation": "list", "role": "unknown"}
	not workflow.allow with input as {"operation": "refresh", "role": "security"}
	not workflow.allow with input as {"operation": "apply", "role": "analyst"}
	not workflow.allow with input as {}
}
