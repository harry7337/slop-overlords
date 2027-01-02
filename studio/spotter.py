"""Turn a story idea and one local episode into a checked shot list for Crafter."""
import argparse
from array import array
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from difflib import SequenceMatcher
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
import wave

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
CLOSE, SQUARE = "-close", "-square"  # The endings of a tight version's id, for a phone crop and a square one.
CLOSE_MS = 1000  # The shortest stretch worth cropping on its own.
LITTLE = {"a", "an", "the", "of", "and", "his", "her", "their"}
HEART_DB = -19  # The loudest 0.4 s of a usual Heart line, in dBFS. QA likes a beat about 3 dB under it.
TEXT = ("subrip", "ass", "ssa", "mov_text", "webvtt")
TALK = (1500, 24000)  # The shortest and longest exchange that may play with its own sound, in ms.
ROOM = 4000  # Sound to hear either side of the shots an exchange was picked from. Its first word may start before them.
SLIVER = 500  # Less of another shot than this, at either end of an exchange, looks like a mistake.
VIEW_MS = 1200  # The shortest time a conversation stays on one person before the crop moves to the other.
LOW, HIGH = (730, 825), (125, 210)  # Where two lines of subtitles sit at the bottom or the top, in thousandths of the height.
NEAR_MS = 180000  # How far either side of a quote to look when a story is about one scene.
SOUND = {"narration": "narrated, after an exchange that opens it, with another where the show says it better",
         "dialogue": "mostly the show's own dialogue, and it opens on an exchange. The exchanges matter most here, and the shots only have to cover the links and the ending"}
