# Trip Team: Design Spec (Place-IL AI Quest 2, "The Trip Quest")

Compact spec for Claude Code. Quest text and starter-pack facts live in the `quest2-context` skill, and the data rules in the `trip-world-rules` skill. This file holds the decisions.

## Goal

A LangGraph team of 3 agents (travel agent + 2 specialists) plus a deterministic **rules engine** that the travel agent uses as a tool. It reads a scenario (`s1`–`s4`) and the travel world, and writes `trip_plan_<sid>.json` + `trace_<sid>.json` to `your_solution/outputs/`. All 4 must pass `validate.py`. When no plan meets every hard constraint, the team returns `infeasible` with ≥2 full alternatives and one question for Noa, and never invents a fix.

## Decisions

| # | Decision | Why |
|---|---|---|
| D1 | Python 3.11+, LangGraph, Pydantic v2, `langchain` `init_chat_model` | Gil's stack. State graph = explicit veto loops, round counter, stop conditions |
| D2 | Model from env `TRIP_LLM` (default `anthropic:claude-sonnet-5-5`), temperature 0 | Swappable (Gemini/OpenAI) without code changes |
| D3 | **Hard rules live in a rules engine: code, not an agent** (`rules_engine.py` wrapping `checks.py` / `costs.py` / `screening.py`). **The engine decides the verdict.** travel_agent's LLM turns a veto into a `VetoNote`: a Hebrew explanation, concrete fix suggestions (grounded IDs), and `route_to` when ambiguous (budget). Code guards: the LLM can't flip a verdict, can't route outside the allowed owners, and can't suggest unknown IDs. If the LLM fails, a deterministic note is used | A veto must not hallucinate (the validator checks facts). Calling plain code an "agent" would mislead reviewers. Concrete fixes make the ≤3-round loop converge |
| D4 | LLM agents get **pre-filtered candidates** and a **dynamic Pydantic schema whose ID fields are `Literal[...]`** of the valid IDs for the chosen destination | Grounding enforced at the API level. The rules engine still re-checks every ID |
| D5 | Agents never call each other. The graph routes every message through `travel_agent`, and every message is a trace event written at the moment it happens | Quest requirement. Trace = real event log, never reconstructed |
| D6 | One round counter per build, starting at 1, +1 on every veto→revise, max 3. A veto at round 3 → escalate. No destination switch and no counter reset | The visual guide: after 3 rounds without agreement, escalate instead of continuing to argue. Keeps runs bounded and the trace honest |
| D7 | Budget is set first: screening computes an exact lower-bound cost per destination before any proposal. The travel agent passes an activity allowance (group + per capped traveler) to itinerary | "Budget decided before booking". Kills the stage-1 "30% over budget" failure |
| D8 | Infeasible path: for each relax key in order `budget`, `passport`, `abroad_only`, `everyone_travels`, re-screen and, if any destination opens, run a full build with that relax set. Stop at 2 successful alternatives (3 if cheap) | Validator needs ≥2 full plans, each checked with its `relaxes` |
| D9 | Wishes are soft: travel agent writes `tradeoffs` from `soft_wishes()` warnings + its own room/hotel decisions | Validator warns on missing nature / nightlife / quiet |
| D10 | Raw LLM inputs/outputs cached per run in `runs/<sid>/<timestamp>/` (gitignored) | Debugging + quoting outputs in docs |
| D11 | Submitted content lives only in `your_solution/` (+ root `README.md`). This spec and the plan live in `your_solution/yourProjectCode/docs/`. `CLAUDE.md` + `.claude/` stay local (`.git/info/exclude`) | The visual guide: "הכול נמצא בתוך התיקייה הזאת, ולא בשורש הריפו" |

## Team

| Agent | LLM? | Role | Veto |
|---|---|---|---|
| `travel_agent` | yes (destination choice, veto notes + fix suggestions + ambiguous routing, tradeoffs, question to Noa) | Orchestrator: order, routing, rounds, stop, escalation, assembly. Runs the rules engine on every proposal | **Yes**: vetoes a specialist's proposal when the rules engine reports a hard-rule violation (never otherwise). Can stop the run and escalate |
| `logistics` | yes | Picks outbound/return transport and hotels + rooms for every traveler for every night | No |
| `itinerary` | yes | Builds day-by-day activities inside opening hours, arrival/departure windows, diet, steps, allowance, with wishes | No |

Rules engine (tool, no LLM): screens destinations (passport, abroad, documents, lower-bound budget, personal caps), computes the activity envelope, and reviews logistics and then the full plan against every hard rule.

Veto owner per violation `code` (set by the engine): `transport`, `lodging`, hotel `steps` → logistics · `activity`, `grounding` (activity), `dietary`, `timing`, `overlap`, activity `steps` → itinerary · `budget` / `personal_budget` → `either`: travel_agent's LLM picks (cut activities vs cheaper rooms), and code forces logistics when the plan has no paid activities · `passport`, `abroad_only`, `documents`, `destination`, `everyone_travels` → travel_agent (escalate).

## Flow (LangGraph nodes)

`screen` → `choose_destination` → `logistics` → `review_logistics` ─veto→ `logistics` (round+1)
                                                          └approve→ `itinerary` → `review_plan` ─veto→ `logistics` | `itinerary` (round+1)
                                                                                         └approve→ `assemble` → END
Round-3 veto or no allowed destination → `escalate` → alternatives builds → `assemble_infeasible` → END.

## Contracts (`trip_team/schemas.py`; `Violation` defined in `checks.py`, `DestinationScreen` in `screening.py`, both re-exported)

- `Violation{code, agent: 'logistics'|'itinerary'|'either'|'travel_agent', message_he, traveler_id?, item_id?}`
- `VetoNote{route_to: 'logistics'|'itinerary', summary_he, fixes: list[Fix{instruction_he, replace_id?, with_id?}]}` (LLM, guarded)
- `Review{verdict: 'approve'|'veto', violations: list[Violation]}`
- `DestinationScreen{dest, allowed: bool, blockers: list[Violation], min_total: int, min_by_traveler: dict[str,int], blocking_travelers: list[str]}`
- `LogisticsProposal{transport: list[TransportPick], lodging: list[LodgingPick], notes_he}` with picks shaped exactly like `trip_plan.transport` / `.lodging`
- `ItineraryProposal{days: list[Day], notes_he}` with `Day` shaped like `trip_plan.days[]`
- `Envelope{group_remaining: int, per_traveler_remaining: dict[str,int]}`
- `TraceEvent{step, agent, action: propose|veto|revise|approve|escalate, summary, round}`

## Outputs

`trip_plan` exactly per `instructions_and_data/output-format/` (+ `traveler_ids` always set). `budget.total` and `by_category` come from `costs.plan_cost` (never from the LLM). `documents` come from `rules.json` for the destination (never from the LLM).

## Testing

- pytest, no network. LLM agents take a `proposer` callable, and tests inject stubs.
- Parity: `checks.check_plan` and `costs.plan_cost` agree with `validate.py`'s `compute` (imported via importlib in tests only) on the example plan and mutated copies.
- End-to-end: `python -m trip_team run --all`, then `python instructions_and_data/selfValidationTool/validate.py` → "הכול עבר".

## Expected scenario outcomes (from screening, see `quest2-context`)

s1 feasible (ETH or LON) · s2 feasible ETH only (Shabbat) · s3 feasible (ETH or LON, Athens is the passport trap) · s4 infeasible (abroad-only + Yael's passport + LON lower bound ≈21.3k > 17k).
