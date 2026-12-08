"""End-to-end: SIP phones through a real Asterisk, with real Chrome pages and two HA Visio instances.

Asterisk plays the phones (see asterisk/extensions.conf): 201 answers and echoes what it hears, 202 is
busy. Paris has them as "phone" endpoints and is registered to Asterisk; Toulouse has a tablet.
"""
import asyncio, json, os, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
import aiohttp
from playwright.async_api import async_playwright

A = "http://127.0.0.1:18099"; B = "http://127.0.0.1:28099"
AST = ["asterisk", "-C", "/tmp/ast/etc/asterisk.conf", "-rx"]
SHOTS = "/tmp/visio-shots"
procs = []
fails = []


def check(cond, what):
    print(("  OK   " if cond else "  FAIL ") + what)
    if not cond:
        fails.append(what)


def ast(cmd):
    return subprocess.run(AST + [cmd], capture_output=True, text=True).stdout


def launch():
    subprocess.run(f"rm -rf /tmp/visio-paris /tmp/visio-toulouse /tmp/visio-sup-a.log /tmp/visio-sup-b.log; mkdir -p {SHOTS} /tmp/visio-paris", shell=True)
    procs.append(subprocess.Popen([os.path.join(HERE, "asterisk", "start.sh")]))
    time.sleep(4)
    with open("/tmp/visio-paris/options.json", "w") as f:
        json.dump({"instance_name": "paris", "ring_duration": 20, "log_level": "debug",
                   "sip_server": "ws://127.0.0.1:8088/ws", "sip_username": "visio", "sip_password": "visio-secret",
                   "sip_domain": "127.0.0.1"}, f)
    for port, log in ((19000, "/tmp/visio-sup-a.log"), (29000, "/tmp/visio-sup-b.log")):
        procs.append(subprocess.Popen([sys.executable, os.path.join(HERE, "fake_supervisor.py"), str(port), log]))
    for name, ing, peer, sup in (("paris", 18099, 18100, 19000), ("toulouse", 28099, 28100, 29000)):
        procs.append(subprocess.Popen([os.path.join(HERE, "run.sh"), name, str(ing), str(peer), str(sup)]))
    procs.append(subprocess.Popen([sys.executable, os.path.join(HERE, "fake_frontend.py"), "28300", "28099", "tab"]))
    time.sleep(2.5)


async def setup():
    async with aiohttp.ClientSession() as s:
        async def post(base, path, body, status=200):
            async with s.post(base + path, json=body) as r:
                assert r.status == status, await r.text()
                return await r.json() if status == 200 else await r.text()
        await post(B, "/api/endpoints", {"name": "Tablette salon", "kind": "screen", "match_user_agent": "KioskSatellite"})
        echo = await post(A, "/api/endpoints", {"name": "Echo Salon", "kind": "phone", "sip_number": "201"})
        busy = await post(A, "/api/endpoints", {"name": "Phone busy", "kind": "phone", "sip_number": "202", "ring_all": False})
        lucas = await post(A, "/api/endpoints", {"name": "Lucas", "kind": "person", "match_users": ["lucas"], "ring_all": False})
        drop = await post(A, "/api/endpoints", {**echo, "answer_service": "esphome.echo_salon_phone_answer", "drop_in_from": [lucas["id"]]})
        check(drop["drop_in_from"] == [lucas["id"]] and drop["answer_service"] == "esphome.echo_salon_phone_answer",
              "a phone keeps who may drop in and its answer action")
        err = await post(A, "/api/endpoints", {**echo, "answer_service": "not a service"}, status=400)
        check("domain.action" in err, "a wrong answer action is refused")
        check(echo["dial"] == "801" and busy["dial"] == "802", f"endpoints get dial codes ({echo['dial']}, {busy['dial']})")
        check(echo["icon"] == "mdi:phone-voip" and not echo["match_user_agent"], "a phone endpoint is cleaned")
        err = await post(A, "/api/endpoints", {"name": "Bad", "kind": "phone", "sip_number": ""}, status=400)
        check("extension" in err, "a phone without extension is refused")
        err = await post(A, "/api/endpoints", {"name": "Dup", "kind": "screen", "dial": "801"}, status=400)
        check("already used" in err, "a dial code is unique")
        inv = await post(A, "/api/invite", {"url": "http://127.0.0.1:18100"})
        await post(B, "/api/join", {"code": inv["code"], "url": "http://127.0.0.1:28100"})
        async with s.get(A + "/api/state") as r:
            st = await r.json()
        check(st["admin"]["contacts"][0]["dial"] == "901", "the contact gets dial code 901")
        check(st["admin"]["sip"]["registered"] is True, f"Paris is registered to the PBX {st['admin']['sip']}")


