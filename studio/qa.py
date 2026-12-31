"""Check a finished private cut. This Mac measures, listens and reads. A fresh agent judges the picture and story."""
import argparse
from array import array
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from difflib import SequenceMatcher
import hashlib
from itertools import product
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from uuid import uuid4

from scout.storage import digest
from . import agent, heart, roughcut
from .animate import CUTS as LENGTHS

ROOT = Path(__file__).resolve().parents[1]
INSTRUCTIONS = Path(__file__).with_name("reviewer.md")
SENSES = Path(__file__).with_name("Senses.swift")
RUNS = ROOT / ".studio" / "qa-runs"
CACHE = ROOT / ".cache" / "senses"
FONT = "/System/Library/Fonts/Supplemental/Arial.ttf"
RATE = 16000
CHECKS = ("file", "narration", "subtitles", "picture", "story")  # The reviewer owns the last two.
SMALL = {"a", "an", "and", "the", "of", "to", "in", "it", "is", "so", "but", "i", "on", "at", "he", "as"}
CONTRACT = """Return only one JSON object, without markdown fences, with these keys.
"first_notice": what you noticed first, in one sentence.
"checks": {"picture": ..., "story": ...}, each "pass", "fix" or "missing". Use "missing" if you had no frames
or could not make the check. Use "fix" exactly when that check has a finding with severity "fix".
"findings": a list of {"check", "severity", "start_ms", "end_ms", "problem", "fix"}. check is one of
file, narration, subtitles, picture, story. severity is "fix" or "note". Times are whole milliseconds
inside the cut. problem and fix are one or two plain sentences each.
"limitations": a list of anything you could not check. No other keys."""


def finding(check, severity, start, end, problem, fix):
    return dict(check=check, severity=severity, start_ms=int(start), end_ms=int(end), problem=problem, fix=fix)


# --- What the Mac can measure ---------------------------------------------------------------

def measure(video):
    """Decode everything once. The picture area leaves out the title and subtitle bands."""
    result = roughcut._run(
        ["-progress", "pipe:1", "-i", str(video), "-map", "0:v:0", "-map", "0:a:0",
         "-vf", "crop=iw:ih*0.6:0:ih*0.12,scale=360:-2,freezedetect=n=-65dB:d=1.5,"
                "crop=iw*0.83:ih*0.44:iw*0.08:ih*0.28,blackdetect=d=0.08:pic_th=0.995",
         "-af", "ebur128=peak=true:framelog=quiet,silencedetect=n=-45dB:d=1.2", "-f", "null", "-"],
        "Couldn't decode the whole cut. Render it again.", timeout=240)
    log, clock = result.stderr, re.search(r"Duration: (\d+):(\d+):([\d.]+)", result.stderr)
    stream = re.search(r"Stream #0:\S+ Video: (\w+).*?, (\d{2,5})x(\d{2,5})\b.*?, ([\d.]+) fps", log)
    frames = re.findall(r"^frame=(\d+)", result.stdout, re.M)
    loud = re.findall(r"^\s+I:\s+(-?[\d.]+|-inf) LUFS", log, re.M)
    peak = re.findall(r"^\s+Peak:\s+(-?[\d.]+|-inf) dBFS", log, re.M)
    if not (clock and stream and frames and loud and peak):
        raise ValueError("Couldn't read the cut's picture and sound details.")
    end = round((int(clock[1])*3600 + int(clock[2])*60 + float(clock[3]))*1000)
    def spans(kind):
        starts = re.findall(kind + r"_start: ?(-?[\d.]+)", log)
        ends = re.findall(kind + r"_end: ?([\d.]+)", log)
        return [[max(0, round(float(a)*1000)), min(end, round(float(b)*1000))]
                for a, b in zip(starts, ends + [end/1000]*(len(starts)-len(ends)))]
    return dict(duration_ms=end, codec=stream[1], width=int(stream[2]), height=int(stream[3]), fps=float(stream[4]),
                frames=int(frames[-1]), loudness=float(loud[-1]), peak=float(peak[-1]),
                blank=spans("black"), frozen=spans(r"freezedetect\.freeze"), silent=spans("silence"))


