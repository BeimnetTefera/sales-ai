"""A chat page to talk to the salesperson as a customer. Only this computer can open it.

    .venv/bin/python -m operator_agent.page      then open http://localhost:8200 (customer) or http://localhost:8200/owner (you)
"""
if __name__ == "__main__":
    print("starting, this can take up to a minute the first time ...", flush=True)  # LangGraph is many small files, slow to read from a Windows drive

import json
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from operator_agent import steps, trace
from operator_agent.agents.conversation import companies, salesperson
from operator_agent.agents.conversation.intent import meaning as intent
from operator_agent.agents.conversation.workflow import earlier
from operator_agent.agents.delivery import orders
from operator_agent.agents.lead import goal, lead
from operator_agent.factory import client, practice
from operator_agent.orchestration import doors as pick, events, task_manager, task_queue
from operator_agent.orchestration.doors import answer, answer_unfinished, arrive
from operator_agent.persistence import chats, customers, database as db, memory
from operator_agent.policies import approvals, enforcement, inbox, permissions, requests

PORT = 8200
HTML = Path(__file__).with_name("page.html")


def team():
    """For the owner page: the goal, the agents' work, what waits, who wants no messages."""
    return {"goal": goal.progress(), "customers": lead.team(), "items": inbox.open_items(), "stopped_contacts": [{"customer": p["email"], "why": p["why"], "text": p["text"], "rules": p["rules"]} for p in permissions.listed("stopped")],
            "tasks": [{k: t[k] for k in ("id", "kind", "agent", "customer_id", "status", "attempts", "why", "error")} for t in task_queue.every(last=15)],
            "events": [{"at": e["at"], "kind": e["kind"], "name": e["name"], "order": e["order_id"], "actor": e["actor"], "customer": e["customer_id"]} for e in events.since(max((db.row("SELECT max(n) AS n FROM events")["n"] or 0) - 15, 0))][::-1],
            "stopped": bool(db.setting("stopped")), "practice": client._config()["channel"] == "practice"}


# A message that no AI understood well enough. "mark_read" only writes down that the owner has seen it. The others say what the message means, and none of them approves an order.
MEANINGS = ("mark_read", "nothing_new", "cancel_order", "pause_work", "changed", "no_contact")


def decide_message(i, action, note=""):
    """What the owner found in a message. The words stay in the chat, the answer is in the history."""
    who, ids = i["customer"], i["data"]["message_ids"]
    if action == "mark_read":  # nothing is solved: the item stays open, we stay silent and the order waits
        with db.tx():
            inbox.seen(i["id"])
        return
    words = f"the owner read this in message {'+'.join(ids)}" + (f": {note}" if note else "")
    with db.tx():
        orders.end_approval(who, "a message came after your approval, and you decided what it means. If the order should still go, approve it again")
        if action in ("cancel_order", "pause_work"):
            companies.act(who, {"stop_work": words, "cancel": action == "cancel_order"})
        elif action == "changed":
            if not note.strip():
                raise ValueError("write in one or two sentences what they want now")
            if not orders.renew(who, ids, wish=note.strip()[:300]):
                memory.remember("customer", customers.ensure(who)["id"], "told", note.strip()[:300], "the owner read it in message " + "+".join(ids))
        chats.owner_took_care(who, ids, lift=action != "no_contact")
        if action == "no_contact":
            permissions.stop(who, "owner", words, ids=ids)
        inbox.close(i["id"], action + (f": {note.strip()[:300]}" if note.strip() else ""))
    if action == "no_contact":
        intent.owner_says(who, True, refs=[permissions.ref_of(ids)])
    elif not chats.silent_because(who) and chats.waiting(who):
        task_queue.add("conversation.reply", who, why="the owner took care of the message before it", by="owner")


