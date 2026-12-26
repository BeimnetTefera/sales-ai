"""Real clicks in a real browser on the owner page and the customer page. Scripted AI."""
from T import *
from playwright.sync_api import sync_playwright
part=sys.argv[1]; port={"1":9741,"2":9742}[part]; serve(port); W="maria@copperpots.example"; SH=Path("../results/screens"); SH.mkdir(exist_ok=True,parents=True)
LONG="Please cancel our order. "+"We sell copper pots and pans from a small shop. "*1000
def owner(note=None):
    g=B.new_page(viewport={"width":820,"height":900}); g.on("dialog",lambda d: d.accept(note) if d.type=="prompt" else d.accept()); g.goto(f"http://localhost:{port}/owner"); g.wait_for_selector("h2"); time.sleep(.6); return g
def btn(g,name,n=0): g.get_by_role("button",name=name,exact=False).nth(n).click(timeout=5000); time.sleep(1.2)
def u1():
    o=approved_waiting(W); post(W,LONG); g=owner(); btn(g,"Mark as read"); a=ST(o); g.screenshot(path=SH/"mark_as_read.png"); dis=g.get_by_role("button",name="Approve order").is_disabled(); back(); n=len(SPY); btn(g,"It asks for nothing new"); drain(); m=len(SPY); time.sleep(2.2); btn(g,"Approve order"); drain()
    check("U1","Browser: 'Mark as read', then 'It asks for nothing new', then 'Approve order'","only the last click sends",f"after read={a} approve button off={dis} sent={n}; after 'nothing new'={m}; after Approve={len(SPY)}",a=="waiting" and dis and n==0 and m==0 and len(SPY)==1)
def u2():
    o=approved_waiting(W); post(W,LONG); g=owner("They want warranty claims, not refunds"); btn(g,"They changed what they want"); back(); n=len(SPY); s=shown(o); time.sleep(2.2); t=g.inner_text("#list"); g.screenshot(path=SH/"new_version.png"); btn(g,"Approve order"); drain()
    check("U2","Browser: 'They changed what they want' + the owner's words, then 'Approve order'","version 2 with old and new text on the page; factory gets the new one",f"v{s['version']} auto={n} page shows both={'warranty claims' in t and 'Before (version 1)' in t} factory={texts()}",n==0 and "Before (version 1)" in t and len(SPY)==1 and "warranty" in texts()[0])
def u3():
    o=order_for(W); g=owner(); g.route("**/orders",lambda r:r.abort()); ai(**INFO(""),form=FORM(BOX("need","warranty claims","warranty claims"))); post(W,"we need warranty claims"); btn(g,"Approve order"); t=g.inner_text("#list"); drain(); g.screenshot(path=SH/"old_screen.png")
    check("U3","Browser: the page is old (no refresh), the wish changed, the owner clicks Approve","refused with the reason on the page",f"sent={len(SPY)} says={'changed what they want since' in t}",not SPY and "changed what they want since" in t)
def u4():
    with db.tx(): customers.ensure(W); chats.add(W,{"id":"f","from":"sales","text":"Hello"})
    ai(reader=R(F("stop_all_contact","our_messages","Maybe leave it for now.",.5,True)),reviewer=QUESTION,form=FORM()); post(W,"Maybe leave it for now."); ai(**STOP("Never write to me again."),form=FORM()); post(W,"Never write to me again."); g=owner(); g.screenshot(path=SH/"two_optouts_before.png",full_page=True); n=len(sent(W)); ai(form=FORM(),writer="Good to hear from you!"); box=g.locator(".box",has_text="Maybe leave it for now.").first; box.get_by_role("button",name="No, this was no opt-out").click(); time.sleep(1.5); drain(); time.sleep(2.2); g.screenshot(path=SH/"two_optouts_after.png",full_page=True)
    check("U4","Browser: two boxes, a vague message and 'Never write to me again.' The owner answers 'no opt-out' only on the vague one","the clear stop stays",f"contact={permissions.closed(W)} new letters={sent(W)[n:]}",bool(permissions.closed(W)) and len(sent(W))==n)
def u5():
    ai(**STOP("Never write to me again."),form=FORM()); post(W,"Never write to me again."); g=owner(); btn(g,"Yes, never write again"); ai(form=FORM()); post(W,"What does it cost?"); time.sleep(2.2); b=[x for x in g.get_by_role("button").all_inner_texts()]; box=g.locator(".box",has_text="What does it cost?").first; names=box.get_by_role("button").all_inner_texts(); box.get_by_role("button").last.click(); time.sleep(1.2); t=g.inner_text("#list"); g.screenshot(path=SH/"after_optout.png")
    check("U5","Browser: they said stop (confirmed), then write again. Every button on that box works","the click is accepted",f"buttons={names} error on page={'not an answer for this' in t}","not an answer for this" not in t)
def u6():
    g=B.new_page(); g.goto(f"http://localhost:{port}/"); g.fill("#who",W); f=doors.arrive; real_receive=chats.receive
    def broken(*a,**k): raise __import__("sqlite3").OperationalError("database or disk is full")
    db.run("INSERT INTO settings VALUES ('x','1')"); ai(**CANCEL("Please cancel our order."),form=FORM()); order_for(W); db.run("CREATE TRIGGER t BEFORE INSERT ON chats BEGIN SELECT RAISE(ABORT,'database or disk is full'); END"); g.fill("#text","Please cancel our order."); g.click("#send"); time.sleep(1.5); t=g.inner_text("#chat"); box=g.input_value("#text"); n=len(chats.everything(W)); g.screenshot(path=SH/"not_saved.png"); db.run("DROP TRIGGER t"); g.click("#send"); time.sleep(2); c=[m["text"] for m in chats.everything(W) if m["from"]=="customer"]
    check("U6","Browser, customer page: the save fails, then Send again","the page says so, keeps the text, and the second try saves it once",f"page={t[-150:]!r} text kept={box!r} rows={n} then={c}",n==0 and "do not know that this message was saved" in t and box=="Please cancel our order." and c==["Please cancel our order."])
def u7():
    """Not in the browser: the retry of a failed reading against the owner's answer."""
    o=approved_waiting(W); ai(reader=RuntimeError("down")); post(W,"It is about the weather."); click(items("unread")[0],"nothing_new"); a=kinds(); drain(1); b=kinds(); ai(form=FORM(),writer="Hello, about the weather."); n=len(sent(W)); drain(); c=(kinds(),len(sent(W))-n)
    check("U7","The AI fails on a message, the owner answers for it ('It asks for nothing new'), the waiting retry then runs","the owner's answer stays: no new item, no reply",f"after the click={a} after the retry={b} AI back: items, replies={c}","unread" in str(a)==False or ("unread" not in b and c[1]==0))
import asyncio
with sync_playwright() as p:
    B=p.chromium.launch()
    for f in {"1":(u1,u2,u3),"2":(u4,u5,u6,u7)}[part]: scenario(f)
    B.close()
finish("v_u_"+part)
