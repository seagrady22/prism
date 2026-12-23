"""Optional bounded dispatch of one Glue question to host-provided callbacks."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
from threading import Lock

from .bridge import bridge
from .memory import memory
from .planner import _fields, _label, _value, plan
from .refinement import refine


def _open(method, request):
    if method == "ask":
        _fields(request, ("family", "revision", "authority", "id", "prompt"))
        for value in request.values():
            _label(value)
        content = json.dumps(request, sort_keys=True, separators=(",", ":"))
        scope = sha256(content.encode()).hexdigest()
        report = dict(scope=scope, next=request)
        fields = ("id", "prompt")
    elif method == "bridge":
        report, fields = bridge(request), ("id", "prompt", "source")
    elif method == "plan":
        report, fields = plan(request), ("id", "prompt")
    elif method == "refine":
        report, fields = refine(request), ("left", "right")
    elif method == "memory":
        report, fields = memory(request), ("word",)
    else:
        raise ValueError("expected ask, bridge, plan, refine or memory")
    q = report["next"]
    if q is None:
        return report["scope"], None
    packet = dict(method=method, question={k: q[k] for k in fields})
    key = json.dumps([report["scope"], packet], sort_keys=True, separators=(",", ":"))
    return report["scope"], dict(packet, ticket=sha256(key.encode()).hexdigest())


class Seat:
    """Bind an experiment to an advisory router and up to eight local adapters.

    The ask method takes a family, revision, authority, ID and prompt without
    an answer table. A router gets a packet and a tuple of names. It returns names
    (empty for silence). Each peer gets only its own copy of the packet. Replies
    are scalar suggestions, never observations. The host owns all transports,
    timeouts, permissions and model costs. One budget unit per callback.
    """

    def __init__(self, method, request, *, router, peers, budget=4):
        self._scope, _ = _open(method, request)
        self._method = method
        if type(budget) is not int or not 0 <= budget <= 64:
            raise ValueError("budget must be an integer from 0 through 64")
        if not callable(router) or not isinstance(peers, dict) or not 1 <= len(peers) <= 8:
            raise ValueError("supply a router and 1 to 8 named peer callbacks")
        for name, peer in peers.items():
            if _label(name) == request["authority"] or not callable(peer):
                raise ValueError("peers must be callbacks distinct from the authority")
        self._router = router
        self._peers = dict(peers)
        self._remaining = budget
        self._lock = Lock()
        self._cache = {}

    @classmethod
    def for_bridge(cls, request, *, peers, budget=4):
        """Dispatch to the source named by the current question, if attached."""
        def route(packet, names):
            source = packet["question"]["source"]
            return [source] if source in names else []
        return cls("bridge", request, router=route, peers=peers, budget=budget)

    def consult(self, request: dict) -> dict:
        """Route at most once per open question for the lifetime of this seat."""
        scope, packet = _open(self._method, request)
        if scope != self._scope:
            raise ValueError("request does not match this seat")
        if not self._lock.acquire(blocking=False):
            raise ValueError("seat is already in use")
        try:
            if packet is None:
                return dict(status="closed", calls=0, remaining=self._remaining)
            ticket = packet["ticket"]
            if ticket in self._cache:
                return dict(deepcopy(self._cache[ticket]), cached=True, calls=0,
                            remaining=self._remaining)
            if self._remaining < 2:
                return dict(status="budget", calls=0, remaining=self._remaining)
            before = self._remaining
            result = self._dispatch(packet)
            result.update(ticket=ticket, cached=False, calls=before - self._remaining,
                          remaining=self._remaining)
            self._cache[ticket] = deepcopy(result)
            return result
        finally:
            self._lock.release()

    def _dispatch(self, packet):
        self._remaining -= 1
        try:
            names = self._router(deepcopy(packet), tuple(self._peers))
        except Exception:
            return dict(status="router_error")
        if (type(names) is not list or len(names) > len(self._peers)
                or any(type(n) is not str or n not in self._peers for n in names)
                or len(set(names)) != len(names)):
            return dict(status="invalid_route")
        if not names:
            return dict(status="silent")
        if self._method == "bridge" and names != [packet["question"]["source"]]:
            return dict(status="invalid_route")
        if len(names) > self._remaining:
            return dict(status="budget")
        suggestions = {}
        failed = []
        for name in tuple(names):
            self._remaining -= 1
            try:
                value = self._peers[name](deepcopy(packet))
                if value is None:
                    continue
                if self._method not in ("ask", "plan", "bridge") and type(value) is not bool:
                    raise ValueError("expected boolean")
                if type(value) is int and value.bit_length() > 63:
                    raise ValueError("integer reply is too large")
                suggestions[name] = _value(value)[1]
            except Exception:
                failed.append(name)
        distinct = {_value(v) for v in suggestions.values()}
        if len(distinct) > 1:
            status = "disagreement"
        elif failed:
            status = "partial" if suggestions else "unavailable"
        else:
            status = "advisory" if suggestions else "silent"
        return dict(status=status, suggestions=suggestions, failed=failed)