def decide_item(item_id, action, note=""):
    """The owner's buttons. Each kind of item has its own answers."""
    i = inbox.get(item_id)
    if not i or i["state"] != "open":
        raise ValueError("this is already decided")
    kind, who = i["kind"], i["customer"]
    if kind == "first_letter" and action in ("send", "refuse"):
        with db.tx():
            inbox.close(item_id, action)
            if action == "send":
                task_queue.add("outreach.send", who, payload={"item": item_id}, ref=str(item_id), why="the owner said yes", by="owner")
            else:
                events.record("owner refused draft", "owner", who, item=item_id)
    elif kind == "build_failed" and action in ("build_again", "end"):
        orders.build_again(i["ref"], action == "build_again")
        inbox.close(item_id, action)
        chats.tell_answers()
    elif kind == "cancel_request" and action == "cancel":
        orders.cancel(i["ref"])
        chats.tell_answers()
    elif kind in ("too_long", "unread", "no_second_opinion") and {"read": "mark_read", "seen": "mark_read"}.get(action, action) in MEANINGS:
        decide_message(i, {"read": "mark_read", "seen": "mark_read"}.get(action, action), note)
    elif kind == "opt_out" and action in ("confirm", "never", "until", "not_an_opt_out"):  # only about this one message
        day = i["data"].get("until") if action == "confirm" and i["data"].get("not_now") else note.strip()
        stop = action == "never" or (action == "confirm" and not i["data"].get("not_now"))
        if not stop and action != "not_an_opt_out" and not permissions.a_date(day):
            raise ValueError("write a day in the future like 2027-03-03: the first day we may write to them again")
        if intent.owner_says(who, stop, refs=[i["ref"] or permissions.ref_of((), "intent")], until=None if stop or action == "not_an_opt_out" else day):
            task_queue.add("conversation.reply", who, why="the owner says: this was no opt-out", by="owner")
        companies.deliver()
        chats.tell_answers()
    elif kind == "pause_over" and action in ("answer", "leave"):
        with db.tx():
            inbox.close(item_id, action)
            if action == "answer":
                chats.reopen(who, i["data"]["message_ids"])
                if intent.ready(who):
                    task_queue.add("conversation.reply", who, why="their pause is over and the owner said: write to them", by="owner")
    elif kind == "same_company" and action in ("company", "shared"):
        customers.settle(i["ref"], action, "owner", "the owner said so")
        chats.tell_answers()
    elif kind == "silent_customer" and action in ("remind", "leave"):
        with db.tx():
            inbox.close(item_id, action)
            if action == "remind":
                task_queue.add("outreach.follow_up", who, payload={"item": item_id}, ref=str(item_id), why="the owner said: remind them", by="owner")
    elif kind == "unread" and action == "read_again":
        answer(who)  # closes the item itself when the AI understood it
    elif kind == "task_failed" and action == "try_again":
        t = task_queue.get(i["data"]["task"])
        with db.tx():
            inbox.close(item_id, action)
            task_queue.add(t["kind"], who, lane=t["lane"], payload=t["payload"], ref=t["dedupe"].split(":", 2)[-1].rpartition(":")[2], why="the owner said: try again", by="owner")
    elif kind in ("late_change", "order_rejected", "report", "task_failed", "cancel_request", "order_blocked", "late_stop", "after_optout") and action == "seen":
        inbox.close(item_id, action)
    else:
        raise ValueError(f"'{action}' is not an answer for this")


