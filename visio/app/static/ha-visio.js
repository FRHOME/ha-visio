/*
 * HA Visio — dashboard integration.
 *
 * Loaded as a Lovelace resource (installed automatically by the add-on). It provides:
 *  - a call client living in the Home Assistant page itself (signalling through the
 *    add-on's ingress WebSocket, media peer-to-peer WebRTC);
 *  - a phone-like incoming-call banner on top of any dashboard (Answer / Decline),
 *    which never takes over the screen;
 *  - a call window that can be shrunk to a floating thumbnail;
 *  - <ha-visio-card>, a card listing the contacts to call.
 */
if (!window.__haVisio) {
window.__haVisio = true;

const VERSION = '0.5.4';
const SLUG = new URL(import.meta.url).searchParams.get('slug') || '';
const SENSOR = 'sensor.ha_visio';

// ---------------------------------------------------------------- i18n
const I18N = {
  en: {
    visio: 'Video call', here: 'here', everyone: 'Everyone', online: 'Online', offline: 'Offline', connecting: 'Connecting…',
    notRunning: 'HA Visio add-on not reachable', noContacts: 'No contacts yet — pair another Home Assistant in the HA Visio panel.',
    incoming: 'Video call', from: '{0}', calling: 'Calling {0}…', ringing: 'Ringing…', answer: 'Answer', decline: 'Decline',
    cancel: 'Cancel', hangup: 'Hang up', mic: 'Microphone', cam: 'Camera', audio: 'Headset', speaker: 'Speaker', flip: 'Flip camera', answerAudio: 'Answer with audio only', incomingVideo: 'Video call', incomingAudio: 'Voice call', callAudio: 'Voice call', callVideo: 'Video call', noEarpiece: 'This browser always plays calls on the loudspeaker. Use AirPods, or answer in the Home Assistant app.', audioIn: 'Microphone', audioOut: 'Listen on',
    audioHint: 'Pick the earpiece to hold the phone to your ear, or your AirPods. A Bluetooth headset is used automatically when connected.', loudspeaker: 'Loudspeaker', earpiece: 'Earpiece', noOutput: 'This app does not let a web page choose where the sound goes. Use AirPods, or answer in the Home Assistant app.', shrink: 'Shrink', expand: 'Expand',
    endHangup: 'Call ended', endDeclined: 'Call declined', endMissed: 'No answer', endBusy: 'Busy', endUnavailable: 'Unavailable',
    endOffline: 'Not reachable', endDisconnected: 'Call dropped', endCancelled: 'Call ended', endTaken: 'Answered on another screen',
    unstable: 'Unstable connection…',
    needHttps: 'No camera/mic over plain HTTP — you will see and hear without being seen.',
    needPerm: 'Camera/mic blocked by the browser — you will see and hear without being seen.',
    noDevice: 'No camera or mic found — you will see and hear without being seen.', noCam: 'No camera found — audio only from this side.',
    busyDevice: 'Camera or mic used by another app — you will see and hear without being seen.',
    errBusyLocal: 'A call is already in progress', errOffline: 'Not reachable', errUnavailable: 'Not available', errUnknownContact: 'Unknown contact',
  },
  fr: {
    visio: 'Appel vidéo', here: 'ici', everyone: 'Tout le monde', online: 'En ligne', offline: 'Hors ligne', connecting: 'Connexion…',
    notRunning: 'Module HA Visio injoignable', noContacts: 'Aucun contact — appaire un autre Home Assistant dans le panneau HA Visio.',
    incoming: 'Appel vidéo', from: '{0}', calling: 'Appel de {0}…', ringing: 'Ça sonne…', answer: 'Répondre', decline: 'Refuser',
    cancel: 'Annuler', hangup: 'Raccrocher', mic: 'Micro', cam: 'Caméra', audio: 'Casque', speaker: 'Haut-parleur', flip: 'Retourner la caméra', answerAudio: 'Répondre en audio', incomingVideo: 'Appel vidéo', incomingAudio: 'Appel audio', callAudio: 'Appel audio', callVideo: 'Appel vidéo', noEarpiece: 'Ce navigateur joue toujours les appels sur le haut-parleur. Utilise des AirPods, ou réponds dans l’app Home Assistant.', audioIn: 'Micro', audioOut: 'Écouter sur',
    audioHint: 'Choisis l’écouteur pour téléphoner à l’oreille, ou tes AirPods. Un casque Bluetooth est utilisé automatiquement dès qu’il est connecté.', loudspeaker: 'Haut-parleur', earpiece: 'Écouteur', noOutput: 'Cette app ne laisse pas une page web choisir la sortie du son. Utilise des AirPods, ou réponds dans l’app Home Assistant.', shrink: 'Réduire', expand: 'Agrandir',
    endHangup: 'Appel terminé', endDeclined: 'Appel refusé', endMissed: 'Pas de réponse', endBusy: 'Occupé', endUnavailable: 'Indisponible',
    endOffline: 'Injoignable', endDisconnected: 'Appel coupé', endCancelled: 'Appel terminé', endTaken: 'Répondu sur un autre écran',
    unstable: 'Connexion instable…',
    needHttps: 'Pas de caméra/micro en HTTP — tu verras et entendras sans être vu.',
    needPerm: 'Caméra/micro bloqués par le navigateur — tu verras et entendras sans être vu.',
    noDevice: 'Aucune caméra ni micro — tu verras et entendras sans être vu.', noCam: 'Aucune caméra — son seulement de ce côté.',
    busyDevice: 'Caméra ou micro utilisés par une autre app — tu verras et entendras sans être vu.',
    errBusyLocal: 'Un appel est déjà en cours', errOffline: 'Injoignable', errUnavailable: 'Indisponible', errUnknownContact: 'Contact inconnu',
  },
};
let LANG = (navigator.language || 'en').toLowerCase().startsWith('fr') ? 'fr' : 'en';
const t = (k, ...a) => (I18N[LANG][k] ?? I18N.en[k] ?? k).replace(/\{(\d)\}/g, (_, i) => a[i] ?? '');
const REASON = { hangup: 'endHangup', declined: 'endDeclined', missed: 'endMissed', busy: 'endBusy', unavailable: 'endUnavailable',
  offline: 'endOffline', disconnected: 'endDisconnected', cancelled: 'endCancelled', taken: 'endTaken' };
const ERR = { busy_local: 'errBusyLocal', offline: 'errOffline', unavailable: 'errUnavailable', unknown_contact: 'errUnknownContact' };

// ---------------------------------------------------------------- icons (Material Design Icons, Apache 2.0)
const P = {
  phone: 'M6.62,10.79C8.06,13.62 10.38,15.94 13.21,17.38L15.41,15.18C15.69,14.9 16.08,14.82 16.43,14.93C17.55,15.3 18.75,15.5 20,15.5A1,1 0 0,1 21,16.5V20A1,1 0 0,1 20,21A17,17 0 0,1 3,4A1,1 0 0,1 4,3H7.5A1,1 0 0,1 8.5,4C8.5,5.25 8.7,6.45 9.07,7.57C9.18,7.92 9.1,8.31 8.82,8.59L6.62,10.79Z',
  hangup: 'M12,9C10.4,9 8.85,9.25 7.4,9.72V12.82C7.4,13.21 7.17,13.56 6.84,13.72C5.86,14.21 4.97,14.84 4.17,15.57C4,15.75 3.75,15.86 3.5,15.86C3.2,15.86 2.95,15.74 2.77,15.56L0.29,13.08C0.11,12.9 0,12.65 0,12.38C0,12.1 0.11,11.85 0.29,11.67C3.34,8.77 7.46,7 12,7C16.54,7 20.66,8.77 23.71,11.67C23.89,11.85 24,12.1 24,12.38C24,12.65 23.89,12.9 23.71,13.08L21.23,15.56C21.05,15.74 20.8,15.86 20.5,15.86C20.25,15.86 20,15.75 19.82,15.57C19.03,14.84 18.14,14.21 17.16,13.72C16.83,13.56 16.6,13.21 16.6,12.82V9.72C15.15,9.25 13.6,9 12,9Z',
  video: 'M17,10.5V7A1,1 0 0,0 16,6H4A1,1 0 0,0 3,7V17A1,1 0 0,0 4,18H16A1,1 0 0,0 17,17V13.5L21,17.5V6.5L17,10.5Z',
  videoOff: 'M3.27,2L2,3.27L4.73,6H4A1,1 0 0,0 3,7V17A1,1 0 0,0 4,18H16C16.2,18 16.39,17.92 16.54,17.82L19.73,21L21,19.73M21,6.5L17,10.5V7A1,1 0 0,0 16,6H9.82L21,17.18V6.5Z',
  phone: 'M6.62,10.79C8.06,13.62 10.38,15.94 13.21,17.38L15.41,15.18C15.69,14.9 16.08,14.82 16.43,14.93C17.55,15.3 18.75,15.5 20,15.5A1,1 0 0,1 21,16.5V20A1,1 0 0,1 20,21A17,17 0 0,1 3,4A1,1 0 0,1 4,3H7.5A1,1 0 0,1 8.5,4C8.5,5.25 8.7,6.45 9.07,7.57C9.18,7.92 9.1,8.31 8.82,8.59L6.62,10.79Z',
  flip: 'M20,5H16.83L15,3H9L7.17,5H4A2,2 0 0,0 2,7V19A2,2 0 0,0 4,21H20A2,2 0 0,0 22,19V7A2,2 0 0,0 20,5M12,18A5,5 0 0,1 7.1,14H5L8,11L11,14H9.1A3,3 0 0,0 15,13H17A5,5 0 0,1 12,18M16,12L13,9H14.9A3,3 0 0,0 9,11H7A5,5 0 0,1 16.9,10H19L16,13Z',
  headset: 'M12,1C7,1 3,5 3,10V17A3,3 0 0,0 6,20H9V12H5V10A7,7 0 0,1 12,3A7,7 0 0,1 19,10V12H15V20H18A3,3 0 0,0 21,17V10C21,5 16.97,1 12,1Z',
  speaker: 'M14,3.23V5.29C16.89,6.15 19,8.83 19,12C19,15.17 16.89,17.84 14,18.7V20.77C18,19.86 21,16.28 21,12C21,7.72 18,4.14 14,3.23M16.5,12C16.5,10.23 15.5,8.71 14,7.97V16C15.5,15.29 16.5,13.76 16.5,12M3,9V15H7L12,20V4L7,9H3Z',
  mic: 'M12,2A3,3 0 0,1 15,5V11A3,3 0 0,1 12,14A3,3 0 0,1 9,11V5A3,3 0 0,1 12,2M19,11C19,14.53 16.39,17.44 13,17.93V21H11V17.93C7.61,17.44 5,14.53 5,11H7A5,5 0 0,0 12,16A5,5 0 0,0 17,11H19Z',
  micOff: 'M19,11C19,12.19 18.66,13.3 18.1,14.28L16.87,13.05C17.14,12.43 17.3,11.74 17.3,11H19M15,11.16L9,5.18V5A3,3 0 0,1 12,2A3,3 0 0,1 15,5V11L15,11.16M4.27,3L21,19.73L19.73,21L15.54,16.81C14.77,17.27 13.91,17.58 13,17.72V21H11V17.72C7.72,17.23 5,14.41 5,11H6.7C6.7,14 9.24,16.1 12,16.1C12.81,16.1 13.6,15.91 14.31,15.58L12.65,13.92L12,14A3,3 0 0,1 9,11V10.28L3,4.27L4.27,3Z',
  shrink: 'M19.5,3.09L15,7.59V4H13V11H20V9H16.41L20.91,4.5L19.5,3.09M4,13V15H7.59L3.09,19.5L4.5,20.91L9,16.41V20H11V13H4Z',
  expand: 'M10,21V19H6.41L10.91,14.5L9.5,13.09L5,17.59V14H3V21H10M14.5,10.91L19,6.41V10H21V3H14V5H17.59L13.09,9.5L14.5,10.91Z',
};
const svg = (d) => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${d}"/></svg>`;
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const initial = (s) => (String(s || '?').trim()[0] || '?').toUpperCase();

// ---------------------------------------------------------------- phone answering
// A call answered on a phone, through the Home Assistant app and the HA Visio integration. The phone
// opens one WebRTC connection per direction, as it does for any camera, and makes the offers itself:
// one to receive our camera and microphone, one to send its own microphone. Each signal names its
// connection (session); every offer is answered here, sending what the phone asks to receive.
class PhoneSessions {
  constructor(ice, local, onSignal, onTrack, onFailed) {
    Object.assign(this, { ice, local, onSignal, onTrack, onFailed });
    this.pcs = new Map(); this.pending = new Map();
  }
  async signal(d) {
    const id = String(d.session);
    if (d.sdp && d.sdp.type === 'offer') {
      if (this.pcs.has(id)) return;
      const pc = new RTCPeerConnection({ iceServers: this.ice });
      this.pcs.set(id, pc);
      pc.onicecandidate = (e) => { if (e.candidate) this.onSignal({ session: id, ice: e.candidate }); };
      pc.ontrack = (e) => this.onTrack(e.track);
      pc.onconnectionstatechange = () => { if (pc.connectionState === 'failed' && this.pcs.get(id) === pc) this.onFailed(); };
      await pc.setRemoteDescription(d.sdp);
      const dirs = offerDirections(d.sdp.sdp || '');
      for (const tr of pc.getTransceivers()) {
        const dir = dirs.get(tr.mid) || 'sendrecv';
        const kind = tr.receiver.track.kind;
        const wanted = dir === 'recvonly' || dir === 'sendrecv';
        const track = wanted ? this.local.getTracks().find((t) => t.kind === kind) : null;
        const receive = dir === 'sendonly' || dir === 'sendrecv';
        if (track) { await tr.sender.replaceTrack(track); if (tr.sender.setStreams) tr.sender.setStreams(this.local); }
        tr.direction = track ? (receive ? 'sendrecv' : 'sendonly') : (receive ? 'recvonly' : 'inactive');
      }
      await pc.setLocalDescription(await pc.createAnswer());
      this.onSignal({ session: id, sdp: await settled(pc, d.sdp.sdp) });
      for (const c of this.pending.get(id) || []) await pc.addIceCandidate(c).catch(() => {});
      this.pending.delete(id);
    } else if (d.ice) {
      const pc = this.pcs.get(id);
      if (pc && pc.remoteDescription) await pc.addIceCandidate(d.ice).catch(() => {});
      else { if (!this.pending.has(id)) this.pending.set(id, []); this.pending.get(id).push(d.ice); }
    }
  }
  close() { for (const pc of this.pcs.values()) pc.close(); this.pcs.clear(); this.pending.clear(); }
}
// Where the call's sound goes and which microphone it uses. Phones give a web page no reliable output
// picker (iOS follows the microphone and its audio session), so this offers what the browser can do:
// the microphones it lists (on iOS a Bluetooth one, like AirPods, takes the sound with it), the outputs
// it can route to (setSinkId), and it follows a headset that connects or leaves during the call.
const AudioRoute = {
  HEADSET: /airpods|bluetooth|headset|headphone|casque|[ée]couteur|buds|hands-?free|\bbt\b/i,
  isHeadset(d) { return this.HEADSET.test(d?.label || ''); },
  async devices() {
    if (!navigator.mediaDevices?.enumerateDevices) return { inputs: [], outputs: [] };
    const all = await navigator.mediaDevices.enumerateDevices();
    const real = (d) => d.deviceId && d.deviceId !== 'default' && d.deviceId !== 'communications';
    const inputs = all.filter((d) => d.kind === 'audioinput' && real(d));
    // The empty sink id is the default output: the loudspeaker on a phone. On iPhone, picking the
    // receiver's id (the earpiece) is what makes WebKit route the call there.
    const named = (d) => d.kind === 'audiooutput' && real(d) && !/^(par d[ée]faut|default)\b/i.test(d.label);
    const outputs = 'setSinkId' in HTMLMediaElement.prototype && !/iPhone|iPad|iPod/.test(navigator.userAgent) && all.some(named)
      ? [{ deviceId: '', label: '' }, ...all.filter(named)] : [];
    return { inputs, outputs };
  },
  current(stream) { return stream?.getAudioTracks()[0]?.getSettings?.().deviceId || ''; },
  // Switch the microphone of the local stream and of every connection that sends it.
  async useInput(stream, deviceId, pcs) {
    const old = stream.getAudioTracks()[0];
    const fresh = await navigator.mediaDevices.getUserMedia({ audio: {
      deviceId: { exact: deviceId }, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    const track = fresh.getAudioTracks()[0];
    for (const pc of pcs) {
      for (const s of pc.getSenders()) if (s.track && s.track.kind === 'audio') await s.replaceTrack(track).catch(() => {});
    }
    if (old) { track.enabled = old.enabled; stream.removeTrack(old); old.stop(); }
    stream.addTrack(track);
    this.kick();
    return track;
  },
  async useOutput(deviceId, elements) {
    for (const el of elements) if (el && el.setSinkId) await el.setSinkId(deviceId).catch(() => {});
    this.output = deviceId;
  },
  // iOS keeps the previous route until its audio session is set again (WebKit bug 282939).
  kick() {
    const s = navigator.audioSession;
    if (!s) return;
    try { s.type = 'auto'; s.type = 'play-and-record'; } catch (_) {}
  },
  // Prefer a headset: at the start of a call, and when one connects. Back to the default mic when it leaves.
  async follow(stream, pcs, known) {
    if (this.IOS) return false;   // iOS routes headsets itself
    const { inputs } = await this.devices();
    const ids = new Set(inputs.map((d) => d.deviceId));
    const cur = this.current(stream);
    const fresh = inputs.find((d) => this.isHeadset(d) && !known.has(d.deviceId));
    let target = null;
    if (fresh && fresh.deviceId !== cur) target = fresh.deviceId;
    else if (cur && !ids.has(cur) && inputs.length) target = (inputs.find((d) => this.isHeadset(d)) || inputs[0]).deviceId;
    known.clear(); ids.forEach((i) => known.add(i));
    if (target) { await this.useInput(stream, target, pcs).catch(() => {}); return true; }
    return false;
  },
  IOS: /iPhone|iPad|iPod/.test(navigator.userAgent),
  name(d, i, kind, speaker, earpiece) {
    if (d.deviceId === '' && speaker) return speaker;
    if (earpiece && d.kind === 'audiooutput' && /receiver|r[ée]cepteur|^iphone$/i.test(d.label)) return earpiece;
    return d.label || `${kind} ${i + 1}`;
  },
};

// The local side of a call, like a phone app: an audio call starts on the earpiece with the camera off,
// a video call on the loudspeaker with the front camera. The camera can be turned on, off or flipped
// during the call without renegotiating: every connection keeps a video sender whose track is swapped.
class CallMedia {
  constructor() { this.reset(); }
  reset() {
    this.stream = null; this.facing = 'user'; this.video = false; this.speaker = true;
    this.cameras = 0; this.receiver = ''; this.canEarpiece = false; this.override = '';
  }
  camera() { return { facingMode: { ideal: this.facing }, width: { ideal: 1280 }, height: { ideal: 720 } }; }
  // Opens the microphone, and the camera for a video call. Returns a note key when something is missing.
  async open(video) {
    this.reset();
    let note = null, stream = null, err = null;
    if (!navigator.mediaDevices || !window.isSecureContext) note = 'needHttps';
    else {
      try { if (navigator.audioSession) navigator.audioSession.type = 'play-and-record'; } catch (_) {}
      const audio = { echoCancellation: true, noiseSuppression: true, autoGainControl: true };
      const tries = video ? [{ audio, video: this.camera() }, { audio }, { video: this.camera() }] : [{ audio }];
      for (const c of tries) {
        try { stream = await navigator.mediaDevices.getUserMedia(c); break; }
        catch (e) { err = e; if (e.name === 'NotAllowedError' || e.name === 'SecurityError') break; }
      }
      if (!stream) note = { NotAllowedError: 'needPerm', SecurityError: 'needPerm', NotReadableError: 'busyDevice', AbortError: 'busyDevice' }[err?.name] || 'noDevice';
      else if (video && !stream.getVideoTracks().length) note = 'noCam';
    }
    this.stream = stream || new MediaStream();
    this.video = this.stream.getVideoTracks().length > 0;
    this.speaker = this.video;
    await this.devices();
    return note;
  }
  async devices() {
    const all = navigator.mediaDevices?.enumerateDevices ? await navigator.mediaDevices.enumerateDevices().catch(() => []) : [];
    this.cameras = all.filter((d) => d.kind === 'videoinput').length;
    this.headset = this.hasHeadset(all);
    const sink = 'setSinkId' in HTMLMediaElement.prototype;
    const rx = all.find((d) => d.kind === 'audiooutput' && /receiver|earpiece|[ée]couteur|r[ée]cepteur|^iphone$/i.test(d.label)
      && !/speaker|haut-parleur/i.test(d.label));
    this.receiver = sink && rx ? rx.deviceId : '';
    this.canEarpiece = !!this.receiver;
    return all;
  }
  // What the browser offers, sent to the add-on log once per call to see what a phone allows.
  async report() {
    const all = await this.devices();
    return {
      ua: navigator.userAgent, sinkId: 'setSinkId' in HTMLMediaElement.prototype, audioSession: navigator.audioSession?.type ?? null,
      devices: all.map((d) => `${d.kind}:${d.label || '?'}`), earpiece: this.canEarpiece,
    };
  }
  // The sound output for the remote media element(s): '' is the default (loudspeaker), else the earpiece.
  // Phones only: a computer or a tablet has one output, picked by the system.
  get handset() { return /iPhone|iPod|Android.*Mobile/.test(navigator.userAgent); }
  // Whether this browser really sends the sound where the page asks. iPhones and iPads do not: iOS
  // keeps the loudspeaker (or a connected headset) whatever the page picks, so no choice is offered
  // there; the companion app's native calls (CallKit) are the way to get the earpiece.
  get routable() { return 'setSinkId' in HTMLMediaElement.prototype && !/iPhone|iPad|iPod/.test(navigator.userAgent); }
  // Whether the call is heard on the loudspeaker, as the speaker button shows it.
  get loud() { return this.speaker || !this.canEarpiece; }
  sink() { return this.override || (this.speaker || !this.receiver ? '' : this.receiver); }
  // An output picked in the audio menu: the loudspeaker, the earpiece, or a headset.
  choose(id) {
    this.override = '';
    if (id === '' || id === this.receiver) this.setSpeaker(id === ''); else this.override = id;
  }
  // The call's sound plays in one <audio> element of its own (the <video> stays muted): iOS routes a
  // call through the output picked on that element, the earpiece only when it is picked there.
  get player() {
    if (!this._player) {
      const a = document.createElement('audio');
      a.autoplay = true; a.setAttribute('playsinline', ''); a.style.display = 'none';
      document.body.appendChild(a);
      this._player = a;
    }
    return this._player;
  }
  play(remote) {
    const a = this.player;
    const tracks = remote ? remote.getAudioTracks() : [];
    const cur = a.srcObject ? a.srcObject.getAudioTracks() : [];
    if (tracks.length !== cur.length || tracks.some((t, i) => t !== cur[i])) a.srcObject = tracks.length ? new MediaStream(tracks) : null;
    if (a.srcObject) a.play().catch(() => {});
    return this.applySink();
  }
  async applySink() {
    const a = this.player, id = this.sink();
    if (!a.setSinkId || a.sinkId === id) return;
    await a.setSinkId(id).catch((e) => console.warn('[HA Visio] setSinkId', e));
    // iOS picks the route when the audio session is set: set it again so the new output applies now.
    try { const s = navigator.audioSession; if (s) { s.type = 'auto'; s.type = 'play-and-record'; } } catch (_) {}
  }
  // A headset (AirPods, Bluetooth, wired): any device that is not the phone's own.
  hasHeadset(all) {
    const own = /iphone|haut-parleur|speaker|r[ée]cepteur|receiver|par d[ée]faut|default|built-in|int[ée]gr/i;
    return all.some((d) => (d.kind === 'audioinput' || d.kind === 'audiooutput') && d.label && !own.test(d.label));
  }
  attach(pc, offerer) {
    for (const tr of this.stream.getTracks()) pc.addTrack(tr, this.stream);
    if (offerer) {
      if (!this.stream.getAudioTracks().length) pc.addTransceiver('audio', { direction: 'recvonly' });
      if (!this.stream.getVideoTracks().length) pc.addTransceiver('video', { direction: 'sendrecv', streams: [this.stream] });
    }
  }
  // Before answering: keep the video line open both ways so the camera can be turned on later.
  beforeAnswer(pc) {
    for (const t of pc.getTransceivers()) {
      if (t.receiver.track.kind === 'video' && !t.sender.track && t.direction === 'recvonly' && !t.stopped) {
        t.direction = 'sendrecv';
        if (t.sender.setStreams) t.sender.setStreams(this.stream);
      }
    }
  }
  async _swap(track, pcs) {
    for (const pc of pcs) {
      for (const t of pc.getTransceivers()) {
        if (t.stopped || t.receiver.track.kind !== 'video') continue;
        if (t.currentDirection && !/send/.test(t.currentDirection) && !/send/.test(t.direction)) continue;
        await t.sender.replaceTrack(track).catch(() => {});
      }
    }
  }
  async setCamera(on, pcs) {
    const old = this.stream.getVideoTracks()[0];
    if (on && !old) {
      const s = await navigator.mediaDevices.getUserMedia({ video: this.camera() });
      const tr = s.getVideoTracks()[0];
      this.stream.addTrack(tr);
      await this._swap(tr, pcs);
    } else if (!on && old) {
      await this._swap(null, pcs);
      old.stop(); this.stream.removeTrack(old);
    }
    this.video = !!this.stream.getVideoTracks()[0];
    if (this.video && !this._speakerSet) this.speaker = true;   // turning the camera on goes hands-free, as on a phone
  }
  async flip(pcs) {
    this.facing = this.facing === 'user' ? 'environment' : 'user';
    const old = this.stream.getVideoTracks()[0];
    if (!old) return;
    const enabled = old.enabled;
    old.stop(); this.stream.removeTrack(old);            // phones open one camera at a time
    const s = await navigator.mediaDevices.getUserMedia({ video: this.camera() });
    const tr = s.getVideoTracks()[0];
    tr.enabled = enabled;
    this.stream.addTrack(tr);
    await this._swap(tr, pcs);
  }
  setSpeaker(on) { this.speaker = on; this._speakerSet = true; this.override = ''; }
  close() {
    if (this._player) { this._player.srcObject = null; }
    this.stream?.getTracks().forEach((tr) => tr.stop());
    try { if (navigator.audioSession) { navigator.audioSession.type = 'playback'; navigator.audioSession.type = 'auto'; } } catch (_) {}
    this.reset(); this._speakerSet = false;
  }
}

// Whether a remote stream shows a picture: a muted or missing video track means the other side has no
// camera on (audio call), so the page shows their name instead of a black frame.
function remoteHasVideo(stream) {
  return !!stream && stream.getVideoTracks().some((t) => t.readyState === 'live' && !t.muted);
}

// A peer that does not trickle ICE candidates (a SIP PBX) needs them all in the answer itself.
async function settled(pc, remoteSdp) {
  if (/\r?\na=ice-options:[^\r\n]*trickle/.test(remoteSdp || '')) return pc.localDescription;
  if (pc.iceGatheringState !== 'complete') {
    await new Promise((resolve) => {
      const timer = setTimeout(resolve, 3000);
      pc.addEventListener('icegatheringstatechange', () => { if (pc.iceGatheringState === 'complete') { clearTimeout(timer); resolve(); } });
    });
  }
  return pc.localDescription;
}
// Direction of each m-line of an offer, by mid ("recvonly": the other side wants to receive it).
function offerDirections(sdp) {
  const out = new Map();
  for (const section of sdp.split(/\r?\nm=/).slice(1)) {
    const mid = (section.match(/\r?\na=mid:(\S+)/) || [])[1];
    const dir = (section.match(/\r?\na=(sendrecv|sendonly|recvonly|inactive)\b/) || [])[1] || 'sendrecv';
    if (mid !== undefined) out.set(mid, dir);
  }
  return out;
}

// ---------------------------------------------------------------- call client (one per page)
class VisioClient extends EventTarget {
  constructor() {
    super();
    this._hass = null;
    this.status = 'connecting';    // connecting | ready | error
    this.contacts = [];
    this.ice = [];
    this.call = null;              // { id, dir, name, sub, state: calling|ringing|incoming|active, t0 }
    this.ended = null;             // { reason, dir, at, duration }
    this.notice = null;
    this.mini = false;
    this.local = null; this.remote = null;
    this.media = new CallMedia();
    this.remoteCam = null;      // the other side's camera, as it tells us
    this.pc = null; this.pendingIce = []; this.orphan = false;
    this.phone = null;             // PhoneSessions, when the callee answered on a phone
    this.retry = 0; this.connecting = false;
    this.audio = { inputs: [], outputs: [], open: false, output: '', known: new Set() };
    navigator.mediaDevices?.addEventListener?.('devicechange', () => this.audioFollow());
  }

  // --- audio route ----------------------------------------------------------------
  pcs() { return [this.pc, ...(this.phone ? this.phone.pcs.values() : [])].filter(Boolean); }
  async audioRefresh() {
    Object.assign(this.audio, this.local ? await AudioRoute.devices() : { inputs: [], outputs: [] });
    this.emit();
  }
  async audioFollow() {
    if (!this.local || this.call?.state !== 'active') return;
    await AudioRoute.follow(this.local, this.pcs(), this.audio.known);
    await this.audioRefresh();
  }
  async setInput(id) {
    await AudioRoute.useInput(this.local, id, this.pcs()).catch((e) => console.warn('[HA Visio] audio input', e));
    await this.audioRefresh();
  }
  setOutput(id) { this.media.choose(id); this.media.applySink(); this.emit(); }

  get hass() { return document.querySelector('home-assistant')?.hass || this._hass; }
  setHass(h) {
    if (!h) return;
    this._hass = h;
    const lang = (h.locale?.language || h.language || '').toLowerCase();
    if (lang) LANG = lang.startsWith('fr') ? 'fr' : 'en';
    if (!this.ws && !this.connecting) this.connect();
  }
  emit() { this.dispatchEvent(new Event('change')); }
  say(key) { this.notice = { text: t(key), at: Date.now() }; this.emit(); setTimeout(() => { if (this.notice && Date.now() - this.notice.at >= 4400) { this.notice = null; this.emit(); } }, 4500); }

  // --- ingress -----------------------------------------------------------------
  async ingressEntry() {
    const st = this.hass.states?.[SENSOR];
    if (st?.attributes?.ingress_entry) return st.attributes.ingress_entry;
    if (!SLUG) throw new Error('add-on slug unknown');
    const info = await this.hass.callWS({ type: 'supervisor/api', endpoint: `/addons/${SLUG}/info`, method: 'get' });
    if (!info?.ingress_entry) throw new Error('no ingress entry');
    return info.ingress_entry;
  }
  // Home Assistant 2026.12+ has dedicated ingress commands, which let any user open an add-on whose panel
  // is not admin-only; older versions only have the generic Supervisor API.
  async newSession() {
    let r;
    try {
      r = await this.hass.callWS({ type: 'supervisor/ingress/session', slug: SLUG || this.hass.states?.[SENSOR]?.attributes?.addon_slug || '' });
    } catch (e) {
      if (e?.code !== 'unknown_command' && e?.code !== 'invalid_format') throw e;
      r = await this.hass.callWS({ type: 'supervisor/api', endpoint: '/ingress/session', method: 'post' });
    }
    this.session = r.session;
    document.cookie = `ingress_session=${r.session};path=/api/hassio_ingress/;SameSite=Strict${location.protocol === 'https:' ? ';Secure' : ''}`;
  }
  keepAlive() {
    clearInterval(this.ka);
    this.ka = setInterval(async () => {
      try { await this.hass.callWS({ type: 'supervisor/ingress/validate_session', session: this.session }); }
      catch (e) {
        try {
          if (e?.code !== 'unknown_command') throw e;
          await this.hass.callWS({ type: 'supervisor/api', endpoint: '/ingress/validate_session', method: 'post', data: { session: this.session } });
        } catch (_) { try { await this.newSession(); } catch (__) {} }
      }
    }, 60000);
  }

  async connect() {
    if (this.connecting || !this.hass) return;
    this.connecting = true;
    try {
      this.entry = (await this.ingressEntry()).replace(/\/$/, '');
      await this.newSession();
      this.keepAlive();
      const r = await fetch(`${this.entry}/api/state`, { credentials: 'same-origin', cache: 'no-store' });
      if (!r.ok) throw new Error('HTTP ' + r.status);
      const st = await r.json();
      this.ice = st.ice || []; this.contacts = st.contacts || []; this.me = st.me;
      const u = new URL(`${this.entry}/ws`, location.href);
      u.protocol = u.protocol === 'https:' ? 'wss:' : 'ws:';
      const ws = new WebSocket(u);
      this.ws = ws;
      ws.onmessage = (e) => { try { this.onMessage(JSON.parse(e.data)); } catch (err) { console.error('[HA Visio]', err); } };
      ws.onopen = () => { this.retry = 0; this.status = 'ready'; this.emit(); };
      ws.onclose = () => {
        if (this.ws !== ws) return;
        this.ws = null;
        if (this.call) this.finish('disconnected');
        this.status = 'connecting'; this.emit();
        setTimeout(() => this.connect(), Math.min(1000 * 2 ** this.retry++, 30000));
      };
    } catch (e) {
      console.warn('[HA Visio] cannot connect:', e?.message || e?.code || e);
      this.status = 'error'; this.emit();
      setTimeout(() => this.connect(), Math.min(2000 * 2 ** this.retry++, 60000));
    } finally {
      this.connecting = false;
    }
  }
  send(o) { if (this.ws && this.ws.readyState === 1) this.ws.send(JSON.stringify(o)); }

  // --- media -------------------------------------------------------------------
  async getMedia(video = true) {
    if (this.local) return this.local;
    const note = await this.media.open(video);
    this.local = this.media.stream;
    if (note) this.say(note);
    this.emit();
    return this.local;
  }
  addRemote(track) {
    if (!this.remote) this.remote = new MediaStream();
    if (!this.remote.getTracks().includes(track)) this.remote.addTrack(track);
    this.media.play(this.remote);
    track.onmute = track.onunmute = track.onended = () => this.emit();
    this.emit();
  }
  async camera() {
    if (!this.local) return;
    try { await this.media.setCamera(!this.media.video, this.pcs()); } catch (_) { this.say('noCam'); }
    this.emit(); this.tellCamera();
  }
  async flip() { try { await this.media.flip(this.pcs()); } catch (e) { console.warn('[HA Visio] flip', e); } this.emit(); }
  async speaker() {
    if (!this.media.canEarpiece) await this.media.devices();
    if (!this.media.canEarpiece) { this.say('noEarpiece'); return; }
    this.media.setSpeaker(!this.media.speaker); await this.media.applySink(); this.emit();
  }
  stopMedia() { this.media.close(); this.local = null; this.remote = null; this.remoteCam = null; }
  toggle(kind) {
    const tr = kind === 'mic' ? this.local?.getAudioTracks()[0] : this.local?.getVideoTracks()[0];
    if (tr) { tr.enabled = !tr.enabled; this.emit(); }
  }
  has(kind) { return !!(kind === 'mic' ? this.local?.getAudioTracks()[0] : this.local?.getVideoTracks()[0]); }
  muted(kind) {
    const tr = kind === 'mic' ? this.local?.getAudioTracks()[0] : this.local?.getVideoTracks()[0];
    return !tr || !tr.enabled;
  }
  makePc(offerer) {
    const pc = new RTCPeerConnection({ iceServers: this.ice });
    this.pc = pc;
    this.media.attach(pc, offerer);
    pc.onicecandidate = (e) => { if (e.candidate && this.call) this.send({ type: 'signal', call: this.call.id, data: { ice: e.candidate } }); };
    pc.ontrack = (e) => this.addRemote(e.track);
    pc.onconnectionstatechange = () => {
      if (this.pc !== pc) return;
      this.unstable = pc.connectionState === 'disconnected';
      if (pc.connectionState === 'failed') this.hangup(); else this.emit();
    };
  }
  tellCamera() { if (this.call?.id) this.send({ type: 'signal', call: this.call.id, data: { media: { video: !!this.media.video } } }); }
  remoteVideo() { return this.remoteCam !== false && remoteHasVideo(this.remote); }
  async onSignal(d) {
    if (d.media) { this.remoteCam = d.media.video !== false; this.emit(); return; }
    const pc = this.pc;
    if (!pc) return;
    if (d.sdp) {
      await pc.setRemoteDescription(d.sdp);
      for (const c of this.pendingIce) await pc.addIceCandidate(c).catch(() => {});
      this.pendingIce = [];
      if (d.sdp.type === 'offer') {
        this.media.beforeAnswer(pc);
        await pc.setLocalDescription(await pc.createAnswer());
        const sdp = await settled(pc, d.sdp.sdp);
        if (this.call && this.pc === pc) this.send({ type: 'signal', call: this.call.id, data: { sdp } });
      }
    } else if (d.ice) {
      if (pc.remoteDescription) await pc.addIceCandidate(d.ice).catch(() => {});
      else this.pendingIce.push(d.ice);
    }
  }

  // --- ringtone ----------------------------------------------------------------
  ring(kind) {
    this.unring();
    try {
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      this.ringCtx = ctx;
      ctx.resume?.().catch(() => {});
      const beep = () => {
        const notes = kind === 'out' ? [[425, 0, 1.0]] : [[880, 0, .22], [660, .27, .22], [880, .54, .22], [660, .81, .22]];
        for (const [f, at, d] of notes) {
          const o = ctx.createOscillator(), g = ctx.createGain(), v = kind === 'out' ? .12 : .5, s = ctx.currentTime + at;
          o.frequency.value = f;
          g.gain.setValueAtTime(0, s); g.gain.linearRampToValueAtTime(v, s + .02);
          g.gain.setValueAtTime(v, s + d - .03); g.gain.linearRampToValueAtTime(0, s + d);
          o.connect(g).connect(ctx.destination); o.start(s); o.stop(s + d + .05);
        }
      };
      beep(); this.ringTimer = setInterval(beep, kind === 'out' ? 4000 : 2400);
    } catch (e) {}
    if (kind === 'in' && navigator.vibrate) navigator.vibrate([500, 300, 500]);
  }
  unring() {
    clearInterval(this.ringTimer); this.ringTimer = null;
    if (this.ringCtx) { this.ringCtx.close().catch(() => {}); this.ringCtx = null; }
    if (navigator.vibrate) navigator.vibrate(0);
  }

  // --- actions -----------------------------------------------------------------
  async place(contact, endpoint, label, video = true) {
    if (this.call || this.status !== 'ready') return;
    this.ended = null; this.mini = false;
    this.call = { id: null, dir: 'out', name: label, sub: contact.name, state: 'calling', video };
    this.emit();
    this.ring('out');
    await this.getMedia(video);
    if (!this.call) return;
    this.send({ type: 'call', contact: contact.id, endpoint, video });
  }
  async answer(video) {
    const c = this.call;
    if (!c || c.state !== 'incoming') return;
    this.unring();
    c.state = 'connecting'; this.emit();
    await this.getMedia(video === undefined ? c.video !== false : video);
    if (this.call !== c) return;
    this.makePc(false);
    this.send({ type: 'accept', call: c.id });
    this.active();
  }
  decline() { if (this.call) this.send({ type: 'decline', call: this.call.id }); this.finish('declined'); }
  hangup() {
    if (!this.call) return;
    if (this.call.id) this.send({ type: 'hangup', call: this.call.id }); else this.orphan = true;
    this.finish(this.call.state === 'active' ? 'hangup' : 'cancelled');
  }
  active() {
    this.unring();
    this.call.state = 'active'; this.call.t0 = Date.now();
    this.audio.known.clear(); AudioRoute.kick(); setTimeout(() => this.audioFollow(), 300);
    setTimeout(() => this.tellCamera(), 1500);
    this.media.report().then((data) => this.send({ type: 'diag', data })).catch(() => {});
    this.emit();
  }
  finish(reason) {
    const c = this.call;
    this.unring();
    if (this.pc) { this.pc.close(); this.pc = null; }
    if (this.phone) { this.phone.close(); this.phone = null; }
    this.pendingIce = []; this.unstable = false;
    this.stopMedia();
    this.call = null; this.mini = false;
    Object.assign(this.audio, { inputs: [], outputs: [], open: false, output: '' });
    try { if (navigator.audioSession) { navigator.audioSession.type = 'playback'; navigator.audioSession.type = 'auto'; } } catch (_) {}
    this.ended = { reason, dir: c?.dir, at: Date.now(), name: c?.name, duration: c?.t0 ? Math.floor((Date.now() - c.t0) / 1000) : 0 };
    this.emit();
    setTimeout(() => { if (this.ended && Date.now() - this.ended.at >= 2900) { this.ended = null; this.emit(); } }, 3000);
  }

  async onMessage(m) {
    const mine = this.call && this.call.id === m.call;
    switch (m.type) {
      case 'welcome': case 'directory':
        if (m.type === 'welcome' && Array.isArray(m.endpoints)) this.me = { ...(this.me || {}), endpoints: m.endpoints };
        this.contacts = m.contacts || []; this.emit(); break;
      case 'calling':
        if (this.orphan) { this.orphan = false; this.send({ type: 'hangup', call: m.call }); break; }
        if (this.call && this.call.dir === 'out' && !this.call.id) this.call.id = m.call;
        break;
      case 'ringing': if (mine) { this.call.ringing = true; this.emit(); } break;
      case 'error':
        this.orphan = false;
        if (this.call && this.call.dir === 'out' && !this.call.id) { this.unring(); this.stopMedia(); this.call = null; }
        this.say(ERR[m.code] || 'errUnavailable');
        break;
      case 'incoming':
        if (this.call) break;
        this.ended = null; this.mini = false;
        this.call = { id: m.call, dir: 'in', name: m.from || '?', sub: m.contact || '', state: 'incoming', video: m.video !== false };
        this.ring('in'); this.emit();
        break;
      case 'accepted':
        if (!mine) break;
        if (m.phone) {
          // Answered on a phone: it sends the offers, one per direction.
          this.active();
          const call = this.call;
          this.phone = new PhoneSessions(this.ice, this.local,
            (data) => { if (this.call === call) this.send({ type: 'signal', call: call.id, data }); },
            (track) => this.addRemote(track),
            () => { if (this.call === call) this.hangup(); });
          break;
        }
        this.active(); this.makePc(true);
        await this.pc.setLocalDescription(await this.pc.createOffer());
        this.send({ type: 'signal', call: this.call.id, data: { sdp: this.pc.localDescription } });
        break;
      case 'signal':
        if (!mine) break;
        if (m.data && m.data.session !== undefined) { if (this.phone) await this.phone.signal(m.data); }
        else await this.onSignal(m.data || {});
        break;
      case 'taken': if (mine) this.finish('taken'); break;
      case 'ended': if (mine) this.finish(m.reason); break;
    }
  }
}

const client = new VisioClient();
window.haVisio = client;   // for automations / debugging: haVisio.call, haVisio.contacts

// ---------------------------------------------------------------- overlay (banner + call window)
const OVERLAY_CSS = `
  :host { all: initial; font-family: var(--ha-font-family-body, Roboto, system-ui, -apple-system, "Segoe UI", sans-serif); }
  * { box-sizing: border-box; }
  button { font: inherit; cursor: pointer; border: 0; padding: 0; background: none; color: inherit; -webkit-tap-highlight-color: transparent; }
  svg { width: 24px; height: 24px; fill: currentColor; display: block; }

  .banner { position: fixed; z-index: 2147483000; left: 50%; top: calc(12px + env(safe-area-inset-top));
    transform: translateX(-50%); width: min(440px, calc(100vw - 20px)); display: flex; align-items: center; gap: 14px;
    padding: 12px 12px 12px 14px; border-radius: 26px; color: #fff;
    background: rgba(28, 28, 30, .86); backdrop-filter: blur(24px) saturate(160%); -webkit-backdrop-filter: blur(24px) saturate(160%);
    box-shadow: 0 12px 40px rgba(0,0,0,.35), 0 0 0 .5px rgba(255,255,255,.08) inset; animation: drop .38s cubic-bezier(.2,.9,.3,1.2); }
  @keyframes drop { from { transform: translate(-50%, -140%); opacity: 0; } to { transform: translate(-50%, 0); opacity: 1; } }
  .avatar { flex: none; width: 46px; height: 46px; border-radius: 50%; display: grid; place-items: center; font-size: 20px; font-weight: 600;
    background: linear-gradient(135deg, #64d2ff, #0a84ff); color: #fff; position: relative; }
  .avatar.ring::after { content: ""; position: absolute; inset: -4px; border-radius: 50%; border: 2px solid rgba(48,209,88,.8); animation: halo 1.6s ease-out infinite; }
  @keyframes halo { from { transform: scale(.92); opacity: 1; } to { transform: scale(1.35); opacity: 0; } }
  .who { flex: 1; min-width: 0; }
  .who b { display: block; font-size: 17px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .who span { display: block; font-size: 13px; color: rgba(235,235,245,.62); margin-top: 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .round { width: 46px; height: 46px; border-radius: 50%; display: grid; place-items: center; flex: none; transition: transform .12s, filter .12s; }
  .round:active { transform: scale(.9); } .round:hover { filter: brightness(1.08); }
  .red { background: #ff3b30; } .green { background: #30d158; } .grey { background: rgba(255,255,255,.16); } .white { background: #fff; color: #111; }
  .round svg { width: 24px; height: 24px; }
  .placeholder .pname { display: block; margin-top: 14px; font-size: 22px; color: #fff; text-align: center; }
  .amenu { position: absolute; left: 50%; transform: translateX(-50%); bottom: calc(84px + env(safe-area-inset-bottom)); min-width: min(300px, 88%); max-width: 92%; background: rgba(28,28,30,.96); border-radius: 16px; padding: 6px; z-index: 3; box-shadow: 0 10px 30px rgba(0,0,0,.5); color: #fff; }
  .amenu h4 { margin: 8px 12px 4px; font-size: 12px; font-weight: 600; color: #aaa; text-transform: uppercase; letter-spacing: .04em; }
  .amenu button { display: flex; width: 100%; align-items: center; gap: 10px; border: 0; background: none; color: #fff; font: inherit; font-size: 16px; padding: 11px 12px; border-radius: 10px; text-align: left; cursor: pointer; }
  .amenu button:hover { background: rgba(255,255,255,.1); }
  .amenu .ck { width: 18px; color: #34c759; font-weight: 700; }
  .amenu p { margin: 6px 12px 8px; font-size: 12px; color: #aaa; line-height: 1.35; }
  .acts { display: flex; gap: 12px; }
  .banner.small { width: min(360px, calc(100vw - 20px)); }
  .banner.note { gap: 10px; padding: 12px 18px; justify-content: center; font-size: 14px; }

  .backdrop { position: fixed; inset: 0; z-index: 2147482990; background: rgba(0,0,0,.45); animation: fade .25s; }
  @keyframes fade { from { opacity: 0; } }
  .win { position: fixed; z-index: 2147483001; background: #000; overflow: hidden; color: #fff; box-shadow: 0 20px 60px rgba(0,0,0,.5); }
  .win.big { left: 50%; top: 50%; transform: translate(-50%, -50%); width: min(1000px, 96vw); height: min(640px, 88vh); border-radius: 24px; animation: pop .3s cubic-bezier(.2,.9,.3,1.1); }
  @keyframes pop { from { transform: translate(-50%, -46%) scale(.96); opacity: 0; } }
  .win.mini { right: 16px; bottom: calc(16px + env(safe-area-inset-bottom)); width: min(300px, 46vw); aspect-ratio: 16 / 10; border-radius: 18px; touch-action: none; cursor: grab; }
  .remote { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; background: #111; }
  .placeholder { position: absolute; inset: 0; display: grid; place-items: center; align-content: center; background: radial-gradient(circle at 50% 40%, #2c2c2e, #000); }
  .placeholder .avatar { width: 96px; height: 96px; font-size: 40px; }
  .win.mini .placeholder .avatar { width: 52px; height: 52px; font-size: 22px; }
  .local { position: absolute; right: 14px; top: 14px; width: 22%; max-width: 200px; aspect-ratio: 3 / 4; object-fit: cover; border-radius: 14px;
    transform: scaleX(-1); background: #222; box-shadow: 0 4px 16px rgba(0,0,0,.4); }
  .win.mini .local { display: none; }
  .top { position: absolute; left: 0; right: 0; top: 0; padding: 16px 18px 30px; background: linear-gradient(rgba(0,0,0,.55), transparent); pointer-events: none; }
  .top b { font-size: 18px; font-weight: 600; } .top span { display: block; font-size: 13px; color: rgba(255,255,255,.75); margin-top: 2px; font-variant-numeric: tabular-nums; }
  .bar { position: absolute; left: 0; right: 0; bottom: 0; display: flex; justify-content: center; gap: 18px; padding: 34px 0 20px; background: linear-gradient(transparent, rgba(0,0,0,.6)); }
  .bar .round { width: 56px; height: 56px; }
  @media (max-width: 600px) { .bar { gap: 12px; padding: 30px 8px calc(18px + env(safe-area-inset-bottom)); } .bar .round { width: 52px; height: 52px; } }
  .win.mini .top, .win.mini .bar { display: none; }
  .mini-ctl { position: absolute; inset: auto 8px 8px 8px; display: none; justify-content: space-between; }
  .win.mini .mini-ctl { display: flex; }
  .mini-ctl .round { width: 38px; height: 38px; } .mini-ctl svg { width: 20px; height: 20px; }
  .warn { position: absolute; left: 50%; top: 70px; transform: translateX(-50%); background: rgba(0,0,0,.6); padding: 6px 12px; border-radius: 10px; font-size: 13px; color: #ffd60a; }
  @media (max-width: 600px) { .win.big { width: 100vw; height: 100dvh; border-radius: 0; } .local { width: 30%; } }
`;

class VisioOverlay extends HTMLElement {
  constructor() {
    super();
    this.root = this.attachShadow({ mode: 'open' });
    this.root.innerHTML = `<style>${OVERLAY_CSS}</style><div id="o"></div>`;
    this.o = this.root.getElementById('o');
    this.pos = null;
    client.addEventListener('change', () => this.render());
    setInterval(() => this.tick(), 1000);
  }
  tick() {
    const el = this.root.getElementById('clock');
    if (el && client.call?.t0) el.textContent = fmt(Math.floor((Date.now() - client.call.t0) / 1000));
  }
  render() {
    const c = client.call;
    const key = c ? `${c.id}|${c.state}|${client.mini}|${!!client.remote}|${!!client.local}|${client.local?.getVideoTracks().length}|${client.muted('mic')}|${client.muted('cam')}|${client.unstable}|${c.ringing}|${client.audio.open}|${client.audio.inputs.length}|${client.audio.outputs.length}|${AudioRoute.current(client.local)}|${client.media.sink()}|${client.media.video}|${client.media.speaker}|${client.media.facing}|${client.remoteVideo()}|${c.video}` :
      `none|${client.ended?.at}|${client.notice?.at}`;
    if (key === this.key) return;
    this.key = key;
    let html = '';
    if (c && (c.state === 'incoming' || c.state === 'connecting')) {
      html = `<div class="banner" role="alertdialog">
        <div class="avatar ring">${esc(initial(c.name))}</div>
        <div class="who"><b>${esc(c.name)}</b><span>${esc(t(c.video ? 'incomingVideo' : 'incomingAudio'))}${c.sub ? ' · ' + esc(c.sub) : ''}</span></div>
        <div class="acts">
          <button class="round red" id="decline" title="${esc(t('decline'))}" aria-label="${esc(t('decline'))}">${svg(P.hangup)}</button>
          ${c.video ? `<button class="round grey" id="answerAudio" title="${esc(t('answerAudio'))}" aria-label="${esc(t('answerAudio'))}">${svg(P.phone)}</button>` : ''}
          <button class="round green" id="answer" title="${esc(t('answer'))}" aria-label="${esc(t('answer'))}">${svg(c.video ? P.video : P.phone)}</button>
        </div></div>`;
    } else if (c && c.state === 'calling') {
      html = `<div class="banner">
        <div class="avatar">${esc(initial(c.name))}</div>
        <div class="who"><b>${esc(t('calling', c.name))}</b><span>${esc(c.ringing ? t('ringing') : c.sub)}</span></div>
        <div class="acts"><button class="round red" id="hangup" title="${esc(t('cancel'))}" aria-label="${esc(t('cancel'))}">${svg(P.hangup)}</button></div></div>`;
    } else if (c && c.state === 'active') {
      const hasLocalVideo = client.local?.getVideoTracks().length > 0;
      const mic = client.muted('mic');
      const hasMic = client.has('mic');
      const showRemote = client.remoteVideo();
      const m = client.media;
      const headset = m.routable && (client.audio.inputs.length > 1 || client.audio.outputs.length > 1);
      html = `${client.mini ? '' : '<div class="backdrop" id="backdrop"></div>'}
        <div class="win ${client.mini ? 'mini' : 'big'}" id="win" style="${client.mini && this.pos ? `right:auto;bottom:auto;left:${this.pos.x}px;top:${this.pos.y}px` : ''}">
          <div class="placeholder"><div class="avatar">${esc(initial(c.name))}</div>${client.mini ? '' : `<b class="pname">${esc(c.name)}</b>`}</div>
          <video class="remote" id="remote" autoplay playsinline muted ${client.remote && showRemote ? '' : 'style="opacity:0"'}></video>
          ${hasLocalVideo ? `<video class="local" id="local" autoplay playsinline muted style="transform:${m.facing === 'user' ? 'scaleX(-1)' : 'none'}"></video>` : ''}
          <div class="top"><b>${esc(c.name)}</b><span>${esc(c.sub)} · <span id="clock" style="display:inline">${fmt(Math.floor((Date.now() - c.t0) / 1000))}</span></span></div>
          ${client.unstable ? `<div class="warn">${esc(t('unstable'))}</div>` : ''}
          <div class="bar">
            ${m.handset && m.routable && m.canEarpiece ? `<button class="round ${m.loud && !m.override ? 'white' : 'grey'}" id="spk" title="${esc(t('speaker'))}">${svg(P.speaker)}</button>` : ''}
            <button class="round ${hasLocalVideo ? 'white' : 'grey'}" id="cam" title="${esc(t('cam'))}">${svg(hasLocalVideo ? P.video : P.videoOff)}</button>
            ${hasLocalVideo && m.cameras > 1 ? `<button class="round grey" id="flip" title="${esc(t('flip'))}">${svg(P.flip)}</button>` : ''}
            <button class="round ${hasMic && mic ? 'white' : 'grey'}" id="mic" title="${esc(t('mic'))}" ${hasMic ? '' : 'disabled style="opacity:.35"'}>${svg(mic ? P.micOff : P.mic)}</button>
            ${headset ? `<button class="round ${client.audio.open ? 'white' : 'grey'}" id="audio" title="${esc(t('audio'))}">${svg(P.headset)}</button>` : ''}
            <button class="round grey" id="shrink" title="${esc(t('shrink'))}">${svg(P.shrink)}</button>
            <button class="round red" id="hangup" title="${esc(t('hangup'))}">${svg(P.hangup)}</button>
          </div>
          ${client.audio.open && !client.mini ? this.audioMenu(client) : ''}
          <div class="mini-ctl">
            <button class="round grey" id="expand" title="${esc(t('expand'))}">${svg(P.expand)}</button>
            <button class="round red" id="hangup2" title="${esc(t('hangup'))}">${svg(P.hangup)}</button>
          </div>
        </div>`;
    } else if (client.ended) {
      const e = client.ended;
      html = `<div class="banner small note"><b>${esc(t(REASON[e.reason] || 'endHangup'))}</b>${e.duration ? `<span style="color:rgba(235,235,245,.6)">· ${fmt(e.duration)}</span>` : ''}</div>`;
    }
    if (client.notice && !(c && c.state === 'active')) {
      html += `<div class="banner small note" style="top:calc(84px + env(safe-area-inset-top))">${esc(client.notice.text)}</div>`;
    } else if (client.notice) {
      html += `<div class="banner small note" style="z-index:2147483002">${esc(client.notice.text)}</div>`;
    }
    this.o.innerHTML = html;
    const $ = (id) => this.root.getElementById(id);
    $('answer')?.addEventListener('click', () => client.answer());
    $('decline')?.addEventListener('click', () => client.decline());
    $('hangup')?.addEventListener('click', () => client.hangup());
    $('hangup2')?.addEventListener('click', (e) => { e.stopPropagation(); client.hangup(); });
    $('mic')?.addEventListener('click', () => client.toggle('mic'));
    $('cam')?.addEventListener('click', () => client.camera());
    $('flip')?.addEventListener('click', () => client.flip());
    $('spk')?.addEventListener('click', () => client.speaker());
    $('answerAudio')?.addEventListener('click', () => client.answer(false));
    $('shrink')?.addEventListener('click', () => { client.mini = true; client.audio.open = false; client.emit(); });
    $('audio')?.addEventListener('click', () => { client.audio.open = !client.audio.open; client.emit(); });
    this.root.querySelectorAll('[data-in]').forEach((b) => b.addEventListener('click', () => client.setInput(b.dataset.in)));
    this.root.querySelectorAll('[data-out]').forEach((b) => b.addEventListener('click', () => client.setOutput(b.dataset.out)));
    $('backdrop')?.addEventListener('click', () => { client.mini = true; client.emit(); });
    $('expand')?.addEventListener('click', (e) => { e.stopPropagation(); client.mini = false; client.emit(); });
    const remote = $('remote'), local = $('local');
    if (remote && client.remote) {
      remote.srcObject = client.remote;

      remote.play().catch(() => {});
    }
    if (local && client.local) local.srcObject = client.local;
    if (client.mini) this.draggable($('win'));
  }
  audioMenu(client) {
    const { inputs, outputs, output } = client.audio;
    const cur = AudioRoute.current(client.local);
    const row = (attr, id, label, on) => `<button ${attr}="${esc(id)}"><span class="ck">${on ? '✓' : ''}</span>${esc(label)}</button>`;
    return `<div class="amenu">
      ${inputs.length > 1 ? `<h4>${esc(t('audioIn'))}</h4>` + inputs.map((d, i) => row('data-in', d.deviceId, AudioRoute.name(d, i, t('audioIn')), d.deviceId === cur)).join('') : ''}
      ${outputs.length > 1 ? `<h4>${esc(t('audioOut'))}</h4>` + outputs.map((d, i) => row('data-out', d.deviceId, AudioRoute.name(d, i, t('audioOut'), t('loudspeaker'), t('earpiece')), d.deviceId === client.media.sink())).join('') : ''}
      ${AudioRoute.IOS ? `<p>${esc(t(outputs.length > 1 ? 'audioHint' : 'noOutput'))}</p>` : ''}
    </div>`;
  }
  draggable(win) {
    if (!win) return;
    let start = null, moved = false;
    win.addEventListener('pointerdown', (e) => {
      if (e.target.closest('button')) return;
      const r = win.getBoundingClientRect();
      start = { x: e.clientX - r.left, y: e.clientY - r.top }; moved = false;
      win.setPointerCapture(e.pointerId); win.style.cursor = 'grabbing';
    });
    win.addEventListener('pointermove', (e) => {
      if (!start) return;
      moved = true;
      const x = Math.max(4, Math.min(innerWidth - win.offsetWidth - 4, e.clientX - start.x));
      const y = Math.max(4, Math.min(innerHeight - win.offsetHeight - 4, e.clientY - start.y));
      this.pos = { x, y };
      Object.assign(win.style, { left: x + 'px', top: y + 'px', right: 'auto', bottom: 'auto' });
    });
    win.addEventListener('pointerup', () => {
      win.style.cursor = '';
      if (start && !moved) { client.mini = false; client.emit(); }   // a tap expands it
      start = null;
    });
  }
}
const fmt = (s) => `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;
customElements.define('ha-visio-overlay', VisioOverlay);

// ---------------------------------------------------------------- card
const CARD_CSS = `
  ha-card { padding: 16px; }
  .head { display: flex; align-items: center; gap: 10px; margin-bottom: 14px; }
  .head ha-icon { color: var(--primary-color); }
  .head .title { font-size: 18px; font-weight: 500; color: var(--primary-text-color); flex: 1; }
  .state { font-size: 12px; color: var(--secondary-text-color); }
  .contact + .contact { margin-top: 16px; padding-top: 14px; border-top: 1px solid var(--divider-color, rgba(127,127,127,.2)); }
  .name { display: flex; align-items: center; gap: 8px; margin-bottom: 10px; color: var(--primary-text-color); font-weight: 500; font-size: 15px; }
  .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--disabled-text-color, #999); }
  .dot.on { background: #30d158; box-shadow: 0 0 0 3px rgba(48,209,88,.18); }
  .name small { font-weight: 400; color: var(--secondary-text-color); font-size: 12px; }
  .targets { display: flex; flex-wrap: wrap; gap: 8px; }
  button { font: inherit; border: 0; cursor: pointer; display: inline-flex; align-items: center; gap: 8px; height: 44px; padding: 0 16px 0 12px;
    border-radius: 22px; font-size: 14px; font-weight: 500; color: var(--primary-text-color);
    background: var(--secondary-background-color, rgba(127,127,127,.12)); transition: transform .1s, filter .1s; -webkit-tap-highlight-color: transparent; }
  button:hover { filter: brightness(1.06); } button:active { transform: scale(.96); }
  button.all { background: #30d158; color: #fff; }
  .pill { display: inline-flex; align-items: center; gap: 8px; height: 48px; padding: 0 4px 0 14px; border-radius: 24px;
    background: var(--secondary-background-color, rgba(127,127,127,.15)); color: var(--primary-text-color); }
  .pill.all { background: rgba(48,209,88,.18); }
  .pill ha-icon { --mdc-icon-size: 20px; }
  .pill button.kind { width: 40px; height: 40px; padding: 0; border-radius: 50%; justify-content: center; background: #30d158; color: #fff; }
  .pill button.kind.audio { background: #0a84ff; }
  button[disabled] { opacity: .4; cursor: default; transform: none; }
  button ha-icon { --mdc-icon-size: 20px; }
  .msg { color: var(--secondary-text-color); font-size: 14px; line-height: 1.4; }
`;

class HaVisioCard extends HTMLElement {
  constructor() { super(); this.onChange = () => this.render(); }
  setConfig(config) { this.config = { ...(config || {}) }; this.render(); }
  set hass(h) { client.setHass(h); ensureOverlay(); if (!this.rendered) this.render(); }
  connectedCallback() { client.addEventListener('change', this.onChange); this.render(); }
  disconnectedCallback() { client.removeEventListener('change', this.onChange); }
  getCardSize() { return 1 + Math.max(1, client.contacts.length) * 2; }
  getGridOptions() { return { columns: 12, min_columns: 6, rows: 'auto' }; }
  static getStubConfig() { return {}; }

  render() {
    if (!this.config) return;
    if (!this.shadowRoot) this.attachShadow({ mode: 'open' });
    this.rendered = true;
    const cfg = this.config;
    let contacts = client.contacts;
    if (Array.isArray(cfg.contacts) && cfg.contacts.length) {
      const want = cfg.contacts.map((s) => String(s).toLowerCase());
      contacts = contacts.filter((c) => want.includes(c.name.toLowerCase()));
    }
    const busy = !!client.call;
    let body;
    if (client.status === 'error') body = `<div class="msg">${esc(t('notRunning'))}</div>`;
    else if (client.status !== 'ready' && !contacts.length) body = `<div class="msg">${esc(t('connecting'))}</div>`;
    else if (!contacts.length) body = `<div class="msg">${esc(t('noContacts'))}</div>`;
    else body = contacts.map((c) => {
      // on this same Home Assistant, a device never lists itself
      const mine = new Set(c.local ? (client.me?.endpoints || []) : []);
      let eps = (c.endpoints || []).filter((e) => !mine.has(e.id));
      if (Array.isArray(cfg.endpoints) && cfg.endpoints.length) {
        const want = cfg.endpoints.map((s) => String(s).toLowerCase());
        eps = eps.filter((e) => want.includes(e.name.toLowerCase()));
      }
      const off = !c.online || busy || client.status !== 'ready';
      // Each target: its name, then a voice call and (except SIP phones) a video call, as in a phone app.
      const pill = (cls, icon, label, ep, audioOnly) => `<span class="pill ${cls}"><ha-icon icon="${esc(icon)}"></ha-icon>${esc(label)}
        <button class="kind audio" data-c="${esc(c.id)}" data-e="${esc(ep)}" data-l="${esc(label)}" data-v="0" title="${esc(t('callAudio'))}" ${off ? 'disabled' : ''}><ha-icon icon="mdi:phone"></ha-icon></button>
        ${audioOnly ? '' : `<button class="kind" data-c="${esc(c.id)}" data-e="${esc(ep)}" data-l="${esc(label)}" data-v="1" title="${esc(t('callVideo'))}" ${off ? 'disabled' : ''}><ha-icon icon="mdi:video"></ha-icon></button>`}</span>`;
      const all = cfg.show_everyone !== false && eps.filter((e) => e.ring_all).length > 1
        ? pill('all', 'mdi:account-group', t('everyone'), '*', false) : '';
      const btns = eps.map((e) => pill('', e.icon || (e.kind === 'person' ? 'mdi:account' : e.kind === 'phone' ? 'mdi:phone-voip' : 'mdi:tablet'),
        e.name, e.id, e.kind === 'phone')).join('');
      return `<div class="contact"><div class="name"><span class="dot ${c.online ? 'on' : ''}"></span>${esc(c.name)}
        ${c.local ? `<small>${esc(t('here'))}</small>` : c.online ? '' : `<small>${esc(t('offline'))}</small>`}</div><div class="targets">${all}${btns}</div></div>`;
    }).join('');
    const title = cfg.title === undefined ? t('visio') : cfg.title;
    this.shadowRoot.innerHTML = `<style>${CARD_CSS}</style><ha-card>
      ${title ? `<div class="head"><ha-icon icon="${esc(cfg.icon || 'mdi:video')}"></ha-icon><div class="title">${esc(title)}</div></div>` : ''}
      ${body}</ha-card>`;
    this.shadowRoot.querySelectorAll('button[data-c]').forEach((b) => b.addEventListener('click', () => {
      const contact = client.contacts.find((c) => c.id === b.dataset.c);
      if (contact) client.place(contact, b.dataset.e, b.dataset.l, b.dataset.v !== '0');
    }));
  }
}
customElements.define('ha-visio-card', HaVisioCard);
window.customCards = window.customCards || [];
window.customCards.push({ type: 'ha-visio-card', name: 'HA Visio', description: 'Video calls with your other Home Assistant instances', preview: false,
  documentationURL: 'https://github.com/FRHOME/ha-visio' });

// ---------------------------------------------------------------- bootstrap on every page
function ensureOverlay() {
  if (!document.body || document.querySelector('ha-visio-overlay')) return;
  document.body.appendChild(document.createElement('ha-visio-overlay'));
}
(function boot() {
  const h = document.querySelector('home-assistant')?.hass;
  if (h) { ensureOverlay(); client.setHass(h); return; }
  setTimeout(boot, 1000);
})();
console.info(`%c HA VISIO %c ${VERSION} `, 'background:#30d158;color:#fff;font-weight:700;border-radius:4px 0 0 4px', 'background:#333;color:#fff;border-radius:0 4px 4px 0');
}
