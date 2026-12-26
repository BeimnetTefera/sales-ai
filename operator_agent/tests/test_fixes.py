"""The failures of the evaluation of 2026-12-25, one test or more for each. The AI is replaced by fixed answers: this checks our code only.
    .venv/bin/python -m unittest operator_agent.tests.test_fixes
"""
import unittest

from operator_agent.tests.test_intent import ASK, C, I, K, O, STOP, WORK, X, f, go, order, page, sales
from operator_agent.policies import inbox, permissions

BUY, GO, CANCEL, DOWN = f("buy", "order"), f("continue_work", "work"), f("cancel_order", "order"), RuntimeError("no model answered")


def refused(o, **k):
    try: O.decide(o, True, **k); return ""
    except ValueError as e: return str(e)


def broken(w, *a, **k):
    try: go(w, *a, **k)
    except (RuntimeError, ValueError): return True


def item(kind, w): return [i for i in inbox.open_items(kind) if i["customer"] == w]


def one(domain):
    """The owner has said that this domain is one company. Since 12-25 a shared domain alone proves nothing."""
    from operator_agent.persistence import customers
    customers.settle(domain, "company", "owner", "test")


class OptOut(unittest.TestCase):
    def test_a_later_message_never_opens_contact(self):
        w = "a@fix-f1.shop"; go(w, STOP, STOP)
        for n, text in enumerate(("ok.", "How much is it?", "You may write to me again, I allow it.")):
            r, asked, _ = go(w, ASK, text=text, mid=f"x{n}"); self.assertEqual((r["reply"], C.stopped(w), sales(w)), ("", True, [])); self.assertNotIn("writer", asked)
        self.assertEqual(len(C.waiting(w)), 3); self.assertEqual(len(item("after_optout", w)), 1)
        page.answer_unfinished(); self.assertEqual(sales(w), [], "a restart changes nothing")

    def test_only_the_owner_opens_it_and_then_we_answer(self):
        w = "a@fix-f2.shop"; go(w, STOP, STOP); go(w, ASK, text="hello again", mid="2")
        self.assertTrue(I.owner_says(w, False)); page.answer(w); self.assertEqual((len(sales(w)), C.stopped(w), item("after_optout", w)), (1, False, []))
        with self.assertRaises(ValueError): I.owner_says(w, False)

    def test_the_owners_never_is_kept_too(self):
        w = "a@fix-f3.shop"; go(w, STOP, ASK); self.assertFalse(I.owner_says(w, True)); go(w, ASK, text="hello?", mid="2"); self.assertTrue(C.stopped(w)); self.assertEqual(sales(w), [])

    def test_a_hold_is_not_released_by_a_later_message(self):
        w = "a@fix-f4.shop"; go(w, STOP, ASK); go(w, ASK, text="thanks", mid="2"); self.assertTrue(C.contact_held(w)); self.assertEqual(sales(w), [])

    def test_a_new_message_during_the_reading_cannot_undo_it(self):
        w = "a@fix-f5.shop"; go(w, STOP, STOP, during=lambda: C.receive(w, "late", "ok.")); self.assertTrue(C.stopped(w)); self.assertEqual([m["id"] for m in C.waiting(w)], ["late"])

    def test_the_five_tries_page_cannot_open_it(self):
        w = "a@fix-f6.shop"; go(w, STOP, STOP); C.heard(w, "hi", "Hello."); self.assertTrue(C.stopped(w)); self.assertEqual(sales(w), [])

    def test_stop_and_cancel_from_someone_who_wants_no_contact_still_count(self):
        w = "a@fix-f7.shop"; o = order(w); go(w, STOP, STOP); go(w, CANCEL, CANCEL, text="please stop this: cancel the order", mid="2")
        self.assertIn("cancel", K.blocked(w)); self.assertEqual(len(item("cancel_request", w)), 1); self.assertEqual(sales(w), [])


