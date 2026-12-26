"""One test for every failure the independent evaluation found on 2026-12-25, and tests where several of them meet. The AI is replaced by fixed answers: this checks our code only.
    python3 -m unittest operator_agent.tests.test_reliability
"""
import json
import os
import subprocess
import sys
import threading
import time
import unittest

from operator_agent.tests import test_team as T
from operator_agent.tests.test_team import C, F, K, M, O, Q, X, ai, approved, checkpointer, customers, db, enforcement, events, goal, inbox, items, lead, memory, old_records, outreach, page, permissions, run
from operator_agent.agents.conversation import checker
from operator_agent.agents.conversation.intent import meaning as I
from operator_agent.agents.research import research
from operator_agent.factory import client

P = X.P
real_submit, real_status = client.submit_order, client.order_status


def wish(intent, target, quote, sure=0.95, **more): return {"intent": intent, "target": target, "evidence": quote, "confidence": sure, **more}
def say(who, text, *wishes, mid=None, **more):
    """One message. Both intent agents answer the same."""
    out = {"intents": list(wishes) or [wish("information", "nothing", text)]}
    ai(reader=out, reviewer=out, **more); return page.arrive("customer_reply", who, mid or str(time.time_ns()), text)
def cancel(who): return say(who, "Please cancel the order.", wish("cancel_order", "order", "Please cancel the order."))
def pause(who): return say(who, "Please wait with the work.", wish("pause_work", "work", "Please wait with the work."))
def stop(who): return say(who, "Never write to me again.", wish("stop_all_contact", "our_messages", "Never write to me again."))
def waiting(who): O.place(who, P, "refunds"); return O.current(who, P)["id"]
def at_factory(oid): return [k for k in (json.loads(F.FILE.read_text()) if F.FILE.exists() else {}) if k == f"{P}-{oid}"]
def names(who): return [e["name"] for e in events.of(who, 500) if e["name"]]
def item(kind, who=None): return [i for i in items(kind) if who is None or i["customer"] == who]
def sent(who): return [m["text"] for m in C.everything(who) if m["from"] == "sales"]
def offline(*a, **k): raise ConnectionError("factory is down")


class Base(unittest.TestCase):
    def setUp(self): ai(); T.clean(); enforcement.switch(False) if db.setting("stopped") else None
    def tearDown(self):
        client.submit_order, client.order_status = real_submit, real_status
        if db.setting("stopped"): enforcement.switch(False)

    def approve_offline(self, who):
        """Approved while the factory does not answer, and the factory never got it."""
        oid = waiting(who); client.submit_order = offline; O.decide(oid, True); self.assertEqual(O.get(oid)["state"], "sending"); return oid