def technical(m, platform):
    end, out = m["duration_ms"], []
    def add(problem, fix, a=0, b=end, check="file", severity="fix"):
        out.append(finding(check, severity, a, b, problem, fix))
    if (m["codec"], m["width"], m["height"]) != ("h264", 1080, 1920):
        add(f"The file is {m['codec']} at {m['width']} × {m['height']}.", "Export H.264 at 1080 × 1920.")
    if platform:
        low, high = LENGTHS[platform]
        if not low <= end <= high:
            add(f"The {platform} cut runs {end/1000:.1f} s, outside {low//1000}–{high//1000} s.", "Trim or extend the script.")
    if abs(m["frames"]*1000/m["fps"] - end) > 250:
        add("The picture and sound have different lengths.", "Render the cut again.")
    if not -17 <= m["loudness"] <= -13:
        add(f"The sound measures {m['loudness']:.1f} LUFS.", "Bring it near −14 LUFS.")
    if m["peak"] > -0.5:
        add(f"The sound peaks at {m['peak']:.1f} dBFS and may distort.", "Lower the peaks under −1 dBFS.")
    for a, b in m["blank"]:
        add("The picture area is blank or almost black.", "Show the shot, or replace it with one that reads on a phone.", a, b)
    for a, b in m["frozen"]:
        add(f"The picture barely moves for {(b-a)/1000:.1f} s.", "Trim the hold or use a longer shot.", a, b,
            severity="fix" if b-a > 2500 else "note")
    for a, b in m["silent"]:
        last = b >= end-150
        if b-a > (2000 if last else 1200):
            add(f"There are {(b-a)/1000:.1f} s of silence.", "Close the gap or let a sound carry it.", a, b, "narration")
    return out


def cues(path):
    out = []
    for block in re.split(r"\n\s*\n", path.read_text(encoding="utf-8").strip()):
        lines = block.splitlines()
        clock = re.fullmatch(r"(\d+):(\d\d):(\d\d),(\d{3}) --> (\d+):(\d\d):(\d\d),(\d{3})", lines[1].strip()) if len(lines) > 2 else None
        if not clock:
            raise ValueError("Couldn't read the subtitle file.")
        a, b = ([int(v) for v in clock.groups()[i:i+4]] for i in (0, 4))
        out.append(dict(start_ms=((a[0]*60+a[1])*60+a[2])*1000+a[3], end_ms=((b[0]*60+b[1])*60+b[2])*1000+b[3],
                        text="\n".join(lines[2:])))
    return out


def words(text):
    """Compare what is said, so "1932," matches "nineteen thirty-two" and "kid's" matches "kids"."""
    return re.findall(r"[^\W_]+", heart.aloud(text.replace("%", " percent")).lower().replace("'", "").replace("’", ""))


def alike(a, b):
    return SequenceMatcher(None, "".join(a), "".join(b), autojunk=False).ratio()


