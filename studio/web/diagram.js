"use strict";

// Limits, layout and motion mirror studio/diagram.py. The saved cut is the final word on both.
const DIAGRAM = {
  minMs:1000, fadeMs:180, clear:72, top:270, size:1080,
  limits:{map:[1,8,16], timeline:[2,6,26]},
  half:{person:66, object:48, place:100},
  ink:"#10191e", navy:"#173340", line:"#2f5865", cream:"#fff8ef", gold:"#ffcd38", sea:"#89bac1",
};

function diagramSummary(d) {
  if (!d) return "";
  const time = ms => seconds(ms) + " s";
  return `<p>Diagram · ${d.kind === "map" ? "Map" : "Timeline"} · ${esc(d.title)} · ${time(d.start_ms)}–${time(d.end_ms)}<br>
    ${d.items.map(i => `${time(i.at_ms)} ${esc(i.label)}${i.accent ? " (highlighted)" : ""}`).join(" · ")}</p>`;
}

// Plan coordinates, 0 to 1000 each way, to canvas pixels at 1080 × 1920, and back from a tap.
function diagramPlace(shape, x, y) {
  const cx = 90 + Math.floor(900*x/1000), cy = DIAGRAM.top + 110 + Math.floor(800*y/1000);
  return shape === "place" ? [Math.min(900,Math.max(180,cx)), cy] : [cx, cy];
}
function diagramPoint(px, py) {
  const inside = n => Math.max(0,Math.min(1000,Math.round(n)));
  return [inside((px*1080-90)/.9), inside((py*1920-DIAGRAM.top-110)/.8)];
}

function diagramOff(item) {
  return item.at_ms+Math.min(250,Math.floor((item.done_ms-item.at_ms)/4));
}

