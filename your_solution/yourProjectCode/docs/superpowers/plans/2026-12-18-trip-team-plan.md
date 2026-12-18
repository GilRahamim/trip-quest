# Trip Team Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (Gil's choice) together with the project skill `execution-protocol` (sequential only, interface contracts, shared-file rules, two runs: Tasks 1–5 → Gil's design review → Tasks 6–11 → stop before push). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A LangGraph team of 3 agents plus a deterministic rules engine that plans the group trip for scenarios s1–s4, passes `validate.py` on all four, and ships a complete Quest 2 submission repo (stages 1–4, outputs, code).

**Architecture:** A Python package `trip_team` in `your_solution/yourProjectCode/`. Deterministic core (`world`, `costs`, `checks`, `screening`, `candidates`) mirrors the validator. `rules_engine.py` wraps that core: a tool, not an agent, that decides every verdict. Logistics and itinerary are LLM agents with grounded dynamic schemas. The travel agent is the LangGraph orchestrator: it owns routing, rounds, stop and escalation, runs the rules engine on every proposal, turns each veto into an LLM-written `VetoNote` with fix suggestions (guarded by code), and writes the trace.

**Tech Stack:** Python ≥ 3.11, langgraph, langchain (`init_chat_model`), langchain-anthropic, pydantic v2, python-dotenv, pytest. Windows + PowerShell.

**Spec:** `your_solution/yourProjectCode/docs/superpowers/specs/2026-12-18-trip-team-design.md` (decisions D1–D11). Quest facts: skill `quest2-context`. Data rules: skill `trip-world-rules`.

## Global Constraints

- Window 17.12–26.12.2026. Milestones: T1 18.12 · T2–T3 19.12 · T4–T5 20.12 (Gil reviews T5) · T6–T7 21.12 · T8 22.12 · T9 23.12 · T10 24.12 · T11 25.12 · Gil submits the monday form by 26.12.
- Repo = Gil's **public** GitHub repo made from the template. Never edit `instructions_and_data/`. Everything submitted is in `your_solution/`. The root gets only the new `README.md`. `CLAUDE.md` + `.claude/` are local-only via `.git/info/exclude` (D11).
- Code root: `your_solution/yourProjectCode/`. Run everything from there: `python -m trip_team ...`. Paths resolve from `trip_team/paths.py`, never the CWD.
- Secrets: only `.env` (gitignored). Commit `.env.example` with `ANTHROPIC_API_KEY=` and `TRIP_LLM=` (empty values). Never commit `.env`, `venv/`, `runs/`, `__pycache__/`.
- LLM: `init_chat_model(os.getenv("TRIP_LLM", "anthropic:claude-sonnet-5-5"), temperature=0)`. Structured output only (`with_structured_output`), one retry on parse/validation error, then raise `AgentOutputError`.
- Grounding: an ID that is not in `instructions_and_data/data/` must never reach a `trip_plan`. `budget` and `documents` are computed in code, never written by an LLM.
- Trace: events are appended at the moment they happen, by the graph. Never synthesize, reorder or "pad" the trace (e.g. a fake veto). `round` ∈ 1..3.
- Language: docs and every `*_he` / `summary` / `issue` / `decision` / `reason` / `question_for_human` text in Hebrew. Code, identifiers and commits in English. Answer Gil in Hebrew.
- Tests: `pytest -q` green, `python -m trip_team.secrets_check` clean, and `python -m trip_team.docs_check` exit 0 before every commit.

## Review Focus

1. **Saturday and Friday hours** (s2 runs Thu–Mon): an activity closed on `sat`, or past its `hours_override['fri']` close, must never be proposed or approved. Tests: `test_activity_slots_saturday_eth`, `test_check_friday_override` (Tasks 2, 4).
2. **Budget rounding with shared rooms**: `budget.total` must equal the validator's computation within 1 ILS, and Ran's share of a double = half the room. Test: `test_parity_with_validator` (Task 2).
3. **LLM never converges**: a proposer that always returns a violating plan must stop after the round-3 veto and `escalate`, never loop or retry elsewhere. Test: `test_round_limit_terminates` (Task 9).
4. **LLM returns an ID that exists but is wrong for the context** (other city, closed day, a hotel with 24 steps for Dana): the rules engine flags it with the right `code` and owner, and the `VetoNote` guard keeps routing and suggested IDs valid even when the LLM gets them wrong. Tests: `test_route_*` (Task 6), `test_veto_note_guard` (Task 9).
5. **Infeasible scenario with only one relax that works**: the escalation must still try every relax key and output ≥2 alternatives, each passing `check_plan` under its own `relaxes`. If fewer than 2 succeed, it raises instead of writing a broken file. Test: `test_s4_alternatives` (Task 10).

