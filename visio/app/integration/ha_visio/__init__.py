"""HA Visio: calls between Home Assistant instances, answered on a phone like a phone call.

The HA Visio add-on carries the calls between instances. This integration lets a phone answer them
through the Home Assistant companion app:

- every contact (another Home Assistant paired with this one) is a camera entity with two-way audio,
  `camera.ha_visio_<contact>`, whose WebRTC stream is the call with that contact;
- an incoming call rings the chosen phones with an `incoming_call` notification naming that camera,
  so the companion app rings it as a real phone call and, once answered, carries the call's audio
  (and video) through the phone's call screen, CarPlay, headsets or the Apple Watch;
- Decline and Hang up on the phone end the call on the add-on.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .const import LINK_FILE
from .link import AddonLink
from .phones import PhoneRinger

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.CAMERA]


@dataclass
class VisioData:
    """What a config entry runs."""

    link: AddonLink
    ringer: PhoneRinger


type VisioConfigEntry = ConfigEntry[VisioData]


def read_link_file() -> dict | None:
    """The add-on's address and secret, written by the add-on next to this integration."""
    try:
        data = json.loads(LINK_FILE.read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not data.get("url") or not data.get("token"):
        return None
    return data


async def async_setup_entry(hass: HomeAssistant, entry: VisioConfigEntry) -> bool:
    """Connect to the add-on, create the contact cameras and start ringing phones."""
    conf = await hass.async_add_executor_job(read_link_file)
    if conf is None:
        raise ConfigEntryNotReady("The HA Visio add-on has not written its address yet")

    link = AddonLink(hass, conf["url"], conf["token"])
    link.slug = str(conf.get("slug") or "")
    ringer = PhoneRinger(hass, entry, link)
    entry.runtime_data = VisioData(link=link, ringer=ringer)

    link.async_start()
    entry.async_on_unload(link.async_stop)
    # The phones to ring are read from the options on every call: changing them needs no reload.
    entry.async_on_unload(ringer.async_start())

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: VisioConfigEntry) -> bool:
    """Stop everything the entry runs."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

