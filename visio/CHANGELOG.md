# Changelog

## 0.3.2

- In the list of its own Home Assistant, a device no longer shows the screen or person it is itself (a wall screen does not see itself, a person does not see themselves).

## 0.3.1

- Intercom: call the screens and people of the same Home Assistant (shown first, marked "here"). The caller's own browser never rings.
- Mic and camera buttons are greyed out when the device has none, instead of looking muted.

## 0.3.0

Dashboard integration.

- Incoming calls ring on every dashboard (browser, companion app, kiosk) with a phone-like banner at the top: Answer / Decline, the dashboard stays usable.
- Call window over the dashboard, can be shrunk to a draggable floating thumbnail.
- New `custom:ha-visio-card`: contacts and their screens/people to call, fits in a pop-up (Bubble Card…). Options: `title`, `icon`, `contacts`, `endpoints`, `show_everyone`.
- The add-on installs the module itself (`/config/www/ha-visio/ha-visio.js` + Lovelace resource). Option `install_card`.
- `sensor.ha_visio` now exposes `ingress_entry` and is republished every minute (survives Core restarts).

## 0.2.2

- A missing, blocked or busy camera/microphone no longer prevents calling or answering: falls back to audio only, then to see-and-hear without being seen, with a message giving the actual cause.

## 0.2.1

- Fix: the add-on could not reach Home Assistant (HTTP 401) because the base image init dropped `SUPERVISOR_TOKEN`.

## 0.2.0

Rewrite: calls between Home Assistant instances, in both directions.

- Peer link between add-ons (port 8100) with pairing by one-time invitation code, mutual authentication and signed frames.
- Directory per instance: local screens and people, contacts (paired instances) with presence and per-contact sharing.
- Call a precise screen/person or everyone; first to answer wins, the others stop ringing; busy detection.
- Kiosk control per screen (open/close page, back button, entities switched off/on and restored).
- New page: contacts, call screens, settings (screens & people, pairing), English and French.
- `sensor.ha_visio` and events `ha_visio_incoming`, `ha_visio_answered`, `ha_visio_ended`.
- v0.1 tablet options are migrated into a screen automatically.

## 0.1.0

- First version: WebRTC video call to one tablet, ringtone, Answer / Decline, mic and camera toggles, back to dashboard.
