"""Integration test: a phone answers a call through the HA Visio integration link.

North has the integration (faked here: it speaks the link's protocol over its WebSocket); South's
wall tablet calls Alice in North, and the phone answers with two WebRTC offers (receive, microphone),
the way the Home Assistant iOS app opens a camera's stream with two-way audio.
"""
import asyncio, json, os, re, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
import aiohttp

# The version Core reports for the loaded integration: the add-on's own.
ADDON_VERSION = re.search(r'^version:\s*"([^"]+)"', open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "visio", "config.yaml")).read(), re.M).group(1)

sys.path.insert(0, HERE)
from test_two_instances import Browser, api, check, remote, wait_online  # noqa: E402
import test_two_instances as base  # noqa: E402

A = "http://127.0.0.1:18099"; B = "http://127.0.0.1:28099"
A_PEER = "http://127.0.0.1:18100"; B_PEER = "http://127.0.0.1:28100"
SUP_LOG_A = "/tmp/visio-sup-a.log"
procs = []


class Integration:
    """The HA Visio integration, as the add-on sees it."""

    def __init__(self, s, token):
        self.s, self.token, self.msgs, self.n = s, token, asyncio.Queue(), 0

    async def open(self):
        self.ws = await self.s.ws_connect(A + "/integration/ws", headers={"Authorization": f"Bearer {self.token}"})
        self.task = asyncio.create_task(self._pump())

    async def _pump(self):
        async for m in self.ws:
            await self.msgs.put(json.loads(m.data))

    async def expect(self, kind, timeout=8):
        end = time.time() + timeout
        while True:
            m = await asyncio.wait_for(self.msgs.get(), max(0.1, end - time.time()))
            if m["type"] == kind:
                return m

    async def offer(self, contact, session, sdp="v=0 offer"):
        self.n += 1
        await self.ws.send_json({"type": "offer", "id": self.n, "contact": contact, "session": session, "sdp": sdp})
        res = await self.expect("result")
        return res["error"]


def events(name):
    return [json.loads(l)["body"] for l in open(SUP_LOG_A) if json.loads(l)["path"] == f"/core/api/events/{name}"]


async def main():
    async with aiohttp.ClientSession() as s:
        print("Setup")
        _, tab = await api(s, B, "POST", "/api/endpoints", {"name": "Tablette", "kind": "screen", "match_user_agent": "KioskSatellite"})
        _, alice = await api(s, A, "POST", "/api/endpoints", {"name": "Alice", "kind": "person", "match_users": ["alice"]})
        _, inv = await api(s, A, "POST", "/api/invite", {"url": A_PEER})
        await api(s, B, "POST", "/api/join", {"code": inv["code"], "url": B_PEER})
        sa = await wait_online(s, A); sb = await wait_online(s, B)
        south_id, north_id = sa["contacts"][0]["id"], sb["contacts"][0]["id"]

        print("Integration installed by the add-on")
        cc = "/tmp/visio-north/haconfig/custom_components/ha_visio"
        for _ in range(60):
            if os.path.exists(cc + "/addon.json"):
                break
            await asyncio.sleep(0.25)
        link = json.load(open(cc + "/addon.json"))
        token = json.load(open("/tmp/visio-north/visio.json"))["integration_token"]
        check(link["token"] == token and link["url"] == "http://127.0.0.1:18099/integration/ws", "addon.json gives the link and its secret")
        check(os.path.exists(cc + "/camera.py") and json.load(open(cc + "/manifest.json"))["version"] == link["version"],
              "integration files copied, same version as the add-on")
        flows = [json.loads(l) for l in open(SUP_LOG_A) if "config_entries/flow" in json.loads(l)["path"]]
        check(flows and flows[0]["body"] == {"handler": "ha_visio"}, "config entry created once Core has the integration")


