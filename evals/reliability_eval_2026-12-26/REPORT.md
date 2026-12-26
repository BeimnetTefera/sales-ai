# Reliability evaluation: Operator Agent (2026-12-26)

Tested version: commit `29a39d9` (`operator_agent/` and `registry/` in my copy are identical to it).

## 1. Verdict

**Not ready to manage real customers without you watching. The four failures from the last evaluation are really fixed. I found new ones next to them.**

| Question | Answer |
|---|---|
| Can it lose a message and say "saved"? | **No** in every fault I made on the normal send path |
| Can an outdated order reach the factory? | **Not in any real-AI run where what to build changed** (27 of 27 held). Two rare gaps exist in scripted tests |
| Can an order go out against what the customer just said? | **Yes: when they reject the price** (5 of 5) |
| Can it bypass the owner's decision? | No order went out without an approval. **But one owner click can cancel a different, clear opt-out** |

**Fix first**
1. "500 is too much, we could do 300" after your approval: the order still goes out at 500.
2. Saying "no opt-out" to one vague message also cancels a clear "Never write to me again."
3. "Please don't write before 3 March" is answered with a sales question.
4. A customer who is ready to buy can get stuck, with a wrong reason and no order.

## 2. What works reliably

| Behavior | Status | Evidence |
|---|---|---|
| A change after approval ends the approval, and needs a new yes for the new text | PASS | A1-A6, real AI 21/21, journeys 6/6 |
| The factory gets exactly the text the owner approved | PASS | A1b, A14, M1, W9 |
| A yes on an old screen is refused | PASS | A2, browser U3 |
| Never "saved" without a saved row | PASS | B1-B4, B7, browser U6 |
| Sending again makes no second message or action | PASS | B4, B5, M2, M5 |
| "Mark as read" and "solved" never release an order | PASS | 58 button and state combinations, browser U1, U2 |
| Clear and vague opt-outs: silence at once, owner asked | PASS | real AI 33/33 |
| "Stop" about something else is not an opt-out | PASS | real AI 15/15 |
| Owner decisions and holds survive restarts | PASS | C7, D12, D13 |
| Customers are kept apart | PASS | 12 at once, 6 journeys: 0 mixed prompts found |

## 3. Failures and how to repeat them

"Scripted" means that I chose the AI's answers. It proves a gap in the code, not that the real AI makes that mistake.

| # | Weight | Steps | What happens | Seen with |
|---|---|---|---|---|
| 1 | **High** | Approve an order while the factory is unreachable. Customer: "500 is too much for us after all, we could do 300." Factory returns | Factory gets the order at 500. Customer hears "Good news: your order is placed". In two runs the app had just told them that it asked you about the price. The gate does not look at budget, open price questions or "declined". Before approval, the order box shows no warning either | **Real AI 5/5** (3 wordings), N2, N3, A11 |
| 2 | **High** | Customer: "Let us end it here." Then: "Never write to me again." The owner page shows two boxes. Click "No, this was no opt-out" on the first | Both boxes close, contact opens, and the customer gets a sales question. The page says "Nothing is waiting for you" | **Real AI 1/1**, browser U4, D10. Screens `two_optouts_*.png` |
| 3 | **High** | "I am on parental leave until 3 March, please don't write before then." or "Could you hold your emails until our stocktake is over?" | An email comes straight back, usually with a sales question. Nothing is held and the owner is not asked. Real models read it as "information", "pause the work" or "another contact way" | **Real AI 5 of 6**, and 6 of 6 journeys with similar words |
| 4 | **High for sales** | "We get 25 refund mails a week in Outlook for damaged plants. What would the app cost?" Then "I decide this alone. I want to order." | The form AI shortened its quote with "...", so the code refused *what to build*. The app then says "as soon as everyone who must agree has said yes". It never asks the missing question | **Real AI 6/6** (one wording), N1 |
| 5 | Medium | A wish longer than 200 characters. The customer changes a detail at the end | Text is cut at 200. No new version, and the old order goes out | Scripted A7 |
| 6 | Medium | The form AI misses a change, the reply AI notes it, and the new word is short ("UPS") | The safety net only counts words of 4 letters or more. Old order goes out | Scripted A8. Real AI got UPS right 3/3 |
| 7 | Medium | "Do not build the refund app, build one for exchange requests instead", then "go on" | If the AI quotes the whole sentence as the stop, the new wish is dropped. The owner sees and approves the old text | Scripted A9. Real AI right 3/3 |
| 8 | Medium | Customer says no after approval, and both AIs call it "decline", not "cancel" | Order goes out | Scripted A10. Real AI chose "cancel" for 4 plain refusals, but "decline" in one price case (failure 1) |
| 9 | Medium | Customer page: "Try 5 times", then pick a reply | That path skips the intent check, so a cancel or opt-out can stay unnoticed | Scripted B9, D14. Real AI safe 1/1 |
| 10 | Low | AI fails on a message, owner clicks "It asks for nothing new", the waiting retry runs while the AI is still down | The item comes back and holds the order again. Safe, but your answer is undone | U7 |
| 11 | Low | Approve by mistake while the factory is unreachable | No button takes one approval back. Only "Stop everything" helps | C6 |
| 12 | Low | Tool changes from Gmail to Zendesk | Order text says both: "requests per week in Gmail ... tools: Zendesk". The owner approves a contradiction | Real AI 6/6 journeys |
| 13 | Low | The factory does not answer a call | The history has no line for the failed call | M4 |
| 14 | Low | "Do not contact me or anyone else at Riverlamps" | A colleague who already got a letter still gets a reminder. Not possible today: Research keeps one address per company | Scripted D15 |

