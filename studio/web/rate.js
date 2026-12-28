"use strict";
const $ = s => document.querySelector(s);
const main = $("main");
const esc = value => String(value ?? "").replace(/[&<>"']/g, c =>
  ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"})[c]);
const LABELS = {make:"I’d make this", maybe:"Maybe", skip:"Skip"};
let items = [], at = 0, busy = false;

async function api(path, data) {
  const response = await fetch("/api" + path, {
    method: data ? "POST" : "GET", body: JSON.stringify(data),
    headers: {Authorization: "Bearer " + sessionStorage.getItem("key"), "Content-Type": "application/json"}
  });
  const body = await response.json();
  if (!response.ok) throw new Error(body.error);
  return body;
}
async function run(fn) {
  if (busy) return;
  busy = true;
  $("#error").hidden = true;
  try { await fn(); }
  catch (error) { $("#error").hidden = false; $("#error").textContent = error.message; }
  finally { busy = false; }
}
function card() {
  const item = items[at], rated = items.filter(i => i.rating).length;
  main.innerHTML = `<div class="row between"><a href="/">← Shortlist</a><small>${rated} of ${items.length} rated</small></div>
    <progress max="${items.length}" value="${rated}" aria-label="Ideas rated"></progress>
    <article class="idea"><div class="kicker">${esc(item.work)}</div>
      <h1 tabindex="-1">${esc(item.title)}</h1><p>${esc(item.text)}</p></article>
    <div class="choices">${Object.entries(LABELS).map(([key, label], i) =>
      `<button data-rating="${key}" aria-pressed="${item.rating === key}">${label} <small>${i + 1}</small></button>`).join("")}</div>
    <div class="row between"><button id="back" class="back" ${at ? "" : "disabled"}>← Previous</button>
      <small>Would you make a video about this? Keys 1, 2 and 3 work too.</small></div>`;
  main.querySelectorAll("[data-rating]").forEach(b => b.onclick = () => rate(b.dataset.rating));
  $("#back").onclick = () => { at--; card(); };
  $("h1").focus({preventScroll:true});
}
const VERDICTS = {
  consistent: "Scout is consistently finding stories you’d make.",
  good_ideas_not_from_ranking: "Most days had a story you’d make, but Scout’s ranking didn’t clearly beat random ideas.",
  better_but_not_daily: "Scout’s ranking beat random ideas, but too many days had nothing you’d make.",
  not_yet: "Scout isn’t consistently finding stories you’d make yet."
};
function finish(r) {
  main.innerHTML = `<a href="/">← Shortlist</a><h1>${VERDICTS[r.verdict]}</h1>
    <table><tbody>
      <tr><th>Days with a story you’d make in Scout’s top three</th><td>${r.days_with_a_story} of ${r.days}</td></tr>
      <tr><th>Scout’s picks you’d make</th><td>${r.picks_made} of ${r.picks}</td></tr>
      <tr><th>Random ideas you’d make</th><td>${r.random_made} of ${r.random}</td></tr>
      <tr><th>Chance of a gap this big from luck alone</th><td>${r.chance < 0.001 ? "Under 0.1" : Number((r.chance * 100).toFixed(1))}%</td></tr>
    </tbody></table>
    <p>This measures your taste, not an audience. Retention from published videos comes later.</p>
    <h2>What Scout picked</h2>
    <table><tbody>${r.chosen.map(c => `<tr><td>${esc(c.as_of)}</td><td><strong>${esc(c.work)}</strong><br>${esc(c.title)}</td>
      <td>${LABELS[c.rating]}</td></tr>`).join("")}</tbody></table>`;
}
function show(data) {
  items = data.items;
  if (data.results) return finish(data.results);
  const next = items.findIndex((item, i) => i >= at && !item.rating);
  at = next < 0 ? items.findIndex(item => !item.rating) : next;
  card();
}
function rate(rating) {
  run(async () => show(await api("/rate", {item_id:items[at].item_id, rating})));
}
document.addEventListener("keydown", e => {
  const key = Object.keys(LABELS)[+e.key - 1];
  if (key && $(".choices") && !e.metaKey && !e.ctrlKey && !e.altKey && !e.repeat) rate(key);
});
run(async () => show(await api("/evaluation")));
