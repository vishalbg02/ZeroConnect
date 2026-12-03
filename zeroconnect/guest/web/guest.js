"use strict";

const el = (id) => document.getElementById(id);
const tokenKey = "zeroconnect-guest";
const inviteKey = "zeroconnect-prefilled-invite";
const uploadKey = "zeroconnect-pending-upload";
const fragment = new URLSearchParams(location.hash.slice(1));
let token = fragment.get("host") || sessionStorage.getItem(tokenKey) || "";
let failedPolls = 0;
let view = "";
let state = null;
let search = null;
let roomSection = "";
let readChatThrough = 0;
const rendered = new Map();

if (fragment.has("host") || fragment.has("invite")) {
  if (fragment.has("host")) sessionStorage.setItem(tokenKey, token);
  if (fragment.has("invite")) {
    token = "";
    sessionStorage.removeItem(tokenKey);
    sessionStorage.removeItem(uploadKey);
    sessionStorage.setItem(inviteKey, fragment.get("invite"));
  }
  history.replaceState(null, "", location.pathname);
}

if (!token && sessionStorage.getItem(inviteKey)) {
  el("invite").value = sessionStorage.getItem(inviteKey);
  el("join-hint").textContent = "Filled in from your invite link.";
}

const roomSections = [...document.querySelectorAll(".room-nav button")];
function openRoomSection(section) {
  roomSection = section;
  for (const button of roomSections) {
    const selected = button.dataset.view === section;
    button.setAttribute("aria-pressed", String(selected));
    el(button.getAttribute("aria-controls")).hidden = !selected;
  }
  if (state) renderInbox(state);
}

for (const button of roomSections) {
  button.addEventListener("click", () => openRoomSection(button.dataset.view));
}
openRoomSection(fragment.has("host") && fragment.get("view") === "calls" ? "calls" : "chat");

function show(section, label, connection = "") {
  for (const id of ["welcome", "waiting", "workspace"]) el(id).hidden = id !== section;
  if (el("status").textContent !== label) el("status").textContent = label;
  el("status").dataset.state = connection;
  view = section;
}

function report(message) {
  el("feedback").textContent = message;
  el("feedback").hidden = !message;
}

async function request(path, {data, chunk} = {}) {
  const headers = new Headers();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  let body;
  if (chunk !== undefined) {
    headers.set("Content-Type", "application/octet-stream");
    body = chunk;
  } else if (data !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(data);
  }
  const response = await fetch(path, {
    method: body === undefined ? "GET" : "POST", headers, body, cache: "no-store",
    signal: AbortSignal.timeout(chunk === undefined ? 6000 : 35000),
  });
  if (response.ok) return response.json();
  const result = await response.json().catch(() => ({}));
  const error = new Error(result.error || "The request could not be completed.");
  error.status = response.status;
  throw error;
}

function publish(next) {
  state = next;
  window.dispatchEvent(new CustomEvent("zc:room-state", {detail: next}));
}

window.roomContext = {request, getState: () => state, openRoomSection, report};

function create(tag, value, classname) {
  const element = document.createElement(tag);
  if (value !== undefined) element.textContent = value;
  if (classname) element.className = classname;
  return element;
}

function changed(name, value) {
  const stamp = JSON.stringify(value);
  if (stamp === rendered.get(name)) return false;
  rendered.set(name, stamp);
  return true;
}

function clock(value) {
  return new Date(value * 1000).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"});
}

function sizeLabel(size) {
  if (size < 1024) return `${size} B`;
  if (size < 1024 ** 2) return `${(size / 1024).toFixed(1)} KiB`;
  return `${(size / 1024 ** 2).toFixed(1)} MiB`;
}

