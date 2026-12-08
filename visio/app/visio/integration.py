"""Link with the HA Visio integration, which runs inside Home Assistant Core.

The integration turns each contact into a camera entity (camera.ha_visio_<contact>) with two-way
audio. When a phone answers an incoming call through the Home Assistant companion app, the app opens
that camera's WebRTC stream like any other camera; the integration hands the WebRTC offers and ICE
candidates to this add-on, which relays them to the caller's browser through the peer link. Audio
and video then flow directly between the caller's screen and the phone.

The add-on installs the integration itself (/config/custom_components/ha_visio) and leaves it the
address and secret to reach this link in `addon.json`, next to its code. The link is a WebSocket on
the add-on's internal port; it is not reachable through ingress and needs that secret.

Messages, as JSON objects:

  integration → add-on
    {"type": "offer", "id": n, "contact": contact_id, "session": s, "sdp": "..."}
    {"type": "candidate", "session": s, "candidate": {"candidate", "sdpMid", "sdpMLineIndex"}}
    {"type": "close", "session": s}
    {"type": "end", "call": call_id, "reason": "declined" | "hangup"}

  add-on → integration
    {"type": "contacts", "instance": name, "contacts": [{"id", "name", "online"}], "endpoints": [name]}
    {"type": "result", "id": n, "error": null | "no_call" | "taken" | "invalid"}
    {"type": "answer", "session": s, "sdp": "..."}
    {"type": "candidate", "session": s, "candidate": {...}}
    {"type": "ended", "call": call_id, "sessions": [s, ...]}
"""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import os
import shutil
from pathlib import Path

import aiohttp
from aiohttp import web

from .calls import CallManager
from .config import INGRESS_PORT, VERSION
from .ha import HomeAssistant
from .store import Store

log = logging.getLogger("visio")

DOMAIN = "ha_visio"
HA_CONFIG = Path(os.environ.get("VISIO_HA_CONFIG", "/homeassistant"))
SOURCE_DIR = Path(__file__).resolve().parent.parent / "integration" / DOMAIN
PATH = "/integration/ws"


class IntegrationLink:
    def __init__(self, store: Store, calls: CallManager, ha: HomeAssistant) -> None:
        self.store, self.calls, self.ha = store, calls, ha
        self.ws: web.WebSocketResponse | None = None
        calls.phone_relay = self.from_call

    @property
    def connected(self) -> bool:
        return self.ws is not None and not self.ws.closed

    async def send(self, msg: dict) -> None:
        ws = self.ws
        if ws is None or ws.closed:
            return
        try:
            await ws.send_json(msg)
        except Exception:  # noqa: BLE001
            pass

    # --- add-on → integration ---------------------------------------------------------
    async def push_contacts(self, _peer_id: str | None = None) -> None:
        assert self.calls.peers
        await self.send({
            "type": "contacts",
            "instance": self.calls.peers.my_name,
            "contacts": [
                {"id": c["id"], "name": c["name"], "online": self.calls.online(c["id"])}
                for c in self.store.contacts
            ],
            "endpoints": [e["name"] for e in self.store.endpoints],
        })

    async def from_call(self, msg: dict) -> None:
        """What the call manager sends to a phone: signalling from the caller's browser, or the end."""
        kind = msg.get("type")
        if kind == "signal":
            data = msg.get("data") if isinstance(msg.get("data"), dict) else {}
            session = str(data.get("session", ""))
            if not session:
                return
            sdp = data.get("sdp")
            if isinstance(sdp, dict) and sdp.get("type") == "answer":
                await self.send({"type": "answer", "session": session, "sdp": str(sdp.get("sdp", ""))})
            elif isinstance(data.get("ice"), dict):
                await self.send({"type": "candidate", "session": session, "candidate": data["ice"]})
        elif kind in ("ended", "taken"):
            await self.send({"type": "ended", "call": msg.get("call"), "sessions": msg.get("sessions", [])})

    # --- integration → add-on ---------------------------------------------------------
    async def handle(self, msg: dict) -> None:
        kind = msg.get("type")
        session = str(msg.get("session", ""))[:128]
        if kind == "offer":
            error = await self.calls.phone_offer(str(msg.get("contact", "")), session, str(msg.get("sdp", "")))
            if error:
                log.info("Phone offer for contact %s refused: %s", msg.get("contact"), error)
            await self.send({"type": "result", "id": msg.get("id"), "error": error})
        elif kind == "candidate":
            await self.calls.phone_candidate(session, msg.get("candidate"))
        elif kind == "close":
            await self.calls.phone_close(session)
        elif kind == "end" and msg.get("reason") in ("declined", "hangup"):
            await self.calls.phone_end(str(msg.get("call", "")), msg["reason"])

    async def websocket(self, request: web.Request) -> web.StreamResponse:
        expected = f"Bearer {self.store.integration_token}"
        if not hmac.compare_digest(request.headers.get("Authorization", ""), expected):
            return web.Response(status=401, text="Unauthorized")
        ws = web.WebSocketResponse(heartbeat=20, max_msg_size=256 * 1024)
        await ws.prepare(request)
        if self.connected:
            await self.ws.close()  # a reloaded integration replaces the previous link
        self.ws = ws
        log.info("HA Visio integration connected")
        await self.push_contacts()
        try:
            async for raw in ws:
                if raw.type != aiohttp.WSMsgType.TEXT:
                    continue
                try:
                    msg = json.loads(raw.data)
                except ValueError:
                    continue
                if isinstance(msg, dict):
                    try:
                        await self.handle(msg)
                    except Exception:  # noqa: BLE001
                        log.exception("Integration message failed")
        finally:
            if self.ws is ws:
                self.ws = None
                log.info("HA Visio integration disconnected")
        return ws


