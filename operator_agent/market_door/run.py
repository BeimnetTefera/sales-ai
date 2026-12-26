"""Starts the market connector: listens on our Sim Hours relay endpoint and serves events to the existing agents.
    .venv/bin/python -m operator_agent.market_door.run
Only run it when a Sim Hours session should be answered: it replies to whatever the platform sends. Key: SIMHOURS_RELAY_KEY in .env.
"""
import sys
from pathlib import Path

from operator_agent.market_door import connector
from operator_agent.market_door.mcp import Client

ROOT = Path(__file__).resolve().parents[2]
URL = "https://simhours.10academy.org/api/mcp/relay"
_market = {}


def relay_key():
    for line in (ROOT / ".env").read_text().splitlines():
        if line.startswith("SIMHOURS_RELAY_KEY="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("SIMHOURS_RELAY_KEY is missing from .env")


def market_for_session():
    """The market for the session start_session gave us. Rebuilt when the door token changes."""
    session = connector.load_session()
    if not session:
        raise connector.MarketError("no session yet: start_session has not arrived")
    if _market.get("token") != session["token"]:
        _market.update(token=session["token"], market=connector.Market(Client(session["url"], session["token"], "sales-operator")))
    return _market["market"]


if __name__ == "__main__":
    relay = Client(URL, relay_key(), "sales-operator")
    print("connecting to the relay ...", flush=True)
    import time as _t
    while True:  # the first connection retries too: a network that is down at start must not end the worker
        try:
            relay.connect()
            break
        except Exception as err:
            print(f"connect failed, retrying in 10s: {str(err)[:200]}", file=sys.stderr, flush=True)
            _t.sleep(10)
    print("connected; serving events. Ctrl+C to stop.", flush=True)
    try:
        connector.serve(relay, market_for_session, log=lambda m: print(m, file=sys.stderr, flush=True))
    except KeyboardInterrupt:
        print("stopped", flush=True)
