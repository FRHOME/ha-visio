"""SIP phones as HA Visio endpoints, through a WebRTC-capable PBX.

A local endpoint of kind "phone" is a SIP device: an IP phone, a door station, a smart speaker with a
SIP client… It has the extension the PBX knows it by. Through the PBX:

- When an HA Visio call rings it, the bridge calls its extension. When the device picks up, the PBX
  makes a WebRTC offer, the bridge answers the HA Visio call for the device, and the caller's browser
  answers that offer like it answers a phone (`call.accept` with `phone`, one session).
- When the device dials the dial code of a contact or of a local endpoint, the PBX routes the call to
  HA Visio. The bridge places an HA Visio call on the device's behalf; once someone answers, their
  browser answers the PBX's offer.

The media never go through the add-on: browser ⇄ PBX ⇄ device.
"""

from __future__ import annotations

import logging
import uuid

from .calls import LOCAL, Call, CallManager, Client
from .sip import IncomingCall, OutgoingCall, SipAgent
from .store import Store

log = logging.getLogger("visio")

# How an HA Visio call that a SIP device placed ends, as a SIP status for the device.
END_STATUS = {"declined": 603, "busy": 486, "unavailable": 480, "offline": 480, "missed": 480,
              "cancelled": 487, "disconnected": 480}
ERROR_STATUS = {"busy_local": 486, "unknown_contact": 404, "offline": 480, "unavailable": 404}


class SipDevice(Client):
    """A SIP device that picked up an HA Visio call: it stands for a browser in the call manager."""

    def __init__(self, dialog: OutgoingCall, endpoint_id: str, name: str) -> None:
        super().__init__(ws=None, user_id="", display=name, endpoints={endpoint_id})
        self.dialog = dialog
        self.session = uuid.uuid4().hex
        self.acked = False

    async def send(self, msg: dict) -> None:
        kind = msg.get("type")
        data = msg.get("data") if isinstance(msg.get("data"), dict) else {}
        if kind == "signal" and data.get("session") == self.session and not self.acked:
            sdp = data.get("sdp") if isinstance(data.get("sdp"), dict) else {}
            if sdp.get("type") == "answer" and sdp.get("sdp"):
                self.acked = True
                await self.dialog.ack(sdp["sdp"])
        elif kind in ("ended", "taken"):
            if not self.acked:
                self.acked = True
                await self.dialog.ack("")
            await self.dialog.bye()


class SipCaller(Client):
    """A SIP device placing an HA Visio call: it stands for the caller's browser."""

    def __init__(self, bridge: "SipBridge", dialog: IncomingCall, endpoint: dict | None) -> None:
        name = (endpoint or {}).get("name") or dialog.caller_name or dialog.caller or "SIP"
        super().__init__(ws=None, user_id="", display=name, endpoints={endpoint["id"]} if endpoint else set())
        self.bridge = bridge
        self.dialog = dialog

    async def send(self, msg: dict) -> None:
        kind = msg.get("type")
        cm = self.bridge.calls
        if kind == "calling":
            self.call_id = msg.get("call")
        elif kind == "ringing":
            await self.dialog.ringing()
        elif kind == "error":
            await self.dialog.reject(ERROR_STATUS.get(str(msg.get("code")), 480))
        elif kind == "accepted":
            if msg.get("phone"):
                # Answered on a phone, which makes its own offers: two offers cannot meet. Not supported.
                log.info("A phone answered a call from a SIP device: not supported, hanging up")
                await cm.from_client(self, {"type": "hangup", "call": msg.get("call")})
                return
            await cm.from_client(self, {
                "type": "signal", "call": msg.get("call"),
                "data": {"sdp": {"type": "offer", "sdp": self.dialog.offer}},
            })
        elif kind == "signal":
            data = msg.get("data") if isinstance(msg.get("data"), dict) else {}
            sdp = data.get("sdp") if isinstance(data.get("sdp"), dict) else {}
            if sdp.get("type") == "answer" and sdp.get("sdp"):
                await self.dialog.accept(sdp["sdp"])
        elif kind == "ended":
            self.call_id = None
            if self.dialog.accepted:
                await self.dialog.bye()
            else:
                await self.dialog.reject(END_STATUS.get(str(msg.get("reason")), 480))


