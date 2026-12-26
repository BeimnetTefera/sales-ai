# The five-agent team (built 2026-12-25)

Built and tested with practice data only. **Not production-ready.** An independent evaluation on 12-25 (`evals/team_eval_2026-12-25/`) found 19 failed checks. Section 10 says what changed after it. A second one (`evals/team_eval_2_2026-12-25/`) found four more serious failures. Section 11 says what changed.

## 1. Architecture
```mermaid
flowchart TB
  C([Customer]) -->|message| D[doors: save first]
  O([Owner page]) -->|yes, no, stop, goal| Q
  H[Heartbeat: plain code] --> Q
  D --> Q[(Task list in business.db)]
  Q -->|a free worker takes one| OPEN
  subgraph G[Parent graph: main_graph.py]
    OPEN[open] --> R{which agent?}
    R --> L[Lead: look, plan, assign, tell owner]
    R --> RE[Research: find, read page, prove, save]
    R --> OU[Outreach: draft, compose, send, remind]
    R --> CO[Conversation: understand, act, read, form, write, send]
    R --> DE[Delivery: hand over, ask factory, tell customer, explain]
    L & RE & OU & CO & DE --> CH[check: is it really done?]
    CH -->|needs a yes| OW[owner item]
    CH --> REP[report: result and event]
    OW --> REP
  end
  L -->|new tasks| Q
  REP -->|important event only| Q
  OW --> O
  CO --> GATE
  OU --> GATE
  DE --> GATE
  GATE[Gate: enforcement.py + contact permission] --> C
  DE --> FG{Factory gate: is the approval still true now?}
  FG -->|yes| F[Software Factory, contract v1]
  FG -->|no| OW
```

