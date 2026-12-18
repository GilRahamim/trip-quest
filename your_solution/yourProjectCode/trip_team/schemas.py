"""Pydantic contracts shared by the agents, the graph and the rules engine."""
from typing import Literal, Optional

from pydantic import BaseModel, Field, create_model

from trip_team.checks import Violation  # re-exported, defined in checks.py
from trip_team.world import World

__all__ = [
    "Violation", "Review", "TransportPick", "Room", "LodgingPick", "Item", "Day",
    "LogisticsProposal", "ItineraryProposal", "Envelope", "Tradeoff", "DestinationChoice",
    "Fix", "VetoNote", "logistics_schema", "itinerary_schema",
    "HumanQuestion",
]


class Review(BaseModel):
    verdict: Literal["approve", "veto"]
    violations: list[Violation] = Field(default_factory=list)


class TransportPick(BaseModel):
    transport_id: str
    date: str
    traveler_ids: list[str]


class Room(BaseModel):
    room_type: Literal["single", "double"]
    traveler_ids: list[str]


class LodgingPick(BaseModel):
    hotel_id: str
    check_in: str
    check_out: str
    rooms: list[Room]


class Item(BaseModel):
    activity_id: str
    start: str
    end: str
    traveler_ids: list[str]


class Day(BaseModel):
    date: str
    items: list[Item] = Field(default_factory=list)


class LogisticsProposal(BaseModel):
    transport: list[TransportPick]
    lodging: list[LodgingPick]
    notes_he: str = ""


class ItineraryProposal(BaseModel):
    days: list[Day]
    notes_he: str = ""


class Envelope(BaseModel):
    group_remaining: int
    per_traveler_remaining: dict[str, int]


class Tradeoff(BaseModel):
    traveler_id: str
    issue: str
    decision: str
    reason: str


class DestinationChoice(BaseModel):
    destination: str
    reason_he: str


class Fix(BaseModel):
    instruction_he: str
    replace_id: Optional[str] = None
    with_id: Optional[str] = None


class VetoNote(BaseModel):
    route_to: Literal["logistics", "itinerary"]
    summary_he: str
    fixes: list[Fix] = Field(default_factory=list)


class HumanQuestion(BaseModel):
    """The single question the travel agent asks Noa on the escalation path."""
    question_he: str


def _literal(ids):
    ids = tuple(sorted(ids))
    return Literal[ids]  # type: ignore[valid-type]


def logistics_schema(world: World, dest: str) -> type[LogisticsProposal]:
    """LogisticsProposal whose transport_id / hotel_id only accept IDs of city `dest`."""
    t_ids = [k for k, v in world.transport.items() if v["city"] == dest]
    h_ids = [k for k, v in world.hotels.items() if v["city"] == dest]
    tp = create_model(f"TransportPick_{dest}", __base__=TransportPick,
                      transport_id=(_literal(t_ids), ...))
    lp = create_model(f"LodgingPick_{dest}", __base__=LodgingPick,
                      hotel_id=(_literal(h_ids), ...))
    return create_model(f"LogisticsProposal_{dest}", __base__=LogisticsProposal,
                        transport=(list[tp], ...), lodging=(list[lp], ...))


def itinerary_schema(world: World, dest: str) -> type[ItineraryProposal]:
    """ItineraryProposal whose activity_id only accepts IDs of city `dest`."""
    a_ids = [k for k, v in world.acts.items() if v["city"] == dest]
    it = create_model(f"Item_{dest}", __base__=Item, activity_id=(_literal(a_ids), ...))
    dy = create_model(f"Day_{dest}", __base__=Day, items=(list[it], Field(default_factory=list)))
    return create_model(f"ItineraryProposal_{dest}", __base__=ItineraryProposal, days=(list[dy], ...))
