"""Agents package. Shared helper: default_proposer (adapts llm.structured to proposer(system, user, schema))."""
from trip_team.llm import structured


def default_proposer(system: str, user: str, schema):
    """Real-LLM proposer used when an agent gets no stub: argument order system, user, schema."""
    return structured(schema, system, user)
