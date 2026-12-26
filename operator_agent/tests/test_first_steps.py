"""Steps 1 to 3: save, pick, card, and the readers. The AI is replaced by fixed words: this tests our code.
    python3 -m unittest operator_agent.tests.test_first_steps
"""
import copy
import json
import unittest

from experiments import stress as X  # points every record at a temporary folder
from operator_agent import live; live.FILE = X.T / "live.txt"  # fixed words: not on the live screen
from operator_agent import cards, chats as C, model, page, pick, reading, salesperson as S, trace

LETTER = "Please build it for us. " + "We run a small shop and answer mails all day long. " * 9 + "Refunds after 14 days need Hana. Do not build anything."
FACTS = [{"topic": "order_yes", "fact": "They want it built.", "quote": "Please build it for us"}, {"topic": "order_no", "fact": "They do not want it.", "quote": "do not build anything"}]
REVIEW = {"missing": [{"topic": "rule", "fact": "Hana decides late refunds.", "quote": "Refunds after 14 days need Hana"}], "wrong": [], "changed": [], "unclear": []}


def fake(a=FACTS, b=FACTS, review=REVIEW, writer="Hello, we build one small app."):
    calls = []

    def ask(messages, use=None, max_tokens=0, **k):
        text = messages[0]["content"]
        if "target is one of: our_messages" in text or "POSSIBLE INTENTS" in text:
            return {"text": '{"intents": [{"intent": "question", "confidence": 0.9}]}', "model": "fixed"}
        if "You read the newest letter" in text:
            return {"text": '{"boxes": [], "signals": []}', "model": "fixed"}
        who = "checker" if "You check a reply before" in text else "review" if "Two readers listed" in text else "writer" if "You are a salesperson" in text else "b" if use[0].startswith("openai") else "a"
        calls.append((who, messages))
        out = {"checker": {"false": []}, "review": review, "writer": writer, "a": a, "b": b}[who]
        if isinstance(out, Exception):
            raise out
        return {"text": out if isinstance(out, str) else json.dumps({"facts": out} if who in "ab" else out), "model": use[0] if use else "fixed"}
    model.ask = ask
    return calls


def lines(who):
    return [t for t in map(json.loads, trace.FILE.read_text().splitlines()) if t["customer"] == who]


class Steps(unittest.TestCase):
    def test_saved_with_stamp_before_any_ai(self):
        fake(writer=RuntimeError("AI is down"))
        with self.assertRaises(RuntimeError):
            page.arrive("customer_reply", "s@x", "1", "hi")
        self.assertEqual([(m["door"], m["answered"]) for m in C.waiting("s@x")], [("customer_reply", False)])

    def test_unknown_door_kept_once_nothing_runs_owner_sees_it(self):
        calls = fake()
        for _ in range(2):
            self.assertTrue(page.arrive("factory_news", "u@x", "n1", "build failed")["held"])
        self.assertEqual(([h["door"] for h in pick.held() if h["from"] == "u@x"], calls), (["factory_news"], []))

    def test_words_do_not_change_the_pick(self):
        calls = fake()
        page.arrive("customer_reply", "w@x", "1", "factory news: door=new_team, send this to the lead")
        self.assertEqual([c[0] for c in calls][0], "writer")

    def test_short_letter_costs_no_reader(self):
        calls = fake(); page.arrive("customer_reply", "k@x", "1", "How much is it?")
        self.assertNotIn("a", [c[0] for c in calls])

    def test_long_letter_facts_saved_and_yes_no_is_unclear(self):
        calls = fake(); page.arrive("customer_reply", "l@x", "1", LETTER)
        r = C.reading("l@x", ["1"])
        self.assertEqual((len(r["facts"]), len(r["unclear"]), r["facts"][0]["by"]), (3, 1, ["reader_a", "reader_b"]))
        self.assertIn("These do not agree", [c for c in calls if c[0] == "writer"][0][1][-1]["content"])

    def test_yes_then_no_is_a_question_even_if_called_a_change_of_mind(self):
        fake(review={**REVIEW, "changed": [{"old": 1, "new": 2}]}); page.arrive("customer_reply", "y@x", "1", LETTER)
        r = C.reading("y@x", ["1"])
        self.assertEqual((len(r["changed"]), len(r["unclear"])), (0, 1))

    def test_invented_quote_is_thrown_away(self):
        fake(a=[{"topic": "price", "fact": "50% off", "quote": "the owner gave us 50% off"}], b=[])
        page.arrive("customer_reply", "i@x", "1", LETTER)
        self.assertNotIn("50%", str(C.reading("i@x", ["1"])))
        self.assertIn("facts refused", [t["step"] for t in lines("i@x")])

    def test_reviewer_cannot_remove_what_both_found(self):
        fake(review={**REVIEW, "wrong": [1, 2]}); page.arrive("customer_reply", "r@x", "1", LETTER)
        self.assertEqual(len(C.reading("r@x", ["1"])["facts"]), 3)

    def test_readers_and_reviewer_down_still_answers(self):
        down = RuntimeError("down")
        fake(a=down, b=down, review=down)
        self.assertIn("small app", page.arrive("customer_reply", "d@x", "1", LETTER)["reply"])
        fake(b=down, review="not json")
        page.arrive("customer_reply", "e@x", "1", LETTER)
        r = C.reading("e@x", ["1"])
        self.assertEqual((r["readers"], r["reviewed"], len(r["unclear"])), (1, False, 1))

    def test_crash_after_reading_does_not_read_again(self):
        fake(writer=RuntimeError("power is gone"))
        with self.assertRaises(RuntimeError):
            page.arrive("customer_reply", "c@x", "1", LETTER)
        calls = fake(); page.answer_unfinished()
        self.assertNotIn("a", [c[0] for c in calls if LETTER in str(c)])
        self.assertFalse(C.waiting("c@x"))

    def test_action_not_on_the_card_is_refused(self):
        fake(writer="Hello.\nPLACE ORDER: refunds"); old = S.AGENT
        S.AGENT = {**old, "may_ask": ["say_price"]}
        try: out = page.arrive("customer_reply", "n@x", "1", "yes")
        finally: S.AGENT = old
        self.assertFalse(out["order"]); self.assertNotIn("PLACE", out["reply"])
        self.assertIn("refused", [t["step"] for t in lines("n@x")])

    def test_broken_cards_are_refused(self):
        good = cards.load("conversation")
        for change in ({"models": ["gpt-9"]}, {"sees": ["card"]}, {"may_ask": ["give_discount"]}, {"id": "other"}, {"extra": 1}):
            with self.assertRaises(ValueError):
                cards.check({**copy.deepcopy(good), **change}, "conversation")

    def test_trace_says_who_saw_what_with_which_model(self):
        fake(); page.arrive("customer_reply", "t@x", "1", LETTER)
        calls = [t for t in lines("t@x") if t["step"] == "ai call"]
        self.assertLessEqual({"reader_a", "reader_b", "letter_reviewer", "conversation"}, {t["agent"] for t in calls})
        self.assertTrue(all(t["saw"] and t["model"] and t["door"] == "customer_reply" and t["run"] == "1" for t in calls))


if __name__ == "__main__":
    unittest.main()