function renderMessages(messages, viewer) {
  if (!changed("messages", messages)) return;
  const list = el("messages");
  if (!messages.length) {
    list.replaceChildren(create("li", "No messages yet. Say hello to the room.", "empty"));
    return;
  }
  const nearEnd = list.scrollHeight - list.clientHeight - list.scrollTop < 50;
  list.replaceChildren(...messages.map((message) => {
    const own = message.actor === viewer;
    const item = create("li", undefined, own ? "own" : "");
    item.append(create("small", `${own ? "You" : message.author} · ${clock(message.time)}`), create("p", message.text));
    return item;
  }));
  if (nearEnd) list.scrollTop = list.scrollHeight;
}

function operation(button, action) {
  return async () => {
    if (button.disabled) return;
    report("");
    button.disabled = true;
    try {
      await action();
    } catch (error) {
      report(error instanceof TypeError || error.name === "TimeoutError"
        ? "The host is unreachable. Check your Wi-Fi connection and try again." : error.message);
    } finally {
      button.disabled = false;
    }
  };
}

function action(label, callback, secondary = false) {
  const button = create("button", label, secondary ? "secondary" : "");
  button.type = "button";
  button.addEventListener("click", operation(button, callback));
  return button;
}

function renderFiles(files, viewer) {
  if (!changed("files", files)) return;
  const list = el("files");
  if (!files.length) {
    list.replaceChildren(create("li", "No file offers yet."));
    return;
  }
  list.replaceChildren(...files.map((file) => {
    const item = create("li");
    item.append(create("strong", file.name), create("small",
      `${file.mine ? "Shared by you" : `From ${file.author}`} · ${sizeLabel(file.size)} · ${file.status}${file.private ? " · Private offer" : ""}`));
    if (file.download_count) item.append(create("small", `${file.download_count} download receipt${file.download_count === 1 ? "" : "s"}`));
    const controls = create("div", undefined, "file-actions");
    const review = (accept) => request("/api/review", {data: {id: file.id, accept}});
    if (!file.mine && file.status === "offered") {
      controls.append(action("Accept", () => review(true)), action("Decline", () => review(false), true));
    }
    if (["accepted", "downloaded"].includes(file.status)) {
      controls.append(action("Download", async () => {
        const {url} = await request("/api/download-link", {data: {id: file.id}});
        if (!url.startsWith("/file/")) throw new Error("The room returned an invalid download link.");
        const link = create("a");
        link.href = url;
        document.body.append(link);
        link.click();
        link.remove();
      }));
    }
    if (file.mine || ["accepted", "downloaded"].includes(file.status)) {
      const details = create("details");
      details.append(create("summary", "SHA-256 digest"), create("small", file.sha256));
      item.append(details);
    }
    if (file.mine || viewer === "host") controls.append(action("Remove", () => request("/api/remove", {data: {id: file.id}}), true));
    item.append(controls);
    return item;
  }));
}

function options(id, first, items) {
  const select = el(id);
  const value = select.value;
  if (!changed(id, items)) return;
  select.replaceChildren(new Option(first, ""), ...items.map(([name, key]) => new Option(name, key)));
  if ([...select.options].some((option) => option.value === value)) select.value = value;
}

function renderMembers(members, viewer, host) {
  const roster = members.some(({id}) => id === "host") ? members
    : [{id: "host", name: host, online: false}, ...members];
  if (changed("members", roster)) {
    el("members").replaceChildren(...roster.map((person) => {
      const item = create("li");
      const name = person.id === viewer ? `${person.name} (you)` : person.name;
      item.append(create("strong", name), create("small", [
        person.id === "host" ? "Host" : "Guest",
        person.online ? "Online" : "Away",
      ].join(" · ")));
      return item;
    }));
  }
  options("note-assignee", "Unassigned", roster.map(({id, name}) => [name, id]));
  const recipients = roster.filter(({id}) => id !== viewer);
  if (changed("recipient-options", recipients.map(({id, name}) => [id, name]))) {
    const list = el("recipient-options");
    const selected = new Set([...list.querySelectorAll("input:checked")].map((input) => input.value));
    list.replaceChildren(...recipients.map(({id, name}) => {
      const label = create("label");
      const input = create("input");
      input.type = "checkbox";
      input.value = id;
      input.checked = selected.has(id);
      label.append(input, document.createTextNode(name));
      return label;
    }));
    if (!recipients.length) list.append(create("p", "Approve another participant before sending privately."));
  }
}

