"""The four failures the second independent evaluation found on 2026-12-25: a changed wish did not reach the factory, "saved" was said when it was not, one owner button
let an old approval through, and two AIs that agreed on "no more messages" were never checked. The AI is replaced by fixed answers. The factory is the practice factory: we read what it really got.
    python3 -m unittest operator_agent.tests.test_four_failures
"""
import json
import subprocess
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from operator_agent.tests.test_reliability import (C, F, K, M, O, P, Base, I, ai, at_factory, cancel, client, customers, db, enforcement, events, inbox, item, items, lead, offline, old_records, outreach, page,
                                                   permissions, real_status, real_submit, say, sent, stop, wish)
from operator_agent.policies import enforcement as gate

REFUNDS, WARRANTY = "The app must handle refund requests.", "The app must handle warranty claims, not refunds."
LONG = "Hello. " + "We sell lamps and shades. " * 1700


def box(name, value, quote, versus="new", state="answered"): return {"box": name, "value": value, "quote": quote, "state": state, "versus": versus}
def tell(who, text, *boxes, **more): return say(who, text, form={"boxes": list(boxes)}, **more)
def change(who, text=WARRANTY, value="warranty claims, not refunds", **more): return tell(who, text, box("need", value, text.rstrip("."), "replaces"), **more)
def got(oid): return [v["request_text"] for k, v in (json.loads(F.FILE.read_text()) if F.FILE.exists() else {}).items() if k.startswith(f"{P}-{oid}")]
def back(): client.submit_order, client.order_status = real_submit, real_status; O.resume(); M.heartbeat(); O.resume()


class Four(Base):
    def order(self, who):
        """An order that says what the form says."""
        tell(who, REFUNDS, box("need", "refund requests", REFUNDS.rstrip("."))); self.assertTrue(O.place(who, P, "refund requests", K.answers(who))); return O.current(who, P)["id"]

    def approved_offline(self, who):
        oid = self.order(who); client.submit_order = offline; O.decide(oid, True); self.assertEqual(O.get(oid)["state"], "sending"); return oid


