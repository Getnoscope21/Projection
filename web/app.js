"use strict";
// The page shows what app/ui.py reports and passes clicks back to it.

const $ = (id) => document.getElementById(id);
const controls = {};          // setting name -> { get(), set(value) }
const SHORT_PIN_LABELS = ["Off", "Per device", "Fixed"];

let api;
let saved = {};               // settings as the app has them
let version = -1;
let logSince = 0;
let audio = null;             // JSON of the sound outputs last shown
let asking = false;

// ---- controls ------------------------------------------------------------
function drawerToggle(drawer, open) {
  drawer.classList.toggle("open", open);
}

function makeSelect(root, onChange) {
  let value = "";
  let options = [];
  const button = document.createElement("button");
  button.type = "button";
  button.setAttribute("aria-expanded", "false");
  const label = document.createElement("span");
  button.append(label);
  const drawer = document.createElement("div");
  drawer.className = "drawer";
  const inner = document.createElement("div");
  inner.className = "inner";
  const list = document.createElement("div");
  list.className = "list";
  inner.append(list);
  drawer.append(inner);
  root.append(button, drawer);

  const open = (state) => {
    root.classList.toggle("open", state);
    button.setAttribute("aria-expanded", state);
    drawerToggle(drawer, state);
  };
  const paint = () => {
    const current = options.find(([v]) => v === value);
    label.textContent = current ? current[1] : value;
    for (const item of list.children) {
      item.setAttribute("aria-selected", item.dataset.value === value);
    }
  };
  button.onclick = () => open(!root.classList.contains("open"));
  root.onkeydown = (event) => { if (event.key === "Escape") { open(false); button.focus(); } };
  root.addEventListener("focusout", (event) => { if (!root.contains(event.relatedTarget)) open(false); });

  return {
    get: () => value,
    set: (v) => { value = String(v); paint(); },
    options(pairs) {
      options = pairs;
      list.replaceChildren(...pairs.map(([v, text]) => {
        const item = document.createElement("button");
        item.type = "button";
        item.dataset.value = v;
        item.textContent = text;
        item.onclick = () => { value = v; paint(); open(false); button.focus(); onChange(); };
        return item;
      }));
      paint();
    },
  };
}

function makeSegmented(root, onChange) {
  let value = "";
  const paint = () => {
    for (const item of root.children) {
      item.setAttribute("aria-pressed", item.dataset.value === value);
    }
  };
  return {
    get: () => value,
    set: (v) => { value = String(v); paint(); },
    options(pairs) {
      root.replaceChildren(...pairs.map(([v, text]) => {
        const item = document.createElement("button");
        item.type = "button";
        item.dataset.value = v;
        item.textContent = text;
        item.onclick = () => { value = v; paint(); onChange(); };
        return item;
      }));
      paint();
    },
  };
}

function buildControls() {
  for (const element of document.querySelectorAll("[data-key]")) {
    const key = element.dataset.key;
    if (element.classList.contains("select")) {
      controls[key] = makeSelect(element, changed);
    } else if (element.classList.contains("segmented")) {
      controls[key] = makeSegmented(element, changed);
    } else if (element.type === "checkbox") {
      element.onchange = changed;
      controls[key] = { get: () => element.checked, set: (v) => { element.checked = !!v; } };
    } else {
      element.oninput = changed;
      controls[key] = { get: () => element.value, set: (v) => { element.value = v; } };
    }
  }
}

// ---- settings --------------------------------------------------------------
function differences() {
  const changes = {};
  for (const [key, control] of Object.entries(controls)) {
    if (String(control.get()) !== String(saved[key])) changes[key] = control.get();
  }
  return changes;
}

function changed() {
  $("applybar").classList.toggle("show", Object.keys(differences()).length > 0);
  drawerToggle($("fixedPin"), controls.pin_mode.get() === "Fixed PIN");
}

function showSaved() {
  for (const [key, control] of Object.entries(controls)) control.set(saved[key]);
  changed();
}

async function reload() {
  const data = await api.init();
  saved = { ...data.settings, autostart: data.autostart, start_menu: data.start_menu };
  showSaved();
}

async function save(confirmed = false) {
  const changes = differences();
  const result = await api.apply(changes, confirmed);
  if (result.error) return toast(result.error);
  if (result.confirm) {
    if (await ask(result.confirm)) await save(true);
    return;
  }
  await reload();
}

// ---- messages ----------------------------------------------------------------
let toastTimer;
function toast(message) {
  $("toast").textContent = message;
  $("toast").classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $("toast").classList.remove("show"), 4000);
}

let askQueue = Promise.resolve();

function setBackgroundInert(inert) {
  for (const el of document.querySelectorAll("header, main, .applybar, .edge")) {
    el.inert = inert;
  }
}

function ask(question) {
  const next = askQueue.then(() => new Promise((resolve) => {
    asking = true;
    setBackgroundInert(true);
    $("question").textContent = question;
    $("veil").hidden = false;
    $("yes").focus();
    const answer = (value) => {
      document.removeEventListener("keydown", onKey);
      $("veil").hidden = true;
      setBackgroundInert(false);
      asking = false;
      resolve(value);
    };
    const onKey = (event) => {
      if (event.key === "Escape") {
        event.preventDefault();
        answer(false);
      }
    };
    document.addEventListener("keydown", onKey);
    $("yes").onclick = () => answer(true);
    $("no").onclick = () => answer(false);
  }));
  askQueue = next.catch(() => {});
  return next;
}

