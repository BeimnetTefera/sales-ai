"""Shows what happens inside, step by step. Open a second tab and run:   tail -n 0 -f var/steps.txt"""
import time
from pathlib import Path

PRINT = False  # also print here
COLOR = {"customer writes": 36, "request sent": 33, "answer received": 33, "conversation agent": 35, "checker agent": 34, "guard OUT": 31, "guard LIST": 31, "saved to list": 32, "sent to customer": 32}
FILE = Path(__file__).resolve().parents[1] / "var" / "steps.txt"


def show(who, part, text):
    FILE.parent.mkdir(exist_ok=True)
    text = " ".join(str(text).split())
    line = f"{time.strftime('%H:%M:%S')}  {who.split('@')[0][:14]:<14} {part:<20} {text[:400]}"
    line = f"\033[{COLOR.get(part, 0)}m{line}\033[0m"
    with FILE.open("a") as f:
        f.write(line + "\n")
    if PRINT:
        print(line, flush=True)
