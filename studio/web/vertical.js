"use strict";

function verticalSummary(v) {
  if (!v) return '<p>Vertical · Full shot · Automatic subtitles</p>';
  const framing = v.framing === "fit" ? "Full shot" : `${v.framing === "fill" ? "Portrait" : "Square"} crop (${v.pan_x/10}%, ${v.pan_y/10}%)`;
  const captions = v.captions === null ? "Automatic subtitles" : `${v.captions.length} custom subtitles`;
  const time = c => `${seconds(c.start_ms)}–${seconds(c.end_ms)} s`;
  return `<details><summary>Vertical · ${framing} · ${captions} · ${v.marks.length} marks${v.diagram ? " · Diagram" : ""}</summary>
    <p>Subtitles at the ${esc(v.position)}</p>
    ${(v.captions || []).map(c => `<p>${time(c)} · ${esc(c.text)}</p>`).join("")}
    ${v.marks.map(m => `<p>${time(m)} · ${esc(m.kind)} · (${m.x/10}%, ${m.y/10}%) → (${m.to_x/10}%, ${m.to_y/10}%)</p>`).join("")}
    ${diagramSummary(v.diagram)}</details>`;
}

const HOLD_MS = 200;  // Keep in step with vertical.py.

// Match the renderer's lettering so the guide shows what a subtitle would cover.
function textWidth(line) {
  return [...line].reduce((n,c) => n + (c.codePointAt(0) >= 0x2e80 || "WM@".includes(c) ? 1 :
    c !== c.toLowerCase() ? .75 : "il .,!:;'".includes(c) ? .32 : .59), 0);
}
function captionSize(text) {
  return Math.min(82, Math.floor(855/Math.max(1,...text.split("\n").map(textWidth))));
}

// The main player and the tools share one render, even if the editor opens
// before the movie is ready. Keep only the current revision in memory.
let portrait;
function releasePortrait() {
  portrait?.controller.abort();
  portrait = null;
}
function portraitFile({episode_id, revision}, file) {
  if (portrait?.episode_id !== episode_id || portrait.revision !== revision) {
    releasePortrait();
    portrait = {episode_id, revision, controller:new AbortController()};
  }
  const cut = portrait;
  return cut[file] ??= api("/vertical", {episode_id, revision, file}, {signal:cut.controller.signal})
    .catch(error => { delete cut[file]; throw error; });
}

