"""The decision rules of intent.py, and what happens when an agent fails. The AI is replaced by fixed answers.
This checks our code only. It says nothing about how well the AI understands people: that is evaluated by someone else.
    .venv/bin/python -m unittest operator_agent.tests.test_intent
"""
import json
import unittest

from experiments import stress as X  # points every record at a temporary folder
from operator_agent import live; live.FILE = X.T / "live.txt"
from operator_agent import chats as C, companies as K, intent as I, model, orders as O, page, trace

TEXT = "please stop this for us"  # the proof must really say that something ends


def f(kind, target="nothing", quote="please stop this", sure=0.95, **more):
    return {"intent": kind, "target": target, "evidence": quote, "confidence": sure, **more}


STOP, WORK, ASK = f("stop_all_contact", "our_messages"), f("pause_work", "work"), f("question")


def go(who, reader, reviewer=None, writer="Hello.", text=TEXT, mid="1", during=None):
    """Returns (result, which agents were asked)."""
    asked = []

    def ask(messages, **k):
        t = messages[0]["content"]
        name = "reader" if "POSSIBLE INTENTS" in t else "reviewer" if "target is one of: our_messages" in t else "checker" if "You check a reply before" in t else "form" if "You read the newest letter" in t else "writer"
        asked.append((name, t))
        if name == "reviewer" and during: during()
        out = {"reader": reader, "reviewer": reviewer, "checker": {"false": []}, "form": {"boxes": []}, "writer": writer}[name]
        if isinstance(out, Exception): raise out
        if isinstance(out, dict) and "intent" in out: out = {"intents": [out]}
        return {"text": out if isinstance(out, str) else json.dumps(out), "model": "fixed"}
    model.ask = ask
    return page.arrive("customer_reply", who, mid, text), [a for a, _ in asked], asked


def order(w):
    O.place(w, X.P, "refunds"); return O.current(w, X.P)["id"]


sales = lambda w: [m for m in C.everything(w) if m["from"] == "sales"]


