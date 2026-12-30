"use strict";
const $ = (s, root = document) => root.querySelector(s);
const main = $("main");
const esc = value => String(value ?? "").replace(/[&<>"']/g, c =>
  ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"})[c]);
const link = (url, title) => /^https:\/\/[^\s\\]+$/i.test(url) ?
  `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(title)} ↗</a>` : esc(title);
const CUTS = {youtube:"YouTube", tiktok:"TikTok"};
const MOMENTS = [0, .55, .97];
let story, shown = "youtube", busy = false, urls = [], watcher, queue = [], loading = 0, round = 0, toastTimer;

function toast(text) {
  clearTimeout(toastTimer);
  $("#toast").textContent = text;
  toastTimer = setTimeout(() => $("#toast").textContent = "", 2500);
}
function warn(error) {
  $("#error").hidden = !error;
  $("#error").textContent = error?.message || "";
}
async function api(path, data) {
  const response = await fetch("/api" + path, {
    method: data ? "POST" : "GET", body: JSON.stringify(data),
    headers: {Authorization: "Bearer " + sessionStorage.getItem("key"), "Content-Type": "application/json"}
  });
  if (!response.ok) throw new Error((await response.json()).error);
  return response.headers.get("Content-Type") === "application/json" ? response.json() : response.blob();
}
async function run(fn, button, label) {
  if (busy) return;
  busy = true;
  main.inert = true;
  warn();
  const old = button?.textContent;
  if (button && label) button.textContent = label;
  try { await fn(); }
  catch (error) { warn(error); if (button) button.textContent = old; }
  finally { main.inert = false; busy = false; }
}
const act = (action, more = {}) => api("/story", {action, story:story.slug, version:story.version, ...more});
const unsaved = () => [...main.querySelectorAll("textarea[data-cut]")].some(t => t.value.trim() !== t.defaultValue.trim());
const state = s => !s.version ? ["", "Needs a script"] : s.approved ? ["good", "Script approved"] : ["hold", "Ready to review"];

function clear() {
  watcher?.disconnect();
  urls.forEach(URL.revokeObjectURL);
  urls = [];
  queue = [];
  round++;
}

async function list() {
  clear();
  story = null;
  const rows = await api("/stories");
  main.innerHTML = `<div class="stories">
    <div class="row between mast"><h1>Animated stories</h1><a href="/">Footage shortlist</a></div>
    <form class="start"><h2>Start a story</h2>
      <p>Scout reads the matching Wikipedia article and any pages you add. Nothing is drafted yet.</p>
      <div class="fields">
        <label>Topic<input name="topic" required minlength="3" maxlength="120" placeholder="The Whisky War"></label>
        <label>More sources, one link per line<textarea name="links" rows="1" placeholder="https://"></textarea></label>
        <button class="primary">Collect sources</button>
      </div></form>
    ${rows.map(s => `<button class="saved row" data-story="${esc(s.slug)}"><span>${esc(s.title)}</span>
      ${s.seconds ? `<small>${s.shared ? `${s.seconds.tiktok} s` : Object.keys(CUTS).map(c => `${CUTS[c]} ${s.seconds[c]} s`).join(" · ")}</small>` : ""}
      <i class="badge ${state(s)[0]}">${state(s)[1]}</i></button>`).join("") || "<p>No stories yet.</p>"}</div>`;
  main.querySelectorAll("[data-story]").forEach(b => b.onclick = () => go(b.dataset.story));
  $("form").onsubmit = event => {
    event.preventDefault();
    const form = new FormData(event.target);
    run(async () => {
      const made = await api("/story", {action:"new", topic:form.get("topic"),
        links:form.get("links").split(/\s+/).filter(Boolean)});
      go(made.story);
    }, $("form button"), "Reading…");
  };
}

function sourcesList() {
  return story.sources.map(s => `<p>${link(s.url, s.title)}</p>`).join("");
}
function waiting() {
  const request = `Write the animated story in library/stories/${story.slug}. Follow brief.md, save script.json and build it.`;
  main.innerHTML = `<div class="stories"><div class="trail"><button class="back">← All stories</button></div>
    <div class="row between mast"><h1>${esc(story.title)}</h1><i class="badge">Needs a script</i></div>
    <h2>Sources collected</h2>${sourcesList()}
    <h2 class="next">Next, ask Claude to write it</h2>
    <p>Paste this into a Claude chat for this project. The draft appears here when it's done.</p>
    <code class="request">${esc(request)}</code>
    <div class="row"><button class="primary" id="copy">Copy request</button><button id="again">Check again</button></div></div>`;
  $("#copy").onclick = () => navigator.clipboard.writeText(request).then(() => toast("Copied."), () => warn(new Error("Couldn't copy. Select the text instead.")));
  $("#again").onclick = () => run(() => open(story.slug));
}

function line(scene, cut, label) {
  return `<label>${label}<textarea data-cut="${cut}" maxlength="600" rows="2">${esc(scene.lines[cut === "both" ? "youtube" : cut])}</textarea></label>`;
}
function beat(scene, i) {
  const same = scene.lines.youtube === scene.lines.tiktok;
  const cut = scene.lines[shown] ? shown : Object.keys(scene.lines)[0];
  const titles = new Map(scene.evidence.map(f => [f.source, story.sources[f.source]]));
  return `<article class="beat" data-scene="${esc(scene.id)}">
    <div class="stills" data-still="${cut}">${MOMENTS.map((m, n) =>
      `<button type="button" data-share="${m}" aria-label="Scene ${i + 1}, ${["first", "middle", "last"][n]} picture"><span></span></button>`).join("")}</div>
    <div><h2>${i + 1} <small>${esc(scene.stamp)}</small>${same ? "" :
        Object.keys(CUTS).filter(c => !scene.lines[c]).map(c => `<i class="badge">Not in ${CUTS[c]}</i>`).join("")}</h2>
      ${same ? line(scene, "both", story.shared ? "Line" : "Both cuts") : Object.keys(CUTS).filter(c => scene.lines[c]).map(c => line(scene, c, CUTS[c])).join("")}
      <button class="save" hidden>Save line</button>
      ${scene.concerns.length ? `<ul class="points">${scene.concerns.map(c => `<li>${esc(c)}</li>`).join("")}</ul>` : ""}
      ${scene.invented.length ? `<p class="jokes">On-screen joke: ${scene.invented.map(t => `“${esc(t)}”`).join(" · ")}</p>` : ""}
      <details><summary>What it's based on</summary><p>${esc(scene.basis)}</p>${scene.note ? `<p>${esc(scene.note)}</p>` : ""}
        ${[...titles].map(([n, s]) => `<p>${link(s.url, s.title)}</p>` + scene.evidence.filter(f => f.source === n)
          .map(f => `<p class="fact">“${esc(f.text)}”</p>`).join("")).join("")}</details></div></article>`;
}
function review() {
  clear();
  const [tone, label] = state(story), points = story.scenes.filter(s => s.concerns.length).length;
  main.innerHTML = `<div class="trail"><button class="back">← All stories</button></div>
    <div class="row between mast"><h1>${esc(story.title)}</h1><i class="badge ${tone}">${label}</i></div>
    <div class="review"><div>${story.crowded.length ? `<div class="beat wide"><h2>Crowded pictures</h2>
        <ul class="points">${story.crowded.map(c => `<li>${esc(c)}</li>`).join("")}</ul></div>` : ""}
      ${story.scenes.map(beat).join("")}</div>
    <div class="side">
      <div class="cutcard">${story.shared ? "<h2>YouTube and TikTok</h2>" : `<div class="tabs">${Object.entries(CUTS).map(([c, name]) =>
          `<button data-show="${c}" aria-pressed="${c === shown}">${name}</button>`).join("")}</div>`}
        <p class="length">${story.seconds[shown]} seconds. The limit is ${story.limits[shown].join("–")}.</p>
        <div id="player">${story.rendered ? "" : `<div class="empty">Make the review ${story.shared ? "cut" : "cuts"} to watch this version.</div>`}</div></div>
      <button id="render" ${story.rendered ? "disabled" : ""}>${story.shared ? (story.rendered ? "Review cut is up to date" : "Make review cut") : story.rendered ? "Review cuts are up to date" : "Make review cuts"}</button>
      <button id="approve" class="primary" ${story.approved ? "disabled" : ""}>${story.approved ? "Script and scenes approved" : "Approve script and scenes"}</button>
      <p>${points ? `${points} ${points === 1 ? "scene has a point" : "scenes have points"} to check. ` : ""}An edit clears the approval. The finished cut will need its own.</p>
      <details><summary>Sources</summary>${sourcesList()}</details></div></div>`;
  $("#render").onclick = () => leave() && run(async () => { story = await act("render"); review(); toast(story.shared ? "The cut is ready." : "Both cuts are ready."); }, $("#render"), story.shared ? "Drawing the cut…" : "Drawing both cuts. This takes about a minute…");
  $("#approve").onclick = () => leave() && (!points || confirm(`${points} ${points === 1 ? "scene still has a point" : "scenes still have points"} to check. Approve this version?`)) &&
    run(async () => { story = await act("approve"); review(); toast("Script and scenes approved."); });
  main.querySelectorAll("[data-show]").forEach(b => b.onclick = () => { if (leave()) { shown = b.dataset.show; review(); } });
  main.querySelectorAll("article.beat").forEach(card => {
    const save = $(".save", card);
    card.oninput = () => { save.hidden = [...card.querySelectorAll("textarea")].every(t => t.value.trim() === t.defaultValue.trim()); };
    save.onclick = () => {
      const changed = [...card.querySelectorAll("textarea")].filter(t => t.value.trim() !== t.defaultValue.trim());
      const others = [...main.querySelectorAll("textarea[data-cut]")].some(t => !card.contains(t) && t.value.trim() !== t.defaultValue.trim());
      if (others) return warn(new Error("Save or undo the other changed line first."));
      if (changed.some(t => !t.value.trim()) && !confirm("Remove this scene from that cut?")) return;
      run(async () => {
        for (const t of changed) story = await act("line", {scene_id:card.dataset.scene, cut:t.dataset.cut, text:t.value});
        const y = scrollY;
        review();
        scrollTo(0, y);
        toast("Line saved.");
      }, save, "Checking the new take…");
    };
  });
  watcher = new IntersectionObserver(seen => {
    for (const e of seen) if (e.isIntersecting) { watcher.unobserve(e.target); queue.push(e.target); }
    pump();
  }, {rootMargin:"300px"});
  main.querySelectorAll(".stills button").forEach(b => watcher.observe(b));
  if (story.rendered) play();
}
const leave = () => !unsaved() || confirm("Discard the line you haven't saved?");

async function pump() {
  while (loading < 3 && queue.length) {
    const button = queue.shift(), box = button.parentElement, mine = round;
    loading++;
    act("still", {scene_id:box.parentElement.dataset.scene, cut:box.dataset.still, share:+button.dataset.share}).then(blob => {
      if (mine !== round) return;
      const url = URL.createObjectURL(blob);
      urls.push(url);
      button.innerHTML = `<img src="${url}" alt="">`;
      button.onclick = () => enlarge(url);
    }).catch(error => { if (mine === round) warn(error); }).finally(() => { loading--; pump(); });
  }
}
function enlarge(url) {
  const box = document.createElement("dialog");
  box.className = "big";
  box.innerHTML = `<img src="${url}" alt="Larger picture">`;
  box.onclick = () => box.close();
  box.onclose = () => box.remove();
  document.body.append(box);
  box.showModal();
}
async function play() {
  const mine = round;
  try {
    const url = URL.createObjectURL(await act("cut", {cut:shown}));
    if (mine !== round) return URL.revokeObjectURL(url);
    urls.push(url);
    $("#player").innerHTML = `<video controls playsinline src="${url}"></video>`;
  } catch (error) { if (mine === round) warn(error); }
}

async function open(slug) {
  story = await api("/stories/" + encodeURIComponent(slug));
  story.version ? review() : waiting();
}
function go(slug) {
  history.pushState(null, "", slug ? "/stories#" + encodeURIComponent(slug) : "/stories");
  busy = false;
  route();
}
function route() {
  const key = new URLSearchParams(location.hash.slice(1)).get("key");
  if (key) {  // A new private link can arrive while this page is open.
    sessionStorage.setItem("key", key);
    history.replaceState(null, "", "/stories");
  }
  const slug = decodeURIComponent(location.hash.slice(1));
  scrollTo(0, 0);
  run(() => slug ? open(slug) : list());
}
main.addEventListener("click", e => { if (e.target.closest(".back") && leave()) go(""); });
window.addEventListener("popstate", route);
window.addEventListener("beforeunload", e => { if (unsaved()) { e.preventDefault(); e.returnValue = ""; } });
route();
