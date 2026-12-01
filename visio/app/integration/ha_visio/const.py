"""Constants of the HA Visio integration."""

from pathlib import Path

DOMAIN = "ha_visio"

# Written by the HA Visio add-on next to this code: where its link is, and the secret to use it.
LINK_FILE = Path(__file__).parent / "addon.json"
PLACEHOLDER_IMAGE = Path(__file__).parent / "call.jpg"

CONF_PHONES = "phones"
CONF_ENDPOINTS = "endpoints"

EVENT_INCOMING = "ha_visio_incoming"
EVENT_ANSWERED = "ha_visio_answered"
EVENT_ENDED = "ha_visio_ended"
EVENT_PHONE_ACTION = "mobile_app_notification_action"

# Tag of the companion-app notification ringing a call, followed by the call id.
TAG_PREFIX = "ha_visio-"

SIGNAL_CONTACTS = f"{DOMAIN}_contacts"

OFFER_TIMEOUT = 10
