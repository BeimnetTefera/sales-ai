"""The three failures the third independent evaluation found on 2026-12-26: an order went out at a price the customer had just refused, one answer of the owner opened what another message had closed,
and "please don't write before 3 March" was answered with a mail. The AI is replaced by fixed answers: this checks our code. The factory is the practice factory: we read what it really got.
    python3 -m unittest operator_agent.tests.test_three_failures
"""
import datetime
import unittest

from operator_agent.tests.test_four_failures import Http, back, box, change, got, tell
from operator_agent.tests.test_reliability import (C, K, M, O, P, I, ai, client, customers, db, events, inbox, item, offline, old_records, outreach, page, permissions, real_submit, say, sent, stop, wish)
from operator_agent.orchestration import task_queue as Q
from operator_agent.policies import approvals, requests

MUCH = "500 is too much, we could do 300."


def no_price(who, text=MUCH, amount=300, **more): return say(who, text, wish("price_not_accepted", "nothing", text, amount=amount), **more)
def go_on(who, text): return say(who, text, wish("continue_work", "order", text))
def restart(): db._here.c.close(); db._here.c = None; O.resume(); K.deliver(); C.tell_answers(); page.answer_unfinished(); M.heartbeat()
def works(n=20):
    for _ in range(n):
        db.run("UPDATE tasks SET run_after=0 WHERE status='pending' AND kind<>'lead.plan'")
        if not M.work_once(): return
def maybe(who, text, **more): return say(who, text, wish("stop_all_contact", "our_messages", text, ambiguous=True), **more)
def not_now(who, text, until=None, **more): return say(who, text, wish("no_messages_for_now", "our_messages", text, until=until), **more)


class Days(Http):
    """The date of this computer, moved by hand."""
    def setUp(self): super().setUp(); self.real = permissions.today
    def tearDown(self): permissions.today = self.real; super().tearDown()
    def later(self, days): d = self.real() + datetime.timedelta(days=days); permissions.today = lambda: d
    def answer(self, who, text, action, note=""):
        i = next(i for i in item("opt_out", who) if i["text"] == text); self.assertEqual(self.post("/item", id=i["id"], action=action, note=note)[0], 200)
    def silent(self, who, n=0):
        works(); M.heartbeat(); works(); C.tell_answers(); self.assertEqual(C.add(who, {"id": "try", "from": "sales", "text": "Hi"}), 0); self.assertEqual(len(sent(who)), n); self.assertTrue(permissions.closed(who))
    def day(self, days): return (self.real() + datetime.timedelta(days=days)).isoformat()


