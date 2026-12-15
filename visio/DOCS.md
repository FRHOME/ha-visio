# HA Visio

Video calls between Home Assistant instances — for example between your home and your parents' home — on any screen that shows Home Assistant: a browser, the companion app, or a wall tablet in kiosk mode. Nothing to install on the devices, no account, no cloud.

Install the same add-on on each Home Assistant. Each one keeps its own directory: the **screens and people** that can be called here, and the **contacts** (other Home Assistant instances) it is paired with.

## How it works

```
 browser (Home) ⇄ HA Visio Home ⇄ ── peer link :8100 ── ⇄ HA Visio Grandparents ⇄ wall tablet (Grandparents)
        └──────────────────── audio + video, peer-to-peer (WebRTC) ────────────────────┘
```

- Browsers only ever talk to **their own** Home Assistant, through ingress. No token, no cross-site login.
- The two add-ons keep one authenticated connection between them (peer link). It carries presence and call signalling only.
- Audio and video go straight from one browser to the other (WebRTC).

## Setup

### 1. On each Home Assistant

1. Add the repository `https://github.com/FRHOME/ha-visio`, install **HA Visio**.
2. In **Configuration**, set **Name of this Home Assistant** (e.g. `Home`). Leave the rest as is.
3. Start it and enable **Show in sidebar**.
4. Open **Visio → ⚙️ → Screens & people here** and add what can be called here:
   - a **Screen** (wall tablet, kiosk): recognised by its browser User-Agent (open Visio on the tablet once and use *Use this browser*, or type e.g. `KioskSatellite`);
   - a **Person**: recognised by their Home Assistant user name.

### 2. Pair two instances (once)

1. On the first one: **⚙️ → Invite a Home Assistant**. Check the proposed address of *this* Home Assistant (its IP + port `8100`), then **Create the code**.
2. On the other one: **⚙️ → I have a code**, paste it, check *its* own address, then **Pair**.

The code is valid 15 minutes and works once. Each side now lists the other as a contact, online when the peer link is up. Removing a contact removes the pairing on both sides.

Per contact you can choose **what it may call here** (everything by default).

### 3. Call

Open **Visio**: each contact shows its screens and people. This Home Assistant itself comes first (marked *here*): call a screen or a person of the same home, like an intercom. Tap one, or **Everyone** to ring every screen/person marked *Rings when a contact calls “Everyone”*. The first to answer takes the call; the others stop ringing.

## On your dashboards

The add-on installs a dashboard module by itself (option `install_card`, on by default): it copies `ha-visio.js` to `/config/www/ha-visio/` and adds it to *Settings → Dashboards → Resources*. Reload the browser page once after the first start.

- **Incoming calls** ring on every dashboard of that Home Assistant — browser, companion app, wall tablet — with a banner at the top of the screen, like a phone: **Decline** or **Answer**. The dashboard stays usable while it rings.
- **During a call** the video opens in a window over the dashboard; **Shrink** turns it into a thumbnail you can drag around, tap it to bring it back.
- **To call**, add the card anywhere, for example in a pop-up:

```yaml
type: custom:ha-visio-card
title: Appeler          # optional, "" to hide the header
contacts: [Grandparents]    # optional: only these contacts
endpoints: [Tablette]   # optional: only these screens/people
show_everyone: true     # optional: the "Everyone" button
```

The banner rings on the screens and people the call targets, as recognised in *Screens & people here* (User-Agent for screens, Home Assistant user for people).

## Kiosk screens (Kiosk Satellite…)

With the dashboard module, a kiosk showing a dashboard rings by itself: you only need *Switched off during the call* (screensaver, motion detection holding the camera). The page-opening services below are only useful for kiosks that do not show a Home Assistant dashboard.

For a screen, open **Kiosk control** to let HA Visio wake it up on an incoming call:

| Field | Example | Role |
|---|---|---|
| Home Assistant URL as seen by the kiosk | `http://127.0.0.1:2325` | Kiosk Satellite serves HA on localhost, which browsers treat as a secure context: required for the camera. |
| Service that opens a page | `esphome.ks_tablette_open_url` | Opens the Visio page when a call comes in. |
| Service that closes the page | `esphome.ks_tablette_close_url` | Called when the call ends. |
| Button pressed after the call | `button.ks_tablette_dashboard` | Back to the dashboard. |
| Switched off / on during the call | `switch.ks_tablette_screensaver` | Restored to their previous state afterwards. |