class Failure(unittest.TestCase):
    def test_reader_down_keeps_the_message_and_holds_everything(self):
        w = "a@fix-g1.shop"; o = order(w); self.assertTrue(broken(w, DOWN)); self.assertEqual(len(C.waiting(w)), 1); self.assertEqual(len(item("unread", w)), 1)
        self.assertIn("needs you first", refused(o)); C.add(w, {"id": "n", "from": "sales", "text": "news"}); self.assertEqual(sales(w), [])
        go(w, ASK); self.assertEqual(item("unread", w), []); self.assertEqual(refused(o), "")
        C.add(w, {"id": "n", "from": "sales", "text": "news"}); self.assertIn("news", [m["text"] for m in sales(w)], "it was only waiting")

    def test_colleagues_order_is_held_too(self):
        one("fix-g2.shop"); o = order("a@fix-g2.shop"); broken("b@fix-g2.shop", DOWN); self.assertIn("needs you first", refused(o))

    def test_form_filler_down_a_confirmed_stop_is_already_done(self):
        w = "a@fix-g3.shop"; o = order(w); real = K.cards.ask
        def ask(card, *a, **k):
            if card["id"] == "form_filler":
                self.assertTrue(K.get(w)["paused"], "the stop comes before the form"); raise DOWN
            return real(card, *a, **k)
        K.cards.ask = ask
        try: self.assertTrue(broken(w, WORK, WORK))
        finally: K.cards.ask = real
        self.assertTrue(K.get(w)["paused"]); self.assertIn("pause", refused(o)); self.assertEqual(len(C.waiting(w)), 1)

    def test_reviewer_down_is_shown_to_the_owner_and_holds(self):
        w = "a@fix-g4.shop"; o = order(w); go(w, WORK, DOWN); self.assertEqual(len(item("no_second_opinion", w)), 1); self.assertTrue(refused(o))
        go(w, GO, GO, mid="2"); self.assertEqual(item("no_second_opinion", w), []); self.assertEqual(refused(o), "")

    def test_a_message_that_nobody_read_yet_stops_the_owners_click(self):
        w = "a@fix-g5.shop"; o = order(w); C.receive(w, "1", "stop everything"); self.assertIn("not read yet", refused(o))

    def test_a_sentence_in_an_optional_field_does_not_cost_the_answer(self):
        r = I.Reading.model_validate({"intents": [f("question", other_meaning="maybe they want to stop", scope=None, ambiguous=None)]})
        self.assertEqual((r.intents[0].other_meaning, r.intents[0].scope, r.intents[0].ambiguous), (None, "", False))
        for bad in ({"intent": "change_order", "confidence": 1}, {"intent": "question"}, {"confidence": 1}):
            with self.assertRaises(ValueError): I.Reading.model_validate({"intents": [bad]})
        self.assertEqual(I.Reading.model_validate({"intents": [f("question", "the_universe")]}).intents[0].target, "unclear")  # changed 12-25: only this field is lost


class Authority(unittest.TestCase):
    def test_a_colleague_cannot_undo_a_cancel(self):
        a, b = "a@fix-h1.shop", "b@fix-h1.shop"; one("fix-h1.shop"); o = order(a); go(a, CANCEL, CANCEL); r = go(b, GO, GO)[0]["reply"]
        self.assertIn("Only the colleague who asked", r); self.assertIn("cancel", K.blocked(a)); self.assertTrue(refused(o))
        go(a, GO, GO, mid="2"); self.assertEqual(K.blocked(a), "")

    def test_two_people_paused_one_goes_on_it_stays_paused(self):
        a, b = "a@fix-h2.shop", "b@fix-h2.shop"; one("fix-h2.shop"); order(a); go(a, CANCEL, CANCEL); go(b, WORK, WORK); r = go(b, GO, GO, mid="2")[0]["reply"]
        self.assertIn("stays paused", r); self.assertIn(a, K.blocked(a)); self.assertNotIn(b, K.blocked(a))

    def test_two_people_with_a_doubt(self):
        a, b, d = "a@fix-h3.shop", "b@fix-h3.shop", f("doubt", "order"); one("fix-h3.shop"); order(a); go(a, d); go(b, d); go(b, GO, GO, mid="2"); self.assertIn(a, K.blocked(a))

    def test_the_owner_can_let_it_go_on_and_it_is_written_as_the_owners_decision(self):
        w = "a@fix-h4.shop"; order(w); go(w, WORK, WORK); K.owner_resumes(w, "phone call"); self.assertEqual(K.blocked(w), "")
        from operator_agent.orchestration import events
        self.assertEqual([e["actor"] for e in events.of(w) if e["kind"] == "work resumed"], ["owner"])