class Price(Http):
    def ask(self, who): return [r for r in requests.every() if r["customer"] == who]
    def approve_price(self, who, price): self.assertEqual(self.post("/decide", id=self.ask(who)[-1]["id"], price=price)[0], 200)
    def approve(self, oid, code=200): self.assertEqual(self.post("/order", id=oid, yes=True, version=O.get(oid)["version"])[0], code)
    def nothing_sent(self, oid): back(); works(); self.assertEqual(got(oid), []); self.assertEqual(O.get(oid)["state"], "waiting")

    def test_500_approved_then_300_offered(self):
        w = "a@h10.shop"; oid = self.approved_offline(w); r = no_price(w); o = O.get(oid); self.assertEqual((o["state"], o["approved_for"], o["price"]), ("waiting", None, 500)); self.nothing_sent(oid)
        self.assertIn("on hold until we agree on the price", r["reply"]); self.assertIn("they offer 300 USD", self.ask(w)[-1]["wants"]); self.assertEqual([(p["kind"], p["price"], p["was"]) for p in O.prices(oid)], [("agreed", 500, 500), ("rejected", 300, 500)])
        self.approve(oid, 400)  # the owner cannot approve the old price
        self.approve_price(w, 300); self.approve(oid, 400)  # the owner agrees to 300, but the customer has not said yes yet
        self.nothing_sent(oid); self.assertIn("Your price is 300 USD", sent(w)[-1]); r = go_on(w, "Yes, please go ahead."); self.assertIn("The price for order", r["reply"])
        o = O.get(oid); self.assertEqual((o["price"], o["state"], o["version"]), (300, "waiting", 2)); self.nothing_sent(oid)  # agreed, but not approved
        self.assertEqual(self.post("/order", id=oid, yes=True, version=1)[0], 400, "a page that still shows 500"); self.approve(oid); self.assertEqual(got(oid), [O.version(oid, 2)["text"]]); self.assertEqual((O.version(oid, 1)["price"], O.version(oid, 2)["price"], O.get(oid)["sent_version"]), (500, 300, 2))
        self.assertTrue(any("300 USD" in t and "is placed" in t for t in sent(w))); self.assertFalse(any("500 USD" in t and "is placed" in t for t in sent(w)))

    def test_too_expensive_without_another_price(self):
        w = "a@h11.shop"; oid = self.approved_offline(w); no_price(w, "Sorry, 500 is too much for us.", None); self.nothing_sent(oid); self.approve(oid, 400); self.assertIsNone(O.price_open(O.get(oid))["price"]); self.assertIn("no other price", self.ask(w)[-1]["wants"])

    def test_no_thanks_after_the_approval_is_no_order(self):
        w = "a@h12.shop"; oid = self.approved_offline(w); t = "It is not for us after all."; say(w, t, wish("decline_offer", "nothing", t)); self.nothing_sent(oid); self.approve(oid, 400)

    def test_another_offer_after_the_first(self):
        w = "a@h13.shop"; oid = self.approved_offline(w); no_price(w); no_price(w, "Our boss says 250 at most.", 250); self.nothing_sent(oid); q = self.ask(w); self.assertEqual(len(q), 1, "one question for the owner"); self.assertIn("250", q[0]["wants"]); self.assertIn("300", q[0]["before"][0]["wants"])
        self.approve_price(w, 300); no_price(w, "Sorry, now it can only be 200.", 200); self.approve(oid, 400); self.approve_price(w, 280); self.assertEqual(O.offered(w), 280, "the newest answer of the owner counts"); go_on(w, "Yes, 280 is fine, go ahead."); self.approve(oid); self.assertEqual((O.get(oid)["price"], len(got(oid))), (280, 1))
        self.assertEqual([p["price"] for p in O.prices(oid)], [500, 300, 250, 200, 280])

    def test_the_first_price_accepted_after_all(self):
        w = "a@h14.shop"; oid = self.approved_offline(w); no_price(w); go_on(w, "Fine, 500 is okay, go ahead."); o = O.get(oid); self.assertEqual((o["price"], o["state"], O.price_open(o)), (500, "waiting", None)); self.assertEqual(self.ask(w)[-1]["state"], "withdrawn"); self.nothing_sent(oid)
        self.approve(oid); self.assertEqual(len(got(oid)), 1)

    def test_go_ahead_while_their_own_offer_is_open_is_no_yes_to_500(self):
        w = "a@h15.shop"; oid = self.approved_offline(w); no_price(w); r = go_on(w, "Great, go ahead then."); self.assertIn("Do you accept the price of 500 USD for this order?", r["reply"]); self.nothing_sent(oid); self.approve(oid, 400); go_on(w, "Yes."); self.assertIsNone(O.price_open(O.get(oid))); self.nothing_sent(oid)

    def test_the_owner_says_no_to_another_price(self):
        w = "a@h16.shop"; oid = self.approved_offline(w); no_price(w); self.post("/decide", id=self.ask(w)[-1]["id"], price=None); self.approve(oid, 400); self.nothing_sent(oid); go_on(w, "Okay, then yes."); self.assertEqual(O.get(oid)["price"], 500); self.nothing_sent(oid); self.approve(oid); self.assertEqual(len(got(oid)), 1)

    def test_an_old_task_with_the_old_order(self):
        w = "a@h17.shop"; oid = self.approved_offline(w); old = O.get(oid); t = Q.add("delivery.send", w, payload={"order": oid}, ref=oid); no_price(w); client.submit_order = real_submit; O.send(old); db.run("UPDATE tasks SET run_after=0 WHERE id=?", t); M.run_now(t) if Q.get(t)["status"] == "pending" else None; self.nothing_sent(oid)
        db.run("UPDATE orders SET state='sending', approved_for=?, approved_version=1 WHERE id=?", old["approved_for"], oid); O.send(old); self.assertEqual(got(oid), [], "the gate looks at the price itself, also if the approval was still there")

    def test_restart_while_the_price_is_open(self):
        w = "a@h18.shop"; oid = self.approved_offline(w); no_price(w); client.submit_order = real_submit; restart(); self.nothing_sent(oid); self.assertEqual(O.price_open(O.get(oid))["price"], 300); self.approve(oid, 400)

    def test_the_refusal_arrives_during_the_call(self):
        w = "a@h19.shop"; oid = self.order(w)
        def slow(**k): O.price_refused(w, ["late"], MUCH, 300); return real_submit(**k)
        client.submit_order = slow; self.approve(oid); self.assertEqual((O.get(oid)["state"], len(item("late_stop", w))), ("placed", 1)); self.assertFalse(any("Good news" in t for t in sent(w))); self.assertTrue(any("before your message about the price" in t for t in sent(w)))

    def test_the_other_ais_catch_a_missed_refusal(self):
        w = "a@h1a.shop"; oid = self.approved_offline(w); tell(w, "We can only spend 300 dollars.", box("budget", "300 dollars", "We can only spend 300 dollars")); self.nothing_sent(oid); self.approve(oid, 400)
        w = "a@h1b.shop"; oid = self.approved_offline(w); r = say(w, MUCH, writer="I will ask.\nASK OWNER: a price of 300 USD"); self.nothing_sent(oid); self.approve(oid, 400); self.assertIn("on hold", r["reply"])

    def test_it_also_holds_an_order_that_waits_for_the_first_yes(self):
        w = "a@h1c.shop"; oid = self.order(w); no_price(w); self.assertIn("does not accept the price", O.why_not(O.get(oid))); self.approve(oid, 400)

    def test_small_talk_and_other_questions_keep_the_approval(self):
        w = "a@h1d.shop"; oid = self.approved_offline(w); say(w, "Great, thank you!"); say(w, "How long does it take?", wish("question", "nothing", "How long does it take?")); back(); self.assertEqual(len(got(oid)), 1)

    def test_a_change_and_a_price_together(self):
        w = "a@h1e.shop"; oid = self.approved_offline(w); change(w); no_price(w); self.approve(oid, 400); go_on(w, "Okay, 500 it is, go ahead."); back(); self.approve(oid); self.assertEqual(len(got(oid)), 1); self.assertTrue(got(oid)[0].startswith("warranty claims"))

    def test_the_price_history_cannot_be_changed(self):
        w = "a@h1f.shop"; oid = self.order(w)
        for sql in ("UPDATE order_prices SET price=1", "DELETE FROM order_prices"): self.assertRaises(db.sqlite3.DatabaseError, db.run, sql)

    def test_records_from_before(self):
        """A question about the price was open, and the order was approved: this is what the old version left behind."""
        w = "a@h1g.shop"; oid = self.approved_offline(w); requests.ask(w, P, "300 USD", MUCH); db.run("DROP TRIGGER prices_no_delete"); db.run("DELETE FROM order_prices WHERE order_id=?", oid)
        with db.tx(): old_records.version_4()
        self.assertTrue(O.price_open(O.get(oid))); self.nothing_sent(oid)
        db.run("CREATE TRIGGER prices_no_delete BEFORE DELETE ON order_prices BEGIN SELECT RAISE(ABORT, 'the price history is never deleted'); END")


