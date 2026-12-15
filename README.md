# HA Visio

**Voice and video calls between Home Assistant instances, on any screen that already shows Home Assistant.**

Call your parents' wall tablet from your phone, ring every screen of a holiday house, or use the screens of one home as an intercom. HA Visio runs as an add-on on each Home Assistant: there is nothing to install on the screens, no account and no cloud service. Audio and video go straight from one device to the other (WebRTC).

*Appels audio et vidéo entre instances Home Assistant, sur n'importe quel écran qui affiche déjà Home Assistant : navigateur, app compagnon, tablette murale en kiosque. Rien à installer sur les appareils, ni compte ni cloud. Interface en français et en anglais.*

<p align="center">
  <img src="docs/images/contacts.png" alt="Contacts and what can be called in each home" width="560">
</p>
<p align="center">
  <img src="docs/images/incoming-banner.png" alt="Incoming call banner on a dashboard" width="440">
  &nbsp;
  <img src="docs/images/voice-call-phone.png" alt="Voice call on a phone" width="180">
</p>

## Features

- **Pair Home Assistant instances** once with a one-time code. Each instance keeps its own directory: the screens and people that can be called there, and its contacts.
- **Voice or video calls** to one screen, one person, or everyone in a home. Calls also work inside the same home, like an intercom.
- **Phone-like experience**: an incoming call shows a banner on every dashboard (Answer, Answer with audio only, Decline) without taking over the screen. During a call you can turn the camera on or off, switch between front and back cameras, mute the microphone, and shrink the call to a floating window.
- **Wall tablets in kiosk mode** (Kiosk Satellite and similar) wake up, open the call, pause the screensaver, then return to the dashboard.
- **Dashboard card** `custom:ha-visio-card`, installed automatically.
- **Phones**: calls can also ring phones with the Home Assistant companion app, through a small bundled integration (see [Phones](visio/DOCS.md#phones-ios-calls)).
- **SIP phones** (IP phones, door stations, smart speakers with a SIP client) call and are called like a screen, through your own WebRTC-capable PBX, for example the Asterisk add-on. Optional drop-in: a call can be answered automatically on a chosen device.
- **Automations**: `sensor.ha_visio` and `ha_visio_*` events (incoming, answered, ended).

## How it works

```
 screen in home A ⇄ HA Visio (home A) ⇄ ── peer link :8100 ── ⇄ HA Visio (home B) ⇄ screen in home B
        └──────────────────── audio + video, peer-to-peer (WebRTC) ────────────────────┘
```

- Screens only talk to **their own** Home Assistant, through ingress: no extra login, no token on the devices.
- The two add-ons keep one authenticated connection (the peer link). It carries presence and call signalling only.
- Audio and video go directly between the two devices.

## Requirements

- Home Assistant OS or Supervised (add-ons), on each instance.
- The instances must reach each other on port **8100**: same network, a site-to-site VPN, WireGuard, Tailscale, etc. The peer link is authenticated and signed but not encrypted: keep it inside your LAN or VPN, never on the open Internet.
- For media between two sites, the devices of both sites must reach each other (true on a site-to-site VPN); otherwise add a TURN server in the options.

## Installation

[![Add repository](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FFRHOME%2Fha-visio)

Or **Settings → Add-ons → Add-on store → ⋮ → Repositories**, add `https://github.com/FRHOME/ha-visio`, then install **HA Visio** on each Home Assistant.

Then follow the [documentation](visio/DOCS.md): name each instance, add the screens and people that can be called, and pair the instances.

## Known limitations

- **iPhone and iPad in a browser or in the companion app**: iOS plays the call on the loudspeaker, or on a connected headset (AirPods, wired). A web page cannot select the earpiece on iOS, so the call screen offers no output choice there.
- **Native phone calls (CallKit)**: ringing an iPhone like a real phone call, with the earpiece and the lock screen, needs a Home Assistant app with incoming-call support. It was proposed in [home-assistant/iOS#6297](https://github.com/home-assistant/iOS/pull/6297) and is on hold until the new mobile_app integration lands ([discussion](https://github.com/orgs/home-assistant/discussions/5974)). Until then, phones get a regular, time-sensitive notification whose **Answer** opens the call in Home Assistant.
- **SIP phones are audio only.**

## Development

The add-on is a Python (aiohttp) server with a plain JavaScript front end. To run one instance outside Home Assistant:

```
cd visio/app
VISIO_DEV=1 VISIO_DATA=/tmp/visio-a VISIO_PORT=18099 VISIO_PEER_PORT=18100 python3 .
```

`VISIO_DEV=1` accepts requests from outside ingress.

End-to-end tests start two instances with a fake Supervisor and drive real Chromium browsers (Playwright, fake camera and microphone):

```
pip install aiohttp playwright && playwright install chromium
python3 tests/test_two_instances.py    # pairing, presence, calls
python3 tests/test_browser_e2e.py      # call page, both directions
python3 tests/test_card_e2e.py         # dashboard card and banner
python3 tests/test_media.py            # voice/video, camera on/off
python3 tests/test_phone.py            # bundled integration, phones
python3 tests/test_version.py          # add-on, server and integration versions match
```

`tests/test_sip.py` also needs Asterisk (`tests/asterisk/`).

Issues and pull requests are welcome.

## License

[MIT](LICENSE)
