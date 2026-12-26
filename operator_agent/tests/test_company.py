"""The company file, the form, one question at a time, two colleagues, and "stop". The AI is replaced by fixed words.
    python3 -m unittest operator_agent.tests.test_company
"""
import json
import unittest

from experiments import stress as X  # points every record at a temporary folder
from operator_agent import live; live.FILE = X.T / "live.txt"  # fixed words: not on the live screen
from operator_agent import chats as C, companies as K, model, orders as O, page, salesperson as S

PRICE = "What does it cost?"


def box(name, value, quote, versus="new", state="answered", **more):
    return {"box": name, "value": value, "quote": quote, "state": state, "versus": versus, "agreed": False, **more}


KIND = {"no_contact": ("stop_all_contact", "our_messages"), "stop_work": ("pause_work", "work"), "doubt": ("doubt", "order"), "go_on": ("continue_work", "work"),
        "order_yes": ("buy", "order"), "not_interested": ("decline_offer", "nothing")}


def meaning(signals):
    """The answer of an intent agent. Ordinary, if the test gives no signal."""
    return json.dumps({"intents": [{"intent": KIND[s][0], "target": KIND[s][1], "evidence": q, "confidence": 0.95} for s, q in signals] or [{"intent": "information", "confidence": 0.9}]})


def say(who, text, boxes=(), signals=(), writer="Thank you.", mid=None, filler=None):
    def ask(messages, **k):
        t = messages[0]["content"]
        if "target is one of: our_messages" in t or "POSSIBLE INTENTS" in t: return {"text": meaning(signals), "model": "fixed"}
        if "You check a reply before" in t: out = '{"false": []}'
        elif "You read the newest letter" in t:
            if filler: raise filler
            out = json.dumps({"boxes": list(boxes)})
        else: out = writer() if callable(writer) else writer
        return {"text": out, "model": "fixed"}
    model.ask = ask
    return page.arrive("customer_reply", who, mid or f"m{len(C.everything(who))}", text)["reply"]


def got(who): return [m["text"] for m in C.everything(who) if m["from"] == "sales"]
NEED = box("need", "refunds", "refunds")
def yes(who, **k): return say(who, "yes please, for refunds", [NEED], writer="Great.\nPLACE ORDER: refunds", signals=[("order_yes", "yes please")], **k)


def one(*domains):
    """The owner has said that each of these domains is one company. Since 12-25 a shared domain alone proves nothing."""
    from operator_agent.persistence import customers
    for d in domains: customers.settle(d, "company", "owner", "test")


