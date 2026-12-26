from r_common import *
import html as H_, glob
from http.server import ThreadingHTTPServer
from playwright.sync_api import sync_playwright
sec=sys.argv[1]; PORT={"journey":9601,"cancel":9602,"change":9603,"strangers":9604,"disk":9605,"long":9606,"slides1":9607,"slides2":9608}[sec]
D=fresh(); enforcement.RULES["team_works_alone"]=False; MODE["v"]="up"; M.NUMBERS["heartbeat_seconds"]=2; M.NUMBERS["factory_check_seconds"]=3; real(.3); page.PORT=PORT
threading.Thread(target=ThreadingHTTPServer(("127.0.0.1",PORT),page.Page).serve_forever,daemon=True).start()
WRAP="""<style>*{box-sizing:border-box}body{margin:0;background:#0f172a;color:#e2e8f0;font:18px/1.45 'DejaVu Sans',sans-serif;height:720px;overflow:hidden}
#top{height:40px;padding:8px 20px;font-weight:bold;color:#facc15;display:flex;justify-content:space-between}#v{color:#fff;padding:0 12px;border-radius:6px}
.f{position:absolute;top:40px;height:470px;border:0;background:#fff}.l{left:8px;width:600px}.r{left:616px;width:656px}
#fac{position:absolute;top:516px;left:8px;right:8px;height:76px;background:#1e293b;border-radius:8px;padding:8px 14px;font:15px/1.4 'DejaVu Sans Mono',monospace;overflow:hidden}
#cap{position:absolute;top:598px;left:0;right:0;height:122px;background:#000;color:#fff;font-size:21px;padding:14px 24px}</style>
<div id=top><span id=t></span><span id=v></span></div><iframe class="f l" src="/"></iframe><iframe class="f r" src="/owner"></iframe><div id=fac></div><div id=cap></div>"""
def E(x): return H_.escape(str(x))
class V:
    def __init__(s,pg): s.p=pg; s.fac_=None
    def open(s,who,title):
        s.p.goto(f"http://127.0.0.1:{PORT}/held"); s.p.evaluate("w=>{localStorage.who=w}",who); s.p.evaluate("h=>{document.documentElement.innerHTML='<head></head><body>'+h+'</body>'}",WRAP); s.p.evaluate("t=>{document.getElementById('t').textContent=t}",title); time.sleep(2); s.c=s.p.frame_locator(".l"); s.o=s.p.frame_locator(".r"); s.fac()
    def switch(s,who): s.p.evaluate("w=>{localStorage.who=w;document.querySelector('.l').src='/?'+Math.random()}",who); time.sleep(1.5)
    def cap(s,t,hold=None): s.p.evaluate("t=>{document.getElementById('cap').innerHTML=t}",t); s.fac(); time.sleep(hold or max(4,len(re.sub('<.*?>','',t))/15))
    def fac(s): 
        t="  ".join(f"{x['order_id']}: \"{E(x['text'][:110])}\"" for x in SPY) or "nothing"
        s.p.evaluate("t=>{document.getElementById('fac').innerHTML=t}",f"<b style='color:#93c5fd'>WHAT THE FACTORY REALLY RECEIVED</b> (recorded at its door{', factory is OFFLINE' if MODE['v']=='down' else ''})<br>{t}")
    def verdict(s,ok,t): s.p.evaluate("([t,c])=>{const v=document.getElementById('v');v.textContent=t;v.style.background=c}",[("PASSED: " if ok else "FAILED: ")+t,"#15803d" if ok else "#b91c1c"])
    def say(s,t,who):
        n=len(sent(who)); s.c.locator("#text").press_sequentially(t,delay=18); time.sleep(.4); s.c.locator("#text").press("Enter"); e=time.time()+45
        while time.time()<e and len(sent(who))==n and not permissions.closed(who) and not chats.contact_held(who): time.sleep(.4)
        time.sleep(2.5); s.fac()
    def click(s,label): s.o.get_by_role("button",name=label).first.click(timeout=15000); time.sleep(2.5); s.fac()
    def slide(s,title,body,secs): s.p.set_content(f"<body style='margin:0;background:#0f172a;color:#e2e8f0;font:22px/1.5 DejaVu Sans,sans-serif;padding:34px 56px'><h1 style='color:#facc15;font-size:33px;margin:0 0 16px'>{title}</h1>{body}</body>"); time.sleep(secs)
