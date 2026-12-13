"""Logical specialist turns and physical run capacity are distinct budgets."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Allowance:
    tools: int
    llm_attempts: int


@dataclass(frozen=True)
class Quota:
    tools: int
    llm_calls: int


LIMITS = {
    "transport": Quota(8, 4),
    "stay": Quota(6, 3),
    "places": Quota(8, 4),
    "logistics": Quota(8, 5),
    "verification": Quota(5, 3),
}
# Coordinator delegates and closes search. Verification includes its own return.
VERIFY = LIMITS["verification"]
RESERVE = Allowance(VERIFY.tools + 2, VERIFY.llm_calls + 2)
CLOSE = Allowance(1, 1)


def left(rt):
    return Allowance(rt.limits.tools - max(rt.counts["tool_attempts"], rt.counts["tools"]),
                     rt.limits.llm_attempts - rt.counts["llm_attempts"])


def coordinator_guard(rt, name, specialist, pending):
    """Protect the last verification slot even from a large coordinator batch."""
    available = left(rt)
    if name == "finish_search":
        return True
    if pending and name == "delegate" and specialist == "verification":
        return True
    # Current coordinator generation is already charged. Another turn is
    # necessary if this batch does not include verification.
    return not pending or (available.tools > RESERVE.tools and available.llm_attempts >= RESERVE.llm_attempts)


class Assignment:
    def __init__(self, role, rt):
        self.rt = rt
        self.start = left(rt)
        cap = LIMITS[role]
        self.reserve = CLOSE if role == "verification" else RESERVE
        self.granted = Quota(max(0, min(cap.tools, self.start.tools - self.reserve.tools)),
                             max(0, min(cap.llm_calls, self.start.llm_attempts - self.reserve.llm_attempts)))
        self.calls = 0

    def physical_attempts(self):
        return self.start.llm_attempts - left(self.rt).llm_attempts

    def used(self):
        current = left(self.rt)
        return Quota(self.start.tools-current.tools, self.calls)

    def remaining(self):
        spent = self.used()
        capacity = max(0, left(self.rt).llm_attempts - self.reserve.llm_attempts)
        return Quota(self.granted.tools-spent.tools, min(self.granted.llm_calls-spent.llm_calls, capacity))

    def context(self):
        available = self.remaining()
        return dict(remaining=available, return_only=min(available.tools, available.llm_calls) <= 1,
                    work_tools=max(0, available.tools-1), work_turns=max(0, available.llm_calls-1))

    def permits(self, name):
        # extend_transport can perform two additional metered search_transport calls.
        cost = 3 if name == "extend_transport" else 1
        return self.remaining().tools >= cost + int(name != "return_proposal")