class Intent(unittest.TestCase):
    def test_ordinary_message_asks_no_reviewer(self):
        r, asked, _ = go("a@i1.shop", ASK); self.assertTrue(r["reply"]); self.assertNotIn("reviewer", asked)

    def test_reviewer_does_not_see_the_first_answer(self):
        _, _, calls = go("a@i2.shop", f("pause_work", "work", scope="SECRET-SCOPE"), WORK)
        self.assertNotIn("SECRET-SCOPE", next(t for n, t in calls if n == "reviewer"))

    def test_clear_opt_out_is_silent_and_costs_no_writer(self):
        w = "a@i3.shop"; r, asked, _ = go(w, STOP, STOP)
        self.assertEqual((r["reply"], asked, C.stopped(w), C.waiting(w)), ("", ["reader", "reviewer"], True, []))

    def test_silent_before_the_reviewer_answers(self):
        w = "a@i4.shop"
        go(w, STOP, STOP, during=lambda: C.add(w, {"id": "news", "from": "sales", "text": "good news"})); self.assertEqual(sales(w), [])

    def test_agents_disagree_about_contact_owner_decides(self):
        w = "a@i5.shop"; r, _, _ = go(w, STOP, ASK)
        self.assertEqual((r["reply"], r["waiting_for_owner"], C.stopped(w), sales(w)), ("", True, False, []))
        self.assertIn(w, [h["customer"] for h in C.held_contacts()])
        page.answer_unfinished(); self.assertEqual(sales(w), [], "a restart changes nothing")
        self.assertTrue(I.owner_says(w, False)); page.answer(w); self.assertEqual(len(sales(w)), 1)
        w = "a@i6.shop"; go(w, STOP, ASK); self.assertFalse(I.owner_says(w, True)); self.assertTrue(C.stopped(w)); self.assertEqual(sales(w), [])

    def test_reviewer_down_is_never_a_yes(self):
        down = RuntimeError("down")
        w = "a@i7.shop"; self.assertTrue(go(w, STOP, down)[0]["waiting_for_owner"])
        w = "a@i8.shop"; o = order(w); r = go(w, WORK, down)[0]["reply"]
        self.assertIn("go on, wait, or stop?", r); self.assertFalse(K.get(w)["paused"])
        with self.assertRaises(ValueError): O.decide(o, True)

    def test_reader_down_or_nonsense_nothing_happens(self):
        for n, bad in enumerate((RuntimeError("down"), "no json", {"intents": []}, {"intents": [{"intent": "dance", "confidence": 1}]}, f("question", sure=7000))):
            w = f"a@i9{n}.shop"
            with self.assertRaises((RuntimeError, ValueError)): go(w, bad)
            self.assertEqual((sales(w), len(C.waiting(w))), ([], 1))

    def test_work_agree_pauses_disagree_holds_and_asks(self):
        w = "a@j1.shop"; order(w); self.assertIn("I have paused", go(w, WORK, f("cancel_order", "order"))[0]["reply"])
        w = "a@j2.shop"; o = order(w); r = go(w, WORK, ASK)[0]["reply"]
        self.assertIn("go on, wait, or stop?", r); self.assertFalse(K.get(w)["paused"])
        with self.assertRaises(ValueError): O.decide(o, True)

    def test_cancel_says_what_we_cannot_do(self):
        w = "a@j3.shop"; order(w); c = f("cancel_order", "order"); r = go(w, c, c)[0]["reply"]
        self.assertIn("I cannot cancel it myself", r); self.assertIn("asked us to cancel", K.blocked(w))

    def test_a_pause_ends_only_when_both_agree(self):
        w = "a@j4.shop"; order(w); go(w, WORK, WORK); on = f("continue_work", "work")
        self.assertIn("should we go on with the work now?", go(w, on, ASK, mid="2")[0]["reply"]); self.assertTrue(K.blocked(w))
        self.assertIn("no longer paused", go(w, on, on, mid="3")[0]["reply"]); self.assertFalse(K.blocked(w))

    def test_words_that_are_not_in_the_message_prove_nothing(self):
        fake = f("pause_work", "work", quote="never written"); w = "a@j5.shop"; go(w, fake, fake); self.assertFalse(K.get(w)["paused"])
        fake = f("stop_all_contact", "our_messages", quote="never written"); w = "a@j6.shop"; self.assertTrue(go(w, fake, fake)[0]["waiting_for_owner"])

    def test_only_offers_stop_normal_messages_go_on(self):
        w = "a@j7.shop"; no = f("stop_offers", "offers"); r = go(w, no, no)[0]["reply"]
        self.assertIn("do not want offers", r); self.assertNotIn("?", r); n = len(sales(w))
        C.add(w, {"from": "sales", "kind": "offer", "text": "buy now"}); self.assertEqual(len(sales(w)), n)
        C.add(w, {"from": "sales", "text": "your order is placed"}); self.assertEqual(len(sales(w)), n + 1)

    def test_nobody_understands_we_ask_once(self):
        w, q = "a@j8.shop", f("unclear", "unclear", sure=0.3)
        self.assertIn("in other words", go(w, q, q)[0]["reply"]); self.assertNotIn("in other words", go(w, q, q, mid="2")[0]["reply"])

    def test_writer_sees_a_stop_that_the_reader_missed(self):
        w = "a@j9.shop"; r, asked, _ = go(w, ASK, STOP, writer="NO CONTACT"); self.assertTrue(r["waiting_for_owner"]); self.assertEqual(asked.count("reviewer"), 1)
        w = "a@k1.shop"; self.assertTrue(go(w, ASK, ASK, writer="NO CONTACT")[0]["reply"]); self.assertFalse(C.contact_held(w))

    def test_opt_out_and_stop_the_work_in_one_message(self):
        w = "a@k2.shop"; order(w); two = {"intents": [STOP, WORK]}
        self.assertEqual(go(w, two, two)[0]["reply"], ""); self.assertTrue(C.stopped(w)); self.assertTrue(K.get(w)["paused"])

    def test_everything_is_in_the_trace(self):
        w = "a@k3.shop"; go(w, WORK, ASK)
        t = next(t for t in map(json.loads, trace.FILE.read_text().splitlines()) if t["customer"] == w and t["step"] == "intent decided")
        self.assertEqual((t["message"], t["first"]["intents"][0]["evidence"], t["second"]["intents"][0]["intent"], t["action"]["check"]), (TEXT, "please stop this", "question", "work"))


if __name__ == "__main__":
    unittest.main()