function renderNotes(notes, viewer) {
  if (!changed("notes", notes)) return;
  const list = el("notes");
  if (!notes.length) {
    list.replaceChildren(create("li", "Nothing shared here yet."));
    return;
  }
  list.replaceChildren(...notes.map((row) => {
    const item = create("li");
    item.append(create("strong", row.title), create("small", [
      row.pinned && "Pinned", row.kind === "task" ? (row.done ? "Done" : "Task") : "Note",
      row.assigned_to && `Assigned to ${row.assigned_to}`, `From ${row.author}`,
      row.due_date && `Due ${row.due_date}`,
    ].filter(Boolean).join(" · ")), create("p", row.body, "note-body"));
    const controls = create("div", undefined, "file-actions");
    const change = (operation) => request("/api/change-note", {data: {id: row.id, operation}});
    if (row.kind === "task" && ["host", row.actor, row.assignee].includes(viewer)) {
      controls.append(action(row.done ? "Reopen" : "Mark done", () => change("done"), true));
    }
    if (viewer === "host") controls.append(action(row.pinned ? "Unpin" : "Pin", () => change("pin"), true));
    if (["host", row.actor].includes(viewer)) controls.append(action("Remove", () => change("remove"), true));
    item.append(controls);
    return item;
  }));
}

function renderInbox(snapshot) {
  const latest = snapshot.messages.at(-1)?.time || 0;
  if (roomSection === "chat") readChatThrough = latest;
  const unread = snapshot.messages.filter((row) => row.actor !== snapshot.viewer && row.time > readChatThrough).length;
  const offers = snapshot.files.filter((file) => file.status === "offered");
  const tasks = snapshot.notes.filter((row) => row.kind === "task" && !row.done && row.assignee === snapshot.viewer);
  const count = unread + offers.length + tasks.length;
  document.querySelector('[data-view="inbox"]').textContent = count ? `Inbox (${count})` : "Inbox";
  if (!changed("inbox", [unread, offers, tasks])) return;
  const rows = [];
  function add(title, section) {
    const row = create("li");
    row.append(action(title, () => openRoomSection(section), true));
    rows.push(row);
  }
  if (unread) add(`Open chat · ${unread} new`, "chat");
  for (const offer of offers) add(`Review file · ${offer.name}`, "files");
  for (const task of tasks) add(`Open task · ${task.title}`, "notes");
  el("inbox").replaceChildren(...(rows.length ? rows : [create("li", "You’re caught up.")]));
}

function roomItems(snapshot) {
  return [
    ...snapshot.messages.map((item) => ({kind: "Message", title: "", body: item.text, author: item.author, time: item.time})),
    ...snapshot.notes.map((item) => ({kind: item.kind === "task" ? "Task" : "Note", title: item.title, body: item.body, author: item.author, time: item.created})),
    ...snapshot.files.map((item) => ({kind: "File", title: item.name, body: "", author: item.author, time: item.created})),
  ];
}

function renderSearch(snapshot) {
  const items = roomItems(snapshot);
  options("author-filter", "Everyone", [...new Set(items.map((item) => item.author))].sort().map((author) => [author, author]));
  if (!search) return;
  const candidates = items.filter(({title, body, author, time}) =>
    (!search.author || search.author === author)
    && (!search.since || time * 1000 >= search.since)
    && `${title} ${body}`.toLocaleLowerCase().includes(search.query)
  ).sort((a, b) => b.time - a.time);
  if (!changed("search", candidates)) return;
  el("search-status").textContent = candidates.length
    ? `${candidates.length} result${candidates.length === 1 ? "" : "s"}`
    : "No results. Try clearing a filter or using different words.";
  el("search-results").replaceChildren(...candidates.slice(0, 60).map((row) => {
    const item = create("li");
    item.append(create("strong", row.title || row.kind),
      create("small", `${row.kind} · ${row.author} · ${new Date(row.time * 1000).toLocaleString()}`));
    if (row.body) item.append(create("p", row.body.slice(0, 300)));
    return item;
  }));
}

