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
  let preview = null;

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
  const present = button("Share screen", togglePresentation, true);
  const presentationHelp = element("p", {class: "call-status"}, "Screen sharing is unavailable in this browser. Use a desktop browser to present.");
  const audioPlay = button("Play call audio", playAudio);
  sessionControls.append(accept, decline, mute, camera, present, audioPlay, end);

  const media = element("div", {class: "call-media"});
  const remoteVideo = element("video", {class: "call-video", autoplay: "", playsinline: "", "aria-label": "Remote camera"});
  const localVideo = element("video", {class: "call-video", autoplay: "", playsinline: "", "aria-label": "Your camera"});
  const remoteAudio = element("audio", {autoplay: "", "aria-label": "Call audio"});
  remoteVideo.muted = true;
  localVideo.muted = true;
  const remoteFrame = element("div", {class: "zc-call-feed"});
  const localFrame = element("div", {class: "zc-call-feed"});
  const remoteCaption = element("p", {class: "zc-call-feed-label"}, "Participant");
  const localCaption = element("p", {class: "zc-call-feed-label"}, "You");
  remoteFrame.append(remoteVideo, remoteCaption);
  localFrame.append(localVideo, localCaption);
  media.append(remoteFrame, localFrame);
  const setup = element("details", {class: "zc-call-setup"});
  const setupMessage = element("p", {class: "call-status", role: "status"},
    "Check your devices before calling. This preview stays on this device.");
  const setupVideo = element("video", {class: "call-video", autoplay: "", playsinline: "", "aria-label": "Camera preview"});
  setupVideo.muted = true;
  const micLabel = element("label", {for: "call-mic-meter"}, "Microphone level");
  const micMeter = element("meter", {id: "call-mic-meter", min: "0", max: "100", value: "0"});
  const setupControls = element("div", {class: "call-control-row"});
  const testMic = button("Check microphone", () => startPreview(false));
  const testVideo = button("Check camera & microphone", () => startPreview(true));
  const stopTest = button("Stop preview", () => stopPreview());
  setupControls.append(testMic, testVideo, stopTest);
  setup.append(element("summary", {}, "Camera & microphone setup"), setupMessage, setupControls, micLabel, micMeter, setupVideo);
  setup.addEventListener("toggle", () => {
    if (!setup.open) stopPreview();
  });
  new MutationObserver(() => {
    if (panel.hidden) stopPreview();
  }).observe(panel, {attributes: true, attributeFilter: ["hidden"]});
  const container = element("section", {class: "card call-card", "aria-labelledby": "calls-title"});
  container.append(title, status, error, chooser, sessionControls, presentationHelp, media, remoteAudio, setup);
  panel.append(container);
  peer.addEventListener("change", render);

  function available() {
    return window.isSecureContext && typeof RTCPeerConnection === "function" && !!navigator.mediaDevices?.getUserMedia;
  }

  function report(message = "") {
    error.textContent = message;
    error.hidden = !message;
  }

  function stopPreview(message = "Check your devices before calling. This preview stays on this device.") {
    const previous = preview;
    preview = null;
    if (previous) {
      cancelAnimationFrame(previous.frame);
      for (const track of previous.stream?.getTracks() || []) track.stop();
      if (previous.context) void previous.context.close().catch(() => {});
    }
    setupVideo.srcObject = null;
    setupMessage.textContent = message;
    render();
  }

  async function startPreview(video) {
    if (!available() || call || group.current || preview) return;
    const current = preview = {};
    setupMessage.textContent = "Waiting for browser permission…";
    render();
    try {
      const AudioMeter = window.AudioContext || window.webkitAudioContext;
      if (AudioMeter) {
        current.context = new AudioMeter();
        void current.context.resume().catch(() => {});
      }
      const stream = await navigator.mediaDevices.getUserMedia({audio: true, video});
      if (preview !== current) {
        for (const track of stream.getTracks()) track.stop();
        return;
      }
      current.stream = stream;
      if (video) setupVideo.srcObject = stream;
      setupMessage.textContent = current.context
        ? "Speak to check the microphone level."
        : "Microphone access granted. This browser does not show audio levels.";
      if (current.context) {
        const analyser = current.context.createAnalyser();
        current.context.createMediaStreamSource(stream).connect(analyser);
        const samples = new Uint8Array(analyser.fftSize);
        const sample = () => {
          analyser.getByteTimeDomainData(samples);
          const rms = Math.sqrt(samples.reduce((total, value) => total + ((value - 128) / 128) ** 2, 0) / samples.length);
          micMeter.value = Math.min(100, rms * 400);
          current.frame = requestAnimationFrame(sample);
        };
        sample();
      }
      render();
    } catch (problem) {
      if (preview === current) stopPreview(errorMessage(problem));
    }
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
    chooser.hidden = !!call || !!group.current;
    peer.disabled = !presence.size;
    voice.disabled = video.disabled = !peer.value || !safe;
    accept.hidden = decline.hidden = phase !== "incoming";
    accept.disabled = !safe;
    end.hidden = !call || phase === "incoming";
    end.disabled = !!call && !call.id;
    mute.hidden = !audioTrack;
    camera.hidden = !cameraTrack || !!call?.display;
    present.hidden = phase !== "active" || !call?.presentationSender || !navigator.mediaDevices?.getDisplayMedia;
    presentationHelp.hidden = phase !== "active" || !present.hidden;
    present.disabled = !!call?.presentationPending;
    present.textContent = call?.display ? "Stop sharing" : "Share screen";
    audioPlay.hidden = !call?.needsAudioPlay;
    mute.textContent = audioTrack?.enabled ? "Mute microphone" : "Unmute microphone";
    camera.textContent = cameraTrack?.enabled ? "Pause camera" : "Resume camera";
    media.hidden = !local || (call.mode !== "video" && !call.display && !call.remotePresentation);
    localFrame.hidden = !cameraTrack?.enabled && !call?.display;
    remoteFrame.hidden = !remoteVideo.srcObject || (call?.mode !== "video" && !call?.remotePresentation);
    localFrame.classList.toggle("zc-call-presentation", !!call?.display);
    remoteFrame.classList.toggle("zc-call-presentation", !!call?.remotePresentation);
    media.classList.toggle("zc-call-presenting", !!call?.display || !!call?.remotePresentation);
    localCaption.textContent = call?.display ? "You are sharing your screen" : "Your camera";
    remoteCaption.textContent = call?.remotePresentation ? `${call.peerName} is sharing their screen` : (call?.peerName || "Participant");
    setup.hidden = !!call || !!group.current;
    testMic.disabled = testVideo.disabled = !safe || !!preview;
    stopTest.hidden = !preview;
    setupVideo.hidden = !setupVideo.srcObject;
    micLabel.hidden = micMeter.hidden = !preview?.stream || !preview.context;
    group.render();

    let description;
    if (!safe) {
      description = "Calls are unavailable in this browser session. Ask your host for a trusted HTTPS link, then open it in a browser with camera and microphone support.";
    } else if (group.current) {
      description = group.description();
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
      for (const track of previous.display?.getTracks() || []) track.stop();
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
    if (call || group.current || !presence.has(peer.value)) return;
    report();
    stopPreview();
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

  async function togglePresentation() {
    const current = call;
    if (current?.phase !== "active" || current.presentationPending) return;
    const cameraTrack = current.local.getVideoTracks()[0];
    const {presentationSender: sender} = current;
    if (!sender) return;
    report();
    current.presentationPending = true;
    render();
    try {
      if (current.display) {
        await sender.replaceTrack(cameraTrack || null);
        if (call !== current) return;
        for (const track of current.display.getTracks()) track.stop();
        current.display = null;
        if (cameraTrack) cameraTrack.enabled = current.cameraWasEnabled;
        localVideo.srcObject = cameraTrack ? current.local : null;
        await signal("present", {id: current.id, sharing: false});
      } else {
        const display = await navigator.mediaDevices.getDisplayMedia({
          video: {width: {max: 1920}, frameRate: {max: 24}},
          audio: false,
        });
        if (call !== current) {
          for (const track of display.getTracks()) track.stop();
          return;
        }
        const track = display.getVideoTracks()[0];
        try {
          await sender.replaceTrack(track);
        } catch (problem) {
          for (const displayTrack of display.getTracks()) displayTrack.stop();
          throw problem;
        }
        if (call !== current) {
          for (const displayTrack of display.getTracks()) displayTrack.stop();
          return;
        }
        current.display = display;
        if (cameraTrack) {
          current.cameraWasEnabled = cameraTrack.enabled;
          cameraTrack.enabled = false;
        }
        localVideo.srcObject = display;
        track.addEventListener("ended", () => {
          if (call === current && current.display === display) {
            if (current.presentationPending) current.stopPresentation = true;
            else void togglePresentation();
          }
        }, {once: true});
        await signal("present", {id: current.id, sharing: true});
      }
    } catch (problem) {
      if (call === current) {
        report(problem?.name === "NotAllowedError"
          ? "Screen sharing was cancelled or blocked. Choose Share screen to try again."
          : "Screen sharing could not change. Check browser screen-sharing permissions and try again.");
      }
    } finally {
      if (call === current) {
        current.presentationPending = false;
        render();
        if (current.stopPresentation) {
          current.stopPresentation = false;
          void togglePresentation();
        }
      }
    }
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

  function makeConnection(current, stream, incoming) {
    if (current.connection) return current.connection;
    const connection = new RTCPeerConnection({iceServers: []});
    current.connection = connection;
    for (const track of stream.getTracks()) {
      const sender = connection.addTrack(track, stream);
      if (track.kind === "video") current.presentationSender = sender;
    }
    if (current.mode === "voice" && !incoming) {
      // Negotiate a dormant video sender for either participant's screen.
      current.presentationSender = connection.addTransceiver("video", {direction: "sendrecv"}).sender;
    }
    connection.addEventListener("track", ({track}) => {
      if (call !== current) return;
      if (track.kind === "audio") {
        remoteAudio.srcObject = new MediaStream([track]);
        void playAudio();
      } else {
        remoteVideo.srcObject = new MediaStream([track]);
      }
      render();
    });
    connection.addEventListener("connectionstatechange", () => {
      if (call !== current) return;
      clearTimeout(current.disconnectTimer);
      switch (connection.connectionState) {
        case "connected":
          if (current.phase !== "active") void signal("ready", {id: current.id}).catch(() => {});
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
      const incoming = event.kind === "offer";
      const connection = makeConnection(current, stream, incoming);
      if (incoming) {
        await connection.setRemoteDescription({type: "offer", sdp: event.sdp});
        if (current.mode === "voice") {
          const presentation = connection.getTransceivers().find(({receiver}) => receiver.track.kind === "video");
          if (presentation) {
            presentation.direction = "sendrecv";
            current.presentationSender = presentation.sender;
          }
        }
      }
      const description = event.kind === "offer" ? await connection.createAnswer() : await connection.createOffer();
      await connection.setLocalDescription(description);
      await gatherCandidates(connection);
      if (call === current) await signal(description.type, {id: current.id, sdp: connection.localDescription.sdp});
    } catch (problem) {
      if (call === current) finishCall(errorMessage(problem), true);
    }
  }

  class GroupVoice {
    constructor() {
      this.current = null;
      this.peopleKey = null;
      this.panel = element("section", {class: "zc-group-call", "aria-labelledby": "group-voice-title"});
      const title = element("h3", {id: "group-voice-title"}, "Group voice");
      this.choose = element("fieldset", {class: "zc-group-select"});
      this.choices = element("div", {class: "zc-group-choices"});
      this.invite = button("Start group voice", () => this.start());
      this.pick = element("p", {class: "call-status"}, "Choose two or three other people on this network.");
      this.choose.append(element("legend", {}, "Participants"), this.pick, this.choices, this.invite);
      this.choices.addEventListener("change", () => this.render());
      this.controls = element("div", {class: "call-control-row"});
      this.accept = button("Join group voice", () => this.join(), true);
      this.decline = button("Decline group call", () => this.finish("Group call declined."));
      this.leave = button("Leave group call", () => this.finish("You left the group call."));
      this.mute = button("Mute microphone", () => {
        const track = this.current?.local?.getAudioTracks()[0];
        if (track) track.enabled = !track.enabled;
        this.render();
      });
      this.audioPlay = button("Play group audio", () => this.play());
      this.controls.append(this.accept, this.decline, this.mute, this.audioPlay, this.leave);
      this.roster = element("ul", {class: "zc-call-roster", "aria-label": "Group call connections"});
      this.panel.append(title, this.choose, this.controls, this.roster);
      container.append(this.panel);
    }

    description() {
      const group = this.current;
      if (group.phase === "incoming") return `${group.leader} invited you to a group voice call.`;
      if (group.phase === "stale") return "A previous group call is still open. Leave it to start another call.";
      if (group.phase === "joining") return "Joining group voice…";
      if ([...group.legs.values()].some((leg) => leg.connection.connectionState === "connected")) {
        return group.waiting ? "Group voice connected. Waiting for more people to join." : "Group voice connected.";
      }
      return group.waiting ? "Waiting for people to join the call…" : "Connecting group voice over your local network…";
    }

    render() {
      const group = this.current;
      this.panel.hidden = !!call || (!group && presence.size < 2);
      this.choose.hidden = !!group;
      this.controls.hidden = !group;
      const key = JSON.stringify([...presence]);
      if (this.peopleKey !== key) {
        const selected = new Set(this.selected());
        this.peopleKey = key;
        this.choices.replaceChildren(...[...presence].map(([id, name]) => {
          const label = element("label");
          const input = element("input", {type: "checkbox", value: id});
          input.checked = selected.has(id);
          label.append(input, document.createTextNode(name));
          return label;
        }));
      }
      const count = this.selected().length;
      this.invite.disabled = !available() || count < 2 || count > 3;
      this.pick.textContent = count > 3 ? "Select up to three people." : "Choose two or three other people on this network.";
      this.accept.hidden = this.decline.hidden = group?.phase !== "incoming";
      this.accept.disabled = !available();
      this.leave.hidden = !group?.id || group.phase === "incoming";
      const track = group?.local?.getAudioTracks()[0];
      this.mute.hidden = !track;
      this.mute.textContent = track?.enabled ? "Mute microphone" : "Unmute microphone";
      this.audioPlay.hidden = ![...(group?.legs.values() || [])].some((leg) => leg.needsAudioPlay);
      const rosterKey = JSON.stringify([...(group?.legs || [])].map(([id, leg]) => [
        presence.get(id) || "Participant", leg.connection.connectionState,
      ]));
      if (rosterKey !== this.rosterKey) {
        this.rosterKey = rosterKey;
        this.roster.replaceChildren(...JSON.parse(rosterKey).map(([name, state]) =>
          element("li", {}, `${name} · ${state === "connected" ? "Connected" : "Connecting"}`)));
      }
      this.roster.hidden = !group?.legs.size;
    }

    selected() {
      return [...this.choices.querySelectorAll("input:checked")].map((input) => input.value);
    }

    create(phase, id = null, waiting = 0) {
      stopPreview();
      return {phase, id, waiting, legs: new Map()};
    }

    async start() {
      const peers = this.selected();
      if (this.current || call || peers.length < 2 || peers.length > 3) return;
      report();
      const current = this.current = this.create("joining");
      render();
      try {
        await this.capture(current);
        if (this.current === current) {
          await signal("group_ring", {peers});
          if (this.current === current && !current.id) {
            current.inviteTimer = setTimeout(() => this.finish("Couldn’t confirm the group invitation. Try again.", false), 10000);
          }
        }
      } catch (problem) {
        if (this.current === current) this.finish(errorMessage(problem), false);
      }
    }

    async join() {
      const current = this.current;
      if (current?.phase !== "incoming") return;
      report();
      current.phase = "joining";
      render();
      try {
        await this.capture(current);
        if (this.current === current) await signal("group_accept", {id: current.id});
      } catch (problem) {
        if (this.current === current) this.finish(errorMessage(problem));
      }
    }

    async capture(current) {
      const stream = await navigator.mediaDevices.getUserMedia({audio: {echoCancellation: true}, video: false});
      if (this.current !== current) {
        for (const track of stream.getTracks()) track.stop();
        return;
      }
      current.local = stream;
      render();
    }

    reset() {
      const current = this.current;
      if (!current) return;
      this.current = null;
      clearTimeout(current.inviteTimer);
      for (const peer of current.legs.keys()) this.removeLeg(current, peer);
      for (const track of current.local?.getTracks() || []) track.stop();
      render();
    }

    finish(message, notify = true) {
      const current = this.current;
      if (!current) return;
      this.reset();
      if (message) report(message);
      if (notify && current.id) void signal("group_leave", {id: current.id}).catch(() => {});
    }

    removeLeg(current, peer) {
      const leg = current.legs.get(peer);
      if (!leg) return;
      current.legs.delete(peer);
      clearTimeout(leg.timeout);
      leg.audio.srcObject = null;
      leg.audio.remove();
      leg.connection.close();
    }

    pairFailed(current, peer, notify) {
      this.removeLeg(current, peer);
      report(`Could not reach ${presence.get(peer) || "a participant"} over the local network.`);
      if (notify) void signal("group_failed", {id: current.id, peer}).catch(() => {});
      render();
    }

    async playAudio(current, leg) {
      try {
        await leg.audio.play();
        leg.needsAudioPlay = false;
      } catch {
        leg.needsAudioPlay = true;
      }
      if (this.current === current) render();
    }

    play() {
      const current = this.current;
      for (const leg of current?.legs.values() || []) {
        if (leg.needsAudioPlay) void this.playAudio(current, leg);
      }
    }

    async negotiate(current, event) {
      const peer = event.peer;
      try {
        if (event.kind === "group_connect") {
          const connection = new RTCPeerConnection({iceServers: []});
          const audio = element("audio", {autoplay: "", "aria-label": `Group audio from ${presence.get(peer) || "participant"}`});
          const leg = {connection, audio};
          current.legs.set(peer, leg);
          this.panel.append(audio);
          const live = () => this.current === current && current.legs.get(peer) === leg;
          connection.addTrack(current.local.getAudioTracks()[0], current.local);
          connection.addEventListener("track", ({track}) => {
            if (!live() || track.kind !== "audio") return;
            audio.srcObject = new MediaStream([track]);
            void this.playAudio(current, leg);
          });
          leg.timeout = setTimeout(() => {
            if (live()) this.pairFailed(current, peer, true);
          }, 35000);
          connection.addEventListener("connectionstatechange", () => {
            if (!live()) return;
            if (connection.connectionState === "connected") {
              clearTimeout(leg.timeout);
              void signal("group_ready", {id: current.id, peer}).catch(() => {});
            } else if (connection.connectionState === "disconnected") {
              clearTimeout(leg.timeout);
              leg.timeout = setTimeout(() => {
                if (live()) this.pairFailed(current, peer, true);
              }, 12000);
            } else if (connection.connectionState === "failed") {
              this.pairFailed(current, peer, true);
            }
            render();
          });
          render();
          if (!event.offer) return;
          await connection.setLocalDescription(await connection.createOffer());
          await gatherCandidates(connection);
          if (live()) await signal("group_offer", {id: current.id, peer, sdp: connection.localDescription.sdp});
        } else {
          const leg = current.legs.get(peer);
          if (!leg) return;
          const {connection} = leg;
          const type = event.kind === "group_offer" ? "offer" : "answer";
          await connection.setRemoteDescription({type, sdp: event.sdp});
          if (type === "answer") return;
          await connection.setLocalDescription(await connection.createAnswer());
          await gatherCandidates(connection);
          if (this.current === current && current.legs.get(peer) === leg) {
            await signal("group_answer", {id: current.id, peer, sdp: connection.localDescription.sdp});
          }
        }
      } catch {
        if (this.current === current && current.legs.has(peer)) this.pairFailed(current, peer, true);
      }
    }

    onSignal(event) {
      let current = this.current;
      if (event.kind === "group_ringing" && !current && !call) {
        report();
        current = this.current = this.create("incoming", event.id);
        current.leader = presence.get(event.leader) || "A participant";
        room.openRoomSection("calls");
        title.focus();
      } else if (event.kind === "group_outgoing" && !call && !current?.id) {
        if (!current) current = this.current = this.create("stale", event.id, event.waiting);
        else {
          current.id = event.id;
          clearTimeout(current.inviteTimer);
          current.phase = "joined";
          current.waiting = event.waiting;
        }
      } else if (current?.id === event.id) {
        if (event.kind === "group_ended") this.finish("Group call ended.", false);
        else if (event.kind === "group_joined") {
          current.phase = current.local ? "joined" : "stale";
          current.waiting = event.waiting;
        } else if (event.kind === "group_departed") {
          this.removeLeg(current, event.peer);
          current.waiting = event.waiting;
        } else if (event.kind === "group_pair_failed") {
          this.pairFailed(current, event.peer, false);
        } else if (current.local && ["group_connect", "group_offer", "group_answer"].includes(event.kind)) {
          current.waiting = event.waiting ?? current.waiting;
          void this.negotiate(current, event);
        }
      }
      render();
    }
  }

  const group = new GroupVoice();

  function onSignal(event) {
    if (event.kind.startsWith("group_")) {
      group.onSignal(event);
      return;
    }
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
      stopPreview();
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

    if (event.kind === "presentation") {
      current.remotePresentation = event.sharing;
      if (event.sharing) room.openRoomSection("calls");
      render();
      return;
    }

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
      const ended = new Set(result.events.filter((event) => ["ended", "group_ended"].includes(event.kind)).map((event) => event.id));
      for (const event of result.events) {
        after = Math.max(after, event.seq);
        if (!ended.has(event.id) || ["ended", "group_ended"].includes(event.kind)) onSignal(event);
      }
    } catch (problem) {
      if (requestedViewer === viewer && problem?.status === 403) {
        finishCall("Your access to this room has ended.", false);
        group.finish("Your access to this room has ended.", false);
      }
    } finally {
      polling = false;
      if (viewer) pollTimer = setTimeout(poll, call || group.current ? 500 : 1000);
    }
  }

  function updateRoom(snapshot) {
    if (!snapshot) {
      clearTimeout(pollTimer);
      viewer = null;
      after = 0;
      stopPreview();
      group.reset();
      resetCall();
      return;
    }
    updatePresence(snapshot);
    if (viewer !== snapshot.viewer) {
      clearTimeout(pollTimer);
      after = 0;
      viewer = snapshot.viewer;
      group.reset();
      resetCall();
      void poll();
    }
    render();
  }

  window.addEventListener("zc:room-state", (event) => updateRoom(event.detail));
  window.addEventListener("pagehide", () => {
    clearTimeout(pollTimer);
    viewer = null;
    stopPreview();
    group.finish("", true);
    finishCall("", true);
  });
  error.hidden = true;
  updateRoom(room.getState());
})();
