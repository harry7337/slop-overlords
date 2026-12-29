"""Render a fully animated story as two private review cuts, one for each platform's length rule.

Run: .venv/bin/python -m studio.animate examples/pig_war.json
"""
import argparse
from array import array
from concurrent.futures import ThreadPoolExecutor
import json
from math import exp, pi, sin
from pathlib import Path
import random
import re
import sys
import tempfile
import warnings

from . import heart, roughcut, story, toon
from .vertical import _HEADER, _auto, _clock, _digest, _literal, _size, _width, record

FPS = 30
STEP = heart.RATE // FPS  # Voice samples in one frame.
# Editorial timing targets shared with local episode cuts.
CUTS = dict(youtube=(20_000, 59_000), tiktok=(65_000, 90_000))
HOLD_MS = 900  # Rest on the last picture.
CAPTION_Y = 1450  # Keeps two lines above the buttons and description on both apps.
OUT = Path(__file__).resolve().parents[1] / "library" / "animations"
MUSIC = OUT.parent / "music" / "animation.wav"
# Bass that a phone can't play would set the level and hide the tune, so take it out before measuring.
MUSIC_TONE = "highpass=f=200:p=2,highpass=f=200:p=2,treble=g=6:f=700"
MUSIC_DB = -11  # Beside the narration. The creator could hear –16 and asked for more.

STAGES = dict(globe={"from", "to", "move", "cy"}, map={"land"}, field={"sea", "dusk"}, room=set(), burst={"colours"})
ENTER = ("pop", "left", "right", "top", "bottom", "none")
COMMON = {"kind", "x", "y", "geo", "size", "at", "until", "to", "go", "by", "enter", "flip", "sound", "cuts"}
ITEMS = dict(figure={"look", "mood", "pose", "talk", "then", "crowd"}, pig={"mood", "ghost", "munch", "then"},
             emu={"mood", "munch", "hat", "then", "crowd"},
             bubble={"text", "tail"}, bang={"text"}, label={"text", "dark"}, paper={"text"},
             counter={"text", "from", "count", "colour"}, track={"points", "colour"},
             **{name: {"flag", "eaten", "then", "crowd"} for name in toon.PROPS})
SOUNDS = ("pop", "thud", "boom")


# --- The story file -------------------------------------------------------------------------

def _plain(text):
    return " ".join(text.split()).casefold()


def _cues(item):
    for key in ("at", "until", "go", "by"):
        if key in item:
            yield item[key]
    if "then" in item:
        yield item["then"].get("at")


def scenes_for(spec, cut):
    """The scenes of one cut, each with its own line and only the items meant for it."""
    out = []
    for scene in spec["scenes"]:
        if cut in scene["lines"]:
            items = [i for i in scene.get("items", []) if cut in i.get("cuts", CUTS)]
            stage = dict(scene["stage"])
            if stage["kind"] == "map":  # Several scenes can share one of the story's charts.
                stage["land"] = spec["charts"][stage["land"]]
            out.append(dict(scene, line=scene["lines"][cut], stage=stage, items=items))
    return out


