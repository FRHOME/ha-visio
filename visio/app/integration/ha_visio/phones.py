"""Rings the chosen phones when a contact calls, through the Home Assistant companion app.

A phone whose app supports incoming calls (chosen in the options) gets an `incoming_call` notification
naming the contact's camera, so the app rings it as a phone call (CallKit) and connects that camera's
stream (the call) once it is answered. The other phones get a regular, time-sensitive notification whose
Answer opens the call in Home Assistant. The notification's tag is
`ha_visio-<call id>`: Decline and Hang up come back as `mobile_app_notification_action` events with that
tag and end the call, and `clear_notification` with it stops the phones ringing once the call is over
or answered on a screen.
"""

from __future__ import annotations

from collections.abc import Callable
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

from .const import (
    CONF_CALLKIT,
    CONF_ENDPOINTS,
    CONF_PHONES,
    DOMAIN,
    EVENT_ANSWERED,
    EVENT_ENDED,
    EVENT_INCOMING,
    EVENT_PHONE_ACTION,
    TAG_PREFIX,
)
from .link import AddonLink

if TYPE_CHECKING:
    from . import VisioConfigEntry

_LOGGER = logging.getLogger(__name__)

ACTIONS = {"CALL_DECLINE": "declined", "CALL_HANGUP": "hangup"}


class PhoneRinger:
    def __init__(self, hass: HomeAssistant, entry: VisioConfigEntry, link: AddonLink) -> None:
        self.hass = hass
        self.entry = entry
        self.link = link
        # Calls whose phones are ringing: call id → the notify services rung.
        self._ringing: dict[str, list[str]] = {}
        # Calls answered on a phone: call id → the notify services rung, one of which carries the call.
        self._carried: dict[str, list[str]] = {}

    @callback
    def async_start(self) -> Callable[[], None]:
        unsubs = [
            self.hass.bus.async_listen(EVENT_INCOMING, self._incoming),
            self.hass.bus.async_listen(EVENT_ANSWERED, self._answered),
            self.hass.bus.async_listen(EVENT_ENDED, self._ended),
            self.hass.bus.async_listen(EVENT_PHONE_ACTION, self._phone_action),
        ]

        @callback
        def stop() -> None:
            for unsub in unsubs:
                unsub()

        return stop

    @property
    def phones(self) -> list[str]:
        return [str(p) for p in self.entry.options.get(CONF_PHONES, [])]

    @property
    def callkit(self) -> set[str]:
        return {str(p) for p in self.entry.options.get(CONF_CALLKIT, [])}

    def _text(self, caller: str, video: bool = True) -> dict[str, str]:
        fr = (self.hass.config.language or "").lower().startswith("fr")
        return {
            "title": ("Appel vidéo" if fr else "Video call") if video else ("Appel audio" if fr else "Voice call"),
            "message": f"{caller} vous appelle" if fr else f"{caller} is calling",
            "answer": "Répondre" if fr else "Answer",
            "decline": "Refuser" if fr else "Decline",
        }

    def _rings_here(self, data: dict[str, Any]) -> bool:
        wanted = set(self.entry.options.get(CONF_ENDPOINTS) or [])
        return not wanted or bool(wanted & set(data.get("endpoints") or []))

    async def _notify(self, services: list[str], payload: dict[str, Any]) -> None:
        for service in services:
            if not self.hass.services.has_service("notify", service):
                _LOGGER.warning("notify.%s does not exist: check the phones in the HA Visio options", service)
                continue
            await self.hass.services.async_call("notify", service, payload, blocking=False)

    async def _incoming(self, event: Event) -> None:
        data = event.data
        call_id, contact_id = str(data.get("call_id", "")), str(data.get("contact_id", ""))
        if not call_id or not contact_id or not self.phones or not self._rings_here(data):
            return
        entity_id = er.async_get(self.hass).async_get_entity_id("camera", DOMAIN, contact_id)
        if entity_id is None:
            _LOGGER.warning("No camera for contact %s yet: the phones are not rung", contact_id)
            return
        home = self.link.contact_name(contact_id)
        caller = str(data.get("from") or home)
        caller = caller[:1].upper() + caller[1:]
        if home and caller.lower() != home.lower():
            caller = f"{caller} ({home})"
        self._ringing[call_id] = self.phones
        tag = f"{TAG_PREFIX}{call_id}"
        timeout = int(data.get("ring_duration") or 45)
        callkit = [p for p in self.phones if p in self.callkit]
        others = [p for p in self.phones if p not in self.callkit]
        if callkit:
            await self._notify(callkit, {
                "message": "incoming_call",
                "title": caller,
                "data": {"tag": tag, "caller": caller, "video": data.get("video") is not False, "entity_id": entity_id, "timeout": timeout},
            })
        if others:
            text = self._text(caller, data.get("video") is not False)
            url = f"/hassio/ingress/{self.link.slug}" if getattr(self.link, "slug", "") else "/"
            await self._notify(others, {
                "title": text["title"],
                "message": text["message"],
                "data": {
                    "tag": tag,
                    "group": "ha_visio",
                    "url": url,
                    "clickAction": url,
                    "action_data": {"tag": tag},
                    "actions": [
                        {"action": "URI", "title": text["answer"], "uri": url},
                        {"action": "CALL_DECLINE", "title": text["decline"], "destructive": True},
                    ],
                    "push": {"sound": "default", "interruption-level": "time-sensitive"},
                    "ttl": 0,
                    "priority": "high",
                    "channel": "HA Visio",
                    "importance": "high",
                    "timeout": timeout,
                },
            })

    async def _stop_ringing(self, call_id: str) -> None:
        phones = self._ringing.pop(call_id, None)
        if phones:
            await self._notify(phones, {"message": "clear_notification", "data": {"tag": f"{TAG_PREFIX}{call_id}"}})

    async def _answered(self, event: Event) -> None:
        call_id = str(event.data.get("call_id", ""))
        if not event.data.get("phone"):
            # Answered on a screen: the phones stop ringing.
            await self._stop_ringing(call_id)
        elif call_id in self._ringing:
            # Answered on a phone, which now carries the call: a clear would end it there.
            self._carried[call_id] = self._ringing.pop(call_id)

    async def _ended(self, event: Event) -> None:
        call_id = str(event.data.get("call_id", ""))
        # Stops the phones still ringing, and ends the call on the phone carrying it (the caller hung up).
        phones = self._ringing.pop(call_id, None) or self._carried.pop(call_id, None)
        if phones:
            await self._notify(phones, {"message": "clear_notification", "data": {"tag": f"{TAG_PREFIX}{call_id}"}})

    async def _phone_action(self, event: Event) -> None:
        reason = ACTIONS.get(str(event.data.get("action", "")))
        action_data = event.data.get("action_data")
        tag = str(action_data.get("tag", "")) if isinstance(action_data, dict) else ""
        if reason is None or not tag.startswith(TAG_PREFIX):
            return
        await self.link.async_end_call(tag.removeprefix(TAG_PREFIX), reason)