Wall screens with kiosk control get the calling page but not the settings.

## Phones (iOS calls)

With the `phone_calls` option on (default), the add-on also installs a small **HA Visio** integration. Each contact becomes a camera entity (`camera.ha_visio_<contact>`), and incoming calls can also ring your phones (see below for what each app supports).

1. Update the add-on, then restart Home Assistant when the notification asks for it. The integration then adds itself (**Settings → Devices & services → HA Visio**).
2. Open **HA Visio → Configure**: pick the phones to ring (their `notify.mobile_app_…` services) and, optionally, which of your screens or people a call must target to ring them.
3. By default each phone gets a regular, time-sensitive notification: **Answer** opens the call in Home Assistant, **Decline** declines it. This works with the Home Assistant app from the App Store and Google Play.
   Native calls (CallKit, the phone rings like a real call) need a Home Assistant iOS app with incoming-call support, which is not in the App Store yet: it was proposed in [home-assistant/iOS#6297](https://github.com/home-assistant/iOS/pull/6297) and waits for the new mobile_app integration. If you build such an app yourself, list the phone in **Phones with incoming calls** and turn on **Settings → Notifications → Incoming calls** in the app.
4. For the phone's microphone to reach the caller, enable **Settings → System → Labs → Two-way audio**. Without it, the phone can see and hear the caller but cannot talk.

When a phone answers, the other screens stop ringing; when a screen answers, the phones stop ringing. Declining or hanging up on the phone ends the call for the caller too.

The phone receives the caller's camera and microphone directly from the caller's browser, like a screen does. It goes through your own Home Assistant only for signalling.

### Voice and video calls

Each target has two buttons: a voice call and a video call (SIP phones: voice only). An incoming video call can also be answered with audio only. During a call you can turn the camera on or off at any time (the other side sees it at once), flip between the front and back cameras on phones, mute the microphone, and shrink the call to a floating window.

### Sound on phones and headsets

On a computer or an Android device, the **Headset** button lists the microphones and, where the browser allows it, the outputs.

On iPhone and iPad, iOS decides where the sound goes: the loudspeaker, or a connected headset (AirPods, wired), which it picks by itself. A web page cannot select the earpiece there, so the call screen offers no output choice. The earpiece needs native calls (CallKit) in the Home Assistant app, see **Phones** above.

## SIP phones

IP phones, door stations and smart speakers with a SIP client can call and be called like a screen. HA Visio does not talk to them directly: they are registered on your own PBX, and HA Visio registers there too, as one WebRTC extension. Any PBX that accepts SIP over WebSocket with WebRTC works (Asterisk, FreeSWITCH, FreePBX…). Audio flows between the browser and the PBX, which converts it for the phone.

1. On the PBX, create:
   - an extension for HA Visio, with WebRTC (DTLS-SRTP, ICE, Opus or G.711);
   - an extension for each phone, as you would for any SIP phone;
   - a rule that sends the dial codes of HA Visio (by default 8XX and 9XX) to the HA Visio extension, keeping the dialed number.
2. In the add-on **Configuration**, set `sip_server` (e.g. `ws://192.168.1.10:8088/ws`), `sip_username` and `sip_password`. The settings page then shows "registered to the PBX".
3. In HA Visio **Settings**, add a **SIP phone** with its extension on the PBX. Share it with contacts like a screen.

Each contact and each local screen, person or phone gets a **dial code** (contacts from 901, local endpoints from 801), shown in the settings and editable. A phone dials it to call everyone at that contact, or that screen or person here. The screen that rings shows the phone's name.

**Drop in**: a phone that Home Assistant can make pick up (an action such as `esphome.kitchen_phone_answer`) can answer by itself when chosen screens or people of the same Home Assistant call it. Set its answer action and tick them in the phone's settings. Calls from contacts always ring.

### Example with the Asterisk add-on

With the [Asterisk add-on](https://github.com/TECH7Fox/asterisk-hass-addons), put these files in `/addon_configs/<id>_asterisk/asterisk/custom/` (the add-on page shows the exact folder), then restart the add-on. Use `ws://<IP of Home Assistant>:8088/ws` as `sip_server`.

`pjsip_custom.conf`:

```ini
; HA Visio: a WebRTC client over the WebSocket
[visio]
type = endpoint
context = default
disallow = all
allow = opus,ulaw
webrtc = yes
auth = visio
aors = visio
[visio]
type = auth
auth_type = userpass
username = visio
password = <a long random password>
[visio]
type = aor
max_contacts = 1
remove_existing = yes

; A SIP phone over TLS with SRTP, e.g. a smart speaker
[201]
type = endpoint
transport = transport-tls
context = default
disallow = all
allow = ulaw
media_encryption = sdes
direct_media = no
auth = 201
aors = 201
callerid = "Kitchen" <201>
[201]
type = auth
auth_type = userpass
username = 201
password = <another password>
[201]
type = aor
max_contacts = 1
remove_existing = yes
```

`extensions.conf`: copy the add-on's `default/extensions.conf` and add, in `[default]`:

```ini
exten => _[89]XX,1,Dial(PJSIP/${EXTEN}@visio,60)
```

A phone that checks the PBX certificate (TLS) needs one issued for the name it connects to: use the **Let's Encrypt** add-on with a DNS challenge, point that name to Home Assistant in your local DNS, and set `certfile` / `keyfile` and `generate_ssl_cert: false` in the Asterisk add-on.

## Network

- Each add-on listens on port **8100** (peer link). It must be reachable from the other instance: same LAN, or a VPN between the sites (WireGuard, Tailscale, a site-to-site VPN of your router…). The two sites must use different IP ranges.
- WebRTC media needs the browsers of both sites to reach each other directly: true on a site-to-site VPN. STUN/TURN servers are optional; add a `turn:` server only for networks without such a VPN.
- Camera and microphone need a secure context: Home Assistant opened over **HTTPS** in browsers and the companion app, or `http://127.0.0.1…` on Kiosk Satellite.

## Security

- Pairing secret created by the add-on, stored only in `/data/visio.json` (included in add-on backups), and shown once inside the invitation code.
- Mutual challenge–response authentication on every peer connection; every frame is signed and sequence-numbered (no tampering, no replay). Frames are not encrypted: run the peer link inside your LAN/VPN, not on the open Internet.
- The integration talks to the add-on with a random token written to `/config/custom_components/ha_visio/addon.json` (readable only by Home Assistant).
- A peer can only reach the screens and people you share with it, and only through calls you answer.

## Automations

| | |
|---|---|
| `sensor.ha_visio` | `idle`, `calling`, `ringing` or `active`; attribute `calls` lists the current calls; `ingress_entry` is used by the dashboard module. |
| Event `ha_visio_incoming` | `call_id`, `from`, `contact`, `contact_id`, `endpoints`, `endpoint_ids`, `ring_duration` — e.g. raise the tablet volume, send a notification. |
| Event `ha_visio_answered` | `call_id`, `from`, `contact_id`, `phone` (`true` when a phone answered). |
| Event `ha_visio_ended` | `call_id`, `direction`, `reason` (`hangup`, `declined`, `missed`, `busy`, `unavailable`, `offline`, `disconnected`, `cancelled`), `remote`, `contact`, `contact_id`, `duration`. |

## Options

| Option | Default | |
|---|---|---|
| `instance_name` | `Home` | Name shown to the other instances. |
| `peer_url` | empty | Address of this instance for the others (`http://IP:8100`). Proposed automatically when empty. |
| `ring_duration` | `45` | Seconds before “No answer”. |
| `ice_servers` | Google STUN | STUN/TURN URLs. |
| `turn_username` / `turn_password` | empty | Only for a `turn:` server. |
| `log_level` | `info` | |
| `install_card` | `true` | Install the dashboard module (banner + card). |
| `phone_calls` | `true` | Install the HA Visio integration so calls can ring phones (see *Phones*). |
| `sip_server` | empty | SIP-over-WebSocket address of your PBX, for SIP phones (see *SIP phones*). |
| `sip_username` / `sip_password` | empty | HA Visio's extension on the PBX. |
| `sip_domain` | empty | SIP domain, when it differs from the PBX host. |
| `sip_verify_tls` | `true` | Check the PBX certificate on a `wss://` address. |