def speech_starts(samples, at):
    """The sound jumps right here, after a pause. Music under the pause doesn't hide the jump."""
    def power(a, b):
        part = samples[max(0, a)*RATE//1000:b*RATE//1000]
        return sum(v*v for v in part) / max(1, len(part))
    return power(at, at+250) > 10 * power(at-150, at-20)


def within(cue, beats):
    middle = (cue["start_ms"]+cue["end_ms"])/2
    return any(a <= middle < b for a, b in beats)


def compare(subtitles, heard, beats, end, samples=()):
    """Match the subtitles to the voice. Small slips by the transcriber become notes, not fixes. So do slips inside the
    show's own dialogue, because a film's music and shouting mislead it far more often than Heart does."""
    said = [(w, i) for i, cue in enumerate(subtitles) for w in words(cue["text"])]
    voice = [(w, h) for h in heard for w in words(h["text"])]
    match = SequenceMatcher(None, [w for w, _ in said], [w for w, _ in voice], autojunk=False)
    out, starts = [], {}
    first = {}
    for n, (_, i) in enumerate(said):
        first.setdefault(i, n)
    for op, a, b, c, d in match.get_opcodes():
        if op == "equal":
            for n in range(a, b):
                if first[said[n][1]] == n:
                    starts[said[n][1]] = voice[c+n-a][1]
            continue
        lost, extra = [w for w, _ in said[a:b]], [w for w, _ in voice[c:d]]
        if lost:
            at = [subtitles[i] for _, i in said[a:b]]
            span = at[0]["start_ms"], min(end, at[-1]["end_ms"])
            text, show = " ".join(lost), all(within(cue, beats) for cue in at)
            if not extra:
                if not set(lost) <= SMALL:
                    out.append(finding("narration", "fix" if len(lost) > 2 and not show else "note", *span,
                                       f"“{text}” is in the subtitles, but the voice wasn't heard saying it.",
                                       "Listen here. Correct the subtitle if it is wrong." if show else
                                       "Listen here. Speak the line again if the words are missing."))
            elif alike(lost, extra) < .5 and not set(lost) <= SMALL:
                out.append(finding("narration", "fix" if len(lost) > 3 and not show else "note", *span,
                                   f"The subtitles say “{text}”. It was heard as “{' '.join(extra)}”.",
                                   "Listen here. Correct the subtitle if it is wrong." if show else
                                   "Listen here. Respell the word for the voice if it is wrong."))
        else:
            loose = [(w, h) for w, h in voice[c:d] if not any(s-300 <= h["start_ms"] < e+300 for s, e in beats)]
            if len(loose) > 2:
                out.append(finding("subtitles", "fix", loose[0][1]["start_ms"], min(end, loose[-1][1]["end_ms"]),
                                   f"“{' '.join(w for w, _ in loose)}” is spoken without a subtitle.",
                                   "Add the words, or remove the speech."))
    # The transcriber can count the pause before a word as part of it, so allow for that before calling a subtitle late.
    drift = {i: subtitles[i]["start_ms"]-h["start_ms"] for i, h in starts.items()
             if subtitles[i]["start_ms"] < h["start_ms"]-700
             or subtitles[i]["start_ms"] > min(h["start_ms"]+1000, max(h["start_ms"]+700, h["end_ms"]+100))}
    if len(drift) > 5 and len({late > 0 for late in drift.values()}) == 1:  # The whole track has slipped. Say so once.
        usual = sorted(drift.values())[len(drift)//2]
        out.append(finding("subtitles", "fix", subtitles[min(drift)]["start_ms"], min(end, subtitles[max(drift)]["end_ms"]),
                           f"{len(drift)} subtitles run about {abs(usual)/1000:.1f} s {'after' if usual > 0 else 'before'} the voice.",
                           "Line the voice and subtitles up again."))
        drift = {}
    for i, late in drift.items():
        cue, at = subtitles[i], starts[i]["start_ms"]
        if 0 < late < 1000 and speech_starts(samples, cue["start_ms"]):
            continue  # Over music, the transcriber can put a word in the pause before it.
        if (late < 0 and within(cue, beats) and speech_starts(samples, cue["start_ms"])
                and not any(cue["start_ms"]-100 <= h["start_ms"] < at for _, h in voice)):
            continue  # "I… am sorry." An actor pauses after a word, and the transcriber puts it after the pause.
        out.append(finding("subtitles", "fix", min(at, cue["start_ms"]), min(end, cue["end_ms"]),
                           f"“{' '.join(cue['text'].split())}” appears {abs(late)/1000:.1f} s {'after' if late > 0 else 'before'} it is spoken.",
                           "Move the subtitle to the words."))
    return out


def reading(subtitles, end):
    out, last = [], 0
    for cue in subtitles:
        a, b, text = cue["start_ms"], cue["end_ms"], " ".join(cue["text"].split())
        if a < last or b <= a or b > end+60:
            out.append(finding("subtitles", "fix", min(a, end-1), min(max(b, a+1), end), f"The timing of “{text}” overlaps another subtitle or runs past the end.",
                               "Correct its start and end."))
        elif len(text)*1000/(b-a) > 27:
            out.append(finding("subtitles", "note", a, b, f"“{text}” is on screen for only {(b-a)/1000:.1f} s.", "Give it longer or shorten it."))
        last = b
    return out


def lettering(text, seen):
    """Where each line of a subtitle sits, or the first line that can't be read. The show's name above the picture
    can repeat a line, so choose the lettering that sits together, then the lowest."""
    found = []
    for line in text.split("\n"):
        scores = [(alike(words(line), words(t["text"])), t["box"]) for t in seen]
        best = max((s for s, _ in scores), default=0)
        if best < .7:
            return None, line
        found.append([box for s, box in scores if s >= max(.7, best-.05)])
    tops = lambda boxes: [b["y"] for b in boxes]
    return min(product(*found), key=lambda boxes: (max(tops(boxes)) - min(tops(boxes)), -min(tops(boxes)))), None


def on_screen(subtitles, seen, sure=True):
    """Check the burned-in lettering in the middle of each subtitle, and any face behind it.
    The plainer reader misses good lettering, so what it can't read is a question for the reviewer."""
    out = []
    for cue, frame in zip(subtitles, seen):
        a, b = cue["start_ms"], cue["end_ms"]
        boxes, unread = lettering(cue["text"], frame["text"])
        if unread is not None and not sure:
            out.append(finding("subtitles", "note", a, b, f"The plainer reader couldn't read “{unread}”.",
                               "Look at it on the subtitles sheet. It needs a fix if it is hard to read, cut off or over a face."))
        elif unread is not None:
            out.append(finding("subtitles", "fix", a, b, f"“{unread}” couldn't be read on screen.",
                               "Move the subtitle off the busy area or the lettering behind it."))
        else:
            x, y = min(t["x"] for t in boxes), min(t["y"] for t in boxes)
            right, low = max(t["x"]+t["w"] for t in boxes), max(t["y"]+t["h"] for t in boxes)
            if x < 30 or right > 940 or low > 860:
                out.append(finding("subtitles", "fix", a, b, f"“{' '.join(cue['text'].split())}” runs into the edge or the app's buttons.",
                                   "Break the line or move it up."))
            for face in frame["faces"]:
                wide = min(right, face["x"]+face["w"]) - max(x, face["x"])
                tall = min(low, face["y"]+face["h"]) - max(y, face["y"])
                if wide > 0 and tall > 0 and wide*tall > .2*face["w"]*face["h"]:
                    out.append(finding("subtitles", "fix", a, b, f"“{' '.join(cue['text'].split())}” covers a face.",
                                       "Move the subtitle to the other end of the frame."))
                    break
    return out


def level(samples, start, end):
    """The loudest 0.4 s of a span, in dB."""
    part, size = samples[start*RATE//1000:end*RATE//1000], RATE*2//5
    best = max((sum(v*v for v in part[i:i+size:4]) / len(part[i:i+size:4]) for i in range(0, max(1, len(part)-size//2), size//2)
                if part[i:i+size]), default=0)
    return 10 * _log(best)


def _log(power):
    from math import log10
    return log10(max(power, 1e-9))


def loudness_of(beats, samples, subtitles):
    """A beat of original sound must be heard without jumping out of the narration. The show's own lines have
    subtitles too, but they aren't the narration."""
    voice = sorted(level(samples, c["start_ms"], c["end_ms"]) for c in subtitles if not within(c, beats))
    if not voice:
        return []
    usual, out = voice[len(voice)//2], []
    for a, b in beats:
        gap = level(samples, a, b) - usual
        if gap < -40:
            out.append(finding("narration", "fix", a, b, "Narration stops here, but there is no original sound to hear.",
                               "Choose a moment with a sound, or keep talking."))
        elif gap < -14 or gap > 5:
            out.append(finding("narration", "fix", a, b, f"The original sound here is {abs(gap):.0f} dB {'quieter' if gap < 0 else 'louder'} than the narration.",
                               f"Change its gain by about {-gap-3:+.0f} dB."))
    return out


def music_under(render, end):
    """The studio measures its music through a phone-like filter while it is still apart from the voice."""
    if "music_db" not in render:
        return []
    under = render["music_db"]
    if under is None:
        return [finding("narration", "note", 0, end, "There is no music under this cut.",
                        "Shorten the original sound to leave it room, or render again.")]
    if -20 <= under <= -8:
        return []
    return [finding("narration", "fix", 0, end, f"The music is {-under:.0f} dB under the narration on a phone speaker, too "
                    + ("quiet to hear." if under < -20 else "loud to talk over."), "Bring it to about 12 dB under and render again.")]


def takes(scenes):
    """Each stretch of original sound. An exchange plays over several scenes, and one of them may be a silent look."""
    out = []
    for s in scenes:
        if s["original"] and s.get("joined"):
            out[-1][1] = s["end_ms"]
        elif s["original"]:
            out.append([s["start_ms"], s["end_ms"]])
    return out


def pauses(subtitles):
    """Without a scene list, a long subtitle gap between lines is taken as original sound."""
    return [[a["end_ms"], b["start_ms"]] for a, b in zip(subtitles, subtitles[1:]) if b["start_ms"]-a["end_ms"] > 1000]


# --- On-device listening and reading --------------------------------------------------------

def _senses(*args, lines=(), timeout=240):
    """Apple's own speech and vision tools. The cut never leaves this Mac."""
    binary = CACHE / ("senses-" + hashlib.sha256(SENSES.read_bytes()).hexdigest()[:16])
    try:
        if not binary.is_file():
            CACHE.mkdir(mode=0o700, parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
                made = Path(tmp) / "senses"
                subprocess.run(["swiftc", "-O", "-module-cache-path", str(CACHE / "Swift"), str(SENSES), "-o", str(made)],
                               check=True, capture_output=True, timeout=240)
                made.replace(binary)
        result = subprocess.run([str(binary), *args], input="".join(f"{line}\n" for line in lines), text=True,
                                capture_output=True, check=True, timeout=timeout)
        return [json.loads(line) for line in result.stdout.splitlines()]
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def hear(wav):
    found = _senses("hear", str(wav))
    return found[0] if found else None


def look(frames):
    """Read every frame, and say which reader did. macOS can lose the careful one until a restart."""
    for args in (["look"], ["look", "fast"]):
        if len(args) == 1 and not _senses(*args, lines=frames[:1], timeout=20):
            continue
        found = _senses(*args, lines=frames)
        if found and len(found) == len(frames):
            return found, args[-1]
    return None, None


def faces(frames):
    """Where the faces are in each frame, in thousandths of it, or None without Apple's tools."""
    found = _senses("look", "fast", lines=frames)
    return [frame["faces"] for frame in found] if found and len(found) == len(frames) else None


def _pick(times, fps):
    return "+".join(f"eq(n,{n})" for n in sorted({int(t*fps/1000) for t in times}))


def _label(size):
    return (f"drawtext=fontfile={FONT}:text='%{{pts\\:hms}}':x=6:y=6:fontsize={size}:fontcolor=white:"
            "box=1:boxcolor=black@0.7:boxborderw=5")


def pictures(video, m, subtitles, marks, folder):
    """One pass for the audio, the frame under every subtitle and labelled contact sheets."""
    fps, step = m["fps"], max(750, m["duration_ms"]/72)
    middles = [min(m["duration_ms"]-60, (c["start_ms"]+c["end_ms"])//2) for c in subtitles]
    every = [n*step for n in range(int(m["duration_ms"]//step)+1) if n*step < m["duration_ms"]-60]
    jobs = [("cue-%03d.jpg", middles, "scale=540:-2"),
            ("sheet-%d.jpg", every, f"scale=216:-2,{_label(20)},tile=8x3:padding=4")]
    if marks:
        jobs.append(("marks-%d.jpg", [t for k in marks for t in (k["start_ms"]+80, (k["start_ms"]+k["end_ms"])//2, k["end_ms"]-80)],
                     f"scale=400:-2,{_label(26)},tile=3x2:padding=4"))
    graph = [f"[0:v]split={len(jobs)}" + "".join(f"[s{i}]" for i in range(len(jobs)))]
    outputs = []
    for i, (name, times, chain) in enumerate(jobs):
        graph.append(f"[s{i}]select='{_pick(times, fps)}',{chain}[o{i}]")
        outputs += ["-map", f"[o{i}]", "-fps_mode", "passthrough", "-q:v", "3", str(folder / name)]
    roughcut._run(["-i", str(video), "-filter_complex", ";".join(graph), *outputs,
                   "-map", "0:a:0", "-ac", "1", "-ar", str(RATE), "-c:a", "pcm_s16le", str(folder / "voice.wav")],
                  "Couldn't take frames from the cut.", timeout=240)
    # Two short subtitles can share a frame. Give each its own path.
    order = sorted({int(t*fps/1000) for t in middles})
    stills = [folder / f"cue-{order.index(int(t*fps/1000))+1:03}.jpg" for t in middles]
    return stills, sorted(folder.glob("sheet-*.jpg")) + sorted(folder.glob("marks-*.jpg")), step


# --- One review -----------------------------------------------------------------------------

def save(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _record(video, sha):
    """Scene list saved with the cut. Ignore one that belongs to an earlier export."""
    path = video.with_suffix(".json")
    data = read(path) if path.is_file() else {}
    return data if isinstance(data, dict) and data.get("render_sha256") == sha else {}


def _same(other, sha):
    return other.is_file() and digest(other) == sha


def unique(videos):
    """One review covers every copy of a file, because a verdict belongs to its exact bytes."""
    return list({digest(video): video for video in videos}.values())


def prepare(video, frames=False, instructions=INSTRUCTIONS, root=RUNS):
    """Make every local check and write the brief for the independent reviewer."""
    srt = video.with_suffix(".srt")
    if video.is_symlink() or not video.is_file() or not srt.is_file():
        raise ValueError(f"Keep {video.name} and {srt.name} together.")
    sha, subtitles = digest(video), cues(srt)
    if not subtitles:
        raise ValueError("The subtitle file is empty.")
    render = _record(video, sha)
    scenes = render.get("scenes", [])
    platform = next((p for p in LENGTHS if p in video.stem), None)
    if any(p != platform and _same(video.with_name(video.name.replace(platform, p)), sha) for p in LENGTHS if platform):
        platform = "tiktok"  # One cut for both platforms is made to the TikTok length.
    folder = root / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8])
    folder.mkdir(mode=0o700, parents=True)
    m = measure(video)
    end = m["duration_ms"]
    stills, sheets, step = pictures(video, m, subtitles, [k for s in scenes for k in s["marks"]], folder)
    with ThreadPoolExecutor(2) as pool:
        heard, seen = pool.submit(hear, folder / "voice.wav"), pool.submit(look, stills)
        heard, (seen, reader) = heard.result(), seen.result()
    samples = array("h", (folder / "voice.wav").read_bytes()[-(end*RATE//1000)*2:])
    if sys.byteorder != "little":
        samples.byteswap()
    beats = takes(scenes) if scenes else pauses(subtitles)

    limits = ["No person has listened to this cut. The Mac transcribed the voice, which can miss an odd tone or stress."]
    if not scenes:
        limits.append("No scene list matches this file, so findings can't name a scene.")
    found = technical(m, platform) + reading(subtitles, end) + loudness_of(beats, samples, subtitles) + music_under(render, end)
    checks = dict(file="pass", narration="pass", subtitles="pass", picture="missing", story="missing")
    if heard is None:
        checks["narration"] = "missing"
        limits.append("The voice wasn't compared with the subtitles. It needs macOS 26, Xcode and the English speech model.")
    else:
        found += compare(subtitles, heard, beats, end, samples)
    if seen is None:
        checks["subtitles"] = "missing"
        limits.append("The burned-in subtitles weren't read. It needs macOS 26 and Xcode.")
    else:
        read = on_screen(subtitles, seen, reader != "fast")
        found += read
        if reader == "fast":
            limits.append("The burned-in subtitles were read with macOS's plainer reader, because the careful one wasn't working.")
            doubts = [s for c, s in zip(subtitles, stills) if any(f["severity"] == "note" and f["start_ms"] == c["start_ms"] for f in read)]
            if doubts:
                sheets += _enlarge(doubts, folder)
                if not frames:
                    checks["subtitles"] = "missing"
    found.sort(key=lambda f: f["start_ms"])
    for old in stills:
        old.unlink(missing_ok=True)
    (folder / "voice.wav").unlink()

    task = dict(title=render.get("title", video.stem), platform=platform, duration_ms=end,
                subtitles=[dict(c, text=" ".join(c["text"].split())) for c in subtitles],
                original_sound=beats, notes_from_this_mac=found)
    if scenes:
        task["scenes"] = [dict({k: s[k] for k in ("start_ms", "end_ms", "line", "says", "label", "shot", "marks") if s.get(k)}, original_sound=s["original"])
                          for s in scenes]
    if frames:
        pics = (f"{len(sheets)} image files: " + ", ".join(p.name for p in sheets) + f". sheet files hold one frame every {step/1000:.2f} s, "
                "left to right and top to bottom, each stamped with its time. marks files show the start, middle and end of each ring or arrow, one per row. "
                "subtitles files enlarge only the lines this Mac couldn't read, in the order of its notes.")
    else:
        pics = 'None were supplied. Set the picture check to "missing" and judge the story from the text.'
    prompt = (instructions.read_text(encoding="utf-8").strip() + "\n\n## Output\n" + CONTRACT + "\n\n## Frames\n" + pics
              + "\n\n## Cut\n" + json.dumps(task, ensure_ascii=False))
    (folder / "prompt.md").write_text(prompt, encoding="utf-8")
    run = dict(video=str(video.resolve()), platform=platform, frames=[p.name for p in sheets] if frames else [],
               prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(), measured=m, scenes=scenes,
               report=dict(schema_version=1, run_id=folder.name, episode_id=render.get("episode_id"), revision=render.get("revision"),
                           render_id=render.get("render_id"), render_sha256=sha, platform=platform, first_notice="",
                           checks=checks, findings=found, limitations=limits))
    save(folder / "run.json", run)
    _publish(folder, run["report"], scenes)
    return folder


def _enlarge(stills, folder):
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        for i, still in enumerate(stills):
            shutil.copy(still, Path(tmp) / f"{i:03}.jpg")
        roughcut._run(["-i", str(Path(tmp) / "%03d.jpg"), "-vf", "scale=400:-2,tile=3x2:padding=4", "-fps_mode", "passthrough",
                       "-q:v", "3", str(folder / "subtitles-%d.jpg")], "Couldn't enlarge the unread subtitles.")
    return sorted(folder.glob("subtitles-*.jpg"))


def judge(answer, end, seen):
    """Accept only a complete, consistent answer about this cut."""
    if (not isinstance(answer, dict) or answer.keys() != {"first_notice", "checks", "findings", "limitations"}
            or not isinstance(answer["checks"], dict) or answer["checks"].keys() != {"picture", "story"}
            or not all(v in ("pass", "fix", "missing") for v in answer["checks"].values())
            or not isinstance(answer["findings"], list) or not isinstance(answer["limitations"], list)):
        raise ValueError("The review is missing a check or has unknown parts.")
    texts = [answer["first_notice"], *answer["limitations"]]
    for f in answer["findings"]:
        if (not isinstance(f, dict) or f.keys() != {"check", "severity", "start_ms", "end_ms", "problem", "fix"}
                or f["check"] not in CHECKS or f["severity"] not in ("fix", "note")
                or type(f["start_ms"]) is not int or type(f["end_ms"]) is not int
                or not 0 <= f["start_ms"] < f["end_ms"] <= end + 100):
            raise ValueError("A finding needs a check, a severity and times inside the cut.")
        f["end_ms"] = min(f["end_ms"], end)
        texts += [f["problem"], f["fix"]]
    if not all(isinstance(t, str) and 0 < len(t.strip()) <= 1000 for t in texts):
        raise ValueError("Write each part of the review in a sentence or two.")
    for check, result in answer["checks"].items():
        if (result == "fix") != any(f["check"] == check and f["severity"] == "fix" for f in answer["findings"]):
            raise ValueError(f"The {check} result doesn't match its findings.")
    checks = dict(answer["checks"])
    if not seen:
        checks["picture"] = "missing"
    return checks


def status(checks, stale=False):
    if stale:
        return "incomplete"
    return "revise" if "fix" in checks.values() else "incomplete" if "missing" in checks.values() else "pass"


def _publish(folder, report, scenes, stale=False):
    """Name the scene, settle each check and write the report for people and code."""
    for f in report["findings"]:
        if f["severity"] == "fix":
            report["checks"][f["check"]] = "fix"
        f["scene_id"] = next((s["scene_id"] for s in scenes if s["start_ms"] <= f["start_ms"] < s["end_ms"]), None)
    report["status"] = status(report["checks"], stale)
    report["reviewed_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    save(folder / "report.json", report)
    lines = [f"# {report['status'].capitalize()}", ""]
    if report["first_notice"]:
        lines += [f"Noticed first: {report['first_notice']}", ""]
    lines += [" · ".join(f"{k} {v}" for k, v in report["checks"].items()), ""]
    for f in sorted(report["findings"], key=lambda f: (f["severity"] == "note", f["start_ms"])):
        t = f["start_ms"]/1000
        lines.append(f"- **{int(t//60)}:{t%60:04.1f} {f['severity']}, {f['check']}.** {f['problem']} {f['fix']}")
    lines += ["", *("- Not checked: " + text for text in report["limitations"]), ""]
    (folder / "report.md").write_text("\n".join(lines), encoding="utf-8")


def finish(folder):
    """Combine the reviewer's saved answer with the local checks, for the same unchanged file only."""
    run = read(folder / "run.json")
    if not (folder / "answer.md").is_file():
        raise ValueError(f"Save the review as {folder/'answer.md'} first.")
    report, video = json.loads(json.dumps(run["report"])), Path(run["video"])
    answer = json.loads(agent.plain((folder / "answer.md").read_text(encoding="utf-8")))
    checks = judge(answer, run["measured"]["duration_ms"], run["frames"])
    report["checks"].update(checks)
    report["first_notice"] = answer["first_notice"]
    report["findings"] = sorted(report["findings"] + answer["findings"], key=lambda f: f["start_ms"])
    report["limitations"] += answer["limitations"]
    stale = not video.is_file() or digest(video) != report["render_sha256"]
    if stale:
        report["limitations"].append("The cut changed after this review started. Review the new file.")
    _publish(folder, report, run["scenes"], stale)
    return folder


def find(path):
    """A single cut, a pair, or a Crafter run with its pair in cuts/."""
    if path.is_file():
        return [path]
    pair = [d / f"{p}.mp4" for d in (path, path / "cuts") for p in LENGTHS if (d / f"{p}.mp4").is_file()]
    if not pair:
        raise ValueError(f"No youtube.mp4 or tiktok.mp4 in {path}.")
    return pair


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(prog="qa", description=__doc__)
    parser.add_argument("path", type=Path, nargs="?", help="A cut, a folder with both cuts, or a Crafter run")
    parser.add_argument("--frames", action="store_true", help="Let the hosted reviewer see still frames from the cut")
    parser.add_argument("--instructions", type=Path, default=INSTRUCTIONS, help="Alternate reviewer instructions")
    step = parser.add_mutually_exclusive_group()
    step.add_argument("--handoff", action="store_true", help="Make the local checks and write the brief for a fresh agent")
    step.add_argument("--finish", type=Path, metavar="RUN", help="Combine a saved answer.md with the local checks")
    args = parser.parse_args()
    if bool(args.path) == bool(args.finish):
        parser.error("Give a cut to review, or --finish with a run.")
    try:
        if args.finish:
            folders = [finish(args.finish)]
        else:
            with ThreadPoolExecutor(2) as pool:
                folders = list(pool.map(lambda v: prepare(v, args.frames, args.instructions), unique(find(args.path))))
            if not args.handoff:
                for folder in folders:
                    images = [folder / name for name in read(folder / "run.json")["frames"]]
                    (folder / "answer.md").write_text(agent.ask((folder / "prompt.md").read_text(encoding="utf-8"), folder, images) + "\n",
                                                      encoding="utf-8")
                    finish(folder)
    except (ValueError, KeyError, TypeError, OSError, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))
    for folder in folders:
        print(folder)
        print((folder / "report.md").read_text(encoding="utf-8"))
        if args.handoff:
            shown = read(folder / "run.json")["frames"]
            print(f"Give a fresh agent only prompt.md{' and ' + ', '.join(shown) if shown else ''} from that folder.\n"
                  f"Save its reply there as answer.md, then run ./qa --finish {folder}\n")


if __name__ == "__main__":
    main()