class OneAnswerPerMessage(Days):
    def test_maybe_then_clear(self):
        w = "a@h20.shop"; maybe(w, "Let us end it here."); stop(w); self.assertEqual(len(item("opt_out", w)), 2); self.answer(w, "Let us end it here.", "not_an_opt_out"); self.silent(w); self.assertTrue(C.stopped(w)); self.assertEqual([i["text"] for i in item("opt_out", w)], ["Never write to me again."])
        restart(); self.silent(w); self.assertEqual({r["ref"]: r["kind"] for r in permissions.rules(w)}, {item("opt_out", w)[0]["ref"]: "stopped"})

    def test_clear_then_maybe(self):
        w = "a@h21.shop"; stop(w); maybe(w, "Let us end it here."); self.answer(w, "Let us end it here.", "not_an_opt_out"); self.silent(w); self.assertTrue(C.stopped(w))
        w = "a@h22.shop"; stop(w); self.answer(w, "Never write to me again.", "confirm"); maybe(w, "Let us end it here."); self.silent(w)

    def test_two_maybes_with_two_answers(self):
        for n, (first, second) in enumerate((("not_an_opt_out", "confirm"), ("confirm", "not_an_opt_out"))):
            w = f"a@h23{n}.shop"; maybe(w, "Enough."); maybe(w, "I would rather you did not."); self.answer(w, "Enough.", first); self.silent(w); self.assertEqual(len(item("opt_out", w)), 1); self.answer(w, "I would rather you did not.", second); self.silent(w); self.assertTrue(C.stopped(w)); self.assertEqual(item("opt_out", w), [])
        answers = {r["ref"]: r["ended"] is not None for r in db.rows("SELECT r.* FROM contact_rules r JOIN customers c ON c.id=r.customer_id WHERE c.email=?", w)}; self.assertEqual(sorted(answers.values()), [False, True], "each message keeps its own answer")

    def test_when_all_are_answered_with_no_we_write_once(self):
        w = "a@h24.shop"; maybe(w, "Enough."); maybe(w, "I would rather you did not."); self.answer(w, "Enough.", "not_an_opt_out"); self.silent(w); ai(); self.answer(w, "I would rather you did not.", "not_an_opt_out"); works(); self.assertIsNone(permissions.closed(w)); self.assertEqual((len(sent(w)), C.waiting(w)), (1, []))

    def test_clear_stop_with_a_reminder_on_the_list(self):
        w = "a@h25.shop"; customers.ensure(w, source="research"); C.add(w, {"id": "first-9", "from": "sales", "text": "Hello", "at": 1}); self.assertIn(w, outreach.follow_ups_due()); t = Q.add("outreach.follow_up", w); stop(w); M.run_now(t); self.silent(w, 1)

    def test_restart_while_the_owner_has_not_answered(self):
        w = "a@h26.shop"; maybe(w, "Enough."); restart(); self.silent(w); self.assertEqual(len(item("opt_out", w)), 1); self.answer(w, "Enough.", "confirm"); restart(); self.silent(w)

    def test_the_general_button_answers_only_what_was_on_the_page(self):
        w = "a@h27.shop"; stop(w); say(w, "One more question."); i = item("after_optout", w)[0]; self.assertIn("Never write to me again.", i["why"]); stop(w)
        self.assertEqual(self.post("/contact", customer=w, stop=False)[0], 400, "an old page does not say what it showed"); self.assertEqual(self.post("/contact", customer=w, stop=False, rules=i["data"]["rules"])[0], 200); self.silent(w); self.assertTrue(C.stopped(w))

    def test_a_long_message_and_an_opt_out(self):
        w = "a@h28.shop"; stop(w); self.post("/say", customer=w, message="Hello. " * 9000, message_id="L"); self.assertEqual(self.click("too_long", w, "nothing_new")[0], 200); self.silent(w); self.assertTrue(C.stopped(w))

    def test_records_from_before(self):
        w = "a@h29.shop"; maybe(w, "Let us end it here."); stop(w); db.run("DELETE FROM contact_rules WHERE customer_id=?", customers.find(w)["id"])
        with db.tx(): old_records.version_4()
        self.answer(w, "Let us end it here.", "not_an_opt_out"); self.silent(w); self.assertTrue(C.stopped(w))
        w = "a@h2a.shop"; maybe(w, "Enough."); maybe(w, "I would rather you did not."); db.run("DELETE FROM contact_rules WHERE customer_id=?", customers.find(w)["id"])
        with db.tx(): old_records.version_4()
        self.silent(w); self.answer(w, "Enough.", "not_an_opt_out"); self.silent(w); self.assertEqual(permissions.closed(w), "held")