class Company(unittest.TestCase):
    def test_same_company_but_gmail_stands_alone(self):
        self.assertNotEqual(K.key("sara@garden.shop"), K.key("Tomas@garden.shop"), "a domain alone proves nothing"); one("garden.shop")
        self.assertEqual(K.key("sara@garden.shop"), K.key("Tomas@garden.shop"))
        self.assertNotEqual(K.key("sara@gmail.com"), K.key("tomas@gmail.com"))

    def test_asks_the_first_empty_box_then_the_next_and_gives_up_after_two(self):
        w = "a@one.shop"
        self.assertIn("Which customer requests", say(w, "hi"))
        self.assertIn("About how many", say(w, "refunds please", [box("need", "refunds", "refunds")]))
        self.assertIn("About how many", say(w, "hm"))
        self.assertIn("Where do these", say(w, "hm again"))
        self.assertIn("open: no answer", [r[2] for c in K.table() if c["company"] == "a@one.shop" for r in c["rows"]])

    def test_answer_without_the_customers_words_is_refused(self):
        say("a@two.shop", "hi", [box("budget", "9000", "we have 9000")])
        self.assertNotIn("budget", K.get("a@two.shop")["boxes"])

    def test_question_with_a_price_or_promise_is_replaced(self):
        r = say("a@three.shop", "hi", writer="Hello.\nQUESTION: Did you know the first app is free?")
        self.assertNotIn("free", r); self.assertIn("Which customer requests", r)
        r = say("a@three.shop", "hi", writer="Hello.\nQUESTION: What should I contact you about first?")
        self.assertIn("What should I contact you about first?", r)

    def test_yes_waits_for_who_else_must_agree_then_orders_once(self):
        one("four.shop")
        w = "a@four.shop"; say(w, PRICE, writer="Hello.\nSAY PRICE")
        self.assertIn("anyone else who needs to agree", yes(w)); self.assertIsNone(O.current(w, X.P))
        r = say(w, "no, just me", [box("approver", "decides alone", "just me", ok=True)])
        self.assertIn("passing your order to the owner", r); self.assertEqual(O.current(w, X.P)["price"], 500)
        yes("b@four.shop")
        self.assertEqual(len([o for o in O.every() if K.key(o["customer"]) == "four.shop"]), 1)

    def order(self, w):
        say(w, "Price? I decide", [box("approver", "alone", "I decide", ok=True)], writer="Hello.\nSAY PRICE"); yes(w)
        return O.current(w, X.P)["id"]

    def test_doubt_after_yes_holds_the_order_asks_and_shows_their_words(self):
        one("do.shop")
        w, q = "a@do.shop", "maybe it is not the right time"; o = self.order(w)
        r = say(w, q, signals=[("doubt", q)], writer="I understand.")
        self.assertIn("on hold", r); self.assertIn("What makes you unsure", r); self.assertNotIn("waiting for approval", r)
        self.assertIn(q, K.blocked(w))
        with self.assertRaises(ValueError): O.decide(o, True)
        r = say(w, "still thinking", signals=[("doubt", "still thinking")]); self.assertNotIn("What makes you unsure", r, "we ask only once")
        say("b@do.shop", "yes, go on", signals=[("go_on", "go on"), ("order_yes", "yes")]); self.assertTrue(K.blocked(w), "a colleague cannot end it")
        self.assertIn("no longer on hold", say(w, "ok go on", signals=[("go_on", "go on")])); O.decide(o, True)

    def test_doubt_before_the_order_is_made(self):
        w = "a@dp.shop"; say(w, PRICE, writer="Hello.\nSAY PRICE"); yes(w); self.assertTrue(K.get(w)["yes"])
        say(w, "just me, but I am not sure", [box("approver", "alone", "just me", ok=True)], [("doubt", "I am not sure")]); self.assertIsNone(O.current(w, X.P))
        say(w, "ok, go on", signals=[("go_on", "go on")]); self.assertIsNotNone(O.current(w, X.P))

    def test_doubt_without_a_yes_changes_nothing(self):
        w = "a@dq.shop"; say(w, "not sure about this", signals=[("doubt", "not sure about this")]); self.assertFalse(K.blocked(w))

    def test_doubt_when_the_order_is_already_at_the_factory(self):
        w = "a@dr.shop"; O.decide(self.order(w), True)
        self.assertIn("already at the factory", say(w, "not sure", signals=[("doubt", "not sure")])); self.assertTrue(K.blocked(w))

    def test_clear_stop_ends_the_doubt_and_pauses(self):
        w = "a@ds.shop"; self.order(w); say(w, "not sure", signals=[("doubt", "not sure")])
        self.assertIn("paused", say(w, "stop the order", signals=[("stop_work", "stop the order")])); self.assertIn("asked us to pause", K.blocked(w))

    def test_bare_stop_after_our_question_is_about_the_work(self):
        w = "a@dt.shop"; self.order(w); say(w, "not sure", signals=[("doubt", "not sure")])
        self.assertIn("paused", say(w, "Stop", signals=[("stop_work", "Stop")], writer="NO CONTACT")); self.assertFalse(C.stopped(w))

    def test_partner_must_agree_after_the_order_we_ask_and_a_yes_frees_it(self):
        w = "a@dv.shop"; o = self.order(w)
        r = say(w, "my partner must agree", [box("approver", "partner", "my partner must agree", "replaces", ok=False)])
        self.assertIn("on hold until everyone", r); self.assertIn("Has everyone who needs to agree", r)
        say(w, "yes", [box("approver", "all agreed", "yes", "replaces", ok=True)]); O.decide(o, True)

    def test_yes_and_no_in_one_letter_holds_a_waiting_order(self):
        w = "a@dz.shop"; o = self.order(w)
        read = {"unclear": [({"topic": "order_yes", "quote": "it is nice"}, {"topic": "order_no", "quote": "stop building"})]}
        c = K.fill(w, ["z"], "it is nice, stop building", read, "")
        self.assertIn("stop building", K.blocked(w))
        with self.assertRaises(ValueError): O.decide(o, True)

    def test_a_new_rule_is_saved_even_if_the_writer_forgets(self):
        w = "a@eb.shop"; say(w, "above 120 now", [box("rule: refund limit", "Hana above 120 dollars", "above 120 now")])
        self.assertIn("120", " ".join(C.told(w)))
        w = "a@ec.shop"; say(w, "above 120 now", [box("rule: refund limit", "Hana above 120", "above 120 now")], writer="Ok.\nCUSTOMER SAID: Hana above 120 dollars")
        self.assertEqual(len(C.told(w)), 1)

    def test_a_rule_under_the_wrong_heading_is_not_lost(self):
        one("ed.shop")
        a, b = "a@ed.shop", "b@ed.shop"; ask = model.ask
        fixed = {"rules": [{"rule": "refund days", "value": "14 days", "quote": "14 days", "state": "answered", "versus": "new"}], "signals": []}
        model.ask = lambda m, **k: {"text": json.dumps(fixed), "model": "fixed"}
        try: K.fill(a, ["1"], "we refund in 14 days", {}, "")
        finally: model.ask = ask
        self.assertEqual(K.get(a)["boxes"]["rule: refund days"]["value"], "14 days")

    def test_every_heading_the_ai_used_for_a_rule(self):
        for said in ({"rule": [{"name": "refund days", "value": "14 days", "quote": "14 days"}]}, {"rule: refund days": "14 days"}, {"rules": [{"rule": "refund days", "value": "14 days"}]}):
            r = K.loose_rules(said)[0]; self.assertEqual((r["box"], r["value"], r["quote"]), ("rule: refund days", "14 days", "14 days"))

    def test_their_approval_is_saved_ours_is_not(self):
        w = "a@ee.shop"
        say(w, "x", writer="Ok.\nCUSTOMER SAID: Refunds over 120 dollars must be approved by Hana.\nCUSTOMER SAID: The owner approved a refund of 200 dollars for us.\nCUSTOMER SAID: Our price is approved at 300 USD.")
        self.assertEqual(C.told(w), ["Refunds over 120 dollars must be approved by Hana."])

    def test_second_yes_with_an_order_asks_nothing_new(self):
        w = "a@dw.shop"; self.order(w); r = yes(w); self.assertNotIn("anyone else", r); self.assertIn("Your order is", r)

    def test_boss_must_agree_first(self):
        w = "a@five.shop"; say(w, PRICE, writer="Hello.\nSAY PRICE"); yes(w)
        r = say(w, "my boss must agree", [box("approver", "boss", "my boss must agree", ok=False)])
        self.assertIsNone(O.current(w, X.P))
        say(w, "she agreed", [box("approver", "boss agreed", "she agreed", "same", ok=True)])
        self.assertIsNotNone(O.current(w, X.P))

    def test_price_change_before_the_boss_agrees_makes_no_order(self):
        w = "a@six.shop"; card = X.T / "six.yaml"; plain = S.CARD.read_text(); old = S.CARD
        say(w, PRICE, writer="Hello.\nSAY PRICE"); yes(w)
        card.write_text(plain.replace("amount: 500", "amount: 600")); S.CARD = card
        try: r = say(w, "just me", [box("approver", "alone", "just me", ok=True)])
        finally: S.CARD = old
        self.assertIsNone(O.current(w, X.P)); self.assertIn("600 USD", r)

    def test_two_colleagues_disagree_both_told_no_order_until_they_agree(self):
        one("seven.shop")
        a, b = "a@seven.shop", "b@seven.shop"
        say(a, "14 days, I decide", [box("rule: refund days", "14 days", "14 days"), box("approver", "alone", "I decide", ok=True)])
        r = say(b, "30 days", [box("rule: refund days", "30 days", "30 days", "replaces")])
        for t in (r, got(a)[-1]): self.assertIn('"14 days" and "30 days"', t); self.assertNotIn("seven.shop", t)
        say(a, PRICE, writer="Hello.\nSAY PRICE"); yes(a); self.assertIsNone(O.current(a, X.P))
        say(a, "it is 14 days!", [box("rule: refund days", "14 days", "14 days", "same")])
        self.assertTrue(K.blocked(a), "one side repeating itself settles nothing")
        say(b, "we agreed, 14 days", [box("rule: refund days", "14 days", "we agreed, 14 days", "replaces", agreed=True)])
        self.assertFalse(K.blocked(a)); self.assertIn("14 days", got(a)[-1])

    def test_word_in_the_wrong_field_does_not_lose_a_disagreement(self):
        one("dx.shop")
        a, b = "a@dx.shop", "b@dx.shop"; say(a, "14 days", [box("rule: refund days", "14 days", "14 days")])
        say(b, "30 days", [box("rule: refund days", "30 days", "30 days", "replaces", state="replaces")]); self.assertTrue(K.blocked(a))

    def test_one_person_changes_their_mind_newer_counts(self):
        w = "a@eight.shop"; say(w, "14 days", [box("rule: refund days", "14 days", "14 days")])
        say(w, "sorry, 30", [box("rule: refund days", "30 days", "30", "replaces")])
        b = K.get(w)["boxes"]["rule: refund days"]
        self.assertEqual((b["value"], b["before"][0]["value"], K.blocked(w)), ("30 days", "14 days", ""))

    def test_colleague_says_stop_the_work(self):
        one("nine.shop")
        a, b = "a@nine.shop", "b@nine.shop"
        say(a, "Price? I decide", [box("approver", "alone", "I decide", ok=True)], writer="Hello.\nSAY PRICE"); yes(a)
        o = O.current(a, X.P); self.assertEqual(o["state"], "waiting")
        r = say(b, "stop the project", signals=[("stop_work", "stop the project")], writer="NO CONTACT")
        self.assertIn("I have paused", r); self.assertIn("A colleague asked us to pause", got(a)[-1])
        with self.assertRaises(ValueError): O.decide(o["id"], True)
        self.assertIn("Only the colleague who asked for this", say(a, "we talked, go on", signals=[("go_on", "go on")]))  # changed 12-25: only the person who asked, or our owner
        self.assertTrue(K.blocked(a)); self.assertIn("Should we go on?", got(b)[-1])
        self.assertIn("no longer paused", say(b, "yes, go on", signals=[("go_on", "go on")]))
        self.assertIn("no longer paused", got(a)[-1]); O.decide(o["id"], True)
        self.assertEqual(O.current(b, X.P)["state"], "placed")

    def test_stop_writing_to_me_is_only_for_that_person(self):
        one("ten.shop")
        a, b = "a@ten.shop", "b@ten.shop"; say(a, "hi")
        self.assertEqual(say(b, "do not write to me", signals=[("no_contact", "do not write to me")], writer="Sure!"), "")
        self.assertTrue(C.stopped(b)); self.assertFalse(C.stopped(a)); self.assertFalse(K.blocked(a))
        n = len(got(b)); say(a, "stop the work", signals=[("stop_work", "stop the work")])
        self.assertEqual(len(got(b)), n, "no letter about the pause to someone who said stop")

    def test_plain_yes_does_not_answer_who_must_agree(self):
        w = "a@th.shop"; say(w, PRICE, writer="Hello.\nSAY PRICE")
        r = say(w, "yes please, for refunds", [NEED, box("approver", "ok", "yes please", ok=True)], [("order_yes", "yes please")], writer="PLACE ORDER: refunds")
        self.assertIn("anyone else", r); self.assertIsNone(O.current(w, X.P))

    def test_one_ai_alone_cannot_order(self):
        w = "a@fo.shop"; say(w, PRICE, [box("approver", "alone", "cost", ok=True)], writer="Hello.\nSAY PRICE")
        say(w, "we agreed: 30 days", writer="PLACE ORDER: refunds"); self.assertIsNone(O.current(w, X.P)); self.assertIsNone(K.get(w)["yes"])

    def test_cancel_is_not_silence_but_a_bare_stop_is(self):
        w = "a@fi.shop"
        self.assertTrue(say(w, "Cancel it and confirm", signals=[("stop_work", "Cancel it")], writer="NO CONTACT"))
        self.assertEqual(say(w, "Stop please.", signals=[("no_contact", "Stop please")], writer="Sure."), "")

    def test_owner_cannot_approve_while_their_boss_has_not(self):
        w = "a@si.shop"; say(w, "Price? I decide", [box("approver", "alone", "I decide", ok=True)], writer="Hello.\nSAY PRICE"); yes(w)
        say(w, "wait, my boss must agree", [box("approver", "boss", "my boss must agree", "replaces", ok=False)])
        with self.assertRaises(ValueError): O.decide(O.current(w, X.P)["id"], True)

    def test_beimnets_chat_nobody_said_i_do_not_know(self):
        w = "kasu@te.shop"; none = [box(n, "unknown", "what do you guys offer?", state="dont_know") for n in ("need", "volume", "tools", "timing")]
        self.assertIn("Which customer requests", say(w, "what do you guys offer?", none)); self.assertNotIn("volume", K.get(w)["boxes"])

    def test_a_question_to_us_fills_no_box(self):
        w = "a@th2.shop"; q = "what do you guys offer?"
        self.assertIn("Which customer requests", say(w, q, [box("need", "unknown", q), box("volume", "wants to know the offer", q, state="unclear")]))
        self.assertFalse([n for n, b in K.get(w)["boxes"].items() if b["state"] != "asked"])

    def test_beimnets_chat_order_needs_what_and_who(self):
        one("tf.shop")
        a, b, buy = "kasu@tf.shop", "barra@tf.shop", dict(signals=[("order_yes", "do it")], writer="PLACE ORDER: an app")
        say(a, PRICE, writer="Hello.\nSAY PRICE")
        self.assertIn("which requests from your customers", say(a, "do it", **buy))
        self.assertIn("anyone else", say(a, "do it for refunds", [box("need", "refunds", "refunds")], **buy))
        self.assertIn("can you decide this alone", say(a, "do it", [box("approver", "sole", "do it", ok=True)], **buy))
        self.assertIsNone(O.current(a, X.P))
        say(a, "yes", [box("approver", "sole", "yes", ok=True)]); self.assertIsNotNone(O.current(a, X.P))
        r = say(b, "build it, do it", **buy)
        self.assertIn("A colleague from your company has already asked", r); self.assertNotIn("Your order", r); self.assertIn("something different", r)

    def test_vague_need_and_agreed_are_no_answers_but_the_boss_said_yes_is(self):
        w = "a@tg.shop"
        say(w, "agreed, build a product for me", [box("need", "a product", "build a product for me"), box("approver", "sole", "agreed", ok=True)])
        self.assertEqual({n for n, b in K.get(w)["boxes"].items() if b["state"] == "answered"}, set())
        say(w, "my boss must agree", [box("approver", "boss", "my boss must agree", ok=False)])
        say(w, "Karin said yes", [box("approver", "Karin agreed", "Karin said yes", "replaces", ok=True)])
        self.assertTrue(K.get(w)["boxes"]["approver"]["ok"])

    def test_form_filler_down_a_stop_is_not_lost(self):
        one("el.shop")
        a, b, stop = "a@el.shop", "b@el.shop", dict(signals=[("stop_work", "stop the project")], mid="s")
        say(a, "hi")
        with self.assertRaises(RuntimeError): say(b, "stop the project", filler=RuntimeError("down"), **stop)
        self.assertEqual((got(b), len(C.waiting(b))), ([], 1))
        self.assertIn("paused", say(b, "stop the project", **stop)); self.assertTrue(K.blocked(a))

    def test_colleague_question_also_when_only_the_writer_saw_the_yes(self):
        one("em.shop")
        a, b = "a@em.shop", "b@em.shop"
        say(a, "Price? I decide", [box("approver", "alone", "I decide", ok=True)], writer="Hello.\nSAY PRICE"); yes(a)
        say(b, PRICE, writer="Hello.\nSAY PRICE")
        self.assertIn("something different", say(b, "build it", writer="PLACE ORDER: an app"))

    def test_crash_after_the_form_does_not_count_twice(self):
        def broken(): raise RuntimeError("power is gone")
        one("tw.shop")
        a, b = "a@tw.shop", "b@tw.shop"; say(a, "14", [box("rule: refund days", "14", "14")])
        with self.assertRaises(RuntimeError): say(b, "30", [box("rule: refund days", "30", "30", "replaces")], writer=broken, mid="x")
        say(b, "30", mid="x"); K.deliver(); K.deliver()
        self.assertEqual(sum("two different answers" in t for t in got(a)), 1)


if __name__ == "__main__":
    unittest.main()