def validate(spec):
    """Check the whole story before any speech or drawing, so a typo can't waste a render."""
    if not isinstance(spec, dict) or not {"title", "tone", "sources", "scenes"} <= spec.keys():
        raise ValueError("A story needs a title, tone, sources and scenes.")
    if spec["tone"] not in story.TONES:
        raise ValueError("Choose a tone from: " + ", ".join(story.TONES) + ".")
    if not spec["sources"] or not all(str(s.get("url", "")).startswith("https://") for s in spec["sources"]):
        raise ValueError("List at least one source with an https link.")
    for n, scene in enumerate(spec["scenes"], 1):
        def fail(message):
            raise ValueError(f"Scene {n}: {message}")
        lines, stage = scene.get("lines"), scene.get("stage", {})
        if not lines or not set(lines) <= set(CUTS) or not all(isinstance(v, str) and v.strip() for v in lines.values()):
            fail("give it a line for youtube, tiktok or both.")
        if not str(scene.get("basis", "")).strip():
            fail("say what the line is based on.")
        kind = stage.get("kind")
        if kind not in STAGES or not stage.keys() - {"kind"} <= STAGES[kind]:
            fail("unknown stage or stage setting.")
        if kind == "map" and stage.get("land") not in list(spec.get("charts", {})):
            fail("name one of the story's charts for the map.")
        for item in scene.get("items", []):
            kind = item.get("kind")
            if kind not in ITEMS or not item.keys() <= ITEMS[kind] | COMMON:
                fail(f"unknown item or setting in {kind}: {sorted(item.keys() - ITEMS.get(kind, set()) - COMMON)}.")
            if kind == "figure" and (item.get("look") not in toon.LOOKS or item.get("mood", "calm") not in toon.MOODS
                                     or item.get("pose", "down") not in toon.POSES):
                fail("unknown look, mood or pose.")
            if item.get("flag", "uk") not in ("uk", "usa", *toon.FLAGS) or item.get("hat") not in (None, *(c[2] for c in toon.COSTUMES.values())):
                fail("unknown flag or hat.")
            if item.get("enter", "pop") not in ENTER or item.get("sound", "pop") not in SOUNDS:
                fail("unknown entrance or sound.")
            if "geo" in item and stage["kind"] != "globe":
                fail("geo positions need a globe.")
            for cut in [c for c in CUTS if c in lines and c in item.get("cuts", CUTS)]:
                for cue in [*_cues(item), *([item["talk"]] if isinstance(item.get("talk"), str) else [])]:
                    if isinstance(cue, str):
                        if _plain(cue) not in _plain(lines[cut]):
                            fail(f"the {cut} line doesn't say “{cue}”.")
                    elif type(cue) not in (int, float) or not 0 <= cue <= 1:
                        fail("times are a phrase from the line, or a share from 0 to 1.")
    for cut in CUTS:
        if not scenes_for(spec, cut):
            raise ValueError(f"No scenes for the {cut} cut.")


# --- Timing ---------------------------------------------------------------------------------

def _voices(lines, tone, folder):
    """Heart audio for each line, cached by its exact wording and delivery."""
    speed = story.TONES[tone]["speed"]
    paths = {line: folder / (_digest([heart.cache_key(speed), line]) + ".pcm") for line in lines}
    missing = [line for line, path in paths.items() if not path.is_file()]
    if missing:
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            heart.synthesize(missing, Path(temp), speed)
            for i, line in enumerate(missing):
                roughcut._voice(Path(temp), i)[0].replace(paths[line])
    return paths


def cue_time(cue, captions, duration_ms):
    """Milliseconds into the scene when a phrase is spoken, read from the measured subtitles."""
    if not isinstance(cue, str):
        return cue*duration_ms
    heard = " ".join(" ".join(c["text"].split()) for c in captions)
    at, start = _plain(heard).index(_plain(cue)), 0
    for c in captions:
        size = len(" ".join(c["text"].split()))
        if at <= start+size:
            return c["start_ms"] + (c["end_ms"]-c["start_ms"])*max(0, at-start)/size
        start += size+1
    return duration_ms