class NotNow(Days):
    BEFORE = "Please don't write before the 3rd."

    def test_silent_until_the_day_and_not_longer(self):
        w = "a@h30.shop"; not_now(w, self.BEFORE, self.day(60)); self.assertEqual((permissions.closed(w), permissions.get(w)["until"]), ("paused", self.day(60))); self.silent(w); self.assertEqual(item("opt_out", w)[0]["data"]["until"], self.day(60))
        restart(); self.silent(w); self.later(59); self.silent(w); self.later(60); self.assertIsNone(permissions.closed(w)); M.heartbeat(); works(); self.assertEqual(sent(w), [], "a pause that is over sends nothing by itself"); self.assertEqual(len(item("pause_over", w)), 1); self.assertEqual(item("opt_out", w), [])
        ai(); self.click("pause_over", w, "answer"); works(); self.assertEqual(len(sent(w)), 1)

    def test_no_day_the_owner_gives_one(self):
        for n, t in enumerate(("Please give me a few days.", "Not now.")):
            w = f"a@h31{n}.shop"; not_now(w, t); self.assertEqual(permissions.closed(w), "held"); self.silent(w); self.later(400); self.silent(w); self.later(0)
            i = item("opt_out", w)[0]; self.assertEqual([self.post("/item", id=i["id"], action="until", note=bad)[0] for bad in ("", "soon", self.day(-1), self.day(0))] + [self.post("/item", id=i["id"], action="confirm")[0]], [400] * 5)
            self.answer(w, t, "until", self.day(5)); self.silent(w); self.later(4); self.silent(w); self.later(5); self.assertIsNone(permissions.closed(w)); self.later(0)

    def test_the_two_ais_must_agree_on_the_day(self):
        q = self.BEFORE; r = lambda **k: {"intents": [wish("no_messages_for_now", "our_messages", q, **k)]}
        for n, (a, b, state) in enumerate(((60, 61, "paused"), (60, 90, "held"), (60, None, "held"), (-5, -5, "held"), (900, 900, "held"))):
            w = f"a@h32{n}.shop"; ai(reader=r(until=self.day(a)), reviewer=r(until=b and self.day(b))); page.arrive("customer_reply", w, "m", q); self.assertEqual(permissions.closed(w), state, n); self.silent(w)
        self.assertEqual(permissions.get("a@h320.shop")["until"], self.day(61), "the later day")
        for n, second in enumerate(({"intents": [wish("information", "nothing", q)]}, RuntimeError("down"))):
            w = f"a@h33{n}.shop"; ai(reader=r(until=self.day(60)), reviewer=second); page.arrive("customer_reply", w, "m", q); self.assertEqual(permissions.closed(w), "held"); self.silent(w)

    def test_a_reminder_that_was_on_the_list(self):
        w = "a@h34.shop"; customers.ensure(w, source="research"); C.add(w, {"id": "first-9", "from": "sales", "text": "Hello", "at": 1}); t = Q.add("outreach.follow_up", w); not_now(w, self.BEFORE, self.day(60)); M.run_now(t); self.silent(w, 1); self.assertNotIn(w, outreach.follow_ups_due())

    def test_looked_at_again_in_the_moment_of_sending(self):
        """The reminder has passed every earlier check. The pause arrives directly before the letter is saved."""
        w = "a@h35.shop"; customers.ensure(w, source="research"); C.add(w, {"id": "first-9", "from": "sales", "text": "Hello", "at": 1}); real = outreach.enforcement.check
        def late(*a, **k): real(*a, **k); permissions.pause(w, "customer", ["m"], self.BEFORE, "asked", self.day(60))
        outreach.enforcement.check = late
        try: M.run_now(Q.add("outreach.follow_up", w))
        finally: outreach.enforcement.check = real
        self.silent(w, 1)

    def test_a_pause_and_a_stop_for_ever(self):
        for n, order in enumerate(("pause first", "stop first")):
            w = f"a@h36{n}.shop"; steps = [lambda: not_now(w, self.BEFORE, self.day(60)), lambda: stop(w)]; [s() for s in (steps if n == 0 else steps[::-1])]; self.silent(w); self.assertTrue(C.stopped(w)); self.later(61); self.silent(w); self.assertTrue(C.stopped(w), order); self.later(0)
        w = "a@h37.shop"; not_now(w, self.BEFORE, self.day(60)); stop(w); self.answer(w, "Never write to me again.", "not_an_opt_out"); self.assertEqual(permissions.closed(w), "paused", "the pause stays"); self.silent(w)

    def test_a_question_in_the_same_message_is_answered_when_the_day_comes(self):
        w = "a@h38.shop"; t = "What does it cost? Please answer after my holiday."; say(w, t, wish("question", "nothing", "What does it cost?"), wish("no_messages_for_now", "our_messages", "Please answer after my holiday", until=self.day(9))); self.silent(w); self.later(9); ai(); M.heartbeat(); works(); self.assertEqual(len(sent(w)), 1); M.heartbeat(); works(); self.assertEqual(len(sent(w)), 1)

    def test_a_message_during_the_pause_goes_to_the_owner(self):
        w = "a@h39.shop"; not_now(w, self.BEFORE, self.day(60)); say(w, "How many people use it?"); self.silent(w); i = item("after_optout", w)[0]; self.assertIn(self.day(60), i["why"]); ai(); self.assertEqual(self.post("/contact", customer=w, stop=False, rules=i["data"]["rules"])[0], 200); self.assertEqual(len(sent(w)), 1); self.assertIsNone(permissions.closed(w))

    def test_staying_silent_keeps_the_pause_a_pause(self):
        w = "a@h3b.shop"; not_now(w, self.BEFORE, self.day(60)); say(w, "How many people use it?"); self.assertEqual(self.click("after_optout", w, "seen")[0], 200); self.silent(w); self.assertEqual(permissions.closed(w), "paused"); self.later(60); ai(); M.heartbeat(); works(); self.assertEqual(len(sent(w)), 1)

    def test_order_news_waits_for_the_day(self):
        w = "a@h3a.shop"; tell(w, "I decide this alone.", {**box("approver", "alone", "I decide this alone"), "ok": True}); n = len(sent(w)); O.place(w, P, "refunds"); oid = O.current(w, P)["id"]; not_now(w, self.BEFORE, self.day(60)); O.decide(oid, True, sure=True); self.assertEqual(len(got(oid)), 1); self.silent(w, n); self.later(60); M.heartbeat(); self.assertEqual(len([t for t in sent(w) if "is placed" in t]), 1)


if __name__ == "__main__":
    unittest.main()