function drawDiagram(ctx, d, ms, sceneMs, topCaptions) {
  const {top, size, half, ink, navy, line, cream, gold, sea} = DIAGRAM;
  const share = (a, b) => b > a ? Math.max(0,Math.min(1,(ms-a)/(b-a))) : ms >= a ? 1 : 0;
  const edge = Math.min(d.start_ms ? share(d.start_ms,d.start_ms+DIAGRAM.fadeMs) : 1,
    d.end_ms < sceneMs ? 1-share(d.end_ms-DIAGRAM.fadeMs,d.end_ms) : 1);
  const fitted = (text, max, room) => {
    const type = Math.min(max,Math.floor(room/Math.max(1,textWidth(text))));
    return [type, Math.round(textWidth(text)*type/2)];
  };
  const pop = at => {
    const t = ms-at;
    return t < 150 ? .5+.62*t/150 : t < 250 ? 1.12-.12*(t-150)/100 : 1;
  };
  function layer(alpha, x, y, scale, paint) {
    ctx.save();
    ctx.globalAlpha = edge*alpha;
    ctx.translate(x,y);
    ctx.scale(scale,scale);
    ctx.beginPath();
    paint();
    ctx.restore();
  }
  function write(text, x, y, type, colour, {alpha = 1, align = "center", font = "bold", family = "Arial, sans-serif", keyline = 8} = {}) {
    layer(alpha,x,y,1,() => {
      ctx.font = `${font} ${type*.87}px ${family}`;
      ctx.textAlign = align;
      ctx.textBaseline = "middle";
      ctx.lineWidth = keyline;
      ctx.lineJoin = "round";
      ctx.strokeStyle = ink;
      if (keyline) ctx.strokeText(text,0,0);
      ctx.fillStyle = colour;
      ctx.fillText(text,0,0);
    });
  }
  function pulse(at, x, y, radius = 60, growth = 2.1) {
    const end = Math.min(at+700,d.end_ms);
    if (end-at < 200 || ms < at || ms >= end) return;
    const p = share(at,end);
    layer(1-p,x,y,1+(growth-1)*p,() => {
      ctx.arc(0,0,radius+3,0,Math.PI*2);
      ctx.lineWidth = 6;
      ctx.strokeStyle = gold;
      ctx.stroke();
    });
  }
  ctx.save();
  ctx.scale(ctx.canvas.width/1080,ctx.canvas.height/1920);
  layer(1,0,0,1,() => {
    ctx.fillStyle = ink;
    ctx.fillRect(0,0,1080,1920);
    const gap = topCaptions ? 40 : 0;
    ctx.fillStyle = navy;
    ctx.fillRect(0,top+gap,size,size-gap);
    ctx.fillStyle = line;
    for (let y = 88; y < size-28; y += 60) for (let x = 28; x < size-28; x += 60) ctx.fillRect(x,top+y,4,4);
  });

  const shown = d.items.filter(i => ms >= i.at_ms);
  if (d.kind === "timeline") {
    const step = Math.floor(size/d.items.length);
    d.items.forEach((item,i) => {
      if (ms < item.at_ms) return;
      const y = top+Math.floor(step/2)+step*i, colour = item.accent ? gold : cream;
      if (i) layer(1,186,y-step+44,1,() => {
        ctx.fillStyle = sea;
        ctx.fillRect(0,0,8,(step-88)*share(item.at_ms,item.at_ms+260));
      });
      layer(share(item.at_ms,item.at_ms+90),190,y,pop(item.at_ms),() => {
        ctx.arc(0,0,item.accent ? 28 : 20,0,Math.PI*2);
        ctx.fillStyle = colour;
        ctx.fill();
      });
      write(item.label,270,y,fitted(item.label,62,700)[0],colour,{alpha:share(item.at_ms,item.at_ms+200),align:"left"});
      if (item.accent) pulse(item.at_ms+250,190,y,36,1.8);
    });
  } else {
    const pieces = shown.map(item => {
      const a = diagramPlace(item.shape,item.x,item.y), b = diagramPlace(item.shape,item.to_x,item.to_y);
      const moves = a[0] !== b[0] || a[1] !== b[1];
      const off = diagramOff(item);
      const p = moves ? share(off,item.done_ms) : 0;
      return {...item, a, b, moves, off, p, cx:a[0]+(b[0]-a[0])*p, cy:a[1]+(b[1]-a[1])*p,
        colour:item.accent ? gold : item.shape === "person" ? cream : sea};
    });
    for (const i of pieces) if (i.shape === "place") layer(share(i.at_ms,i.at_ms+160),i.cx,i.cy,1,() => {
      ctx.roundRect(-150,-100,300,200,26);
      ctx.fillStyle = "#1f4653";
      ctx.strokeStyle = i.colour;
      ctx.lineWidth = 10;
      ctx.stroke();
      ctx.fill();
    });
    for (const i of pieces) {
      const distance = Math.hypot(i.b[0]-i.a[0],i.b[1]-i.a[1]), count = i.moves ? Math.floor(distance/38) : 0;
      for (let k = 0; k < count; k++) if (i.p >= k/count+DIAGRAM.clear/distance)
        layer(1,i.a[0]+(i.b[0]-i.a[0])*k/count,i.a[1]+(i.b[1]-i.a[1])*k/count,1,() => {
          ctx.arc(0,0,5,0,Math.PI*2);
          ctx.fillStyle = i.colour;
          ctx.fill();
        });
      if (i.accent && i.shape !== "place") pulse(i.moves ? i.done_ms : i.off,...i.b);
    }
    for (const i of pieces) if (i.shape !== "place") layer(share(i.at_ms,i.at_ms+90),i.cx,i.cy,pop(i.at_ms),() => {
      if (i.shape === "object") { ctx.moveTo(0,-48); ctx.lineTo(48,0); ctx.lineTo(0,48); ctx.lineTo(-48,0); ctx.closePath(); }
      else {
        ctx.arc(0,-35,31,0,Math.PI*2);
        ctx.moveTo(-54,66);
        ctx.bezierCurveTo(-54,26,-34,8,0,8);
        ctx.bezierCurveTo(34,8,54,26,54,66);
        ctx.closePath();
      }
      ctx.lineJoin = "round";
      ctx.lineWidth = 10;
      ctx.strokeStyle = ink;
      ctx.stroke();
      ctx.fillStyle = i.colour;
      ctx.fill();
    });
    for (const i of pieces) {
      const room = i.shape === "place", [type,wide] = fitted(i.label,room ? 44 : 48,room ? 260 : 340);
      const inside = x => Math.min(1056-wide,Math.max(24+wide,x));
      write(i.label,inside(i.a[0])+(inside(i.b[0])-inside(i.a[0]))*i.p,i.cy+(room ? 40-half.place : half[i.shape]+38),
        type,i.accent ? gold : cream,{alpha:share(i.at_ms,i.at_ms+160)});
    }
  }
  const named = d.start_ms ? share(d.start_ms+DIAGRAM.fadeMs,d.start_ms+DIAGRAM.fadeMs+120) : 1;
  ctx.letterSpacing = "7px";
  write("ILLUSTRATION",540,topCaptions ? 1424 : 118,40,sea,{alpha:named,keyline:0});
  ctx.letterSpacing = "0px";
  write(d.title,540,topCaptions ? 1502 : 196,fitted(d.title,64,900)[0],cream,{alpha:named,font:"italic",family:"Georgia, serif",keyline:0});
  ctx.restore();
}