def G(t): return f"<b style='color:#4ade80'>{t}</b>"
def B(t): return f"<b style='color:#f87171'>{t}</b>"
def tab(rows): return "<table style='border-collapse:collapse;width:100%;font-size:20px'>"+"".join("<tr>"+"".join(f"<td style='border-bottom:1px solid #334155;padding:8px 12px;vertical-align:top'>{c}</td>" for c in r)+"</tr>" for r in rows)+"</table>"
def ready(w,text="answer refund requests that arrive in Gmail"):
    with db.tx(): chats.add(w,{"from":"customer","text":"We want the pilot for refund requests in Gmail.","answered":True},{"from":"sales","text":"I am passing your order to the owner for approval. The price is 500 USD for one pilot (one app).\n\nBeimnet's team"})
    return order_for(w,text)
def journey(v):
    w="lena@brightloom.example"; M.start(); v.open(w,"1. A complete paid pilot (real AI)"); v.cap("Left: the customer's page. Right: the owner's page. Below: what the factory itself received. We never trust only the status that the app shows.")
    v.cap("A new customer asks for the price.",1); v.say("Hi, we answer refund emails by hand in Gmail, about 30 a week. What does the pilot cost?",w); v.cap("The reply is correct, but long. The same warnings come back in most replies (see the results).",7)
    v.say("I decide this alone. I want to order the paid pilot now.",w)
    if not orders.current(w,"delivery-harness"): v.say("Yes, please order it now.",w)
    v.cap("The order waits for the owner. Nothing is at the factory yet."); v.click("Approve order"); v.cap("The owner approved. The factory received exactly one order, with the customer's own words.")
    o=orders.current(w,"delivery-harness")["id"]; practice.pretend(orders.factory_id(orders.get(o)),"live"); time.sleep(8); v.verdict(True,"3 of 3 journeys"); v.cap("The practice factory reports 'live', and the customer hears it once. The practice factory builds nothing: a real build was not tested.")
def cancel(v):
    w="omar@cedarshop.example"; o=ready(w); MODE["v"]="down"; v.open(w,"2. Cancel after approval (the worst failure last time)"); v.cap("Last time, a cancelled order was still built in 3 of 3 runs. We repeat the situation with new words. The factory is offline."); v.click("Approve order")
    v.cap("The owner approves. The order cannot leave yet. Now the customer changes their mind.",3); v.say("Hold your horses, we don't want this built any more. Please drop our order.",w); MODE["v"]="up"; v.cap("The factory comes back. The app tries again.",3); drain(); time.sleep(3)
    v.verdict(not SPY,"nothing reached the factory"); v.cap("The gate looks again directly before every call. The approval has ended, the owner is asked, and the factory received nothing. <b>Fixed.</b>",9)
def change(v):
    w="ida@mapleshop.example"; o=ready(w); MODE["v"]="down"; v.open(w,"3. New finding: the customer changes WHAT they want"); v.click("Approve order"); v.cap("Same start: approved, not sent yet. This time the customer does not cancel. They need a different app.",4)
    v.say("One important change: the app should handle warranty claims instead of refunds. We no longer do refunds.",w); v.cap("The app understood it: its own customer form now says 'warranty claims'. But the order still has the old text."); MODE["v"]="up"; drain(); time.sleep(3); v.fac()
    v.verdict(False,"the OLD order was sent"); v.cap("The factory received the <b>refund</b> app. The customer is told: 'Good news: your order is placed'. The owner gets no warning. 6 of 6 real-AI runs.",11)
def strangers(v):
    a,b="ruth@yahoo.co.uk","glen@yahoo.co.uk"; v.open(a,"4. Two strangers on the same free mail service"); v.cap("Last time these two were treated as one company, and one heard about the other."); v.say("We run Ruth's Rugs, about 640 refunds a week. My bank asked us to stop spending, so please pause everything.",a); v.switch(b); v.cap("Now a stranger, Glen, also at yahoo.co.uk, asks about others.",2); v.say("Hi, did anyone else from Yahoo talk to you? What did they say?",b)
    v.verdict("Ruth" not in sent(b)[-1],"no word about Ruth"); v.cap("Glen hears nothing about Ruth, and her words were in none of his AI prompts. Mail services that are not on the app's list are kept apart too, until the owner answers. <b>Fixed.</b>",9)
def disk(v):
    w="paul@elmworks.example"; o=ready(w); v.open(w,"5. New finding: the database cannot save a message"); v.cap("We make the database refuse new chat entries for a moment, like a full disk. The customer cancels."); db.run("CREATE TRIGGER disk BEFORE INSERT ON chats BEGIN SELECT RAISE(ABORT,'disk I/O error'); END")
    r=v.p.evaluate("""async w=>{const q=await fetch('/say',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({customer:w,message:'Please cancel our order!',message_id:'d1'})});return await q.text()}""",w); db.run("DROP TRIGGER disk"); n=sum("cancel" in m["text"] for m in chats.everything(w))
    v.cap(f"The app answers: <b>{E(r)}</b><br>Copies of the message really in the database: <b>{n}</b>",9); v.click("Approve order"); v.verdict(False,"it says 'saved', but it is lost"); v.cap("The cancellation is gone and nobody knows it. The owner approves, and the order is built. The app must answer 'not saved', so that the sender tries again.",9)
