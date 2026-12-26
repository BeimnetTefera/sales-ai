# Architecture

## The agents
| Agent | Role | Tools (`may_do` on its card) | AI is used for |
|---|---|---|---|
| **Lead** | Judges what holds us back, chooses which tasks exist, tells the owner what to decide first | `give_task`, `report` | Choosing numbers from two lists that code wrote. Never sees a customer's or a page's words |
| **Research** | Finds companies, reads their own page | `read_company`, `save_prospect` | Reading. Code keeps only facts whose quote is on the page |
| **Outreach** | First letter and at most 2 reminders | `first_letter`, `follow_up` | 1–2 opening sentences about *their* situation. Sentences about us are copied from the product card by code |
| **Conversation** | Understands and answers customers, passes a wish to buy to the owner | `write_reply`, `pass_order_to_owner` | Reply, plus helpers that decide nothing: intent reader, intent reviewer (other model family), two long-letter readers and a reviewer, form filler, reply checker |
| **Delivery** | Approved order to the factory, follows it, tells real news in fixed words | `send_order`, `check_order`, `tell_order_news` | Explaining a failed build to the owner |

Cards: `registry/agents/*.yaml`. Code: `operator_agent/agents/<name>/`.

## How work moves
```
Customer mail ─► door (save first) ─► task list (business.db) ─► free worker ─► parent graph
Owner page / market owner events ─────────────►│                               open → route → agent → check → owner item? → report
Heartbeat (plain code, every 10 s) ───────────►│
Agent action ─► gate (enforcement.py: card, tier, contact permission, unread message, stop switch) ─► customer / factory
```
- `operator_agent/orchestration/doors.py` saves every message before anything runs. `registry/doors.yaml` maps a door to an agent; the code never reads the message to decide this.
- `orchestration/task_queue.py`: 4 workers, a lease with a secret token, one running task per company (`one_running_per_lane`), one waiting copy per task (`one_pending_task`), retries with longer pauses, max 4 attempts.
- `graph/main_graph.py`: one LangGraph parent graph for all agents. `check` accepts a task as done only when the proof is in our records (the letter is in the chat, the order left `waiting`, the research is saved).
- A customer message goes straight to Conversation. The Lead wakes on important events (`events.WAKES_LEAD`: order waiting, contact stopped, build failed, research done, task failed … 18 kinds) and every 24 h.

## Where one agent was chosen over several
- **Reading 30 company pages: one agent, no helper.** Experiment 14: one agent right 5/5 and 5/5; a helper that passed notes 0/5 and 0/5, and it passed on a page's trick ($0) 1/5 (`records/EXPERIMENTS.md` row 14).
- **The order of work: fixed numbers, not the Lead's AI.** The Lead's AI put the right thing first in 60 of 64 cases, the fixed order in 64 of 64 (`docs/TEAM.md` §8).
- **Where we split, and why**: different untrusted text (pages vs customer mail), different power (only Delivery reaches the factory; Lead and Research reach nobody), different clocks (reply now, plan daily, check factory every 60 s, remind after 3 days), different policy tiers per action, and small per-agent context. A customer is a row, not an agent: always five agents.
- **Agents never hold their own copy of a shared fact.** Price, approvals, orders and contact permission live once in `var/business.db` and are read fresh before each action.

## Persistence and resume
- `var/business.db` (`persistence/database.py`): customers, permissions, contact rules, chats, companies, orders, order versions, prices, tasks, owner items, memory, events. `PRAGMA synchronous=FULL`. A record and its event are saved in one transaction.
- `events`, `order_versions`, `order_prices` are add-only: SQLite triggers refuse UPDATE and DELETE.
- `var/checkpoints.db` (`persistence/checkpointer.py`): LangGraph saves after every step, one thread per customer (`customer:C-0001`), so a restart goes on from that step. Deleted when the task finishes.
- Exactly once: the factory takes the same order number twice as one order (`orders.factory_id`); market mail carries an idempotency key (`sim-…` in `traces/events_2026-12-26.jsonl`); a worker that lost its lease cannot finish its task.

## Policy tiers
`registry/owner/policy.yaml`, only the owner edits it. `go`: the agent does it. `tell`: it does it and the owner sees it. `owner`: waits for the owner's yes. `never`: nobody. `policies/enforcement.py` checks every action against the agent's card and the tier, refuses writes to a closed contact or while a message is unread, and stops everything when the owner's stop switch is on. At start, a card that lists an action the owner set to `never` stops the program. Details: `AUTONOMY.md`.

## Registries: how something new enters
| To add | Change | Checked by |
|---|---|---|
| A product | A new file in `registry/products/` (what we sell, price, `we_can_say` each with `proof`, `we_cannot_say`) | Loaded by the conversation package; claims are copied from it word for word |
| An owner rule or number | `registry/owner/policy.yaml`, `goal.yaml`, `approvals.yaml` | `enforcement.py` at start |
| An agent | A card in `registry/agents/` (id, version, models, max_tokens, sees, may_ask, may_do, never, job) | `agents/cards.py`: unknown keys, unknown `sees` fields or a missing field stop the program |
| An event source | A line in `registry/doors.yaml` | Unknown doors: event kept, nothing runs, owner sees it |

Gap: only one product is registered (`CLAIMS.md`).
