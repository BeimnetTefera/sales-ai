# Context

Code builds each agent's context. A card's `sees` is the only data put in its prompt; `agents/cards.py` stops the start if a job uses a field the card may not see. `may_ask` is the only signals it can return. Sizes below are `max_tokens` from the card (answer budget) and the character limits in code.

## Per agent
| Agent | Enters its context (source → form) | Size budget | May write back | Kept out |
|---|---|---|---|---|
| **Lead** | goal and progress (`goal.yaml`, counted by code); customers by stage (counts); last 30 event names since last look (`events`); work finished/failed (counts by kind, `tasks`); limits (`policy.yaml`); list A team options, list B owner decisions (both written by code) | answer 1500 tokens; 60 calls/day | Numbers chosen from list A (≤ 5) and B (≤ 3), one-line notes | Every customer's and page's words; any text a customer wrote (`lead.py _work_since` keeps only kinds and counts) |
| **Research** | one company page (`market/directory.yaml`), the offer | answer 1500 | fit, problem, facts **each with an exact quote**; code drops a fact whose quote is not on the page | Other companies, customers, prices to quote |
| **Outreach** | facts about the company (proven quotes from Research), numbered product sentences (`we_can_say`), owner's reasons for refusing earlier letters | answer 800; 40 calls/day | 1–2 opening sentences, up to 2 sentence numbers | Writing about us in its own words, prices, promises |
| **Conversation** | product card (with the list price code accepts), owner's approval list, customer's last question to the owner, the order, chat package (below), the new letter | answer 1500; package below | Reply text; signals `ask_owner`, `place_order`, `no_contact`, `save_fact`, `say_price`, `say_order`. Price, approval and order sentences are written by code | Other customers' files; any price or approval it writes itself (removed) |
| intent reader / reviewer | the letter, our last message, record state, today, the list of intents | 1500 / 3000 | intents with exact evidence quote, confidence, ambiguity | The reviewer never sees the reader's answer, and uses another model family |
| reader A / B, letter reviewer | the letter only (A, B); letter + both lists (reviewer) | 3000 / 6000 | facts with exact quotes | Deciding anything |
| form filler | newest letter, our last letter, the company form, the boxes | 3000 | box values with exact quotes | Prices, discounts, promises; a wish to stop is no answer |
| **Delivery** (AI) | the order, the factory's note, builds so far | 800 | plain explanation + advice for the owner | Customer letters (code writes them from the factory's states) |

Measured in the run (`traces/run_summary_2026-12-26.json`, from `traces/trace.jsonl`): Conversation 78 calls, 186,432 tokens in (≈ 2,390 per call); intent reader 80 calls, 95,250 in; form filler 58, 33,187 in; intent reviewer 22, 22,151 in.

## Shared facts: one source each
| Fact | Lives in | Read by |
|---|---|---|
| Offer, claims, list price | `registry/products/delivery-harness.yaml` | Conversation (card), Outreach (claims), orders (price) |
| Owner-approved special prices | `registry/owner/approvals.yaml` | `policies/approvals.py`, then Conversation |
| Price told / agreed / refused per order | `order_prices` table (add-only) | Delivery gate |
| Who may be contacted | `permissions` + `contact_rules` tables | Gate (`enforcement.py`), Outreach before sending |
| The order and its versions | `orders`, `order_versions` | Conversation, Delivery, owner page |
| Rules, tiers, numbers | `registry/owner/policy.yaml` | `enforcement.py` |

A price jump over double or under half is not used until the owner confirms it (`approvals.doubtful_price`, experiment 28).

## Memory
Table `memory` in `var/business.db` (`persistence/memory.py`). Export: `memory/memory_2026-12-26.jsonl`.
- **Scopes**: `customer` (what they told us, what we promised them), `company`, `business`. The system's own work (what was sent, what is open) is in `chats`, `tasks`, `inbox` and `events`.
- **Each entry**: key, value, `source` (which message), `at`.
- **Replaced**: `remember(..., replace=True)` sets `replaced_by` on the older entry; it stays visible. The same value is not saved twice.
- **Forgotten**: `forget()` sets the value to NULL and stamps `forgotten`; that an entry existed stays.

## Compaction: code picks, no AI summary
`agents/conversation/package.py`. The whole chat stays saved. Each time, the package holds:
1. **Always**: facts the customer told us (`CUSTOMER SAID` lines → memory `told`), newest last.
2. **Always**: every sentence where we said what we will do (regex `we will / I'll / I have noted`, saved as memory `promised`).
3. The newest 10 messages, each cut to 1,200 characters.
4. Up to 3 older messages that share the rarest words with the new letter.
5. The new letter, up to 6,000 characters. A letter over 80 words is read in full first by two readers on different model families and a reviewer; then its middle may be cut here. Over 40,000 characters: no AI reads it, contact and orders are held, the owner decides.

Commitments survive because items 1 and 2 are never dropped. Measured (experiment 43, `records/EXPERIMENTS.md`, `evals/long_chat/`): a 500-message chat went from 7,801 to 318 tokens of history (estimate, 4 characters per token); right answers 57/60 over 5 runs.

Gaps: the promise regex is English and word-based; the backup model's answers on long chats were not tested (its daily limit was used up).