function waiting(title, detail, finished = false, label = "Reconnecting", connection = "offline") {
  el("waiting-title").textContent = title;
  el("waiting-copy").textContent = detail;
  el("back-to-join").hidden = !finished;
  show("waiting", finished ? "Workspace closed to you" : label, finished ? "" : connection);
  publish(null);
  if (finished) {
    token = "";
    sessionStorage.removeItem(tokenKey);
    sessionStorage.removeItem(uploadKey);
    for (const list of ["messages", "files", "notes", "members", "search-results"]) el(list).replaceChildren();
    for (const id of ["message", "note-title", "note-body", "ai-question", "query", "file"]) el(id).value = "";
    search = null;
    readChatThrough = 0;
    rendered.clear();
  }
}

async function refresh() {
  if (token) {
    try {
      const next = await request("/api/state");
      failedPolls = 0;
      if (next.status === "active") {
        el("host").textContent = `Hosted by ${next.host}`;
        el("identity").textContent = next.viewer === "host" ? "Host controls" : `Joined as ${next.guest}`;
        el("file-limit").textContent = `Up to ${sizeLabel(next.file_limit)} per file. Each person approves their own download.`;
        renderMessages(next.messages, next.viewer);
        renderFiles(next.files, next.viewer);
        renderMembers(next.members, next.viewer, next.host);
        renderNotes(next.notes, next.viewer);
        renderSearch(next);
        renderInbox(next);
        show("workspace", "Connected on LAN", "online");
        publish(next);
        reflectPending();
      } else if (next.status === "declined") {
        waiting("Request declined", "Ask your host for a new invite if you still need to join.", true);
      } else {
        waiting("Waiting for approval", "Keep this tab open. Your workspace will open as soon as the host approves you.", false, "Awaiting host approval", "");
      }
    } catch (error) {
      if (error.status === 403) {
        waiting("Access ended", "Ask the host for a new invite.", true);
      } else if (++failedPolls >= 2) {
        waiting("Host unreachable", "Check that both devices are on the same network. We’ll keep trying.");
      }
    }
  }
  setTimeout(refresh, view === "workspace" ? 1200 : 1500);
}

function pendingUpload() {
  return JSON.parse(sessionStorage.getItem(uploadKey) || "null");
}

function describeUpload(message, fraction = null) {
  el("upload-status").textContent = message;
  el("upload-status").hidden = !message;
  el("upload-progress").hidden = fraction === null;
  if (fraction !== null) el("upload-progress").value = fraction;
}

let uploading = false;
function reflectPending() {
  if (uploading) return;
  const pending = pendingUpload();
  el("cancel-upload").hidden = !pending;
  el("file-audience").disabled = !!pending;
  el("recipient-field").disabled = !!pending;
  el("send-file").textContent = pending ? "Resume upload" : "Offer file";
  if (!pending) return;
  if (state?.files.some((file) => file.id === pending.id)) {
    sessionStorage.removeItem(uploadKey);
    describeUpload("The file offer is ready.");
    reflectPending();
  } else {
    describeUpload(`Pending: ${pending.name}. Reselect the original file if needed, then resume.`);
  }
}

