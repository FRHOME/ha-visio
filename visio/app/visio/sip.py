"""A small SIP user agent over WebSocket (RFC 3261, RFC 7118), for a WebRTC-capable PBX.

HA Visio registers to the PBX (Asterisk, FreeSWITCH, FreePBX…) as one extension. Through it:

- HA Visio calls a SIP device (`invite`): the INVITE carries no SDP, so the PBX makes the offer in its
  200 OK ("delayed offer", RFC 3261 §13.2.1) and a browser answers it in the ACK;
- a SIP device calls HA Visio (`on_invite`): the PBX's INVITE carries its offer, a browser answers it in
  the 200 OK.

Only signalling goes through here. The SDP is always WebRTC (ICE, DTLS-SRTP), so audio flows directly
between the browser and the PBX, which converts it for the device.

The WebSocket is a reliable transport, so there are no retransmissions; transactions only need
timeouts.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import secrets
import ssl
from dataclasses import dataclass, field
from typing import Awaitable, Callable
from urllib.parse import urlparse

import aiohttp

log = logging.getLogger("visio")

COMPACT = {"v": "via", "f": "from", "t": "to", "i": "call-id", "m": "contact", "l": "content-length",
           "c": "content-type", "k": "supported", "s": "subject", "e": "content-encoding"}
REASONS = {100: "Trying", 180: "Ringing", 200: "OK", 400: "Bad Request", 404: "Not Found",
           405: "Method Not Allowed", 480: "Temporarily Unavailable", 481: "Call/Transaction Does Not Exist",
           486: "Busy Here", 487: "Request Terminated", 488: "Not Acceptable Here", 500: "Server Internal Error",
           603: "Decline"}
ALLOW = "INVITE, ACK, CANCEL, BYE, OPTIONS"
REGISTER_EXPIRES = 300
TRANSACTION_TIMEOUT = 32


def token(n: int = 8) -> str:
    return secrets.token_hex(n)


@dataclass
class Message:
    """A SIP request or response. Headers keep their order; names are matched case-insensitively."""

    method: str = ""        # requests
    uri: str = ""
    status: int = 0         # responses
    reason: str = ""
    headers: list[tuple[str, str]] = field(default_factory=list)
    body: str = ""

    @property
    def is_request(self) -> bool:
        return bool(self.method)

    def get(self, name: str, default: str = "") -> str:
        name = name.lower()
        return next((v for k, v in self.headers if k.lower() == name), default)

    def get_all(self, name: str) -> list[str]:
        name = name.lower()
        return [v for k, v in self.headers if k.lower() == name]

    def set(self, name: str, value: str) -> None:
        self.headers = [(k, v) for k, v in self.headers if k.lower() != name.lower()] + [(name, value)]

    @property
    def cseq(self) -> tuple[int, str]:
        num, _, method = self.get("cseq").partition(" ")
        try:
            return int(num), method.strip().upper()
        except ValueError:
            return 0, method.strip().upper()

    def serialize(self) -> str:
        start = f"{self.method} {self.uri} SIP/2.0" if self.is_request else f"SIP/2.0 {self.status} {self.reason}"
        heads = [(k, v) for k, v in self.headers if k.lower() != "content-length"]
        heads.append(("Content-Length", str(len(self.body.encode()))))
        return start + "\r\n" + "".join(f"{k}: {v}\r\n" for k, v in heads) + "\r\n" + self.body

    @classmethod
    def parse(cls, text: str) -> "Message":
        head, _, body = text.partition("\r\n\r\n")
        lines = head.split("\r\n")
        start = lines[0].split(" ", 2)
        msg = cls()
        if start[0] == "SIP/2.0":
            msg.status = int(start[1])
            msg.reason = start[2] if len(start) > 2 else ""
        else:
            if len(start) != 3 or start[2] != "SIP/2.0":
                raise ValueError("not a SIP message")
            msg.method, msg.uri = start[0].upper(), start[1]
        for line in lines[1:]:
            if line[:1] in (" ", "\t") and msg.headers:   # folded header line
                k, v = msg.headers[-1]
                msg.headers[-1] = (k, v + " " + line.strip())
                continue
            name, sep, value = line.partition(":")
            if not sep:
                continue
            name = name.strip()
            msg.headers.append((COMPACT.get(name.lower(), name) if len(name) == 1 else name, value.strip()))
        length = msg.get("content-length")
        msg.body = body[: int(length)] if length.isdigit() else body
        return msg


def param(header: str, name: str) -> str:
    m = re.search(r";\s*" + re.escape(name) + r"=([^;,\s>]+)", header, re.I)
    return m.group(1) if m else ""


def uri_of(header: str) -> str:
    """The URI of a From/To/Contact header value."""
    m = re.search(r"<([^>]*)>", header)
    return (m.group(1) if m else header.split(";", 1)[0]).strip()


def user_of(header_or_uri: str) -> str:
    m = re.match(r"sips?:([^@;>]+)@", uri_of(header_or_uri))
    return m.group(1) if m else ""


def display_of(header: str) -> str:
    m = re.match(r'\s*"((?:[^"\\]|\\.)*)"', header)
    if m:
        return m.group(1).replace('\\"', '"')
    m = re.match(r"\s*([^<\"]+?)\s*<", header)
    return m.group(1).strip() if m else ""


def quote(text: str) -> str:
    return '"' + re.sub(r'["\\\r\n]', "", text)[:60] + '"'


def digest(challenge: str, method: str, uri: str, user: str, password: str, nc: int = 1) -> str:
    """Authorization value for an RFC 2617/7616 Digest challenge (MD5, qop=auth or none)."""
    def p(name: str) -> str:
        m = re.search(name + r'="([^"]*)"', challenge) or re.search(name + r"=([^,\s]+)", challenge)
        return m.group(1) if m else ""

    realm, nonce, opaque = p("realm"), p("nonce"), p("opaque")
    algorithm = p("algorithm") or "MD5"
    if algorithm.upper() not in ("MD5", "MD5-SESS"):
        raise ValueError(f"unsupported digest algorithm {algorithm}")
    md5 = lambda s: hashlib.md5(s.encode()).hexdigest()  # noqa: E731 - required by the protocol
    cnonce = token(8)
    ha1 = md5(f"{user}:{realm}:{password}")
    if algorithm.upper() == "MD5-SESS":
        ha1 = md5(f"{ha1}:{nonce}:{cnonce}")
    ha2 = md5(f"{method}:{uri}")
    qops = [q.strip() for q in p("qop").split(",") if q.strip()]
    parts = [f'username="{user}"', f'realm="{realm}"', f'nonce="{nonce}"', f'uri="{uri}"', f"algorithm={algorithm}"]
    if "auth" in qops:
        ncs = f"{nc:08x}"
        response = md5(f"{ha1}:{nonce}:{ncs}:{cnonce}:auth:{ha2}")
        parts += [f"qop=auth", f"nc={ncs}", f'cnonce="{cnonce}"']
    else:
        response = md5(f"{ha1}:{nonce}:{ha2}")
    parts.append(f'response="{response}"')
    if opaque:
        parts.append(f'opaque="{opaque}"')
    return "Digest " + ", ".join(parts)


class Dialog:
    """One call with the PBX: what both directions share."""

    def __init__(self, ua: "SipAgent", call_id: str, local_tag: str) -> None:
        self.ua = ua
        self.call_id = call_id
        self.local_tag = local_tag
        self.remote_tag = ""
        self.local_uri = ""          # our From (outgoing) or To (incoming), without tag
        self.remote_uri = ""         # their To (outgoing) or From (incoming), without tag
        self.remote_target = ""      # their Contact
        self.route: list[str] = []
        self.cseq = 1
        self.done = False
        self.on_end: Callable[[str], Awaitable[None]] | None = None   # BYE or CANCEL from the PBX

    def _request(self, method: str, body: str = "", content_type: str = "") -> Message:
        self.cseq += 1
        msg = Message(method=method, uri=self.remote_target or uri_of(self.remote_uri))
        msg.headers = [("Via", self.ua.via()), ("Max-Forwards", "70")]
        msg.headers += [("Route", r) for r in self.route]
        msg.headers += [
            ("From", f"{self.local_uri};tag={self.local_tag}"),
            ("To", self.remote_uri + (f";tag={self.remote_tag}" if self.remote_tag else "")),
            ("Call-ID", self.call_id), ("CSeq", f"{self.cseq} {method}"),
            ("User-Agent", self.ua.user_agent),
        ]
        if content_type:
            msg.headers.append(("Content-Type", content_type))
        msg.body = body
        return msg

    async def bye(self) -> None:
        if self.done:
            return
        self.done = True
        self.ua.dialogs.pop(self.call_id, None)
        try:
            await self.ua.request(self._request("BYE"), timeout=5)
        except Exception as err:  # noqa: BLE001
            log.debug("SIP BYE: %s", err)

    async def remote_ended(self, why: str) -> None:
        if self.done:
            return
        self.done = True
        self.ua.dialogs.pop(self.call_id, None)
        if self.on_end:
            await self.on_end(why)


class OutgoingCall(Dialog):
    """HA Visio calls a SIP device. Events: on_ringing(), on_answer(offer_sdp), on_failed(status)."""

    def __init__(self, ua: "SipAgent", number: str, display: str) -> None:
        super().__init__(ua, token(12) + "@visio", token(6))
        self.local_uri = f"{quote(display)} <sip:{ua.user}@{ua.domain}>"
        self.remote_uri = f"<sip:{number}@{ua.domain}>"
        self.number = number
        self.invite: Message | None = None
        self.answered = False
        self.cancelled = False
        self.on_ringing: Callable[[], Awaitable[None]] | None = None
        self.on_answer: Callable[[str], Awaitable[None]] | None = None
        self.on_failed: Callable[[int], Awaitable[None]] | None = None
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        self._task = asyncio.create_task(self._run())

    def _invite(self, auth: tuple[str, str] | None = None) -> Message:
        self.cseq += 1
        msg = Message(method="INVITE", uri=f"sip:{self.number}@{self.ua.domain}")
        msg.headers = [
            ("Via", self.ua.via()), ("Max-Forwards", "70"),
            ("From", f"{self.local_uri};tag={self.local_tag}"), ("To", self.remote_uri),
            ("Call-ID", self.call_id), ("CSeq", f"{self.cseq} INVITE"),
            ("Contact", self.ua.contact()), ("Allow", ALLOW), ("Supported", "outbound"),
            ("User-Agent", self.ua.user_agent),
        ]
        if auth:
            msg.headers.append(auth)
        return msg

    async def _run(self) -> None:
        self.ua.dialogs[self.call_id] = self
        auth = None
        try:
            for _ in range(2):
                if self.cancelled:
                    self.done = True
                    self.ua.dialogs.pop(self.call_id, None)
                    return
                self.invite = self._invite(auth)
                final = await self.ua.request(self.invite, provisional=self._provisional, timeout=300)
                if final.status in (401, 407) and auth is None:
                    await self.ua.send(self._ack_for(final))
                    name = "Authorization" if final.status == 401 else "Proxy-Authorization"
                    challenge = final.get("www-authenticate" if final.status == 401 else "proxy-authenticate")
                    auth = (name, digest(challenge, "INVITE", self.invite.uri, self.ua.auth_user, self.ua.password))
                    continue
                break
            if 200 <= final.status < 300:
                self._established(final)
                if self.cancelled or self.done:
                    await self.ack("")
                    await self.bye()
                    return
                self.answered = True
                if self.on_answer:
                    await self.on_answer(final.body)
            else:
                await self.ua.send(self._ack_for(final))
                self.done = True
                self.ua.dialogs.pop(self.call_id, None)
                if self.on_failed and not self.cancelled:
                    await self.on_failed(final.status)
        except Exception as err:  # noqa: BLE001
            log.warning("SIP call to %s failed: %s", self.number, err)
            self.done = True
            self.ua.dialogs.pop(self.call_id, None)
            if self.on_failed and not self.cancelled:
                await self.on_failed(0)

    async def _provisional(self, resp: Message) -> None:
        if resp.status in (180, 183) and self.on_ringing:
            await self.on_ringing()

    def _established(self, resp: Message) -> None:
        self.remote_tag = param(resp.get("to"), "tag")
        self.remote_target = uri_of(resp.get("contact")) or self.invite.uri
        self.route = list(reversed(resp.get_all("record-route")))

    def _ack_for(self, resp: Message) -> Message:
        """ACK of a non-2xx final response: same transaction (RFC 3261 §17.1.1.3)."""
        assert self.invite
        ack = Message(method="ACK", uri=self.invite.uri)
        ack.headers = [
            ("Via", self.invite.get("via")), ("Max-Forwards", "70"),
            ("From", self.invite.get("from")), ("To", resp.get("to")),
            ("Call-ID", self.call_id), ("CSeq", f"{self.invite.cseq[0]} ACK"),
        ]
        return ack

    async def ack(self, answer_sdp: str) -> None:
        """ACK of the 200 OK, carrying our answer to the PBX's offer."""
        assert self.invite
        ack = Message(method="ACK", uri=self.remote_target)
        ack.headers = [("Via", self.ua.via()), ("Max-Forwards", "70")]
        ack.headers += [("Route", r) for r in self.route]
        ack.headers += [
            ("From", f"{self.local_uri};tag={self.local_tag}"), ("To", f"{self.remote_uri};tag={self.remote_tag}"),
            ("Call-ID", self.call_id), ("CSeq", f"{self.invite.cseq[0]} ACK"), ("User-Agent", self.ua.user_agent),
        ]
        if answer_sdp:
            ack.headers.append(("Content-Type", "application/sdp"))
            ack.body = answer_sdp
        await self.ua.send(ack)

    async def cancel(self) -> None:
        """Stop a call that was not answered yet; hang it up if it was."""
        if self.answered:
            await self.bye()
            return
        self.cancelled = True
        if self.invite is None or self.done:
            return
        cancel = Message(method="CANCEL", uri=self.invite.uri)
        cancel.headers = [
            ("Via", self.invite.get("via")), ("Max-Forwards", "70"),
            ("From", self.invite.get("from")), ("To", self.invite.get("to")),
            ("Call-ID", self.call_id), ("CSeq", f"{self.invite.cseq[0]} CANCEL"),
        ]
        try:
            await self.ua.request(cancel, timeout=5)
        except Exception as err:  # noqa: BLE001
            log.debug("SIP CANCEL: %s", err)


