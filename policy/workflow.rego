package aegis.workflow

import rego.v1

default allow := false

default complete := false

reviewers := {"security", "finance"}

valid_requirements if {
	is_array(input.required)
	count(input.required) > 0
	every role in input.required { role in reviewers }
}

allow if {
	input.operation == "list"
	input.role in {"analyst", "security", "finance"}
}

allow if {
	input.operation == "refresh"
	input.role == "analyst"
}

allow if {
	input.operation == "submit"
	input.role == "analyst"
	input.blocked == null
	valid_requirements
}

allow if {
	input.operation == "review"
	input.submitted_by == "analyst"
	input.role != input.submitted_by
	input.role in input.required
	input.decision in {"approve", "reject"}
	input.blocked == null
	valid_requirements
}

# The candidate vote is separate from the already committed votes.
complete if {
	allow
	input.operation == "review"
	input.decision == "approve"
	every role in input.required {
		role in ({input.role} | {r | input.votes[r] == "approve"})
	}
}
