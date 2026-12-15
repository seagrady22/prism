"""Typed functional ticketing core with algebraic wait states and RHD circuit breakers."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import Enum
import hashlib, json
from types import MappingProxyType
from typing import Any, Collection, Mapping, Sequence

MAX_ROUNDS = 2
_UNBOUNDED = frozenset({"tbd", "todo", "unbounded", "any", "anything", "*", "...", "n/a", "none"})

class ProblemClass(Enum):
    CLOSED = "CLOSED"
    UNDECIDABLE_BOUNDED = "UNDECIDABLE_BOUNDED"
    POLICY_UNRULED = "POLICY_UNRULED"
    BOUNDED_BUILD = "BOUNDED_BUILD"

class TicketStatus(Enum):
    OPEN = "OPEN"
    CLAIMED = "CLAIMED"
    PARKED = "PARKED"
    LANDED = "LANDED"
    DROPPED = "DROPPED"

class FaultTier(Enum):
    P0_BLOCKER = "P0_BLOCKER"
    P1_OUT_OF_SCOPE = "P1_OUT_OF_SCOPE"
    P2_PROSE = "P2_PROSE"

class ReadVerdict(Enum):
    HOLDS = "HOLDS"
    MAY_LAND = "MAY_LAND"
    FAULT = "FAULT"

_APPROVED = frozenset({ReadVerdict.HOLDS, ReadVerdict.MAY_LAND})
_ACTIVE = frozenset({TicketStatus.OPEN, TicketStatus.CLAIMED, TicketStatus.PARKED})

def _check(ok: bool, msg: str) -> None:
    if not ok: raise ValueError(msg)
def _req_str(val: Any, name: str, *, bounded: bool = False) -> None:
    _check(isinstance(val, str) and bool(val.strip()), f"{name} must be a non-empty string")
    if bounded: _check(val.strip().lower() not in _UNBOUNDED, f"{name} refuses unbounded placeholder {val!r}")
def _req_int(val: Any, name: str, *, min_val: int | None = None) -> None:
    _check(type(val) is int and (min_val is None or val >= min_val), f"{name} must be an int")

@dataclass(frozen=True)
class Ready: pass
@dataclass(frozen=True)
class WaitsOnDep:
    dep_id: str
    def __post_init__(self) -> None: _req_str(self.dep_id, "dep_id")
@dataclass(frozen=True)
class WaitsOnDeploy:
    tag: str
    def __post_init__(self) -> None: _req_str(self.tag, "tag")
@dataclass(frozen=True)
class WaitsOnOwner:
    call_id: str
    def __post_init__(self) -> None: _req_str(self.call_id, "call_id")
@dataclass(frozen=True)
class WaitsOnGate:
    run_id: str
    branch: str
    sha: str
    def __post_init__(self) -> None:
        _req_str(self.run_id, "run_id"); _req_str(self.branch, "branch"); _req_str(self.sha, "sha")

WaitState = Ready | WaitsOnDep | WaitsOnDeploy | WaitsOnOwner | WaitsOnGate
_WAIT_MAP: dict[str, type[Any]] = {"Ready": Ready, "WaitsOnDep": WaitsOnDep, "WaitsOnDeploy": WaitsOnDeploy, "WaitsOnOwner": WaitsOnOwner, "WaitsOnGate": WaitsOnGate}
_WAIT_TYPES = tuple(_WAIT_MAP.values())

@dataclass(frozen=True)
class ExecutionRef:
    agent: str
    branch: str
    worktree: str
    head_sha: str
    def __post_init__(self) -> None:
        _req_str(self.agent, "agent"); _req_str(self.branch, "branch")
        _req_str(self.worktree, "worktree"); _req_str(self.head_sha, "head_sha")

@dataclass(frozen=True)
class Fault:
    tier: FaultTier
    detail: str
    def __post_init__(self) -> None:
        _check(isinstance(self.tier, FaultTier), "tier must be a FaultTier"); _req_str(self.detail, "detail")

@dataclass(frozen=True)
class TicketCharter:
    domain: str
    finite_oracle: str
    out_of_scope: str
    def __post_init__(self) -> None:
        _req_str(self.domain, "domain", bounded=True)
        _req_str(self.finite_oracle, "finite_oracle", bounded=True)
        _req_str(self.out_of_scope, "out_of_scope", bounded=True)

@dataclass(frozen=True)
class Refusal: reason: str

def _wait_from_dict(raw: Any) -> WaitState:
    _check(isinstance(raw, dict) and raw.get("kind") in _WAIT_MAP, f"invalid WaitState payload: {raw!r}")
    return _WAIT_MAP[raw["kind"]](**{k: v for k, v in raw.items() if k != "kind"})

def _exec_from_dict(raw: Any) -> ExecutionRef | None:
    if raw is None: return None
    _check(isinstance(raw, dict), f"invalid ExecutionRef payload: {raw!r}")
    return ExecutionRef(**raw)

@dataclass(frozen=True)
class Ticket:
    id: str
    title: str
    priority: int
    problem_class: ProblemClass
    charter: TicketCharter
    deps: tuple[str, ...] = ()
    wait: WaitState = Ready()
    status: TicketStatus = TicketStatus.OPEN
    reads: int = 0
    builds: int = 0
    verdict: ReadVerdict | None = None
    owner_resolved: bool = False
    blockers: tuple[Fault, ...] = ()
    notes: tuple[Fault, ...] = ()
    owner_approved: bool = False
    execution: ExecutionRef | None = None

    def __post_init__(self) -> None:
        _req_str(self.id, "id"); _req_str(self.title, "title"); _req_int(self.priority, "priority")
        _req_int(self.reads, "reads", min_val=0); _req_int(self.builds, "builds", min_val=0)
        _check(isinstance(self.problem_class, ProblemClass) and isinstance(self.charter, TicketCharter), "invalid class/charter")
        _check(isinstance(self.wait, _WAIT_TYPES) and isinstance(self.status, TicketStatus), "invalid wait/status")
        _check((self.verdict is None or isinstance(self.verdict, ReadVerdict)) and isinstance(self.owner_resolved, bool) and isinstance(self.owner_approved, bool), "invalid verdict/owner flags")
        _check(self.execution is None or isinstance(self.execution, ExecutionRef), "invalid execution")
        _check(isinstance(self.deps, tuple) and all(isinstance(d, str) and d.strip() for d in self.deps) and len(set(self.deps)) == len(self.deps), "invalid deps")
        _check(isinstance(self.blockers, tuple) and all(isinstance(f, Fault) and f.tier is FaultTier.P0_BLOCKER for f in self.blockers), "blockers must be P0_BLOCKER")
        _check(isinstance(self.notes, tuple) and all(isinstance(f, Fault) and f.tier is not FaultTier.P0_BLOCKER for f in self.notes), "notes must be non-P0")
        _check(not (self.blockers and (self.verdict in _APPROVED or self.status is TicketStatus.LANDED)), "P0_BLOCKER conflicts with approved/landed")
        _check(not (self.problem_class is ProblemClass.POLICY_UNRULED and not self.owner_resolved and self.status in (TicketStatus.CLAIMED, TicketStatus.LANDED)), "POLICY_UNRULED requires owner resolution")

    def _to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "title": self.title, "priority": self.priority, "problem_class": self.problem_class.value,
            "charter": {"domain": self.charter.domain, "finite_oracle": self.charter.finite_oracle, "out_of_scope": self.charter.out_of_scope},
            "deps": list(self.deps), "wait": {"kind": type(self.wait).__name__, **self.wait.__dict__},
            "status": self.status.value, "reads": self.reads, "builds": self.builds,
            "verdict": self.verdict.value if self.verdict else None, "owner_resolved": self.owner_resolved,
            "owner_approved": self.owner_approved,
            "execution": {"agent": self.execution.agent, "branch": self.execution.branch, "worktree": self.execution.worktree, "head_sha": self.execution.head_sha} if self.execution is not None else None,
            "blockers": [{"tier": f.tier.value, "detail": f.detail} for f in self.blockers],
            "notes": [{"tier": f.tier.value, "detail": f.detail} for f in self.notes],
        }

    def content_hash(self) -> str:
        raw = json.dumps(self._to_dict(), sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

@dataclass(frozen=True)
class TicketGraph:
    tickets: Mapping[str, Ticket] = field(default_factory=lambda: MappingProxyType({}))
    require_owner_approval: bool = False
    def __post_init__(self) -> None:
        _check(isinstance(self.require_owner_approval, bool), "require_owner_approval must be a bool")
        copied = dict(self.tickets)
        _check(all(isinstance(v, Ticket) and v.id == k for k, v in copied.items()), "ticket map mismatch")
        if self.require_owner_approval:
            _check(all(not (not v.owner_approved and v.status in (TicketStatus.CLAIMED, TicketStatus.LANDED)) for v in copied.values()), "require_owner_approval forbids unapproved CLAIMED/LANDED tickets")
        object.__setattr__(self, "tickets", MappingProxyType(copied))

Result = TicketGraph | Refusal

def _put(g: TicketGraph, t: Ticket) -> TicketGraph: return TicketGraph({**g.tickets, t.id: t}, require_owner_approval=g.require_owner_approval)
def _outgoing(t: Ticket) -> tuple[str, ...]: return t.deps + ((t.wait.dep_id,) if isinstance(t.wait, WaitsOnDep) else ())
def _deps_landed(g: TicketGraph, t: Ticket) -> bool: return all((d := g.tickets.get(x)) is not None and d.status is TicketStatus.LANDED for x in t.deps)
def _fetch(g: TicketGraph, tid: str, allowed: Collection[TicketStatus], op: str) -> Ticket | Refusal:
    if (t := g.tickets.get(tid)) is None: return Refusal(f"UNKNOWN_TICKET: {tid!r}")
    return t if t.status in allowed else Refusal(f"ILLEGAL_TRANSITION: cannot {op} from {t.status.value}")

def _creates_cycle(nodes: Mapping[str, Ticket], start: str) -> bool:
    stack, seen = list(_outgoing(nodes[start])), set()
    while stack:
        if (cur := stack.pop()) == start: return True
        if cur not in seen and cur in nodes: seen.add(cur); stack.extend(_outgoing(nodes[cur]))
    return False

def add_ticket(graph: TicketGraph, ticket: Ticket) -> Result:
    if not isinstance(ticket, Ticket): return Refusal("INVALID_TICKET: expected Ticket")
    if ticket.id in graph.tickets: return Refusal(f"DUPLICATE_ID: {ticket.id!r} already exists")
    if graph.require_owner_approval and not ticket.owner_approved and ticket.status in (TicketStatus.CLAIMED, TicketStatus.LANDED):
        return Refusal(f"OWNER_APPROVAL_REQUIRED: {ticket.id!r} cannot be {ticket.status.value} without owner approval")
    nxt = {**graph.tickets, ticket.id: ticket}
    return Refusal(f"CYCLE: {ticket.id!r} introduces a cycle") if _creates_cycle(nxt, ticket.id) else TicketGraph(nxt, require_owner_approval=graph.require_owner_approval)

def claim(graph: TicketGraph, ticket_id: str, execution: ExecutionRef | None = None) -> Result:
    if isinstance(t := _fetch(graph, ticket_id, (TicketStatus.OPEN,), "claim"), Refusal): return t
    if execution is not None and not isinstance(execution, ExecutionRef): return Refusal("INVALID_EXECUTION: expected ExecutionRef")
    if graph.require_owner_approval and not t.owner_approved: return Refusal(f"OWNER_APPROVAL_REQUIRED: {ticket_id!r} requires owner approval")
    if t.problem_class is ProblemClass.POLICY_UNRULED and not t.owner_resolved: return Refusal(f"POLICY_UNRULED: {ticket_id!r} requires owner resolution")
    if not isinstance(t.wait, Ready): return Refusal(f"WAIT_BLOCKED: {ticket_id!r} waits on {t.wait!r}")
    if not _deps_landed(graph, t): return Refusal(f"UNLANDED_DEP: {ticket_id!r} has unlanded dependencies")
    return _put(graph, replace(t, status=TicketStatus.CLAIMED, execution=execution if execution is not None else t.execution))

def record_build(graph: TicketGraph, ticket_id: str) -> Result:
    if isinstance(t := _fetch(graph, ticket_id, (TicketStatus.CLAIMED,), "record_build"), Refusal): return t
    if not isinstance(t.wait, Ready): return Refusal(f"WAIT_BLOCKED: {ticket_id!r} waits on {t.wait!r}")
    if t.verdict in _APPROVED: return Refusal(f"APPROVED_STOP: {ticket_id!r} already {t.verdict.value}")
    if t.builds >= MAX_ROUNDS: return Refusal(f"RHD_TRIPWIRE: {ticket_id!r} reached 3rd build; re-charter required")
    return _put(graph, replace(t, builds=t.builds + 1, verdict=None, blockers=()))

def record_read(graph: TicketGraph, ticket_id: str, verdict: ReadVerdict, faults: Sequence[Fault] = ()) -> Result:
    if isinstance(t := _fetch(graph, ticket_id, (TicketStatus.CLAIMED,), "record_read"), Refusal): return t
    if not isinstance(t.wait, Ready): return Refusal(f"WAIT_BLOCKED: {ticket_id!r} waits on {t.wait!r}")
    if not isinstance(verdict, ReadVerdict) or any(not isinstance(f, Fault) for f in faults): return Refusal("INVALID_READ: invalid verdict/faults")
    if t.reads >= MAX_ROUNDS: return Refusal(f"RHD_TRIPWIRE: {ticket_id!r} reached 3rd read; re-charter required")
    if verdict is ReadVerdict.FAULT and not faults:
        return Refusal("EMPTY_FAULTS: FAULT verdict requires at least one concrete Fault")
    p0 = tuple(f for f in faults if f.tier is FaultTier.P0_BLOCKER)
    non_p0 = tuple(f for f in faults if f.tier is not FaultTier.P0_BLOCKER)
    if p0 and verdict in _APPROVED: return Refusal("INVALID_VERDICT: P0_BLOCKER cannot carry HOLDS/MAY_LAND")
    eff = ReadVerdict.MAY_LAND if (verdict is ReadVerdict.FAULT and not p0) else verdict
    return _put(graph, replace(t, reads=t.reads + 1, verdict=eff, blockers=p0, notes=t.notes + non_p0))

def land(graph: TicketGraph, ticket_id: str) -> Result:
    if isinstance(t := _fetch(graph, ticket_id, (TicketStatus.CLAIMED,), "land"), Refusal): return t
    if graph.require_owner_approval and not t.owner_approved: return Refusal(f"OWNER_APPROVAL_REQUIRED: {ticket_id!r} requires owner approval")
    if not isinstance(t.wait, Ready): return Refusal(f"WAIT_BLOCKED: {ticket_id!r} waits on {t.wait!r}")
    if not _deps_landed(graph, t): return Refusal(f"UNLANDED_DEP: {ticket_id!r} has unlanded dependencies")
    if t.blockers: return Refusal(f"BLOCKED_BY_FAULTS: {ticket_id!r} has {len(t.blockers)} P0_BLOCKER fault(s)")
    if t.verdict not in _APPROVED: return Refusal(f"UNVERIFIED: {ticket_id!r} requires HOLDS or MAY_LAND")
    return _put(graph, replace(t, status=TicketStatus.LANDED))

def approve(graph: TicketGraph, ticket_id: str) -> Result:
    if isinstance(t := _fetch(graph, ticket_id, _ACTIVE, "approve"), Refusal): return t
    unpark = isinstance(t.wait, WaitsOnOwner)
    nxt_status = TicketStatus.OPEN if (unpark and t.status is TicketStatus.PARKED) else t.status
    nxt_wait = Ready() if unpark else t.wait
    return _put(graph, replace(t, status=nxt_status, wait=nxt_wait, owner_approved=True, owner_resolved=True))

def reject(graph: TicketGraph, ticket_id: str, reason: str) -> Result:
    if isinstance(t := _fetch(graph, ticket_id, _ACTIVE, "reject"), Refusal): return t
    if not isinstance(reason, str) or not reason.strip(): return Refusal("INVALID_REASON: non-empty reason required")
    note = Fault(FaultTier.P1_OUT_OF_SCOPE, f"REJECTED: {reason.strip()}")
    return _put(graph, replace(t, status=TicketStatus.DROPPED, owner_approved=False, notes=t.notes + (note,)))

def refine(graph: TicketGraph, ticket_id: str, call_id: str, charter: TicketCharter | None = None) -> Result:
    if isinstance(t := _fetch(graph, ticket_id, _ACTIVE, "refine"), Refusal): return t
    if not isinstance(call_id, str) or not call_id.strip(): return Refusal("INVALID_WAIT: non-empty call_id required")
    updates: dict[str, Any] = {"status": TicketStatus.PARKED, "wait": WaitsOnOwner(call_id), "owner_approved": False, "owner_resolved": False}
    if charter is not None:
        if not isinstance(charter, TicketCharter): return Refusal("INVALID_CHARTER: expected TicketCharter")
        if charter == t.charter: return Refusal("UNCHANGED_CHARTER: refine requires a distinct charter")
        updates.update(charter=charter, reads=0, builds=0, verdict=None, blockers=())
    return _put(graph, replace(t, **updates))

def park_on_gate(graph: TicketGraph, ticket_id: str, run_id: str, branch: str, sha: str) -> Result:
    if isinstance(t := _fetch(graph, ticket_id, (TicketStatus.CLAIMED,), "park_on_gate"), Refusal): return t
    try: wait = WaitsOnGate(run_id, branch, sha)
    except ValueError as exc: return Refusal(f"INVALID_WAIT: {exc}")
    return _put(graph, replace(t, wait=wait))

def set_execution(graph: TicketGraph, ticket_id: str, ref: ExecutionRef) -> Result:
    if isinstance(t := _fetch(graph, ticket_id, _ACTIVE, "set_execution"), Refusal): return t
    if not isinstance(ref, ExecutionRef): return Refusal("INVALID_EXECUTION: expected ExecutionRef")
    sha_changed = t.execution is not None and t.execution.head_sha != ref.head_sha
    if sha_changed:
        # Changing HEAD invalidates prior review verdicts and owner approval so unreviewed code cannot land
        return _put(graph, replace(t, execution=ref, verdict=None, owner_approved=False, blockers=()))
    return _put(graph, replace(t, execution=ref))

def park_on_owner(graph: TicketGraph, ticket_id: str, call_id: str) -> Result:
    if isinstance(t := _fetch(graph, ticket_id, (TicketStatus.OPEN, TicketStatus.CLAIMED), "park_on_owner"), Refusal): return t
    if not isinstance(call_id, str) or not call_id.strip(): return Refusal("INVALID_WAIT: non-empty call_id required")
    return _put(graph, replace(t, status=TicketStatus.PARKED, wait=WaitsOnOwner(call_id), owner_resolved=False))

def resolve_wait(graph: TicketGraph, ticket_id: str) -> Result:
    if isinstance(t := _fetch(graph, ticket_id, _ACTIVE, "resolve_wait"), Refusal): return t
    if isinstance(t.wait, Ready): return Refusal(f"NO_ACTIVE_WAIT: {ticket_id!r} is already Ready")
    if isinstance(t.wait, WaitsOnDep) and ((d := graph.tickets.get(t.wait.dep_id)) is None or d.status is not TicketStatus.LANDED):
        return Refusal(f"WAIT_UNMET: {t.wait.dep_id!r} is not LANDED")
    nxt = TicketStatus.OPEN if t.status is TicketStatus.PARKED else t.status
    return _put(graph, replace(t, status=nxt, wait=Ready(), owner_resolved=t.owner_resolved or isinstance(t.wait, WaitsOnOwner)))

def drop(graph: TicketGraph, ticket_id: str) -> Result:
    if isinstance(t := _fetch(graph, ticket_id, _ACTIVE, "drop"), Refusal): return t
    return _put(graph, replace(t, status=TicketStatus.DROPPED))

def recharter(graph: TicketGraph, ticket_id: str, charter: TicketCharter) -> Result:
    if isinstance(t := _fetch(graph, ticket_id, _ACTIVE, "recharter"), Refusal): return t
    if not isinstance(charter, TicketCharter): return Refusal("INVALID_CHARTER: expected TicketCharter")
    if charter == t.charter: return Refusal("UNCHANGED_CHARTER: recharter requires a distinct charter")
    return _put(graph, replace(t, charter=charter, reads=0, builds=0, verdict=None, blockers=()))

def ready_queue(graph: TicketGraph) -> tuple[Ticket, ...]:
    ok = [t for t in graph.tickets.values() if t.status is TicketStatus.OPEN and isinstance(t.wait, Ready)
          and (not graph.require_owner_approval or t.owner_approved)
          and (t.problem_class is not ProblemClass.POLICY_UNRULED or t.owner_resolved) and _deps_landed(graph, t)]
    return tuple(sorted(ok, key=lambda t: (t.priority, t.id)))

def affected_subgraph(graph: TicketGraph, ticket_id: str) -> frozenset[str]:
    if ticket_id not in graph.tickets: return frozenset()
    rev: dict[str, list[str]] = {}
    for tid, t in graph.tickets.items():
        for dep in _outgoing(t): rev.setdefault(dep, []).append(tid)
    seen, stack = set(), list(rev.get(ticket_id, ()))
    while stack:
        if (cur := stack.pop()) not in seen: seen.add(cur); stack.extend(rev.get(cur, ()))
    return frozenset(seen)

def to_json(graph: TicketGraph) -> str:
    return json.dumps({"schema_version": 2, "require_owner_approval": graph.require_owner_approval, "tickets": [graph.tickets[k]._to_dict() for k in sorted(graph.tickets)]}, sort_keys=True, indent=2, ensure_ascii=True)

def _faults_from_list(raw: Any) -> tuple[Fault, ...]:
    _check(isinstance(raw, list), "fault list must be a JSON list")
    return tuple(Fault(FaultTier(f["tier"]), f["detail"]) for f in raw)

def from_json(raw: str) -> TicketGraph:
    data = json.loads(raw)
    sv = data.get("schema_version") if isinstance(data, dict) else None
    _check(isinstance(data, dict) and type(sv) is int and sv in (1, 2) and isinstance(data.get("tickets"), list), "invalid JSON envelope")
    req_approval = data.get("require_owner_approval", False)
    _check(isinstance(req_approval, bool), "require_owner_approval must be a bool")
    g = TicketGraph(require_owner_approval=req_approval)
    for it in data["tickets"]:
        try:
            _check(isinstance(it, dict) and isinstance(it["deps"], list) and isinstance(it["charter"], dict), "invalid ticket entry")
            c = it["charter"]
            t = Ticket(
                id=it["id"], title=it["title"], priority=it["priority"], problem_class=ProblemClass(it["problem_class"]),
                charter=TicketCharter(c["domain"], c["finite_oracle"], c["out_of_scope"]), deps=tuple(it["deps"]),
                wait=_wait_from_dict(it["wait"]), status=TicketStatus(it["status"]), reads=it["reads"], builds=it["builds"],
                verdict=ReadVerdict(it["verdict"]) if it["verdict"] is not None else None, owner_resolved=it["owner_resolved"],
                owner_approved=it.get("owner_approved", False), execution=_exec_from_dict(it.get("execution")),
                blockers=_faults_from_list(it["blockers"]), notes=_faults_from_list(it["notes"]),
            )
        except (KeyError, TypeError) as exc: raise ValueError(f"malformed ticket JSON: {exc}") from exc
        if isinstance(res := add_ticket(g, t), Refusal): raise ValueError(res.reason)
        g = res
    return g
