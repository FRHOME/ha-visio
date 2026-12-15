"""End-to-end: a real Chrome wall tablet calls Alice, and a "phone" answers through the integration link.

The phone is a Chrome page doing what the Home Assistant iOS app does with a camera that has two-way
audio: one connection offering to receive audio and video, one offering to send its microphone. The
test plays the HA Visio integration between that page and the add-on (offers, answers, candidates).
Checks that the tablet's camera reaches the phone and the phone's microphone reaches the tablet.
"""
import re
import asyncio, json, os, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
import aiohttp
from playwright.async_api import async_playwright

# The version Core reports for the loaded integration: the add-on's own.
ADDON_VERSION = re.search(r'^version:\s*"([^"]+)"', open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "visio", "config.yaml")).read(), re.M).group(1)

sys.path.insert(0, HERE)
from test_phone import Integration  # noqa: E402

A = "http://127.0.0.1:18099"; B = "http://127.0.0.1:28099"
SHOTS = "/tmp/visio-shots"
procs = []
fails = 0


def check(cond, label):
    global fails
    print(("  OK  " if cond else "  FAIL") + " " + label)
    if not cond:
        fails += 1


PHONE_JS = """
window.phone = { pcs: {}, candidates: [] };
window.phone.open = async (session, kind) => {
  const pc = new RTCPeerConnection({ iceServers: [] });
  phone.pcs[session] = pc;
  pc.onicecandidate = (e) => { if (e.candidate) phone.candidates.push({ session, candidate: e.candidate.toJSON() }); };
  if (kind === 'receive') {
    pc.addTransceiver('audio', { direction: 'recvonly' });
    pc.addTransceiver('video', { direction: 'recvonly' });
    pc.ontrack = (e) => {
      const v = document.getElementById('v');
      if (!v.srcObject) v.srcObject = new MediaStream();
      v.srcObject.addTrack(e.track); v.play().catch(() => {});
    };
  } else {
    const mic = await navigator.mediaDevices.getUserMedia({ audio: true });
    pc.addTransceiver(mic.getAudioTracks()[0], { direction: 'sendonly', streams: [mic] });
  }
  await pc.setLocalDescription(await pc.createOffer());
  return pc.localDescription.sdp;
};
window.phone.answer = (session, sdp) => phone.pcs[session].setRemoteDescription({ type: 'answer', sdp });
window.phone.candidate = (session, c) => phone.pcs[session].addIceCandidate(c);
window.phone.take = () => phone.candidates.splice(0);
window.phone.reset = () => {
  Object.values(phone.pcs).forEach((pc) => pc.close()); phone.pcs = {}; phone.candidates = [];
  document.getElementById('v').srcObject = null;
};
window.phone.sent = async (session) => {
  let bytes = 0;
  (await phone.pcs[session].getStats()).forEach((r) => { if (r.type === 'outbound-rtp') bytes += r.bytesSent || 0; });
  return bytes;
};
true;
"""


def launch():
    subprocess.run(f"rm -rf /tmp/visio-north /tmp/visio-south; mkdir -p {SHOTS}", shell=True)
    env = {**os.environ, "FAKE_INTEGRATION_VERSION": ADDON_VERSION}
    for port, log in ((19000, "/tmp/visio-sup-a.log"), (29000, "/tmp/visio-sup-b.log")):
        procs.append(subprocess.Popen([sys.executable, os.path.join(HERE, "fake_supervisor.py"), str(port), log], env=env))
    for name, ing, peer, sup in (("north", 18099, 18100, 19000), ("south", 28099, 28100, 29000)):
        procs.append(subprocess.Popen([os.path.join(HERE, "run.sh"), name, str(ing), str(peer), str(sup)]))
    procs.append(subprocess.Popen([sys.executable, os.path.join(HERE, "fake_frontend.py"), "28300", "28099", "tab"]))
    time.sleep(2.5)


