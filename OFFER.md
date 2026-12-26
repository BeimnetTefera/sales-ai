# Offer

Drawn from `registry/products/delivery-harness.yaml` (version 3). If the two disagree, the product card wins: the Conversation agent reads only the card. Evidence files are in the Week 2 repository, https://github.com/BeimnetTefera/software-factory.

## Custom app pilot (product id `delivery-harness`)
**What it delivers.** We build one small app that handles customer requests (for example refunds) by the customer's own rules. We learn the rules by asking their people. We test the app before it goes live.

**For whom.** Small businesses that answer many similar customer requests by hand.

**Price.** The card says **5,000 USD per pilot (one app)**, owner date 2026-12-26, changed from 500 USD on 2026-12-22. Its comment names the market's owner change as **4,500 USD**: the two numbers disagree, see `CLAIMS.md` gap 1. No discount without the owner (`registry/owner/approvals.yaml` is empty).

**Delivered through** the Week 2 harness's Factory contract v1 front door (`registry/factory.yaml`).

| We can say | Evidence (Week 2 repository) |
|---|---|
| We learn your rules by asking your people. For each rule they answer, we save their exact words, so you can check where the rule came from. | `conversations/larkspur-pantry-897da3/mold.json` |
| We only release an app that passes our hidden tests. If it does not pass, we tell you. | `harness/build_graph.py`, `CLAIMS.md` gap 14 |
| If one of your customers sends the same refund request twice, the app refunds them only once. | `CLAIMS.md` claim 10, `harness/traffic.py` |
| If asked "will it work?": we cannot guarantee it. In our own tests the build passed 4 of 7 times for one test client and 0 of 12 for another. | `CLAIMS.md` gap 14, `sim/rebuild_results.jsonl` |

## What it does not do
- It does not always build: 4 of 7 and 0 of 12 in our tests.
- It does not run without a person checking it.
- We have only built refund and support style apps.
- No on-prem or air-gapped deployment, FedRAMP, HIPAA BAA, dedicated HSM, 99.99% SLA or SOC 2 Type II. If asked, we say we cannot offer it and the owner decides.

## Second product
Not registered yet (`CLAIMS.md` gap 3).
