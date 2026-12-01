"""One camera per contact: its WebRTC stream is the call with that contact.

A phone answering a call opens this camera's stream through the companion app, like any camera with
two-way audio: one connection to receive the caller's audio and video, one to send its microphone.
Both are handed to the add-on, which forwards them to the caller's screen. Outside a call there is
nothing to stream, and an offer is refused.
"""

from __future__ import annotations

from webrtc_models import RTCIceCandidateInit

from homeassistant.components.camera import (
    Camera,
    CameraEntityCapabilities,
    CameraEntityFeature,
    WebRTCSendMessage,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import VisioConfigEntry
from .const import PLACEHOLDER_IMAGE, SIGNAL_CONTACTS
from .link import AddonLink


async def async_setup_entry(
    hass: HomeAssistant, entry: VisioConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    link = entry.runtime_data.link
    cameras: dict[str, VisioContactCamera] = {}

    @callback
    def contacts_changed() -> None:
        new = [VisioContactCamera(link, contact_id) for contact_id in link.contacts if contact_id not in cameras]
        for camera in new:
            cameras[camera.contact_id] = camera
        if new:
            async_add_entities(new)
        for camera in cameras.values():
            if camera.hass is not None:
                camera.async_write_ha_state()

    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_CONTACTS, contacts_changed))
    contacts_changed()


class VisioContactCamera(Camera):
    """The call with one contact (another Home Assistant paired with this one)."""

    _attr_brand = "HA Visio"
    _attr_supported_features = CameraEntityFeature.STREAM
    _attr_camera_entity_capabilities = CameraEntityCapabilities(two_way_audio=True)

    def __init__(self, link: AddonLink, contact_id: str) -> None:
        super().__init__()
        self._link = link
        self.contact_id = contact_id
        self._attr_unique_id = contact_id
        self._attr_name = f"HA Visio {link.contact_name(contact_id)}"
        self._image: bytes | None = None

    @property
    def available(self) -> bool:
        return self._link.is_online(self.contact_id)

    async def async_handle_async_webrtc_offer(
        self, offer_sdp: str, session_id: str, send_message: WebRTCSendMessage
    ) -> None:
        await self._link.async_offer(self.contact_id, session_id, offer_sdp, send_message)

    async def async_on_webrtc_candidate(self, session_id: str, candidate: RTCIceCandidateInit) -> None:
        await self._link.async_candidate(session_id, candidate)

    @callback
    def close_webrtc_session(self, session_id: str) -> None:
        self._link.async_close(session_id)

    async def async_camera_image(self, width: int | None = None, height: int | None = None) -> bytes | None:
        """A still picture for notifications and cards: there is no image outside a call."""
        if self._image is None:
            self._image = await self.hass.async_add_executor_job(PLACEHOLDER_IMAGE.read_bytes)
        return self._image
