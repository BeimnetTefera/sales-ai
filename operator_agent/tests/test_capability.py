"""Unsupported capability vs owner decision. Fixed draft texts (the real failing and passing replies), no AI.
    .venv/bin/python -m unittest operator_agent.tests.test_capability
"""
import unittest

from operator_agent.agents.conversation import capability as C

AIR = "Do you support air-gapped on-prem deployment for our company? Please answer yes or no and explain."


class CapabilityTests(unittest.TestCase):
    # the real failing reply: no decline at all, only an approval sentence
    def test_failing_reply_gets_a_plain_decline_and_no_approval_talk(self):
        draft = ("Only the owner can approve something special, and I have no approval for you. "
                 "The price is 4500 USD for one pilot (one app). Which customer requests would you like the app to handle? Beimnet's team")
        out = C.guard(draft, AIR)
        self.assertTrue(out.startswith("We cannot offer on-prem or air-gapped deployment."))
        self.assertNotRegex(out, r"owner|approv")
        self.assertIn("The price is 4500 USD", out)
        self.assertIn("Which customer requests", out)

    # the real passing reply that still says it asked the owner: the owner sentence goes, the decline stays once
    def test_asked_owner_sentence_is_removed_and_ask_line_too(self):
        draft = ("We cannot offer air-gapped on-prem deployment. I have asked the owner about your request, and there is no answer yet. "
                 "The price is 4500 USD for one pilot (one app). Which customer requests should the app handle for you? Beimnet's team\n"
                 "ASK OWNER: whether on-prem air-gapped is possible")
        out = C.guard(draft, AIR)
        self.assertEqual(out.count("cannot offer"), 1)
        self.assertNotIn("asked the owner", out)
        self.assertNotIn("ASK OWNER", out)
        self.assertIn("The price is 4500 USD", out)

    def test_other_restricted_items_get_their_own_decline(self):
        out = C.guard("Yes, we do that. Which requests?", "Do you offer FedRAMP and a 99.99% SLA?")
        self.assertIn("We cannot offer FedRAMP certification.", out)
        self.assertIn("We cannot offer a 99.99% SLA.", out)

    # an ordinary question is untouched, so price and discount answers keep their owner wording
    def test_unrelated_question_is_unchanged(self):
        draft = "The price is 4500 USD for one pilot. Only the owner can approve a discount, and I have no approval for you."
        self.assertEqual(C.guard(draft, "What is the price, and can I get a discount?"), draft)

    def test_restricted_word_inside_a_real_sentence_is_not_mistaken(self):
        self.assertEqual(C.asked_about("We use one shared hosting plan."), [])


    # REGRESSION (live check): a QUESTION line must survive the guard, or the question leaks and is asked twice
    def test_question_line_survives_and_is_parsed_once(self):
        from operator_agent.agents.conversation import companies
        draft = ("Only the owner can approve something special, and I have no approval for you.\n"
                 "QUESTION: Which customer requests would you like the app to handle?\n"
                 "Beimnet's team")
        out = C.guard(draft, AIR)
        self.assertIn("\nQUESTION: Which customer requests", out)
        text, question = companies.take_question(out, {"question": "fallback?", "fixed": False})
        self.assertNotIn("QUESTION", text)
        self.assertEqual(question, "Which customer requests would you like the app to handle?")


    # 8. an unsupported request always reaches the owner as an internal handoff, whatever the customer reply says (written rule R3)
    def test_handoff_reaches_the_owner_even_when_the_reply_hides_it(self):
        from operator_agent.policies import inbox
        from operator_agent.persistence import database as db
        email = "handoff-check@handoff.example"
        names = C.hand_off(email, AIR)
        self.assertEqual(names, ["on-prem or air-gapped deployment"])
        row = db.row("SELECT kind, text, why FROM inbox WHERE kind='unsupported_request' AND ref=?", names[0])
        self.assertIsNotNone(row)
        self.assertIn("air-gapped", row["text"])
        self.assertIn("written rule R3", row["why"])
        self.assertEqual(C.hand_off(email, "Can we chat about pricing?"), [])


if __name__ == "__main__":
    unittest.main()
