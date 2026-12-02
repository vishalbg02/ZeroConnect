"use strict";

(() => {
  const panel = document.getElementById("calls-panel");
  const room = window.roomContext;
  if (!panel || !room) return;

  function element(tag, attributes = {}, label = "") {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
    if (label) node.textContent = label;
    return node;
  }

  function button(label, handler, primary = false) {
    const control = element("button", {type: "button", class: primary ? "" : "secondary"}, label);
    control.addEventListener("click", handler);
    return control;
  }

  let call = null;
  let after = 0;
  let viewer = null;
  let pollTimer;
  let polling = false;
  let presence = new Map();
  let peerList = "";

  const title = element("h2", {id: "calls-title", tabindex: "-1"}, "Voice & video");
  const status = element("p", {class: "call-status", role: "status"});
  const error = element("p", {class: "call-status", role: "alert"});
  const chooser = element("div", {class: "call-card"});
  const peer = element("select", {id: "call-peer", class: "call-peer"});
  const startControls = element("div", {class: "call-control-row"});
  const voice = button("Voice call", () => ring("voice"));
  const video = button("Video call", () => ring("video"), true);
  startControls.append(voice, video);
  chooser.append(element("label", {for: "call-peer"}, "Call a participant"), peer, startControls);

  const sessionControls = element("div", {class: "call-control-row"});
  const accept = button("Accept call", acceptCall, true);
  const decline = button("Decline call", () => endCall("Call declined."));
  const end = button("End call", () => endCall("Call ended."));
  const mute = button("Mute microphone", () => toggleTrack("audio"));
  const camera = button("Pause camera", () => toggleTrack("video"));
  const audioPlay = button("Play call audio", playAudio);
  sessionControls.append(accept, decline, mute, camera, audioPlay, end);

  const media = element("div", {class: "call-media"});
  const remoteVideo = element("video", {class: "call-video", autoplay: "", playsinline: "", "aria-label": "Remote camera"});
  const localVideo = element("video", {class: "call-video", autoplay: "", playsinline: "", "aria-label": "Your camera"});
  const remoteAudio = element("audio", {autoplay: "", "aria-label": "Call audio"});
  remoteVideo.muted = true;
  localVideo.muted = true;
  media.append(remoteVideo, localVideo);
  const container = element("section", {class: "card call-card", "aria-labelledby": "calls-title"});
  container.append(title, status, error, chooser, sessionControls, media, remoteAudio);
  panel.append(container);
  peer.addEventListener("change", render);

  function available() {
    return window.isSecureContext && typeof RTCPeerConnection === "function" && !!navigator.mediaDevices?.getUserMedia;
  }

  function report(message = "") {
    error.textContent = message;
    error.hidden = !message;
  }

  function updatePresence(snapshot) {
    presence = new Map((snapshot.members || [])
      .filter((member) => member.id !== snapshot.viewer && member.status === "active" && member.online)
      .map((member) => [member.id, member.name]));
    const nextList = JSON.stringify([...presence]);
    if (nextList === peerList) return;
    const selected = peer.value;
    peerList = nextList;
    peer.replaceChildren(element("option", {value: ""}, presence.size ? "Select a participant" : "No other participants online"));
    for (const [id, name] of presence) peer.append(element("option", {value: id}, name));
    if (presence.has(selected)) peer.value = selected;
    else if (presence.size === 1) peer.value = presence.keys().next().value;
  }

  function render() {
    const phase = call?.phase;
    const safe = available();
    const local = call?.local;
    const audioTrack = local?.getAudioTracks()[0];
    const cameraTrack = local?.getVideoTracks()[0];
    chooser.hidden = !!call;
    peer.disabled = !presence.size;
    voice.disabled = video.disabled = !peer.value || !safe;
    accept.hidden = decline.hidden = phase !== "incoming";
    accept.disabled = !safe;
    end.hidden = !call || phase === "incoming";
    end.disabled = !!call && !call.id;
    mute.hidden = !audioTrack;
    camera.hidden = !cameraTrack;
    audioPlay.hidden = !call?.needsAudioPlay;
    mute.textContent = audioTrack?.enabled ? "Mute microphone" : "Unmute microphone";
    camera.textContent = cameraTrack?.enabled ? "Pause camera" : "Resume camera";
    media.hidden = call?.mode !== "video" || !local;
    localVideo.hidden = !cameraTrack?.enabled;

    let description;
    if (!safe) {
      description = "Calls are unavailable in this browser session. Ask your host for a trusted HTTPS link, then open it in a browser with camera and microphone support.";
    } else if (call) {
      const mode = call.mode === "video" ? "Video" : "Voice";
      const name = call.peerName;
      const statuses = {
        incoming: `${name} is requesting a ${call.mode} call.`,
        outgoing: `Calling ${name}…`,
        connecting: `Connecting to ${name}…`,
        active: `${mode} call with ${name}`,
        stale: "A previous call is still open. End it to start another call.",
      };
      description = statuses[phase];
    } else if (!presence.size) {
      description = "Waiting for someone to call. Ask them to open this room in their browser. Hosts can choose Open voice & video on their dashboard.";
    } else {
      description = "Voice and video stay on your local network.";
    }
    if (status.textContent !== description) status.textContent = description;
  }

  function signal(operation, data) {
    return room.request("/api/call", {data: {operation, ...data}});
  }

  function resetCall() {
    const previous = call;
    call = null;
    if (previous) {
      clearTimeout(previous.setupTimer);
      clearTimeout(previous.disconnectTimer);
      previous.connection?.close();
      for (const track of previous.local?.getTracks() || []) track.stop();
    }
    for (const player of [localVideo, remoteVideo, remoteAudio]) player.srcObject = null;
    render();
  }

  function finishCall(message, notify) {
    const current = call;
    if (!current) return;
    resetCall();
    if (message) report(message);
    if (notify && current.id) void signal("hangup", {id: current.id}).catch(() => {});
  }

  function endCall(message) {
    finishCall(message, true);
  }

  function errorMessage(problem) {
    switch (problem?.name) {
      case "NotAllowedError": return "Allow microphone or camera access in this browser to start a call.";
      case "NotFoundError": return "No microphone or camera was found for this call.";
      case "NotReadableError": return "The microphone or camera is unavailable. Check whether another app is using it.";
      default: return problem?.message || "The call could not connect. Try again on the same Wi-Fi.";
    }
  }

  async function ring(mode) {
    if (call || !presence.has(peer.value)) return;
    report();
    const current = call = {id: null, mode, phase: "outgoing", peerId: peer.value, peerName: presence.get(peer.value), intent: true};
    render();
    try {
      await signal("ring", {peer: current.peerId, mode});
      if (call === current && !current.id) {
        current.setupTimer = setTimeout(() => {
          if (call === current && !current.id) finishCall("Couldn’t confirm the call request. Try again.", false);
        }, 10000);
      }
    } catch (problem) {
      if (call === current) finishCall(errorMessage(problem), false);
    }
  }

  async function acceptCall() {
    const current = call;
    if (!current || current.phase !== "incoming" || !available()) return;
    report();
    current.intent = true;
    setConnecting(current);
    try {
      await capture(current);
      if (call === current) await signal("accept", {id: current.id});
    } catch (problem) {
      if (call === current) finishCall(errorMessage(problem), true);
    }
  }

  function setConnecting(current) {
    clearTimeout(current.setupTimer);
    current.phase = "connecting";
    current.setupTimer = setTimeout(() => {
      if (call === current) finishCall("The call timed out. Check that both devices can reach each other on this Wi-Fi.", true);
    }, 40000);
    render();
  }

  async function capture(current) {
    if (!current.capturePromise) {
      current.capturePromise = navigator.mediaDevices.getUserMedia({
        audio: {echoCancellation: true},
        video: current.mode === "video" ? {width: {ideal: 640}, height: {ideal: 480}} : false,
      }).then((stream) => {
        if (call !== current) {
          for (const track of stream.getTracks()) track.stop();
          return null;
        }
        current.local = stream;
        if (current.mode === "video") localVideo.srcObject = stream;
        render();
        return stream;
      });
    }
    return current.capturePromise;
  }

  function toggleTrack(kind) {
    const track = call?.local?.getTracks().find((item) => item.kind === kind);
    if (!track) return;
    track.enabled = !track.enabled;
    render();
  }

  async function playAudio() {
    const current = call;
    if (!current) return;
    try {
      await remoteAudio.play();
      if (call === current) current.needsAudioPlay = false;
    } catch {
      if (call === current) current.needsAudioPlay = true;
    }
    if (call === current) render();
  }

  function makeConnection(current, stream) {
    if (current.connection) return current.connection;
    const connection = new RTCPeerConnection({iceServers: []});
    current.connection = connection;
    for (const track of stream.getTracks()) connection.addTrack(track, stream);
    connection.addEventListener("track", ({track}) => {
      if (call !== current) return;
      if (track.kind === "audio") {
        remoteAudio.srcObject = new MediaStream([track]);
        void playAudio();
      } else {
        remoteVideo.srcObject = new MediaStream([track]);
      }
    });
    connection.addEventListener("connectionstatechange", () => {
      if (call !== current) return;
      clearTimeout(current.disconnectTimer);
      switch (connection.connectionState) {
        case "connected":
          clearTimeout(current.setupTimer);
          current.phase = "active";
          render();
          break;
        case "disconnected":
          current.disconnectTimer = setTimeout(() => {
            if (call === current) finishCall("The call lost its local network connection.", true);
          }, 12000);
          break;
        case "failed":
          finishCall("The call could not connect directly. Check Wi-Fi client isolation, signal, and firewall settings.", true);
      }
    });
    return connection;
  }

  function gatherCandidates(connection) {
    if (connection.iceGatheringState === "complete") return Promise.resolve();
    return new Promise((resolve) => {
      const timer = setTimeout(done, 9000);
      function done() {
        clearTimeout(timer);
        connection.removeEventListener("icegatheringstatechange", changed);
        resolve();
      }
      function changed() {
        if (connection.iceGatheringState === "complete" || connection.connectionState === "closed") done();
      }
      connection.addEventListener("icegatheringstatechange", changed);
    });
  }

  async function negotiate(current, event) {
    try {
      const stream = await capture(current);
      if (!stream || call !== current) return;
      const connection = makeConnection(current, stream);
      if (event.kind === "offer") await connection.setRemoteDescription({type: "offer", sdp: event.sdp});
      const description = event.kind === "offer" ? await connection.createAnswer() : await connection.createOffer();
      await connection.setLocalDescription(description);
      await gatherCandidates(connection);
      if (call === current) await signal(description.type, {id: current.id, sdp: connection.localDescription.sdp});
    } catch (problem) {
      if (call === current) finishCall(errorMessage(problem), true);
    }
  }

  function onSignal(event) {
    const current = call;
    if (event.kind === "ended") {
      if (current?.id === event.id) finishCall("Call ended.", false);
      return;
    }

    if (event.kind === "outgoing" && current?.intent && !current.id && current.peerId === event.recipient) {
      current.id = event.id;
      clearTimeout(current.setupTimer);
      render();
      return;
    }

    if (!current && ["ringing", "outgoing"].includes(event.kind)) {
      const peerId = event.kind === "ringing" ? event.caller : event.recipient;
      report();
      call = {
        id: event.id, mode: event.mode, phase: event.kind === "ringing" ? "incoming" : "stale",
        peerId, peerName: presence.get(peerId) || "A participant", intent: false,
      };
      render();
      if (event.kind === "ringing") {
        room.openRoomSection("calls");
        title.focus();
      }
      return;
    }

    if (current?.id !== event.id) return;
    if (!current.intent && event.kind === "offer") {
      current.phase = "stale";
      render();
      return;
    }
    if (!current.intent) return;

    if (event.kind === "accepted" || event.kind === "offer") {
      setConnecting(current);
      void negotiate(current, event);
    } else if (event.kind === "answer" && current.connection) {
      void current.connection.setRemoteDescription({type: "answer", sdp: event.sdp}).catch((problem) => {
        if (call === current) finishCall(errorMessage(problem), true);
      });
    }
  }

  async function poll() {
    if (!viewer || polling) return;
    polling = true;
    const requestedViewer = viewer;
    try {
      const result = await room.request(`/api/calls/${after}`);
      if (requestedViewer !== viewer) return;
      const ended = new Set(result.events.filter((event) => event.kind === "ended").map((event) => event.id));
      for (const event of result.events) {
        after = Math.max(after, event.seq);
        if (!ended.has(event.id) || event.kind === "ended") onSignal(event);
      }
    } catch (problem) {
      if (requestedViewer === viewer && problem?.status === 403) finishCall("Your access to this room has ended.", false);
    } finally {
      polling = false;
      if (viewer) pollTimer = setTimeout(poll, call ? 500 : 1000);
    }
  }

  function updateRoom(snapshot) {
    if (!snapshot) {
      clearTimeout(pollTimer);
      viewer = null;
      after = 0;
      resetCall();
      return;
    }
    updatePresence(snapshot);
    if (viewer !== snapshot.viewer) {
      clearTimeout(pollTimer);
      after = 0;
      viewer = snapshot.viewer;
      resetCall();
      void poll();
    }
    render();
  }

  window.addEventListener("zc:room-state", (event) => updateRoom(event.detail));
  window.addEventListener("pagehide", () => {
    clearTimeout(pollTimer);
    viewer = null;
    finishCall("", true);
  });
  error.hidden = true;
  updateRoom(room.getState());
})();