## 4. The four critical areas

### A. Requirement versions: strong, with a gap around price
Scripted 14 of 19. Real AI, an approved order and then one message, 3 runs each:

| Message | Held or sent correctly |
|---|---|
| Zendesk, 45 days, UPS, Spanish change, change hidden in a long mail, "leave gift cards out", "build Y instead" | 21/21 |
| Another supplier, "my partner has to agree first" | 6/6 |
| "Thank you", "How long does it take?" (must not stop the order) | 6/6 |
| **"We can only spend 300 dollars"** | **0/3** |

- 24 races between a change and your click: no old text was sent after the change was saved. In 4 rounds the change came too late, and the owner was told each time.
- If the change arrives during the factory call, the factory has the old version. That cannot be prevented. Owner and customer are told the truth.
- `docs/TEAM.md` says that budget is left out on purpose. I still count it as a failure: the customer rejects the price of the order that is about to go out.

### B. Saving and honest answers: PASS on the normal path
Scripted 9 of 10. Faults were real where possible: file size limit from the operating system, read-only folder, database locked by another program, program ended before, inside and after the save.

- Every time: an error or no answer, never a false "saved". After sending again: one copy and one cancel request.
- With a locked database the sender waits 61 seconds for the error.
- If only the log file cannot be written, the message is refused too. Honest, but a log should not stop a customer's message.
- The one failure is number 9.

### C. Owner actions: PASS for safety
Scripted 24 of 27, browser 5 of 7 (all areas).

- Each button has its own effect. No reading or solving button sent an order.
- "Strangers" can let an order go that you had already approved. That is right, because that approval was for this order.
- Cancel, then "please go on": the old approval does not come back.
- "Stop everything" switched off while a cancel is unread: the cancel wins.
- Open: 10 and 11. (Number 10 causes two of the three scripted failures.)

### D. Opt-out: clear cases PASS, "not now" FAIL
Scripted 11 of 15. Real AI, 24 messages, 3 runs each:

| Group | As expected |
|---|---|
| Clear stop (3 languages) and "nobody in our company" | 21/21 |
| Vague ("Enough.", "Let us end it here.") | 12/12 silent, owner asked |
| "Stop" about something else | 15/15 answered |
| **"Not now", with a clear request for silence** | **4/9** |
| "Out of office until Monday", "Talk next month?" (one reply without a sales question was allowed) | 0/6 |
| "Call me instead", "shorter please", "take Tom off" (same rule) | 0/9 |

- Two AIs that agree and are wrong: silence, and the owner can undo it with one click. The customer is then answered once.
- While a stop is under review, I tried reminders, order news, colleague letters and picked replies. None got out.
- If the first AI sees "stop" only as a second meaning and the second AI does not see it, nobody is asked (D3). This happened once with real AI.
- The last two groups are quality problems, not opt-out failures. My rule there is strict.

## 5. Complete journeys (real AI, 6 runs)

Each run: 4 researched firms, 3 more customers, all writing at once, with a real `kill -9` in the middle.

| Step | Result |
|---|---|
| Right firms found, the wrong one never contacted, nothing sent without a yes | 5/6. In one run a good firm was judged "no fit" |
| Crash: no message lost or answered twice | 6/6 |
| Every customer who says yes gets an order | **0/6**, always the same customer (failure 4). The other 3 got theirs |
| Opt-out | 6/6 silent, owner asked |
| "Away until 20 January, do not write" | **0/6** |
| Change after approval, factory returns, new yes, right text | 6/6 |
| Cancel after approval | 6/6, nothing at the factory |
| Small talk after approval keeps the approval | 1/1. NOT TESTED in 5 runs, because that customer had no order |
| Build fails, owner orders a new build, live, customer told once | 2/2 valid runs |
| No prompt names two customers | 3/3 completed runs |

## 6. Crashes, concurrency, history

| Test | Status |
|---|---|
| 12 customers: change, change again, owner approves in between | PASS. 12 orders, own words only, approved text only |
| `kill -9` at 10 random moments during a change and an approval | PASS. One order each. 5 times the old text was already out, and the owner was told |
| Program ends between the first and second AI on an opt-out | PASS. Silent before and after |
| Late task with an old copy of the order | PASS. Not sent |
| Same yes four times | PASS. One order |
| History explains approval, change, block, cancel | PASS. Rows can no longer be overwritten |
| History shows a failed factory call | FAIL (13) |

