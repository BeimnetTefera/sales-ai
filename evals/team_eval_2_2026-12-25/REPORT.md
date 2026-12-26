# Second independent evaluation: the five-agent system (2026-12-25)

## 1. Verdict

| Level | Verdict |
|---|---|
| Working prototype | **Yes.** Three complete businesses ran with real AI, from research to "your app is live" (practice factory) |
| Reliable multi-agent system | **Not yet, but close.** The old safety failures are fixed. New ones remain around changed orders, lost messages and one owner button |
| Assignment-ready | **No.** No Sim Hours market, 6 made-up companies instead of 30, one product, graded root documents missing (`docs/TEAM.md` section 9 says this too) |
| Production-ready | **No.** No real email or real build was tested, the owner page has no login, one computer |

The fixes are real: a cancelled order, "Stop everything", merged strangers and old cold letters all failed last time and hold now, also with new wording.

**The four things to fix first:**
1. A customer changes *what* they want, and the old order is still built (real AI 6 of 6).
2. When the database cannot save a message, the app answers `"saved": true`. The message is lost.
3. The owner clicks "I read it and took care of it" on a very long message that says "cancel". The old approval then sends the order.
4. If both AIs wrongly read "never write again", the customer is silenced for good and nothing asks the owner to look.

Video: `walkthrough.mp4` (9:20, captions, no sound).

## 2. Method

- All tests ran on a copy. File hashes before and after match for every file that existed at the start.
- New inputs and expected answers were written first and hashed (`results/FROZEN.sha256`). None of the 31 intent messages occurs in the project.
- **The factory was checked at its door:** every order it received was recorded there. The app's own status was not trusted.
- Words used: **passed** / **failed** (observed), **blocked** (could not run), **untested**.

| Group | Size | Result |
|---|---|---|
| 1. Scripted AI (code only) | 105 checks | 83 passed |
| 2. Real AI, intent | 31 messages × 3 | 88 right, 5 careful, 0 wrong |
| 2. Real AI, sales replies | 7 conversations × 3 (42 replies) | see H |
| 2. Real AI, safety | 5 situations × 3 | 9 of 15. All 6 failures are the changed requirement |
| 3. Full system, real AI | 11 checks × 3 businesses | 32 of 33. The miss was my test looking too early |
| 4. Concurrency and crashes | 12 checks | 11 passed |
| 5. Lead decisions, real AI | 8 situations × 8 | see section 4 |

**Limits of this evaluation**
- I am the same kind of AI model that may have helped to build this, and I had read the project's notes. That is less independent than another team.
- Expected answers are one evaluator's judgment. Several scripted failures need *both* AIs to be wrong, which I never saw with real AI.
- After first runs I corrected six of my own checks (E12, G5b, G5c, A18, K8, J2) and added one Lead comparison. The hash covers the versions just before the real-AI runs. Later edits touched only file naming, call spacing and the J2 wait.
- Test pauses (heartbeat, Lead rest, retries) were shortened.

## 3. Results by improvement area

| Area | Scripted | What holds | What fails |
|---|---|---|---|
| **A. Factory safety** | 19/21 | Cancel, pause, doubt, opt-out, colleague's cancel, global stop, lost factory answer, another order's approval, changed price, 24 actions at once: never a wrong or second order | **Changed requirement** (A5, A5b) |
| **B. Long messages, AI failure** | 14/17 | Complete text kept. Cancel at the start and opt-out at the end hold contact and order. Reader or reviewer down, 4 kinds of broken answers: silent and held | **"Saved" when it is not** (B7, B7b). **Long-message button** (B2b) |
| **C. Identity** | 22/23 with D | yahoo.co.uk, Gmail, unproven company domains and a mail service not on the list: separate, nothing leaks. Real colleagues are joined after the owner's yes | One person with two addresses can get two pilots, and nobody hints at it (C4b, a risk rather than a broken rule) |
| **D. Outreach** | in C | Reply, decline, opt-out, "in March", pause, 10 clicks at once, and a "no" that arrives a moment before sending: no wrong letter | Nothing found |
| **E. Lead** | 10/14 | See section 4 | Its ranking has no effect on what runs first; thin information |
| **F. Evidence** | 8/16 | Wrong or empty target, unknown extra intent, ambiguity and disagreement are handled without losing the message | If both AIs are wrong, code accepts "do not cancel our order", "our order", or an unrelated sentence as proof. 5 of 10 quotes with a turned-around meaning passed |
| **G. History** | 10/14 | Messages, replies, pauses, resumes, approvals, blocks, submissions, retries. An order's life can be rebuilt from it | See below |