---

## File Structure

```
<repo root>/
├── README.md                          # Gil's 3–5 lines (replaces template README) — Task 11
├── CLAUDE.md   .claude/skills/*/SKILL.md     # from this kit, LOCAL ONLY (.git/info/exclude)
├── instructions_and_data/             # template, read-only
└── your_solution/
    ├── stage1-single-agent/{prompt.md,failure-log.md,runs/}
    ├── stage2-team-design/{roles.md,team-diagram.md}
    ├── stage3-agents/{logistics,itinerary}/{agent.md,test_input.json,test_output.json}
    ├── stage4-travel-agent/{travel-agent.md,flow.md,rules.md}
    ├── outputs/{trip_plan_s1..s4.json,trace_s1..s4.json}
    └── yourProjectCode/
        ├── README.md  .env.example  requirements.txt  pyproject.toml (pytest config only)
        ├── docs/superpowers/{specs,plans}/   # from this kit (pushed: shows the engineering process)
        ├── trip_team/
        │   ├── __init__.py  __main__.py (CLI)  paths.py  world.py
        │   ├── costs.py  checks.py  screening.py  candidates.py
        │   ├── schemas.py  trace.py  llm.py  secrets_check.py  docs_check.py  rules_engine.py
        │   ├── stage1.py
        │   ├── agents/{logistics.py,itinerary.py,travel_agent.py}
        │   └── prompts/{single_agent.md,logistics.md,itinerary.md,travel_agent.md,veto_note.md}
        └── tests/ (test_world, test_costs_checks, test_screening, test_candidates,
                    test_rules_engine, test_logistics, test_itinerary, test_graph,
                    test_escalation, test_secrets, test_docs_check) + tests/fixtures/
```

---

### Task 1: Repo, scaffold, world loader, secrets check

**Files:**
- Create: `your_solution/yourProjectCode/{requirements.txt,pyproject.toml,.env.example,.gitignore}`, `trip_team/{__init__.py,paths.py,world.py,secrets_check.py,docs_check.py}`, `tests/{test_world.py,test_secrets.py,test_docs_check.py}`
- Copy in from this kit: `CLAUDE.md` + `.claude/` → repo root, `your_solution/yourProjectCode/docs/` → same path

**Interfaces:**
- Produces: `paths.REPO_ROOT, DATA_DIR, SCENARIOS_DIR, OUTPUT_FORMAT_DIR, OUTPUTS_DIR, SOLUTION_DIR, VALIDATOR` (`Path`s, from `Path(__file__).resolve().parents[3]`).
- Produces: `world.World` (frozen dataclass): `rules: dict`, `transport: dict[str,dict]`, `hotels: dict[str,dict]`, `acts: dict[str,dict]`. `World.load() -> World`. `load_scenario(sid: str) -> dict`.
- Produces: helpers in `world.py`: `d(s: str) -> date`, `dow(date) -> str` (`'sun'`..`'sat'`), `tmin(hhmm: str) -> int`, `hhmm(minutes: int) -> str`, `add_months(date, n) -> date` (same algorithm as the validator), `trip_dates(scn) -> list[date]` (5 dates), `hours_for(act: dict, day: str) -> tuple[str,str]`.
- Produces: `python -m trip_team.secrets_check` → exit 1 listing `path:line:pattern` for tracked text files matching `sk-ant-[\w-]{20,}`, `sk-[\w]{20,}`, `AIza[\w-]{30,}`, `gh[pousr]_\w{30,}`. `find_secrets(text) -> list[tuple[int,str]]`.
- Produces: `python -m trip_team.docs_check` → exit 0 when every stage template (map in skill `submission-docs`) still has all its template `^#` headings in order (template = `git show <first-commit>:<path>`; for `stage3-agents/<agent>/agent.md` it is `_example-agent/agent.md`, title line excluded) and contains no `> תבנית` note. Files still untouched are reported as `pending`, not failures, until `--final`, where an untouched template or a `( … )` placeholder line fails. `check_headings(template: str, current: str) -> list[str]` (missing/out-of-order headings).