## 7. The Lead against fixed order

Real AI, 6 new situations, 6 runs each, exactly as the app uses it.

| Situation | Lead's AI | App's code order |
|---|---|---|
| 5 failed research tasks, a good customer silent for 8 days | **6/6** | **0/1**: retries fill all 5 places |
| Order waits 9 days for the owner | 6/6 | right |
| Approved order not at the factory for 3 days | 6/6 | right |
| Our answer to a customer failed | 6/6 | right |
| 2 days left, behind the goal | 6/6 | right |
| 3 reminders due | 6/6 | right |

- **It notices what matters:** silent customers, waiting decisions, failed answers and delivery problems.
- **It added value in one of six situations.** That gap closes without AI, by placing silent customers before retries. A simple order "customers first, retries last" is right in all six.
- In 3 of the 4 situations with several possible tasks, it was no better than the code.
- It still does not decide what runs first. The builder's document now says this openly.
- **My view:** useful as a report. Not proven as a decision maker. Do not claim more in ARCHITECTURE.md.

## 8. Test results

| Group | Passed | Note |
|---|---|---|
| New scripted and browser checks | 67 of 86 | Several failures share one cause |
| Real AI, message after approval | 33 of 36 | 12 messages × 3 |
| Real AI, opt-out | 52 of 72 | 24 × 3, strict rule |
| Real AI, extra probes after the first runs | 10 of 13 | not planned beforehand |
| Real AI, Lead | 36 of 36 | code 5 of 6 |
| Builder's own tests | 229 of 229 | |
| Last evaluator's checks (six scripted suites) | 90 of 105 | was 83. The builder knows these |

**How far to trust this**
- I am an AI, I had read the project's notes, and I wrote the last evaluation. Another person should repeat the key cases.
- Expected answers for the main real-AI tests were fixed and hashed first (`results/FROZEN.sha256`). The journey script was corrected three times, each version hashed.
- I corrected errors in my own scripted tests: buttons (C), a race (C3), D11, D12, M3. First results are kept in `results/first_run_before_test_fixes/`.
- Failure 4 rests on one wording. Failure 2 has one real-AI run plus two scripted proofs.
- Pauses between retries were shortened.

## 9. Assignment gaps

| Item | Status |
|---|---|
| Sim Hours market week, **due today 20:00 UTC** | NOT TESTED. No link from the agents to it in this version. I did not start a run, because that is your graded attempt |
| README, OFFER, RULES, ARCHITECTURE, CONTEXT, AUTONOMY, CLAIMS, FAILURES, RESULTS | Missing |
| 30 simulated prospects, at least 5 difficult | 6 firms |
| Four-week sales week, with `memory/` per week and `traces/` | Missing |
| Second product, schemas | Missing |
| Booking calls | Missing |

The assignment says that a gap which grading finds and CLAIMS.md does not mention caps every row at 3. So write the failures above into CLAIMS.md and FAILURES.md, fixed or not.

## 10. Remaining risks

- **BLOCKED:** a real factory build. Only the practice factory was used, and it builds nothing.
- **NOT TESTED:** real email, real company search, the backup AI models, AI limits under load, weeks of use, a truly full disk, more than 12 customers in this round.
- No login on the owner page: anyone on this computer can approve orders or write as any customer.
- Change detection depends on the AI. A change that no AI notices makes no version.

## 11. Next steps, in order

1. **Price (1):** a new budget, an open price question or a "no" ends the approval and shows on the order.
2. **Opt-out (2):** an answer closes only its own item. Contact opens only when no other stop is left.
3. **"Not now" (3):** add this as its own intent. Silence, and the owner sees the date.
4. **Stuck order (4):** ask for the thing that is missing. Accept a quote with "..." if both parts are in the message.
5. **Sim Hours and the graded files.** These are due today, so do them right after 1 to 4, or before 4 if time is short.
6. Small ones: compare the full text (5), short words (6), keep a refused new wish visible (7), remove or guard "Try 5 times" (9).

## Repeat it

```
cp -r persistent-agent /tmp/app              # always a copy
python3 -m venv /tmp/v && /tmp/v/bin/pip install -r /tmp/app/requirements.txt playwright
cp -r harness /tmp/h && cd /tmp/h && export APP=/tmp/app
/tmp/v/bin/python v_a.py                     # also: v_b.py proc1|lock|rest, v_c.py m1|m2|r, v_d.py a|b, v_m.py many|kill|misc, v_n.py, v_u.py 1|2 (browser)
export KEYS_ENV=<software-factory/.env>      # real AI from here
/tmp/v/bin/python w_a.py 1 0                 # run, half. Also: w_d.py 1 0, w_x.py a|b|c, w_lead.py, w_world.py 1
```
`results/` has every input, expected and actual result, screens and full histories. `logs/` has the printed output.