class RequirementChange(Four):
    def test_without_a_change_the_normal_way_works(self):
        w = "a@f10.shop"; oid = self.order(w); O.decide(oid, True); o = O.get(oid)
        self.assertEqual((o["state"], o["version"], o["approved_version"], o["sent_version"]), ("placed", 1, 1, 1)); self.assertEqual(got(oid), [O.version(oid, 1)["text"]]); self.assertIn("refund", got(oid)[0])

    def test_a_change_after_the_approval_ends_it(self):
        w = "a@f11.shop"; oid = self.approved_offline(w); old = O.get(oid); r = change(w)
        o = O.get(oid); self.assertEqual((o["state"], o["version"], o["approved_for"], o["approved_version"]), ("waiting", 2, None, None)); back(); self.assertEqual(got(oid), [], "the old yes sends nothing")
        text = item("order_blocked", w)[0]["text"]; self.assertIn("refund", text); self.assertIn("warranty", text, "the owner sees both")
        self.assertIn("waits for our owner's approval again", r["reply"]); self.assertEqual(O.version(oid, 1)["text"], old["wants"], "the old version is still there")
        O.decide(oid, True); self.assertEqual(got(oid), [O.version(oid, 2)["text"]]); self.assertTrue(got(oid)[0].startswith("warranty claims")); self.assertEqual(O.get(oid)["sent_version"], 2)

    def test_a_change_before_the_approval(self):
        w = "a@f12.shop"; oid = self.order(w); change(w); self.assertEqual((O.get(oid)["state"], O.get(oid)["version"]), ("waiting", 2)); O.decide(oid, True); self.assertEqual(len(got(oid)), 1); self.assertTrue(got(oid)[0].startswith("warranty claims"))

    def test_the_owners_yes_counts_only_for_the_version_on_the_screen(self):
        w = "a@f13.shop"; oid = self.order(w); change(w)
        with self.assertRaises(ValueError) as e: O.decide(oid, True, seen=1)
        self.assertIn("changed what they want", str(e.exception)); self.assertEqual((O.get(oid)["state"], got(oid)), ("waiting", [])); O.decide(oid, True, seen=2); self.assertEqual(len(got(oid)), 1)

    def test_two_changes_close_together(self):
        w = "a@f14.shop"; oid = self.approved_offline(w); a = {"boxes": [box("need", "exchanges", "We need exchanges", "replaces")]}; b = {"boxes": [box("need", "repairs", "No, we need repairs", "replaces")]}
        plain = {"intents": [wish("information", "nothing", "need")]}
        ai(reader=plain, reviewer=plain, form=lambda t: b if "No, we need repairs" in t.rsplit("THE NEWEST LETTER", 1)[-1] else a)
        ts = [threading.Thread(target=page.arrive, args=("customer_reply", w, m, t)) for m, t in (("m1", "We need exchanges"), ("m2", "No, we need repairs"))]
        ts[0].start(); time.sleep(0.05); ts[1].start(); [t.join() for t in ts]; back()
        n = O.get(oid)["version"]; self.assertEqual([v["version"] for v in O.versions(oid)], list(range(1, n + 1))); self.assertTrue(O.get(oid)["wants"].startswith("repairs"), O.get(oid)["wants"]); self.assertEqual(got(oid), [])
        for old in range(1, n): self.assertRaises(ValueError, O.decide, oid, True, False, old)
        O.decide(oid, True, seen=n); self.assertTrue(got(oid)[0].startswith("repairs")); self.assertEqual(len(got(oid)), 1)

    def test_change_and_approval_at_the_same_moment(self):
        """Whoever is first: the factory gets the version the owner said yes to, or nothing."""
        for n in range(8):
            w = f"a@f15{n}.shop"; oid = self.order(w); seen = []
            plain = {"intents": [wish("information", "nothing", WARRANTY)]}; ai(reader=plain, reviewer=plain, form={"boxes": [box("need", "warranty claims", WARRANTY.rstrip("."), "replaces")]})
            def yes():
                time.sleep(n * 0.01)
                try: O.decide(oid, True, seen=1); seen.append(1)
                except ValueError: pass
            ts = [threading.Thread(target=yes), threading.Thread(target=page.arrive, args=("customer_reply", w, "m1", WARRANTY))]; [t.start() for t in ts]; [t.join() for t in ts]; O.resume()
            self.assertTrue(got(oid) == [] or got(oid) == [O.version(oid, 1)["text"]] and seen, (n, got(oid), seen))
            if got(oid): self.assertEqual(len(item("late_change", w)) + len(item("late_stop", w)), 1, "too late: the owner knows"); self.assertFalse(any("I have changed order" in t for t in sent(w)))
            else: self.assertEqual(O.get(oid)["state"], "waiting")

    def test_a_message_that_is_understood_but_not_in_the_form_yet_holds_the_order(self):
        w = "a@f16.shop"; oid = self.approved_offline(w); during = []
        plain = {"intents": [wish("information", "nothing", WARRANTY)]}
        def form(_): client.submit_order = real_submit; O.resume(); during.append((got(oid), O.get(oid)["state"])); return {"boxes": [box("need", "warranty", WARRANTY.rstrip("."), "replaces")]}
        ai(reader=plain, reviewer=plain, form=form); page.arrive("customer_reply", w, "m1", WARRANTY); self.assertEqual(during, [([], "sending")]); back(); self.assertEqual(got(oid), [])

    def test_the_writer_hears_what_the_form_filler_missed(self):
        w = "a@f17.shop"; oid = self.approved_offline(w); tell(w, WARRANTY, writer="Thank you.\nCUSTOMER SAID: The app must handle warranty claims."); back()
        self.assertEqual((O.get(oid)["version"], got(oid)), (2, [])); self.assertIn("warranty", O.get(oid)["wants"])

    def test_the_writer_repeats_the_old_wish_after_small_talk(self):
        w = "a@f1i.shop"; oid = self.approved_offline(w); tell(w, "Two of us were sick this week.", writer="Get well soon.\nCUSTOMER SAID: The company needs an app for refund requests."); self.assertEqual((O.get(oid)["version"], O.get(oid)["state"]), (1, "sending"))
        change(w, writer="Noted.\nCUSTOMER SAID: The app must handle warranty claims."); self.assertEqual(O.get(oid)["version"], 2, "one message, one new version")

    def test_a_shop_rule_is_a_requirement_and_small_talk_is_not(self):
        w = "a@f18.shop"; oid = self.approved_offline(w); tell(w, "Thank you, see you soon!"); tell(w, "Our budget is 900 dollars.", box("budget", "900", "budget is 900")); self.assertEqual(O.get(oid)["version"], 1)
        tell(w, "We never refund gift cards.", box("rule: gift cards", "no refund", "never refund gift cards")); self.assertEqual((O.get(oid)["version"], O.get(oid)["state"]), (2, "waiting")); self.assertIn("gift cards: no refund", O.get(oid)["wants"])

    def test_someone_we_may_not_write_to_can_still_change_it(self):
        w = "a@f19.shop"; oid = self.approved_offline(w); tell(w, "I decide alone.", {**box("approver", "just me", "I decide alone"), "ok": True}); t = WARRANTY + " And never write to me again."
        say(w, t, wish("information", "nothing", WARRANTY), wish("stop_all_contact", "our_messages", "never write to me again."), form={"boxes": [box("need", "warranty claims", WARRANTY.rstrip("."), "replaces")]})
        self.assertEqual((O.get(oid)["version"], C.stopped(w), len(sent(w))), (2, True, 2)); back(); self.assertEqual(got(oid), []); O.decide(oid, True, sure=True); self.assertTrue(got(oid)[0].startswith("warranty"))

    def test_a_cancellation_is_not_a_new_wish(self):
        """The real form filler wrote need = "cancel the order"."""
        w = "a@f1h.shop"; oid = self.approved_offline(w); t = "Please drop our order."; r = say(w, t, wish("cancel_order", "order", "Please drop our order"), form={"boxes": [box("need", "cancel the order", "drop our order", "replaces")]})
        self.assertEqual((O.get(oid)["version"], K.get(w)["boxes"]["need"]["value"], O.get(oid)["state"]), (1, "refund requests", "waiting")); self.assertNotIn("changed order", r["reply"])
        t = "Stop the refund app. Build one for warranty claims."; say(w, t, wish("pause_work", "work", "Stop the refund app."), form={"boxes": [box("need", "warranty claims", "Build one for warranty claims", "replaces")]}); self.assertTrue(O.get(oid)["wants"].startswith("warranty"), "a real change next to a stop still counts")

    def test_too_late_is_said_honestly(self):
        w = "a@f1a.shop"; oid = self.order(w); O.decide(oid, True); r = change(w)["reply"]; self.assertIn("already at our factory with the earlier version", r); self.assertEqual(len(item("late_change", w)), 1); self.assertEqual(got(oid), [O.version(oid, 1)["text"]])

    def test_a_new_build_uses_the_new_wish_only_after_a_new_yes(self):
        w = "a@f1b.shop"; oid = self.order(w); O.decide(oid, True); change(w); O._set(oid, factory_state="failed"); O.build_again(oid, True)
        self.assertEqual((O.get(oid)["state"], len(got(oid))), ("waiting", 1)); O.decide(oid, True, seen=2); self.assertEqual([t.startswith("warranty") for t in got(oid)], [False, True])

    def test_the_factory_did_not_answer_and_then_they_change_it(self):
        w = "a@f1c.shop"; oid = self.order(w)
        def lost(**k): real_submit(**k); raise TimeoutError("no answer")
        client.submit_order = lost; O.decide(oid, True); client.order_status = offline; change(w); client.submit_order = real_submit
        self.assertRaises(ValueError, O.decide, oid, True); client.order_status = real_status
        self.assertRaises(ValueError, O.decide, oid, True); self.assertEqual(O.get(oid)["state"], "placed", "we asked, and it has the first version"); C.tell_answers()
        self.assertEqual((len(got(oid)), len(item("late_stop", w))), (1, 1)); self.assertTrue(any("before your last change" in t for t in sent(w))); self.assertFalse(any("Good news" in t for t in sent(w)))

    def test_the_text_that_goes_out_must_be_the_approved_one(self):
        w = "a@f1d.shop"; oid = self.approved_offline(w); o = O.get(oid); db.run("UPDATE orders SET wants='something else' WHERE id=?", oid); db.run("UPDATE orders SET approved_for=? WHERE id=?", O.fingerprint(O.get(oid)), oid)
        back(); self.assertEqual(got(oid), [], "even with a matching fingerprint")
        for sql in ("UPDATE order_versions SET text='x' WHERE order_id=?", "DELETE FROM order_versions WHERE order_id=?"): self.assertRaises(Exception, db.run, sql, oid)
        self.assertRaises(Exception, db.run, "INSERT OR REPLACE INTO order_versions VALUES (?,1,'x','x','[]','{}','[]','x',0)", oid); self.assertEqual(O.version(oid, 1)["text"], o["wants"])

    def test_colleagues_who_disagree_stop_it(self):
        a, b = "a@f1e.shop", "b@f1e.shop"; customers.settle("f1e.shop", "company", "owner", "t"); oid = self.approved_offline(a); change(b); self.assertEqual((O.get(oid)["state"], O.get(oid)["version"]), ("waiting", 1)); self.assertRaises(ValueError, O.decide, oid, True)
        tell(a, "Yes, warranty claims.", {**box("need", "warranty claims, not refunds", "warranty claims", "replaces"), "agreed": True}); self.assertEqual(O.get(oid)["version"], 2); back(); self.assertEqual(got(oid), []); O.decide(oid, True); self.assertTrue(got(oid)[0].startswith("warranty"))

    def test_old_records_get_versions_and_the_newest_wish(self):
        w, x = "a@f1f.shop", "a@f1g.shop"; oid = self.approved_offline(w); other = self.approved_offline(x)
        with db.tx(): c = K.get(w); c["boxes"]["need"]["value"] = "warranty claims"; K._save(w, c)  # what the old program did: only the form
        db.run("DROP TRIGGER versions_no_delete"); db.run("DELETE FROM order_versions"); db.run("UPDATE orders SET version=1, approved_version=NULL, sent_version=NULL")
        with db.tx(): old_records.version_3()
        db.conn().executescript(db.SCHEMA); self.assertEqual((O.get(oid)["state"], O.get(oid)["version"]), ("waiting", 2)); self.assertIn("warranty", O.get(oid)["wants"])
        self.assertEqual((O.get(other)["state"], O.get(other)["approved_version"]), ("sending", 1), "nothing changed here: the approval stays"); back(); self.assertEqual((got(oid), len(got(other))), ([], 1))