- [ ] **Step 1 (Gil): create the repo.** `git clone https://github.com/liraz-place-il/QuestAcademy-Agents.git trip-quest-agents`, create an empty **public** GitHub repo `trip-quest-agents`, then `git remote set-url origin <new-url>` and `git push -u origin main`. Copy the kit files (paths above), then add `CLAUDE.md` and `.claude/` to `.git/info/exclude`. Verify: `git status` doesn't list them.
- [ ] **Step 2: Write `requirements.txt`**: `langgraph`, `langchain`, `langchain-anthropic`, `pydantic>=2`, `python-dotenv`, `pytest` (unpinned now, pinned with `pip freeze` in Task 11). `pyproject.toml` holds only `[tool.pytest.ini_options] testpaths=["tests"]`. `.gitignore`: `.env`, `venv/`, `.venv/`, `runs/`, `__pycache__/`, `.pytest_cache/`.
- [ ] **Step 3: venv**: `py -3.11 -m venv .venv; .\.venv\Scripts\Activate.ps1; pip install -r requirements.txt` → Expected: installs cleanly.
- [ ] **Step 4: Failing tests** (`test_world.py`): `World.load()` has 14 transport, 9 hotels, 30 acts · `dow(d('2027-03-13')) == 'sat'` · `trip_dates(load_scenario('s2'))[0] == d('2027-03-11')` and has length 5 · `add_months(d('2027-03-25'), 3) == d('2027-06-25')` · `hours_for(acts['A-ETH-02'], 'fri') == ('08:00','14:00')`. (`test_secrets.py`): `find_secrets('x = "sk-ant-" + "api03-abcdefghijklmnopqrstuv"')` has 1 hit · `find_secrets('ANTHROPIC_API_KEY=')` is empty. (`test_docs_check.py`): `check_headings` of `rules.md`'s template vs a copy missing `## מה הוא לא עושה` → 1 item · vs a filled copy with all headings → `[]` · failure-log with an extra `## כשל 4` → `[]` · headings swapped → 1 item.
- [ ] **Step 5: Run `pytest -q`** → Expected: FAIL (module not found).
- [ ] **Step 6: Implement** `paths.py`, `world.py`, `secrets_check.py` (scan `git ls-files` output, skip binary), `docs_check.py`.
- [ ] **Step 7: Run `pytest -q`** → PASS. `python -m trip_team.secrets_check` → exit 0. `python -m trip_team.docs_check` → exit 0 (all `pending`).
- [ ] **Step 8: Commit** `chore: scaffold trip_team package, world loader, secrets check`.

---

### Task 2: Costs and hard-rule checks (validator parity)

**Files:**
- Create: `trip_team/costs.py`, `trip_team/checks.py`, `tests/test_costs_checks.py`, `tests/fixtures/` (copies of `example_scenario.json`, `example_trip_plan.json`)