ENOUGH, THIN = 100, 80  # Seconds of footage. A video takes 65 to 90, and Crafter needs a choice.
TALKED = 60  # Seconds of exchanges for a video led by its dialogue. Crafter needs 50, and one may be turned away later.
CONTRACTS = dict(
    find="""Return only one JSON object, without markdown fences.
{"picks": [{"shot": 12, "why": "..."}],
 "exchanges": [{"id": "who-took-it", "from_shot": 40, "to_shot": 46, "words": "Who took it? Not me.", "why": "..."}]}
shot, from_shot and to_shot are numbers from the table. Use each shot once in picks. why is one short sentence.
id is unique, in lowercase words joined by hyphens. words is every word of the exchange, in order. No other keys.""",
    describe="""Return only one JSON object, without markdown fences: {"shots": [...], "parts": [...], "exchanges": [...]}.
Each entry in shots has exactly these keys.
{"shot": 12, "id": "cat-on-table", "from_ms": 0, "to_ms": 3400, "description": "The cat steps onto the table.",
 "keep": [{"what": "cat", "at": [[0, 22, 35], [1700, 30, 44], [3400, 41, 55]]}], "sound_ms": null}
shot is the number stamped on the image. id is unique, in lowercase words joined by hyphens. All times are whole
milliseconds since the shot began, inside the frames shown. at lists [time, left edge, right edge] from the ruler.
sound_ms is null or 125 to 6000. Leave out a shot that shows nothing useful.
parts has an entry for every part listed under exchanges in the assignment, and is empty when there are none:
{"id": "who-took-it-1", "from_ms": 0, "description": "The cat looks up.", "keep": [{"what": "cat", "at": [[0, 40, 60], [1200, 42, 61]]}]}
from_ms is 0, except where a long part comes back for another view.
exchanges has exactly one entry for every exchange, and is empty when there are none: {"id": "who-took-it", "words": "Who took it? Not me."}""",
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


def _aloud(text):
    """Only what is spoken. Subtitles also carry tags, sounds in brackets and songs."""
    return "" if "♪" in text or "♫" in text else " ".join(re.sub(r"<[^>]*>|\{[^}]*\}|\[[^\]]*\]|\([^)]*\)", "", text).split())


def _plain(words):
    """The words of an exchange as its subtitles show them. A dash only marks a new speaker, and each line gets its own subtitle."""
    return re.sub(r"(?<!\S)[-–—](?=[^\W_]|[\"'“‘])", "", _aloud(words))


# Subtitles scanned from a disc often have a small L for a capital I, as in "lt's" and "l'm". No English word starts that way.
SCANNED = re.compile(r"(?<![\w'’])l(?![aeiouylA-Z0-9]|['’](?!(?:m|ll|d|ve)\b))")


def _lines(srt):
    lines = []
    for *clock, text in re.findall(r"(\d+):(\d\d):(\d\d),(\d{3}) --> (\d+):(\d\d):(\d\d),(\d{3})[^\n]*\n(.*?)(?=\n\s*\n|\Z)", srt, re.S):
        a, b = ([int(v) for v in clock[i:i+4]] for i in (0, 4))
        text = SCANNED.sub("I", _aloud(text))
        if re.search(r"\w", text):
            lines.append(dict(text=text, start_ms=((a[0]*60+a[1])*60+a[2])*1000+a[3], end_ms=((b[0]*60+b[1])*60+b[2])*1000+b[3]))
    return lines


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
        lines = _lines((folder/"subtitles.srt").read_text(encoding="utf-8", errors="replace"))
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


# --- Conversations that play with their own sound ------------------------------------------

def read_srt(path):
    """A subtitle file kept with the film. People wrote it, so its words beat any transcript."""
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    return _lines(text.replace("\r\n", "\n"))


def script_for(path, heard):
    """The film's own subtitles, moved onto this file's clock. Nothing when they belong to another edition."""
    lines = read_srt(path)
    got = [(w, h["start_ms"]) for h in heard for w in qa.words(h["text"])]
    where, late = {}, []
    for n in range(len(got)-4):
        where.setdefault(tuple(w for w, _ in got[n:n+5]), []).append(got[n][1])
    for line in lines:
        found = where.get(tuple(qa.words(line["text"])[:5]), [])
        if len(found) == 1:  # A phrase said twice could match the wrong place.
            late.append(found[0]-line["start_ms"])
    late.sort()
    if len(late) < 8 or late[len(late)*3//4]-late[len(late)//4] > 1500:
        return None
    shift = late[len(late)//2]
    return [dict(line, start_ms=line["start_ms"]+shift, end_ms=line["end_ms"]+shift) for line in lines]


def around(index, numbered, quotes):
    """Only the shots within a few minutes of each quote. A story about one scene doesn't need the whole film."""
    said = [(w, line["start_ms"]) for line in index.get("script") or index["lines"] for w in qa.words(line["text"])]
    windows = []
    for quote in quotes:
        want = qa.words(quote)
        size, need = len(want), Counter(want)
        best = max(((sum((need & Counter(w for w, _ in said[n:n+size])).values()), -n) for n in range(max(0, len(said)-size)+1)), default=(0, 0))
        if size < 3 or best[0] < .6*size:
            raise ValueError(f"Couldn't find “{quote}” in the dialogue. Quote at least three words of it.")
        at = said[-best[1]][1]
        windows.append((at-NEAR_MS, at+NEAR_MS))
    return {n: (a, b) for n, (a, b) in numbered.items() if any(low <= a <= high for low, high in windows)}


def timed(text, heard, listed=(), until=None):
    """When each agreed word is spoken. The words may correct what this Mac misheard, but not add a line nobody says
    or skip one in the middle. listed holds rougher times from the subtitles. They place a word this Mac missed, and a
    first or last one found in neither is left off. Also gives the end of the word before and the start of the word after.
    until is where the sound stops, if that is known."""
    shown = text.split()
    want = [(w, i) for i, word in enumerate(shown) for w in qa.words(word)]
    got = [(w, h) for h in heard for w in qa.words(h["text"])]
    rough = [(w, h) for h in listed for w in qa.words(h["text"])]
    due = {a+k: rough[b+k][1] for a, b, size in SequenceMatcher(None, [w for w, _ in want], [w for w, _ in rough], autojunk=False).get_matching_blocks()
           for k in range(size)}
    runs = [(a, b, c, d) for op, a, b, c, d in SequenceMatcher(None, [w for w, _ in want], [w for w, _ in got], autojunk=False).get_opcodes()
            if op == "equal" or (op == "replace" and qa.alike([w for w, _ in want[a:b]], [w for w, _ in got[c:d]]) >= .5)]

    def far(n, m):
        return n in due and abs(due[n]["start_ms"]-got[m][1]["start_ms"]) > 2500

    def stray(end, beside):
        """A common word can match one from another line. That passes over more of what is heard than it matches,
        or lands far from where the subtitles have it."""
        first, second = sorted((end, beside))
        return end[1]-end[0] < 3 and ((second[2]-first[3]) - (second[0]-first[1]) > end[1]-end[0] or far(end[0], end[2]))
    while len(runs) > 1 and stray(runs[0], runs[1]):
        runs.pop(0)
    while len(runs) > 1 and stray(runs[-1], runs[-2]):
        runs.pop()
    if len(want) < 3 or sum(b-a for a, b, _, _ in runs) < .7*len(want):
        raise ValueError("Its words don't match what is heard there.")
    # People shorten lines when they write subtitles, so a few missing words are fine. A whole line is not.
    extra = [max(0, (c-d)-(a-b)) for (_, b, _, d), (a, _, c, _) in zip(runs, runs[1:])]
    if max(extra, default=0) > 5 or sum(extra) > .4*len(want):
        raise ValueError("Its words leave out some of what is heard.")
    at = {}
    for a, b, c, d in runs:
        for n in range(a, b):
            at.setdefault(want[n][1], []).append(got[min(d-1, c+(n-a)*(d-c)//(b-a))][1])
    first, last = runs[0][2], runs[-1][3]-1

    def instead(n, m, gap):
        """A misheard word follows straight on. After a pause it has to sound alike, or it is someone else's line."""
        return not far(n, m) and (gap <= 200 or (len(want[n][0]) > 4 and qa.alike([want[n][0]], [got[m][0]]) >= .7))
    n = runs[0][0]
    while n and first and instead(n-1, first-1, got[first][1]["start_ms"]-got[first-1][1]["end_ms"]):
        n, first = n-1, first-1
        at.setdefault(want[n][1], []).append(got[first][1])
    n = runs[-1][1]-1
    while n+1 < len(want) and last+1 < len(got) and instead(n+1, last+1, got[last+1][1]["start_ms"]-got[last][1]["end_ms"]):
        n, last = n+1, last+1
        at.setdefault(want[n][1], []).append(got[last][1])
    sure = {i: (min(h["start_ms"] for h in hs), max(h["end_ms"] for h in hs)) for i, hs in at.items()}
    for n, h in due.items():
        i = want[n][1]
        if i not in sure and all(h["start_ms"] >= sure[k][1]-100 if k < i else h["end_ms"] <= sure[k][0]+100 for k in sure):
            at.setdefault(i, []).append(h)
    late = sorted(i for i in at if i > max(sure))
    ahead = got[last+1][1]["start_ms"] if last+1 < len(got) else until
    if late and ahead is not None and at[late[-1]][-1]["end_ms"] > ahead+100 and (last+1 == len(got) or ahead > at[late[0]][0]["start_ms"]-200):
        # Subtitles linger, which would put an unheard last word into the next line or past the end. It follows straight on instead,
        # unless something else is heard first.
        done = sure[max(sure)][1]
        step = max(0, min(260, (ahead-done)//len(late)))
        for k, i in enumerate(late):
            at[i] = [dict(start_ms=done+k*step, end_ms=done+(k+1)*step)]
    known = [(i, min(h["start_ms"] for h in at[i]), max(h["end_ms"] for h in at[i])) for i in sorted(at)]
    words = []
    for (i, a, b), (j, c, _) in zip(known, [*known[1:], (known[-1][0]+1, known[-1][2], None)]):
        edge = i in (known[0][0], known[-1][0])  # Those two are measured against the sound itself, in exchange().
        words.append(dict(text=shown[i], start_ms=a if edge else max(a, b-900), end_ms=b))  # A long pause can be counted into a word.
        step = max(0, c-b) / max(1, j-i-1)
        words += [dict(text=shown[k], start_ms=round(b+(k-i-1)*step), end_ms=round(b+(k-i)*step)) for k in range(i+1, j)]
    words[0]["text"] = words[0]["text"][:1].upper() + words[0]["text"][1:]
    before = max((h["end_ms"] for _, h in got[:first] if h["end_ms"] <= words[0]["start_ms"]+100), default=None)
    after = min((h["start_ms"] for _, h in got[last+1:] if h["start_ms"] >= words[-1]["end_ms"]-100), default=None)
    return words, before, after


def voiced(samples, a, b):
    """A word that seems to last most of a second usually has a pause counted into it. Find the part with the voice in it."""
    size = qa.RATE*30//1000
    spans = [(t, samples[t*qa.RATE//1000:t*qa.RATE//1000+size]) for t in range(max(0, a), max(a, b-30)+1, 30)]
    loud = [(t, 10*math.log10(max(1, sum(map(mul, p, p))/size))) for t, p in spans if len(p) == size]
    if b-a <= 700 or not loud:
        return a, b
    top = sorted(level for _, level in loud)[len(loud)*9//10]
    heard = [t for t, level in loud if level >= top-18]
    return heard[0], heard[-1]+30


def quietest(samples, low, high, near):
    """The quietest moment between two times, leaning towards near. This is where a cut is least heard."""
    size, best = qa.RATE*30//1000, None
    for t in range(max(0, round(low)), max(0, round(high))+1, 10):
        part = samples[t*qa.RATE//1000:t*qa.RATE//1000+size]
        if len(part) == size:
            level = 10*math.log10(max(1, sum(map(mul, part, part))/size)) + abs(t-near)*.02
            best = min(best or (level, t), (level, t))
    return best[1]+15 if best else round(near)


def stop(samples, b, high, cuts, said, folder=None):
    """Where the sound should stop after the last word, which this Mac puts at b. Its times can be a third of a second early, and stopping
    there clips the word. So try each quiet moment up to high, and the camera's cuts, and listen to the talk as it would sound with each."""
    near, low = b+150, max(0, b-20)
    def loud(t):
        part = samples[max(0, t-15)*qa.RATE//1000:(t+15)*qa.RATE//1000]
        return 10*math.log10(max(1, sum(map(mul, part, part))/max(1, len(part))))
    spots = sorted({quietest(samples, t, min(t+100, high), near) for t in range(low, high+1, 120)} | {c for c in cuts if b-60 <= c <= high})
    spots = [t for t in spots if t in cuts or not any(0 < t-c < SLIVER for c in cuts)] or spots
    first = max(0, b-5000)
    talk = sorted(map(loud, range(first, b, 30))) or [0]
    said = "".join(qa.words(said))[-12:]
    def score(t):
        found = ""
        if folder:
            wav = folder/f"stop-{t}.wav"
            with wave.open(str(wav), "wb") as out:
                out.setparams((1, 2, qa.RATE, 0, "NONE", None))
                out.writeframes(bytes(qa.RATE)+samples[first*qa.RATE//1000:t*qa.RATE//1000].tobytes()+bytes(qa.RATE))
            found = "".join(qa.words(" ".join(h["text"] for h in qa.hear(wav) or [])))[-12:]
            wav.unlink()
        # The whole word counts most, then stopping in a pause, then stopping soon.
        return SequenceMatcher(None, said, found).ratio() - max(0, loud(t)-talk[len(talk)*9//10]+18)*.02 - abs(t-near)*.0002
    with ThreadPoolExecutor(4) as pool:
        return max(zip(pool.map(score, spots), spots))[1]


def lay_out(begin, end, cuts):
    """The shots under an exchange as (first frame, end frame), counted on the cutter's clock from begin.
    Each starts on the first frame that belongs to it. Anything under four frames would only flash."""
    total = int((end-begin)/FRAME)
    edges = [0]
    for frame in (math.ceil((t-begin)/FRAME - 1e-6) for t in cuts if begin < t < end):
        if frame-edges[-1] >= 4 and total-frame >= 4:
            edges.append(frame)
    return list(zip(edges, [*edges[1:], total]))


def written(words, begin, total):
    """Subtitles for an exchange, in ms from begin. A pause or the end of a sentence starts a new one."""
    runs = [[words[0]]]
    for before, word in zip(words, words[1:]):
        # The Mac often stretches a word over the pause after it, so a late start shows a pause as well. A viewer who can read
        # ahead gets the punchline early. A short pause only counts where the talk would take a breath.
        late = word["start_ms"]-before["start_ms"] > (800 if re.search(r"([,;:…–—-]|\.\.)$", before["text"]) else 1500)
        if re.search(r"\w", before["text"]) and (late or word["start_ms"]-before["end_ms"] > 600):
            runs.append([])
        runs[-1].append(word)
    cues = []
    for run in runs:
        n = 0
        for phrase in vertical._phrases(" ".join(w["text"] for w in run)):
            part = run[n:n+len(phrase.split())]
            n += len(part)
            cues.append(dict(start_ms=max(0, part[0]["start_ms"]-begin-40), end_ms=part[-1]["end_ms"]-begin+250, text=phrase))
    kept = []
    for cue in cues:  # A word on screen for under half a second can't be read. Show it with the words that follow.
        both = [t for t in (f"{kept[-1]['text']}\n{cue['text']}", f"{kept[-1]['text']} {cue['text']}")
                if t.count("\n") < 2 and max(map(len, t.split("\n"))) <= 30] if kept else []
        if both and cue["start_ms"]-kept[-1]["start_ms"] < 500:
            kept[-1].update(text=both[0], end_ms=cue["end_ms"])
        else:
            kept.append(cue)
    cues = kept
    for cue, after in zip(cues, [*cues[1:], dict(start_ms=total)]):
        # Hold it until the next one when that is close, so the words don't blink.
        cue["end_ms"] = after["start_ms"] if after["start_ms"]-cue["end_ms"] < 500 else cue["end_ms"]
    return [dict(c, end_ms=min(total, c["end_ms"])) for c in cues if min(total, c["end_ms"])-c["start_ms"] >= 80]


def shared(cues, start, length):
    """The subtitles that belong to one shot, on its own clock. A line that runs on over the cut is in both shots."""
    out = []
    for c in cues:
        a, b = max(c["start_ms"], start), min(c["end_ms"], start+length)
        whole = c["end_ms"]-c["start_ms"]
        if b-a >= min(200, whole*.5) and b-a >= 50:
            out.append(dict(start_ms=a-start, end_ms=b-start, text=c["text"]))
    return out


def subtitled(made, text):
    """Time these words against the sound of an exchange and share them out among its shots."""
    words, *_ = timed(text, made["heard"], made["listed"], made["length_ms"])
    cues, f = written(words, 0, made["length_ms"]), 0
    for p in made["parts"]:
        a, b = f*FRAME, (f+p["frames"])*FRAME
        p.update(captions=shared(cues, round(a), int(p["frames"]*FRAME)), words=" ".join(w["text"] for w in words if a <= (w["start_ms"]+w["end_ms"])/2 < b))
        f += p["frames"]
    made["says"] = " ".join(w["text"] for w in words)
    return cues


def exchange(path, row, index, numbered, folder):
    """Find an agreed conversation in the sound, then cut it between words and split it at the camera's cuts."""
    first, last = numbered[row["from_shot"]][0], numbered[row["to_shot"]][1]
    if not 0 < last-first <= 120000:
        raise ValueError("It should run forwards, over two minutes at most.")
    origin, wav = max(0, first-ROOM), folder/f"{row['id']}.wav"
    roughcut._run(["-protocol_whitelist", "file", "-ss", f"{origin/1000:.3f}", "-t", f"{(last+ROOM-origin)/1000:.3f}", "-i", str(path),
                   "-map", "0:a:0", "-af", f"{series.SPEECH},aresample={qa.RATE}:first_pts=0", "-ac", "1", "-c:a", "pcm_s16le", "-y", str(wav)],
                  "Couldn't read the sound there.")
    samples = array("h", wav.read_bytes()[-(wav.stat().st_size-44)//2*2:])
    if sys.byteorder != "little":
        samples.byteswap()
    listed = _spread_words(index.get("script") or index["lines"], origin, last+ROOM)
    found = qa.hear(wav)
    heard = found or listed
    wav.unlink()
    text = _plain(row["words"])
    words, before, after = timed(text, heard, listed)
    for n in {0, len(words)-1}:
        words[n].update(zip(("start_ms", "end_ms"), voiced(samples, words[n]["start_ms"], words[n]["end_ms"])))
    a, b = words[0]["start_ms"], words[-1]["end_ms"]
    before, after = -500 if before is None else before, b+1500 if after is None else after
    inside = [round(t-origin) for t in index["cuts"]]
    start = quietest(samples, max(before-20, a-350), a+20, a-60)
    for t in inside:
        if 0 < t-start < SLIVER:
            start = t if a >= t-40 else max(before-20, t-SLIVER, 0)
    end = stop(samples, b, max(b, min(after+(300 if found else 20), b+650)), inside, " ".join(w["text"] for w in words), folder if found else None)
    if not TALK[0] <= end-start <= TALK[1]:
        raise ValueError(f"It lasts {(end-start)/1000:.1f} s. Keep an exchange between {TALK[0]/1000:g} and {TALK[1]/1000:g} s.")
    laid = lay_out(start, end, inside)
    total = round(laid[-1][1]*FRAME)
    made = dict(id=row["id"], length_ms=total, parts=[
        dict(id=f"{row['id']}-{n}", start=round((origin+start+f*FRAME)/1000, 4), frames=g-f, original_ms=math.ceil((g-f)*FRAME)) for n, (f, g) in enumerate(laid, 1)])
    # The subtitles may time the last word after the sound stops, so keep a second more of those.
    for key, source, limit in (("heard", heard, min(start+total-50, after)), ("listed", listed, start+total+1000)):
        made[key] = [dict(text=h["text"], start_ms=max(0, round(h["start_ms"]-start)), end_ms=round(min(limit+50, h["end_ms"])-start))
                     for h in source if h["end_ms"] > start+50 and h["start_ms"] < limit]
    cues = subtitled(made, " ".join(w["text"] for w in words))
    # Match the usual line to Heart, but don't let one shout tower over the rest.
    levels = sorted(qa.level(samples, start+c["start_ms"], start+c["end_ms"])-90.3 for c in cues)
    gain = round(min(HEART_DB-levels[len(levels)//2], HEART_DB+4-(qa.level(samples, round(start), round(end))-90.3)))
    if gain > 18:
        raise ValueError("It is too quiet to follow on a phone.")
    lost = len(text.split())-len(words)
    return dict(made, gain_db=max(-18, gain),
                note=f"{row['id']}: {lost} word{'s'*(lost > 1)} at the start or end couldn't be heard, so it plays only “{made['says']}”" if lost else "")


def _spread_words(lines, start, end):
    """Without a transcript of this stretch, share each subtitle's time among its words."""
    out = []
    for line in lines:
        said = line["text"].split()
        if said and start <= line["start_ms"] and line["end_ms"] <= end:
            step = (line["end_ms"]-line["start_ms"])/len(said)
            out += [dict(text=w, start_ms=round(line["start_ms"]-start+n*step), end_ms=round(line["start_ms"]-start+(n+1)*step))
                    for n, w in enumerate(said)]
    return out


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
    graph = f"[0:v:0]{vertical.TIMED},select='{'+'.join(f'eq(n,{n})' for n in picks)}',split={len(chains)}" + "".join(f"[s{i}]" for i in range(len(chains)))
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


def _crop(piece):
    return vertical._layout(dict(vertical.DEFAULT, framing="square" if piece.get("square") else "fill", pan_x=round(1000*piece["pan"])), "auto").split(",scale=")[0]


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


def strips(path, stretches, folder):
    """Every picked shot and part of an exchange, frame by frame, under a ruler that gives positions across the picture."""
    ruler = "scale=480:-2,pad=iw:ih+20:0:20:black," + ",".join(
        f"drawbox=x=iw*{k}/10:y=20:w=1:h=ih:color=white@0.22:t=fill,"
        f"drawtext=fontfile={qa.FONT}:text='{k*10}':x=w*{k}/10-tw/2:y=3:fontsize=15:fontcolor=white" for k in range(1, 10))

    def one(item):
        (file, name), (a, b) = item
        length, made = b-a, []
        times = _spread(length-FRAME, max(2, min(9 if length <= 8000 else 18, length//125)))  # The frame after the last is the next shot.
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            (frames,), at = _frames(path, a, times, [ruler], Path(tmp), "f")
            for page, i in enumerate(range(0, len(frames), 9), 1):
                made.append(folder/f"{file}-{page}.jpg")
                _sheet(frames[i:i+9], [f"{name}  {t/1000:.1f}s" for t in at[i:i+9]], 3, "null", made[-1])
        return made
    with ThreadPoolExecutor(3) as pool:
        return [image for made in pool.map(one, stretches.items()) for image in made]


def proofs(path, entries, folder):
    """Nine moments from each shot. With a crop, five show exactly what it holds and four the full picture between them."""
    def one(entry):
        output, length = folder/f"{entry['id']}.jpg", entry["available_ms"]
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            tmp = Path(tmp)
            chains = ["scale=500:-2"] + ([f"{_crop(entry)},scale=300:{300 if entry.get('square') else 534}"] if "pan" in entry else [])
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

def answer(folder, **lists):
    """The lists an agent returned, each with the exact keys its entries need. Only the first list has to be there."""
    try:
        data = json.loads(agent.plain((folder/"answer.md").read_text(encoding="utf-8")))
    except ValueError as exc:
        raise agent.Unusable(f"It isn't valid JSON. {exc}.") from exc
    if not isinstance(data, dict) or data.keys() - lists.keys() or next(iter(lists)) not in data:
        raise agent.Unusable(f"Expected one object with only these lists: {', '.join(lists)}.")
    for key, fields in lists.items():
        rows = data.setdefault(key, [])
        if not isinstance(rows, list) or not all(isinstance(row, dict) and row.keys() == fields for row in rows):
            raise agent.Unusable(f"Expected a list called {key}, whose entries have only {', '.join(sorted(fields))}.")
    return data


def picks(folder, numbered):
    """The chosen shots and exchanges, before any exchange is checked against the sound."""
    data = answer(folder, picks={"shot", "why"}, exchanges={"id", "from_shot", "to_shot", "words", "why"})
    chosen, talk = [row["shot"] for row in data["picks"]], data["exchanges"]
    unknown = [n for n in [*chosen, *(row[k] for row in talk for k in ("from_shot", "to_shot"))] if type(n) is not int or n not in numbered]
    if unknown or len(set(chosen)) != len(chosen) or not 2 <= len(chosen) <= 40 or len(talk) > 8:
        raise agent.Unusable(f"Pick 2 to 40 different shots and up to 8 exchanges from the table{', not ' + ', '.join(map(str, unknown)) if unknown else ''}.")
    for n, row in enumerate(talk):
        fresh(row["id"], {r["id"] for r in talk[:n]}, 36)
        if not usable(row["words"]):
            raise agent.Unusable(f"The words of {row['id']} are missing, too long or not usable.")
    return sorted(chosen), talk


def fresh(name, taken, longest=40):
    if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name) or len(name) > longest or name in taken:
        raise agent.Unusable(f"Give each entry its own id in lowercase words joined by hyphens, not {name!r}.")


def spoken(path, talk, index, numbered, folder):
    """Every exchange this Mac can match to the sound. A bad one is left out and named, unless they all are.
    Its shots can still play silently, so they come back too."""
    made, dropped, silent = [], [], set()
    for row in talk:
        try:
            made.append(exchange(path, row, index, numbered, folder))
        except ValueError as exc:
            dropped.append(dict(id=row["id"], reason=str(exc)))
            silent.update([n for n in numbered if row["from_shot"] <= n <= row["to_shot"]][:12])
    if talk and not made:
        raise agent.Unusable("None of the exchanges can be used: " + "; ".join(f"{d['id']}, {d['reason']}" for d in dropped))
    heard = [(p["start"]*1000, p["start"]*1000+p["original_ms"]) for e in made for p in e["parts"]]
    silent = {n for n in silent if not any(a < sum(numbered[n])/2 < b for a, b in heard)}
    return made, dropped, silent, [note for note in (e.pop("note") for e in made) if note]


def named(what, text):
    """Whether the description names this thing. Snape's pale face names Snape's face."""
    def words(s):
        return set(re.findall(r"\w+", re.sub(r"['’]s\b", "", s.lower()))) - LITTLE
    return words(what) <= words(text)


def crop_width(dar, square=False):
    """How much of the picture's width a phone crop holds, out of 100. A square holds nearly twice as much."""
    return 100*min(1, (1 if square else 9/16)/dar)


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


def fit(at, dar, margin=1.5, square=False):
    """The crop that holds every position, or None. Anything wider than half the crop may lose a fifth of its width on
    either side. Anything smaller has to stay whole, with a little room beside it."""
    width = crop_width(dar, square)
    edges = [(a+(b-a)/5, b-(b-a)/5) if b-a > width/2 else (a-margin, b+margin) for _, a, b in at]
    left, right = min(a for a, _ in edges), max(b for _, b in edges)
    if width > 99 or min(right, 100)-max(left, 0) > width:
        return None
    x = max(0, min(100-width, (left+right-width)/2))
    return round(x/(100-width), 3)


def placed(pan, square):
    return dict(pan=pan, square=True) if square else dict(pan=pan)


def crop_for(keep, start, end, dar):
    """The crop that holds everything named, one that fills a phone if it can and otherwise a square. Empty when only the full frame does."""
    at = positions(keep, start, end)
    for square in (False, True) if followed(at, start, end) else ():
        pan = fit(at, dar, square=square)
        if pan is not None:
            return placed(pan, square)
    return {}


def tighten(keep, start, end, dar, shapes=(False, True)):
    """The crop for a tight version of a shot, and where it stops holding. The full version is listed too, so this one may
    let go of lesser things first, then of its last moments."""
    choices = [keep[:n] for n in range(len(keep), 0, -1) if followed(positions(keep[:n], start, end), start, end)]
    for square in shapes:
        for stop in (end, *range(end-250, start+CLOSE_MS-1, -250)):
            for some in choices:
                pan = fit(positions(some, start, stop), dar, margin=0, square=square)
                if pan is not None:
                    return placed(pan, square), stop
    return {}, end


def wider(piece, dar):
    """A square around the same middle, for when a phone crop loses something. It holds all of that crop and much more
    beside it. Empty when the crop was a square already, or the picture is no wider than one."""
    phone, square = crop_width(dar), crop_width(dar, True)
    if piece.get("square") or square > 99:
        return {}
    left = piece["pan"]*(100-phone) - (square-phone)/2
    return placed(round(max(0, min(1, left/(100-square))), 3), True)


def usable(text):
    return isinstance(text, str) and 0 < len(text.strip()) <= 600 and text.isprintable() and not ADULT.search(text)


def seen(keep, text):
    """Positions of the things the description names. Positions for anything else can't help the crop."""
    if (not isinstance(keep, list) or not keep or not all(isinstance(k, dict) and k.keys() == {"what", "at"} and isinstance(k["what"], str)
            and isinstance(k["at"], list) and k["at"] and all(isinstance(p, list) and len(p) == 3 and all(series.number(v, 0, 86400000) for v in p)
                                                 and p[1] < p[2] <= 100 for p in k["at"]) for k in keep)):
        raise ValueError("Its positions are missing or unreadable.")
    return [k for k in keep if named(k["what"], text)]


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
    keep = seen(row["keep"], text)
    crop = crop_for(keep, begin, end, index["dar"])
    if spare:
        crop, end = tighten(keep, begin, end, index["dar"], (True,) if row["id"].endswith(SQUARE) else (False, True))
        if not crop:
            raise ValueError("No crop holds it, and its full version is already listed.")
    return dict(id=row["id"], episode=code, start=(a+begin)/1000, available_ms=end-begin, description=" ".join(text.split()), **crop)


def beat(path, shot, wanted, index):
    """Allow the show's own sound only over something sudden, with no word cut in half and a level Heart can sit beside."""
    start = round(shot["start"]*1000)
    if type(wanted) is not int or not 125 <= wanted <= series.BEAT_MS:
        raise ValueError("The length is outside 0.125 to 6 seconds.")
    end = start + min(wanted, shot["available_ms"])
    if not any(start-50 <= t < end-100 for t in index["hits"]):
        raise ValueError("Nothing sudden is heard there.")
    for line in index["lines"]:
        if line["start_ms"] < start-100 and line["end_ms"] > start+100:
            raise ValueError("It starts in the middle of a line.")
        if line["start_ms"] < end-100 and line["end_ms"] > end:
            end = min(line["end_ms"]+50, start+min(series.BEAT_MS, shot["available_ms"], wanted+800))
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


def pictured(rows, talk, dar, notes):
    """Fill in what each part of an exchange shows. The sound runs on underneath, so no part may be missing.
    A crop can't hold two people standing far apart, so one long shot may come back as several views, each a part of its own."""
    views = {}
    for row in rows:
        views.setdefault(str(row["id"]), []).append(row)
    if views.keys() != {p["id"] for e in talk for p in e["parts"]}:
        raise agent.Unusable("Describe every part of every exchange, and no others.")
    if not all(series.number(row["from_ms"], 0, TALK[1]) for row in rows):
        raise agent.Unusable("Give each view of a part the time it starts, in milliseconds.")
    for e in talk:
        parts = []
        for p in e["parts"]:
            first, *others = sorted(views[p["id"]], key=lambda row: row["from_ms"])
            shown = [(0, first)]
            for row in others:
                frame = round(row["from_ms"]/FRAME)
                if min(frame-shown[-1][0], p["frames"]-frame)*FRAME >= VIEW_MS:
                    shown.append((frame, row))
                else:
                    notes.append(f"{p['id']}: left out a view that would only flash by.")
            for (f, row), (g, _) in zip(shown, [*shown[1:], (p["frames"], None)]):
                text = row["description"]
                if not usable(text):
                    raise agent.Unusable(f"The description of {p['id']} is missing, too long or not usable.")
                keep = seen(row["keep"], text)
                crop = crop_for(keep, f*FRAME, g*FRAME, dar)
                width = crop_width(dar, crop.get("square"))
                edges = [(a, b) if b-a <= width/2 else (a+(b-a)/3, b-(b-a)/3) for _, a, b in positions(keep, f*FRAME, g*FRAME)]
                parts.append(dict(start=round(p["start"]+f*FRAME/1000, 4), frames=g-f, original_ms=math.ceil((g-f)*FRAME),
                                  description=" ".join(text.split()), **crop,
                                  **(dict(room=[max(b for _, b in edges)-width, min(a for a, _ in edges)]) if crop else {})))
        e["parts"] = [dict(p, id=f"{e['id']}-{n}") for n, p in enumerate(parts, 1)]
        subtitled(e, e["says"])  # Share the subtitles out again, because a view may have split a line.
    return talk


def framed(path, talk, dar):
    """The agent marks who a crop is for, so its edge can still slice the face beside them. Slide it a little where that clears a large
    face, within the room the marked things leave. The face it was placed for has to stay whole, so this needs to see that face."""
    shots = [p for e in talk for p in e["parts"] if "pan" in p]
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(3) as pool:
        def one(n, p):
            count = max(3, min(9, p["original_ms"]//600))
            return _frames(path, round(p["start"]*1000), [p["original_ms"]*(k+.5)/count for k in range(count)], ["scale=960:-2"], Path(tmp), f"f{n}")[0][0]
        stills = list(pool.map(one, range(len(shots)), shots))
        found = iter(qa.faces([still for some in stills for still in some]) or [])
    for p, some in zip(shots, stills):
        width = 10*crop_width(dar, p.get("square"))
        frames, left, (low, high) = [next(found, []) for _ in some], p["pan"]*(1000-width), p.pop("room")

        def part(face, x):
            return max(0, min(face["x"]+face["w"], x+width)-max(face["x"], x))/face["w"]
        pairs = [(faces, max(whole, key=lambda f: f["h"])) for faces in frames if (whole := [f for f in faces if part(f, left) > .9])]

        def sliced(x):
            """How much the edges cut into faces about as large as the main one, over all the stills. Losing one altogether is a lesser fault."""
            parts = [(part(f, x), part(f, left)) for faces, main in pairs for f in faces if f["h"] > .75*main["h"]]
            return sum(max(.25, min(now, 1-now)) if .08 < now < .92 else .15*(now <= .08 < was) for now, was in parts)
        low = max([10*low, left-width/4, 0, *(main["x"]+1.15*main["w"]-width for _, main in pairs)])
        high = min([10*high, left+width/4, 1000-width, *(main["x"]-.15*main["w"] for _, main in pairs)])
        x = min([left, *range(math.ceil(low), int(high)+1, 4)], key=lambda x: sliced(x)+abs(x-left)*.002)
        if len(pairs) >= .7*len(frames) and sliced(left) > .1*len(frames) and sliced(x) < sliced(left)/2:
            p["pan"] = round(x/(1000-width), 3)


def describe(folder, path, numbered, code, index, talk=()):
    """Keep every usable entry. One bad entry is left out and named, so it doesn't cost the whole answer."""
    made, dropped, notes = [], [], []
    data = answer(folder, shots={"shot", "id", "from_ms", "to_ms", "description", "keep", "sound_ms"}, parts={"id", "from_ms", "description", "keep"}, exchanges={"id", "words"})
    rows, talk = data["shots"], pictured(data["parts"], talk, index["dar"], notes)
    framed(path, talk, index["dar"])
    exact = {row["id"]: row["words"] for row in data["exchanges"] if usable(row["words"])}
    if len(data["exchanges"]) != len(exact) or exact.keys() != {e["id"] for e in talk}:
        raise agent.Unusable("Give the exact words of every exchange once.")
    for e in talk:
        try:
            subtitled(e, _plain(exact[e["id"]]))
        except ValueError as exc:
            notes.append(f"{e['id']}: kept the first version of its words. {exc}")
    taken = {name for e in talk for name in (e["id"], *(p["id"] for p in e["parts"]))}
    full = [row["shot"] for row in rows if not str(row["id"]).endswith((CLOSE, SQUARE))]
    for row in rows:
        name = row["id"]
        fresh(name, taken | {s["id"] for s in made})
        try:
            shot = entry(row, numbered, code, index, name.endswith((CLOSE, SQUARE)) and row["shot"] in full)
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
        raise agent.Unusable("Fewer than two entries can be used: " + "; ".join(f"{d['id']}, {d['reason']}" for d in dropped))
    return sorted(made, key=lambda s: s["start"]), talk, dropped, notes


def part(shot, verdict, taken):
    """The stretch where the checker says a crop holds, as a tight entry of its own. The correction describes only that stretch."""
    begin, end = verdict["crop"]
    end = min(end, shot["available_ms"])
    name = shot["id"] if shot["id"].endswith((CLOSE, SQUARE)) else shot["id"][:40-len(CLOSE)].rstrip("-") + CLOSE
    if end-begin < CLOSE_MS or not usable(verdict["correction"]) or (name != shot["id"] and name in taken):
        return None
    return dict(id=name, episode=shot["episode"], start=round(shot["start"]+begin/1000, 3), available_ms=end-begin,
                description=" ".join(verdict["correction"].split()), **{k: shot[k] for k in ("pan", "square") if k in shot})


def judge(folder, entries, talk=(), dar=16/9):
    """Apply the second pair of eyes. A wrong description is replaced or left out. A phone crop that loses something becomes
    a square, and a bad square becomes the full frame. A crop that holds for part of the shot is kept for that part.
    Nothing is cut out of the middle of an exchange."""
    verdicts = {row["id"]: row for row in answer(folder, shots={"id", "description", "crop", "sound", "problem", "correction"})["shots"]
                if isinstance(row["id"], str)}
    parts = {p["id"]: p for e in talk for p in e["parts"]}
    if verdicts.keys() != {s["id"] for s in entries} | parts.keys():
        raise agent.Unusable("Check every id in the assignment once, and no others.")
    kept, dropped, notes = [], [], []

    def uncropped(name, piece, why, full=False):
        crop = {} if full else wider(piece, dar)
        for key in ("pan", "square"):
            piece.pop(key, None)
        piece.update(crop)
        notes.append(f"{name}: {'a square, not a phone crop' if crop else 'full frame only'}. {why}")

    for name, piece in parts.items():
        v = verdicts[name]
        if (v["description"] not in ("right", "wrong") or not isinstance(v["problem"], str)
                or not (v["crop"] in ("keeps", "loses") or isinstance(v["crop"], list) if "pan" in piece else v["crop"] == "none")):
            raise agent.Unusable(f"The answer for {name} doesn't match what was asked.")
        if v["description"] == "wrong":
            if not usable(v["correction"]):
                raise agent.Unusable(f"Give a corrected description for {name}. An exchange can't lose a shot from its middle.")
            piece["description"] = " ".join(v["correction"].split())
            notes.append(f"{name}: description corrected. {v['problem']}")
        if v["crop"] not in ("keeps", "none"):
            uncropped(name, piece, v["problem"])
    for shot in entries:
        v, shot = verdicts[shot["id"]], dict(shot)
        some = "pan" in shot and isinstance(v["crop"], list) and len(v["crop"]) == 2 and all(type(t) is int for t in v["crop"]) and 0 <= v["crop"][0] < v["crop"][1]
        if (v["description"] not in ("right", "wrong") or not (some or v["crop"] in (("keeps", "loses") if "pan" in shot else ("none",)))
                or v["sound"] not in (("fits", "no") if "original_ms" in shot else ("none",)) or not isinstance(v["problem"], str) or not isinstance(v["correction"], str)):
            raise agent.Unusable(f"The answer for {shot['id']} doesn't match what was asked.")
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
        if v["crop"] == "loses":  # A new description covers the full picture, so a square might not show all of it.
            uncropped(shot["id"], shot, v["problem"], full=v["description"] == "wrong")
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


def heard(index, a, b, waits=False):
    """The words whose middle falls in this stretch. waits adds how long nobody speaks before a line, such as (3 s)."""
    out, quiet = [], None
    for line in index.get("script") or index["lines"]:
        if a <= (line["start_ms"]+line["end_ms"])/2 <= b:
            wait = 0 if quiet is None else line["start_ms"]-quiet
            out += [f"({wait/1000:.0f} s)"] * (waits and wait >= 1500) + [line["text"]]
        quiet = line["end_ms"]
    return " ".join(out)


def sudden(index, a, b):
    return [t-a for t in index["hits"] if a <= t < b]


def opened(run, meta):
    """What was measured for this run's episode, and the shots its agents may choose from."""
    index = read_json(Path(meta["study"])/"index.json")
    if (run/"script.json").is_file():
        index.update(script=read_json(run/"script.json"), note="The words come from the film's own subtitles.")
    numbered = shots(index)
    return index, around(index, numbered, meta["near"]) if meta.get("near") else numbered


def begin(idea, work, code, media, root=RUNS, episodes=EPISODES, near=(), sound="dialogue"):
    idea, work = (idea or "").strip(), (work or "").strip()
    if not idea or not work or ADULT.search(idea) or not re.fullmatch(r"S\d{2}E\d{2}", code or ""):
        raise ValueError("Give a non-adult idea, the name of the show and an episode such as S01E03.")
    with series.sources(media, {code}, handoff=True) as files:
        path, checksum = files[code]
        home, index = study(path, checksum, episodes)
    known, script = series.listed(media), None
    if index["note"] and code in known.get("subtitles", {}):  # A transcript has mistakes, so prefer what people wrote.
        script = script_for(Path(known["subtitles"][code]), index["lines"])
    run = root / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8])
    meta = dict(idea=idea, work=work, episode=code, media=str(media.resolve()), episode_sha256=checksum, study=str(home), status="find",
                near=list(near), sound=sound, source=known.get("names", {}).get(code))
    if near:
        around(dict(index, script=script), {}, near)  # A misquote should fail before anything is written.
    for step in STEPS:
        (run/step).mkdir(mode=0o700, parents=True)
    save(run/"run.json", meta)
    if script:
        save(run/"script.json", script)
    index, numbered = opened(run, meta)
    table = "\n".join(f"{n} | {(b-a)/1000:.1f} | {', '.join(f'{t/1000:.1f}' for t in sudden(index, a, b)[:6])} | {heard(index, a, b, waits=True)}"
                      for n, (a, b) in numbered.items())
    brief(run, "find", f"Show: {work}\nStory idea: {idea}\nKind of video: {SOUND[sound]}\n{index['note']}\n\n"
          f"Shot | seconds | sudden sounds, in seconds from its start | words heard\n{table}\n", overview(home, index, numbered, run/"find"))
    return run


def _under(face, band, top=0, low=1):
    """Whether a band of subtitles crosses this part of a face. The words run across the middle of the picture."""
    return (min(face["y"]+low*face["h"], band[1]) > max(face["y"]+top*face["h"], band[0])
            and face["x"] < 700 and face["x"]+face["w"] > 280)


def raised(path, talk):
    """Where a phone crop would put the subtitles over a mouth, that shot gets them at the top, if that hides no more than a forehead."""
    shots = [p for e in talk for p in e["parts"] if "pan" in p and not p.get("square") and p["captions"]]  # A square has them below it.
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(3) as pool:
        def one(n, p):
            middles = [min((c["start_ms"]+c["end_ms"])/2, p["original_ms"]-2*FRAME) for c in p["captions"]]
            return _frames(path, round(p["start"]*1000), middles, [f"{_crop(p)},scale=540:960"], Path(tmp), f"s{n}")[0][0]
        stills = list(pool.map(one, range(len(shots)), shots))
        seen = iter(qa.faces([still for some in stills for still in some]) or [])
    for p, some in zip(shots, stills):
        faces = [face for _ in some for face in next(seen, [])]
        if any(face["h"] > 80 and _under(face, LOW, .7, .95) for face in faces) and not any(_under(face, HIGH, .15) for face in faces):
            p["position"] = "top"


def listing(talk, meta):
    """Each exchange as one entry in the shot list. It plays whole, with every part in its place."""
    return [dict(id=e["id"], episode=meta["episode"], start=e["parts"][0]["start"], available_ms=e["length_ms"], original_ms=e["length_ms"],
                 gain_db=e["gain_db"], says=e["says"], parts=[{k: v for k, v in p.items() if k not in ("id", "frames")} for p in e["parts"]],
                 description=" ".join(f"{n}. {p['description']}" for n, p in enumerate(e["parts"], 1))) for e in talk]


def held(shots, talk):
    """Seconds of footage a video can draw on. A moment counts once, however many versions show it, and a silent shot too
    short for any line doesn't count."""
    spans = [(s["start"]*1000, s["start"]*1000+s["available_ms"]) for s in shots if "original_ms" in s or crafter.room(s) >= crafter.SHORTEST]
    total = end = 0
    for a, b in sorted(spans + [(p["start"]*1000, p["start"]*1000+p["original_ms"]) for e in talk for p in e["parts"]]):
        total, end = total + max(0, b-max(a, end)), max(end, b)
    return round(total/1000)


def finish(run):
    """Take the saved answer for the current step. Write the next brief, or the shot list after the last one."""
    meta = read_json(run/"run.json")
    step = meta["status"]
    if step not in STEPS:
        raise ValueError(f"This run is finished. Its list is {run/'shots.json'}.")
    if not (run/step/"answer.md").is_file():
        raise ValueError(f"Save the answer as {run/step/'answer.md'} first.")
    with series.sources(Path(meta["media"]), {meta["episode"]}, handoff=True) as files:
        return _finish(run, meta, step, *files[meta["episode"]])


def _finish(run, meta, step, path, checksum):
    if checksum != meta["episode_sha256"]:
        raise ValueError("The episode file changed after this run started. Start again.")
    index, numbered = opened(run, meta)
    if step == "find":
        chosen, talk = picks(run/"find", numbered)
        talk, dropped, silent, notes = spoken(path, talk, index, numbered, run/"describe")
        chosen = {n: numbered[n] for n in sorted({*chosen, *silent})}
        seconds = held([dict(start=a/1000, available_ms=b-a) for a, b in chosen.values()], talk)
        heard_for = round(sum(p["original_ms"] for e in talk for p in e["parts"])/1000)
        quiet = meta.get("sound") == "dialogue" and heard_for < TALKED
        if (seconds < ENOUGH or quiet) and not meta.get("asked_for_more"):  # Only once, because a scene may have no more to give.
            save(run/"run.json", dict(meta, asked_for_more=True))
            raise agent.Unusable((f"These shots and exchanges run to {seconds} s, with each moment counted once and shots under 1.2 s left out. "
                                  f"A video needs at least {ENOUGH} s to choose from. " if seconds < ENOUGH else "")
                                 + (f"The exchanges that match the sound run to {heard_for} s, and this video needs {TALKED} s of them. Add more, up to 8, or let one run longer. "
                                    + "".join(f"{d['id']} was turned away: {d['reason']} " for d in dropped) if quiet else "")
                                 + "Keep what you have, and add everything else that would help tell this story. If there is nothing, give the same answer again.")
        table = [dict(shot=n, length_ms=b-a, sudden_sounds_ms=sudden(index, a, b), words_heard=heard(index, a, b)) for n, (a, b) in chosen.items()]
        said = [dict(id=e["id"], words=e["says"], heard=" ".join(h["text"] for h in e["heard"]),
                     parts=[dict(id=p["id"], length_ms=p["original_ms"], lines=[[c["start_ms"], " ".join(c["text"].split())] for c in p["captions"]]) for p in e["parts"]])
                for e in talk]
        images = strips(path, {(f"shot-{n:04}", f"shot {n}"): span for n, span in chosen.items()}
                        | {(p["id"], p["id"]): (round(p["start"]*1000), round(p["start"]*1000)+p["original_ms"]) for e in talk for p in e["parts"]}, run/"describe")
        save(run/"picks.json", dict(shots=list(chosen), exchanges=talk, dropped=dropped, notes=notes))
        brief(run, "describe", json.dumps(dict(show=meta["work"], story_idea=meta["idea"], phone_width=round(crop_width(index["dar"])),
                                               square_width=round(crop_width(index["dar"], True)), shots=table,
                                               exchanges=said), ensure_ascii=False), images)
    elif step == "describe":
        chosen = read_json(run/"picks.json")
        entries, talk, dropped, notes = describe(run/"describe", path, {n: numbered[n] for n in chosen["shots"]}, meta["episode"], index, chosen["exchanges"])
        parts = [dict(p, available_ms=p["original_ms"]) for e in talk for p in e["parts"]]
        images = proofs(path, entries+parts, run/"check")
        save(run/"described.json", dict(shots=entries, exchanges=talk, dropped=chosen["dropped"]+dropped, notes=chosen["notes"]+notes))
        brief(run, "check", json.dumps(dict(show=meta["work"], shots=[
            *(dict(id=s["id"], length_ms=s["available_ms"], description=s["description"], sound_ms=s.get("original_ms")) for s in entries),
            *(dict(id=p["id"], length_ms=p["original_ms"], description=p["description"], sound_ms=None, part_of_an_exchange=True) for p in parts)]),
            ensure_ascii=False), images)
    else:
        earlier = read_json(run/"described.json")
        kept, dropped, notes = judge(run/"check", earlier["shots"], earlier["exchanges"], index["dar"])
        raised(path, earlier["exchanges"])
        talk = listing(earlier["exchanges"], meta)
        result = dict(work=meta["work"], shots=sorted(kept+talk, key=lambda s: s["start"]))
        if meta["source"]:
            result["source"] = meta["source"]
        crafter.shot_choices(result)
        save(run/"shots.json", result)
        report(run, kept, talk, earlier["dropped"]+dropped, earlier["notes"]+notes, index["note"])
        save(run/"run.json", dict(meta, status="done"))
    return run


def filled(pieces):
    phone, square = (sum("pan" in p and bool(p.get("square")) is shape for p in pieces) for shape in (False, True))
    return f"{phone} fill{'s'*(phone == 1)} a phone" + f" and {square} play{'s'*(square == 1)} as a square"*(square > 0)


def report(run, kept, talk, dropped, notes, note):
    seconds = held(kept, talk)
    lines = [f"# {len(kept)} checked shots" + (f" and {len(talk)} exchange{'s'*(len(talk) > 1)}" if talk else "") + f", {seconds} s of footage", "",
             f"{filled(kept)}. The rest need the full frame. {sum('original_ms' in s for s in kept)} can play the show's own sound.", ""]
    if talk:
        lines += ["**Exchanges that play with their own sound**", "",
                  *(f"- {e['id']}: {e['original_ms']/1000:.1f} s, {len(e['parts'])} shot{'s'*(len(e['parts']) > 1)}. {filled(e['parts'])}. “{e['says']}”" for e in talk), ""]
    if seconds < THIN:
        lines += ["**Thin.** A video takes 65 to 90 s, so Crafter would have to use nearly all of this. Take a wider idea or another scene.", ""]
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
    parser.add_argument("--media", type=Path, help="Local show folder, or a media list from the picker")
    parser.add_argument("--near", action="append", default=[], metavar="QUOTE", help="Only look within a few minutes of this line. Repeat for more scenes")
    parser.add_argument("--sound", choices=SOUND, help="Whether the video is mostly the show's own dialogue, which is the default, or narrated")
    parser.add_argument("--frames", action="store_true", help="Let the hosted agent see small stills and the dialogue")
    step = parser.add_mutually_exclusive_group()
    step.add_argument("--handoff", action="store_true", help="Write the first brief for a fresh agent to answer")
    step.add_argument("--finish", type=Path, metavar="RUN", help="Take the saved answer.md and move on to the next step")
    args = parser.parse_args()
    try:
        if args.finish:
            if args.idea or args.work or args.episode or args.media or args.frames or args.near or args.sound:
                raise ValueError("--finish uses the idea and episode saved with the run.")
            run = args.finish.parent if args.finish.name in STEPS else args.finish
            handed(finish(run))
            return
        if not args.media or args.handoff == args.frames:
            raise ValueError("Give --media, and either --handoff or --frames.")
        run = begin(args.idea, args.work, args.episode, args.media, near=args.near, sound=args.sound or "dialogue")
        while not args.handoff and read_json(run/"run.json")["status"] in STEPS:
            meta = read_json(run/"run.json")
            folder = run/meta["status"]
            print(folder, flush=True)
            agent.settle(folder, lambda: finish(run), [folder/name for name in meta["images"]])
        handed(run)
    except (ValueError, TypeError, AttributeError, KeyError, OSError, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
