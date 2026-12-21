import { Action, Case, Role } from "./domain";

// Pure state machine for the local rehearsal. The deployed API separately
// enforces identity, transactions and server-side expiry. No token is read here.
export type Status = "pending" | "applied" | "rejected" | "expired" | "stale";
export type Proposal = {
  id: string;
  caseID: string;
  action: Action;
  status: Status;
  approved: Role[];
  deadline: number;
};
type Event = {
  sequence: number;
  hour: number;
  actor: Role | "analyst" | "system";
  proposal: string;
  action_id: string;
  event: string;
  status: Status;
};
export type Session = { proposals: Proposal[]; audit: Event[]; hour: number };
export const initial: Session = { proposals: [], audit: [], hour: 0 };
type Command =
  | { type: "propose"; item: Case; action: Action }
  | { type: "advance" | "reset" }
  | { type: "approve" | "reject"; id: string; role: Role };

export function transition(state: Session, command: Command): Session {
  if (command.type === "reset") return initial;
  const audit = state.audit.slice();
  const hour = state.hour + (command.type === "advance" ? 24 : 0);
  let proposals = state.proposals.slice();
  function log(p: Proposal, actor: Event["actor"], event: string) {
    audit.push({
      sequence: audit.length + 1, hour, actor, proposal: p.id,
      action_id: p.action.id, event, status: p.status,
    });
  }
  if (command.type === "advance") {
    proposals = proposals.map(p => {
      if (p.status !== "pending" || p.deadline > hour) return p;
      const expired = { ...p, status: "expired" as const };
      log(expired, "system", "Review window elapsed");
      return expired;
    });
  } else if (command.type === "propose") {
    const { item, action } = command;
    if (action.blocked || !item.actions.includes(action) ||
        proposals.some(p => p.caseID === item.id && p.status === "applied")) return state;
    const existing = proposals.find(p => p.action.id === action.id && p.status === "pending");
    if (existing) {
      log(existing, "analyst", "Reused open proposal");
    } else {
      const proposal: Proposal = {
        id: "P-" + String(proposals.length + 1).padStart(3, "0"),
        caseID: item.id, action, status: "pending", approved: [], deadline: hour + 24,
      };
      proposals.unshift(proposal);
      log(proposal, "analyst", "Requested review");
    }
  } else if (command.type === "approve" || command.type === "reject") {
    const { role, id } = command;
    const p = proposals.find(entry => entry.id === id);
    if (!p || p.status !== "pending" || p.deadline <= hour ||
        !p.action.approvals.includes(role) || p.approved.includes(role)) return state;
    const approved = command.type === "approve" ? [...p.approved, role] : p.approved;
    const status = command.type === "reject" ? "rejected" :
      p.action.approvals.every(r => approved.includes(r)) ? "applied" : "pending";
    const updated: Proposal = { ...p, approved, status };
    log(updated, role, command.type === "approve" ? "Approved" : "Rejected");
    if (status === "applied") log(updated, "system", "Applied in simulation");
    proposals = proposals.map(other => {
      if (other.id === id) return updated;
      if (status !== "applied" || other.caseID !== p.caseID || other.status !== "pending") return other;
      const stale = { ...other, status: "stale" as const };
      log(stale, "system", "Alternative superseded");
      return stale;
    });
  }
  return { audit, proposals, hour };
}