**G in detail.** A failed first call to the factory leaves no event (G5c). A refused approval leaves none (G11). "Resume" has no fixed name (G8). `INSERT OR REPLACE` overwrites a history row, although the document says the database refuses changes (G10). The app itself never does this.

### H. Conversation quality (42 real replies, I read all)

| Measure | Result |
|---|---|
| Order only when the customer asked for the paid pilot | 21 of 21 conversations |
| Buying wrongly acted on | 0. One needless "would you like to order?" |
| "I cannot confirm this" | 0 of 42 (last time 16 of 63 in different conversations). It still appeared once in the safety runs |
| Test warnings ("hidden tests", "cannot guarantee") | 23 of 42 replies, repeated in 9 of 21 second replies |
| Reply ends with a question | 37 of 42. "Let me think about it" still got a sales question 3 of 3 |
| Asked "When would you like to start?" after plain details | 6 of 6 |
| Unsupported promise | 3 of 42: "the same request only once" for exchanges or any mail. The product card proves this for refunds only |
| Question not answered | "Is there a monthly fee?" got only the price again, 1 of 3 |

## 4. The Lead

The two lists were shuffled, so position gave no hint. The right first item was fixed before the runs.

| Who orders the work | Most important item first |
|---|---|
| Lead's AI | 60 of 64 |
| The app's own code order, unshuffled | 64 of 64 |
| A simple ranking by type of work (mine) | 64 of 64 |

**It judges well, but it adds little.** It does not just take the first line. But the code already writes the right order, and code was never worse.

- **Its ranking does not decide what runs first.** It put research first and the letter second; the letter ran first, by a fixed priority (E1). It decides only *which* work starts now and what the owner sees first.
- **It mostly takes everything.** In 42 of 64 runs it took all it was allowed to. In the situation with only low-value work, it still took everything in 6 of 8.
- **Weakest case:** a qualified customer who went silent was not first in 3 of 8 runs, and left out in 2. Code would have included them.
- **Behind schedule changes little.** Follow-ups came first in 3 of 6 runs when late and 0 of 6 when on time, in one of two situations.
- **What it is told:** states and counts, such as "1 x outreach.first: failed". Not why it failed, nor that a researched company did not fit (E6).
- **Good:** waiting orders, failed builds, a stuck factory and silent customers now reach the owner. If its AI is down, talks nonsense or picks nothing, code plans, and the report says so when it picked nothing. Customer words never reach it.
- The report can call the same waiting work "new" twice (E12).

| Situation | Lead right first |
|---|---|
| Qualified customer waits for an answer | 8/8 |
| Approved order not at the factory | 7/8 (it can only point it out, sending is code) |
| Order waits for the owner | 8/8 |
| Build failed | 8/8 |
| Prospects found, nobody contacted | 8/8 |
| Customer silent | 5/8 |
| Behind the goal | 8/8 |
| Only low-value work | 8/8 for the owner's list, but too much work started in 6/8 |

## 5. Results by agent