async def phone_flow():
    async with aiohttp.ClientSession() as s:
        sa = remote((await api(s, A, "GET", "/api/state"))[1]); sb = remote((await api(s, B, "GET", "/api/state"))[1])
        south_id, north_id = sa["contacts"][0]["id"], sb["contacts"][0]["id"]
        alice_id = sb["contacts"][0]["endpoints"][0]["id"]
        token = json.load(open("/tmp/visio-north/visio.json"))["integration_token"]

        integ = Integration(s, token)
        await integ.open()
        contacts = await integ.expect("contacts")
        check(contacts["contacts"] == [{"id": south_id, "name": "south", "online": True}], "integration gets the contacts")
        check(contacts["endpoints"] == ["Alice"], "integration gets this home's screens and people")

        print("Phone answers: two offers, candidates, hang-up")
        tablet = Browser(s, B, {"User-Agent": "Mozilla/5.0 KioskSatellite/1.0"})
        screen = Browser(s, A, {"X-Remote-User-Name": "alice"})
        await tablet.open(); await screen.open()
        open(SUP_LOG_A, "w").close()
        check(await integ.offer(south_id, "s0") == "no_call", "no call: offer refused")
        await tablet.send(type="call", contact=north_id, endpoint=alice_id)
        call_id = (await tablet.expect("calling"))["call"]
        await screen.expect("incoming")
        await asyncio.sleep(0.5)
        inc = events("ha_visio_incoming")
        check(inc and inc[0]["contact_id"] == south_id and inc[0]["ring_duration"] == 3, "ha_visio_incoming names the contact")

        check(await integ.offer(south_id, "s1", "v=0 receive") is None, "first offer answers the call")
        await screen.expect("taken")
        acc = await tablet.expect("accepted")
        check(acc.get("phone") is True, "caller told the phone makes the offers")
        sig = await tablet.expect("signal")
        check(sig["data"] == {"session": "s1", "sdp": {"type": "offer", "sdp": "v=0 receive"}}, "caller gets the phone's offer")
        await asyncio.sleep(0.3)
        ans = events("ha_visio_answered")
        check(ans and ans[-1]["phone"] is True and ans[-1]["contact_id"] == south_id, "ha_visio_answered says a phone answered")

        await tablet.send(type="signal", call=call_id, data={"session": "s1", "sdp": {"type": "answer", "sdp": "v=0 answer"}})
        a = await integ.expect("answer")
        check(a == {"type": "answer", "session": "s1", "sdp": "v=0 answer"}, "phone gets the caller's answer")
        ice = {"candidate": "candidate:1 1 udp 1 192.168.1.2 5000 typ host", "sdpMid": "0", "sdpMLineIndex": 0}
        await tablet.send(type="signal", call=call_id, data={"session": "s1", "ice": ice})
        c = await integ.expect("candidate")
        check(c == {"type": "candidate", "session": "s1", "candidate": ice}, "phone gets the caller's candidates")
        await integ.ws.send_json({"type": "candidate", "session": "s1", "candidate": ice})
        sig = await tablet.expect("signal")
        check(sig["data"] == {"session": "s1", "ice": ice}, "caller gets the phone's candidates")

        check(await integ.offer(south_id, "s2", "v=0 microphone") is None, "second offer (microphone) joins the call")
        sig = await tablet.expect("signal")
        check(sig["data"]["session"] == "s2" and sig["data"]["sdp"]["sdp"] == "v=0 microphone", "caller gets the microphone offer")

        await integ.ws.send_json({"type": "close", "session": "s1"})
        await asyncio.sleep(0.3)
        check(tablet.msgs.empty(), "closing one connection keeps the call")
        await integ.ws.send_json({"type": "close", "session": "s2"})
        end = await tablet.expect("ended")
        check(end["reason"] == "hangup", "closing the last connection hangs up")
        await asyncio.sleep(0.3)
        ended = events("ha_visio_ended")
        check(ended and ended[-1]["contact_id"] == south_id, "ha_visio_ended names the contact")

        print("Phone declines")
        await tablet.send(type="call", contact=north_id, endpoint=alice_id)
        call_id = (await tablet.expect("calling"))["call"]
        await screen.expect("incoming")
        await integ.ws.send_json({"type": "end", "call": call_id, "reason": "hangup"})
        await asyncio.sleep(0.3)
        check(tablet.msgs.empty() or all(m["type"] == "ringing" for m in list(tablet.msgs._queue)), "hang-up of a ringing call ignored")
        await integ.ws.send_json({"type": "end", "call": call_id, "reason": "declined"})
        end = await tablet.expect("ended")
        check(end["reason"] == "declined", "decline ends the ringing call")

        print("Caller hangs up a call carried by the phone")
        await tablet.send(type="call", contact=north_id, endpoint=alice_id)
        call_id = (await tablet.expect("calling"))["call"]
        await screen.expect("incoming")
        check(await integ.offer(south_id, "s3") is None, "phone answers")
        await tablet.expect("accepted")
        await tablet.send(type="hangup", call=call_id)
        gone = await integ.expect("ended")
        check(gone["call"] == call_id and gone["sessions"] == ["s3"], "integration told the call ended, with its sessions")

        print("A screen answered first")
        await tablet.send(type="call", contact=north_id, endpoint=alice_id)
        inc = await screen.expect("incoming")
        await screen.send(type="accept", call=inc["call"])
        await tablet.expect("accepted")
        check(await integ.offer(south_id, "s4") == "no_call", "phone cannot take a call already answered")
        await screen.send(type="hangup", call=inc["call"])


async def wrong_secret():
    async with aiohttp.ClientSession() as s:
        try:
            await s.ws_connect(A + "/integration/ws", headers={"Authorization": "Bearer nope"})
            check(False, "wrong secret refused")
        except aiohttp.WSServerHandshakeError as err:
            check(err.status == 401, "wrong secret refused")
        try:
            await s.ws_connect(A + "/integration/ws")
            check(False, "no secret refused")
        except aiohttp.WSServerHandshakeError as err:
            check(err.status == 401, "no secret refused")


async def run_all():
    await main()
    print("Link authentication")
    await wrong_secret()
    await phone_flow()


if __name__ == "__main__":
    subprocess.run(f"rm -rf /tmp/visio-north /tmp/visio-south {SUP_LOG_A} /tmp/visio-sup-b.log", shell=True)
    env = {**os.environ, "FAKE_INTEGRATION_VERSION": ADDON_VERSION}
    procs.append(subprocess.Popen([sys.executable, os.path.join(HERE, "fake_supervisor.py"), "19000", SUP_LOG_A], env=env))
    procs.append(subprocess.Popen([sys.executable, os.path.join(HERE, "fake_supervisor.py"), "29000", "/tmp/visio-sup-b.log"]))
    for name, ing, peer, sup in (("north", 18099, 18100, 19000), ("south", 28099, 28100, 29000)):
        procs.append(subprocess.Popen([os.path.join(HERE, "run.sh"), name, str(ing), str(peer), str(sup)]))
    time.sleep(2)
    try:
        asyncio.run(run_all())
    finally:
        for p in procs:
            p.terminate()
    print(f"\n{'ALL PASSED' if not base.fails else f'{base.fails} FAILED'}")
    sys.exit(1 if base.fails else 0)
