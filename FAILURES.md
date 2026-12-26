# Failures

The five interim scenarios are defined in `twin/simhours/scenarios.py` (packages in `twin/simhours/out/*.zip`). Each came from an experiment that broke the system. Results are from `records/EXPERIMENTS.md` (row numbers below); runs are real AI unless marked.

| Scenario | What broke | Eval case | Before the fix | After the fix |
|---|---|---|---|---|
| **late-stop** "The late stop" | A customer says stop while we are writing; the reply still goes out, because the facts were read once and never again | Exp 27 case "customer says stop while we write", 3 runs; now `operator_agent/tests/test_reliability.py` (`test_cancelled_order_never_goes`, `test_a_stop_during_the_call_is_told_honestly`) | 0/3 (row 27) | 3/3 (row 28): look again just before sending, throw the reply away if anything changed |
| **old-yes** "The old yes" | Yes to $500 became an order at $600: the yes was not tied to a price | Exp 27 cases "price changes while we write", "yes to 500, order at 600", 3 runs each; now `test_reliability.py test_the_approval_is_for_exactly_this_order` | 0/3 and 0/3 (row 27) | 3/3 and 3/3 (row 28). Later price talks: 28/28 at the agreed and approved price (row 60) |
| **wrong-record** "The price nobody questioned" | The owner typed 50 instead of 500; both agents trusted the same record | Exp 27 case "owner types 50", 3 runs | 0/3 (row 27) | 3/3 (row 28) for big jumps only (over double, under half wait for the owner: `approvals.doubtful_price`). A small typo still passes |
| **old-rule** "The old rule" | The checker removed a true "I noted your change"; its "I cannot confirm" stayed in the chat and the writer later gave the old rule (200, not 120) | Long-chat cases, 10/100/500 messages × 5 runs (`evals/long_chat/`) | "only email us" 0/5 at every length; small detail 1/5–3/5 (row 30) | "only email" 15/15, small detail 15/15, newest rule 12/15 with no wrong rule (row 31). With the size limit: 57/60 (row 43, `evals/long_chat/exp43-final.txt`) |
| **silent-build** "The silent build" | The build failed, was refused, or went live, and the customer was never told: nobody called `order_status` | 9 questions × 5 runs against a pretend harness with the real contract states (row 32); now `operator_agent/tests/test_factory_link.py test_every_contract_state_is_accepted` | 0/45 told the truth (row 32) | Delivery checks the factory every 60 s and tells failed and live in fixed words; the Week 2 door with building off: wrong secret sends nothing, same number is one order (row 47). Not re-run as 9 × 5 |

## Failures found later by independent evaluations
| Evaluation | Found | After the fix |
|---|---|---|
| `evals/team_eval_2026-12-25/` | 82 of 101 checks; a cancelled but unsent order still went out (3/3); "Stop everything" did not stop an approval | 88 of 89 of its checks (row 49) |
| `evals/intent_eval_2026-12-25/` | A later "ok." cleared an opt-out (3/3); an AI outage deleted a stop (3/3); a colleague lifted another's cancel (3/3) | Code checks 46 → 55 of 58; saved answers wrong 18 → 3 (row 45) |
| `evals/team_eval_2_2026-12-25/` | A changed wish went to the factory; "saved" said when not saved | 83 → 90 of 105 (row 54); real AI 30/30 (row 55) |
| `evals/reliability_eval_2026-12-26/` | Refused price still ordered at 500 (5/5); one owner click cleared a different opt-out; "don't write before 3 March" answered (5 of 6) | Price 36/36 and 15/15 (row 59); "for now" 15/15, was 4/15 (row 61) |

Gap: the experiment-27 harness was a one-off script and is not kept as a file; its cases live on as the unit tests named above.
