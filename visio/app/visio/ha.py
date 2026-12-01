"""Small client for the local Home Assistant, through the Supervisor proxy.

Uses only the add-on's own SUPERVISOR_TOKEN: no user token is ever needed.
"""

from __future__ import annotations

import logging

import aiohttp

from .config import SUPERVISOR_TOKEN, SUPERVISOR_URL

log = logging.getLogger("visio")

SENSOR = "sensor.ha_visio"


class HomeAssistant:
    def __init__(self) -> None:
        self.session: aiohttp.ClientSession | None = None
        self.slug: str | None = None
        self.ingress_entry: str | None = None
        self.hostname: str | None = None

    async def start(self) -> None:
        if not SUPERVISOR_TOKEN:
            log.error("SUPERVISOR_TOKEN is missing: Home Assistant cannot be reached")
        self.session = aiohttp.ClientSession(
            headers={"Authorization": f"Bearer {SUPERVISOR_TOKEN}"},
            timeout=aiohttp.ClientTimeout(total=10),
        )
        await self.load_slug()

    async def stop(self) -> None:
        if self.session:
            await self.session.close()

    async def _get(self, path: str) -> dict | None:
        if not self.session:
            return None
        try:
            async with self.session.get(f"{SUPERVISOR_URL}{path}") as r:
                if r.status != 200:
                    return None
                return await r.json()
        except Exception as err:  # noqa: BLE001
            log.debug("GET %s failed: %s", path, err)
            return None

    async def _post(self, path: str, body: dict) -> bool:
        if not self.session:
            return False
        try:
            async with self.session.post(f"{SUPERVISOR_URL}{path}", json=body) as r:
                if r.status >= 400:
                    log.warning("POST %s → HTTP %s %s", path, r.status, (await r.text())[:200])
                    return False
                return True
        except Exception as err:  # noqa: BLE001
            log.warning("POST %s failed: %s", path, err)
            return False

    async def load_slug(self) -> None:
        if self.slug:
            return
        data = await self._get("/addons/self/info")
        if data:
            info = data.get("data", {})
            self.slug = info.get("slug")
            self.ingress_entry = info.get("ingress_entry")
            self.hostname = info.get("hostname")
            log.info("Add-on slug: %s", self.slug)

    async def host_ips(self) -> list[str]:
        """IPv4 addresses of the host, to suggest a peer URL."""
        data = await self._get("/network/info")
        ips: list[str] = []
        for iface in (data or {}).get("data", {}).get("interfaces", []):
            if not iface.get("enabled", True) or not iface.get("connected", True):
                continue
            for addr in (iface.get("ipv4") or {}).get("address", []) or []:
                ips.append(addr.split("/")[0])
        return ips

    async def post_core(self, path: str, body: dict) -> bool:
        """POST to the Core REST API (path starting with /api/)."""
        return await self._post(f"/core{path}", body)

    async def call_service(self, service: str, data: dict | None = None) -> bool:
        if not service or "." not in service:
            return False
        domain, name = service.split(".", 1)
        return await self._post(f"/core/api/services/{domain}/{name}", data or {})

    async def state(self, entity_id: str) -> str | None:
        data = await self._get(f"/core/api/states/{entity_id}")
        return (data or {}).get("state")

    async def fire_event(self, event: str, data: dict) -> None:
        await self._post(f"/core/api/events/{event}", data)

    async def publish(self, state: str, **attrs) -> None:
        await self._post(
            f"/core/api/states/{SENSOR}",
            {"state": state, "attributes": {
                "friendly_name": "HA Visio", "icon": "mdi:phone-in-talk",
                "ingress_entry": self.ingress_entry, "addon_slug": self.slug, **attrs}},
        )

    async def core_ws(self, *commands: dict) -> list:
        """Run commands on the Core WebSocket API (through the Supervisor proxy)."""
        assert self.session
        results = []
        ws_url = SUPERVISOR_URL.replace("http", "ws", 1) + "/core/websocket"
        async with self.session.ws_connect(ws_url) as ws:
            msg = await ws.receive_json(timeout=10)
            if msg.get("type") == "auth_required":
                await ws.send_json({"type": "auth", "access_token": SUPERVISOR_TOKEN})
                msg = await ws.receive_json(timeout=10)
            if msg.get("type") != "auth_ok":
                raise PermissionError(f"Core websocket auth failed: {msg.get('type')}")
            for i, cmd in enumerate(commands, start=1):
                await ws.send_json({"id": i, **cmd})
                while True:
                    res = await ws.receive_json(timeout=15)
                    if res.get("id") == i:
                        break
                if not res.get("success"):
                    raise RuntimeError(f"{cmd.get('type')}: {res.get('error')}")
                results.append(res.get("result"))
        return results