## 2. Who does what
| Agent | Does | AI is used for | Cannot |
|---|---|---|---|
| Lead | Judges what holds us back, chooses tasks, picks up failed and silent cases, says what the owner should decide first | Judging, and choosing from two lists that code wrote (team work, owner decisions). Choosing nothing while work is possible is not accepted | Write to customers, approve, lift a "no contact". It never sees a customer's words |
| Research | Finds companies, reads their page | Reading. Code keeps only what the page's own words prove | Contact anyone |
| Outreach | First letter (after the owner's yes), at most 2 reminders. Looks again directly before sending | One opening about *their* situation. Sentences about us are copied from the product card | Write to someone who said no, promise anything |
| Conversation | Understands and answers customers, passes a wish to buy to the owner | Intent reader, independent reviewer, form, reply, checker | Approve, discount, build |
| Delivery | Approved order to the factory, follows it, tells real news in fixed words | Explaining a failed build to the owner | Send an order the owner did not approve |

Each card in `registry/agents/` lists what its agent `may_do`. `registry/owner/policy.yaml` says for each action: go, tell, owner or never. The gate checks both.

## 3. Who works when
- **A customer writes:** straight to Conversation. The Lead is not woken.
- **The Lead wakes up** for important events (wish to buy, opt-out, build failed, research done, task failed ...) and once a day. Many events make one wake-up.
- **A task is done** only when `check` finds the proof in our records: the letter is in the chat, the order is no longer waiting to be sent, the research is saved. "I did it" is not enough. For the Lead, a new-names search and a status check, only the shape of the result is checked. A task that needs a yes ends as an owner item, and the yes starts a new task.
- **Something fails:** it is tried again with longer pauses, then the owner sees it and the Lead can plan it again once.

## 4. What is saved where
| | File | What |
|---|---|---|
| Work in the middle of a run | `var/checkpoints.db` | LangGraph's saved steps, one thread per customer. Deleted when the task is finished |
| Business records | `var/business.db` | customers, permissions, chats, companies, orders, tasks, inbox, settings |
| History | `events` table | Can only be added to. The database refuses to change or delete a row |
| Long-term memory | `memory` table | Facts about a company or our business, each with its source |

A record and its event are saved together or not at all. No AI thinking is stored. `traces/trace.jsonl` keeps what each AI was sent and answered.
The old `var/*.json` files are read in once, on the first start. They are not changed.

## 5. Many customers
Each customer has an ID (`C-0001`) and an own thread (`customer:C-0001`). There are always five agents. A customer is a row, not an agent.
Four workers share one task list. Two customers can be served at the same time, two tasks for **the same company** never. The same task cannot wait twice. A worker that dies loses its task to another one.

## 6. Stop, cancel and no contact
| Customer | What happens |
|---|---|
| "Never write to me again" (both AIs sure) | Silence at once. The owner sees the words and confirms, or says "this was no opt-out", and then we answer. Without an answer the silence stays. Later messages are saved and shown to the owner, they never open contact |
| It may mean "no more messages" (one AI, or both unsure) | Silence now, the owner decides. We do not write to ask |
| "Please don't write before 3 March" (both AIs sure, same day) | Silence until that day, also after a restart. Then the owner is asked if we should write. A question in the same message is answered on that day |
| "Not now", "give me a few days" (no clear day) | Silence, until the owner types a day or decides |
| They do not accept the price | The order is held, an approval ends, and the owner sees the price question (section 12) |
| It may mean "stop the work" | The order is held and we ask. Nothing is cancelled |
| They change what they want | The order gets a new version. An approval of an older version ends (section 11) |
| "Cancel the order" | The order is held at once. The owner confirms the cancellation |
| No contact, order still waiting | Not cancelled. If a question to the customer is open, the order cannot go. If not, the owner must say "I am sure" |
| Someone paused or cancelled | Only that person, or the owner, starts it again |
| AI is down | The message stays, the owner sees it, orders of that company wait |
| Message over 40,000 characters | Saved complete, no AI reads it. Silence, and an approval ends at once, until the owner says what the message means. "Mark as read" alone changes nothing |
| Stops after the owner's yes, before the factory has it | The approval ends. Only a new yes from the owner sends it |
| Two people at one email domain | Two separate customers, until the owner or Research's proof says that they are one company |

## 7. How to run
```
.venv/bin/python -m operator_agent.page          # http://localhost:8200 customer, /owner you
.venv/bin/python -m unittest discover -s operator_agent/tests -t .
```
The start takes 30 to 60 seconds here, because LangGraph is many small files on the Windows drive. It is much faster with the packages on the Linux disk:
`python3 -m venv ~/.venvs/operator && ~/.venvs/operator/bin/pip install -r requirements.txt`, then use `~/.venvs/operator/bin/python`.

Goal: `registry/owner/goal.yaml`. Rules and numbers: `registry/owner/policy.yaml` (`team_works_alone: false` switches the Lead, Research and Outreach off).
Factory: `registry/factory.yaml`. `practice` builds nothing. `factory_v1` calls the Week 2 front door and needs `FACTORY_SECRET` in the environment.

## 8. Limits we know
- **The factory is outside our database.** Between our last check and the factory's answer nobody can be sure. A stop in that moment can be too late: then the owner is told, and the customer hears the truth. The factory has no cancel.
- Two people from one real company are treated as strangers until the owner answers. Both can ask for an order, but none can be approved before that answer, and then only one.
- The rules for proof look at words like "not" and "if", mostly English. In other languages a cut quote can still pass if both AIs make the same mistake.
- **The Lead does not decide the order of the work.** It chooses which tasks exist, and says what the owner should look at first. Which waiting task runs first comes from fixed numbers in the task list. That is on purpose: in the evaluation the Lead's AI put the right thing first in 60 of 64 cases, and the fixed order in 64 of 64. We change this only when a test shows that the AI makes better business decisions.
- Two AIs that are both sure and both wrong are obeyed first, on the safe side: silence, or a held order. A person must confirm both. If the first AI is sure that a hidden "stop" is a normal message, nobody checks it again.
- The checker can miss a false promise in words that our rules do not list.
- An unclear message costs one more question. In our last run 10 of 69 messages got this or another careful answer instead of the best one.
- If someone ends contact and cancels in one message, and the second AI is unsure about the cancel, the order is held but there is no "cancel" button. The owner refuses the order instead.
- The opening of a first letter can still guess a little ("this takes a lot of your time"). The owner reads it before it goes.
- The owner page has no login. It only answers on this computer.
- SQLite and one computer. Speed with hundreds of customers was not measured.
- Real emails, a real company search and a complete real factory build were not tried. The factory door was tested with building switched off.

## 9. Not done
- **Open, on purpose:** a customer who decides alone and wants to order can get stuck. If the form AI shortens its quote for "what to build", our code refuses it, and the app then waits for "everyone who must agree" instead of asking what to build (evaluation 12-26, failure 4). For CLAIMS.md and FAILURES.md.
- Conversation books no calls yet.
- Research uses 6 made-up companies (`market/directory.yaml`), not a real search and not the 30 the assignment asks for.
- No connection to the Sim Hours market. Also open from the assignment: a second product, the sales week, the graded root documents.

## 10. After the independent evaluation (12-25)
| Failure | Now | Where |
|---|---|---|
| A cancelled order still went to the factory. "Stop everything" did not stop an approval | `gate()` looks at everything again in the same transaction that marks the order `submitting`, directly before every call | `agents/delivery/orders.py` |
| A very long message was not in the chat and stopped nothing | Saved complete, contact and orders held, owner item | `persistence/chats.py`, `orchestration/doors.py` |
| Strangers on one mail service were one company | A domain is a company only with evidence: Research's page, or the owner's answer | `persistence/customers.py` |
| Old letters went out after an answer or a "no" | `why_not_now()` directly before sending | `agents/outreach/outreach.py` |
| The Lead took the list in order and missed waiting orders | Two lists, a judgment, first things first, no empty answer | `agents/lead/lead.py`, `registry/agents/lead.yaml` |
| One bad field lost a whole AI answer | Each part is checked alone. A lost part means: ask, never go forward | `agents/conversation/intent/meaning.py` |
| "cancel anything" from "do not cancel anything" counted as proof | The part around the quote is checked for "not" and "if". The whole sentence is saved | the same file |
| Thin history | Fixed event names (`CUSTOMER_MESSAGE_RECEIVED` ...) with order, customer, task and actor | `orchestration/events.py` |
| "I cannot confirm this" and "would you like to order?" too often | We say what we know, and name the one thing we do not know | `agents/conversation/checker.py`, `registry/agents/conversation.yaml` |

**States of an order:** `waiting` → `sending` (approved) → `submitting` (gate passed, calling) → `placed` or `rejected`. A block sends it back to `waiting`. If only "Stop everything" or an open question is in the way, it stays `sending` and the approval stays.
**No answer from the factory** means "unclear", not "not sent". We ask the factory before we say anything, and the same number twice is one order there.

**Old records** are brought up to date once, at the first start (`old_records.version_2`). Companies that were joined only by the domain are taken apart, and the owner is asked about each. An order that was approved but not sent before the update needs a new approval. Copy `var/` first if you want to go back: the older version cannot use the new file.

## 11. After the second evaluation (12-26)
| Failure | Now | Where |
|---|---|---|
| The customer changed the wish, the factory got the old one | Each change makes a new version of the order (`order_versions`, can only be added to). A new version ends the approval. The owner sees the old and the new text, and a yes counts only for the version on the screen. Delivery sends the saved text of the approved version, and the gate compares again | `agents/delivery/orders.py` `renew`, `decide`, `gate`, `send` |
| "Saved" was said when it was not | "Saved" only if the message is found in the database. If not: error 503, and the page keeps the text and sends it again with the same number. The same number never makes two messages | `page.py` `_failed`, `page.html`, `persistence/chats.py` `receive` |
| "I read it" let an old approval through | Four different things: read, say what the message means, approve an order, cancel or pause. The approval ends when the message arrives, or when the owner says what it means, not when we next try the factory. The same for messages that no AI, or only one AI, could read | `page.py` `decide_message`, `orders.end_approval` |
| Two AIs agreed on "no more messages" and nobody saw it | Silence at once, and always a question to the owner with the words and how both AIs read them | `agents/conversation/intent/meaning.py` `_contact`, `policies/permissions.py` |

**What makes a new version:** what to build, a rule of their shop, volume, tools, start date. Not: budget, who must agree, small talk. A fact that only the reply AI noted counts too, if it brings something new from this message.
**Too late:** if the factory has the order already, the customer hears that it has the earlier version, and the owner gets the change. The factory cannot change or cancel an order.
**No answer from the factory, then a change:** we first ask which version it has. The same number with another text would change nothing there.
**Old records** are brought up to date at the first start (version 3). An approved order whose wish had changed gets a new version and needs a new yes. Copy `var/` first if you want to go back.

**Still open:** a change that no AI notices does not make a version. Words that both AIs read wrongly as "cancel" hold the order until the owner looks. A second or two can pass in which the factory already got the order while the change is still being read: then "too late" applies.

## 12. After the third evaluation (12-26)
| Failure | Now | Where |
|---|---|---|
| The customer refused the price after the approval, and the order went out at 500 | A refused price holds the order and ends the approval. Every price step is kept (`order_prices`, can only be added to). To send it we need three things: the customer's yes to exactly this price, the owner's yes to the order at this price, and the gate checks both again | `agents/delivery/orders.py` `about_price`, `price_problem`, `gate` |
| "No opt-out" on one message also cancelled a clear "never write again" | Each message has its own row (`contact_rules`) and its own answer. The state of a customer is worked out from all rows, the strictest wins | `policies/permissions.py`, `intent/meaning.py` `owner_says` |
| "Don't write before 3 March" got a mail | A new intent, "no messages for now". Both AIs must read the same day, else the owner decides. Every letter checks the date again in the moment of saving | `intent/meaning.py`, `policies/permissions.py`, `orchestration/task_manager.py` `pauses_over` |

**What counts as a yes to a price:** they write the number, or they answer our question about that number. "Go ahead" while their own offer is still open does not count: we ask.
**The factory gets no price.** Its contract has no field for it. The price is on our order, and the gate compares it.
**Dates** use the date of this computer. For a customer in a time zone behind ours, the pause can end some hours early.
**Two messages read together** (they came while we were writing) have one row and one answer. The owner sees both texts.
**Old records** are brought up to date at the first start (version 4). Copy `var/` first if you want to go back.
**Still open:** a refusal or a pause that no AI notices. "Try 5 times" on the customer page skips these checks. "Call me instead" still gets a mail.