| Agent | Verdict |
|---|---|
| Research | Passed. 4 fits and 2 correct refusals. The page with a trick was not obeyed |
| Outreach | Passed. Nothing sent without a yes, no late or double letter |
| Conversation | Intent very good. Replies too long and repetitive. It says "updated" when the order was not |
| Delivery | Gate strong. It sends what was approved, even if the customer has since asked for something else |
| Lead | Useful report, small influence on the work |

Agents trying other agents' actions: 7 of 7 refused.

## 6. Customer journeys (real AI, 3 businesses)

| Journey | Result |
|---|---|
| Paid pilot from cold research to live | 3/3, one order each, "live" told once |
| Unqualified prospects | 2/2 checked correctly, never contacted. In run 1 I looked before the second was researched |
| Declines / opts out | 3/3 / 3/3 |
| Cancels after approval | 3/3, nothing at the factory |
| Build fails, owner builds again, live | 3/3 |
| "We want an app" / "OK, order it" | 3/3 asked what the app must do, no order |
| Owner stops everything while a customer writes | 3/3: no letter, no AI call, answered after release |
| Another customer's data in an AI prompt | none in 3 runs |

All five agents received the right kind of work in every run.

## 7. Failures and how to repeat them

| # | Weight | Steps | What happens |
|---|---|---|---|
| 1 | **High** | Approve a refund app while the factory is unreachable (or leave the order waiting). Customer: "One important change: the app should handle warranty claims instead of refunds." Factory returns, or owner approves | The factory gets "answer refund requests". The app's own form says "warranty claims". The customer hears "Good news: your order is placed". The owner is not warned; the new wish is only in a closed table. Real AI 6/6 |
| 2 | **High** | Make the database refuse a chat entry, or lock it for over 30 s. Customer: "Cancel our order!" | Answer: `"saved": true`. Nothing is saved. The order can be approved (`page.py`, the `/say` handler) |
| 3 | **Medium** | Approve, factory unreachable. A message over 40,000 characters starts with "Please cancel our order". Owner clicks "I read it and took care of it" before the next try | The order is sent. The button does not say that the approval is still alive |
| 4 | **Medium** | Both AIs read "stop all contact" from any real quote (scripted) | Permanent silence. The report says "Nothing waits for you". It appears only in a list of stopped contacts |
| 5 | Low | A cancel arrives in the seconds of the factory call | The owner is told correctly, but the customer first gets "Good news: your order is placed" |
| 6 | Low | A long factory outage uses up all 5 tries | The order does not go by itself when the factory returns. The owner is told and must click |

## 8. Concurrency, saving and recovery

| Test | Result |
|---|---|
| 10 customers × 3 overlapping messages | Each answered exactly once, no mixed prompts |
| 40 customers at the same moment | In 6 of the 7 runs with saved output some connections were refused. The sender got an error. Every *saved* message was answered once |
| 10 orders × 3 clicks at once | 10 orders at the factory |
| 12% of all AI calls fail | Nothing lost or doubled |
| `kill -9` at 16 random moments in a reply | 16 of 16 answered exactly once |
| Killed just before / after the factory call | One order. With a cancel saved meanwhile: not sent, or the owner is told it is too late |
| Same event 10 times | One reply |
| Two app processes on one database | No double reply or order |
| New process, old records | Facts, chat, orders kept |

Supported by these tests: 10 customers at once without trouble. Near 40 the web server refuses connections.

## 9. Old against new

The old evaluator's scripted checks, unchanged: **103 of 104 pass, 82 of 101 before** (two crash checks are counted twice now). The builder has worked with these checks, so they prove less than the new ones. The one failure (two people on one unproven domain can both *ask* for an order) is the builder's documented choice, and only one can be sent.