def measure(spec, cut, folder):
    """Every scene with its speech, subtitles and length in frames."""
    scenes, rows, frame = scenes_for(spec, cut), [], 0
    voices = _voices([s["line"] for s in scenes], spec["tone"], folder)
    for i, scene in enumerate(scenes):
        pcm = voices[scene["line"]]
        samples = pcm.stat().st_size // 2
        count = -(-samples // STEP) + (HOLD_MS*FPS//1000 if i == len(scenes)-1 else 0)
        rows.append(dict(scene=scene, pcm=pcm, first=frame, frames=count,
                         captions=_auto(scene["line"], pcm, samples*1000//heart.RATE)))
        frame += count
    return rows


def plan(spec, cut, folder):
    rows = measure(spec, cut, folder)
    length = sum(r["frames"] for r in rows)*1000//FPS
    low, high = CUTS[cut]
    if not low <= length <= high:
        raise ValueError(f"The {cut} cut runs {length/1000:.1f} s. Keep it between {low//1000} and {high//1000} s.")
    return rows


# --- One frame ------------------------------------------------------------------------------

def _between(a, b, p):
    return [u+(v-u)*p for u, v in zip(a, b)]


class Scene:
    """Draws any moment of a scene. Times are seconds from its start."""

    def __init__(self, scene, captions, frames):
        self.stage, self.stamp = scene["stage"], scene.get("stamp")
        self.length = frames/FPS
        spoken = captions[-1]["end_ms"]
        def when(cue):
            return cue_time(cue, captions, spoken)/1000
        self.move = [when(c) for c in self.stage.get("move", (0, 1))]
        self.items = []
        for n, item in enumerate(scene["items"]):
            at = max(0, when(item.get("at", 0)) - .06)  # A hair early reads as in time.
            until = when(item["until"]) if "until" in item else None
            go = max(at, when(item["go"])) if "go" in item else at  # Stand first, then set off.
            by = when(item["by"]) if "by" in item else min(go+1.1, self.length)
            talk = item.get("talk")
            then = (when(item["then"]["at"]), {k: v for k, v in item["then"].items() if k != "at"}) if "then" in item else None
            self.items.append(dict(spec=item, at=at, until=until, go=go, by=max(by, go+.2), then=then, seed=n*1.3+.4,
                                   talk=at if talk is True else when(talk) if talk else None))

    def view(self, t):
        a, b = self.move
        return _between(self.stage["from"], self.stage["to"], toon.ease((t-a)/max(b-a, .01)))

    def draw(self, t):
        p, kind = toon.Pen(), self.stage["kind"]
        view = None
        if kind == "globe":
            view = (*self.view(t), self.stage.get("cy", 800))
            toon.globe(p, view, t)
        elif kind == "map":
            toon.chart(p, t, self.stage["land"])
        elif kind == "field":
            toon.field(p, t, self.stage.get("sea", False), self.stage.get("dusk", False))
        elif kind == "room":
            toon.room(p, t)
        else:
            toon.burst(p, t, self.stage["colours"])
        for item in self.items:
            self._item(p, t, item, view)
        if kind == "map":
            p.text(540, 1282, 38, toon.WHITE, "NOT TO SCALE", 0, toon.DEEP, 5)
        if self.stamp:
            toon.stamp(p, self.stamp, toon.pop(t/.3), _literal, _width)
        return p.items

    def _item(self, p, t, item, view):
        now, s = t-item["at"], item["spec"]
        if now < 0 or item["until"] is not None and t >= item["until"]+.16:
            return
        kind, seed, base = s["kind"], item["seed"], s.get("size", 1)
        if item["then"] and t >= item["then"][0]:
            s = dict(s, **item["then"][1])
        travel = toon.ease((t-item["go"])/(item["by"]-item["go"]))
        if kind == "track":
            return toon.track(p, s["points"], travel, s.get("colour", toon.GOLD))
        if "geo" in s:
            x, y, seen = toon.project(view, *s["geo"])
            if not seen:
                return
        else:
            x, y = s["x"]*toon.W/1000, s["y"]*toon.H/1000
            if "to" in s:
                x += (s["to"][0]*toon.W/1000 - x)*travel
                y += (s["to"][1]*toon.H/1000 - y)*travel
        enter, size = s.get("enter", "pop"), base
        moving = "to" in s and 0 < travel < 1
        if enter == "pop":
            size *= toon.pop(now/.3)
        elif enter != "none":
            slide = 1-toon.ease(now/.55)
            moving = moving or slide > 0
            x += dict(left=-900, right=900).get(enter, 0)*slide
            y += dict(top=-1100, bottom=1100).get(enter, 0)*slide
        if item["until"] is not None and t > item["until"]:
            size *= max(0, 1-(t-item["until"])/.16)
        if size <= .01:
            return
        if kind == "bubble":
            return toon.bubble(p, x, y, size, s["text"], _literal, _width, s.get("tail", 0))
        if kind == "bang":
            return toon.bang(p, x, y, size, s["text"], _literal, _width)
        if kind == "label":
            colours = (toon.INK, toon.CREAM) if s.get("dark") else (toon.WHITE, toon.INK)
            return toon.label(p, x, y, size, s["text"], _literal, _width, *colours)
        if kind == "counter":
            first = s.get("from", 0)
            number = f"{round(first+(s['count']-first)*travel):,}"
            return toon.counter(p, x, y, size, s["text"], number, _literal, _width, s.get("colour", toon.INK))
        if kind == "paper":
            return toon.paper(p, toon.place(x, y, size, 2*sin(t*1.8)), size, s["text"], _literal, _width)
        crowd = s.get("crowd")
        if crowd:
            return self._crowd(p, t, now, item, s, x, y, base)
        talking = item["talk"] is not None and t >= item["talk"] and t < self.length-.35
        self._body(p, t, s, x, y, size, seed, moving, talking)

    def _crowd(self, p, t, now, item, s, x, y, size):
        """Rows that fill in one by one, the back row first so nearer figures overlap it."""
        rows, columns, gap = s["crowd"]
        total, span = rows*columns, item["by"]-item["at"]
        for n in range(total):
            row, column = divmod(n, columns)
            grown = toon.pop((now - span*n/total)/.25)
            if grown <= 0:
                break
            self._body(p, t, s, x + (column-(columns-1)/2 + (row % 2)*.5-.25)*gap*toon.W/1000,
                       y + row*gap*.62*toon.W/1000, size*grown, n*1.9, False, False)

    def _body(self, p, t, s, x, y, size, seed, moving, talking):
        kind, turn, squash = s["kind"], 0, 1
        if kind in ("figure", "pig", "emu"):
            turn = 1.8*sin(t*2.4+seed)
            squash = 1 + .018*sin(t*4.8+seed)
            if moving:
                y -= 20*size*abs(sin(t*13+seed))
                turn = (3 if kind == "emu" else 5)*sin(t*13+seed)
            elif talking:
                squash = 1 + .035*sin(t*13+seed)
            if s.get("ghost"):
                y += 16*sin(t*2.6)
        elif kind == "ship":
            turn, y = 1.6*sin(t*1.7+seed), y + 5*sin(t*2.1+seed)
        elif kind == "flag":
            turn = 2.5*sin(t*3+seed)
        m = toon.place(x, y, size, turn, squash, s.get("flip", False))
        if kind == "figure":
            toon.figure(p, m, t, s["look"], s.get("mood", "calm"), s.get("pose", "down"), talking, seed)
        elif kind == "pig":
            toon.pig(p, m, t, s.get("mood", "calm"), s.get("ghost", False), s.get("munch", False), seed)
        elif kind == "emu":
            toon.emu(p, m, t, s.get("mood", "calm"), s.get("munch", False), s.get("hat"), seed, run=moving)
        else:
            extra = {k: s[k] for k in ("flag", "eaten") if k in s}
            if kind == "truck":
                extra["run"] = moving
            toon.PROPS[kind](p, m, t, seed=seed, **extra)


# --- Rendering ------------------------------------------------------------------------------

def _tick(frame):
    """Halfway between two frames, so centisecond rounding can't move a shape to the wrong one."""
    n = max(0, round((frame-.5)*100/FPS))
    return f"{n//360000}:{n//6000%60:02}:{n//100%60:02}.{n%100:02}"


def _script(row):
    lines, live = [_HEADER], []
    scene = Scene(row["scene"], row["captions"], row["frames"])
    def close(layer, frame):
        text, start = live[layer]
        lines.append(f"Dialogue: {layer},{_tick(start)},{_tick(frame)},Mark,,0,0,0,,{text}\n")
    for frame in range(row["frames"]):
        items = scene.draw(frame/FPS)
        for layer in range(max(len(items), len(live))):
            old = live[layer] if layer < len(live) else None
            new = items[layer] if layer < len(items) else None
            if old and old[0] == new:
                continue
            if old and old[0]:
                close(layer, frame)
            if layer < len(live):
                live[layer] = (new, frame)
            else:
                live.append((new, frame))
    for layer, (text, _) in enumerate(live):
        if text:
            close(layer, row["frames"])
    for c in row["captions"]:
        lines.append(f"Dialogue: 9999,{_clock(c['start_ms'], True)},{_clock(c['end_ms'], True)},Caption,,0,0,0,,"
                     rf"{{\pos(528,{CAPTION_Y})\fs{_size(c['text'], 82)}}}" + _literal(c["text"]) + "\n")
    return "".join(lines)


def _code():
    return [Path(module.__file__).read_text() for module in (sys.modules[__name__], toon)]


def _segment(row, folder, code):
    output = folder / (_digest([code, row["scene"]["stage"], row["scene"].get("stamp"), row["scene"]["items"],
                                row["captions"], row["frames"]]) + ".mp4")
    if not output.is_file():
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            work = Path(temp)
            (work / "scene.ass").write_text(_script(row), encoding="utf-8")
            roughcut._run(["-f", "lavfi", "-i", f"color=c=black:s=1080x1920:r={FPS},format=yuv444p",
                           "-vf", "setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709,"
                                  "ass=scene.ass,format=yuv420p",
                           "-frames:v", str(row["frames"]), "-c:v", "libx264", "-threads", "3", "-preset", "veryfast",
                           "-crf", "18", "-video_track_timescale", "15360", "scene.mp4"],
                          "Couldn't draw a scene. Check FFmpeg support for libass and H.264.", cwd=work, timeout=400)
            (work / "scene.mp4").replace(output)
    return output


def _sound(name):
    """Small original effects, kept well under the voice."""
    rate, noise = heart.RATE, random.Random(7)
    if name == "pop":
        return [2600*exp(-i/520)*sin(2*pi*(420+i*.22)*i/rate) for i in range(2400)]
    if name == "thud":
        return [6000*exp(-i/1500)*sin(2*pi*(120-i*.006)*i/rate) for i in range(7000)]
    low, out = 0, []
    for i in range(15000):
        low += (noise.uniform(-1, 1)-low)*(.55*exp(-i/2600)+.05)
        out.append(15000*exp(-i/3300)*low + 6500*exp(-i/2600)*sin(2*pi*62*i/rate))
    return out


def _on_a_phone(samples, work):
    """Average level in dB through a filter as weak in the bass as a phone speaker."""
    samples = array("h", samples)
    if sys.byteorder != "little":
        samples.byteswap()
    path = work / "level.pcm"
    path.write_bytes(samples.tobytes())
    log = roughcut._run(["-f", "s16le", "-ar", str(heart.RATE), "-ac", "1", "-i", str(path), "-af",
                         "highpass=f=350:p=2,highpass=f=350:p=2,volumedetect", "-f", "null", "-"], "Couldn't measure the music.").stderr
    return float(re.search(r"mean_volume: (-?[\d.]+) dB", log)[1])


def _add_music(mix, work):
    """Loop a private instrumental beneath the finished narration and effects.
    Return how far below them it sits on a phone, in dB, or None without music."""
    if not MUSIC.exists():
        warnings.warn("No library/music/animation.wav. Rendering narration and effects only.", stacklevel=2)
        return None
    if MUSIC.is_symlink() or not MUSIC.is_file():
        raise ValueError("Use a regular local WAV file for the animation music.")
    pcm = work / "music.pcm"
    roughcut._run(["-protocol_whitelist", "file", "-f", "wav", "-i", str(MUSIC),
                   "-map", "0:a:0", "-af", MUSIC_TONE, "-ac", "1", "-ar", str(heart.RATE), "-t", str(len(mix)/heart.RATE),
                   "-f", "s16le", str(pcm)], "Couldn't read library/music/animation.wav.")
    bed = array("h", pcm.read_bytes())
    del bed[len(mix):]
    if sys.byteorder != "little":
        bed.byteswap()
    if len(bed) < heart.RATE // 4 or not any(bed):
        raise ValueError("The animation music is too short or silent.")

    # Blend over the join even when the recording ends mid-phrase.
    overlap = min(heart.RATE // 4, len(bed) // 4)
    loop = bed[overlap:] if len(bed) < len(mix) else None
    while len(bed) < len(mix):
        for i in range(overlap):
            bed[i-overlap] = round(bed[i-overlap] + (bed[i] - bed[i-overlap]) * i / overlap)
        bed.extend(loop[:len(mix)-len(bed)])

    # A single loud note is trimmed at –12 dBFS. It must not turn the whole tune down.
    gain = 10**(MUSIC_DB/20) * (sum(v*v for v in mix) / sum(v*v for v in bed)) ** .5
    intro, outro = heart.RATE // 2, heart.RATE * 3 // 2
    for i, v in enumerate(bed):
        fade = min(1, i/intro, (len(mix)-1-i)/outro)
        bed[i] = round(max(-8192, min(8192, v*gain))*fade)
    under = _on_a_phone(bed, work) - _on_a_phone(mix, work)
    for i, v in enumerate(bed):
        mix[i] = max(-32768, min(32767, mix[i] + v))
    return round(under, 1)


def _mix(rows, work):
    total = sum(r["frames"] for r in rows)*STEP
    mix = array("h", bytes(2*total))
    for row in rows:
        voice = array("h", row["pcm"].read_bytes())
        start = row["first"]*STEP
        mix[start:start+len(voice)] = voice
        for item in Scene(row["scene"], row["captions"], row["frames"]).items:
            if "sound" in item["spec"]:
                at = start + round(item["at"]*heart.RATE)
                for i, v in enumerate(_sound(item["spec"]["sound"])[:max(0, total-at)]):
                    mix[at+i] = max(-32768, min(32767, mix[at+i]+round(v)))
    music_db = _add_music(mix, work)
    if sys.byteorder != "little":
        mix.byteswap()
    return mix.tobytes(), music_db


def render(spec, cut, out):
    cache = out / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    rows, code = plan(spec, cut, cache), _code()
    with ThreadPoolExecutor(3) as pool:
        segments = list(pool.map(lambda r: _segment(r, cache, code), rows))
    with tempfile.TemporaryDirectory(dir=cache) as temp:
        work = Path(temp)
        (work / "list.txt").write_text("".join(f"file '{s.resolve()}'\n" for s in segments))
        sound, music_db = _mix(rows, work)
        (work / "sound.pcm").write_bytes(sound)
        roughcut._run(["-f", "concat", "-safe", "0", "-i", "list.txt", "-f", "s16le", "-ar", str(heart.RATE),
                       "-ac", "1", "-i", "sound.pcm", "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                       "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "48000", "-c:a", "aac", "-b:a", "160k",
                       "-map_metadata", "-1", "-movflags", "+faststart", "cut.mp4"],
                      "Couldn't join the scenes.", cwd=work, timeout=240)
        check = roughcut._run(["-progress", "pipe:1", "-i", str(work / "cut.mp4"), "-map", "0:v:0", "-map", "0:a:0",
                               "-af", "volumedetect", "-f", "null", "-"], "Couldn't decode the finished cut.", timeout=240)
        roughcut._check_audio(check)
        frames = re.findall(r"^frame=(\d+)", check.stdout, re.M)
        if not frames or int(frames[-1]) != sum(r["frames"] for r in rows):
            raise ValueError("The finished cut is missing frames.")
        srt = []
        for row in rows:
            start = row["first"]*1000//FPS
            for c in row["captions"]:
                srt.append(f"{len(srt)+1}\n{_clock(start+c['start_ms'])} --> {_clock(start+c['end_ms'])}\n{c['text']}\n\n")
        (work / "cut.srt").write_text("".join(srt), encoding="utf-8")
        (work / "cut.srt").replace(out / f"{cut}.srt")
        (work / "cut.mp4").replace(out / f"{cut}.mp4")
    record(out / f"{cut}.mp4", spec["title"], [
        dict(scene_id=row["scene"]["id"], start_ms=row["first"]*1000//FPS, end_ms=(row["first"]+row["frames"])*1000//FPS,
             line=row["scene"]["line"], original=False, shot=row["scene"]["basis"], marks=[]) for row in rows], music_db=music_db)
    return out / f"{cut}.mp4", sum(r["frames"] for r in rows)/FPS


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("story", type=Path)
    parser.add_argument("--cut", choices=CUTS, help="Render one cut instead of both.")
    parser.add_argument("--out", type=Path, help="A private folder. Defaults to library/animations.")
    args = parser.parse_args(argv)
    spec = json.loads(args.story.read_text(encoding="utf-8"))
    validate(spec)
    out = args.out or OUT / args.story.stem
    for cut in [args.cut] if args.cut else CUTS:
        path, seconds = render(spec, cut, out)
        print(f"{cut}: {seconds:.1f} s · {path}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as exc:
        sys.exit(f"Error: {exc}")