class Page(BaseHTTPRequestHandler):
    def _local(self):  # refuse other websites that try to use this page through your browser
        return self.headers.get("Host") in (f"localhost:{PORT}", f"127.0.0.1:{PORT}")

    def do_GET(self):
        if not self._local():
            return self._send(403, {"error": "local only"})
        url = urlparse(self.path)
        if url.path in ("/", "/owner"):
            page = HTML if url.path == "/" else HTML.with_name("owner.html")
            return self._send(200, page.read_bytes(), "text/html; charset=utf-8")
        if url.path == "/questions":
            return self._send(200, [{**r, "stopped": chats.stopped(r["customer"])} for r in requests.every()[::-1]])
        if url.path == "/companies":
            return self._send(200, companies.table())
        if url.path == "/contact":
            return self._send(200, chats.held_contacts())
        if url.path == "/held":
            return self._send(200, pick.held())
        if url.path == "/price":
            return self._send(200, approvals.doubtful_price(salesperson.CARD.read_text()))
        if url.path == "/orders":
            return self._send(200, [{**o, "stopped": chats.stopped(o["customer"]), "hold": orders.why_not(o), "status": orders.status(o), "prices": orders.prices(o["id"]), "before": [v["text"] for v in orders.versions(o["id"]) if v["version"] < o["version"]]} for o in orders.every()[::-1]])
        if url.path == "/team":
            return self._send(200, team())
        if url.path == "/message":  # one complete message, for the owner
            q = parse_qs(url.query)
            m = chats.message(q.get("customer", [""])[0], q.get("id", [""])[0])
            return self._send(200, m["text"].encode(), "text/plain; charset=utf-8") if m else self._send(404, {"error": "not found"})
        if url.path == "/chat":
            who = parse_qs(url.query).get("customer", [""])[0]
            return self._send(200, {"messages": chats.get(who), "stopped": chats.stopped(who), "waits": bool(chats.contact_held(who) or inbox.unread(who))})
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._local() or self.headers.get("Content-Type") != "application/json":
            return self._send(403, {"error": "local only"})
        try:
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
            if self.path == "/decide":
                requests.decide(data["id"], data["price"], data.get("sure") is True)
                chats.tell_answers()
                return self._send(200, {"ok": True})
            if self.path == "/contact":
                who = str(data["customer"])
                refs = data.get("rules")  # what the owner saw on the page. A message that came later, or waits in its own box, is not answered with it
                if data["stop"] is not True and refs is None and len(permissions.rules(who)) > 1:
                    raise ValueError("more than one message of this customer asks for silence. Please answer each one in its own box")
                if intent.owner_says(who, data["stop"] is True, refs=refs):
                    answer(who)
                companies.deliver()
                chats.tell_answers()
                return self._send(200, {"ok": True})
            if self.path == "/price":
                approvals.confirm_price(salesperson.CARD.read_text(), data["new"])
                return self._send(200, {"ok": True})
            if self.path == "/order":
                orders.decide(data["id"], data["yes"] is True, data.get("sure") is True, seen=data.get("version") or 1)  # an old page shows no number: then only the first version can be meant
                chats.tell_answers()
                return self._send(200, {"ok": True})
            if self.path == "/item":
                decide_item(int(data["id"]), str(data["action"]), str(data.get("note") or ""))
                return self._send(200, {"ok": True})
            if self.path == "/resume":
                companies.owner_resumes(str(data["customer"]), str(data.get("note") or ""))
                return self._send(200, {"ok": True})
            if self.path == "/switch":
                enforcement.switch(data["stop"] is True)
                return self._send(200, {"ok": True})
            if self.path == "/practice" and client._config()["channel"] == "practice":  # play the factory: say what it would report
                practice.pretend(orders.factory_id(orders.get(data["id"])), {"live": "live", "failed": "failed"}[data["state"]], str(data.get("note") or ""))
                task_queue.add("delivery.check", orders.get(data["id"])["customer"], payload={"order": data["id"]}, ref=data["id"], why="practice news", by="owner")
                return self._send(200, {"ok": True})
            who = str(data["customer"]).strip()
            if not who:
                raise ValueError("write the customer's email address first")
            if self.path == "/new":
                chats.new(who)
                return self._send(200, {"ok": True})
            message = str(data["message"]).strip()
            if not message:
                raise ValueError("write a message first")
            if self.path == "/say":
                mid = str(data.get("message_id") or uuid.uuid4())
                steps.show(who, "customer writes", message)
                try:
                    return self._send(200, {"saved": True, **arrive("customer_reply", who, mid, message)})
                except Exception as err:
                    return self._send(*self._failed(who, mid, message, str(err)[:300]))
            if self.path == "/try":
                out = salesperson.reply(message, earlier(who), who)
                return self._send(200, {"reply": out["text"], "order": out["order"]})
            if self.path == "/pick":  # keep one of the 5 tries
                reply, order = str(data["reply"] or ""), data.get("order")
                with chats.turn(who):
                    if chats.silent_because(who):
                        raise ValueError(f"nothing can be sent to this customer: {chats.silent_because(who)}")
                    with db.tx():  # their words and what follows from them are saved together, or not at all
                        mid = f"pick-{uuid.uuid4()}"
                        chats.heard(who, message, reply, mid)
                        if not reply:  # one AI alone read "no more messages": the owner decides
                            permissions.hold(who, [mid], message, "one of the 5 tries read: no more messages")
                            permissions.ask_owner(who, [mid], message, "one of the 5 tries read: no more messages")
                            orders.end_approval(who, "they may want no more messages")
                        elif order:
                            orders.place(who, "delivery-harness", str(order), chats.told(who))
                return self._send(200, {"reply": reply, "order": order if reply else None})
            self._send(404, {"error": "not found"})
        except Exception as err:
            self._send(400, {"error": str(err)[:300]})

    def _failed(self, who, mid, message, why):
        """Something broke. Only our own record says if the message is saved, never the kind of error. If it is, the task tries again. If not, the sender must know, and can send it again
        with the same number: that never makes two."""
        try:
            m = chats.message(who, mid)
            if m and m["text"] == message:
                trace.write(who, "failed", why=why)
                return 200, {"reply": "", "saved": True, "waiting_for_owner": inbox.unread(who), "why": why}
        except Exception as err:
            why += f" / {str(err)[:200]}"
        print(f"NOT SAVED: message {mid} of {who}: {why}", flush=True)
        return 503, {"saved": False, "message_id": mid, "error": f"Your message was NOT saved. Please send it again. ({why})"}

    def _send(self, code, body, kind="application/json"):
        body = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    orders.resume()  # approved orders that a crash interrupted
    companies.deliver()  # letters to colleagues that a crash interrupted
    chats.tell_answers()  # anything the owner answered that a customer has not heard yet
    task_manager.start()  # the workers and the heartbeat
    threading.Thread(target=answer_unfinished, daemon=True).start()  # the page opens at once, the replies follow
    print(f"open http://localhost:{PORT} (customer) and http://localhost:{PORT}/owner (you)   (Ctrl+C stops it)", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Page).serve_forever()
