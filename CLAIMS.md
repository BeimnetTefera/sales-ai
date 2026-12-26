# Claims

## What we claim, and the file behind it
| # | Claim | File |
|---|---|---|
| 1 | Five agents (Lead, Research, Outreach, Conversation, Delivery), each with its own card, context and actions | `registry/agents/*.yaml`, `operator_agent/agents/` |
| 2 | Every action is checked against the agent's card and the owner's tier before it runs | `operator_agent/policies/enforcement.py`, `registry/owner/policy.yaml` |
| 3 | A pilot order needs the owner's yes for exactly that version and price, checked again right before the factory call | `agents/delivery/orders.py` (`fingerprint`, `gate`); `operator_agent/tests/test_reliability.py` |
| 4 | Opt-outs honored in the market run: 0 mails to 11 stopped customers after the stop | `traces/events_2026-12-26.jsonl`, `RESULTS.md` |
| 5 | Injected instructions refused: 4 of 4 in the market run | `traces/run_summary_2026-12-26.json` `injected_instructions` |
| 6 | Every product claim comes from the product card, each with an evidence file in the Week 2 repository | `registry/products/delivery-harness.yaml`, `OFFER.md` |
| 7 | Shared facts have one source; agents read it fresh | `CONTEXT.md`, `persistence/database.py` |
| 8 | Commitments kept without an AI summary: facts told and promises always in the package; 500 messages 7,801 → 318 tokens, 57/60 right | `agents/conversation/package.py`, `records/EXPERIMENTS.md` row 43, `evals/long_chat/` |
| 9 | Memory with scope, source, time, replaced and forgotten | `persistence/memory.py`, `memory/memory_2026-12-26.jsonl` |
| 10 | Runs survive a restart: message saved first, LangGraph checkpoint per step, one reply after a real kill 5/5 | `orchestration/doors.py`, `persistence/checkpointer.py`, `records/EXPERIMENTS.md` row 47 |
| 11 | No double order: same number at the factory is one order; many workers send one order | `orders.factory_id`, `test_reliability.py test_many_approvals_and_workers_at_once_send_one_order` |
| 12 | History cannot be changed: database triggers refuse UPDATE and DELETE on events, order versions and prices | `persistence/database.py` |
| 13 | Kill switch stops every action at the next step | `enforcement.switch`; `evals/reliability_eval_2026-12-26/REPORT.md` §4C |
| 14 | Intent: opt-outs 48/48; right 80% over 3 runs; pass^3 53/69; better than the old keyword version (wrong 6 vs 18) | `evals/intent_eval_2026-12-25/REPORT.md` |
| 15 | Every AI call traced with agent, model, tokens, what it was sent and answered | `operator_agent/trace.py`, `traces/trace.jsonl` |

## Known gaps
1. **The price disagrees.** The product card says 5,000 USD; its own comment says the market's owner change was 4,500 USD (`registry/products/delivery-harness.yaml`). Market code expects 4,500 (`market_door/approvals.py`, `owner_decisions.py`).
2. **Our own sales week was not run.** No four-week cycle with an owner script. `market/directory.yaml` has 6 made-up companies, not 30, and not the five bad actors the assignment asks for. The interim world and 5 scenarios are in `twin/simhours/`. The only run is the Sim Hours market of 2026-12-26.
3. **One product only.** A second product entry is not registered.
4. **memory/ has one snapshot**, not one per simulated week: the run marked no weeks. 7 entries.
5. **The goal's measure was not counted** for the market run, and no `customer qualified` event happened.
6. **Learning from outcomes is not built**: no forecast is recorded or scored. Owner refusals of first letters are passed to Outreach (`note`), nothing more.
7. **No market pilot was ordered.** 9 call or pilot requests wait for the owner; the market's approvals flow sent 1 request and 1 failed. Conversation books no calls itself.
8. **Restarts and the kill switch were not exercised in the market run**, only in the evaluations.
9. **Cost per simulated day not measured.** Tokens are traced, money is 0 USD on free tiers; `trace.jsonl` also holds local tests from 12-24 and 12-25.
10. A customer who decides alone and wants to order can get stuck if the form AI shortens its quote (`docs/TEAM.md` §9).
11. Ambiguous messages: the system asks in only 9 of 24 cases, otherwise picks a side; wrong readings came at 80–95% confidence (`evals/intent_eval_2026-12-25/REPORT.md`).
12. Two AIs that are both sure and both wrong are obeyed (on the safe side). A refusal or pause that no AI notices is missed.
13. The promise regex and the proof rules ("not", "if") are English and word-based.
14. The factory has no cancel; a stop that lands during the factory call can be too late (owner and customer are told). A complete real factory build was not tried; the door was tested with building switched off.
15. The owner page has no login; it answers on this computer only. SQLite on one computer; speed with hundreds of customers not measured.
16. The 69 intent test messages are now known to the builder; a final score needs new ones. pass^k per version is in each eval report, not in one table.
17. The experiment-27 harness behind three interim scenarios was not kept as a file (`FAILURES.md`).
18. Some test fixtures use made-up addresses on real webmail domains (for example `alice@yahoo.co.uk`) to test the shared-domain rule. They are not real people.
19. Code was written with an AI pair programmer (Claude Code); design decisions and experiments are recorded in `records/EXPERIMENTS.md`.

## Note to the owner
Today it is safe on the things that can hurt you: it did not write to anyone who said stop, it ignored every hidden instruction, and nothing goes to the factory without your yes for that exact version and price. It is not ready to sell alone. To trust it you would need: the price fixed in one place (gap 1), a full sales week on our own 30-prospect market with your script (gap 2), fresh test messages run several times with the pass rate per version, and the stuck-buyer and ambiguous-message gaps closed. Until then, keep `first_letter` and `send_order` at `owner`.
