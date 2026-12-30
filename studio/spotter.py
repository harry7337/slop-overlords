"""Turn a story idea and one local episode into a checked shot list for Crafter."""
import argparse
from array import array
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import math
from operator import mul, sub
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from uuid import uuid4

from . import agent, crafter, qa, roughcut, series, vertical
from .crafter import read_json, save
from .picker import ADULT

INSTRUCTIONS = Path(__file__).with_suffix(".md")
PRIVATE = INSTRUCTIONS.parents[1] / ".studio"
RUNS, EPISODES = PRIVATE / "spotter-runs", PRIVATE / "episodes"
VERSION = 2  # Raise it when the way an episode is studied changes.
STEPS = ("find", "describe", "check")
FRAME = 1000 / vertical.FPS
THUMB = 32*18  # Pixels in the thumbnail used to compare one frame with the next.
PART_MS = 120000  # An episode is decoded in up to four parts, none shorter than this.
SHORTEST, LONGEST = 600, 12000  # A usable shot in ms, and the most one entry may offer.
CLOSE, CLOSE_MS = "-close", 1000  # The ending of a tight version's id, and the shortest stretch worth cropping on its own.
LITTLE = {"a", "an", "the", "of", "and", "his", "her", "their"}
HEART_DB = -19  # The loudest 0.4 s of a usual Heart line, in dBFS. QA likes a beat about 3 dB under it.
TEXT = ("subrip", "ass", "ssa", "mov_text", "webvtt")
CONTRACTS = dict(
    find="""Return only one JSON object, without markdown fences: {"picks": [{"shot": 12, "why": "..."}]}.
shot is a number from the table, used once. why is one short sentence. No other keys.""",
    describe="""Return only one JSON object, without markdown fences: {"shots": [...]}. Each entry has exactly these keys.
{"shot": 12, "id": "cat-on-table", "from_ms": 0, "to_ms": 3400, "description": "The cat steps onto the table.",
 "keep": [{"what": "cat", "at": [[0, 22, 35], [1700, 30, 44], [3400, 41, 55]]}], "sound_ms": null}
shot is the number stamped on the image. id is unique, in lowercase words joined by hyphens. All times are whole
milliseconds since the shot began, inside the frames shown. at lists [time, left edge, right edge] from the ruler.
sound_ms is null or 125 to 6000. Leave out a shot that shows nothing useful.""",
    check="""Return only one JSON object, without markdown fences, with one entry for every id in the assignment.
{"shots": [{"id": "...", "description": "right" or "wrong", "crop": "keeps", "loses", "none" or [from_ms, to_ms],
 "sound": "fits", "no" or "none", "problem": "", "correction": ""}]}. No other keys.""")


# --- Study the episode once, on this Mac ----------------------------------------------------

def probe(path):
    log = roughcut._run(["-protocol_whitelist", "file", "-i", str(path), "-map", "0:v:0", "-frames:v", "1", "-f", "null", "-"],
                        f"Couldn't read {path.name}. The file may be damaged or still downloading.", timeout=120).stderr
    log = log.split("Stream mapping")[0]
    clock = re.search(r"Duration: (\d+):(\d+):([\d.]+), start: (-?[\d.]+)", log)
    size = re.search(r"Video: .*?\b(\d{2,5})x(\d{2,5})\b", log)
    if not clock or not size:
        raise ValueError(f"Couldn't read the length and size of {path.name}.")
    shape = re.search(r"Video: .*?DAR (\d+):(\d+)", log)
    a, b = map(int, (shape or size).groups())
    tracks = [dict(index=int(n), language=lang, codec=codec, forced="(forced)" in rest) for n, lang, codec, rest in
              re.findall(r"Stream #0:(\d+)(?:\[\w+\])?(?:\((\w+)\))?: Subtitle: (\w+)(.*)", log)]
    sound = re.search(r"Audio: (.*)", log)
    deep = re.search(r"Video: .*?yuv\w+?1[02]le", log)
    return dict(duration_ms=round((int(clock[1])*3600 + int(clock[2])*60 + float(clock[3]))*1000), offset_ms=round(float(clock[4])*1000),
                dar=a/b, pixels="p010le" if deep else "nv12", subtitles=tracks, sound=bool(sound), centre=bool(sound and re.search(r"\b[57]\.1\b", sound[1])))