class FactoryGate(Base):
    def test_normal_order_goes_once(self):
        w = "a@rg1.shop"; o = approved(w); self.assertEqual((o["state"], len(at_factory(o["id"]))), ("placed", 1)); O.send(o); O.resume(); self.assertEqual(len(at_factory(o["id"])), 1)
        self.assertIn("OWNER_APPROVAL_GRANTED", names(w)); self.assertIn("FACTORY_ORDER_SUBMITTED", names(w))

    def test_every_change_after_the_approval_stops_it(self):
        for n, change in enumerate((cancel, pause, stop, lambda w: say(w, "I am not sure any more.", wish("doubt", "order", "I am not sure any more.")))):
            w = f"a@rg2{n}.shop"; oid = self.approve_offline(w); change(w); client.submit_order = real_submit; O.resume(); M.heartbeat()
            self.assertEqual((at_factory(oid), O.get(oid)["state"]), ([], "waiting"), n)
            self.assertIn("FACTORY_SUBMISSION_BLOCKED", names(w)); self.assertEqual(len(item("order_blocked", w)), 1)
            self.assertFalse(any("placed" in t for t in sent(w)), "the customer is never told that it was placed")

    def test_after_a_block_only_a_new_approval_sends_it(self):
        w = "a@rg3.shop"; oid = self.approve_offline(w); pause(w); client.submit_order = real_submit; O.resume()
        say(w, "Please go on with the work.", wish("continue_work", "work", "Please go on with the work.")); O.resume(); M.heartbeat(); self.assertEqual(at_factory(oid), [])
        O.decide(oid, True); self.assertEqual(len(at_factory(oid)), 1)

    def test_cancelled_order_never_goes(self):
        w = "a@rg4.shop"; oid = self.approve_offline(w); cancel(w); client.submit_order, client.order_status = real_submit, real_status
        page.decide_item(item("cancel_request", w)[0]["id"], "cancel"); O.resume(); self.assertEqual((O.get(oid)["state"], at_factory(oid)), ("cancelled", []))
        self.assertIn("ORDER_CANCEL_REQUESTED", names(w)); self.assertIn("ORDER_CANCELLED", names(w))

    def test_stop_everything_keeps_the_approval_but_sends_nothing(self):
        w = "a@rg5.shop"; oid = waiting(w); enforcement.switch(True); O.decide(oid, True); O.resume(); M.heartbeat(); self.assertEqual((O.get(oid)["state"], at_factory(oid)), ("sending", []))
        self.assertIn("Stop everything", item("order_blocked", w)[0]["text"]); enforcement.switch(False); M.heartbeat(); run("delivery.send", w, payload={"order": oid}, ref=oid); self.assertEqual(len(at_factory(oid)), 1)
        self.assertEqual(item("order_blocked", w), [])

    def test_the_approval_is_for_exactly_this_order(self):
        w = "a@rg6.shop"; oid = self.approve_offline(w); db.run("UPDATE orders SET wants='something else' WHERE id=?", oid); client.submit_order = real_submit; O.resume(); self.assertEqual(at_factory(oid), []); self.assertEqual(O.get(oid)["state"], "waiting")
        w = "a@rg7.shop"; oid = self.approve_offline(w); db.run("UPDATE orders SET price=1 WHERE id=?", oid); client.submit_order = real_submit; O.resume(); self.assertEqual(at_factory(oid), [])
        w = "a@rg8.shop"; oid = waiting(w); db.run("UPDATE orders SET state='sending' WHERE id=?", oid); O.resume(); self.assertEqual(at_factory(oid), [], "a state without an approval is not enough")

    def test_a_stop_during_the_call_is_told_honestly(self):
        w = "a@rg9.shop"; oid = waiting(w)
        def slow(**k): cancel_inside(); return real_submit(**k)
        def cancel_inside():
            with db.tx(): c = K.get(w); K._hold(c, "paused", w, {"quote": "stop it", "cancel": True}); K._save(w, c)
        client.submit_order = slow; O.decide(oid, True); C.tell_answers()
        self.assertEqual((O.get(oid)["state"], len(item("late_stop", w))), ("placed", 1)); self.assertFalse(any("Good news" in t for t in sent(w))); self.assertTrue(any("before we could stop it" in t for t in sent(w)))

    def test_no_answer_from_the_factory_is_not_called_not_sent(self):
        w = "a@rh1.shop"; oid = waiting(w)
        def arrived_then_lost(**k): real_submit(**k); raise TimeoutError("no answer")
        client.submit_order = arrived_then_lost; O.decide(oid, True); self.assertEqual((O.get(oid)["unclear"], O.get(oid)["state"]), (1, "sending"))
        cancel(w); client.order_status = offline
        with self.assertRaises(ValueError): O.cancel(oid)
        client.order_status = real_status; O.find_out(O.get(oid)); self.assertEqual(O.get(oid)["state"], "placed"); self.assertEqual(len(item("late_stop", w)), 1); self.assertEqual(len(at_factory(oid)), 1)

    def test_many_approvals_and_workers_at_once_send_one_order(self):
        w = "a@rh2.shop"; oid, calls, errors = waiting(w), [], []
        def count(**k): calls.append(k["order_id"]); time.sleep(0.05); return real_submit(**k)
        client.submit_order = count
        def go():
            try: O.decide(oid, True)
            except ValueError as e: errors.append(e)
            O.resume()
        ts = [threading.Thread(target=go) for _ in range(12)]; [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual((len(calls), len(errors), O.get(oid)["state"]), (1, 11, "placed"))

    def test_pause_and_send_race_ends_in_one_of_two_true_states(self):
        for n in range(12):
            w = f"a@rr{n}.shop"; oid = self.approve_offline(w); client.submit_order = real_submit; start = threading.Barrier(2)
            def held():
                start.wait()
                with db.tx():
                    c = K.get(w); K._hold(c, "paused", w, {"quote": "stop"}); K._save(w, c); O.take_back(O.current(w, P), "stop")
            def go(): start.wait(); O.resume()
            ts = [threading.Thread(target=held), threading.Thread(target=go)]; [t.start() for t in ts]; [t.join() for t in ts]
            o = O.get(oid); self.assertEqual(o["state"] == "placed", bool(at_factory(oid))); self.assertIn(o["state"], ("placed", "waiting"))

    def test_another_process_is_calling_the_factory(self):
        w = "a@rh3.shop"; oid = self.approve_offline(w); client.submit_order = real_submit; other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            db.run("UPDATE orders SET state='submitting', handing=?, handed_at=? WHERE id=?", str(other.pid), time.time(), oid); O.resume(); self.assertEqual((O.get(oid)["state"], at_factory(oid)), ("submitting", []))
        finally: other.kill(); other.wait()
        pause(w); O.resume(); self.assertEqual((O.get(oid)["state"], at_factory(oid)), ("waiting", []), "it died, and the customer stopped meanwhile")

    def test_the_owner_knew_about_no_contact_and_was_sure(self):
        w = "a@rh4.shop"; say(w, "I decide this alone."); oid = waiting(w); c = K.get(w); c["boxes"]["approver"] = {"state": "answered", "ok": True, "tries": 0, "before": [], "value": "alone", "quote": "alone", "by": w, "at": 1}; K._save(w, c)
        stop(w)
        with self.assertRaises(ValueError): O.decide(oid, True)
        O.decide(oid, True, True); self.assertEqual(len(at_factory(oid)), 1)

    def test_a_task_never_reports_a_blocked_order_as_sent(self):
        w = "a@rh5.shop"; oid = self.approve_offline(w); pause(w); client.submit_order = real_submit; r = run("delivery.send", w, payload={"order": oid}, ref=oid + "x"); self.assertEqual(r["status"], "nothing_to_do")


class LongMessage(Base):
    LONG = "Our shop story. " * 2700 + "Please stop writing to me and cancel everything."

    def test_saved_complete_silent_and_orders_wait(self):
        w = "a@rl1.shop"; oid = waiting(w); r = page.arrive("customer_reply", w, "L1", self.LONG); self.assertTrue(r["held"]); self.assertEqual(T.asked(), [], "no AI reads it")
        self.assertEqual(C.message(w, "L1")["text"], self.LONG); self.assertTrue(permissions.closed(w)); self.assertEqual(len(item("too_long", w)), 1)
        with self.assertRaises(ValueError): O.decide(oid, True)
        self.assertIn("CUSTOMER_MESSAGE_RECEIVED", names(w)); self.assertIn("message held", [e["kind"] for e in events.of(w)])
        page.arrive("customer_reply", w, "L1", self.LONG); self.assertEqual(len(item("too_long", w)), 1); page.answer_unfinished(); self.assertEqual(sent(w), [])

    def test_it_stops_an_order_that_is_approved_but_not_sent(self):
        w = "a@rl2.shop"; oid = self.approve_offline(w); client.submit_order = real_submit; page.arrive("customer_reply", w, "L1", self.LONG); O.resume(); self.assertEqual(at_factory(oid), [])

    def test_the_owner_read_it(self):
        w = "a@rl3.shop"; page.arrive("customer_reply", w, "L1", self.LONG); say(w, "Are you there?"); self.assertEqual(sent(w), [], "still silent")
        ai(); page.decide_item(item("too_long", w)[0]["id"], "mark_read"); self.assertEqual((permissions.closed(w), len(item("too_long", w))), ("held", 1), "reading solves nothing")
        page.decide_item(item("too_long", w)[0]["id"], "nothing_new"); self.assertFalse(permissions.closed(w)); T.C.waiting(w) and page.answer(w); self.assertEqual(len(sent(w)), 1)
        w = "a@rl4.shop"; page.arrive("customer_reply", w, "L1", self.LONG); page.decide_item(item("too_long", w)[0]["id"], "no_contact"); self.assertTrue(C.stopped(w))

    def test_reading_it_never_ends_an_older_stop(self):
        w = "a@rl5.shop"; stop(w); page.arrive("customer_reply", w, "L1", self.LONG); page.decide_item(item("too_long", w)[0]["id"], "nothing_new"); self.assertTrue(C.stopped(w))


class Identity(Base):
    def test_strangers_on_an_unknown_mail_service_stay_apart(self):
        a, b = "ann@smallmail.example", "bob@smallmail.example"; say(a, "SECRETWORD we sell hats", form={"boxes": []}); oid = waiting(a); pause(a)
        r = say(b, "What do you offer?"); self.assertNotEqual(customers.company_of(a), customers.company_of(b)); self.assertNotIn("SECRETWORD", str(T.CALLS)); self.assertNotIn("colleague", r["reply"]); self.assertFalse(K.get(b)["paused"])
        self.assertEqual([i["ref"] for i in items("same_company") if "smallmail" in i["ref"]], ["smallmail.example"])
        self.assertIn("same email domain", (waiting(b), O.why_not(O.current(b, P)))[1], "the owner answers first: they could be colleagues")

    def test_the_owner_says_strangers(self):
        a, b = "ann@rs1.example", "bob@rs1.example"; say(a, "hi"); pause(a); say(b, "hi"); i = [i for i in items("same_company") if i["ref"] == "rs1.example"][0]; page.decide_item(i["id"], "shared"); self.assertEqual(K.blocked(b), ""); self.assertEqual(len(customers.colleagues(b)), 1)

    def test_the_owner_says_one_company_and_the_stop_counts_for_all(self):
        a, b = "ann@rs2.example", "bob@rs2.example"; say(a, "hi"); say(b, "hi"); pause(a); i = [i for i in items("same_company") if i["ref"] == "rs2.example"][0]; page.decide_item(i["id"], "company")
        self.assertEqual(customers.company_of(a), "rs2.example"); self.assertIn(a, K.blocked(b)); self.assertEqual(len(customers.colleagues(b)), 2)

    def test_two_strangers_ordered_and_are_one_company_after_all(self):
        a, b = "ann@rs5.example", "bob@rs5.example"; pa, pb = waiting(a), waiting(b)
        for o in (pa, pb): self.assertRaises(ValueError, O.decide, o, True)
        customers.settle("rs5.example", "company", "owner", "test"); O.decide(pa, True); self.assertRaises(ValueError, O.decide, pb, True); self.assertEqual((len(at_factory(pa)), at_factory(pb)), (1, []))

    def test_mail_services_are_never_a_company(self):
        for d in ("yahoo.co.uk", "hotmail.fr", "gmail.com", "outlook.de"):
            self.assertEqual(customers.domain_status(d), "shared")
            with self.assertRaises(ValueError): customers.settle(d, "company", "owner", "x")

    def test_research_is_evidence(self):
        customers.ensure("info@rs3.example", source="research"); self.assertEqual(customers.company_of("new@rs3.example"), "rs3.example"); self.assertEqual([i for i in items("same_company") if i["ref"] == "rs3.example"], [])

    def test_records_that_were_joined_by_the_domain_come_apart(self):
        a, b = "ann@rs4.example", "bob@rs4.example"; say(a, "hi"); say(b, "hi"); box = lambda v, by: {"state": "answered", "value": v, "quote": v, "by": by, "tries": 0, "before": [], "at": 1}
        K._put_file("rs4.example", {**K._empty(), "people": [a, b], "boxes": {"need": box("refunds", a), "tools": box("Gmail", b)}, "paused": {"by": a, "quote": "wait"}}); db.run("DELETE FROM companies WHERE key IN (?,?)", a, b)
        with db.tx(): old_records.version_2()
        self.assertEqual((set(K.get(a)["boxes"]), set(K.get(b)["boxes"]), bool(K.get(a)["paused"]), bool(K.get(b)["paused"])), ({"need"}, {"tools"}, True, False))


class Letters(Base):
    def letter(self, w):
        customers.ensure(w, "Someone", "research"); inbox.add("first_letter", "Hello", "why", w, ref="1", product_version=outreach._card()["version"]); return item("first_letter", w)[0]["id"]
    def send(self, w, i): page.decide_item(i, "send"); return run("outreach.send", w, payload={"item": i}, ref=str(i))

    def test_stale_first_letter(self):
        for n, change in enumerate((lambda w: say(w, "What do you sell?"), lambda w: say(w, "We are not interested.", wish("decline_offer", "nothing", "We are not interested.")), stop, pause)):
            w = f"a@ro{n}.shop"; i = self.letter(w); change(w); before = len(sent(w)); r = self.send(w, i); self.assertEqual((r["status"], len(sent(w))), ("nothing_to_do", before), n); self.assertTrue({"letter not sent", "refused by a rule"} & {e["kind"] for e in events.of(w)})

    def test_a_good_letter_goes_once(self):
        w = "a@rp1.shop"; i = self.letter(w); self.assertEqual(self.send(w, i)["status"], "done"); run("outreach.send", w, payload={"item": i}, ref="again"); self.assertEqual(len(sent(w)), 1)

    def test_too_old(self):
        w = "a@rp2.shop"; i = self.letter(w); db.run("UPDATE inbox SET created=? WHERE id=?", time.time() - 30 * 86400, i); self.assertEqual(self.send(w, i)["status"], "nothing_to_do")

    def age(self, w, days):
        chat = C._chat(w); [m.update(at=m["at"] - days * 86400) for m in chat["now"]]
        with C._edit(w) as c: c["now"] = chat["now"]

    def test_two_reminders_at_most_and_none_after_an_answer(self):
        w = "a@rp3.shop"; self.send(w, self.letter(w))
        for n in (2, 3, 3): self.age(w, 4); run("outreach.follow_up", w, ref=str(time.time())); self.assertEqual(len(sent(w)), n)
        w = "a@rp4.shop"; self.send(w, self.letter(w)); say(w, "We are away until March."); self.age(w, 4); n = len(sent(w)); self.assertNotIn(w, outreach.follow_ups_due()); run("outreach.follow_up", w); self.assertEqual(len(sent(w)), n)
        self.assertIn(w, outreach.silent_customers()); inbox.add("silent_customer", "x", "y", w); i = item("silent_customer", w)[0]["id"]; page.decide_item(i, "remind"); run("outreach.follow_up", w, payload={"item": i}, ref=str(i)); self.assertEqual(len(sent(w)), n + 1)


class Lead(Base):
    def test_choosing_nothing_while_work_is_possible_is_not_accepted(self):
        customers.ensure("a@rd1.shop", "A", "research"); memory_ready("rd1.shop"); ai(lead={"choose": [], "note": "all good"}); r = run("lead.plan", ref="1"); self.assertEqual((r["data"]["chosen_by"], len(r["data"]["given"])), ("code", 1)); self.assertIn("chose no work", items("report")[0]["text"])

    def test_the_order_of_the_lead_counts_not_the_order_of_the_list(self):
        for n in range(3): customers.ensure(f"a@rd2{n}.shop", "A", "research"); memory_ready(f"rd2{n}.shop")
        opts = lead.options(lead.team()); n = len(opts); ai(lead={"choose": [{"n": n, "why": "best"}, {"n": 1, "why": "then"}], "problem": "too few talks", "note": ""}); r = run("lead.plan", ref="2")
        self.assertEqual([g["why"] for g in r["data"]["given"]], ["best", "then"]); self.assertIn("too few talks", items("report")[0]["text"])

    def test_a_waiting_order_a_failed_build_and_a_price_question_are_seen(self):
        w = "a@rd3.shop"; oid = waiting(w); db.run("UPDATE orders SET asked=? WHERE id=?", time.time() - 10 * 86400, oid); seen = []; ai(lead=lambda t: seen.append(t) or {"choose": [], "owner_first": [{"n": 1, "why": "x"}]}); run("lead.plan", ref="3")
        self.assertIn(f"order {oid}", seen[0]); self.assertIn("10 day(s)", seen[0]); self.assertNotIn("Nothing waits for you", items("report")[0]["text"])
        inbox.add("build_failed", "x", "y", w, ref=oid); self.assertIn("owner.build_failed", [o["kind"] for o in lead.for_owner()])

    def test_a_wrong_choice_for_the_owner_is_a_fallback_and_nothing_is_approved(self):
        w = "a@rd4.shop"; oid = waiting(w)
        for bad in ({"choose": [], "owner_first": [{"n": 999}]}, {"choose": "all"}, [], {"choose": [{"n": True}]}, "approve P1"):
            ai(lead=bad); self.assertEqual(run("lead.plan", ref=str(time.time()))["data"]["chosen_by"], "code"); self.assertEqual(O.get(oid)["state"], "waiting")

    def test_a_choice_that_is_not_possible_any_more_is_dropped(self):
        w = "a@rd5.shop"; customers.ensure(w, "A", "research"); memory_ready("rd5.shop"); n = next(i for i, o in enumerate(lead.options(lead.team()), 1) if o.get("customer") == w)
        def late(t): permissions.stop(w, "customer", "said stop"); return {"choose": [{"n": n, "why": "x"}]}
        ai(lead=late); r = run("lead.plan", ref="5"); self.assertNotIn(customers.find(w)["id"], [g["customer"] for g in r["data"]["given"]])

    def test_a_customer_whose_answer_failed_is_not_forgotten(self):
        w = "a@rd6.shop"
        with self.assertRaises(Exception): say(w, "Hello?", writer=RuntimeError("down"))
        db.run("UPDATE tasks SET status='failed' WHERE kind='conversation.reply' AND customer_id=?", customers.find(w)["id"]); found = [o for o in lead.options(lead.team()) if o["kind"] == "conversation.reply" and o["customer"] == w]; self.assertEqual(len(found), 1, "once, not twice"); self.assertNotIn("Hello?", found[0]["text"])


def memory_ready(domain):
    memory.remember("company", domain, "research", "done", "test", "test"); memory.remember("company", domain, "problem", "They answer refund emails by hand.", "test", "test")


class Fields(Base):
    def test_a_bad_optional_field_does_not_cost_a_stop(self):
        good = wish("stop_all_contact", "our_messages", "Never write to me again.")
        for n, two in enumerate(([{**good, "target": "emails"}], [{**good, "target": None}], [{**good, "scope": 7, "other_meaning": "a sentence"}], [good, {"intent": "dance", "confidence": 1}], [good, {"intent": "buy"}])):
            w = f"a@rf{n}.shop"; say(w, "Never write to me again.", *two); self.assertTrue(permissions.closed(w), n); self.assertEqual(item("unread", w), []); self.assertEqual(sent(w), [])

    def test_a_bad_critical_field_is_never_accepted(self):
        for n, bad in enumerate(({"intent": "dance", "confidence": 1}, {"intent": "buy", "confidence": "very"}, {"intent": "buy"})):
            w = f"a@rf1{n}.shop"; oid = waiting(w)
            with self.assertRaises(ValueError): say(w, "Hm, about this.", bad)
            self.assertEqual((len(C.waiting(w)), len(item("unread", w)), sent(w)), (1, 1, [])); self.assertRaises(ValueError, O.decide, oid, True)

    def test_a_lost_part_never_lets_an_order_go_forward(self):
        d = I.decide(I.Reading(intents=[I.Finding(**wish("buy", "order", "yes please"))], lost=["entry 2 not used"]), None, "yes please", failed=None); self.assertNotIn("order_yes", d.signals)


class Evidence(Base):
    def test_words_without_their_not_prove_nothing(self):
        for text, quote in (("Please do not cancel anything.", "cancel anything"), ("Please do not cancel the order", "cancel the order"), ("I never said stop writing to me", "stop writing to me"), ("Do not, please, cancel the order", "cancel the order"),
                            ("If it fails, cancel the order", "cancel the order"), ("Great demo, thank you so much!", "thank you so much"), ("We will not stop the work now", "stop")):
            self.assertTrue(I.problem(quote, text, True), text)

    def test_real_wishes_still_count(self):
        for text, quote in (("Lose my email. Thanks.", "Lose my email."), ("Unsubscribe.", "Unsubscribe"), ("No, please cancel the order.", "please cancel the order"), ("Please stop writing to me", "stop writing"), ("Do not contact me again", "Do not contact me again"), ("pull the plug on that order", "pull the plug on that order")):
            self.assertEqual(I.problem(quote, text, True), "", text)

    def test_a_cut_quote_cancels_and_stops_nothing(self):
        w = "a@re1.shop"; oid = waiting(w); say(w, "Please do not cancel anything.", wish("cancel_order", "order", "cancel anything")); self.assertEqual((item("cancel_request", w), O.get(oid)["state"], bool(K.get(w)["paused"])), ([], "waiting", False)); self.assertIn("go on, wait, or stop?", sent(w)[-1])
        w = "a@re2.shop"; say(w, "Great demo, thank you so much!", wish("stop_all_contact", "our_messages", "thank you so much")); self.assertFalse(C.stopped(w))

    def test_the_whole_sentence_is_kept(self):
        w = "a@re3.shop"; waiting(w); say(w, "Hello. Please cancel the order because we moved. Bye.", wish("cancel_order", "order", "cancel the order")); self.assertIn("Please cancel the order because we moved.", item("cancel_request", w)[0]["text"])

    def test_numbers_in_research_must_be_in_the_quote(self):
        page_text = "We ship about 400 orders a month and answer refunds by hand"
        self.assertFalse(research._supported({"fact": "They have 4 million orders", "quote": "We ship about 400 orders a month"}, page_text)); self.assertTrue(research._supported({"fact": "About 400 orders a month", "quote": "We ship about 400 orders a month"}, page_text))


class History(Base):
    def test_all_names_are_written_and_nothing_can_be_changed(self):
        w = "a@rn1.shop"; say(w, "How are you?"); o = approved(w); F.pretend(O.factory_id(o), "live", ""); run("delivery.check", w, payload={"order": o["id"]}, ref=o["id"]); w2 = "a@rn2.shop"; stop(w2); I.owner_says(w2, False)
        self.assertLessEqual({"CUSTOMER_MESSAGE_RECEIVED", "INTENT_CLASSIFIED", "CUSTOMER_REPLY_SENT", "OWNER_APPROVAL_GRANTED", "FACTORY_ORDER_SUBMITTED", "DELIVERY_COMPLETED"}, set(names(w))); self.assertLessEqual({"CONTACT_PAUSED", "CONTACT_RESUMED"}, set(names(w2)))
        for sql in ("UPDATE events SET name='x'", "DELETE FROM events"):
            with self.assertRaises(Exception): db.run(sql)
        e = [e for e in events.of(w, 500) if e["name"] == "FACTORY_ORDER_SUBMITTED"][0]; self.assertEqual((e["order_id"], e["actor"], e["customer_id"]), (o["id"], "delivery", customers.find(w)["id"]))

    def test_task_failures(self):
        w = "a@rn3.shop"
        with self.assertRaises(Exception): say(w, "Hello?", writer=RuntimeError("down"))
        self.assertIn("TASK_RETRIED", names(w))


class Replies(Base):
    def test_a_removed_sentence_does_not_hide_a_good_answer(self):
        r = say("a@rq1.shop", "How does it work?", writer="We build one small app that follows your rules. We are certified by the moon.", checker='{"false": [{"n": 2, "why": "no"}]}')["reply"]; self.assertIn("follows your rules", r); self.assertNotIn("certified", r); self.assertNotIn(checker.DOUBT, r)

    def test_nothing_true_is_left_so_we_say_that(self):
        r = say("a@rq2.shop", "Are you certified?", writer="Thank you. We are certified by the moon.", checker='{"false": [{"n": 2, "why": "no"}]}')["reply"]; self.assertIn(checker.DOUBT, r)

    def test_saying_that_we_do_not_know_always_stays(self):
        r = say("a@rq4.shop", "Shopify?", writer="I do not know yet if it works with Shopify. We build one small app that follows your rules.", checker='{"false": [{"n": 1, "why": "not in the records"}]}')["reply"]; self.assertIn("I do not know yet if it works with Shopify.", r)
        r = say("a@rq5.shop", "Where is our data?", writer="I do not know where the data is stored; I am asking the owner about this now.\nASK OWNER: where is the data")["reply"]; self.assertIn("I do not know where the data is stored.", r); self.assertIn("I have asked the owner", r)
        for s in ("I do not know, but it is free", "I do not know a better price than 10 USD", "We know it works with Shopify"): self.assertFalse(checker.unknown(s) and ("free" in checker.unknown(s) or "USD" in checker.unknown(s) or "works" in checker.unknown(s)), s)

    def test_details_are_not_a_yes(self):
        w = "a@rq3.shop"; buy, info = wish("buy", "order", "We could start next month", 0.6), wish("information", "nothing", "We could start next month")
        ai(reader={"intents": [buy]}, reviewer={"intents": [info]}); r = page.arrive("customer_reply", w, "1", "We could start next month")["reply"]; self.assertNotIn("order the pilot now", r)


class Restart(Base):
    def test_a_killed_program_in_the_middle_of_the_handover(self):
        """A real other process marks the order as being handed over and is gone. After the restart: one order, or none if the customer stopped."""
        for w, stops in (("a@rx1.shop", False), ("a@rx2.shop", True)):
            oid = self.approve_offline(w); client.submit_order = real_submit
            code = f"import os\nfrom operator_agent.persistence import database as d, checkpointer as c\nfrom pathlib import Path\nd.FILE=Path({str(db.FILE)!r}); c.FILE=Path({str(checkpointer.FILE)!r})\nfrom operator_agent import orders as O\nassert O._claim({oid!r})\nos._exit(9)"
            self.assertEqual(subprocess.run([sys.executable, "-c", code], cwd=os.getcwd()).returncode, 9); self.assertEqual(O.get(oid)["state"], "submitting")
            if stops: pause(w)
            O.resume(); O.resume(); self.assertEqual((O.get(oid)["state"], len(at_factory(oid))), ("waiting", 0) if stops else ("placed", 1))


if __name__ == "__main__":
    unittest.main()