async function record(confirmed = false) {
  const result = await api.toggle_record(confirmed);
  if (result.confirm && await ask(result.confirm)) await record(true);
}

// ---- the window itself ---------------------------------------------------------
function setUpWindow(name) {
  $("windowTitle").textContent = name;
  $("winMin").onclick = () => api.window_minimize();
  $("winMax").onclick = () => api.window_maximize();
  $("winClose").onclick = () => api.window_close();
  $("titlebar").addEventListener("mousedown", (event) => {
    if (event.button === 0 && event.detail === 1 && !event.target.closest("button")) {
      api.window_drag("move");
    }
  });
  $("titlebar").addEventListener("dblclick", (event) => {
    if (!event.target.closest("button")) api.window_maximize();
  });
  for (const edge of document.querySelectorAll(".edge")) {
    edge.addEventListener("mousedown", (event) => {
      if (event.button !== 0) return;
      event.preventDefault();
      api.window_drag(edge.dataset.edge);
    });
  }
  for (const button of document.querySelectorAll(".caption")) {
    button.addEventListener("click", () => button.blur());
  }
}

// ---- state -------------------------------------------------------------------
function text(id, value) {
  if ($(id).textContent !== value) $(id).textContent = value;
}

function render(state) {
  $("orb").dataset.phase = state.phase;
  text("status", state.status);
  text("detail", state.detail);
  text("stats", state.stats);
  text("note", state.note);
  text("pin", state.pin);
  $("pin").hidden = !state.pin;
  text("power", state.running ? "Stop" : "Start");
  $("power").classList.toggle("on", state.running);
  $("record").setAttribute("aria-pressed", state.record);
  text("recordText", state.record ? "Recording on" : "Record");
  $("pip").setAttribute("aria-pressed", state.pip);
  document.body.classList.toggle("maximized", state.maximized);
  $("firewall").hidden = state.firewall;

  const devices = JSON.stringify(state.audio);
  if (devices !== audio) {
    audio = devices;
    const pairs = [["", "Windows default"], ...state.audio.map(([name, id]) => [id, name])];
    controls.audio_device.options(pairs);
  }

  if (state.log.length) {
    const box = $("log");
    const atEnd = box.scrollTop + box.clientHeight >= box.scrollHeight - 8;
    const lines = (box.textContent + state.log.join("\n") + "\n").split("\n");
    box.textContent = lines.slice(-301).join("\n");
    if (atEnd) box.scrollTop = box.scrollHeight;
  }
  logSince = state.logCount;
}

async function poll() {
  try {
    const state = await api.poll(logSince);
    render(state);
    if (state.version !== version) {
      // Do not throw away edits that have not been saved yet.
      if (version >= 0 && !$("applybar").classList.contains("show")) await reload();
      version = state.version;
    }
    if (state.prompt === "record" && !asking) {
      await api.dismiss_prompt();
      record();
    }
  } catch {
    // Window may be closing or the bridge temporarily unavailable.
  } finally {
    setTimeout(poll, 400);
  }
}

async function init() {
  api = window.pywebview.api;
  buildControls();
  const data = await api.init();
  document.title = data.name;
  setUpWindow(data.name);
  if (data.background) $("sky").style.backgroundImage = `url("${data.background}")`;
  const same = (list) => list.map((item) => [item, item]);
  controls.resolution.options(same(data.choices.resolution));
  controls.picture_fit.options(same(data.choices.picture_fit));
  controls.video_output.options(same(data.choices.video_output));
  controls.pin_mode.options(data.choices.pin_mode.map((item, i) => [item, SHORT_PIN_LABELS[i]]));
  controls.fps.options([["30", "30 fps"], ["60", "60 fps"]]);
  controls.audio_device.options([["", "Windows default"]]);
  saved = { ...data.settings, autostart: data.autostart, start_menu: data.start_menu };
  showSaved();

  for (const button of document.querySelectorAll(".disclosure")) {
    button.onclick = () => {
      const open = button.getAttribute("aria-expanded") !== "true";
      button.setAttribute("aria-expanded", open);
      drawerToggle($(button.getAttribute("aria-controls")), open);
    };
  }
  // A mouse click should not leave the keyboard focus ring on a button.
  for (const button of document.querySelectorAll(".button, .disclosure")) {
    button.addEventListener("click", (event) => { if (event.detail) button.blur(); });
  }
  $("power").onclick = () => api.toggle();
  $("record").onclick = () => record();
  $("pip").onclick = () => api.toggle_pip();
  $("folder").onclick = () => api.open_recordings();
  $("allow").onclick = () => api.allow_firewall();
  $("apply").onclick = () => save();
  $("discard").onclick = showSaved;
  $("browse").onclick = async () => {
    const folder = await api.browse(controls.record_dir.get());
    if (folder) { controls.record_dir.set(folder); changed(); }
  };
  document.body.dataset.ready = "yes";
  poll();
}

window.addEventListener("pywebviewready", init);