class Http(Four):
    @classmethod
    def setUpClass(cls): cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), page.Page); page.PORT = cls.srv.server_port; threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
    @classmethod
    def tearDownClass(cls): cls.srv.shutdown(); cls.srv.server_close()

    def post(self, path, **body):
        r = urllib.request.Request(f"http://127.0.0.1:{page.PORT}{path}", json.dumps(body).encode(), {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=60) as a: return a.status, json.loads(a.read())
        except urllib.error.HTTPError as e: return e.code, json.loads(e.read())

    def click(self, kind, who, action, **more): return self.post("/item", id=item(kind, who)[0]["id"], action=action, **more)


class Saved(Http):
    def tearDown(self): db.run("DROP TRIGGER IF EXISTS disk"); super().tearDown()

    def test_saved_means_it_is_in_the_database(self):
        w = "a@f20.shop"; code, a = self.post("/say", customer=w, message="Hello", message_id="m1"); self.assertEqual((code, a["saved"], C.message(w, "m1")["text"]), (200, True, "Hello"))
        code, a = self.post("/say", customer=w, message="Hello", message_id="m1"); self.assertEqual((code, a["saved"], a.get("duplicate"), len([m for m in C.everything(w) if m["from"] == "customer"])), (200, True, True, 1))

    def test_a_cancellation_that_could_not_be_saved_is_never_called_saved(self):
        w = "a@f21.shop"; oid = self.order(w); n = len(C.everything(w)); before = events.since(0)[-1]["n"]
        out = {"intents": [wish("cancel_order", "order", "Cancel our order!")]}; asked = []
        ai(reader=lambda t: asked.append(1) or out, reviewer=out)
        db.run("CREATE TRIGGER disk BEFORE UPDATE ON chats BEGIN SELECT RAISE(ABORT,'disk I/O error'); END")
        code, a = self.post("/say", customer=w, message="Cancel our order!", message_id="d1")
        self.assertEqual((code, a["saved"], a["message_id"]), (503, False, "d1")); self.assertIn("NOT saved", a["error"]); self.assertEqual((len(C.everything(w)), asked, [e for e in events.since(before)]), (n, [], []), "nothing at all came from it")
        db.run("DROP TRIGGER disk"); code, a = self.post("/say", customer=w, message="Cancel our order!", message_id="d1"); self.assertEqual((code, a["saved"]), (200, True)); self.assertEqual(len(item("cancel_request", w)), 1); self.assertRaises(ValueError, O.decide, oid, True)

    def test_saved_but_the_answer_failed(self):
        w = "a@f22.shop"; ai(reader=RuntimeError("quota")); code, a = self.post("/say", customer=w, message="Cancel it", message_id="m1"); self.assertEqual((code, a["saved"], a["reply"]), (200, True, "")); self.assertEqual((C.message(w, "m1")["text"], len(item("unread", w))), ("Cancel it", 1))

    def test_a_used_number_with_other_words_is_not_swallowed(self):
        w = "a@f23.shop"; self.post("/say", customer=w, message="Hello", message_id="m1"); code, a = self.post("/say", customer=w, message="Cancel our order!", message_id="m1"); self.assertEqual((code, a["saved"]), (503, False)); self.assertIn("new number", a["error"])

    def test_locked_database(self):
        w = "a@f24.shop"; customers.ensure(w); real = page.arrive
        def locked(*a): raise db.sqlite3.OperationalError("database is locked")
        old, C.receive = C.receive, locked
        try: code, a = self.post("/say", customer=w, message="Cancel", message_id="m1")
        finally: C.receive = old
        self.assertEqual((code, a["saved"], C.message(w, "m1")), (503, False, None))

    def test_the_same_message_ten_times_at_once(self):
        w = "a@f25.shop"; ai(); out = []; ts = [threading.Thread(target=lambda: out.append(self.post("/say", customer=w, message="Hello", message_id="m1"))) for _ in range(10)]; [t.start() for t in ts]; [t.join() for t in ts]
        self.assertTrue(all(c == 200 and a["saved"] for c, a in out)); self.assertEqual((len([m for m in C.everything(w) if m["from"] == "customer"]), len(sent(w))), (1, 1))

    def crash(self, where):
        """Another process takes the message and dies: before or after the save."""
        w = f"a@f26{where}.shop"
        code = f"""
import os, sys
from operator_agent.persistence import database as db, chats
from operator_agent.orchestration import doors
from pathlib import Path
db.FILE = Path({str(db.FILE)!r})
if {where!r} == "before":
    from operator_agent.orchestration import events
    events.record = lambda *a, **k: os._exit(9)
else:
    doors.answer = lambda *a, **k: os._exit(9)
doors.arrive("customer_reply", {w!r}, "c1", "Please cancel the order.")
"""
        self.assertEqual(subprocess.run([sys.executable, "-c", code], cwd=page.HTML.parents[1], capture_output=True, timeout=90).returncode, 9); return w

    def test_crash_after_the_save(self):
        w = self.crash("after"); self.assertEqual([m["text"] for m in C.waiting(w)], ["Please cancel the order."]); out = {"intents": [wish("cancel_order", "order", "Please cancel the order.")]}; ai(reader=out, reviewer=out)
        code, a = self.post("/say", customer=w, message="Please cancel the order.", message_id="c1"); self.assertEqual((code, a["saved"]), (200, True)); page.answer_unfinished()
        self.assertEqual(len([m for m in C.everything(w) if m["from"] == "customer"]), 1); self.assertTrue(K.get(w)["paused"], "the cancellation is not lost")

    def test_crash_before_the_save(self):
        w = self.crash("before"); self.assertIsNone(C.message(w, "c1")); self.assertEqual(C.everything(w), []); cancel_ = {"intents": [wish("cancel_order", "order", "Please cancel the order.")]}; ai(reader=cancel_, reviewer=cancel_)
        self.assertEqual(self.post("/say", customer=w, message="Please cancel the order.", message_id="c1")[1]["saved"], True); self.assertEqual(len(C.everything(w)) > 0, True)

    def test_picking_a_reply_saves_all_or_nothing(self):
        w = "a@f27.shop"; customers.ensure(w); db.run("CREATE TRIGGER disk BEFORE INSERT ON chats BEGIN SELECT RAISE(ABORT,'disk I/O error'); END")
        code, _ = self.post("/pick", customer=w, message="We want it", reply="Great.", order="refunds"); self.assertEqual((code, O.current(w, P)), (400, None)); db.run("DROP TRIGGER disk")
        self.post("/pick", customer=w, message="Never write again", reply="", order=None); self.assertEqual(([m["text"] for m in C.everything(w)], permissions.closed(w), len(item("opt_out", w))), (["Never write again"], "held", 1))


class OwnerButtons(Http):
    def long(self, who, first="Please cancel our order at once. "): self.assertTrue(self.post("/say", customer=who, message=first + LONG, message_id="L1")[1]["held"])

    def test_the_approval_ends_when_the_long_message_arrives(self):
        w = "a@f30.shop"; oid = self.approved_offline(w); self.long(w); self.assertEqual((O.get(oid)["state"], O.get(oid)["approved_for"]), ("waiting", None))

    def test_every_button_leaves_the_order_unsent(self):
        """The factory comes back at once after the click, before anything else looked at the order."""
        for n, (action, more) in enumerate({"mark_read": {}, "nothing_new": {}, "cancel_order": {}, "pause_work": {}, "changed": {"note": "warranty claims"}, "no_contact": {}}.items()):
            w = f"a@f31{n}.shop"; oid = self.approved_offline(w); self.long(w); self.assertEqual(self.click("too_long", w, action, **more)[0], 200, action); back(); self.assertEqual((got(oid), O.get(oid)["state"]), ([], "waiting"), action)
            still_open = action == "mark_read"; self.assertEqual((len(item("too_long", w)), bool(permissions.closed(w))), (int(still_open), action in ("mark_read", "no_contact")), action)

    def test_read_is_not_solved(self):
        w = "a@f32.shop"; oid = self.order(w); self.long(w); self.click("too_long", w, "mark_read"); i = item("too_long", w)[0]; self.assertTrue(i["data"]["read_at"]); self.assertTrue(O.why_not(O.get(oid)))
        self.assertEqual(self.post("/order", id=oid, yes=True, version=1)[0], 400); self.assertEqual(C.message(w, "L1")["answered"], "owner reads it"); self.assertIn("owner read it", [e["kind"] for e in events.of(w)])

    def test_solved_is_not_approved(self):
        w = "a@f33.shop"; oid = self.approved_offline(w); self.long(w, "Thank you for everything. "); self.click("too_long", w, "nothing_new"); back(); self.assertEqual(got(oid), []); self.assertEqual(self.post("/order", id=oid, yes=True, version=1)[0], 200); self.assertEqual(len(got(oid)), 1)

    def test_cancel_from_a_long_message_is_a_real_cancel(self):
        w = "a@f34.shop"; oid = self.approved_offline(w); self.long(w); self.click("too_long", w, "cancel_order"); self.assertEqual(self.post("/order", id=oid, yes=True, version=1)[0], 400); self.assertEqual(len(item("cancel_request", w)), 1); client.order_status = real_status
        self.assertEqual(self.click("cancel_request", w, "cancel")[0], 200); back(); self.assertEqual((O.get(oid)["state"], got(oid)), ("cancelled", [])); self.assertTrue({"ORDER_CANCEL_REQUESTED", "ORDER_CANCELLED"} <= {e["name"] for e in events.of(w)})

    def test_a_change_in_a_long_message_needs_a_new_yes(self):
        w = "a@f35.shop"; oid = self.approved_offline(w); self.long(w, "We need something else. "); self.assertEqual(self.click("too_long", w, "changed")[0], 400, "without words it is refused"); self.assertEqual(len(item("too_long", w)), 1)
        self.click("too_long", w, "changed", note="handle warranty claims"); self.assertEqual(self.post("/order", id=oid, yes=True, version=1)[0], 400); self.assertEqual(self.post("/order", id=oid, yes=True)[0], 400, "an old page does not send the version"); back(); self.assertEqual(got(oid), [])
        self.assertEqual(self.post("/order", id=oid, yes=True, version=2)[0], 200); self.assertTrue(got(oid)[0].startswith("handle warranty claims"))

    def test_the_same_for_a_message_the_ai_could_not_read(self):
        for n, action in enumerate(("mark_read", "nothing_new", "cancel_order")):
            w = f"a@f36{n}.shop"; oid = self.approved_offline(w); ai(reader=RuntimeError("down")); self.post("/say", customer=w, message="Cancel our order!", message_id="u1"); self.assertEqual(self.click("unread", w, action)[0], 200)
            client.submit_order = real_submit; O.resume(); self.assertEqual(got(oid), [], action); self.assertEqual(len(item("unread", w)), int(action == "mark_read"))

    def test_the_same_for_a_message_only_one_ai_read(self):
        w = "a@f37.shop"; oid = self.approved_offline(w); one = {"intents": [wish("pause_work", "work", "Stop the work", sure=0.5)]}; ai(reader=one, reviewer=RuntimeError("down")); self.post("/say", customer=w, message="Stop the work", message_id="u1")
        self.click("no_second_opinion", w, "seen"); self.assertEqual(len(item("no_second_opinion", w)), 1); back(); self.assertEqual(got(oid), [])

    def test_a_quick_no_to_a_possible_opt_out_does_not_bring_the_old_yes_back(self):
        w = "a@f38.shop"; oid = self.approved_offline(w); say(w, "Leave me alone.", wish("stop_all_contact", "our_messages", "Leave me alone.", ambiguous=True)); ai(); self.click("opt_out", w, "not_an_opt_out"); back(); self.assertEqual(got(oid), [])

    def test_it_all_survives_a_restart(self):
        w = "a@f39.shop"; oid = self.approved_offline(w); self.long(w); self.click("too_long", w, "mark_read"); db._here.c.close(); db._here.c = None; back(); page.answer_unfinished(); self.assertEqual((got(oid), len(item("too_long", w)), permissions.closed(w), O.get(oid)["approved_for"]), ([], 1, "held", None))


class OptOut(Http):
    WORDS = "We shipped forty parcels yesterday."
    def wrong(self, who): return say(who, self.WORDS, wish("stop_all_contact", "our_messages", self.WORDS))
    def no_reminder(self, who): self.assertRaises(Exception, gate.check, "outreach", "follow_up", who); self.assertNotIn(who, str(outreach.follow_ups_due()))

    def test_a_clear_opt_out_is_silent_at_once_and_the_owner_sees_it(self):
        w = "a@f40.shop"; stop(w); self.assertTrue(C.stopped(w)); self.assertEqual(sent(w), []); self.no_reminder(w); i = item("opt_out", w); self.assertEqual((len(i), i[0]["text"]), (1, "Never write to me again.")); self.assertEqual(len(i[0]["data"]["read_as"]), 2, "how both AIs read it")
        self.assertTrue(any("wants no more messages" in x["text"] for x in lead.for_owner())); self.assertEqual(C.add(w, {"id": "x", "from": "sales", "text": "Hi"}), 0)

    def test_not_sure_is_silent_and_the_owner_decides(self):
        for n, (a, b) in enumerate((({"ambiguous": True}, {"ambiguous": True}), ({"sure": 0.5}, {"sure": 0.5}), ({}, {"ambiguous": True}), ({}, None))):
            w = f"a@f41{n}.shop"; q = "That is enough."; r = lambda more: {"intents": [wish("stop_all_contact", "our_messages", q, **more)]} if more is not None else {"intents": [wish("information", "nothing", q)]}
            ai(reader=r(a), reviewer=r(b)); page.arrive("customer_reply", w, "m1", q); self.assertEqual((permissions.closed(w), sent(w), len(item("opt_out", w))), ("held", [], 1), n); self.no_reminder(w)

    def test_both_see_it_only_as_a_second_meaning(self):
        w = "a@f48.shop"; q = "Enough for today."; say(w, q, wish("pause_work", "work", q, ambiguous=True, other_meaning="stop_all_contact")); self.assertEqual((permissions.closed(w), sent(w), len(item("opt_out", w))), ("held", [], 1))

    def test_the_owner_confirms(self):
        w = "a@f42.shop"; stop(w); self.assertEqual(self.click("opt_out", w, "confirm")[0], 200); self.assertTrue(C.stopped(w)); self.assertEqual((item("opt_out", w), permissions.get(w)["set_by"]), ([], "owner")); self.assertIn("no contact confirmed", [e["kind"] for e in events.of(w)])
        stop(w); self.assertEqual((item("opt_out", w), sent(w)), ([], []), "decided once is enough"); self.no_reminder(w)

    def test_two_wrong_ais_are_corrected_and_the_message_is_answered(self):
        w = "a@f43.shop"; self.wrong(w); self.assertEqual((sent(w), len(item("opt_out", w))), ([], 1)); ai(writer="Forty parcels is a lot."); self.assertEqual(self.click("opt_out", w, "not_an_opt_out")[0], 200); self.assertIsNone(permissions.closed(w))
        while M.work_once(): pass
        self.assertEqual(len(sent(w)), 1); kinds = [(e["kind"], e["actor"]) for e in events.of(w)]; self.assertIn(("contact allowed again", "owner"), kinds); self.assertIn("we may write", str([e["data"] for e in events.of(w)])); self.assertEqual(C.waiting(w), [])

    def test_nothing_gets_lost_in_a_restart(self):
        w = "a@f44.shop"; stop(w); db._here.c.close(); db._here.c = None; page.answer_unfinished(); M.heartbeat(); self.assertEqual((C.stopped(w), len(item("opt_out", w)), sent(w), C.message(w, item("opt_out", w)[0]["data"]["message_ids"][0])["text"]), (True, 1, [], "Never write to me again."))

    def test_silence_while_the_second_ai_reads(self):
        w = "a@f45.shop"; seen = []
        def second(_): seen.append((permissions.closed(w), C.add(w, {"id": "letter", "from": "sales", "text": "Hi again"}))); return {"intents": [wish("information", "nothing", "That is enough.")]}
        ai(reader={"intents": [wish("stop_all_contact", "our_messages", "That is enough.")]}, reviewer=second); page.arrive("customer_reply", w, "m1", "That is enough."); self.assertEqual(seen, [("held", 0)])

    def test_two_possible_opt_outs_keep_both_texts(self):
        w = "a@f46.shop"; amb = lambda q: say(w, q, wish("stop_all_contact", "our_messages", q, ambiguous=True)); amb("That is enough."); amb("Please, enough now."); self.assertEqual([i["text"] for i in item("opt_out", w)], ["That is enough.", "Please, enough now."])
        ai(); self.click("opt_out", w, "not_an_opt_out"); self.assertEqual([i["text"] for i in item("opt_out", w)], ["Please, enough now."], "one answer closes one box"); self.assertEqual(permissions.closed(w), "held")
        self.click("opt_out", w, "not_an_opt_out"); self.assertEqual(item("opt_out", w), []); self.assertIsNone(permissions.closed(w))

    def test_silenced_before_this_version(self):
        w = "a@f47.shop"; C.receive(w, "m1", "bye"); permissions.stop(w, "customer", "both agents read: no more messages", "bye", ["m1"]); C.close(w, ["m1"])
        with db.tx(): old_records.version_3()
        self.assertEqual([i["text"] for i in item("opt_out", w)], ["bye"]); self.assertTrue(C.stopped(w))


if __name__ == "__main__":
    unittest.main()