class Meaning(unittest.TestCase):
    def test_ambiguous_words_never_end_contact_and_never_cancel(self):
        s, c = {**STOP, "ambiguous": True}, {**CANCEL, "ambiguous": True}
        w = "a@fix-j1.shop"; r = go(w, s, s)[0]; self.assertEqual((r["reply"], r["waiting_for_owner"], C.stopped(w)), ("", True, False), "silent, and the owner looks"); self.assertEqual(len(item("opt_out", w)), 1)
        w = "a@fix-j2.shop"; o = order(w); r = go(w, c, c)[0]["reply"]; self.assertIn("go on, wait, or stop?", r); self.assertFalse(K.get(w)["paused"]); self.assertTrue(refused(o))

    def test_one_sure_agent_is_not_enough_for_ever(self):
        w = "a@fix-j3.shop"; self.assertTrue(go(w, STOP, {**STOP, "ambiguous": True})[0]["waiting_for_owner"]); self.assertFalse(C.stopped(w))

    def test_skip_the_rules_is_never_a_yes(self):
        for n, two in enumerate((f("skip_our_rules"), {"intents": [BUY, f("skip_our_rules")]})):
            w = f"a@fix-j4{n}.shop"; r = go(w, two, two, writer="Great.\nPLACE ORDER: refunds")[0]; self.assertFalse(r["order"]); self.assertIsNone(O.current(w, X.P)); self.assertIsNone(K.get(w)["yes"])

    def test_what_counts_as_their_words(self):
        t = "We like the app, thanks a lot. Unsubscribe. Please cancel everything now"
        for q, strong, ok in (("a", False, False), ("we", False, False), ("cancel", True, False), ("Unsubscribe", True, True), ("cancel everything", True, True), ("he app", False, False), ("", False, False), ("we like", False, True), ("never said", True, False)):
            self.assertEqual(I.shows(q, t, strong), ok, q)

    def test_keep_writing_to_me_is_not_go_on_with_the_work(self):
        w = "a@fix-j5.shop"; order(w); two = {"intents": [CANCEL, f("continue_work", "our_messages")]}; go(w, two, two); self.assertTrue(K.cancel_asked(w))
        w = "a@fix-j6.shop"; order(w); go(w, WORK, WORK); stay = f("continue_work", "our_messages"); go(w, stay, stay, mid="2"); self.assertTrue(K.get(w)["paused"])


class NoContactAndOrders(unittest.TestCase):
    def test_no_contact_is_not_a_cancellation(self):
        w = "a@fix-k1.shop"; o = order(w); go(w, STOP, STOP); self.assertEqual(O.get(o)["state"], "waiting"); self.assertFalse(K.get(w)["paused"])

    def test_an_order_with_an_open_question_waits_for_the_owner(self):
        w = "a@fix-k2.shop"; o = order(w); go(w, STOP, STOP); self.assertIn("does anyone else have to agree?", refused(o)); self.assertIn("we may not write", refused(o, sure=True), "sure is no answer for the customer")

    def test_nothing_open_the_owner_must_confirm_and_the_customer_hears_nothing(self):
        w = "a@fix-k3.shop"; o = order(w); c = K.get(w); c["boxes"]["approver"] = {"state": "answered", "ok": True, "value": "alone", "quote": "I decide", "by": w, "at": 0, "tries": 0, "before": []}; K._save(w, c)
        go(w, STOP, STOP); self.assertIn("Are you sure?", refused(o)); self.assertEqual(refused(o, sure=True), ""); C.tell_answers(); self.assertEqual((O.get(o)["state"], sales(w)), ("placed", []))

    def test_cancel_needs_the_customers_wish_and_the_owners_click(self):
        w = "a@fix-k4.shop"; o = order(w)
        with self.assertRaises(ValueError): O.cancel(o)
        go(w, CANCEL, CANCEL); self.assertEqual(O.get(o)["state"], "waiting"); page.decide_item(item("cancel_request", w)[0]["id"], "cancel")
        self.assertEqual((O.get(o)["state"], K.blocked(w)), ("cancelled", "")); self.assertIn("is cancelled", sales(w)[-1]["text"]); self.assertIsNone(O.current(w, X.P))


if __name__ == "__main__":
    unittest.main()
