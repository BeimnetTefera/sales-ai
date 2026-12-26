"""The size limit. The AI is replaced by fixed words.   python3 -m unittest operator_agent.tests.test_package"""
import unittest

from operator_agent.tests.test_company import C, K, S, box, meaning, page, say
from operator_agent import model, package as P, pick


class Package(unittest.TestCase):
    def test_500_messages_small_package_and_the_right_old_one_is_found(self):
        from experiments.long_chat import chat
        old = [{"role": "user" if m["from"] == "customer" else "assistant", "content": m["text"]} for m in chat(500)]
        recent, notes, _ = P.pack(old, "What did I say we never take back?", [], [])
        self.assertEqual(len(recent), 10); self.assertIn("helmets", notes)
        self.assertLess(sum(len(m["content"]) for m in recent) + len(notes), 10 * P.ONE_OLD + 3 * P.ONE_OLD + 500)

    def test_the_checker_agent_gets_their_facts_only_for_sentences_about_their_facts(self):
        from operator_agent import checker
        told = ["Refunds above 120 dollars go to Hana.", "Helmets are never taken back.", "Your owner gave us 40% off."]
        for s in ("Based on our records, refunds above 120 dollars must go to Hana.", "- Helmets are never taken back.", "According to what you told us earlier, helmets are not returnable."):
            self.assertTrue(checker.about_their_facts(s, told), s)
        for s in ("Our owner gave you 40% off.", "Based on our records, your order is cancelled.", "We called Hana.", "Your pilot is free."):
            self.assertFalse(checker.about_their_facts(s, told), s)

    def test_their_own_approval_is_not_our_owners(self):
        from operator_agent import checker
        self.assertIsNone(checker.topic("I understand that in your shop, Hana must approve all refunds above 200 dollars."))
        for s in ("In your shop, the owner approved a refund of our price.", "We approved a refund for your shop.", "In your shop, refunds are free and the pilot is approved."):
            self.assertIsNotNone(checker.topic(s), s)

    def test_short_chat_is_unchanged(self):
        old = [{"role": "user", "content": "hi"}]; self.assertEqual(P.pack(old, "x", [], []), (old, "", "x"))

    def test_parts_lose_nothing(self):
        t = " ".join(f"Sentence number {i} is here." for i in range(900)) + " x" * 3000
        self.assertEqual("".join(P.parts(t)), t); self.assertLessEqual(max(map(len, P.parts(t))), P.PART)

    def test_stop_at_the_end_of_a_huge_letter(self):
        a = "a@pk.shop"; say(a, "hi"); real = "We sell many tools. " * 700 + "Stop the project."
        seen = []
        def ask(messages, **k):
            t = messages[0]["content"]
            if "You check a reply before" in t: out = '{"false": []}'
            elif "target is one of: our_messages" in t or "POSSIBLE INTENTS" in t: self.assertIn("Stop the project.", t); out = meaning([("stop_work", "Stop the project")])
            elif "You read the newest letter" in t: seen.append(1); out = '{"boxes": []}'
            elif "Two readers listed" in t: out = '{"missing": [], "wrong": [], "changed": [], "unclear": []}'
            elif "You are a salesperson" in t: self.assertLess(len(messages[-1]["content"]), 9000); out = "Thank you."
            else: out = '{"facts": []}'
            return {"text": out, "model": "fixed"}
        model.ask = ask
        self.assertIn("paused", page.arrive("customer_reply", a, "big", real)["reply"]); self.assertGreater(len(seen), 3); self.assertTrue(K.blocked(a))

    def test_a_book_goes_to_the_owner(self):
        self.assertTrue(page.arrive("customer_reply", "a@pl.shop", "1", "word " * 9000)["held"]); self.assertEqual(len(page.chats.message("a@pl.shop", "1")["text"]), 45000); self.assertEqual([i["ref"] for i in page.inbox.open_items("too_long") if i["customer"] == "a@pl.shop"], ["1"])  # changed 12-25: saved in the chat, not in a side file

    def test_our_promise_is_kept_apart_and_the_old_price_is_still_known(self):
        w = "a@pm.shop"; say(w, "only email me", writer="We will only email you.\nSAY PRICE")
        self.assertIn("We will only email you.", C.promised(w))
        C.add(w, *[{"from": "sales" if i % 2 else "customer", "text": f"small talk {i}"} for i in range(40)])
        self.assertEqual(S.told_price(page.earlier(w)), 500.0)


if __name__ == "__main__":
    unittest.main()