async function upload() {
  const file = el("file").files[0];
  if (!file || !state) return;
  if (file.size > state.file_limit) throw new Error("This file is above the session limit.");
  const pending = pendingUpload();
  if (pending && (file.name !== pending.name || file.size !== pending.size || file.lastModified !== pending.modified)) {
    throw new Error("Select the original file to resume, or discard the pending upload.");
  }
  uploading = true;
  el("cancel-upload").hidden = true;
  try {
    const restricted = pending ? pending.restricted : el("file-audience").value === "private";
    const recipients = !pending && restricted
      ? [...el("recipient-options").querySelectorAll("input:checked")].map((input) => input.value)
      : null;
    const upload = await request("/api/upload", {data: {name: file.name, size: file.size, id: pending?.id || "", recipients}});
    sessionStorage.setItem(uploadKey, JSON.stringify({id: upload.id, name: file.name, size: file.size, modified: file.lastModified, restricted}));
    let offset = upload.offset;
    let result = upload;
    while (!result.complete) {
      describeUpload(`Uploading ${sizeLabel(offset)} of ${sizeLabel(file.size)}…`, file.size ? offset / file.size : 0);
      const chunk = file.slice(offset, offset + 1024 ** 2);
      result = await request(`/api/chunk/${upload.id}/${offset}`, {chunk});
      offset = result.offset;
    }
    sessionStorage.removeItem(uploadKey);
    el("file").value = "";
    describeUpload(restricted ? "Private file offer sent." : "File offered to the room.");
  } finally {
    uploading = false;
    reflectPending();
  }
}

function bindForm(id, submit) {
  const form = el(id);
  const button = form.querySelector("button[type=submit]");
  const run = operation(button, submit);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    void run();
  });
}

bindForm("join", async () => {
  const result = await request("/api/join", {data: {
    name: el("display-name").value.trim(), invite: el("invite").value.trim(),
  }});
  token = result.token;
  sessionStorage.setItem(tokenKey, token);
  sessionStorage.removeItem(inviteKey);
  el("invite").value = "";
  el("join-hint").textContent = "Use the one-time code your host shared.";
  openRoomSection("chat");
  show("waiting", "Awaiting host approval");
});

bindForm("compose", async () => {
  await request("/api/message", {data: {text: el("message").value}});
  el("message").value = "";
  el("message").focus();
});

el("note-kind").addEventListener("change", () => {
  el("assignee-field").hidden = el("note-kind").value !== "task";
});
bindForm("add-note", async () => {
  const kind = el("note-kind").value;
  await request("/api/note", {data: {title: el("note-title").value, body: el("note-body").value,
    kind, assignee: kind === "task" ? el("note-assignee").value : "", due_date: kind === "task" ? el("task-date").value : ""}});
  el("add-note").reset();
  el("assignee-field").hidden = true;
  el("add-note").closest("details").open = false;
});

bindForm("ask-ai", async () => {
  el("ai-feedback").textContent = "";
  await request("/api/ai-request", {data: {question: el("ai-question").value}});
  el("ai-question").value = "";
  el("ai-feedback").textContent = "Request sent. If the host shares an answer, it will appear in Notes and tasks.";
});

bindForm("search", () => {
  if (!state) return;
  search = {
    query: el("query").value.trim().toLocaleLowerCase(),
    author: el("author-filter").value,
    since: el("date-filter").value ? new Date(`${el("date-filter").value}T00:00:00`).valueOf() : 0,
  };
  renderSearch(state);
});

bindForm("upload", upload);
el("file-audience").addEventListener("change", () => {
  el("recipient-field").hidden = el("file-audience").value !== "private";
});
el("cancel-upload").addEventListener("click", operation(el("cancel-upload"), async () => {
  const pending = pendingUpload();
  if (!pending) return;
  await request("/api/cancel-upload", {data: {id: pending.id}});
  sessionStorage.removeItem(uploadKey);
  describeUpload("");
  reflectPending();
}));
el("back-to-join").addEventListener("click", () => {
  report("");
  show("welcome", "Workspace invitation");
  el("invite").focus();
});

if (token) show("waiting", "Opening workspace");
refresh();
