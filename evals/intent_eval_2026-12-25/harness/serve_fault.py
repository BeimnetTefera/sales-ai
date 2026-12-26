"""The real app, with one agent made unavailable (as when its model is down). usage: serve_fault.py PORT"""
import sys
import common as K
sys.path.insert(0, str(K.ROOT / "new"))
from operator_agent import model
real = model.ask
def ask(messages, **k):
    t = messages[0]["content"]
    mode = (K.ROOT / "out" / "fault").read_text().strip()
    if (mode == "reader" and "POSSIBLE INTENTS" in t) or (mode == "form" and "You read the newest letter" in t):
        raise RuntimeError("no model answered (injected outage)")
    return real(messages, **k)
model.ask = ask
model.WEEK2_ENV = K.ENV
f = str(K.ROOT / "new" / "operator_agent" / "page.py")
src = open(f).read().replace("PORT = 8200", f"PORT = {int(sys.argv[1])}")
exec(compile(src, f, "exec"), {"__name__": "__main__", "__package__": "operator_agent", "__file__": f})
