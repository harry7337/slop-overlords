"use strict";
const $ = s => document.querySelector(s);
const main = $("main");
// A refreshed draft should open on its player, even after reviewing a long scene.
history.scrollRestoration = "manual";
const token = new URLSearchParams(location.hash.slice(1)).get("key");
if (token) {
  sessionStorage.setItem("key", token);
  history.replaceState(null, "", "/");
}
const esc = value => String(value ?? "").replace(/[&<>"']/g, c =>
  ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"})[c]);
const num = n => String(n).padStart(2, "0");
const seconds = ms => (ms / 1000).toFixed(3);
let episode, scene, mediaURL, controller, draftURL, subtitleURL, draftController, dirty = false, busy = false, toastTimer;

function warn(error) {
  $("#error").hidden = !error;
  $("#error").textContent = error?.message || "";
}
function toast(text) {
  clearTimeout(toastTimer);
  $("#toast").textContent = text;
  toastTimer = setTimeout(() => $("#toast").textContent = "", 2500);
}
async function api(path, data, options = {}) {
  const response = await fetch("/api" + path, {
    method: data ? "POST" : "GET",
    body: JSON.stringify(data),
    headers: {Authorization: "Bearer " + sessionStorage.getItem("key"), "Content-Type": "application/json"},
    ...options
  });
  if (!response.ok) throw new Error((await response.json()).error);
  return response.headers.get("Content-Type") === "video/mp4" ? response.blob() : response.json();
}
async function run(fn) {
  if (busy) return;
  busy = true;
  main.inert = true;
  warn();
  try { await fn(); }
  catch (error) { warn(error); }
  finally { main.inert = false; busy = false; }
}

// A focused interaction counts until the next sample, at most ten seconds after input.
let review, active, last, touched;
function sample() {
  const time = performance.now();
  if (review && document.hasFocus() && !document.hidden && time - last < 2000)
    active += Math.max(0, Math.min(time, touched + 10000) - last);
  last = time;
}
for (const event of ["pointerdown", "keydown", "scroll", "input", "play"]) {
  document.addEventListener(event, () => { sample(); touched = last; }, true);
}
setInterval(sample, 1000);
async function startReview() {
  const id = episode.episode_id;
  const result = await api("/review", {episode_id:id});
  review = {episode_id:id, session_id:result.session_id};
  active = 0;
  touched = last = performance.now();
}
function reportActivity(end) {
  if (!review) return;
  sample();
  const data = {...review, active_ms:Math.floor(active), end};
  if (end) review = null;
  api("/review", data, {keepalive:true}).catch(error => { if (!end) warn(error); });
}
setInterval(() => reportActivity(false), 15000);
window.addEventListener("pagehide", () => reportActivity(true));
window.addEventListener("pageshow", e => { if (e.persisted && episode) run(startReview); });
window.addEventListener("beforeunload", e => {
  if (dirty) { e.preventDefault(); e.returnValue = ""; }
});

function link(url, title) {
  return /^https:\/\/[^\s\\]+$/i.test(url) ?
    `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(title)} ↗</a>` : esc(title);
}
function sources(need) {
  return need.sources.map(s => `<div class="source">
    <span class="badge ${s.eligible ? 'good' : ''}">${esc(s.status)}</span>
    ${link(s.page_url, s.title)} <p>${esc(s.issue || s.note)}</p></div>`).join("");
}
function inspiration(urls) {
  const links = urls.map(url => {
    try {
      const source = new URL(url);
      if (source.protocol === "https:" && !source.username && !source.password)
        return link(url, source.hostname.replace(/^www\./, ""));
    } catch { /* Ignore malformed references. */ }
    return "";
  }).filter(Boolean);
  return links.length ? `<h3>Inspiration</h3><p>${links.join(" · ")}</p>` : "";
}
function topicRow(t, i, pitch, picker) {
  const ready = t.status === "ready";
  const lead = t.id === picker?.leading_topic_id;
  const best = ready && t.id === picker?.ready_topic_id;
  const missing = t.needs.map((need, index) => need.required && !need.covered ? `
    <div class="missing-shot">
      <span>${esc(need.label)}</span>
      <button data-excerpt="${i}" data-need="${index}" aria-label="Add clip for ${esc(need.label)}">+ Add clip</button>
    </div>` : "").join("");
  return `<article class="topic${best ? " recommended" : ""}">
    <div class="number">${t.chosen ? "★" : esc(num(pitch?.editorial_rank ?? i + 1))}</div>
    <div>
      <div class="kicker">${lead ? "Editorial pick · " : ""}${esc(t.work)}</div>
      <h2>${esc(t.title)}</h2>
      ${pitch ? `${pitch.hook === t.title ? "" : `<p class="hook">${esc(pitch.hook)}</p>`}
        <p>${esc(pitch.rationale)}</p>` : ""}
      ${missing ? `<h3 class="missing-label">Missing footage</h3>${missing}` :
        pitch && ready ? "" : `<p class="reason">${esc(t.reason)}</p>`}
      <details><summary>Shot details</summary>
        ${missing ? `<p class="reason">${esc(t.reason)}</p>` : ""}
        ${t.needs.map((n, j) => `
        <h3>${esc(n.label)}${n.required ? "" : " · Optional"}</h3>
        ${sources(n) || "<p>No sources found.</p>"}
        ${n.sources.some(s => s.provider === "private") ?
          `<button class="detach" data-detach="${i}" data-need="${j}">Detach clip</button>` : ""}
        ${Array.isArray(n.errors) ? n.errors.map(error => `<p>${esc(error)}</p>`).join("") : ""}`).join("")}
        ${pitch ? inspiration(pitch.inspiration_urls) : ""}</details>
      ${t.chosen && !ready ? `<button class="back return-idea" data-return="${i}">Return to ratings list</button>` : ""}
    </div>
    <div class="coverage"><span class="badge ${ready ? 'good' : 'hold'}">${best ? "Best ready pick" : ready ? "Ready" : "Blocked"}</span>
      <p>${t.covered} of ${t.required} ${t.required === 1 ? "shot" : "shots"}</p></div>
    <div>${ready ? `<button class="${!picker || best ? "primary" : ""}" data-create="${i}">Create draft &nbsp;→</button>` : ""}</div>
  </article>`;
}
function shortlist(topics, picker) {
  const pitches = new Map(picker?.pitches.map(p => [p.topic_id, p]));
  // Keep the Scout index for the create action even when editorial rank differs.
  const rows = topics.map((topic, i) => ({topic, i, pitch:pitches.get(topic.id)})).filter(r => !r.topic.chosen);
  const ready = rows.filter(r => r.topic.status === "ready").length;
  if (picker) rows.sort((a, b) => (a.pitch?.editorial_rank ?? Infinity) - (b.pitch?.editorial_rank ?? Infinity));
  const best = pitches.get(picker?.ready_topic_id);
  return `<div class="row mast">
    <div>${picker ? `<div class="kicker">${picker.mode === "fixture" ? "Sample run" : "On-device AI"} · ${esc(picker.as_of)}</div>` : ""}
      <h1>${picker ? "Topic picker" : "Footage shortlist"}</h1></div>
    <div class="row">
      <p>${ready} ready &nbsp; / &nbsp; ${rows.length} ideas</p>
      ${best && best.editorial_rank > 1 ? `<button class="back" id="jump">Jump to ready pick #${esc(best.editorial_rank)} ↓</button>` : ""}
    </div>
  </div>
  ${picker && !picker.ready_topic_id ? '<p class="no-pick">These picks still need footage. Check the missing shots below.</p>' : ""}
  <div class="topics${picker ? " pitches" : ""}">${rows.map(({topic, i, pitch}) => topicRow(topic, i, pitch, picker)).join("")}</div>
  ${picker?.skipped.length ? `<details class="left-out"><summary>${picker.skipped.length} ideas left out</summary>
    <ul>${picker.skipped.map(s => `<li>${s.url ? link(s.url, s.title) : esc(s.title)} · ${esc(s.reason)}</li>`).join("")}</ul></details>` : ""}`;
}
function favouritesPanel(items, topics) {
  const chosen = topics.map((t, i) => t.chosen ? topicRow(t, i) : "").join("");
  if (!chosen && !items.length) return "";
  return `<section class="favourites">
    <h2>Stories you’d make</h2>
    ${items.length ? `<form id="choose">
      <label>From your ratings<select name="idea" required>
        <option value="">Choose from ${items.length} remaining</option>
        ${items.map((x, i) => `<option value="${i}">${esc(x.work)} · ${esc(x.title)}</option>`).join("")}
      </select></label>
      <div id="question" hidden></div>
      <div class="row" id="shotEntry" hidden>
        <label>Which shot would you show?<input required maxlength="240" name="shot" placeholder="Describe the exact action to look for"></label>
        <button class="primary">Add to shortlist</button>
      </div>
    </form>` : ""}
    ${chosen ? `<div class="topics">${chosen}</div>` : ""}
  </section>`;
}
async function home() {
  const {report, episodes, picker, evaluation, favourites = []} = await api("");
  reportActivity(true);
  clearDraft();
  releasePortrait();
  clearMedia();
  episode = scene = null;
  dirty = false;
  history.replaceState(null, "", "/");
  main.innerHTML = `<div class="library">
    ${episodes.length ? `<h1>Saved episodes</h1>
    ${episodes.map(e => `<button class="saved row" data-open="${e.episode_id}">
      <span>${esc(e.title)}</span><small>Rev ${e.revision} · ${e.episode_id.slice(0,6)}</small>
      <b>Open →</b></button>`).join("")}` : ""}
    ${evaluation ? `<button class="saved row" id="rate"><span>Rate story ideas</span>
      <small>${evaluation.rated} of ${evaluation.total} rated</small>
      <b>${evaluation.rated < evaluation.total ? "Rate" : "See results"} →</b></button>` : ""}
    <button class="saved row" id="stories"><span>Animated stories</span>
      <small>Told with drawings, no footage needed</small><b>Open →</b></button>
    ${favouritesPanel(favourites, report.topics)}
    ${report.topics.length || picker ? shortlist(report.topics, picker) : ""}
    <footer>Scout report · ${esc(new Date(report.generated_at).toLocaleString())}</footer>
  </div>`;
  $("#stories").onclick = () => { location.href = "/stories"; };
  if ($("#rate")) $("#rate").onclick = () => { location.href = "/rate"; };
  const choose = $("#choose");
  if (choose) {
    const {idea, shot} = choose.elements;
    idea.onchange = () => {
      const item = favourites[idea.value];
      shot.value = "";
      $("#question").hidden = $("#shotEntry").hidden = !item;
      $("#question").innerHTML = item ? `<h3>${link(item.url, item.title)}</h3><p>${esc(item.text)}</p>` : "";
    };
    choose.onsubmit = event => {
      event.preventDefault();
      const {evaluation_id, item_id} = favourites[idea.value];
      run(async () => {
        await api("/choose", {evaluation_id, item_id, shot:shot.value});
        await home();
        $(".favourites [data-excerpt]")?.focus();
        toast("Story added. Attach the matching shot to start a draft.");
      });
    };
  }
  if ($("#jump")) $("#jump").onclick = () => {
    $(".recommended")?.scrollIntoView({block:"center"});
    $(".recommended [data-create]")?.focus({preventScroll:true});
  };
  main.querySelectorAll("[data-create]").forEach(btn => btn.onclick = () => run(async () => {
    await openEpisode(await api("/create", {topic_id:report.topics[btn.dataset.create].id}));
  }));
  main.querySelectorAll("[data-excerpt]").forEach(btn => btn.onclick = () =>
    addExcerpt(report.topics[btn.dataset.excerpt], Number(btn.dataset.need)));
  main.querySelectorAll("[data-return]").forEach(btn => btn.onclick = () => run(async () => {
    const topic = report.topics[btn.dataset.return];
    if (!confirm("Remove this shot description? Your rating and saved drafts will stay intact.")) return;
    await api("/unchoose", {topic_id:topic.id, need_index:0, shot_key:topic.needs[0].shot_key});
    await home();
    toast("Story returned to your ratings list.");
  }));
  main.querySelectorAll("[data-detach]").forEach(btn => btn.onclick = () => run(async () => {
    const topic = report.topics[btn.dataset.detach], index = Number(btn.dataset.need);
    const need = topic.needs[index], source = need.sources.find(s => s.provider === "private");
    if (!confirm(`Detach the clip for “${need.label}” from the shortlist? Saved drafts and files will stay intact.`)) return;
    await api("/detach", {topic_id:topic.id, need_index:index, shot_key:need.shot_key, asset_id:source.asset_id});
    await home();
    toast("Clip detached from the shortlist.");
  }));
  main.querySelectorAll("[data-open]").forEach(btn => btn.onclick = () =>
    run(async () => openEpisode(await api("/" + btn.dataset.open))));
  window.scrollTo(0, 0);
}
function encodeExcerpt(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(",", 2)[1]);
    reader.onerror = () => reject(Error("Could not read the video. Choose the file again."));
    reader.readAsDataURL(file);
  });
}
function addExcerpt(topic, index) {
  const modal = document.createElement("dialog");
  modal.className = "excerpt";
  modal.setAttribute("aria-labelledby", "excerptTitle");
  modal.innerHTML = `
    <div class="kicker">${esc(topic.work)} · Private import</div>
    <h2 id="excerptTitle">Add a clip</h2>
    <p class="target">${esc(topic.needs[index].label)}</p>
    <form autocomplete="off">
      <label>Silent video · MP4, WebM, OGV or MOV · Up to 40 MB
        <input required type="file" name="file" accept=".mp4,.webm,.ogv,.mov"></label>
      <video hidden controls playsinline muted aria-label="Local clip preview"></video>
      <p class="hint" role="status"></p>
      <div class="excerpt-fields">
        <label>Source title<input required maxlength="4000" name="title" placeholder="Film, episode or video"></label>
        <label>Evidence URL<input required maxlength="4000" name="page_url" type="url" pattern="https://.+" placeholder="https://"></label>
        <label>Basis for use<input required maxlength="4000" name="basis" placeholder="Permission or other basis"></label>
        <label>Credit<input required maxlength="4000" name="credit" placeholder="Creator or rights holder"></label>
        <label>Editing and storage limits<input required maxlength="4000" name="constraints" placeholder="Describe any limits"></label>
        <label>Cost in USD (optional)<input name="cost_usd" type="number" min="0" max="999999999.99" step="0.01" placeholder="Unknown"></label>
      </div>
      <label class="check"><input required type="checkbox" name="confirmed">
        I confirm this clip matches the exact shot above, contains no adult content and may be stored privately,
        trimmed and used on YouTube Shorts and TikTok without expiry.</label>
      <p>You’ll confirm the intended use again at editorial review.</p>
      <p class="issue" role="alert"></p>
      <div class="row"><button type="button">Cancel</button>
        <button type="submit" class="primary">Import clip</button></div>
    </form>`;
  document.body.append(modal);
  const form = modal.querySelector("form"), file = form.elements.file;
  const video = form.querySelector("video"), hint = form.querySelector(".hint");
  const error = form.querySelector(".issue"), submit = form.querySelector("[type=submit]");
  let localURL;
  function releasePreview() {
    video.pause();
    if (localURL) URL.revokeObjectURL(localURL);
    localURL = null;
    video.removeAttribute("src");
    video.hidden = true;
  }
  modal.onclose = () => { releasePreview(); modal.remove(); };
  modal.oncancel = event => { if (form.inert) event.preventDefault(); };
  form.querySelector("[type=button]").onclick = () => modal.close();
  file.onchange = () => {
    releasePreview();
    error.textContent = hint.textContent = "";
    form.elements.confirmed.checked = false;
    const clip = file.files[0];
    if (!clip) return;
    if (!clip.size || clip.size > 40_000_000 || !/\.(mp4|webm|ogv|mov)$/i.test(clip.name)) {
      file.value = "";
      error.textContent = "Choose a nonempty MP4, WebM, OGV or MOV up to 40 MB.";
      return;
    }
    localURL = URL.createObjectURL(clip);
    video.src = localURL;
    video.hidden = false;
    hint.textContent = "Check the shot in this local preview before importing.";
  };
  video.onerror = () => {
    if (localURL) hint.textContent = "This browser can’t preview the clip. Check it locally before confirming.";
  };
  form.onsubmit = async event => {
    event.preventDefault();
    if (form.inert) return;
    error.textContent = "";
    const data = Object.fromEntries(new FormData(form));
    form.inert = true;
    submit.textContent = "Verifying clip…";
    video.pause();
    try {
      await api("/excerpt", {...data, topic_id:topic.id, need_index:index, shot_key:topic.needs[index].shot_key,
        file:await encodeExcerpt(data.file), confirmed:form.elements.confirmed.checked});
    } catch (err) {
      error.textContent = err.message;
      form.inert = false;
      submit.textContent = "Import clip";
      return;
    }
    modal.close();
    await run(async () => {
      await home();
      toast("Clip imported. Review its use in the draft.");
    });
  };
  modal.showModal();
}
async function openEpisode(data, selected) {
  if (!data.pending_rights) {
    throw Error("Restart the studio command and open its new private link to enable narrated drafts.");
  }
  if (data.revision === 1 && !data.approval &&
      data.scenes.every(s => !s.narration && !s.claims.length && !s.usage && !s.proposal)) {
    data = await api("/change", {action:"prefill", episode_id:data.episode_id, revision:1, approval_id:null});
  }
  episode = data;
  render(episode.scenes.find(s => s.scene_id === selected) || episode.scenes[0]);
  window.scrollTo(0, 0);
  await startReview();
}
function clearDraft() {
  draftController?.abort();
  const player = $("#draft");
  if (player) {
    player.pause();
    player.removeAttribute("src");
    player.load();
  }
  if (draftURL) URL.revokeObjectURL(draftURL);
  if (subtitleURL) URL.revokeObjectURL(subtitleURL);
  draftURL = subtitleURL = null;
}
async function prepareDraft(vertical = true) {
  clearDraft();
  const player = $("#draft"), message = $("#voiceStatus"), listen = $("#listen");
  const {episode_id, revision, draft_voice} = episode;
  $("#draftView").classList.toggle("portrait", vertical);
  listen.disabled = true;
  listen.textContent = "▶ Play";
  $("#cutDownloads").hidden = true;
  message.textContent = vertical ? "Timing narration and subtitles…" : "Preparing landscape draft…";
  if (!draft_voice) {
    message.textContent = "Restart the studio and open its new private link to hear Kokoro Heart.";
    return;
  }
  draftController = new AbortController();
  const {signal} = draftController;
  try {
    let start = 0;
    if (vertical) {
      const timeline = await portraitFile(episode, "timeline");
      if (signal.aborted) return;
      start = timeline.scenes.find(s => s.scene_id === scene.scene_id).start_ms / 1000;
      subtitleURL = URL.createObjectURL(new Blob([timeline.srt], {type:"application/x-subrip;charset=utf-8"}));
      message.textContent = "Rendering the vertical cut…";
    }
    const blob = vertical ? await portraitFile(episode, "video") :
      await api("/narrated", {episode_id, revision}, {signal});
    if (signal.aborted) return;
    draftURL = URL.createObjectURL(blob);
    if (vertical) {
      const filename = `Scout-${episode_id.slice(0, 8)}-r${revision}`;
      $("#cutMP4").href = draftURL;
      $("#cutMP4").download = filename + ".mp4";
      $("#cutSRT").href = subtitleURL;
      $("#cutSRT").download = filename + ".srt";
    }
    player.onloadedmetadata = () => { if (start && !signal.aborted) player.currentTime = start; };
    player.onloadeddata = () => {
      if (signal.aborted) return;
      message.textContent = `${player.duration.toFixed(1)} s · ${draft_voice}`;
      $("#cutDownloads").hidden = !vertical;
      listen.disabled = false;
    };
    player.onerror = () => { if (!signal.aborted) message.textContent = "This browser could not decode the narrated draft."; };
    player.onplay = () => { listen.textContent = "Pause"; };
    player.onpause = () => { listen.textContent = "▶ Play"; };
    player.src = draftURL;
  } catch (error) {
    if (!signal.aborted) message.textContent = error.message;
  }
}
function showSource(show) {
  $("#draftView").hidden = show;
  $("#sourceView").hidden = !show;
  const vertical = $("#draftView").classList.contains("portrait");
  $("#withVoice").setAttribute("aria-pressed", String(!show && vertical));
  $("#landscape").setAttribute("aria-pressed", String(!show && !vertical));
  $("#silent").setAttribute("aria-pressed", String(show));
  $(show ? "#draft" : "#source").pause();
}
function clearMedia() {
  controller?.abort();
  if (mediaURL) URL.revokeObjectURL(mediaURL);
  mediaURL = null;
}
async function preview(visual, start) {
  clearMedia();
  const video = $("#source");
  video.removeAttribute("src");
  video.load();
  controller = new AbortController();
  const {signal} = controller;
  try {
    const blob = await api("/" + episode.episode_id + "/" + visual.asset_id, undefined, {signal});
    if (signal.aborted) return;
    mediaURL = URL.createObjectURL(blob);
    video.src = mediaURL;
    video.onloadedmetadata = () => { video.currentTime = start / 1000; };
    video.onerror = () => { if (video.src) warn(Error("This browser could not play the MP4 preview.")); };
    video.onplay = () => {
      if (video.currentTime < +$("#start").value || video.currentTime >= +$("#end").value)
        video.currentTime = +$("#start").value;
    };
    video.ontimeupdate = () => {
      if (!video.paused && video.currentTime >= +$("#end").value) video.pause();
    };
  } catch (error) { if (!signal.aborted) warn(error); }
}

function clip(visual, start, end) {
  const src = visual.source;
  $("#clip").innerHTML = `
    <div id="sourceView" hidden>
      <div class="screen"><video id="source" controls playsinline aria-label="Silent source clip"></video></div>
      <p class="hint">Original footage · No audio track</p>
    </div>
    <div class="row trims">
      <label>In (s)<input id="start" name="source_in_ms" type="number" step=".001" min="0" max="${seconds(visual.duration_ms)}" required value="${seconds(start)}"></label>
      <label>Out (s)<input id="end" name="source_out_ms" type="number" step=".001" min="0" max="${seconds(visual.duration_ms)}" required value="${seconds(end)}"></label>
      <button type="button" id="play">▶ &nbsp; Play trim</button>
    </div>
    <div class="sourceInfo">
      <div class="row"><span class="badge good">Verified import</span>
      <small>${seconds(visual.duration_ms)} s · ${esc(src.provider)}</small></div>
      <h3>${link(src.page_url, src.title)}</h3>
      <p>${esc(src.credit)} · ${link(src.license_url, src.license)}</p>
      <p>${esc(src.note)}</p>
    </div>`;
  $("#play").onclick = () => {
    showSource(true);
    $("#source").currentTime = +$("#start").value;
    $("#source").play().catch(warn);
  };
  $("#start").onchange = () => { showSource(true); $("#source").currentTime = +$("#start").value; };
  preview(visual, start);
}
function field(name, title, value, placeholder = "") {
  return `<label>${title}<input name="${name}" maxlength="4000" value="${esc(value)}" placeholder="${esc(placeholder)}"></label>`;
}
function check(name, label, checked) {
  return `<label class="check"><input type="checkbox" name="${name}" ${checked ? "checked" : ""}>${label}</label>`;
}
function writing() {
  const c = scene.claims[0], src = scene.visual.source, u = scene.usage;
  const types = {theory:"Fan theory", interpretation:"Interpretation", observation:"Observation", fact:"Fact"};
  const kind = c?.kind || "theory";
  const factual = ["observation", "fact"].includes(kind);
  return `<div class="row between"><h2>Narration</h2>
      <button type="button" id="propose" ${scene.proposal ? "hidden" : ""}>Try another line</button></div>
    ${scene.visual.sound_ref ? "<p>Leave the line empty to play this shot’s original audio. Adding narration replaces the sound.</p>" : ""}
    <textarea maxlength="4000" name="narration" aria-label="Narration" placeholder="${scene.visual.sound_ref ? "Original audio" : "What if…"}" rows="5">${esc(scene.narration)}</textarea>
    ${scene.proposal ? `<div class="proposal"><div class="kicker">Alternate theory</div>
      <p>${esc(scene.proposal)}</p>
      <p>Accept to hear the new line. The previous line and its notes stay in revision ${episode.revision}.</p>
      <div class="row"><button type="button" id="accept" class="primary">Accept</button>
      <button type="button" id="discard">Discard</button></div></div>` : ""}
    <details ${factual ? "open" : ""}><summary>${types[kind]} · ${factual ? "Source check" : "Optional notes"}</summary>
      <label>Story style<select name="kind">${Object.entries(types).map(([key,name]) =>
        `<option value="${key}" ${key === kind ? "selected" : ""}>${name}</option>`).join("")}</select></label>
      <p id="storyHint">Theories can be entirely imagined. Add inspiration here if you like.</p>
      ${field("url", "Inspiration or source", c?.sources[0]?.url, "https://…")}
      ${field("note", "Notes", c?.sources[0]?.note)}
      <div id="factCheck">${check("verified", "I checked this line against its source.", c?.review_status === "verified")}</div>
    </details>
    <details><summary>Clip rights and credit</summary>
      <p>${esc(src.note)}</p>
      ${field("basis", "Basis for use", u?.basis ?? src.license)}
      ${field("evidence", "Rights evidence", u?.evidence ?? src.page_url)}
      ${field("purpose", "Intended use", u?.purpose)}
      ${field("credits", "Credit", u?.credits ?? src.credit)}
      ${field("constraints", "Edit and storage restrictions", u?.constraints)}
      ${check("cleared", "I confirm this use has no expiry and is permitted on " + destinations() + ".", !!scene.usage_decision_id)}
    </details>`;
}
function destinations() {
  return episode.destinations.map(d => ({youtube:"YouTube",instagram:"Instagram",tiktok:"TikTok"})[d]).join(", ");
}
function reviewDialog() {
  $("#draft").pause();
  $("#source").pause();
  $("#rights").innerHTML = episode.scenes.map((s,i) => `
    <section><strong>${num(i+1)} · ${esc(s.label)}</strong>
      <p>${s.visual.sound_ref && !s.narration ? "Original episode audio · " + seconds(s.source_out_ms - s.source_in_ms) + " s" : esc(s.narration)}</p>
      ${verticalSummary(s.vertical)}
      <p>${link(s.visual.source.page_url, s.usage.credits)} · ${esc(s.usage.basis)}</p>
      <p>${esc(s.usage.purpose)} ${esc(s.usage.constraints)}</p>
    </section>`).join("") + (episode.pending_rights.length ? `
    <label class="check"><input type="checkbox" required id="confirmAll">
      I’ve reviewed these clips and confirm this use is permitted without expiry on ${destinations()}.</label>` : "");
  $("dialog").returnValue = "cancel";
  $("dialog").showModal();
}

function render(selected) {
  clearDraft();
  scene = selected;
  dirty = false;
  const {scenes, problems, revision, state} = episode;
  const approved = state === "editorial_approved";
  const count = scenes.filter(s => !problems[s.scene_id]).length;
  const checks = problems[scene.scene_id] || [];
  const need = episode.topic.needs[scene.need_index];
  const proposed = !!scene.proposal;
  history.replaceState(null, "", "#episode=" + episode.episode_id + "&scene=" + scene.scene_id);
  main.innerHTML = `
    <div class="row trail"><button class="back" id="home">← &nbsp; Shortlist</button>
      <span> / </span><span>${esc(episode.work)}</span></div>
    <div class="row mast"><h1>${esc(episode.title)}</h1>
      <div class="row">
        <label class="tone">Tone<select id="tone" ${proposed ? "disabled" : ""}>${Object.entries(episode.tones).map(([key,name]) =>
          `<option value="${key}" ${key === episode.tone ? "selected" : ""}>${esc(name)}</option>`).join("")}</select></label>
        <span class="badge ${approved ? 'good' : ''}">${approved ? 'Editorial approved' : 'Draft'} · Rev ${revision}</span>
      </div></div>
    <form class="desk">
      <aside>
        <div class="row between"><h2>Scenes</h2><small>${count} / ${scenes.length} ready</small></div>
        <nav>${scenes.map((s,i) => `<button type="button" data-scene="${i}" aria-pressed="${scene === s}">
          <span class="kicker">Scene ${num(i+1)} · ${seconds(s.source_out_ms - s.source_in_ms)} s</span>
          <strong>${s.visual.sound_ref && !s.narration ? "Original audio · " : ""}${esc(s.label)}</strong>
          <span class="${problems[s.scene_id] ? 'waiting' : 'ok'}">${problems[s.scene_id] ? 'Needs review' : 'Ready'}</span>
          </button>`).join("")}</nav>
        <div class="gate">
          <h3>Editorial review</h3>
          <p>${approved ? "Approved for narration. Any edits will start a new revision." :
            esc(problems.episode?.[0] || "Review the script and confirm clip rights together.")}</p>
          ${approved ? "" : `<button class="primary" type="button" id="approve" ${Object.keys(problems).length ? "disabled" : ""}>Review &amp; approve</button>`}
        </div>
      </aside>
      <section class="footage">
        <div class="row tabs" role="group" aria-label="Preview">
          <button type="button" id="withVoice" aria-pressed="true">Vertical</button>
          <button type="button" id="landscape" aria-pressed="false">Landscape</button>
          <button type="button" id="silent" aria-pressed="false">Silent clip ${num(scenes.indexOf(scene)+1)}</button>
        </div>
        <div id="draftView" class="portrait">
          <div class="row cut-tools" role="group" aria-label="Edit vertical cut">
            <button type="button" id="verticalEdit" data-edit="Framing">Framing</button>
            <button type="button" data-edit="Subtitles">Subtitles</button>
            <button type="button" data-edit="Annotations">Marks</button>
            <button type="button" data-edit="Diagram">Diagram</button>
          </div>
          <div class="screen"><video id="draft" controls playsinline preload="auto" aria-label="Narrated draft"></video></div>
          <div class="row playback">
            <button type="button" id="listen" class="primary" disabled>▶ Play</button>
            <p id="voiceStatus" role="status"></p>
            <span id="cutDownloads" hidden>
              <a id="cutMP4" aria-label="Download vertical MP4">MP4</a>
              <a id="cutSRT" aria-label="Download subtitles">SRT</a>
            </span>
          </div>
        </div>
        <div id="clip"></div>
        <label>Verified clips (${scene.alternatives.length})<select name="asset_id" ${scene.alternatives.length < 2 ? "disabled" : ""}>
          ${scene.alternatives.map(v => `<option value="${v.asset_id}" ${v.asset_id === scene.visual.asset_id ? "selected" : ""}>${esc(v.source.title)}</option>`).join("")}</select></label>
        <details><summary>All Scout results (${need.sources.length})</summary>${sources(need)}</details>
      </section>
      <section class="editor">${writing()}
        <div class="actions">
          <div id="checks" class="${checks.length ? 'waiting' : 'ok'}">${checks.length ?
            checks.map(esc).join(" ") : "Ready for editorial review."}</div>
          <button type="submit" class="primary" id="save" disabled>Save scene</button>
        </div>
      </section>
    </form>`;
  clip(scene.visual, scene.source_in_ms, scene.source_out_ms);
  const form = $(".desk"), fields = form.elements;
  $("#home").onclick = () => { if (canLeave()) run(home); };
  main.querySelectorAll("[data-scene]").forEach(btn => btn.onclick = () => {
    if (canLeave()) {
      warn();
      render(scenes[btn.dataset.scene]);
      $(".tabs").scrollIntoView({block:"nearest"});
    }
  });
  if ($("#approve")) $("#approve").onclick = reviewDialog;
  const tools = main.querySelectorAll("[data-edit]");
  for (const button of tools) {
    button.disabled = proposed;
    button.onclick = () => {
      $("#draft").pause();
      $("#source").pause();
      openVertical(episode, scene, button.dataset.edit, (updated, selected) => {
        episode = updated;
        render(selected);
      });
    };
  }
  $("#tone").onchange = e => {
    if (scenes.some(s => s.vertical?.captions) && !confirm("Each tone is read at its own pace. Changing it resets custom subtitles in this draft. Continue?"))
      e.target.value = episode.tone;
    else run(() => change("tone", {tone:e.target.value}).catch(error => {
      e.target.value = episode.tone;
      throw error;
    }));
  };
  function showDraft(vertical) {
    if (vertical !== $("#draftView").classList.contains("portrait") || !draftURL || $("#draft").error)
      prepareDraft(vertical);
    showSource(false);
  }
  $("#withVoice").onclick = () => showDraft(true);
  $("#landscape").onclick = () => showDraft(false);
  $("#silent").onclick = () => showSource(true);
  $("#listen").onclick = () => {
    const player = $("#draft");
    if (player.paused) player.play().catch(warn);
    else player.pause();
  };
  prepareDraft();
  function storyMode() {
    const factual = ["observation","fact"].includes(fields.kind.value);
    $("#factCheck").hidden = !factual;
    $("#storyHint").hidden = factual;
    $(".editor details summary").textContent = fields.kind.selectedOptions[0].textContent +
      (factual ? " · Source check" : " · Optional notes");
  }
  storyMode();
  fields.kind.onchange = storyMode;
  for (const action of ["propose", "accept", "discard"]) {
    const button = $("#" + action);
    if (button) button.onclick = () => run(() => change(action));
  }
  if (proposed) {
    form.querySelectorAll("input,select,textarea").forEach(el => el.disabled = true);
    return;
  }
  fields.asset_id.onchange = () => {
    const v = scene.alternatives.find(a => a.asset_id === fields.asset_id.value);
    clip(v, v.default_in_ms, v.default_out_ms);
    showSource(true);
    for (const key of ["basis", "evidence", "purpose", "credits", "constraints"])
      fields[key].value = episode.usage_defaults[v.asset_id][key];
    fields.verified.checked = fields.cleared.checked = false;
    markDirty();
  };
  function markDirty() {
    if (!dirty) {
      showSource(true);
      $("#withVoice").disabled = $("#landscape").disabled = true;
    }
    dirty = true;
    $("#save").disabled = false;
    for (const button of tools) button.disabled = true;
    $("#tone").disabled = true;
    $("#propose").disabled = true;
    if ($("#approve")) $("#approve").disabled = true;
    $("#checks").textContent = "Save changes to update the vertical cut.";
    $("#checks").className = "waiting";
  }
  form.oninput = e => {
    markDirty();
    const key = e.target.name;
    if (["narration","asset_id","source_in_ms","source_out_ms","kind","url","note"].includes(key))
      fields.verified.checked = false;
    if (!["verified","cleared","kind","url","note"].includes(key)) fields.cleared.checked = false;
  };
  form.onsubmit = e => {
    e.preventDefault();
    const edits = Object.fromEntries(new FormData(form));
    edits.asset_id = fields.asset_id.value;
    for (const key of ["source_in_ms","source_out_ms"]) edits[key] = Math.round(+edits[key]*1000);
    for (const key of ["verified","cleared"]) edits[key] = fields[key].checked;
    run(() => change("save", edits));
  };
}
function canLeave() {
  return !dirty || confirm("Discard unsaved scene changes?");
}
async function change(action, fields) {
  const v = scene.vertical;
  if (v && (action === "save" || action === "accept")) {
    const swap = fields && fields.asset_id !== scene.visual.asset_id;
    const trim = fields && (fields.source_in_ms !== scene.source_in_ms || fields.source_out_ms !== scene.source_out_ms);
    const reset = [];
    if (v.captions && (!fields || fields.narration.trim() !== scene.narration ||
        fields.source_out_ms-fields.source_in_ms !== scene.source_out_ms-scene.source_in_ms)) reset.push("custom subtitles");
    if (v.marks.length && (trim || swap)) reset.push("annotations");
    if (v.framing === "fill" && swap) reset.push("portrait crop");
    if (reset.length && !confirm("This change resets " + reset.join(", ") + " for this scene. Continue?")) return;
  }
  const data = {episode_id:episode.episode_id, revision:episode.revision,
                approval_id:episode.approval?.approval_id ?? null, action};
  if (action === "approve_with_rights") data.confirmed_scenes = episode.pending_rights;
  else if (!["approve", "tone"].includes(action)) data.scene_id = scene.scene_id;
  episode = await api("/change", {...data, fields});
  render(episode.scenes.find(s => s.scene_id === scene.scene_id));
  if (["save", "accept"].includes(action)) $(".tabs").scrollIntoView({block:"nearest"});
  toast(({approve_with_rights:"Editorial approval recorded", approve:"Editorial approval recorded", save:"Scene saved", propose:"Local suggestion ready",
          accept:"Suggestion accepted", discard:"Suggestion discarded",
          tone:episode.tones[episode.tone] + " tone saved. Lines you wrote stay as they are."})[action]);
}
$("dialog").onclose = e => {
  if (e.target.returnValue === "approve")
    run(() => change($("#confirmAll")?.checked ? "approve_with_rights" : "approve"));
};
run(async () => {
  const params = new URLSearchParams(location.hash.slice(1));
  const id = params.get("episode");
  if (id && /^[0-9a-f]{32}$/.test(id)) await openEpisode(await api("/" + id), params.get("scene"));
  else await home();
});
