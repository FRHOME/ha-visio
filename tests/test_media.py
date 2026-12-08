"""Audio and video calls like a phone app: an audio call starts without camera, the camera can be turned
on and off during the call (the other side then sees it, without renegotiation), a video call can be
answered with audio only, and the speaker toggle reflects where the sound goes."""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
import test_browser_e2e as T  # noqa: E402  (reuses its two instances and their pairing)
from playwright.async_api import async_playwright  # noqa: E402

FAILS = []


def check(label, ok, extra=""):
    print(("  OK   " if ok else "  FAIL ") + label, extra)
    if not ok:
        FAILS.append(label)


async def remote_video(pg, timeout=12000):
    """True once the page shows the other side's picture (not the name placeholder)."""
    try:
        await pg.wait_for_function("document.getElementById('peer').hidden && document.getElementById('remote').videoWidth > 0",
                                   timeout=timeout)
        return True
    except Exception:
        return False


async def visible(pg, sel, want, timeout=8000):
    try:
        await pg.locator(sel).wait_for(state="visible" if want else "hidden", timeout=timeout)
        return True
    except Exception:
        return False


async def remote_placeholder(pg, timeout=12000):
    try:
        await pg.wait_for_function("!document.getElementById('peer').hidden", timeout=timeout)
        return True
    except Exception:
        return False


async def main():
    await T.setup()
    await asyncio.sleep(2)
    async with async_playwright() as p:
        browser = await p.chromium.launch(args=[
            "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
        ca = await browser.new_context(locale="fr-FR", extra_http_headers={"X-Remote-User-Name": "lucas"})
        cb = await browser.new_context(locale="fr-FR", user_agent="Mozilla/5.0 (Linux; Android 13) KioskSatellite/1.4 Chrome/120")
        pa, pb = await ca.new_page(), await cb.new_page()
        errors = []
        for pg in (pa, pb):
            pg.on("pageerror", lambda e: errors.append(str(e)))
        await pa.goto(T.A + "/"); await pb.goto(T.B + "/")
        await pa.wait_for_selector(".target:not(.dim) .kind")

        # 1. Audio call: no camera on either side, each shows the other's name.
        await pa.locator(".target", has_text="Tablette salon").locator(".kind.audio").click()
        await pb.wait_for_selector("#in.on", timeout=8000)
        title = await pb.locator("#inTitle").inner_text()
        check("the tablet sees an audio call", "audio" in title.lower(), title)
        check("an audio call offers a single answer button", await pb.locator("#btnAcceptAudio").is_hidden())
        await pb.click("#btnAccept")
        await pa.wait_for_selector("#call.on", timeout=8000)
        await asyncio.sleep(2)
        check("no camera at the caller", await pa.locator("#local").is_hidden())
        check("caller shows the tablet's name", await remote_placeholder(pa, 3000))
        check("tablet shows the caller's name", await remote_placeholder(pb, 3000))
        check("a computer has no speaker button", await pa.locator("#btnSpk").is_hidden())

        # 2. The caller turns the camera on: the tablet sees it, without a new negotiation.
        await pa.click("#btnCam")
        check("caller's preview appears", await visible(pa, "#local", True))
        check("tablet now sees the caller", await remote_video(pb))
        # 3. And off again: the tablet falls back to the name.
        await pa.click("#btnCam")
        check("caller's preview hidden again", await visible(pa, "#local", False))
        check("tablet shows the name again", await remote_placeholder(pb, 15000))
        # 4. The tablet turns its own camera on (it answered audio).
        await pb.click("#btnCam")
        check("caller now sees the tablet", await remote_video(pa))
        # 5. On a phone browser without an earpiece output, the speaker stays on and the page says why.
        await pa.evaluate("Object.defineProperty(navigator, 'userAgent', { get: () => 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)' })")
        await pa.click("#btnMic"); await pa.click("#btnMic")      # refreshes the controls
        check("phone: the speaker button shows", await visible(pa, "#btnSpk", True))
        check("phone without earpiece: shown as loudspeaker", await pa.locator("#btnSpk").evaluate("b => b.classList.contains('on')"))
        await pa.click("#btnSpk")
        await visible(pa, "#msg", True)
        msg = await pa.locator("#msg").inner_text()
        check("no earpiece here: the page says so", "haut-parleur" in msg.lower() or "loudspeaker" in msg.lower(), msg)
        await pa.click("#btnHang")
        await pb.wait_for_selector("#end.on", timeout=8000)

        # 6. Video call answered with audio only.
        await pb.wait_for_selector("#home.on", timeout=8000)
        await pa.wait_for_selector("#home.on", timeout=8000)
        await pa.locator(".target", has_text="Tablette salon").locator(".kind:not(.audio)").click()
        await pb.wait_for_selector("#in.on", timeout=8000)
        title = await pb.locator("#inTitle").inner_text()
        check("the tablet sees a video call", "vidéo" in title.lower() or "video" in title.lower(), title)
        check("a video call can be answered in audio", await pb.locator("#btnAcceptAudio").is_visible())
        await pb.click("#btnAcceptAudio")
        check("the tablet sees the caller's video", await remote_video(pb))
        check("the caller sees only the tablet's name", await remote_placeholder(pa))
        check("tablet camera off", await pb.locator("#local").is_hidden())
        await pa.click("#btnHang")
        await pb.wait_for_selector("#end.on", timeout=8000)
        check("no page errors", not errors, errors)
        await browser.close()


if __name__ == "__main__":
    T.launch()
    try:
        asyncio.run(main())
    finally:
        for pr in T.procs:
            pr.terminate()
    print("MEDIA PASSED" if not FAILS else f"FAILED: {FAILS}")
    sys.exit(1 if FAILS else 0)