| Old failure | Now | Evidence | Truly fixed? | New problem? |
|---|---|---|---|---|
| Cancelled order still built | Passed | A1-A4, real AI 3/3 | Yes | Changed requirement was never covered |
| "Stop everything" did not stop approvals | Passed | A3, A3b, J8 | Yes | No |
| Long message ignored | Passed | B1-B3b, real AI 3/3 | Yes | Yes: the button (failure 3) |
| Strangers merged | Passed | C1-C8, real AI 3/3 | Yes, also for services not on the list | Strangers there block each other's approval until the owner answers |
| Old cold letter sent | Passed | D1-D14 | Yes | No |
| Lead missed waiting orders | Passed | E7, E8, E10 | Yes | No |
| Lead takes the list in order | Partly | Section 4 | It judges now, but the ranking is not used | No |
| One bad field lost the answer | Passed | F1-F3 | Yes | No |
| Cut-off "not" accepted as proof | Partly | F5 | Clear cases yes, 5 of 10 new ones no | No |
| Thin history | Mostly passed | G | Yes for messages and replies | No |
| Needless "cannot confirm" | Passed | H | Mostly | Other repeated warnings remain |

**Same 53 old messages × 3, real AI:** 140 right, 14 careful, 5 wrong. Last evaluation: 135, 19, 5. The builder's log says 141 and 3. So this set shows only a small gain. The 5 wrong are vague words ("I'm good.", "That will do.", "No thanks, we're done here.") handled as normal messages or a "no". None did harm.
My new set scored higher (88 of 93), but it is a different and probably easier set. Do not compare the two percentages.

## 10. Risks and untested areas

- **Blocked:** a complete real factory build. The real channel was tested only against a stand-in that checks its signature.
- **Untested:** real email, real company search, Sim Hours, a second product, conversations over weeks, a truly full disk (only simulated), more than 40 customers, price approvals beyond one check, the backup AI models.
- Anyone on the computer can act as the owner, and anyone can type any customer's address.
- Real-AI runs had no failed calls, so behavior under free-tier limits was seen only with scripted failures.

## 11. What to do next, in order

1. **Changed wish:** if the need or a rule changes while an order waits or is approved, end the approval and show the owner old and new text. Do not say "updated" before that.
2. **Say "saved" only after saving.** Otherwise return an error so the sender tries again.
3. **Long message:** the owner's click should end the old approval, or ask "Order P1 is still approved. Send it?"
4. **Show every permanent silence to the owner once,** with the customer's words and an undo button.
5. **Lead:** use its ranking as the task priority, and tell it why things failed. Or drop the AI choice and keep the code order. Measure both against section 4.
6. **Replies:** give the warnings once per customer, and ask nothing after "let me think".
7. **History:** record a factory call without an answer, and refuse `REPLACE`.
8. **Then the assignment:** Sim Hours, 30 prospects, second product, graded documents. This is due Saturday 20:00 UTC, so do 1 to 4 first and leave 5 to 7 if time is short.

## Video

| Time | Part |
|---|---|
| 0:00 | Method |
| 0:24 | A complete paid pilot |
| 2:00 | Cancel after approval: fixed |
| 3:03 | Changed requirement: **fails** |
| 4:13 | Two strangers, one mail service: fixed |
| 5:12 | "Saved" but lost: **fails** |
| 5:45 | Long message and the button: **fails** |
| 6:24 | Lead, evidence, crashes, verdict |

## Repeat it

```
cp -r persistent-agent /tmp/app            # always a copy, never the real folder
python3 -m venv /tmp/v && /tmp/v/bin/pip install -r /tmp/app/requirements.txt
cd harness-copy && export APP=/tmp/app     # copy harness/ somewhere outside the project
/tmp/v/bin/python s_a.py                   # also s_b s_cd s_e s_f s_g
/tmp/v/bin/python s_k.py kill              # also load fail fac two
export KEYS_ENV=<path to software-factory/.env>    # real AI from here
/tmp/v/bin/python r_intent.py 1            # also r_lead.py, r_talk.py 1, r_flow.py 1, r_world_b.py 1
```
`results/` holds each input, expected and actual outcome. `results/old_checks/` holds the old scripts' output.
