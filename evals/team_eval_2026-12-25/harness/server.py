"""The real page server with scripted AI on one records folder. argv: folder port delay [crash_point]"""
import sys, os, threading, json
from H import *
folder, port, delay = sys.argv[1], int(sys.argv[2]), float(sys.argv[3])
crash = sys.argv[4] if len(sys.argv) > 4 else ""
fresh(folder)
def writer(full):
    return "Thank you.\nPLACE ORDER: refunds" if os.environ.get("BUY") else "Thank you for your message."
if not os.environ.get("REAL"):
    ai(delay=delay, writer=writer, **({"reader": R(F("buy","order","we want the pilot")), "reviewer": R(F("buy","order","we want the pilot"))} if os.environ.get("BUY") else {}))
_inner = model.ask
def logged(messages, **k):
    with open(Path(folder) / "calls.jsonl", "a") as f: f.write(json.dumps({"n": kind(messages[0]["content"]), "full": "\n".join(m["content"] for m in messages), "t": time.time()}) + "\n")
    return _inner(messages, **k)
model.ask = logged
from operator_agent.agents.conversation import workflow as W
if crash:
    once = Path(folder) / "crashed"
    def die():
        if not once.exists(): once.write_text(crash); os._exit(9)
    def after(mod, name):
        f = getattr(mod, name)
        def g(*a, **k):
            out = f(*a, **k); die(); return out
        g.__name__ = name; setattr(mod, name, g)
    if crash.startswith("node:"):
        n = crash[5:]
        f = getattr(W, n)
        nxt = ["collect","understand","act_on_it","read","form","write","send"]
        # die when the NEXT step starts, so the step before is saved in the checkpoint
        after_name = nxt[nxt.index(n)+1] if n != "send" else None
        if after_name:
            g0 = getattr(W, after_name)
            def g(s, g0=g0): die(); return g0(s)
            g.__name__ = after_name; setattr(W, after_name, g)
        else:
            after(W, "send")
    elif crash == "after_order_placed": after(orders, "place")
    elif crash == "after_reply_saved": after(chats, "answered")
    elif crash == "after_factory_submit": after(client, "submit_order")
    elif crash == "after_approval_saved":
        def r(): die()
        orders.resume = r
page.PORT = port
from http.server import ThreadingHTTPServer
if not crash or (Path(folder) / "crashed").exists():
    orders.resume(); companies.deliver(); chats.tell_answers(); M.start()
    threading.Thread(target=doors.answer_unfinished, daemon=True).start()
else:
    M.start()
ThreadingHTTPServer(("127.0.0.1", port), page.Page).serve_forever()