class IncomingCall(Dialog):
    """A SIP device calls HA Visio. `number` is what it dialed; `offer` is the PBX's SDP."""

    def __init__(self, ua: "SipAgent", invite: Message) -> None:
        super().__init__(ua, invite.get("call-id"), token(6))
        self.invite = invite
        self.number = user_of(invite.uri) or user_of(invite.get("to"))
        self.caller = user_of(invite.get("from"))
        self.caller_name = display_of(invite.get("from"))
        self.offer = invite.body if "sdp" in invite.get("content-type").lower() else ""
        self.remote_uri = invite.get("from").split(";tag=")[0]
        self.remote_tag = param(invite.get("from"), "tag")
        self.local_uri = invite.get("to").split(";tag=")[0]
        self.remote_target = uri_of(invite.get("contact"))
        self.route = invite.get_all("record-route")
        self.cseq = 0
        self.accepted = False
        self.acked: asyncio.Future = asyncio.get_running_loop().create_future()

    def _response(self, status: int, body: str = "") -> Message:
        resp = Message(status=status, reason=REASONS.get(status, ""))
        resp.headers = [("Via", v) for v in self.invite.get_all("via")]
        resp.headers += [("Record-Route", r) for r in self.invite.get_all("record-route")]
        to = self.invite.get("to")
        resp.headers += [
            ("From", self.invite.get("from")),
            ("To", to if status == 100 or ";tag=" in to else f"{to};tag={self.local_tag}"),
            ("Call-ID", self.call_id), ("CSeq", self.invite.get("cseq")), ("User-Agent", self.ua.user_agent),
        ]
        if 100 < status < 300:
            resp.headers += [("Contact", self.ua.contact()), ("Allow", ALLOW)]
        if body:
            resp.headers.append(("Content-Type", "application/sdp"))
            resp.body = body
        return resp

    async def ringing(self) -> None:
        if not self.done and not self.accepted:
            await self.ua.send(self._response(180))

    async def accept(self, answer_sdp: str) -> None:
        if self.done or self.accepted:
            return
        self.accepted = True
        await self.ua.send(self._response(200, answer_sdp))

    async def reject(self, status: int) -> None:
        if self.done or self.accepted:
            return
        self.done = True
        self.ua.dialogs.pop(self.call_id, None)
        await self.ua.send(self._response(status))

    async def hangup(self) -> None:
        if self.accepted:
            await self.bye()
        else:
            await self.reject(480)


