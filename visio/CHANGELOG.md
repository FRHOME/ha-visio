# Changelog

## 0.6.3

- Add-on icon and logo.
- Documentation: what each phone app supports today (regular notification with Answer and Decline everywhere; native CallKit calls only with an iOS app that has incoming-call support), sound on iPhone, network requirements without any vendor-specific setup.
- README rewritten for sharing: features, how it works, requirements, known limitations, how to run the tests.
- Tests use neutral names and the add-on's current version.

## 0.6.2

- iPhone and iPad: the call screen no longer offers a speaker button or an output menu. Tests on a real iPhone showed that iOS ignores the output a web page picks: the sound stays on the loudspeaker, or on a connected headset (AirPods, wired), which iOS picks by itself. The earpiece will come with native calls in the companion app (CallKit).
- Phones: the call controls fit the screen (camera, flip, microphone, hang up).

## 0.6.1

- Dashboards really load the new module after an update: its address now changes with its content. Until now it kept the 0.5.4 address, so phones and browsers kept showing the old call screen.
- The call's sound plays in an audio element of its own, and iOS applies the chosen output (earpiece or loudspeaker) at once.
- The headset button shows only when a headset is connected, not for the phone's own speaker and earpiece.
- A test checks that the add-on, its server and its integration announce the same version.

## 0.6.0

Calls now work like a phone app.

- **Audio or video**: every target has a voice call button and a video call button (call page and dashboard card). SIP phones (Echo…) get only the voice call.
- **Answering**: an incoming call says whether it is a voice or a video call; a video call can also be answered with audio only. The phone notification says it too.
- **During the call**: turn the camera on or off at any time (the other side sees it at once, without reconnecting), flip between the front and back cameras on phones, mute the microphone, and switch between the earpiece and the loudspeaker on phones that allow it. A voice call starts on the earpiece, a video call on the loudspeaker with the front camera; turning the camera on goes hands-free.
- When the other side has no camera on, its name is shown instead of a black picture.
- Headsets (AirPods, Bluetooth) keep their own button, shown only when one is connected.
- Each call logs, at info level, what the browser offers (outputs, cameras), to help with phones that cannot choose the earpiece.

## 0.5.7

- Phones: a new option, **Phones with incoming calls (CallKit)**, says which phones have a Home Assistant app that rings like a real call. The other phones now get a clear, time-sensitive notification ("Alice (South) is calling") with **Answer**, which opens the call in Home Assistant, and **Decline**, instead of a raw `incoming_call` notification.
- The caller is shown with their home when it differs (a person calling from another home).

## 0.5.6

- iPhone and iPad: the **Audio** button is always there in a call and offers **Earpiece** and **Loudspeaker** (and connected headsets) where iOS lists them. Picking the earpiece is what makes Safari route a call there.
- The loudspeaker (default output) is now listed next to the other outputs everywhere.

## 0.5.5

- In a call, a new **Audio** button (call page and dashboard module) lists the microphones and, where the browser can route sound (Chrome, Edge, Android), the outputs: earpiece, loudspeaker, AirPods or another headset.
- A Bluetooth headset is picked automatically when the call starts or when it connects during the call, and the call goes back to the built-in microphone when it leaves.
- iPhone and iPad: the page now resets the audio session when a headset is picked, so the sound follows the AirPods, and gives the phone its normal audio back after the call. Safari does not let a web page choose between the earpiece and the loudspeaker; for that, answer in the companion app (CallKit).

## 0.5.4

- Dashboard module: works again for users who are not administrators (wall tablets) on Home Assistant 2026.12, which refuses them the generic Supervisor API. It now opens its session with Home Assistant's dedicated ingress commands, and falls back to the old way on older versions.

## 0.5.3

- A SIP phone shows the contact's name (e.g. "South") for calls from a contact, and the caller's name for local calls.

## 0.5.2

- Drop in on SIP phones: a phone can pick up by itself when chosen screens or people of the same Home Assistant call it. Set its answer action (e.g. `esphome.kitchen_phone_answer`) and tick who may drop in. Calls from contacts always ring.

## 0.5.1

- Settings: the "Add a screen, a person or a phone" button works again.

## 0.5.0

SIP phones: IP phones, door stations, smart speakers with a SIP client (Echo with TECHO5…).

- New endpoint type "SIP phone": HA Visio calls its extension through your PBX, and it rings like any screen. Picking it up answers the call; audio flows between the browser and the PBX.
- A SIP phone calls a contact or a local screen or person by dialing its dial code (contacts from 901, local endpoints from 801, editable). The callee's screen rings with the phone's name.
- Works with any WebRTC-capable PBX (Asterisk, FreeSWITCH, FreePBX): HA Visio registers as one WebRTC extension over SIP-over-WebSocket. New options `sip_server`, `sip_username`, `sip_password`, `sip_domain`, `sip_verify_tls`. Nothing changes when `sip_server` is empty.
- Screens answer a peer that does not trickle ICE candidates (a PBX) with a complete answer.
- A call from a SIP phone answered on a mobile phone (HA Visio integration) is not supported yet: it is hung up.
- Needs the same version on both Home Assistant instances.

## 0.4.0

Answer on a phone, like a phone call.

- New HA Visio integration, installed and set up by the add-on (option `phone_calls`, on by default; Home Assistant asks for one restart). Each contact becomes a camera with two-way audio, `camera.ha_visio_<contact>`, whose stream is the call with that contact.
- Calls ring the phones chosen in the integration's options with an `incoming_call` notification: the Home Assistant iOS app rings it as a phone call and, once answered, carries the caller's audio and video in the phone's call (lock screen, CarPlay, headphones, Apple Watch). Decline and Hang up on the phone end the call; the phones stop ringing when a screen answers or the caller hangs up.
- The caller's screen answers the phone's offers (one connection per direction) instead of making its own; media still flow directly between the two.
- `ha_visio_incoming`, `ha_visio_answered` and `ha_visio_ended` carry `contact_id`; `ha_visio_incoming` carries `ring_duration`, `ha_visio_answered` carries `phone`.
- Needs the same version on both Home Assistant instances.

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