**Interfaces:**
- Consumes: `World`, helpers (Task 1).
- Produces: `costs.plan_cost(world, scn, plan: dict) -> CostReport` with `CostReport(total: float, by_category: dict[str,float], per_traveler: dict[str,float])`. Categories exactly `transport, lodging, activities, documents, local_transport`. Rules per the `trip-world-rules` skill.
- Produces: `checks.Violation` (also re-exported by `schemas.py` in Task 6): pydantic model `{code: str, agent: Literal['logistics','itinerary','either','travel_agent'], message_he: str, traveler_id: str|None=None, item_id: str|None=None}`.
- Produces: `checks.check_plan(world, scn, plan: dict, relax: set[str] = frozenset(), scope: Literal['logistics','full'] = 'full') -> list[Violation]`. Same rules as `validate.py:compute`, codes: `destination, abroad_only, everyone_travels, passport, documents, transport, lodging, steps, grounding, activity, dietary, timing, overlap, budget, personal_budget`. `scope='logistics'` skips the activity/day checks and the budget checks that need activities (used by `review_logistics`). The routing field `agent` is set per the spec's routing table.
- Produces: `checks.soft_wishes(world, scn, plan) -> list[str]` (Hebrew, same three wishes as the validator's `soft_checks`).

- [ ] **Step 1: Failing tests**:
  - `test_example_plan_clean`: `check_plan(world, example_scn, example_plan) == []` and `round(plan_cost(...).total) == 17475` with `by_category == {'transport':2000,'lodging':8400,'activities':7075,'documents':0,'local_transport':0}`.
  - `test_parity_with_validator`: load `validate.py` via `importlib.util.spec_from_file_location`; for the example plan and 6 mutations (Dana → `H-ETH-3`; `A-ETH-09` for itai; `A-ETH-03` for dana; `A-ETH-02` at 09:00–13:00 (240 < 300 min → `activity` violation); Ran's return removed; total off by 5) assert both produce failures in the same categories (map validator messages by their prefix before `:`) and the same computed total.
  - `test_budget_owner_either`: an over-budget plan → the `budget` violation has `agent == 'either'`.
  - `test_check_friday_override`: `A-ETH-05` on Fri 2027-03-12 at 18:00–19:30 → one `activity` violation routed to `itinerary`.
  - `test_relax_budget`: a plan over budget with `relax={'budget'}` → no `budget`/`personal_budget` violations.
  - `test_soft_wishes`: example plan with all `nightlife` items removed → message mentions `איתי`.
- [ ] **Step 2: Run `pytest tests/test_costs_checks.py -q`** → FAIL.
- [ ] **Step 3: Implement `plan_cost` and `check_plan`.** Write from the `trip-world-rules` skill, not by copying the validator. Hebrew messages name the traveler and the item.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat: cost model and hard-rule checks with validator parity`.

---

### Task 3: LLM wiring + Stage 1 single agent and failure log

**Files:**
- Create: `trip_team/llm.py`, `trip_team/stage1.py`, `trip_team/prompts/single_agent.md`, `trip_team/__main__.py`, `tests/test_llm.py`
- Fill: `your_solution/stage1-single-agent/prompt.md`, `failure-log.md`, `runs/` (outputs kept for the quotes)

**Interfaces:**
- Produces: `llm.get_llm() -> BaseChatModel` (loads `.env` via dotenv, D2). `llm.structured(schema: type[BaseModel], system: str, user: str, *, llm=None, cache_dir: Path|None=None) -> BaseModel`: `with_structured_output(schema)`, on `ValidationError`/parse error retries once with the error appended to `user`, then raises `llm.AgentOutputError`. When `cache_dir` is set it writes `prompt.txt` and `output.json`.
- Produces: `stage1.run_single_agent(sid: str) -> dict`: one call, system = `prompts/single_agent.md`, user = scenario JSON + full data files + `example_trip_plan.json` + format README. It parses the free-form JSON reply (strip fences) and saves `your_solution/stage1-single-agent/runs/trip_plan_<sid>.json` + `raw_<sid>.txt`.
- Produces: CLI `python -m trip_team stage1 s2 s3` → runs both and prints `check_plan` violations per scenario.

- [ ] **Step 1: Failing tests** (`test_llm.py`, fake chat model from `langchain_core.language_models.fake_chat_models`, or a tiny stub with `with_structured_output`): a stub that returns invalid then valid → `structured` returns the valid object after 1 retry · always invalid → raises `AgentOutputError` after exactly 2 calls.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Write `prompts/single_agent.md`**: a deliberately naive but honest single-agent prompt ("plan the trip, use only IDs from the data, respect every traveler's constraints, return trip_plan JSON"). No checklists. Stage 1 is meant to show where one agent breaks.
- [ ] **Step 6: Run** `python -m trip_team stage1 s2 s3` (Gil's API key in `.env`) → Expected: two plans saved, a violation list printed. Run twice if the first run has fewer than 3 distinct failures across s2+s3.
- [ ] **Step 7: Fill `failure-log.md`** (load skill `submission-docs`): ≥3 failures (aim for 4–5 different codes, e.g. budget, Shabbat closure, steps for Dana, vegetarian, passport/Athens in s3). Each gets a verbatim quote from `runs/` + the violated rule + "מה למדתם" linking each failure to a team role. Fill `prompt.md` (tool/model, full prompt, scenarios).
- [ ] **Step 8: Commit** `feat: stage 1 single agent and failure log`.

---

### Task 4: Destination screening and candidate lists

**Files:**
- Create: `trip_team/screening.py`, `trip_team/candidates.py`, `tests/test_screening.py`, `tests/test_candidates.py`

**Interfaces:**
- Consumes: `World`, `Violation`, helpers.
- Produces: `screening.DestinationScreen` (pydantic, fields per spec) and `screening.screen(world, scn, relax: set[str] = frozenset(), travelers: list[str]|None = None) -> list[DestinationScreen]`, one per `destinations_allowed`, sorted by `min_total`. Lower bound = cheapest valid outbound + return per traveler (operating day) + documents + local transport + **exact minimum lodging**: enumerate partitions of the travelers into rooms of size ≤2 (size-1 → single, size-2 → double). Each room goes in the cheapest hotel of that city whose `steps` ≤ every occupant's `max_steps`. Activities = 0. `min_by_traveler[t]` = the same, minimizing t's own share. `allowed` = no blocker and `min_total ≤ budget` and every capped traveler's min ≤ cap (unless `'budget' in relax`). `blocking_travelers` = travelers whose passport fails, or whose personal min > cap.
- Produces: `candidates.transport_options(world, dest, date, direction) -> list[dict]` (operating that weekday). `candidates.hotel_options(world, dest) -> list[dict]` (id, name, steps, quiet, prices). `candidates.activity_slots(world, dest, date) -> list[dict]` (only open that weekday, with `open/close` after override, plus duration, price, steps, vegetarian_ok, quiet, category). `candidates.day_windows(world, scn, dest, logistics: dict) -> dict[str, tuple[str,str]]` (date → earliest start, latest end for the group: first day = latest arrival + transfer, last day = earliest return depart − buffer − transfer).

- [ ] **Step 1: Failing tests**:
  - `test_screen_s4`: no destination `allowed`. ETH blocker code `abroad_only`. ATH blocker `passport` with `blocking_travelers == ['yael']`. LON `min_total > 17000` with a `budget` blocker.
  - `test_screen_min_totals`: for s1, `min_total` ETH == 6240, ATH == 11205, LON == 21305, and LON `min_by_traveler['ran'] == 4165`.
  - `test_screen_s2`: only `ETH` allowed. LON has `personal_budget` for `ran`.
  - `test_screen_s3_athens_trap`: ATH not allowed (passport) even though its `min_total` < LON's.
  - `test_screen_relax_passport_s4`: with `relax={'passport'}`, ATH allowed.
  - `test_activity_slots_saturday_eth`: ids for ETH on 2027-03-13 == `{'A-ETH-01','A-ETH-07','A-ETH-10'}`.
  - `test_day_windows`: ETH, outbound `T-ETH-F1`, return `T-ETH-R2` → first day earliest `'08:55'` (08:25 + 30 transfer), last day latest `'16:00'` (19:30 − 180 − 30).
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Print a screening table**: `python -m trip_team screen --all` (add the subcommand) → Expected: matches the `quest2-context` table. If any number differs, stop and tell Gil before going on.
- [ ] **Step 6: Commit** `feat: destination screening and candidate lists`.

---

### Task 5: Stage 2 team design docs (Gil reviews)

**Files:**
- Fill: `your_solution/stage2-team-design/roles.md`, `team-diagram.md`

**Interfaces:**
- Consumes: spec "Team" + routing table, Stage 1 failure log.

- [ ] **Step 1: Write `roles.md`** (Hebrew, load skill `submission-docs`): 3 rows (travel_agent, logistics, itinerary) × the 8 template columns. travel_agent's veto column: "כן, על כל הפרה של אילוץ קשיח שמנוע החוקים מדווח". travel_agent's "כלים או נתונים" cell names "מנוע החוקים (קוד, לא סוכן)". No new headings: the rules engine is explained inside `## למה הצוות הזה ולא קטן יותר?` (template map in skill `submission-docs`). Every "למה הוא קיים" cites a failure number from `failure-log.md`. Delete the example row.
- [ ] **Step 2: "למה הצוות הזה ולא קטן יותר?"**: why 3 (within the recommended 3–4). Why hard rules are a code tool and not an agent (D3: a veto must not hallucinate, and code shouldn't be dressed up as an agent). Why accessibility, diet and budget are one rules engine (one place that knows every hard rule, so no traveler is forgotten) instead of 3 more agents. What the LLM adds on top (fix suggestions, ambiguous routing).
- [ ] **Step 3: `team-diagram.md`**: Mermaid star topology (all edges via travel_agent, labeled with message types). The rules engine is drawn as a tool box (dashed edge, `[(מנוע חוקים)]`) attached to travel_agent only. Add a second Mermaid with the veto routing table.
- [ ] **Step 4 (Gil): review the design.** Gil reads both files and approves or changes them. Any change to roles goes back into the spec before Task 6.
- [ ] **Step 5: Commit** `docs: stage 2 team design`.

---

### Task 6: Schemas, trace, rules engine

**Files:**
- Create: `trip_team/schemas.py`, `trip_team/trace.py`, `trip_team/agents/__init__.py`, `trip_team/rules_engine.py`, `tests/test_rules_engine.py`

**Interfaces:**
- Consumes: `check_plan`, `screen`, `plan_cost`.
- Produces: `schemas.py`: `Violation` (re-export), `Review`, `TransportPick{transport_id,date,traveler_ids}`, `Room{room_type: Literal['single','double'], traveler_ids}`, `LodgingPick{hotel_id,check_in,check_out,rooms}`, `Item{activity_id,start,end,traveler_ids}`, `Day{date,items}`, `LogisticsProposal{transport,lodging,notes_he}`, `ItineraryProposal{days,notes_he}`, `Envelope{group_remaining:int, per_traveler_remaining: dict[str,int]}`, `Tradeoff{traveler_id,issue,decision,reason}`, `DestinationChoice{destination, reason_he}`, `Fix{instruction_he, replace_id: str|None, with_id: str|None}`, `VetoNote{route_to: Literal['logistics','itinerary'], summary_he, fixes: list[Fix]}`. Factories `logistics_schema(world, dest) -> type[LogisticsProposal]` and `itinerary_schema(world, dest) -> type[ItineraryProposal]` that narrow `transport_id` / `hotel_id` / `activity_id` to `Literal[...]` of that city's IDs (`pydantic.create_model`).
- Produces: `trace.Trace`: `add(agent: str, action: Literal['propose','veto','revise','approve','escalate'], summary: str, round: int) -> None` (auto `step`, asserts `1 ≤ round ≤ 3`). `events -> list[dict]`. `extend(other: Trace)`.
- Produces: `rules_engine.screen_destinations(world, scn, relax) -> list[DestinationScreen]`. `rules_engine.review_logistics(world, scn, dest, proposal, relax) -> Review`. `rules_engine.review_plan(world, scn, plan: dict, relax) -> Review`. `rules_engine.envelope(world, scn, dest, logistics, relax) -> Envelope` (budget − transport − lodging − documents − local transport, group and per capped traveler, floored at 0).
- Produces: CLI `python -m trip_team check --input <file> --output <file>` (input = `{scenario_id, destination, logistics?, plan?}` → `Review` JSON). Used to check the stage-3 agent outputs.

- [ ] **Step 1: Failing tests**:
  - `test_route_hotel_steps`: s2 ETH logistics with dana in `H-ETH-3` → `veto`, a violation `code=='steps'`, `agent=='logistics'`, `traveler_id=='dana'`.
  - `test_route_vegetarian`: full plan with itai at `A-ETH-09` → violation `dietary` routed to `itinerary`.
  - `test_route_budget_either`: an over-budget plan with paid activities → `budget` violation with `agent == 'either'`.
  - `test_review_approve`: example plan (as s0) → `approve`, no violations.
  - `test_envelope_s2`: ETH with F1/R2 for all 5 and 2×double H-ETH-2 + single H-ETH-3 → `group_remaining == 17500 - 2800 - (700*4*2 + 250*4)` and `per_traveler_remaining['ran'] == 3200 - 560 - 1400` (Ran in a double).
  - `test_schema_rejects_foreign_id`: `logistics_schema(world,'ETH')` rejects `hotel_id='H-ATH-1'`.
  - `test_trace_round_bound`: `Trace().add(..., round=4)` raises.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat: schemas, trace, rules engine`.

---

### Task 7: Logistics agent

**Files:**
- Create: `trip_team/agents/logistics.py`, `trip_team/prompts/logistics.md`, `tests/test_logistics.py`
- Fill: `your_solution/stage3-agents/logistics/*`

**Interfaces:**
- Consumes: `candidates.transport_options`, `hotel_options`, `logistics_schema`, `llm.structured`, `Violation`.
- Produces: `logistics.propose(world, scn, dest: str, travelers: list[str], feedback: list[Violation], *, proposer=None) -> LogisticsProposal`. `proposer(system, user, schema)` defaults to `llm.structured`. The user message = travelers (constraints + wishes), dates, candidate transport per direction, hotels, cost rules, the group budget + caps, and on revision the previous proposal + Hebrew violations. Post-condition, checked in code: every traveler has exactly 1 outbound + 1 return and a room for every night. Otherwise one re-ask with the gap listed, then raise `AgentOutputError`.
- Prompt rules (`prompts/logistics.md`): choose only listed IDs · Dana's room hotel steps ≤ 10 · prefer quiet hotel for Noa, nightlife-near for Itai · split hotels allowed · keep cost low enough to leave an activity budget · a single traveler may take a double only if no other option · return JSON only.

- [ ] **Step 1: Failing tests** (stub proposer): a stub missing Ran's return → `propose` re-asks once with "ran" in the user text, and the second stub answer is returned · always missing → raises `AgentOutputError` · on revision the user text contains each feedback `message_he`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement + prompt.** **Step 4: Run** → PASS.
- [ ] **Step 5: Live check**: `python -m trip_team agent logistics --input your_solution/stage3-agents/logistics/test_input.json --output .../test_output.json` (input = s2, ETH, no feedback) → then `python -m trip_team check` on that output → Expected: `approve`, or a veto you can explain in the "מה למדתי" line. Write `agent.md`.
- [ ] **Step 6: Commit** `feat: logistics agent`.

---

### Task 8: Itinerary agent

**Files:**
- Create: `trip_team/agents/itinerary.py`, `trip_team/prompts/itinerary.md`, `tests/test_itinerary.py`
- Fill: `your_solution/stage3-agents/itinerary/*`

**Interfaces:**
- Consumes: `candidates.activity_slots`, `day_windows`, `itinerary_schema`, `Envelope`, `llm.structured`.
- Produces: `itinerary.propose(world, scn, dest, travelers, logistics: LogisticsProposal, envelope: Envelope, feedback: list[Violation], *, proposer=None) -> ItineraryProposal`. The user message gives, per date: the open slots (after override), the group window from `day_windows`, plus the traveler constraints/wishes, the envelope, and on revision the previous proposal + violations. Post-condition, checked in code: `days` covers all 5 trip dates (empty `items` allowed). Otherwise one re-ask, then raise.
- Prompt rules (`prompts/itinerary.md`): only listed slots on that date · `end - start ≥ duration`, inside open/close and the day window · no traveler in two overlapping items · Itai never at a `vegetarian_ok=false` food item · Dana never above 10 steps · ≥1 nature item for Noa, ≥1 nightlife item for Itai when possible · stay within the envelope (sum `price_pp × participants`, per capped traveler) · free activities are fine · split the group when wishes conflict · JSON only.

- [ ] **Step 1: Failing tests** (stub proposer): `days` missing 2027-03-13 → re-ask with that date in the text · the s2 user text for 2027-03-13 lists only `A-ETH-01, A-ETH-07, A-ETH-10` · the envelope numbers appear in the user text.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement + prompt.** **Step 4: Run** → PASS.
- [ ] **Step 5: Live check** on s2/ETH with the logistics output from Task 7 + its envelope → run `python -m trip_team check` (full plan) → write the outcome and the "מה למדתי" line. Write `agent.md`, `test_input.json`, `test_output.json`.
- [ ] **Step 6: Commit** `feat: itinerary agent`.

---

### Task 9: Travel agent graph (feasible path)

**Files:**
- Create: `trip_team/agents/travel_agent.py`, `trip_team/prompts/travel_agent.md`, `tests/test_graph.py`

**Interfaces:**
- Consumes: everything above.
- Produces: `travel_agent.TripState` (TypedDict: `scenario, relax, travelers, screens, destination, logistics, itinerary, feedback, round, result`), with trace in a `Trace` held by the runner (not in state reducers).
- Produces: `travel_agent.build(world, scn, relax: set[str], travelers: list[str], trace: Trace, agents: Agents) -> BuildResult{ok: bool, plan: dict|None, violations: list[Violation], destination: str|None}`. `Agents` = dataclass of callables `choose, logistics, itinerary, tradeoffs` (defaults = the LLM versions; tests pass stubs).
- Graph nodes per spec "Flow". Trace events per the `agent-team-contracts` skill (who logs what, Hebrew summaries naming IDs and travelers). Round rules per D6. `assemble` builds `trip_plan`: `traveler_ids`, transport, lodging, days, `documents` from rules for every traveler, `budget` from `plan_cost` (total rounded to int, by_category ints), `tradeoffs` from `agents.tradeoffs(soft_wishes, decisions)`.
- `choose`: LLM picks among allowed screens → `DestinationChoice`. The reason is logged as a `travel_agent propose` event.
- Produces: `travel_agent.write_veto(world, scn, dest, violations: list[Violation], proposal: dict, *, proposer=None) -> VetoNote` (LLM, prompt `prompts/veto_note.md`) and `travel_agent.guard_veto_note(note, violations, plan, world, dest) -> VetoNote`. Guard rules: `route_to` must be the owner of a violation (`either` allows both, but logistics is forced when the plan has no paid activities). Every `with_id`/`replace_id` must be an ID of that city, else the fix is dropped. On `AgentOutputError`, or an empty note after the guard, fall back to a deterministic note (`summary_he` = joined `message_he`, owner of the first violation, no fixes). `Agents` gains `veto_note`. The verdict always comes from the rules engine.

- [ ] **Step 1: Failing tests** (stubs only, no network):
  - `test_feasible_happy_path`: stubs return a valid s2/ETH plan → `ok`, `check_plan(...) == []`, trace actions start with `propose` and end with `approve`, ≥2 distinct agents.
  - `test_veto_then_fix`: the itinerary stub returns `A-ETH-09` for itai on its first call and a fixed plan on its second → trace contains `veto` (travel_agent, round 1, summary from the VetoNote), `revise` (travel_agent, round 2), `revise` (itinerary, round 2), final `approve`. The itinerary stub's second call receives the VetoNote fixes in its user text.
  - `test_veto_note_guard`: a note stub with `route_to='itinerary'` for a hotel-steps violation → routed to `logistics` · `with_id='A-ATH-01'` in an ETH plan → that fix dropped · a stub raising `AgentOutputError` → deterministic note, the run continues.
  - `test_round_limit_terminates`: the itinerary stub always violates → no event with `round > 3`. After the round-3 veto the build stops (`ok == False`, violations returned) and calls the itinerary stub exactly 3 times. The test finishes in < 2 s.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement graph + prompt.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat: travel agent orchestration graph`.

---

### Task 10: Escalation, alternatives, full runs

**Files:**
- Modify: `trip_team/agents/travel_agent.py`, `trip_team/__main__.py`
- Create: `tests/test_escalation.py`
- Produce: `your_solution/outputs/trip_plan_s{1..4}.json`, `trace_s{1..4}.json`

**Interfaces:**
- Produces: `travel_agent.run_scenario(sid: str, agents: Agents|None=None) -> tuple[dict, list[dict]]`. Main build with `relax=set()`. If not ok (or no allowed screen): log `travel_agent escalate`, then D8. A relax key that changes nothing is skipped. For `everyone_travels`, travelers = all minus the `blocking_travelers` of the best screen. Each alternative = `assemble` output (incl. `status: "feasible"`, `destination`, `traveler_ids`) + `relaxes`. Combined relaxes (e.g. `["budget","passport"]`) are allowed but only tried if single keys yield < 2 alternatives. The infeasible plan has `status`, `violated_constraints` (Hebrew, from the main blockers), `question_for_human` (LLM, one question naming the alternatives), `alternatives`. Fewer than 2 alternatives that pass `check_plan(relax)` → raise `EscalationError`.
- Produces: CLI `python -m trip_team run s1|s2|s3|s4|--all` → writes both files per scenario (UTF-8, `ensure_ascii=False`, indent 2) to `OUTPUTS_DIR`.

- [ ] **Step 1: Failing test** `test_s4_alternatives` (stubs that build valid plans for whatever destination they're given): `status=='infeasible'`, ≥2 alternatives, each `check_plan(world, s4, alt, set(alt['relaxes'])) == []`, `question_for_human` non-empty, the trace contains `escalate`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS (all tests).
- [ ] **Step 5: Real run**: `python -m trip_team run --all`, then from the repo root `python instructions_and_data/selfValidationTool/validate.py` → Expected: `הכול עבר. אפשר להגיש.` Expected statuses: s1/s2/s3 feasible, s4 infeasible. Warnings about wishes are fine only if `tradeoffs` explains them. Fix failures through prompts or code, never by editing an output file.
- [ ] **Step 6: Commit** `feat: escalation with alternatives; outputs for s1-s4`.

---

### Task 11: Stage 4 docs, READMEs, submission

**Files:**
- Fill: `your_solution/stage4-travel-agent/{travel-agent.md,flow.md,rules.md}`, `your_solution/yourProjectCode/README.md`, root `README.md`
- Create (local only, not pushed): `.claude/notes/linkedin-post.md`, `.claude/notes/demo-script.md`

- [ ] **Step 1: Stage 4 docs** (skill `submission-docs`): `travel-agent.md` (role, full prompt from `prompts/travel_agent.md`, order + dependencies, veto handling, messaging) · `flow.md` (Mermaid of the real graph, including the escalate branch) · `rules.md` (3 rounds, feasible conditions, infeasible conditions + what it returns, what it never does).
- [ ] **Step 2: READMEs**: root `README.md` = 3–5 lines (what, LangGraph + model, how to run, link to outputs) replacing the template one. `yourProjectCode/README.md` = setup (venv, `.env` from `.env.example`) + "איך מריצים" (3–5 lines). `pip freeze > requirements.txt` (pins).
- [ ] **Step 3: Final checks**: `pytest -q` → green · `python -m trip_team.secrets_check` → clean · `git status` shows no `.env`, `.venv`, `runs/`, `CLAUDE.md`, `.claude/` · `git ls-files` at the root shows only `README.md`, `.gitignore`, `instructions_and_data/`, `your_solution/` · `python -m trip_team.docs_check --final` → exit 0 · `_example-agent/` deleted · `validate.py` → "הכול עבר" · walk the `quest2-context` submission checklist.
- [ ] **Step 4: LinkedIn + demo script**: post in Hebrew (problem → architecture → the s4 escalation as the highlight → repo link) and a 2–3 min demo script (s2 run live with a veto in the trace, then s4 escalation).
- [ ] **Step 5: Commit + push** `docs: stage 4 and submission`. Gil opens the public repo in an incognito window to confirm access, then submits the monday form.