function newDiagram(kind, line, sceneMs, shotMs) {
  const least = Math.min(1000,Math.floor(shotMs/2));
  // Fill the time after the footage ends. Otherwise show the shot first, then explain it.
  const start = sceneMs-shotMs >= DIAGRAM.minMs ? shotMs : Math.max(least,Math.round(sceneMs*.4));
  if (sceneMs-start < DIAGRAM.minMs) return null;
  const at = p => Math.round(start+(sceneMs-start)*p);
  // Names in the middle of a sentence are usually characters.
  const names = [...new Set([...line.matchAll(/[a-z,’']\s+([A-Z][a-z]{2,14})\b/g)].map(m => m[1]))];
  const items = kind === "map" ? [
    {label:names[0] || "Person",shape:"person",accent:true,at_ms:start,done_ms:at(.7),x:150,y:850,to_x:700,to_y:300},
    {label:names[1] || "Object",shape:names[1] ? "person" : "object",accent:false,at_ms:at(.12),done_ms:at(.3),x:880,y:120,to_x:880,to_y:120},
  ] : ["Before","This shot","After"].map((label,i) => ({label,accent:i === 1,at_ms:at(i*.3)}));
  return {kind,title:kind === "map" ? "Where everyone is" : "How it could have gone",
    span_ms:sceneMs,start_ms:start,end_ms:sceneMs,items};
}

// ui supplies the open scene and the shared preview controls from the vertical editor.
function diagramTools(tools, fields, ui) {
  const d = fields.diagram;
  const button = (attrs, label, on) => `<button ${attrs} aria-pressed="${on}">${label}</button>`;
  if (!d) {
    tools.innerHTML = `<p>${ui.dropped ? "The saved diagram no longer fits this scene. Use a longer line or trim, or save to remove it." :
      "Explain a theory with an original drawing. It covers the picture for part of the scene and is always marked as an illustration."}</p>
      <div class="row"><button data-new="map">+ Map</button><button data-new="timeline">+ Timeline</button></div>
      <p>A map moves people and objects around a plan. A timeline reveals moments in order.</p>`;
    tools.querySelectorAll("[data-new]").forEach(b => b.onclick = () => {
      const made = newDiagram(b.dataset.new,ui.line,ui.sceneMs,ui.shotMs);
      if (!made) return ui.problem("This scene is too short for a diagram. Use a longer line or trim.");
      fields.diagram = made;
      ui.changed(); ui.refresh(); ui.seek(made.end_ms-1);
    });
    return;
  }
  const map = d.kind === "map", [fewest,most,longest] = DIAGRAM.limits[d.kind], noun = map ? "Piece" : "Moment";
  const time = (key, label, value) => `<label>${label} (s)<input data-${key} type="number" min="0" max="${seconds(ui.sceneMs)}" step="0.001" value="${seconds(value)}" required></label>`;
  const point = (i, prefix, label) => `<div class="row v-point">
    ${button(`data-point="${prefix}"`,"Place "+label,false)}
    ${["x","y"].map(k => `<label>${k.toUpperCase()} %<input type="number" data-axis="${prefix+k}" min="0" max="100" step="0.1" value="${i[prefix+k]/10}" required></label>`).join("")}</div>`;
  tools.innerHTML = `
    <label>Title<input id="vTitleText" maxlength="36" value="${esc(d.title)}" required></label>
    <div class="row">${time("window=start_ms","Shows from",d.start_ms)}${time("window=end_ms","Until",d.end_ms)}</div>
    <p>Subtitles stay on top. Keep at least ${seconds(Math.min(1000,Math.floor(ui.shotMs/2)))} s of the real shot in view.</p>
    ${d.items.map((item,i) => `<section class="v-cue" data-item="${i}">
      <div class="row between"><button class="back" data-seek>▶ ${noun} ${num(i+1)}</button>
        <button class="back" data-remove ${d.items.length <= fewest ? "disabled" : ""}>Remove</button></div>
      <label>Label<input data-label maxlength="${longest}" value="${esc(item.label)}" required></label>
      <div class="row">${map ? `<label>Shape<select data-shape>${["person","object","place"].map(s =>
        `<option value="${s}" ${s === item.shape ? "selected" : ""}>${s[0].toUpperCase()+s.slice(1)}</option>`).join("")}</select></label>` : ""}
        <label class="check"><input type="checkbox" data-accent ${item.accent ? "checked" : ""}>Highlight</label></div>
      <div class="row">${time("time=at_ms","Appears",item.at_ms)}${map ? time("time=done_ms","Arrives",item.done_ms) : ""}</div>
      ${map ? point(item,"","start")+point(item,"to_","end") : ""}
    </section>`).join("")}
    <div class="row between"><button id="vAddItem" ${d.items.length >= most ? "disabled" : ""}>+ ${noun}</button>
      <button class="back" id="vDropDiagram" data-remove>Remove diagram</button></div>`;
  const find = s => tools.querySelector(s);
  const settled = item => Math.min(d.end_ms-1,item.at_ms+400);
  find("#vTitleText").oninput = e => { d.title = e.target.value; ui.changed(); };
  find("#vDropDiagram").onclick = () => { fields.diagram = null; ui.changed(); ui.refresh(); };
  tools.querySelectorAll("[data-window]").forEach(input => input.onchange = () => {
    // Moving either edge stretches the whole drawing so no item is left outside it.
    const old = [d.start_ms,d.end_ms];
    d[input.dataset.window] = Math.round(input.valueAsNumber*1000);
    if (d.end_ms > d.start_ms) for (const item of d.items) for (const key of ["at_ms","done_ms"]) if (key in item)
      item[key] = d.start_ms+Math.floor((item[key]-old[0])*(d.end_ms-d.start_ms)/(old[1]-old[0]));
    ui.changed(); ui.refresh(); ui.seek(input.dataset.window === "start_ms" ? d.start_ms+DIAGRAM.fadeMs : d.end_ms-1);
  });
  find("#vAddItem").onclick = () => {
    const at_ms = d.items[d.items.length-1].at_ms;
    d.items.push(map ? {label:"Person",shape:"person",accent:false,at_ms,done_ms:d.end_ms,x:500,y:500,to_x:500,to_y:500} :
      {label:"Then",accent:false,at_ms});
    ui.changed(); ui.refresh(); ui.seek(settled(d.items[d.items.length-1]));
    const card = find(`[data-item="${d.items.length-1}"]`);
    card.scrollIntoView({block:"nearest"});
    card.querySelector("[data-label]").select();
  };
  tools.querySelectorAll("[data-item]").forEach(card => {
    const item = d.items[+card.dataset.item], get = s => card.querySelector(s);
    get("[data-seek]").onclick = () => ui.seek(settled(item));
    get("[data-remove]").onclick = () => { d.items.splice(d.items.indexOf(item),1); ui.changed(); ui.refresh(); };
    get("[data-label]").oninput = e => { item.label = e.target.value; ui.changed(); ui.seek(settled(item)); };
    get("[data-accent]").onchange = e => { item.accent = e.target.checked; ui.changed(); ui.seek(settled(item)); };
    if (map) get("[data-shape]").onchange = e => { item.shape = e.target.value; ui.changed(); ui.seek(settled(item)); };
    card.querySelectorAll("[data-time]").forEach(input => input.oninput = () => {
      item[input.dataset.time] = Math.round(input.valueAsNumber*1000);
      ui.changed(); ui.seek(input.dataset.time === "at_ms" ? settled(item) : Math.min(item.done_ms,d.end_ms-1));
    });
    // Show the start once the piece has faded in and before it sets off.
    const show = prefix => prefix ? Math.min(item.done_ms,d.end_ms-1) : diagramOff(item);
    card.querySelectorAll("[data-axis]").forEach(input => input.oninput = () => {
      item[input.dataset.axis] = Math.round(input.valueAsNumber*10);
      ui.changed(); ui.seek(show(input.dataset.axis.startsWith("to_")));
    });
    card.querySelectorAll("[data-point]").forEach(b => b.onclick = () => {
      const prefix = b.dataset.point;
      ui.place(b,{noun:"piece",prefix,at:show(prefix),card,item,point:diagramPoint});
    });
  });
}