class SipBridge:
    def __init__(self, store: Store, opts: dict, calls: CallManager) -> None:
        self.store = store
        self.calls = calls
        self.agent = SipAgent(
            url=opts["sip_server"].strip(), user=opts.get("sip_username", "").strip(),
            password=opts.get("sip_password", ""), domain=opts.get("sip_domain", "").strip(),
            verify_tls=bool(opts.get("sip_verify_tls", True)),
        )
        self.agent.on_invite = self.incoming
        self.agent.on_state = self._on_state
        self.ringing: dict[str, dict[str, OutgoingCall]] = {}   # call id → endpoint id → SIP call
        calls.sip = self

    @property
    def status(self) -> dict:
        return {"enabled": True, "registered": self.agent.registered, "error": self.agent.error, "user": self.agent.user}

    async def _on_state(self, registered: bool, error: str) -> None:
        await self.calls.push_directory()

    def start(self) -> None:
        self.agent.start()

    async def stop(self) -> None:
        await self.agent.stop()

    # --- HA Visio → SIP device --------------------------------------------------------
    def ring(self, call: Call, endpoints: list[dict]) -> None:
        """Ring the SIP devices among the endpoints an incoming HA Visio call targets."""
        for ep in endpoints:
            if ep.get("kind") != "phone" or not ep.get("sip_number"):
                continue
            if not self.agent.registered:
                log.warning("Cannot ring %s: not registered to the PBX", ep["name"])
                continue
            dialog = self.agent.call(ep["sip_number"], self._caller_name(call))
            self.ringing.setdefault(call.id, {})[ep["id"]] = dialog
            drop_in = bool(ep.get("answer_service")) and bool(call.caller_endpoints & set(ep.get("drop_in_from") or []))
            dialog.on_ringing = (lambda e=ep, d=dialog: self._drop_in(e, d)) if drop_in else self._noop
            dialog.on_answer = lambda offer, c=call, e=ep, d=dialog: self._device_answered(c, e, d, offer)
            dialog.on_failed = lambda status, c=call, e=ep: self._device_failed(c, e, status)
            log.info("Ringing %s (%s)", ep["name"], ep["sip_number"])

    def _caller_name(self, call: Call) -> str:
        """What the phone shows and says: who calls here, or the contact a call comes from."""
        if call.peer_id == LOCAL:
            return call.remote_name
        return (self.store.contact(call.peer_id) or {}).get("name") or call.remote_name

    @staticmethod
    async def _noop() -> None:
        return None

    async def _drop_in(self, ep: dict, dialog: OutgoingCall) -> None:
        """A caller allowed to drop in: have the device pick up by itself, once it rings."""
        if getattr(dialog, "dropped_in", False) or dialog.done:
            return
        dialog.dropped_in = True
        log.info("Dropping in on %s", ep["name"])
        await self.calls.ha.call_service(ep["answer_service"])

    async def _device_answered(self, call: Call, ep: dict, dialog: OutgoingCall, offer: str) -> None:
        self.ringing.get(call.id, {}).pop(ep["id"], None)
        if self.calls.calls.get(call.id) is not call or call.state != "ringing" or not offer:
            await dialog.ack("")
            await dialog.bye()
            return
        device = SipDevice(dialog, ep["id"], ep["name"])
        dialog.on_end = lambda why, c=call, d=device: self._device_hung_up(c, d)
        call.ringing.add(device)
        await self.calls.accept(call, device, phone=True)
        if call.client is not device:
            await dialog.ack("")
            await dialog.bye()
            return
        log.info("%s picked up", ep["name"])
        await self.calls.send_peer(call.peer_id, {
            "type": "call.signal", "call": call.id,
            "data": {"session": device.session, "sdp": {"type": "offer", "sdp": offer}},
        })

    async def _device_failed(self, call: Call, ep: dict, status: int) -> None:
        self.ringing.get(call.id, {}).pop(ep["id"], None)
        log.info("%s did not pick up (%s)", ep["name"], status or "no answer")
        if self.calls.calls.get(call.id) is not call or call.state != "ringing":
            return
        others = [t for t in call.targets if t != ep["id"]]
        if not others:
            reason = "busy" if status == 486 else "declined" if status in (603, 403) else "unavailable"
            await self.calls.end(call, reason, notify_peer=True)

    async def _device_hung_up(self, call: Call, device: SipDevice) -> None:
        device.acked = True
        if self.calls.calls.get(call.id) is call and call.client is device:
            await self.calls.end(call, "hangup", notify_peer=True)

    async def stop_ringing(self, call: Call) -> None:
        """The call was answered elsewhere or is over: stop the devices that still ring."""
        for dialog in self.ringing.pop(call.id, {}).values():
            await dialog.cancel()

    # --- SIP device → HA Visio --------------------------------------------------------
    def resolve(self, number: str) -> tuple[str, str] | None:
        """The contact and endpoint a dial code names: a contact (everyone there) or a local endpoint."""
        for c in self.store.contacts:
            if c.get("dial") == number:
                return c["id"], "*"
        for e in self.store.endpoints:
            if e.get("dial") == number:
                return LOCAL, e["id"]
        return None

    async def incoming(self, dialog: IncomingCall) -> None:
        caller_ep = next((e for e in self.store.endpoints
                          if e.get("kind") == "phone" and e.get("sip_number") and e["sip_number"] == dialog.caller), None)
        target = self.resolve(dialog.number)
        log.info("SIP call from %s to %s", caller_ep["name"] if caller_ep else dialog.caller, dialog.number)
        if target is None:
            await dialog.reject(404)
            return
        if not dialog.offer:
            await dialog.reject(488)
            return
        caller = SipCaller(self, dialog, caller_ep)
        dialog.on_end = lambda why, c=caller: self._caller_hung_up(c)
        await self.calls.place_call(caller, *target, video=False)

    async def _caller_hung_up(self, caller: SipCaller) -> None:
        if caller.call_id:
            await self.calls.from_client(caller, {"type": "hangup", "call": caller.call_id})


__all__ = ["SipBridge"]
