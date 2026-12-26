# Operator agent

A team of five AI agents that sells the owner's products, under the owner's rules. The first product is the Week 2 delivery harness, sold as a custom app pilot (`registry/products/delivery-harness.yaml`). Built and tested on practice data and in the Sim Hours market. **Not production-ready**: see `CLAIMS.md`.

## Documents
| File | What |
|---|---|
| `ARCHITECTURE.md` | Agents, roles, tools, how work moves, persistence, policy tiers, registries |
| `CONTEXT.md` | What enters each agent's context, size budgets, memory, compaction |
| `AUTONOMY.md` | What the system does alone, with the owner, never |
| `OFFER.md` / `RULES.md` | The offer from the product card, and the owner's numbered rules |
| `FAILURES.md` | Each interim scenario, its eval case, before and after the fix |
| `RESULTS.md` | What happened in the runs, with the file behind each number |
| `CLAIMS.md` | Each claim, its file, the known gaps |
| `docs/TEAM.md` | Longer how-it-works, every failure fixed so far |
| `records/EXPERIMENTS.md` | One line per experiment (61 rows), the source of most figures |

## How to start it
```
python -m venv .venv && .venv/bin/pip install -r requirements.txt
export GEMINI_API_KEY=... GROQ_API_KEY=...   # else read from ../software-factory/.env (operator_agent/agents/model.py)
.venv/bin/python -m operator_agent.page          # http://localhost:8200 customer page, /owner the owner page
.venv/bin/python -m unittest discover -s operator_agent/tests -t .
```
- The owner's goal: `registry/owner/goal.yaml`. Rules and numbers: `registry/owner/policy.yaml` (`team_works_alone: false` switches the Lead, Research and Outreach off).
- Factory: `registry/factory.yaml`. `practice` builds nothing. `factory_v1` calls the Week 2 front door (Factory contract v1) and needs `FACTORY_SECRET`.
- Sim Hours market: `python -m operator_agent.market_door.run` connects to the market relay and serves its events (`operator_agent/market_door/`).
- Export the run records to `traces/`: `python scripts/export_run.py`.

Runtime state is in `var/` (not in git): `business.db` (the truth), `checkpoints.db` (LangGraph steps).

## Framework and models
- **LangGraph** (parent graph `operator_agent/graph/main_graph.py`, SQLite checkpointer). SQLite for the business records. A small HTTP page in the standard library.
- **Models, free tiers**: Google `gemini-3.1-flash-lite`, `gemini-3.5-flash-lite`, `gemini-3.8-flash`; on Groq `openai/gpt-oss-120b`, `qwen/qwen3.8-27b`. Each agent card in `registry/agents/` lists its models in order (first, then backup). The intent reviewer never uses a model of the intent reader.

## Credit
- Reused libraries: LangGraph and its SQLite checkpointer, PyYAML, pydantic (`requirements.txt`).
- The delivery channel is our own Week 2 harness (separate repository), called through its Factory contract v1.
- **Our own parts**: everything in `operator_agent/`, `registry/`, `market/`, `evals/` harnesses, `scripts/`, `twin/`. Code was written with Claude Code (AI pair programming); the design decisions and experiments are recorded in `records/EXPERIMENTS.md`.