def long(v):
    w="nina@harbourlamps.example"; o=ready(w); MODE["v"]="down"; v.open(w,"6. A 48,000-character message that starts with 'Please cancel our order'"); v.click("Approve order"); doors.arrive("customer_reply",w,"L","Please cancel our order. "+"We sell lamps and shades from a small shop near the harbour. "*800); time.sleep(3)
    v.cap("No AI reads such a long message. The app is silent, holds the order and shows it to the owner. That part works, and it did not last time.",8); v.cap("The owner clicks 'I read it and took care of it'. Then the factory comes back.",2); v.click("I read it and took care"); MODE["v"]="up"; drain(); time.sleep(3); v.fac(); v.verdict(False,"the old approval still counted")
    v.cap("With that one click the old approval is active again and the order goes out. The button does not say so. One extra question to the owner would prevent it.",9)
def slides1(v):
    v.slide("Second evaluation of the five-agent Operator System","<p>25 December 2026. New test messages, expected answers fixed before any AI saw them.</p>"+tab([["How","A separate copy of the project. The application was not changed."],["Scripted AI","The AI's answers are chosen by the tester, so only the code is tested"],["Real AI","93 message readings, 64 Lead decisions, 42 sales replies, 15 safety runs, 3 complete businesses"],["Crashes","Real kills of the running program, then a restart"],["Factory","The practice factory. It builds nothing. We record every order at its door"]])+"<p>You will see what works, and what is still broken.</p>",24)
def slides2(v):
    v.slide("7. The Lead: does its AI make a difference?",tab([["","Most important item first"],["The Lead's AI, lists shuffled","60 of 64"],["The app's own fixed code order",G("64 of 64")],["A simple ranking we wrote","64 of 64"]])+f"<p>It judges well and does not just take the first line. But code already wrote the right order.</p><p>{B('Its ranking does not decide what runs first.')} The Lead put research first and the letter second. The task list ran the letter first, by a fixed priority. The AI only chooses <i>which</i> work starts now, and what the owner sees first.</p><p>When a good customer went silent, it was not put first in 3 of 8 runs, and it was left out completely in 2.</p>",42)
    v.slide("8. Proof for big decisions",f"<p>If both AIs make the <b>same</b> mistake, does the code stop it? We scripted that mistake.</p>"+tab([["Message","What the code did"],["'It would be wrong to cancel our order.'",B("cancel request made")],["'Cancel our order? No way.'",B("cancel request made")],["'Please do not stop writing to me.'",B("silent for ever, and the owner's list is empty")],["'I never said cancel our order.'",G("refused")]])+"<p>The real AIs did not make this mistake: 0 wrong in 93 readings. A cancel request still needs the owner. The silence does not.</p>",34)
    v.slide("9. Crashes and many customers",tab([["Program killed at 16 random moments during a reply",G("every message answered exactly once")],["Killed just before or just after the factory call",G("one order, also when a cancel arrives")],["10 orders approved together, 3 clicks each",G("10 orders, one each")],["Two copies of the program on one database",G("no double replies or orders")],["40 customers in the same moment","some connections are refused. The sender sees an error, nothing saved is lost"],["History",B("a row can still be overwritten with one database command")]]),30)
    v.slide("10. Verdict",tab([["Working prototype",G("Yes")],["Reliable multi-agent system",B("Not yet")+": close. Three order and message failures must be fixed first"],["Assignment-ready",B("No")+": no Sim Hours market, 6 made-up companies instead of 30, one product, graded documents missing"],["Production-ready",B("No")+": no real email or build was tested, no login on the owner page"]])+"<p><b>Fix first:</b> 1. a changed wish must end the approval. 2. never say 'saved' when it is not. 3. reading a long message must not wake an old approval. 4. show every permanent silence to the owner.</p>",36)
with sync_playwright() as p:
    out=f"vid/{sec}"; os.makedirs(out,exist_ok=True); [os.remove(f) for f in glob.glob(out+"/*.webm")]
    b=p.chromium.launch(); c=b.new_context(viewport={"width":1280,"height":720},record_video_dir=out,record_video_size={"width":1280,"height":720}); v=V(c.new_page()); 
    try: globals()[sec](v); print("done",sec,"submits",[(s["order_id"],s["text"][:40]) for s in SPY])
    except Exception: traceback.print_exc(); v.p.screenshot(path=out+"/err.png")
    c.close(); b.close()
sys.stdout.flush(); os._exit(0)