async def main():
    async with aiohttp.ClientSession() as s:
        async def post(base, path, body):
            async with s.post(base + path, json=body) as r:
                assert r.status == 200, await r.text()
                return await r.json()
        await post(B, "/api/endpoints", {"name": "Tablette", "kind": "screen", "match_user_agent": "KioskSatellite"})
        await post(A, "/api/endpoints", {"name": "Alice", "kind": "person", "match_users": ["alice"]})
        inv = await post(A, "/api/invite", {"url": "http://127.0.0.1:18100"})
        await post(B, "/api/join", {"code": inv["code"], "url": "http://127.0.0.1:28100"})
        await asyncio.sleep(3)
        token = json.load(open("/tmp/visio-north/visio.json"))["integration_token"]
        integ = Integration(s, token)
        await integ.open()
        south = (await integ.expect("contacts"))["contacts"][0]["id"]

        async with async_playwright() as p:
            browser = await p.chromium.launch(**({"executable_path": os.environ["CHROME"]} if os.environ.get("CHROME") else {}), args=[
                "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
            tab = await (await browser.new_context(viewport={"width": 1000, "height": 700},
                         user_agent="Mozilla/5.0 (Linux; Android 13) KioskSatellite/1.4 Chrome/120")).new_page()
            phone = await (await browser.new_context()).new_page()
            errors = []
            for pg in (tab, phone):
                pg.on("pageerror", lambda e: errors.append(str(e)))
            await tab.goto(B + "/")
            await tab.wait_for_selector(".target:not(.dim) .kind")
            await phone.goto(A + "/api/state")  # a secure context (localhost), for the microphone
            await phone.set_content('<video id="v" autoplay playsinline muted></video>')
            await phone.evaluate(PHONE_JS)

            await tab.locator(".target", has_text="Alice").locator(".kind").last.click()
            await asyncio.sleep(1.5)
            print("Call page: phone answers")
            await answer_on_phone(integ, phone, south, "rx", "mic")
            tracks = await tab.evaluate("(() => { const s = document.getElementById('remote').srcObject; return s ? s.getAudioTracks().length : 0; })()")
            check(tracks == 1, "the tablet plays the phone's microphone")
            await tab.screenshot(path=f"{SHOTS}/phone_tablet.png")
            print("Phone hangs up")
            await integ.ws.send_json({"type": "close", "session": "rx"})
            await integ.ws.send_json({"type": "close", "session": "mic"})
            await tab.wait_for_selector("#end.on", timeout=5000)
            check(True, "the tablet shows the call ended")

            print("Dashboard module: phone answers")
            card = await (await browser.new_context(viewport={"width": 1100, "height": 720},
                          user_agent="Mozilla/5.0 (Linux; Android 13) KioskSatellite/1.4 Chrome/120")).new_page()
            card.on("pageerror", lambda e: errors.append(str(e)))
            await tab.close()
            await card.goto("http://127.0.0.1:28300/")
            await card.locator("ha-visio-card button[data-e]:not([disabled])").first.wait_for(timeout=15000)
            await asyncio.sleep(3.5)  # past the previous call's end note
            await card.locator("ha-visio-card .pill", has_text="Alice").locator("button.kind").last.click()
            await asyncio.sleep(1.5)
            await phone.evaluate("phone.reset()")
            await answer_on_phone(integ, phone, south, "rx2", "mic2")
            tracks = await card.evaluate("(() => { const v = document.querySelector('ha-visio-overlay').shadowRoot.querySelector('video.remote'); return v && v.srcObject ? v.srcObject.getAudioTracks().length : 0; })()")
            check(tracks == 1, "the dashboard plays the phone's microphone")
            await card.screenshot(path=f"{SHOTS}/phone_dashboard.png")
            await integ.ws.send_json({"type": "close", "session": "rx2"})
            await integ.ws.send_json({"type": "close", "session": "mic2"})
            await card.locator("ha-visio-overlay .note").wait_for(timeout=8000)
            check(True, "the dashboard shows the call ended")
            check(not errors, f"no page errors {errors}")
            await browser.close()


async def answer_on_phone(integ, phone, south, rx, mic_session):
    if True:
        if True:
            offer = await phone.evaluate("phone.open('rx', 'receive')")
            check(await integ.offer(south, rx, offer) is None, "receive offer answers the call")
            answer = await integ.expect("answer")
            await phone.evaluate("([s, sdp]) => phone.answer(s, sdp)", ["rx", answer["sdp"]])
            mic = await phone.evaluate("phone.open('mic', 'microphone')")
            check(await integ.offer(south, mic_session, mic) is None, "microphone offer joins the call")
            answer = await integ.expect("answer")
            await phone.evaluate("([s, sdp]) => phone.answer(s, sdp)", ["mic", answer["sdp"]])

            # Relay the candidates both ways for a while.
            end = time.time() + 15
            got_video = False
            while time.time() < end:
                names = {"rx": rx, "mic": mic_session}
                local = {v: k for k, v in names.items()}
                for c in await phone.evaluate("phone.take()"):
                    await integ.ws.send_json({"type": "candidate", "session": names[c["session"]], "candidate": c["candidate"]})
                while not integ.msgs.empty():
                    m = integ.msgs.get_nowait()
                    if m["type"] == "candidate" and m["session"] in local:
                        await phone.evaluate("([s, c]) => phone.candidate(s, c)", [local[m["session"]], m["candidate"]])
                got_video = await phone.evaluate("document.getElementById('v').videoWidth > 0")
                if got_video and await phone.evaluate("phone.sent('mic')") > 2000:
                    break
                await asyncio.sleep(0.3)
            check(got_video, "the tablet's camera reaches the phone")
            check(await phone.evaluate("document.getElementById('v').srcObject.getAudioTracks().length") == 1,
                  "the tablet's microphone reaches the phone")
            check(await phone.evaluate("phone.sent('mic')") > 2000, "the phone sends its microphone")


if __name__ == "__main__":
    launch()
    try:
        asyncio.run(main())
    finally:
        for p in procs:
            p.terminate()
    print(f"\n{'ALL PASSED' if not fails else f'{fails} FAILED'}")
    sys.exit(1 if fails else 0)
