"""Live trace of the team run. Events are appended at the moment they happen, never edited."""
from typing import Literal

Action = Literal["propose", "veto", "revise", "approve", "escalate"]
_ACTIONS = ("propose", "veto", "revise", "approve", "escalate")


class Trace:
    def __init__(self) -> None:
        self._events: list[dict] = []

    @property
    def events(self) -> list[dict]:
        return self._events

    def add(self, agent: str, action: Action, summary: str, round: int) -> None:
        if not 1 <= round <= 3:
            raise ValueError(f"round must be 1..3, got {round}")
        if action not in _ACTIONS:
            raise ValueError(f"bad action: {action!r}")
        if agent == "rules_engine":
            raise ValueError("the rules engine is a tool and never appears as a trace agent")
        self._events.append({"step": len(self._events) + 1, "agent": agent, "action": action,
                             "summary": summary, "round": round})

    def extend(self, other: "Trace") -> None:
        for e in other.events:
            self.add(e["agent"], e["action"], e["summary"], e["round"])