AUDIO_JS = """async () => {
  let bytes = 0;
  for (const pc of window.__pcs || []) {
    if (pc.connectionState === 'closed') continue;
    (await pc.getStats()).forEach((r) => { if (r.type === 'inbound-rtp' && r.kind === 'audio') bytes += r.bytesReceived || 0; });
  }
  return bytes;
}"""
TRACK_PCS = "window.__pcs = []; const P = window.RTCPeerConnection; window.RTCPeerConnection = function (...a) { const pc = new P(...a); window.__pcs.push(pc); return pc; }; window.RTCPeerConnection.prototype = P.prototype;"


async def audio_flows(page, what):
    first = await page.evaluate(AUDIO_JS)
    await asyncio.sleep(2)
    second = await page.evaluate(AUDIO_JS)
    check(second - first > 4000, f"{what} ({second - first} audio bytes in 2 s)")


def channels():
    out = ast("core show channels count")
    for line in out.splitlines():
        if "active channel" in line:
            return int(line.split()[0])
    return -1


async def main():
    await setup()
    await asyncio.sleep(1.5)
    async with async_playwright() as p:
        browser = await p.chromium.launch(**({"executable_path": os.environ["CHROME"]} if os.environ.get("CHROME") else {}), args=[
            "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
        ca = await browser.new_context(viewport={"width": 1000, "height": 700}, locale="fr-FR",
                                       extra_http_headers={"X-Remote-User-Name": "lucas", "X-Remote-User-Display-Name": "Lucas"})
        cb = await browser.new_context(viewport={"width": 1000, "height": 700}, locale="fr-FR",
                                       user_agent="Mozilla/5.0 (Linux; Android 13) KioskSatellite/1.4 Chrome/120")
        for c in (ca, cb):
            await c.add_init_script(TRACK_PCS)
        pa, pb = await ca.new_page(), await cb.new_page()
        errors = []
        for pg in (pa, pb):
            pg.on("pageerror", lambda e: errors.append(str(e)))
        await pa.goto(A + "/"); await pb.goto(B + "/")
        await pb.wait_for_selector(".target:not(.dim) .kind")

        print("Settings: add a SIP phone from the page")
        await pa.click("#btnSettings")
        await pa.click("#btnAddEp")
        await pa.wait_for_selector("#epForm:not([hidden])", timeout=3000)
        form = pa.locator("#epForm")
        await form.locator("input").first.fill("Kitchen phone")
        await form.locator("select").select_option("phone")
        await form.locator("input:visible").nth(1).fill("204")
        await form.locator("button", has_text="Enregistrer").click()
        await pa.locator("#epList .item", has_text="Kitchen phone").wait_for(timeout=5000)
        check(True, "the Add button opens the form and saves a SIP phone")
        await pa.click("#btnBack")

        print("Toulouse tablet calls the Echo in Paris")
        await pb.locator(".target", has_text="Echo Salon").locator(".kind").last.click()
        await pb.wait_for_selector("#call.on", timeout=15000)
        check(True, "the phone picked up and the call is active")
        await audio_flows(pb, "the tablet hears the phone")
        await pb.screenshot(path=f"{SHOTS}/sip_1_tablet_to_phone.png")
        check(channels() >= 1, "Asterisk carries the call")
        await pb.click("#btnHang")
        await asyncio.sleep(1.5)
        check(channels() == 0, "hanging up on the tablet ends the SIP call")
        await pb.wait_for_selector("#home.on", timeout=8000)

        print("Busy phone")
        await pb.locator(".target", has_text="Phone busy").locator(".kind").last.click()
        await pb.wait_for_selector("#end.on", timeout=10000)
        check("Occup" in await pb.locator("#endTitle").inner_text(), "a busy phone shows busy")
        await pb.wait_for_selector("#home.on", timeout=8000)

        print("The phone calls Toulouse (dial code 901)")
        ast("channel originate Local/901@from-phones extension echo@phone-side")
        await pb.wait_for_selector("#in.on", timeout=10000)
        title = await pb.locator("#inTitle").inner_text()
        check("Echo Salon" in title, f"the tablet shows who calls ({title})")
        await pb.click("#btnAccept")
        await pb.wait_for_selector("#call.on", timeout=10000)
        await audio_flows(pb, "the tablet hears the phone (its own voice, echoed)")
        await pb.screenshot(path=f"{SHOTS}/sip_2_phone_to_tablet.png")
        ast("channel request hangup all")
        await pb.wait_for_selector("#end.on", timeout=8000)
        check(True, "the phone hanging up ends the call on the tablet")
        await pb.wait_for_selector("#home.on", timeout=8000)

        print("The phone calls Toulouse, the tablet declines")
        ast("channel originate Local/901@from-phones extension echo@phone-side")
        await pb.wait_for_selector("#in.on", timeout=10000)
        await pb.click("#btnDecline")
        await asyncio.sleep(1.5)
        check(channels() == 0, "declining ends the SIP call")

        print("The phone dials an unknown code")
        ast("channel originate Local/899@from-phones extension echo@phone-side")
        await asyncio.sleep(1.5)
        check(channels() == 0, "an unknown dial code is refused")

        answers = lambda: open("/tmp/visio-sup-a.log").read().count("services/esphome/echo_salon_phone_answer")
        check(answers() == 0, "a call from Toulouse does not drop in")
        print("Paris calls its own Echo, the phone hangs up")
        await pa.wait_for_selector(".target:not(.dim) .kind")
        await pa.locator(".target", has_text="Echo Salon").locator(".kind").last.click()
        await pa.wait_for_selector("#call.on", timeout=15000)
        await audio_flows(pa, "Paris hears its phone")
        check(answers() == 1, "Lucas calling drops in: the answer action is called once")
        ast("channel request hangup all")
        await pa.wait_for_selector("#end.on", timeout=8000)
        check(True, "the phone hanging up ends the local call")

        print("The phone calls a local person (Lucas, dial code 803)")
        await pa.wait_for_selector("#home.on", timeout=8000)
        ast("channel originate Local/803@from-phones extension echo@phone-side")
        await pa.wait_for_selector("#in.on", timeout=10000)
        await pa.click("#btnAccept")
        await pa.wait_for_selector("#call.on", timeout=10000)
        await audio_flows(pa, "Lucas hears the phone")
        await pa.click("#btnHang")
        await asyncio.sleep(1.5)
        check(channels() == 0, "Lucas hanging up ends the SIP call")

        print("Dashboard module: the Toulouse tablet calls the Echo, then the Echo calls it")
        await pb.close()
        card = await cb.new_page()
        card.on("pageerror", lambda e: errors.append(str(e)))
        await card.goto("http://127.0.0.1:28300/")
        await card.locator("ha-visio-card button[data-e]:not([disabled])").first.wait_for(timeout=15000)
        await card.locator("ha-visio-card .pill", has_text="Echo Salon").locator("button.kind").last.click()
        await card.locator("ha-visio-overlay #hangup").wait_for(timeout=15000)
        await asyncio.sleep(2)
        await audio_flows(card, "the dashboard hears the phone")
        await card.locator("ha-visio-overlay #hangup").click()
        await asyncio.sleep(1.5)
        check(channels() == 0, "hanging up on the dashboard ends the SIP call")
        await asyncio.sleep(3)
        ast("channel originate Local/901@from-phones extension echo@phone-side")
        await card.locator("ha-visio-overlay #answer").wait_for(timeout=10000)
        who = (await card.locator("ha-visio-overlay .who").inner_text()).replace("\n", " / ")
        check("Echo Salon" in who, f"the dashboard banner shows the phone ({who})")
        await card.locator("ha-visio-overlay #answer").click()
        await asyncio.sleep(3)
        await audio_flows(card, "the dashboard hears the phone calling")
        await card.screenshot(path=f"{SHOTS}/sip_3_dashboard.png")
        ast("channel request hangup all")
        await card.locator("ha-visio-overlay .note").wait_for(timeout=8000)
        check(True, "the phone hanging up ends the call on the dashboard")

        check(not errors, f"no page errors {errors}")
        await browser.close()


if __name__ == "__main__":
    launch()
    try:
        asyncio.run(main())
    finally:
        for pr in procs:
            pr.terminate()
        subprocess.run(["pkill", "-x", "asterisk"])
    print("ALL PASSED" if not fails else f"FAILED: {fails}")
    sys.exit(1 if fails else 0)