async def install_integration(
    ha: HomeAssistant, store: Store, config_dir: Path = HA_CONFIG, notify_restart: bool = True
) -> bool:
    """Copy the integration into Home Assistant and set it up once Core has loaded it.

    A new custom integration is only found when Core starts, so the very first time this asks for a
    restart (persistent notification); afterwards the config entry is created without any input.
    Returns whether the integration is set up.
    """
    if not config_dir.is_dir() or not SOURCE_DIR.is_dir():
        log.warning("Home Assistant config folder not mapped: phone calls (HA Visio integration) not installed")
        return True
    dst = config_dir / "custom_components" / DOMAIN
    await ha.load_slug()
    host = ha.hostname or "localhost"
    link = {"url": f"http://{host}:{INGRESS_PORT}{PATH}", "token": store.integration_token, "version": VERSION,
            "slug": ha.slug or ""}
    changed = _sync_tree(SOURCE_DIR, dst)
    link_file = dst / "addon.json"
    text = json.dumps(link, indent=2)
    if not link_file.exists() or link_file.read_text() != text:
        link_file.write_text(text)
        os.chmod(link_file, 0o600)
        changed = True
    if changed:
        log.info("HA Visio integration written to %s", dst)

    try:
        (manifest,) = await ha.core_ws({"type": "manifest/get", "integration": DOMAIN})
    except Exception:  # noqa: BLE001
        manifest = None
    if not manifest or manifest.get("version") != VERSION:
        if not notify_restart:
            return False
        log.info("Home Assistant must be restarted to load the HA Visio integration %s", VERSION)
        await ha.call_service("persistent_notification.create", {
            "notification_id": "ha_visio_restart",
            "title": "HA Visio",
            "message": "Restart Home Assistant to finish installing HA Visio: calls can then also ring "
                       "on phones with the Home Assistant app. / Redémarrez Home Assistant pour terminer "
                       "l'installation de HA Visio : les appels pourront aussi sonner sur les téléphones.",
        })
        return False
    try:
        (entries,) = await ha.core_ws({"type": "config_entries/get", "domain": DOMAIN})
    except Exception as err:  # noqa: BLE001
        log.warning("Could not read the HA Visio config entries: %s", err)
        return False
    if not entries:
        # The integration's first step needs no input: starting its flow creates the entry.
        if await ha.post_core("/api/config/config_entries/flow", {"handler": DOMAIN}):
            log.info("HA Visio integration set up")
        else:
            log.warning("Could not set up the HA Visio integration: add it from Settings → Devices & services")
            return False
    await ha.call_service("persistent_notification.dismiss", {"notification_id": "ha_visio_restart"})
    return True


def _sync_tree(src: Path, dst: Path) -> bool:
    """Make dst a copy of src (addon.json aside); returns whether anything changed."""
    changed = False
    dst.mkdir(parents=True, exist_ok=True)
    wanted = set()
    for path in src.rglob("*"):
        if "__pycache__" in path.parts:
            continue
        rel = path.relative_to(src)
        wanted.add(rel)
        target = dst / rel
        if path.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        elif not target.exists() or target.read_bytes() != path.read_bytes():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
            changed = True
    for path in sorted(dst.rglob("*"), reverse=True):
        rel = path.relative_to(dst)
        if rel == Path("addon.json") or "__pycache__" in rel.parts or rel in wanted:
            continue
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
        else:
            path.unlink(missing_ok=True)
        changed = True
    return changed


async def watch(ha: HomeAssistant, store: Store) -> None:
    """Install the integration, then wait for Core to load it and set it up.

    The add-on keeps running while Core restarts, so this checks every minute until the entry
    exists, asking for the restart only once.
    """
    await asyncio.sleep(5)  # Core may still be starting with the add-on
    asked = False
    while True:
        try:
            if await install_integration(ha, store, notify_restart=not asked):
                return
            asked = True
        except Exception:  # noqa: BLE001
            log.exception("Installing the HA Visio integration failed")
        await asyncio.sleep(60)