// The scene canvas is a quick positioning aid. Only the saved cut contains the
// actual voice, source pixels, lettering and composited animation.
function openVertical(ep, selected, tab, done) {
  const dialog = document.createElement("dialog");
  dialog.className = "vertical";
  dialog.setAttribute("aria-labelledby", "vTitle");
  dialog.innerHTML = `
    <div class="row between v-head">
      <div><div id="vRevision" class="kicker"></div><h2 id="vTitle">Vertical edit</h2></div>
      <button id="vClose">Close</button>
    </div>
    <div class="v-workspace">
      <section class="v-preview">
        <div class="row v-switch">
          <button id="vMovie">Saved cut</button><button id="vLive">Scene layout</button>
        </div>
        <div class="v-frame">
          <video id="vPlayer" controls playsinline aria-label="Saved vertical cut"></video>
          <canvas id="vCanvas" hidden width="540" height="960" aria-label="Scene layout"></canvas>
        </div>
        <div class="v-controls" hidden>
          <button id="vPlay">Play</button>
          <input id="vTime" aria-label="Scene time" type="range" min="0" step="1" value="0">
          <small id="vClock"></small>
        </div>
        <div id="vDownloads" class="row">
          <a id="vMP4" hidden>Download MP4</a><a id="vSRT" hidden>Download SRT</a>
        </div>
        <p id="vStatus" role="status"></p>
      </section>
      <section class="v-panel" hidden>
        <label>Scene<select id="vScene"></select></label>
        <div class="row between v-limits"><small id="vLength"></small><button class="back" id="vSeek">Go to start</button></div>
        <p id="vShort" class="waiting" hidden></p>
        <div class="v-switch row">
          <button data-tab="Framing">Framing</button>
          <button data-tab="Subtitles">Subtitles</button>
          <button data-tab="Annotations">Annotations</button>
          <button data-tab="Diagram">Diagram</button>
        </div>
        <div id="vTools"></div>
        <div class="v-actions">
          <p id="vProblem" role="alert"></p>
          <div class="row between"><button id="vUndo">Discard edits</button>
            <button class="primary" id="vSave">Save &amp; preview</button></div>
        </div>
      </section>
    </div>`;
  document.body.append(dialog);
  const find = s => dialog.querySelector(s), tools = find("#vTools"), menu = find("#vScene");
  const movie = find("#vPlayer"), canvas = find("#vCanvas"), ctx = canvas.getContext("2d");
  const status = find("#vStatus"), error = find("#vProblem"), scrub = find("#vTime");
  const source = document.createElement("video");
  source.muted = source.playsInline = true;
  const files = new Map();
  let index = ep.scenes.indexOf(selected), timeline, timing, fields, captions;
  let saving = false, placing, request, frame, current = 0, playing = false;
  let renderStatus;
  const initialRevision = ep.revision;
  const duration = () => timing.duration_ms;
  const card = () => duration() - timing.shot_ms > HOLD_MS && current >= timing.shot_ms;

  function replaceFile(key, blob) {
    if (files.has(key)) URL.revokeObjectURL(files.get(key));
    files.delete(key);
    if (blob) files.set(key, URL.createObjectURL(blob));
    return files.get(key);
  }
  function download(id, blob, ext) {
    const a = find(id);
    a.href = replaceFile(id, blob);
    a.download = `Scout-${ep.episode_id.slice(0, 8)}-r${ep.revision}.${ext}`;
    a.hidden = false;
  }
  function discard() {
    return !dirty || confirm("Discard this scene’s unsaved vertical edits?");
  }
  function close() {
    if (!saving && discard()) dialog.close();
  }
  dialog.oncancel = e => { e.preventDefault(); close(); };
  find("#vClose").onclick = close;
  dialog.onclose = () => {
    dirty = false;
    request?.abort();
    pause();
    movie.pause();
    for (const url of files.values()) URL.revokeObjectURL(url);
    dialog.remove();
    if (ep.revision !== initialRevision || selected !== ep.scenes[index]) done(ep, ep.scenes[index]);
  };

  async function load() {
    request?.abort();
    request = new AbortController();
    const {signal} = request;
    find("#vRevision").textContent = `Private draft · Rev ${ep.revision}`;
    find(".v-panel").hidden = true;
    canvas.hidden = find(".v-controls").hidden = true;
    movie.hidden = false;
    find("#vMovie").disabled = find("#vLive").disabled = true;
    movie.removeAttribute("src");
    movie.load();
    for (const key of ["#vMP4","#vSRT"]) {
      find(key).hidden = true;
      replaceFile(key);
    }
    status.textContent = renderStatus = "Measuring narration and subtitle timings…";
    try {
      const result = await portraitFile(ep, "timeline");
      if (signal.aborted) return;
      timeline = result;
      download("#vSRT", new Blob([result.srt], {type:"application/x-subrip;charset=utf-8"}), "srt");
      find(".v-panel").hidden = false;
      find("#vLive").disabled = false;
      selectScene(index);
      renderStatus = "Rendering the saved cut with narration…";
      showLayout(true);
      const video = await portraitFile(ep, "video");
      if (signal.aborted) return;
      download("#vMP4", video, "mp4");
      movie.onloadedmetadata = () => {
        if (signal.aborted) return;
        find("#vMovie").disabled = false;
        renderStatus = "";
        if (!dirty && !playing && !placing) showLayout(false);
        else layoutStatus();
      };
      movie.onerror = () => {
        if (movie.hasAttribute("src")) status.textContent = renderStatus = "The saved MP4 could not play in this browser.";
      };
      movie.src = files.get("#vMP4");
    } catch (e) {
      if (!signal.aborted) status.textContent = renderStatus = e.message;
    }
  }
  function layoutStatus() {
    if (placing && !canvas.hidden)
      status.textContent = "Tap the picture to position the " + (placing.prefix ? "end" : "start") + " of the " + placing.noun + ".";
    else if (renderStatus) status.textContent = renderStatus;
    else status.textContent = canvas.hidden ? `Saved draft · ${seconds(timeline.duration_ms)} s with narration`
      : "Silent layout guide · Watch the saved cut to check timing and detail.";
  }
  function showLayout(live) {
    pause();
    movie.pause();
    movie.hidden = live;
    canvas.hidden = find(".v-controls").hidden = !live;
    find("#vMovie").setAttribute("aria-pressed", String(!live));
    find("#vLive").setAttribute("aria-pressed", String(live));
    layoutStatus();
    seek(current);
  }
  find("#vMovie").onclick = () => showLayout(false);
  find("#vLive").onclick = () => showLayout(true);

  function selectScene(i) {
    pause();
    movie.pause();
    index = i;
    menu.value = String(i);
    const s = ep.scenes[i];
    timing = timeline.scenes[i];
    // The timeline returns the diagram already stretched to this scene's current length.
    fields = structuredClone({framing:"fit",pan_x:500,pan_y:500,position:"bottom",captions:null,marks:[],label:null,
      ...s.vertical, diagram:timing.diagram});
    captions = structuredClone(timing.captions);
    scrub.max = duration();
    find("#vLength").textContent = `Shot ${seconds(timing.shot_ms)} s · Scene ${seconds(duration())} s`;
    source.pause();
    source.removeAttribute("src");
    source.load();
    replaceFile("source");
    const {signal} = request;
    api("/" + ep.episode_id + "/" + s.visual.asset_id, undefined, {signal}).then(blob => {
      if (!signal.aborted && ep.scenes[index] === s) source.src = replaceFile("source", blob);
    }).catch(e => { if (!signal.aborted && ep.scenes[index] === s) error.textContent = e.message; });
    current = 0;
    refreshTools();
    changed(false);
    seek(0);
  }
  menu.innerHTML = ep.scenes.map((s,i) => `<option value="${i}">${num(i+1)} · ${esc(s.label)}</option>`).join("");
  menu.onchange = () => {
    if (discard()) selectScene(+menu.value);
    else menu.value = String(index);
  };
  find("#vSeek").onclick = () => { pause(); movie.pause(); seek(0); };
  find("#vUndo").onclick = () => { if (discard()) selectScene(index); };
  function changed(value = true) {
    dirty = value;
    find("#vRevision").textContent = `Private draft · Rev ${ep.revision}` + (dirty ? " · Unsaved edits" : "");
    error.textContent = "";
    find("#vSave").disabled = find("#vUndo").disabled = !dirty;
    const short = duration() - timing.shot_ms, d = fields.diagram;
    find("#vShort").hidden = short <= HOLD_MS || !!d && d.start_ms <= timing.shot_ms && d.end_ms === duration();
    find("#vShort").textContent = `Footage ends ${seconds(short)} s early. A commentary card covers the rest${d ? "." : ", or add a diagram."}`;
    if (dirty && canvas.hidden) showLayout(true);
    draw();
  }

  function draw() {
    if (!timing || canvas.hidden) return;
    const {width:w, height:h} = canvas;
    if (!card() && source.seeking && source.readyState < 2) return;
    ctx.fillStyle = "#10191e";
    ctx.fillRect(0,0,w,h);
    ctx.textAlign = "center";
    ctx.fillStyle = "#fff8ef";
    if (fields.framing === "fit" && fields.position === "bottom") {
      ctx.font = "italic 24px Georgia, serif";
      ctx.fillText(fields.label || ep.work.split(" · ")[0].slice(0,55),w/2,144,w*.8);
      ctx.fillStyle = "#ffcd38";
      ctx.fillRect(w/2-24,171,48,3);
      ctx.fillStyle = "#fff8ef";
    }
    ctx.font = "italic 27px Georgia, serif";
    if (card()) {
      ctx.fillText("Commentary",w/2,422);
      ctx.fillStyle = "#ffcd38";
      ctx.fillRect(145,459,250*(current-timing.shot_ms)/(duration()-timing.shot_ms),4);
      ctx.fillStyle = "#fff8ef";
    }
    else if (source.readyState >= 2 && source.videoWidth && source.videoHeight) {
      const sw = source.videoWidth, sh = source.videoHeight;
      const fill = fields.framing === "fill", side = Math.min(sw,sh);
      const scale = fill ? Math.max(w/sw,h/sh) : Math.min(w/sw,w/sh);
      const x = (w-sw*scale)*(fill ? fields.pan_x/1000 : .5);
      const y = fill ? (h-sh*scale)*fields.pan_y/1000 : 405-sh*scale/2;
      if (fields.framing === "square") {
        ctx.drawImage(source,(sw-side)*fields.pan_x/1000,(sh-side)*fields.pan_y/1000,side,side,0,405-w/2,w,w);
      } else ctx.drawImage(source,x,y,sw*scale,sh*scale);
    } else ctx.fillText("Loading clip…",w/2,h*.42);
    if (fields.label && fields.framing !== "fit") {
      const y = fields.framing === "square" ? 173 : 144;
      ctx.font = "bold 28px Arial, sans-serif";
      ctx.lineWidth = 5;
      ctx.strokeStyle = "#101413";
      ctx.fillStyle = "#fff8ef";
      ctx.strokeText(fields.label,w/2,y,w*.8);
      ctx.fillText(fields.label,w/2,y,w*.8);
    }
    const active = c => c && c.start_ms <= current && current < c.end_ms;
    const mark = fields.marks.find(active);
    if (mark) drawMark(mark);
    if (active(fields.diagram)) drawDiagram(ctx,fields.diagram,current,duration(),fields.position === "top");
    const cap = captions.find(active);
    if (cap) {
      const lines = cap.text.split("\n").slice(0,2);
      const size = captionSize(cap.text)/2;
      ctx.font = `bold ${size*.87}px Arial, sans-serif`;
      ctx.lineWidth = 5;
      ctx.strokeStyle = "#101413";
      ctx.fillStyle = "#fff8ef";
      ctx.textAlign = "center";
      lines.forEach((t,i) => {
        const y = (fields.position !== "top" ? 745 : active(fields.diagram) ? 95 : 161) + size*.3 + (i-(lines.length-1)/2)*size;
        ctx.strokeText(t,264,y);
        ctx.fillText(t,264,y);
      });
    }
  }
  function drawMark(m) {
    const {width:w, height:h} = canvas;
    const p = (current-m.start_ms)/(m.end_ms-m.start_ms);
    const x = w*(m.x+(m.to_x-m.x)*p)/1000, y = h*(m.y+(m.to_y-m.y)*p)/1000;
    ctx.beginPath();
    if (m.kind === "ring") ctx.arc(x,y,36,0,Math.PI*2);
    else {
      const dx = Math.min(m.x,m.to_x)*w/1000 < 77 ? -1 : 1;
      const dy = Math.min(m.y,m.to_y)*h/1000 < 77 ? -1 : 1;
      ctx.moveTo(x-70*dx,y-70*dy); ctx.lineTo(x,y);
      ctx.lineTo(x-34*dx,y-4*dy); ctx.moveTo(x,y); ctx.lineTo(x-4*dx,y-34*dy);
    }
    ctx.lineJoin = ctx.lineCap = "round";
    ctx.lineWidth = 11; ctx.strokeStyle = "#181717"; ctx.stroke();
    ctx.lineWidth = 6; ctx.strokeStyle = "#ffcd38"; ctx.stroke();
  }

  function seek(ms) {
    current = Math.max(0,Math.min(ms || 0, duration()-1));
    scrub.value = current;
    find("#vClock").textContent = `${seconds(current)} s`;
    if (!movie.hidden && movie.readyState) movie.currentTime = (timing.start_ms+current)/1000;
    if (!playing || !source.seeking) syncSource();
  }
  function syncSource() {
    if (source.readyState && !card()) {
      const target = (ep.scenes[index].source_in_ms+Math.min(current,timing.shot_ms-1))/1000;
      if (Math.abs(source.currentTime-target) > 0.001) source.currentTime = target;
    }
    draw();
  }
  function pause() {
    playing = false;
    cancelAnimationFrame(frame);
    find("#vPlay").textContent = "Play";
  }
  source.onloadedmetadata = syncSource;
  source.onseeked = source.onloadeddata = draw;
  source.onerror = () => { if (source.hasAttribute("src")) error.textContent = "The silent clip could not be decoded."; };
  scrub.oninput = () => { pause(); seek(+scrub.value); };
  find("#vPlay").onclick = () => {
    if (playing) return pause();
    playing = true;
    find("#vPlay").textContent = "Pause";
    const start = performance.now() - (current >= duration()-1 ? 0 : current);
    function advance(now) {
      const ms = Math.round(now-start);
      seek(ms);
      if (ms >= duration()-1) pause();
      else frame = requestAnimationFrame(advance);
    }
    frame = requestAnimationFrame(advance);
  };

  function choice(key, options) {
    return `<div class="v-switch row">${Object.entries(options).map(([value,label]) =>
      `<button data-choice="${key}" value="${value}" aria-pressed="${fields[key] === value}">${label}</button>`).join("")}</div>`;
  }
  function cueCard(c, i, isMark, limit) {
    const time = (key, label) => `<label>${label} (s)<input data-time="${key}" type="number" min="0" max="${seconds(limit)}" step="0.001" value="${seconds(c[key])}" required></label>`;
    const point = (prefix, label) => `<div class="row v-point">
      <button data-point="${prefix}" aria-pressed="false">Place ${label}</button>
      ${["x","y"].map(k => `<label>${k.toUpperCase()} %<input type="number" data-axis="${prefix+k}" min="0" max="100" step="0.1" value="${c[prefix+k]/10}" required></label>`).join("")}</div>`;
    return `<section class="v-cue">
      <div class="row between">
        <button class="back" data-seek>▶ ${isMark ? (c.kind === "ring" ? "Ring" : "Arrow") : "Subtitle"} ${num(i+1)}</button>
        <button class="back" data-remove>Remove</button>
      </div>
      <div class="row">${time("start_ms","Start")}${time("end_ms","End")}</div>
      ${isMark ? point("","start")+point("to_","end") :
        `<textarea aria-label="Subtitle ${i+1}" rows="2" required>${esc(c.text)}</textarea>`}
    </section>`;
  }
  function refreshTools() {
    placing = null;
    canvas.classList.remove("placing");
    layoutStatus();
    dialog.querySelectorAll("[data-tab]").forEach(b => b.setAttribute("aria-pressed",String(b.dataset.tab === tab)));
    if (tab === "Diagram") {
      return diagramTools(tools,fields,{line:ep.scenes[index].narration, sceneMs:duration(), shotMs:timing.shot_ms,
        dropped:ep.scenes[index].vertical?.diagram && !timing.diagram, changed, refresh:refreshTools, place,
        problem:text => { error.textContent = text; }, seek:ms => { pause(); showLayout(true); seek(ms); }});
    }
    const marks = tab === "Annotations";
    const limit = marks ? timing.shot_ms : duration(), cues = marks ? fields.marks : captions;
    if (tab === "Framing") {
      tools.innerHTML = `<h3>Picture</h3>
        ${choice("framing",{fit:"Full shot",square:"Square crop",fill:"Portrait crop"})}
        ${fields.framing === "fit" ? "<p>Keep the entire frame visible in a centered panel.</p>" :
          `<p>Pan along the cropped edges and check the whole shot for lost detail.</p>
          ${["x","y"].map(k => `<label>${k === "x" ? "Horizontal" : "Vertical"} pan
            <output>${fields["pan_"+k]/10}%</output>
            <input type="range" min="0" max="1000" data-pan="pan_${k}" value="${fields["pan_"+k]}"></label>`).join("")}`}
        <h3>Subtitle position</h3>${choice("position",{bottom:"Bottom",top:"Top"})}
        <p>Check that subtitles leave the clue visible and clear of platform controls.</p>
        <h3>Audio</h3><p>${esc(ep.scenes[index].narration || "Original episode audio")}</p>`;
      tools.querySelectorAll("[data-pan]").forEach(input => input.oninput = () => {
        fields[input.dataset.pan] = +input.value;
        input.previousElementSibling.textContent = (+input.value/10) + "%";
        changed();
      });
      tools.querySelectorAll("[data-choice]").forEach(b => b.onclick = () => {
        fields[b.dataset.choice] = b.value;
        changed(); refreshTools();
      });
      return;
    }
    tools.innerHTML = marks ? `<p>Place the start and end of each mark on the scene layout. Marks follow a straight path. Times start at the cut.</p>
      <div class="row"><button data-add="ring">+ Ring</button><button data-add="arrow">+ Arrow</button></div>` :
      `<p>Use up to two lines of 30 characters each. Enter times from the start of this scene.</p>
       <div class="row"><button data-add="subtitle">+ Subtitle</button><button class="back" id="vAuto">Reset to auto</button></div>`;
    tools.insertAdjacentHTML("beforeend",cues.map((c,i)=>cueCard(c,i,marks,limit)).join(""));
    function editCue() {
      if (!marks) fields.captions = captions;
      changed();
    }
    if (!marks) find("#vAuto").onclick = () => {
      captions = structuredClone(timing.auto_captions);
      fields.captions = null;
      changed(); refreshTools();
    };
    tools.querySelectorAll("[data-add]").forEach(b => {
      b.disabled = cues.length >= (marks ? 12 : 100);
      b.onclick = () => {
        let cursor = 0, start, end;
        for (const next of [...cues, {start_ms:limit}]) {
          if (next.start_ms-cursor >= Math.min(limit,50)) {
            start = cursor;
            end = Math.min(start+(marks ? 1000 : 1800),next.start_ms);
            break;
          }
          cursor = next.end_ms;
        }
        if (start == null) {
          error.textContent = "Shorten an existing cue to make room for another.";
          return;
        }
        const c = {start_ms:start,end_ms:end,...(marks ?
          {kind:b.dataset.add,x:500,y:420,to_x:500,to_y:420} : {text:""})};
        cues.push(c);
        cues.sort((a,b)=>a.start_ms-b.start_ms);
        editCue(); refreshTools();
        const card = tools.querySelectorAll(".v-cue")[cues.indexOf(c)];
        pause(); seek(start);
        card.scrollIntoView({block:"nearest"});
        if (marks) card.querySelector("[data-point]").click();
        else card.querySelector("textarea").focus();
      };
    });
    tools.querySelectorAll(".v-cue").forEach((card,i) => {
      const c = cues[i];
      card.querySelector("[data-seek]").onclick = () => {
        pause(); movie.pause(); seek(c.start_ms);
      };
      card.querySelector("[data-remove]").onclick = () => {
        cues.splice(i,1);
        editCue(); refreshTools();
      };
      card.querySelectorAll("[data-time]").forEach(input => input.oninput = () => {
        c[input.dataset.time] = Math.round(input.valueAsNumber*1000);
        pause(); editCue(); seek(input.dataset.time === "start_ms" ? c.start_ms : c.end_ms-1);
      });
      card.querySelectorAll("[data-axis]").forEach(input => input.oninput = () => {
        c[input.dataset.axis] = Math.round(input.valueAsNumber*10);
        pause(); editCue(); seek(input.dataset.axis.startsWith("to_") ? c.end_ms-1 : c.start_ms);
      });
      card.querySelectorAll("[data-point]").forEach(b => b.onclick = () => {
        const prefix = b.dataset.point;
        place(b,{noun:"mark", prefix, at:prefix ? c.end_ms-1 : c.start_ms, card, item:c,
          point:(x,y) => [Math.round(x*1000),Math.round(y*1000)]});
      });
      if (!marks) {
        const text = card.querySelector("textarea");
        text.oninput = () => { c.text = text.value; pause(); editCue(); seek(c.start_ms); };
      }
    });
  }

  function place(button, target) {
    showLayout(true);
    seek(target.at);
    tools.querySelectorAll("[data-point]").forEach(x=>x.setAttribute("aria-pressed","false"));
    placing = placing?.button === button ? null : {button, ...target};
    button.setAttribute("aria-pressed",String(!!placing));
    canvas.classList.toggle("placing",!!placing);
    layoutStatus();
  }
  canvas.onclick = e => {
    if (!placing) return;
    const {button,card,item:c,prefix,point} = placing;
    const box = canvas.getBoundingClientRect();
    const stationary = c.x === c.to_x && c.y === c.to_y;
    [c[prefix+"x"],c[prefix+"y"]] = point((e.clientX-box.left)/box.width,(e.clientY-box.top)/box.height);
    if (!prefix && stationary) { c.to_x = c.x; c.to_y = c.y; }
    card.querySelectorAll("[data-axis]").forEach(input=>input.value=c[input.dataset.axis]/10);
    button.click();
    changed();
  };
  dialog.querySelectorAll("[data-tab]").forEach(b => b.onclick = () => {
    tab = b.dataset.tab;
    refreshTools();
    tools.scrollTop = 0;
  });

  function check(cues, limit) {
    let prev = 0;
    for (const [i,c] of cues.entries()) {
      const label = (c.kind ? "Annotation " : "Subtitle ") + (i+1);
      if (!Number.isInteger(c.start_ms) || !Number.isInteger(c.end_ms) || c.start_ms < prev ||
          c.end_ms > limit || c.end_ms-c.start_ms < Math.min(limit,50))
        throw Error(`${label} needs at least 0.05 s within 0–${seconds(limit)} s, in order without overlap.`);
      if (c.kind) {
        if ([c.x,c.y,c.to_x,c.to_y].some(n=>!Number.isInteger(n) || n<0 || n>1000))
          throw Error(label+" needs positions between 0% and 100%.");
      } else {
        const lines = c.text.split("\n");
        if (lines.length > 2 || lines.some(s => !s.trim() || [...s].length > 30))
          throw Error(label+" needs one or two nonempty lines, each up to 30 characters.");
      }
      prev = c.end_ms;
    }
  }
  find("#vSave").onclick = async () => {
    if (saving || !dirty) return;
    try {
      if (fields.captions) check(fields.captions, duration());
      check(fields.marks, timing.shot_ms);
      saving = true;
      dialog.inert = true;
      error.textContent = "";
      find("#vSave").textContent = "Saving…";
      ep = await api("/change",{episode_id:ep.episode_id,revision:ep.revision,
        approval_id:ep.approval?.approval_id ?? null,scene_id:ep.scenes[index].scene_id,action:"compose",fields});
      dirty = false;
      pause();
      load();
    } catch (e) { error.textContent = e.message; }
    finally {
      dialog.inert = saving = false;
      find("#vSave").textContent = "Save & preview";
    }
  };
  dialog.showModal();
  load();
}