def _scan(path, info, folder):
    """Decode the whole picture once, in parts. Score every frame change, keep a thumbnail of each frame
    for comparing, and save two small stills a second."""
    parts = max(1, min(4, info["duration_ms"]//PART_MS))
    size, tall = info["duration_ms"]/1000/parts, 2*round(160/info["dar"])
    (folder/"stills").mkdir()

    def part(i):
        # The Mac's video decoder is about four times faster. Any codec it can't open falls back to FFmpeg's own.
        for hardware, chain in ((["-hwaccel", "videotoolbox", "-hwaccel_output_format", "videotoolbox_vld"],
                                 f"scale_vt=w=320:h={tall},hwdownload,format={info['pixels']}"), ([], f"scale=320:{tall}")):
            try:
                roughcut._run(["-protocol_whitelist", "file", *hardware, "-ss", f"{max(0, i*size-1):.3f}", "-t", f"{size+2:.3f}", "-copyts",
                               "-i", str(path), "-filter_complex",
                               f"[0:v:0]{chain},split=3[a][b][c];[a]scdet=t=0,metadata=print:file=scores-{i}.txt[x];[b]fps=2:round=up[y];"
                               "[c]scale=32:18:flags=area,format=gray[z]",
                               "-map", "[x]", "-f", "null", "-", "-map", "[y]", "-fps_mode", "passthrough", "-frame_pts", "1", "-q:v", "4",
                               "-y", "stills/%06d.jpg", "-map", "[z]", "-fps_mode", "passthrough", "-f", "rawvideo", f"frames-{i}.gray"], f"Couldn't decode all of {path.name}. The file may be damaged or still downloading.",
                              cwd=folder, timeout=900)
                return (folder/f"scores-{i}.txt").read_text(), (folder/f"frames-{i}.gray").read_bytes()
            except ValueError:
                if not hardware:
                    raise

    frames = {}
    with ThreadPoolExecutor(parts) as pool:
        for log, thumbs in pool.map(part, range(parts)):
            for n, (at, score) in enumerate(re.findall(r"pts_time:(-?[\d.]+)\n.*?scd\.score=([\d.]+)", log, re.S)):
                ms = round(float(at)*1000) - info["offset_ms"]
                # A part's second frame always scores as a jump. Neighbouring parts overlap by a second, which covers it.
                frames[ms] = max(frames.get(ms, (0, b"")), (float(score) if n > 1 else 0, thumbs[n*THUMB:(n+1)*THUMB]))
    if not frames or max(frames) < info["duration_ms"]*.98 - 1000:
        raise ValueError(f"{path.name} stops early. The file may be damaged or still downloading.")
    return [(ms, *frames[ms]) for ms in sorted(frames)]


def _alike(frames):
    """How alike each frame is to the one before, from 1 for the same picture to 0 or below for another one.
    A light coming on barely counts. The added THUMB stops noise in a black frame from counting."""
    sums = [sum(b) for _, _, b in frames]
    spread = [sum(map(mul, b, b)) - s*s/THUMB + THUMB for (_, _, b), s in zip(frames, sums)]
    return [1] + [(sum(map(mul, frames[i-1][2], frames[i][2])) - sums[i-1]*sums[i]/THUMB + THUMB) / (spread[i-1]*spread[i])**.5
                  for i in range(1, len(frames))]


def cuts(frames):
    """A cut jumps for one frame, while movement also lifts its neighbours. Dark shots jump very little,
    so compare each score with those around it as well as with a fixed level.

    FFmpeg takes the movement before a frame off its score, which hides a cut in the middle of a fast swing.
    So also look for one frame far less like the last than its neighbours are. When the two shots happen to
    look alike, half the picture must have changed at once. An extra cut only splits a shot, but a missed one
    puts two shots under one description."""
    score, alike = [f[1] for f in frames], _alike(frames)

    def change(i):
        return sorted(map(abs, map(sub, frames[i-1][2], frames[i][2])))[THUMB//2]

    found = []
    for i in range(1, len(frames)):
        near = [n for n in range(max(1, i-3), min(len(frames), i+4)) if n != i]
        drop = min((alike[n] for n in near), default=1) - alike[i]
        if (score[i] >= 5 or (score[i] >= 1 and score[i] >= .3 + 2*max(score[max(0, i-6):i] + score[i+1:i+7], default=0))
                or drop >= .2 or (drop >= .12 and change(i) >= 1.5*(max(map(change, near)) + 1))):
            found.append(frames[i][0])
    return found


def _subtitles(path, info, folder):
    """Use a full text track or an .srt beside the episode. Picture subtitles and forced tracks don't help."""
    sources = [(side, "0:s:0") for side in (path.with_suffix(".srt"), path.with_suffix(".en.srt")) if side.is_file() and not side.is_symlink()]
    sources += [(path, f"0:{t['index']}") for t in info["subtitles"]
                if t["codec"] in TEXT and not t["forced"] and t["language"] in ("", "eng", "en", "und")]
    for source, track in sources:
        try:
            roughcut._run(["-protocol_whitelist", "file", "-i", str(source), "-map", track, "-f", "srt", "-y", "subtitles.srt"],
                          "Couldn't read the subtitles.", cwd=folder, timeout=240)
        except ValueError:
            continue
        lines = []
        for *clock, text in re.findall(r"(\d+):(\d\d):(\d\d),(\d{3}) --> (\d+):(\d\d):(\d\d),(\d{3})[^\n]*\n(.*?)(?=\n\s*\n|\Z)",
                                       (folder/"subtitles.srt").read_text(encoding="utf-8", errors="replace"), re.S):
            a, b = ([int(v) for v in clock[i:i+4]] for i in (0, 4))
            text = " ".join(re.sub(r"<[^>]*>|\{[^}]*\}", "", text).split())
            if text:
                lines.append(dict(text=text, start_ms=((a[0]*60+a[1])*60+a[2])*1000+a[3], end_ms=((b[0]*60+b[1])*60+b[2])*1000+b[3]))
        if sum(len(line["text"].split()) for line in lines) >= 10*info["duration_ms"]/60000:
            return lines
    return None


def _listen(path, info, folder):
    """Dialogue from subtitles, or else from the Mac's own speech recognition. Then the sudden sounds between words."""
    if not info["sound"]:
        return [], [], "This episode has no sound."
    # Speech sits in the centre of a surround mix, away from most music and effects.
    centre = "pan=mono|c0=FC," if info["centre"] else ""
    rate = f"aresample={qa.RATE}:first_pts=0"
    roughcut._run(["-protocol_whitelist", "file", "-i", str(path), "-map", "0:a:0", "-af", centre + rate, "-ac", "1", "-c:a", "pcm_s16le", "voice.wav",
                   "-map", "0:a:0", "-af", rate, "-ac", "1", "-f", "s16le", "mix.pcm"], f"Couldn't decode the sound of {path.name}.",
                  cwd=folder, timeout=600)
    lines, note = _subtitles(path, info, folder), ""
    if lines is None:
        lines = qa.hear(folder/"voice.wav")
        note = "The dialogue was transcribed by this Mac and has mistakes."
    if lines is None:
        lines, note = [], "No dialogue was read. That needs a text subtitle file, or macOS 26 with Xcode and the English speech model."
    samples = array("h", (folder/"mix.pcm").read_bytes())
    if sys.byteorder != "little":
        samples.byteswap()
    return lines, hits(samples, lines), note


def hits(samples, lines):
    """Times when the sound jumps 10 dB within a fifth of a second, outside speech."""
    size = qa.RATE//20
    loud = [10*math.log10(max(1, sum(map(mul, p, p))/size)) - 90.3 for p in (samples[i:i+size] for i in range(0, len(samples)-size+1, size))]
    spoken = {n for line in lines for n in range(line["start_ms"]//50-1, line["end_ms"]//50+1)}
    found = []
    for i in range(4, len(loud)):
        if loud[i] >= -40 and loud[i] - sum(loud[i-4:i])/4 >= 10 and i not in spoken and (not found or i*50-found[-1] >= 300):
            found.append(i*50)
    return found


def study(path, checksum, root=EPISODES):
    """Read an episode once and keep what was measured, so the next idea from it starts straight away."""
    home = root / f"{checksum}-v{VERSION}"
    if not (home/"index.json").is_file():
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = probe(path)
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            folder = Path(tmp)/"episode"
            folder.mkdir()
            with ThreadPoolExecutor(2) as pool:
                picture, sound = pool.submit(_scan, path, info, folder), pool.submit(_listen, path, info, folder)
                scores, (lines, sudden, note) = picture.result(), sound.result()
            for extra in folder.iterdir():
                if extra.is_file():
                    extra.unlink()
            save(folder/"index.json", dict(duration_ms=info["duration_ms"], offset_ms=info["offset_ms"], dar=info["dar"],
                                           cuts=cuts(scores), lines=lines, hits=sudden, note=note))
            folder.rename(home)
    return home, read_json(home/"index.json")


def shots(index):
    """Number every stretch between two cuts. Stop a frame early so rounding can't show the next shot.
    A long take becomes several pieces, so an agent can point at one part of it."""
    edges, pieces = [0, *(t for t in index["cuts"] if t > 0), index["duration_ms"]], []
    for a, b in zip(edges, edges[1:]):
        b -= math.ceil(FRAME)
        parts = math.ceil((b-a)/10000) if b-a > LONGEST else 1
        pieces += [(a + (b-a)*k//parts, a + (b-a)*(k+1)//parts) for k in range(parts)]
    return {n: (a, b) for n, (a, b) in enumerate(pieces, 1) if b-a >= SHORTEST}


# --- Pictures for the agents ----------------------------------------------------------------

def _label(text, n, size):
    return (f"drawtext=fontfile={qa.FONT}:text='{text}':enable='eq(n,{n})':x=6:y=h-th-8:fontsize={size}:fontcolor=white:"
            "box=1:boxcolor=black@0.7:boxborderw=4")


def _sheet(images, labels, columns, chain, output, size=16):
    """Tile stills that share one shape, each stamped with its own label."""
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        for n, image in enumerate(images):
            (Path(tmp)/f"{n:03}.jpg").symlink_to(image.resolve())
        stamps = ",".join(_label(text, n, size) for n, text in enumerate(labels))
        roughcut._run(["-framerate", "1", "-i", f"{tmp}/%03d.jpg", "-vf",
                       f"{chain},{stamps},tile={columns}x{math.ceil(len(images)/columns)}:padding=4", "-frames:v", "1", "-q:v", "3", str(output)],
                      "Couldn't lay out the frames.")


def _frames(path, start, times, chains, folder, name):
    """Take the same frames the cutter would, once per filter chain."""
    picks = sorted({round(t/FRAME) for t in times})
    graph = f"[0:v:0]fps={vertical.FPS},select='{'+'.join(f'eq(n,{n})' for n in picks)}',split={len(chains)}" + "".join(f"[s{i}]" for i in range(len(chains)))
    outputs = []
    for i, chain in enumerate(chains):
        graph += f";[s{i}]{chain}[o{i}]"
        outputs += ["-map", f"[o{i}]", "-fps_mode", "passthrough", "-frames:v", str(len(picks)), "-q:v", "2", str(folder/f"{name}-{i}-%03d.jpg")]
    roughcut._run(["-protocol_whitelist", "file", "-ss", f"{start/1000:.3f}", "-threads", "3", "-i", str(path), "-filter_complex", graph, *outputs],
                  "Couldn't take frames from the episode.", timeout=120)
    made = [sorted(folder.glob(f"{name}-{i}-*.jpg")) for i in range(len(chains))]
    if any(len(files) != len(picks) for files in made):
        raise ValueError("The episode has fewer frames than expected here.")
    return made, [round(n*FRAME) for n in picks]


def _spread(length, count):
    return [length*n/(count-1) for n in range(count)]


def _crop(pan):
    return vertical._layout(dict(vertical.DEFAULT, framing="fill", pan_x=round(1000*pan)), "auto").split(",scale=")[0]


def overview(home, index, numbered, folder):
    """One still per shot, or two for one over ten seconds, on numbered contact sheets."""
    cells = []
    for n, (a, b) in numbered.items():
        count = 1 + (b-a > 10000)
        for k in range(count):
            slot = round((a + (b-a)*(2*k+1)/(2*count) + index["offset_ms"])/500)
            still = home/"stills"/f"{slot:06}.jpg"
            if still.is_file() and a <= slot*500-index["offset_ms"] <= b:
                cells.append((still, str(n)))
    batches = [cells[i:i+54] for i in range(0, len(cells), 54)]
    names = [folder/f"sheet-{n:02}.jpg" for n in range(1, len(batches)+1)]
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda job: _sheet([c[0] for c in job[0]], [c[1] for c in job[0]], 6, "scale=236:-2", job[1], 18), zip(batches, names)))
    return names


def strips(path, numbered, folder):
    """Every picked shot, frame by frame, under a ruler that gives positions across the picture."""
    ruler = "scale=480:-2,pad=iw:ih+20:0:20:black," + ",".join(
        f"drawbox=x=iw*{k}/10:y=20:w=1:h=ih:color=white@0.22:t=fill,"
        f"drawtext=fontfile={qa.FONT}:text='{k*10}':x=w*{k}/10-tw/2:y=3:fontsize=15:fontcolor=white" for k in range(1, 10))

    def one(item):
        n, (a, b) = item
        length, made = b-a, []
        times = _spread(length, max(2, min(9 if length <= 8000 else 18, length//125)))
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            (frames,), at = _frames(path, a, times, [ruler], Path(tmp), "f")
            for page, i in enumerate(range(0, len(frames), 9), 1):
                made.append(folder/f"shot-{n:04}-{page}.jpg")
                _sheet(frames[i:i+9], [f"shot {n}  {t/1000:.1f}s" for t in at[i:i+9]], 3, "null", made[-1])
        return made
    with ThreadPoolExecutor(3) as pool:
        return [image for made in pool.map(one, numbered.items()) for image in made]


def proofs(path, entries, folder):
    """Nine moments from each shot. With a crop, five show exactly what a phone would and four the full picture between them."""
    def one(entry):
        output, length = folder/f"{entry['id']}.jpg", entry["available_ms"]
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            tmp = Path(tmp)
            chains = ["scale=500:-2"] + ([f"{_crop(entry['pan'])},scale=300:534"] if "pan" in entry else [])
            made, at = _frames(path, round(entry["start"]*1000), _spread(length-FRAME, 9), chains, tmp, "f")
            stamps = [f"{entry['id']}  {t/1000:.1f}s" for t in at]
            if "pan" not in entry:
                _sheet(made[0], stamps, 3, "null", output)
            else:
                _sheet(made[0][1::2], stamps[1::2], 4, "null", tmp/"wide.jpg")
                _sheet(made[1][::2], stamps[::2], 5, "null", tmp/"tall.jpg")
                roughcut._run(["-i", str(tmp/"tall.jpg"), "-i", str(tmp/"wide.jpg"), "-filter_complex",
                               "[0:v]scale=1500:-2[a];[1:v]scale=1500:-2[b];[a][b]vstack", "-frames:v", "1", "-q:v", "3", str(output)],
                              "Couldn't lay out the frames.")
        return output
    with ThreadPoolExecutor(3) as pool:
        return list(pool.map(one, entries))


# --- What the agents decide, and what the code decides --------------------------------------

def answer(folder, key, fields):
    data = json.loads(agent.plain((folder/"answer.md").read_text(encoding="utf-8")))
    if (not isinstance(data, dict) or data.keys() != {key} or not isinstance(data[key], list)
            or not all(isinstance(row, dict) and row.keys() == fields for row in data[key])):
        raise ValueError(f"Expected one object with a list called {key}, whose entries have only {', '.join(sorted(fields))}.")
    return data[key]


def picks(folder, numbered):
    chosen = [row["shot"] for row in answer(folder, "picks", {"shot", "why"})]
    unknown = [n for n in chosen if type(n) is not int or n not in numbered]
    if unknown or len(set(chosen)) != len(chosen) or not 2 <= len(chosen) <= 40:
        raise ValueError(f"Pick 2 to 40 different shots from the table{', not ' + ', '.join(map(str, unknown)) if unknown else ''}.")
    return sorted(chosen)


def named(what, text):
    """Whether the description names this thing. Snape's pale face names Snape's face."""
    def words(s):
        return set(re.findall(r"\w+", re.sub(r"['’]s\b", "", s.lower()))) - LITTLE
    return words(what) <= words(text)


def crop_width(dar):
    """How much of the picture's width a phone crop holds, out of 100."""
    return 100*min(1, 9/16/dar)


def positions(keep, start, end):
    """Where everything named is from start to end, as (time, left edge, right edge)."""
    at = []
    for thing in keep:
        known = sorted(tuple(p) for p in thing["at"])
        at += [p for p in known if start <= p[0] <= end]
        for t in (start, end):
            before, after = [p for p in known if p[0] <= t][-1:], [p for p in known if p[0] > t][:1]
            if before and after:  # Between two known positions a thing is taken to move evenly. The checker sees the real crop.
                (t0, a0, b0), (t1, a1, b1) = before[0], after[0]
                at.append((t, a0+(a1-a0)*(t-t0)/(t1-t0), b0+(b1-b0)*(t-t0)/(t1-t0)))
            else:  # Seen only on one side of this moment, so its nearest position has to do.
                at += [(t, *p[1:]) for p in before+after if not start <= p[0] <= end]
    return at


def followed(at, start, end):
    """Whether positions are known at the start, middle and end. Otherwise a thing could leave the crop unseen."""
    times, length = [start, *sorted(t for t, _, _ in at), end], end-start
    return (bool(at) and max(b-a for a, b in zip(times, times[1:])) <= max(length*.6, 1000)
            and times[1]-start <= length*.3 and end-times[-2] <= length*.3)


def fit(at, dar, margin=1.5):
    """The crop that holds every position, or None. Anything wider than half the crop may lose a fifth of its width on
    either side. Anything smaller has to stay whole, with a little room beside it."""
    width = crop_width(dar)
    edges = [(a+(b-a)/5, b-(b-a)/5) if b-a > width/2 else (a-margin, b+margin) for _, a, b in at]
    left, right = min(a for a, _ in edges), max(b for _, b in edges)
    if width > 99 or min(right, 100)-max(left, 0) > width:
        return None
    x = max(0, min(100-width, (left+right-width)/2))
    return round(x/(100-width), 3)


def pan_for(keep, start, end, dar):
    """The crop position that holds everything named, or None when only the full frame does."""
    at = positions(keep, start, end)
    return fit(at, dar) if followed(at, start, end) else None


def tighten(keep, start, end, dar):
    """The crop for a tight version of a shot, and where it stops holding. The full version is listed too, so this one may
    let go of lesser things first, then of its last moments."""
    choices = [keep[:n] for n in range(len(keep), 0, -1) if followed(positions(keep[:n], start, end), start, end)]
    for stop in (end, *range(end-250, start+CLOSE_MS-1, -250)):
        for some in choices:
            pan = fit(positions(some, start, stop), dar, margin=0)
            if pan is not None:
                return pan, stop
    return None, end


def usable(text):
    return isinstance(text, str) and 0 < len(text.strip()) <= 600 and text.isprintable() and not ADULT.search(text)


def entry(row, numbered, code, index, spare=False):
    """Turn one description into a shot Crafter can use. Times come from the cuts, never from the agent.
    A spare entry is the tight version of a shot whose full version is listed too."""
    text, begin, end = row["description"], row["from_ms"], row["to_ms"]
    if row["shot"] not in numbered:
        raise ValueError("It names a shot that wasn't supplied.")
    a, b = numbered[row["shot"]]
    if type(begin) is not int or type(end) is not int or not 0 <= begin < end <= b-a+2*FRAME:
        raise ValueError("Its times fall outside the shot.")
    end = min(end, b-a, begin+LONGEST)
    if end-begin < SHORTEST:
        raise ValueError("It is too short to use.")
    if not usable(text):
        raise ValueError("Its description is missing, too long or not usable.")
    keep = row["keep"]
    if (not isinstance(keep, list) or not keep or not all(isinstance(k, dict) and k.keys() == {"what", "at"} and isinstance(k["what"], str)
            and isinstance(k["at"], list) and k["at"] and all(isinstance(p, list) and len(p) == 3 and all(series.number(v, 0, 86400000) for v in p)
                                                 and p[1] < p[2] <= 100 for p in k["at"]) for k in keep)):
        raise ValueError("Its positions are missing or unreadable.")
    keep = [k for k in keep if named(k["what"], text)]  # Positions for anything else can't help the crop.
    pan, end = tighten(keep, begin, end, index["dar"]) if spare else (pan_for(keep, begin, end, index["dar"]), end)
    if spare and pan is None:
        raise ValueError("No phone crop holds it, and its full version is already listed.")
    made = dict(id=row["id"], episode=code, start=(a+begin)/1000, available_ms=end-begin, description=" ".join(text.split()))
    if pan is not None:
        made["pan"] = pan
    return made


def beat(path, shot, wanted, index):
    """Allow the show's own sound only over something sudden, with no word cut in half and a level Heart can sit beside."""
    start = round(shot["start"]*1000)
    if type(wanted) is not int or not 125 <= wanted <= 6000:
        raise ValueError("The length is outside 0.125 to 6 seconds.")
    end = start + min(wanted, shot["available_ms"])
    if not any(start-50 <= t < end-100 for t in index["hits"]):
        raise ValueError("Nothing sudden is heard there.")
    for line in index["lines"]:
        if line["start_ms"] < start-100 and line["end_ms"] > start+100:
            raise ValueError("It starts in the middle of a line.")
        if line["start_ms"] < end-100 and line["end_ms"] > end:
            end = min(line["end_ms"]+50, start+min(6000, shot["available_ms"], wanted+800))
            if line["end_ms"] > end+150:  # A shout may run right up to the cut.
                raise ValueError("It stops in the middle of a line.")
    with tempfile.TemporaryDirectory() as tmp:
        roughcut._run(["-protocol_whitelist", "file", "-ss", f"{start/1000:.3f}", "-t", f"{(end-start)/1000:.3f}", "-i", str(path), "-map", "0:a:0",
                       "-ac", "1", "-ar", str(qa.RATE), "-f", "s16le", f"{tmp}/beat.pcm"], "Couldn't read the sound there.")
        samples = array("h", Path(tmp, "beat.pcm").read_bytes())
    if sys.byteorder != "little":
        samples.byteswap()
    gain = round(HEART_DB - 3 - (qa.level(samples, 0, end-start) - 90.3))
    if gain > 12:
        raise ValueError("It is too quiet to carry a moment.")
    return dict(original_ms=end-start, gain_db=max(-18, gain))


def describe(folder, path, numbered, code, index):
    """Keep every usable entry. One bad entry is left out and named, so it doesn't cost the whole answer."""
    made, dropped, notes = [], [], []
    rows = answer(folder, "shots", {"shot", "id", "from_ms", "to_ms", "description", "keep", "sound_ms"})
    full = [row["shot"] for row in rows if not str(row["id"]).endswith(CLOSE)]
    for row in rows:
        name = row["id"]
        if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name) or len(name) > 40 or name in {s["id"] for s in made}:
            raise ValueError(f"Give each entry its own id in lowercase words joined by hyphens, not {name!r}.")
        try:
            shot = entry(row, numbered, code, index, name.endswith(CLOSE) and row["shot"] in full)
        except ValueError as exc:
            dropped.append(dict(id=name, reason=str(exc)))
            continue
        if row["sound_ms"] is not None:
            try:
                shot.update(beat(path, shot, row["sound_ms"], index))
            except ValueError as exc:
                notes.append(f"{name}: no original sound. {exc}")
        made.append(shot)
    if len(made) < 2:
        raise ValueError("Fewer than two entries can be used: " + "; ".join(f"{d['id']}, {d['reason']}" for d in dropped))
    return sorted(made, key=lambda s: s["start"]), dropped, notes


def part(shot, verdict, taken):
    """The stretch where the checker says a crop holds, as a tight entry of its own. The correction describes only that stretch."""
    begin, end = verdict["crop"]
    end = min(end, shot["available_ms"])
    name = shot["id"] if shot["id"].endswith(CLOSE) else shot["id"][:40-len(CLOSE)].rstrip("-") + CLOSE
    if end-begin < CLOSE_MS or not usable(verdict["correction"]) or (name != shot["id"] and name in taken):
        return None
    return dict(id=name, episode=shot["episode"], start=round(shot["start"]+begin/1000, 3), available_ms=end-begin,
                description=" ".join(verdict["correction"].split()), pan=shot["pan"])


def judge(folder, entries):
    """Apply the second pair of eyes. A wrong description is replaced or left out, and a bad crop becomes the full frame.
    A crop that holds for part of the shot is kept for that part."""
    verdicts = {row["id"]: row for row in answer(folder, "shots", {"id", "description", "crop", "sound", "problem", "correction"})
                if isinstance(row["id"], str)}
    if verdicts.keys() != {s["id"] for s in entries}:
        raise ValueError("Check every id in the assignment once, and no others.")
    kept, dropped, notes = [], [], []
    for shot in entries:
        v, shot = verdicts[shot["id"]], dict(shot)
        some = "pan" in shot and isinstance(v["crop"], list) and len(v["crop"]) == 2 and all(type(t) is int for t in v["crop"]) and 0 <= v["crop"][0] < v["crop"][1]
        if (v["description"] not in ("right", "wrong") or not (some or v["crop"] in (("keeps", "loses") if "pan" in shot else ("none",)))
                or v["sound"] not in (("fits", "no") if "original_ms" in shot else ("none",)) or not isinstance(v["problem"], str) or not isinstance(v["correction"], str)):
            raise ValueError(f"The answer for {shot['id']} doesn't match what was asked.")
        if some:
            tight = part(shot, v, {*verdicts, *(s["id"] for s in kept)})
            if tight:
                kept.append(tight)
                notes.append(f"{tight['id']}: phone crop for {tight['available_ms']/1000:.1f} s of the shot. {v['problem']}")
                if tight["id"] == shot["id"]:
                    continue
            v = dict(v, crop="loses", correction="")  # Its words fit the stretch, not the whole shot.
        if v["description"] == "wrong":
            if not usable(v["correction"]):
                dropped.append(dict(id=shot["id"], reason=v["problem"] or "The description was wrong."))
                continue
            shot["description"] = " ".join(v["correction"].split())
            notes.append(f"{shot['id']}: description corrected. {v['problem']}")
        if v["crop"] == "loses":
            del shot["pan"]
            notes.append(f"{shot['id']}: full frame only. {v['problem']}")
        if v["sound"] == "no":
            del shot["original_ms"], shot["gain_db"]
            notes.append(f"{shot['id']}: no original sound. {v['problem']}")
        kept.append(shot)
    return sorted(kept, key=lambda s: s["start"]), dropped, notes


# --- One run --------------------------------------------------------------------------------

def brief(run, step, task, images):
    """Write a self-contained brief. Paths, episode codes and clock times stay out of it."""
    intro, *parts = re.split(r"^## ", INSTRUCTIONS.read_text(encoding="utf-8"), flags=re.M)
    part = next(p for p in parts if p.lower().startswith(step))
    prompt = (intro.strip() + "\n\n## " + part.strip() + "\n\n## Output\n" + CONTRACTS[step] + f"\n\n## Images\n{len(images)} image files: "
              + ", ".join(i.name for i in images) + ".\n\n## Assignment\n" + task)
    folder = run/step
    (folder/"prompt.md").write_text(prompt, encoding="utf-8")
    meta = read_json(run/"run.json")
    save(run/"run.json", dict(meta, status=step, images=[i.name for i in images]))


def heard(index, a, b):
    return " ".join(line["text"] for line in index["lines"] if a <= (line["start_ms"]+line["end_ms"])/2 <= b)


def sudden(index, a, b):
    return [t-a for t in index["hits"] if a <= t < b]


def begin(idea, work, code, media, root=RUNS, episodes=EPISODES):
    idea, work = (idea or "").strip(), (work or "").strip()
    if not idea or not work or ADULT.search(idea) or not re.fullmatch(r"S\d{2}E\d{2}", code or ""):
        raise ValueError("Give a non-adult idea, the name of the show and an episode such as S01E03.")
    path, checksum = series.locate(media, {code})[code]
    home, index = study(path, checksum, episodes)
    numbered = shots(index)
    run = root / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8])
    for step in STEPS:
        (run/step).mkdir(mode=0o700, parents=True)
    save(run/"run.json", dict(idea=idea, work=work, episode=code, media=str(media.resolve()), episode_sha256=checksum, study=str(home), status="find"))
    table = "\n".join(f"{n} | {(b-a)/1000:.1f} | {', '.join(f'{t/1000:.1f}' for t in sudden(index, a, b)[:6])} | {heard(index, a, b)}"
                      for n, (a, b) in numbered.items())
    brief(run, "find", f"Show: {work}\nStory idea: {idea}\n{index['note']}\n\nShot | seconds | sudden sounds, in seconds from its start | words heard\n{table}\n",
          overview(home, index, numbered, run/"find"))
    return run


def finish(run):
    """Take the saved answer for the current step. Write the next brief, or the shot list after the last one."""
    meta = read_json(run/"run.json")
    step = meta["status"]
    if step not in STEPS:
        raise ValueError(f"This run is finished. Its list is {run/'shots.json'}.")
    if not (run/step/"answer.md").is_file():
        raise ValueError(f"Save the answer as {run/step/'answer.md'} first.")
    path, checksum = series.locate(Path(meta["media"]), {meta["episode"]})[meta["episode"]]
    if checksum != meta["episode_sha256"]:
        raise ValueError("The episode file changed after this run started. Start again.")
    index = read_json(Path(meta["study"])/"index.json")
    numbered = shots(index)
    if step == "find":
        chosen = {n: numbered[n] for n in picks(run/"find", numbered)}
        table = [dict(shot=n, length_ms=b-a, sudden_sounds_ms=sudden(index, a, b), words_heard=heard(index, a, b)) for n, (a, b) in chosen.items()]
        images = strips(path, chosen, run/"describe")
        save(run/"picks.json", list(chosen))
        brief(run, "describe", json.dumps(dict(show=meta["work"], story_idea=meta["idea"], phone_width=round(crop_width(index["dar"])), shots=table),
                                       ensure_ascii=False), images)
    elif step == "describe":
        chosen = {n: numbered[n] for n in read_json(run/"picks.json")}
        entries, dropped, notes = describe(run/"describe", path, chosen, meta["episode"], index)
        images = proofs(path, entries, run/"check")
        save(run/"described.json", dict(shots=entries, dropped=dropped, notes=notes))
        brief(run, "check", json.dumps(dict(show=meta["work"], shots=[dict(id=s["id"], length_ms=s["available_ms"], description=s["description"],
                                                                           sound_ms=s.get("original_ms")) for s in entries]), ensure_ascii=False), images)
    else:
        earlier = read_json(run/"described.json")
        kept, dropped, notes = judge(run/"check", earlier["shots"])
        result = dict(work=meta["work"], shots=kept)
        crafter.shot_choices(result)
        save(run/"shots.json", result)
        report(run, kept, earlier["dropped"]+dropped, earlier["notes"]+notes, index["note"])
        save(run/"run.json", dict(meta, status="done"))
    return run


def report(run, kept, dropped, notes, note):
    seconds = sum(min(6000, s["available_ms"]) for s in kept)/1000
    lines = [f"# {len(kept)} checked shots", "",
             f"{sum('pan' in s for s in kept)} fit a phone crop, the rest need the full frame. {sum('original_ms' in s for s in kept)} can play the show's own sound.", ""]
    if len(kept) < 16 or seconds < 85:
        lines += ["This may be too little for a 70 second cut. Start another run with a wider idea if Crafter runs short.", ""]
    if dropped:
        lines += ["**Left out**", "", *(f"- {d['id']}: {d['reason']}" for d in dropped), ""]
    if notes or note:
        lines += ["**Changed or worth knowing**", "", *(f"- {n}" for n in [*notes, note] if n), ""]
    (run/"report.md").write_text("\n".join(lines), encoding="utf-8")


def handed(run):
    meta = read_json(run/"run.json")
    if meta["status"] == "done":
        print((run/"report.md").read_text(encoding="utf-8"))
        print(run/"shots.json")
        return
    folder = run/meta["status"]
    print(f"Give a fresh agent only {folder/'prompt.md'} and the {len(meta['images'])} images beside it.\n"
          f"Save its reply as {folder/'answer.md'}\nThen run ./spotter --finish {run}")


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(prog="spotter", description=__doc__)
    parser.add_argument("idea", nargs="?", help="Story idea from the picker or creator")
    parser.add_argument("--work", help="Name of the show")
    parser.add_argument("--episode", help="Episode code, such as S01E03")
    parser.add_argument("--media", type=Path, help="Local show folder")
    parser.add_argument("--frames", action="store_true", help="Let the hosted agent see small stills and the dialogue")
    step = parser.add_mutually_exclusive_group()
    step.add_argument("--handoff", action="store_true", help="Write the first brief for a fresh agent to answer")
    step.add_argument("--finish", type=Path, metavar="RUN", help="Take the saved answer.md and move on to the next step")
    args = parser.parse_args()
    try:
        if args.finish:
            if args.idea or args.work or args.episode or args.media or args.frames:
                raise ValueError("--finish uses the idea and episode saved with the run.")
            run = args.finish.parent if args.finish.name in STEPS else args.finish
            handed(finish(run))
            return
        if not args.media or args.handoff == args.frames:
            raise ValueError("Give --media, and either --handoff or --frames.")
        run = begin(args.idea, args.work, args.episode, args.media)
        while not args.handoff and read_json(run/"run.json")["status"] in STEPS:
            meta = read_json(run/"run.json")
            folder = run/meta["status"]
            print(folder, flush=True)
            reply = agent.ask((folder/"prompt.md").read_text(encoding="utf-8"), folder, [folder/name for name in meta["images"]])
            (folder/"answer.md").write_text(reply+"\n", encoding="utf-8")
            finish(run)
        handed(run)
    except (ValueError, TypeError, AttributeError, KeyError, OSError, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
