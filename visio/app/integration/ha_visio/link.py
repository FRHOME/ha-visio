"""WebSocket link with the HA Visio add-on (see the add-on's integration.py for the messages)."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import aiohttp
from webrtc_models import RTCIceCandidateInit

from homeassistant.components.camera import (
    WebRTCAnswer,
    WebRTCCandidate,
    WebRTCSendMessage,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .const import OFFER_TIMEOUT, SIGNAL_CONTACTS

_LOGGER = logging.getLogger(__name__)

REFUSALS = {
    "no_call": "There is no call from this contact to answer",
    "taken": "The call was answered somewhere else",
    "invalid": "Invalid WebRTC offer",
}


class AddonLink:
    """Keeps a WebSocket to the add-on open, and routes the phone's WebRTC sessions through it."""

    def __init__(self, hass: HomeAssistant, url: str, token: str) -> None:
        self.hass = hass
        self.url = url
        self.token = token
        self.instance = ""
        self.contacts: dict[str, dict[str, Any]] = {}
        self.endpoints: list[str] = []
        self._ws: aiohttp.ClientWebSocketResponse | None = None
        self._task: asyncio.Task | None = None
        self._next_id = 0
        self._results: dict[int, asyncio.Future[str | None]] = {}
        self._sessions: dict[str, WebRTCSendMessage] = {}

    @property
    def connected(self) -> bool:
        return self._ws is not None and not self._ws.closed

    # --- lifecycle ------------------------------------------------------------------
    @callback
    def async_start(self) -> None:
        self._task = self.hass.async_create_background_task(self._run(), "ha_visio add-on link")

    async def async_stop(self) -> None:
        if self._task:
            self._task.cancel()
        if self._ws:
            await self._ws.close()

    async def _run(self) -> None:
        session = async_get_clientsession(self.hass)
        delay = 1
        while True:
            try:
                async with session.ws_connect(
                    self.url, headers={"Authorization": f"Bearer {self.token}"}, heartbeat=30
                ) as ws:
                    self._ws = ws
                    delay = 1
                    _LOGGER.info("Connected to the HA Visio add-on")
                    async for raw in ws:
                        if raw.type != aiohttp.WSMsgType.TEXT:
                            continue
                        try:
                            msg = json.loads(raw.data)
                        except ValueError:
                            continue
                        if isinstance(msg, dict):
                            self._handle(msg)
            except asyncio.CancelledError:
                raise
            except (aiohttp.ClientError, OSError) as err:
                _LOGGER.debug("HA Visio add-on unreachable (%s), retrying in %ss", err, delay)
            finally:
                self._ws = None
                for future in self._results.values():
                    if not future.done():
                        future.set_result("unreachable")
                self._results.clear()
                self._sessions.clear()
                async_dispatcher_send(self.hass, SIGNAL_CONTACTS)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 30)

    async def _send(self, msg: dict[str, Any]) -> bool:
        ws = self._ws
        if ws is None or ws.closed:
            return False
        try:
            await ws.send_json(msg)
        except (aiohttp.ClientError, ConnectionError):
            return False
        return True

    # --- add-on → integration ---------------------------------------------------------
    @callback
    def _handle(self, msg: dict[str, Any]) -> None:
        kind = msg.get("type")
        if kind == "contacts":
            self.instance = str(msg.get("instance", ""))
            self.contacts = {
                str(c["id"]): c for c in msg.get("contacts", []) if isinstance(c, dict) and c.get("id")
            }
            self.endpoints = [str(e) for e in msg.get("endpoints", []) if isinstance(e, str)]
            async_dispatcher_send(self.hass, SIGNAL_CONTACTS)
        elif kind == "result":
            future = self._results.pop(msg.get("id"), None)
            if future and not future.done():
                future.set_result(msg.get("error"))
        elif kind == "answer":
            if send := self._sessions.get(str(msg.get("session"))):
                send(WebRTCAnswer(answer=str(msg.get("sdp", ""))))
        elif kind == "candidate":
            send = self._sessions.get(str(msg.get("session")))
            candidate = msg.get("candidate")
            if send and isinstance(candidate, dict) and candidate.get("candidate"):
                send(WebRTCCandidate(RTCIceCandidateInit(
                    candidate=str(candidate["candidate"]),
                    sdp_mid=candidate.get("sdpMid"),
                    sdp_m_line_index=candidate.get("sdpMLineIndex"),
                )))
        elif kind == "ended":
            # The phone hears about the end through its notification (clear_notification), which ends
            # the call cleanly; the sessions are only forgotten here.
            for session in msg.get("sessions", []):
                self._sessions.pop(str(session), None)

    # --- integration → add-on ---------------------------------------------------------
    async def async_offer(
        self, contact_id: str, session_id: str, sdp: str, send_message: WebRTCSendMessage
    ) -> None:
        """Answer the call from `contact_id` with this WebRTC offer, or raise why it cannot be."""
        self._next_id += 1
        msg_id = self._next_id
        future: asyncio.Future[str | None] = self.hass.loop.create_future()
        self._results[msg_id] = future
        self._sessions[session_id] = send_message
        sent = await self._send({
            "type": "offer", "id": msg_id, "contact": contact_id, "session": session_id, "sdp": sdp,
        })
        try:
            error = await asyncio.wait_for(future, OFFER_TIMEOUT) if sent else "unreachable"
        except TimeoutError:
            error = "unreachable"
        finally:
            self._results.pop(msg_id, None)
        if error:
            self._sessions.pop(session_id, None)
            raise HomeAssistantError(REFUSALS.get(error, "The HA Visio add-on is unreachable"))

    async def async_candidate(self, session_id: str, candidate: RTCIceCandidateInit) -> None:
        await self._send({
            "type": "candidate",
            "session": session_id,
            "candidate": {
                "candidate": candidate.candidate,
                "sdpMid": candidate.sdp_mid,
                "sdpMLineIndex": candidate.sdp_m_line_index,
            },
        })

    @callback
    def async_close(self, session_id: str) -> None:
        if self._sessions.pop(session_id, None) is not None:
            self.hass.async_create_task(self._send({"type": "close", "session": session_id}))

    async def async_end_call(self, call_id: str, reason: str) -> None:
        await self._send({"type": "end", "call": call_id, "reason": reason})

    def contact_name(self, contact_id: str) -> str:
        return str(self.contacts.get(contact_id, {}).get("name") or contact_id)

    def is_online(self, contact_id: str) -> bool:
        return self.connected and bool(self.contacts.get(contact_id, {}).get("online"))

