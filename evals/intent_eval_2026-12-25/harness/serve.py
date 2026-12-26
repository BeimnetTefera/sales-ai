"""Starts one copy of the real app on its own port. usage: serve.py new|old PORT"""
import runpy, sys
import common as K
sys.path.insert(0, str(K.ROOT / sys.argv[1]))
from operator_agent import model
model.WEEK2_ENV = K.ENV
src = (K.ROOT / sys.argv[1] / "operator_agent" / "page.py").read_text().replace("PORT = 8200", f"PORT = {int(sys.argv[2])}")
exec(compile(src, str(K.ROOT / sys.argv[1] / "operator_agent" / "page.py"), "exec"), {"__name__": "__main__", "__package__": "operator_agent", "__file__": str(K.ROOT / sys.argv[1] / "operator_agent" / "page.py")})