class SipAgent:
    """The registration and the WebSocket. `on_invite(call)` is called for each call from the PBX."""

    def __init__(self, url: str, user: str, password: str, domain: str = "", auth_user: str = "",
                 verify_tls: bool = True, user_agent: str = "HA Visio") -> None:
        self.url = url
        self.user = user
        self.auth_user = auth_user or user
        self.password = password
        self.domain = domain or (urlparse(url).hostname or "")
        self.verify_tls = verify_tls
        self.user_agent = user_agent
        self.transport = "WSS" if url.startswith("wss:") else "WS"
        self.host = token(6) + ".invalid"
        self.instance = token(8)
        self.on_invite: Callable[[IncomingCall], Awaitable[None]] | None = None
        self.on_state: Callable[[bool, str], Awaitable[None]] | None = None
        self.dialogs: dict[str, Dialog] = {}
        self.registered = False
        self.error = ""
        self._ws: aiohttp.ClientWebSocketResponse | None = None
        self._pending: dict[str, tuple[asyncio.Future, Callable | None]] = {}
        self._task: asyncio.Task | None = None
        self._reg_call_id = token(12) + "@visio"
        self._reg_cseq = 0

    # --- headers ------------------------------------------------------------
    def via(self, branch: str | None = None) -> str:
        return f"SIP/2.0/{self.transport} {self.host};branch=z9hG4bK{branch or token(10)};rport"

    def contact(self) -> str:
        return f"<sip:{self.user}@{self.host};transport=ws;ob>"

    # --- transport ------------------------------------------------------------
    async def send(self, msg: Message) -> None:
        if self._ws is None or self._ws.closed:
            raise ConnectionError("not connected to the PBX")
        await self._ws.send_str(msg.serialize())

    async def request(self, msg: Message, provisional: Callable | None = None, timeout: float = TRANSACTION_TIMEOUT) -> Message:
        """Send a request and wait for its final response (the transaction is matched on its branch)."""
        branch = param(msg.get("via"), "branch")
        method = msg.cseq[1]
        fut = asyncio.get_running_loop().create_future()
        key = f"{branch}|{method}"
        self._pending[key] = (fut, provisional)
        try:
            await self.send(msg)
            return await asyncio.wait_for(fut, timeout)
        finally:
            self._pending.pop(key, None)

    def start(self) -> None:
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
        for dialog in list(self.dialogs.values()):
            if isinstance(dialog, IncomingCall) and not dialog.accepted:
                await dialog.reject(480)
            else:
                await dialog.bye()
        if self._ws and not self._ws.closed:
            await self._ws.close()

    async def _set_state(self, registered: bool, error: str) -> None:
        if (registered, error) == (self.registered, self.error):
            return
        self.registered, self.error = registered, error
        if self.on_state:
            await self.on_state(registered, error)

    async def _run(self) -> None:
        delay = 2
        ssl_ctx: ssl.SSLContext | bool = True if self.verify_tls else False
        while True:
            try:
                async with aiohttp.ClientSession() as session:
                    async with session.ws_connect(self.url, protocols=("sip",), ssl=ssl_ctx, heartbeat=30) as ws:
                        self._ws = ws
                        reader = asyncio.create_task(self._read(ws))
                        try:
                            await self._register()
                            delay = 2
                            log.info("Registered to the PBX as %s", self.user)
                            while not reader.done():
                                done, _ = await asyncio.wait({reader}, timeout=REGISTER_EXPIRES * 0.8)
                                if not done:
                                    await self._register()
                        finally:
                            reader.cancel()
                            self._ws = None
                        await self._lost("connection closed")
            except asyncio.CancelledError:
                raise
            except Exception as err:  # noqa: BLE001
                await self._lost(str(err) or err.__class__.__name__)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60)

    async def _lost(self, why: str) -> None:
        if self.registered or not self.error:
            log.warning("PBX connection: %s", why)
        await self._set_state(False, why)
        for fut, _ in list(self._pending.values()):
            if not fut.done():
                fut.set_exception(ConnectionError(why))
        for dialog in list(self.dialogs.values()):
            await dialog.remote_ended("disconnected")

    async def _register(self) -> None:
        auth = None
        for _ in range(2):
            self._reg_cseq += 1
            msg = Message(method="REGISTER", uri=f"sip:{self.domain}")
            msg.headers = [
                ("Via", self.via()), ("Max-Forwards", "70"),
                ("From", f"<sip:{self.user}@{self.domain}>;tag={token(6)}"), ("To", f"<sip:{self.user}@{self.domain}>"),
                ("Call-ID", self._reg_call_id), ("CSeq", f"{self._reg_cseq} REGISTER"),
                ("Contact", f'{self.contact()};+sip.instance="<urn:uuid:{self.instance}>";reg-id=1'),
                ("Expires", str(REGISTER_EXPIRES)), ("Allow", ALLOW), ("Supported", "path, outbound"),
                ("User-Agent", self.user_agent),
            ]
            if auth:
                msg.headers.append(auth)
            resp = await self.request(msg, timeout=10)
            if resp.status in (401, 407) and auth is None:
                name = "Authorization" if resp.status == 401 else "Proxy-Authorization"
                challenge = resp.get("www-authenticate" if resp.status == 401 else "proxy-authenticate")
                auth = (name, digest(challenge, "REGISTER", msg.uri, self.auth_user, self.password))
                continue
            if 200 <= resp.status < 300:
                await self._set_state(True, "")
                return
            raise PermissionError(f"registration refused: {resp.status} {resp.reason}")
        raise PermissionError("registration refused: wrong user or password")

    async def _read(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        async for frame in ws:
            if frame.type != aiohttp.WSMsgType.TEXT:
                continue
            try:
                msg = Message.parse(frame.data)
            except Exception:  # noqa: BLE001
                log.debug("Unreadable SIP message ignored")
                continue
            try:
                if msg.is_request:
                    await self._on_request(msg)
                else:
                    await self._on_response(msg)
            except Exception:  # noqa: BLE001
                log.exception("SIP message handling failed")

    async def _on_response(self, msg: Message) -> None:
        key = f"{param(msg.get('via'), 'branch')}|{msg.cseq[1]}"
        pending = self._pending.get(key)
        if pending is None:
            return   # a late or duplicate response: its transaction is over
        fut, provisional = pending
        if msg.status < 200:
            if provisional:
                await provisional(msg)
        elif not fut.done():
            fut.set_result(msg)

    async def _on_request(self, msg: Message) -> None:
        call_id = msg.get("call-id")
        dialog = self.dialogs.get(call_id)
        if msg.method == "INVITE":
            if dialog is not None:
                # A re-INVITE (session refresh, hold): keep the session as it is.
                await self.send(self._reply(msg, 488 if msg.body else 200))
                return
            call = IncomingCall(self, msg)
            self.dialogs[call_id] = call
            await self.send(call._response(100))
            if not self.on_invite:
                await call.reject(480)
                return
            asyncio.create_task(self._dispatch(call))
        elif msg.method == "ACK":
            if isinstance(dialog, IncomingCall) and not dialog.acked.done():
                dialog.acked.set_result(True)
        elif msg.method == "CANCEL":
            await self.send(self._reply(msg, 200 if dialog else 481))
            if isinstance(dialog, IncomingCall) and not dialog.accepted:
                await self.send(dialog._response(487))
                await dialog.remote_ended("cancelled")
        elif msg.method == "BYE":
            await self.send(self._reply(msg, 200 if dialog else 481))
            if dialog:
                await dialog.remote_ended("hangup")
        elif msg.method == "OPTIONS":
            reply = self._reply(msg, 200)
            reply.headers.append(("Allow", ALLOW))
            await self.send(reply)
        else:
            await self.send(self._reply(msg, 405))

    async def _dispatch(self, call: IncomingCall) -> None:
        try:
            assert self.on_invite
            await self.on_invite(call)
        except Exception:  # noqa: BLE001
            log.exception("Incoming SIP call failed")
            await call.reject(500)

    def _reply(self, req: Message, status: int) -> Message:
        resp = Message(status=status, reason=REASONS.get(status, ""))
        resp.headers = [("Via", v) for v in req.get_all("via")]
        to = req.get("to")
        resp.headers += [
            ("From", req.get("from")), ("To", to if ";tag=" in to else f"{to};tag={token(6)}"),
            ("Call-ID", req.get("call-id")), ("CSeq", req.get("cseq")), ("User-Agent", self.user_agent),
        ]
        return resp

    def call(self, number: str, display: str) -> OutgoingCall:
        dialog = OutgoingCall(self, number, display)
        dialog.start()
        return dialog
