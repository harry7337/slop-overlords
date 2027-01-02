"""Private 9:16 review cuts, with editable scene-relative cues and measured Heart audio."""
from array import array
from bisect import bisect_left, bisect_right
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
import textwrap
from uuid import uuid4

from . import diagram, heart, importer, music, roughcut, story

FPS = roughcut.FPS
TIMED = f"fps={FPS}:start_time=0:round=up"  # Never shows a frame before its time, or a shot could end on a flash of the next.
VERSION = "portrait-v9"
TABS = 240  # The apps draw their own tabs over the top of a video. Guides for TikTok ads keep this much clear, so lettering starts below it.
# Encoding lifts a sudden sound by up to 1.4 dB, so an explosion needs headroom that loudnorm alone does not leave.
LOUD = "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000,alimiter=limit=0.75:level=false:latency=true"
DEFAULT = dict(framing="fit", pan_x=500, pan_y=500, position="bottom", captions=None, marks=[], diagram=None, label=None)
INK = "0x10191e"
HOLD_MS = 200  # Hold the last frame over a gap this short. Longer gaps get a commentary card.
WEAK = {"a", "an", "and", "but", "for", "he", "i", "in", "is", "it", "of", "or", "she", "that", "the", "they",
        "to", "we", "with", "you"}


def settings_for(scene):
    """Cuts saved before an option existed keep their settings and gain its default."""
    return dict(DEFAULT, **scene.get("vertical", {}))


def _point(n):
    return type(n) is int and 0 <= n <= 1000


def validate(settings, duration_ms, shot_ms):
    """Check the complete edit before saving. All times are local to the scene."""
    if (not isinstance(settings, dict) or settings.keys() != DEFAULT.keys()
            or settings["framing"] not in ("fit", "square", "fill") or settings["position"] not in ("top", "bottom")
            or not _point(settings["pan_x"]) or not _point(settings["pan_y"])):
        raise ValueError("Choose a framing, valid crop position and subtitle position.")
    for name, limit, bound in (("captions", 100, duration_ms), ("marks", 12, shot_ms)):
        cues = settings[name]
        if name == "captions" and cues is None:
            continue
        if not isinstance(cues, list) or len(cues) > limit:
            raise ValueError(f"Use up to {limit} {name} per scene.")
        last = 0
        for cue in cues:
            if not isinstance(cue, dict):
                raise ValueError("Invalid vertical cue.")
            start, end = cue.get("start_ms"), cue.get("end_ms")
            if (type(start) is not int or type(end) is not int
                    or not last <= start < end <= bound or end - start < min(50, bound)):
                raise ValueError(f"Keep {name} in order, at least 0.05 s long, within the available time.")
            last = end
            if name == "captions":
                text = cue.get("text")
                if (cue.keys() != {"start_ms", "end_ms", "text"} or not isinstance(text, str)
                        or text.count("\n") > 1 or any(not line.strip() or len(line) > 30
                        or not line.isprintable() for line in text.split("\n"))):
                    raise ValueError("Use one or two nonempty subtitle lines of up to 30 characters each.")
            elif (cue.keys() != {"start_ms", "end_ms", "kind", "x", "y", "to_x", "to_y"}
                  or cue["kind"] not in ("ring", "arrow")
                  or not all(_point(cue[k]) for k in ("x", "y", "to_x", "to_y"))):
                raise ValueError("Use a ring or arrow with positions inside the canvas.")
    diagram.validate(settings["diagram"], duration_ms, shot_ms)
    label = settings["label"]
    if label is not None and (not isinstance(label, str) or not 0 < len(label.strip()) <= 24 or not label.isprintable()
                              or settings["position"] != "bottom"):
        raise ValueError("Use a label of up to 24 characters, with the subtitles at the bottom.")


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _speech(root, scenes, folder, speed):
    """Cache PCM by the exact voice, settings and line. Batch misses into one model load."""
    for i, scene in enumerate(scenes):
        importer.verify(root, scene["visual"])
        if not 0 <= scene["source_in_ms"] < scene["source_out_ms"] <= scene["visual"]["duration_ms"]:
            raise ValueError(f"Check the trim in scene {i + 1}.")
        text = scene["narration"]
        if not roughcut.original(scene) and not text.strip():
            raise ValueError(f"Write a line for scene {i + 1} first.")
    paths, chars = takes([s["narration"] for s in scenes if not roughcut.original(s)], folder, speed)
    spoken = iter(paths)
    return [roughcut.sound_trim(root, s, folder) if roughcut.original(s) else next(spoken)
            for s in scenes], chars


def takes(lines, folder, speed):
    """Measure narration before choosing the out point of each local excerpt."""
    missing, paths = {}, []
    for text in lines:
        path = folder / (_digest([heart.cache_key(speed), text]) + ".pcm")
        if path.is_symlink():
            raise ValueError("Unsafe speech cache.")
        if not path.is_file():
            missing[path] = text
        paths.append(path)
    if missing:
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            work = Path(temp)
            heart.synthesize(list(missing.values()), work, speed)
            for i, path in enumerate(missing):
                pcm, _ = roughcut._voice(work, i)
                pcm.replace(path)
    return paths, sum(map(len, missing.values()))


def _phrases(text):
    # Keep natural clauses together. Balance each caption around its middle word.
    # Pasted scripts can hide zero-width characters that the caption editor rejects.
    text = "".join(c for c in " ".join(text.split()) if c.isprintable())
    for sentence in re.split(r"(?<=[.!?])(?<!\bMr\.)(?<!\bMrs\.)(?<!\bMs\.)(?<!\bDr\.)(?<!\bSt\.) +", text):
        parts = textwrap.wrap(sentence, width=42, break_on_hyphens=False)
        if len(parts) > 1 and len(parts[-1]) < 16:
            pair = " ".join(parts[-2:])
            breaks = [i for i, c in enumerate(pair) if c == " " and max(i, len(pair)-i-1) <= 42]
            if breaks:
                # Prefer a comma. Avoid leaving a small word behind its phrase.
                i = min(breaks, key=lambda k: abs(k*2-len(pair)) + (
                    16 if pair[:k].split()[-1].lower() in WEAK else -12 if pair[k-1] in ",;:" else 0))
                parts[-2:] = [pair[:i], pair[i+1:]]
        for part in parts:
            if len(part) <= 22:
                yield part
                continue
            spaces = [i for i, c in enumerate(part) if c == " " and max(i, len(part)-i-1) <= 30]
            if spaces:
                i = min(spaces, key=lambda n: abs(2*n-len(part)))
                yield part[:i] + "\n" + part[i+1:]
            else:
                # A very long word leaves no balanced break. Never exceed two lines of 30.
                lines = textwrap.wrap(part, width=30)
                for i in range(0, len(lines), 2):
                    yield "\n".join(lines[i:i+2])


def _rests(energy):
    """Quiet runs of 30 ms or more, as the time speech resumes and the length of the rest."""
    loud = sorted(energy)[len(energy)*9//10]
    rests, run = {}, 0
    for i, level in enumerate(energy):
        if level < 0.05*loud:
            run += 1
            continue
        if run >= 3:
            rests[i*10] = run*10
        run = 0
    return rests


def _align(phrases, rests, speech, minimum):
    """Choose where each phrase ends, preferring a real rest over an even share of the time.

    Each phrase is scored on its own length, so one slow sentence can't push the rest out of step.
    """
    # 986 takes as long to say as its words, not as three characters.
    weights = [len(heart.aloud(p)) + (6 if p[-1] in ".?!" else 3 if p[-1] in ",;:" else 0) for p in phrases]
    pace, reach = speech / sum(weights), min(8000, max(3000, speech // 8))
    # The even grid covers speech without a usable rest.
    times = sorted({*rests, *range(100, speech, 100)})
    best, ideal = {0: (0, None)}, 0
    for i, weight in enumerate(weights[:-1]):
        ideal += weight*pace
        share, found = weight*pace, {}
        wanted = 200 if phrases[i][-1] in ".?!" else 80 if phrases[i][-1] in ",;:" else 40
        latest = speech - minimum*(len(phrases)-i-1)
        starts = sorted(best)
        for t in times[bisect_left(times, ideal-reach):bisect_right(times, min(latest, ideal+reach))]:
            missed = 1 - min(rests.get(t, 0), wanted)/wanted
            near = starts[bisect_left(starts, t-2*share-1200):bisect_right(starts, t-minimum)]
            costs = [(best[start][0] + ((t-start-share)/(share+250))**2, start) for start in near]
            if costs:
                cost, start = min(costs)
                found[t] = (cost + missed*(1 if wanted == 200 else .5), (start, best[start][1]))
        best = found
    if not best:
        return None
    def total(t):
        share = weights[-1]*pace
        return best[t][0] + ((speech-t-share)/(share+250))**2
    end = min(best, key=total)
    chain, node = [end], best[end][1]
    while node and node[1] is not None:
        chain.append(node[0])
        node = node[1]
    return chain[::-1]


def _auto(line, pcm, limit):
    """Estimate when each phrase ends from the rests in this actual take."""
    samples = array("h", pcm.read_bytes())
    if sys.byteorder != "little":
        samples.byteswap()
    window = heart.RATE // 100
    energy = [sum(map(abs, samples[i:i+window])) / window for i in range(0, len(samples), window)]
    phrases = list(_phrases(line))
    if len(phrases) > 100:
        raise ValueError("Shorten the scene to fit 100 subtitle cues.")
    length = round(len(samples)*1000/heart.RATE)
    speech = max(length - heart.PAUSE_MS, length // 2)
    minimum = min(480, speech // len(phrases))
    if minimum < 50:
        raise ValueError("Too many captions for this take.")
    ends = _align(phrases, _rests(energy), speech, minimum) if len(phrases) > 1 else []
    if ends is None:  # Too little time to choose. Share it out evenly.
        ends = [speech*(i+1)//len(phrases) for i in range(len(phrases)-1)]
    ends.append(min(length, limit))
    return [dict(start_ms=start, end_ms=end, text=text) for start, end, text in zip([0, *ends], ends, phrases)]


def _clock(ms, ass=False):
    if ass:
        ms = ms//10*10  # Rounding up would leave a shot's lettering on the next shot's first frame.
        return f"{ms//3600000}:{ms//60000%60:02}:{ms//1000%60:02}.{ms%1000//10:02}"
    return f"{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}"


def plan(root, episode, folder):
    scenes = episode["scenes"]
    if not 1 <= len(scenes) <= roughcut.MOST:
        raise ValueError(f"A review cut needs between 1 and {roughcut.MOST} scenes.")
    paths, characters = _speech(root, scenes, folder, story.pace(episode))
    frames, rows, srt = 0, [], []
    for scene, pcm in zip(scenes, paths):
        shot = scene["source_out_ms"] - scene["source_in_ms"]
        count = max((shot*FPS+999)//1000, (pcm.stat().st_size//2+roughcut.SAMPLES_PER_FRAME-1)
                    // roughcut.SAMPLES_PER_FRAME)
        start = round(frames*1000/FPS)
        frames += count
        if frames > heart.MAX_SECONDS*FPS:
            raise ValueError("Shorten narration or trims to fit a three-minute review.")
        end = round(frames*1000/FPS)
        # Rounding start and end on the episode clock can move their gap by 1 ms when an
        # earlier scene changes. Cues use the scene's own length so saved ones stay valid.
        duration = count*1000//FPS
        settings = settings_for(scene)
        settings["diagram"] = diagram.fit(settings["diagram"], duration, shot)
        validate(settings, duration, shot)
        auto = [] if roughcut.original(scene) else _auto(scene["narration"], pcm, duration)
        cues = auto if settings["captions"] is None else settings["captions"]
        for cue in cues:
            a, b = start+cue["start_ms"], start+cue["end_ms"]
            if srt and roughcut.original(scene) and srt[-1][2] == cue["text"] and a-srt[-1][1] <= 2:
                srt[-1][1] = b  # One line of dialogue often runs on over a cut. It is still one subtitle.
            else:
                srt.append([a, b, cue["text"]])
        rows.append(dict(scene_id=scene["scene_id"], start_ms=start, end_ms=end, duration_ms=duration, frames=count,
                         shot_ms=shot, auto_captions=auto, captions=cues, diagram=settings["diagram"]))
    text = "".join(f"{n}\n{_clock(a)} --> {_clock(b)}\n{line}\n\n" for n, (a, b, line) in enumerate(srt, 1))
    return dict(duration_ms=end, scenes=rows, srt=text), paths, characters


# ASS uses BGR colours. Shapes use the same canvas coordinates as the editor.
_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
ScaledBorderAndShadow: yes
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,Arial,78,&H00EFF8FF,&H00EFF8FF,&H0018100B,&H6018100B,-1,0,0,0,100,100,0,0,1,5,2,5,0,0,0,1
Style: Title,Georgia,48,&H00EFF8FF,&H00EFF8FF,&H0018100B,&H0018100B,0,-1,0,0,100,100,0,0,1,0,0,5,0,0,0,1
Style: Mark,Arial,20,&H0038CDFF,&H0038CDFF,&H0018100B,&H5018100B,0,0,0,0,100,100,0,0,1,4,2,7,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def _literal(text):
    # Never allow text from the script or a provider to become ASS override syntax.
    return text.translate(str.maketrans({"\\": "＼", "{": "｛", "}": "｝", "\n": r"\N"}))


def _width(line):
    """Approximate Arial line width in ems."""
    return sum(1 if ord(c) >= 0x2e80 or c in "WM@" else .75 if c.isupper()
               else .32 if c in "il .,!:;'" else .59 for c in line)


def _size(text, maximum):
    # Reserve the right-hand strip for social player controls.
    return min(maximum, int(855/max(1, max(map(_width, text.splitlines()), default=1))))


def _shape(mark):
    # Coordinates measured in tenths of a percent from the top left corner.
    a, b = round(mark["x"]*1.08), round(mark["y"]*1.92)
    c, d = round(mark["to_x"]*1.08), round(mark["to_y"]*1.92)
    if mark["kind"] == "ring":
        x, y = 77, 77
        path = ("m 0 77 b 0 34 34 0 77 0 120 0 154 34 154 77 154 120 120 154 77 154 34 154 0 120 0 77 "
                "m 12 77 b 12 113 41 142 77 142 113 142 142 113 142 77 142 41 113 12 77 12 41 12 12 41 12 77")
    else:
        # Keep the shaft on the visible side of the target when near a corner.
        right, down = min(a, c) < 154, min(b, d) < 154
        points = [(0, 12), (12, 0), (111, 99), (109, 57), (126, 56), (132, 132), (56, 126),
                  (57, 109), (99, 111)]
        coords = [(132-i if right else i, 132-j if down else j) for i, j in points]
        x, y = coords[5]
        path = "m %s %s l " % coords[0] + " ".join(f"{i} {j}" for i, j in coords[1:])
    fade = min(100, (mark["end_ms"]-mark["start_ms"])//4)
    return rf"{{\move({a-x},{b-y},{c-x},{d-y})\fad({fade},{fade})\p1}}" + path


def _overlays(episode, timeline):
    lines = [_HEADER]
    def add(layer, style, start, end, content):
        lines.append(f"Dialogue: {layer},{_clock(start,True)},{_clock(end,True)},{style},,0,0,0,,{content}\n")

    work = " ".join(episode["work"].split()).split(" · ")[0][:55]
    for scene, row in zip(episode["scenes"], timeline["scenes"]):
        settings = settings_for(scene)
        t, end = row["start_ms"], row["end_ms"]
        bottom = settings["position"] == "bottom"
        if settings["label"] and settings["framing"] != "fit":  # On the picture itself, so it needs the subtitles' outline.
            top = TABS + (90 if settings["framing"] == "square" else 32)
            add(1, "Caption", t, end, rf"{{\pos(540,{top})\fs{_size(settings['label'],64)}}}" + _literal(settings["label"]))
        elif settings["framing"] == "fit" and bottom:
            title = settings["label"] or work
            add(0, "Title", t, end, rf"{{\pos(540,{TABS+32})\fs{_size(title,52)}}}" + _literal(title))
            add(0, "Mark", t, end, rf"{{\pos(492,{TABS+102})\bord0\shad0\p1}}m 0 0 l 96 0 96 6 0 6")
        # If the line outlasts the shot, visibly separate commentary from evidence.
        tail = t + row["shot_ms"]
        if row["duration_ms"]-row["shot_ms"] > HOLD_MS:
            add(0, "Title", tail, end, r"{\pos(540,828)\fs58\fad(90,60)}Commentary")
            add(0, "Mark", tail, end, rf"{{\pos(290,918)\bord0\shad0\fscx0\t(0,{end-tail},\fscx100)\p1}}"
                "m 0 0 l 500 0 500 7 0 7")
        for mark in settings["marks"]:
            add(1, "Mark", t+mark["start_ms"], t+mark["end_ms"], _shape(mark))
        if row["diagram"]:  # Covers the picture, its marks and any commentary card. Subtitles stay on top.
            for event in diagram.events(row["diagram"], t, row["duration_ms"], not bottom, _literal, _width):
                add(*event)
        for cue in row["captions"]:
            text = cue["text"]
            pos = 1490 if bottom else 190 if row["diagram"] else TABS+82  # A diagram fills the picture below its subtitles.
            add(9, "Caption", t+cue["start_ms"], t+cue["end_ms"],
                rf"{{\pos(528,{pos})\fs{_size(text,82)}}}" + _literal(text))
    return "".join(lines)


def _matrix(source):
    """Name the source colours. Players read an untagged HD file as BT.709 and SD as BT.601."""
    info = roughcut._run([*source, "-map", "0:v:0", "-frames:v", "1", "-f", "null", "-"],
                         "Couldn't read the original clip.").stderr
    video = re.search(r"Stream #0:\S+ Video: (.*)", info)
    size = video and re.search(r"\b\d{2,5}x(\d{2,5})\b", video[1])
    if not size:
        raise ValueError("Couldn't read the original clip.")
    if re.search(r"\b(bt709|bt470bg|smpte170m|smpte240m|fcc|bt2020)", video[1]):
        return "auto"
    return "bt709" if int(size[1]) >= 720 else "bt601"


def _layout(settings, matrix):
    # The default rounding dims the picture slightly when it converts between matrices.
    colour = (f"in_color_matrix={matrix}:out_color_matrix=bt709:out_range=tv:"
              "flags=bicubic+accurate_rnd+full_chroma_int")
    if settings["framing"] == "fit":
        return (f"scale='2*round(540*min(1,dar))':'2*round(540*min(1,1/dar))':{colour},"
                f"setsar=1,pad=1080:1920:(ow-iw)/2:270+(1080-ih)/2:color={INK}")
    x, y = settings["pan_x"], settings["pan_y"]
    if settings["framing"] == "square":  # Fills the panel that a full shot only crosses.
        return (f"crop='iw*min(1,1/dar)':'ih*min(1,dar)':(iw-ow)*{x}/1000:(ih-oh)*{y}/1000,"
                f"scale=1080:1080:{colour},setsar=1,pad=1080:1920:0:270:color={INK}")
    return ("crop='iw*min(1,9/16/dar)':'ih*min(1,dar*16/9)':"
            f"(iw-ow)*{x}/1000:(ih-oh)*{y}/1000,scale=1080:1920:{colour},setsar=1")


def record(video, title, scenes, episode_id=None, revision=None, **sound):
    """Save what a finished cut should show beside it, so a reviewer can point at a scene."""
    data = dict(render_id=str(uuid4()), render_sha256=hashlib.sha256(video.read_bytes()).hexdigest(),
                episode_id=episode_id, revision=revision, title=title,
                duration_ms=scenes[-1]["end_ms"], scenes=scenes, **sound)
    video.with_suffix(".json").write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def _sound(episode, timeline, audio, mood, work, beds=None):
    """Join the narration and original sound on the picture's frames, with music that leaves the original sound alone.
    Given beds, the show's own sound runs on under the narration instead, because two pieces of music at once would clash."""
    mix, quiet, start = array("h"), [], 0
    for scene, row, pcm in zip(episode["scenes"], timeline["scenes"], audio):
        start = len(mix)
        mix.extend(music.samples(pcm.read_bytes()))
        mix.extend([0] * (start + row["frames"]*roughcut.SAMPLES_PER_FRAME - len(mix)))
        if roughcut.original(scene):
            quiet.append((start, len(mix)))
    levels = (dict(music=mood, music_db=music.add(mix, mood, episode["title"], work, quiet, start)) if beds is None
              else dict(music=None, **music.carry(mix, beds, quiet, work)))
    (work / "sound.pcm").write_bytes(music.samples(mix.tobytes()).tobytes())
    return levels


def render(root, episode, timeline, audio, folder, beds=None):
    """Only locally verified originals enter the filter graph. User text stays in a private file.
    The music and its level are saved beside the cut."""
    scenes, mood = episode["scenes"], music.choose(episode)
    key = _digest([VERSION, episode["episode_id"], episode["work"], episode["title"], mood, music.UNDER_DB, timeline,
                   [[s["visual"]["sha256"], s["source_in_ms"], s.get("vertical"), pcm.name]
                    for s, pcm in zip(scenes, audio)],
                   *([[[at, hashlib.sha256(bed.tobytes()).hexdigest()] for at, bed in beds], music.CARRY_DB, music.ACTORS_DB] if beds is not None else [])])
    output = folder / (key + ".mp4")
    if output.is_symlink():
        raise ValueError("Unsafe review path.")
    if output.is_file():
        return output
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        work = Path(tmp)
        (work / "edit.ass").write_text(_overlays(episode, timeline), encoding="utf-8")
        target = work / "cut.mp4"
        levels = _sound(episode, timeline, audio, mood, work, beds)
        inputs, filters, merge = [], [], []
        for i, (s, row) in enumerate(zip(scenes, timeline["scenes"])):
            original = root / s["visual"]["private_ref"]
            demux = {".mp4": "mov", ".ogv": "ogg", ".webm": "matroska"}[original.suffix]
            source = ["-protocol_whitelist", "file", "-threads", "1", "-f", demux]
            clip = ["-i", str(original.absolute())]
            inputs.extend([*source, "-ss", f"{s['source_in_ms']/1000:.3f}", "-t", f"{row['shot_ms']/1000:.3f}",
                           *clip])
            count = row["frames"]
            # Hold the last frame over a short gap. A blank flash between shots looks like a fault.
            shown = (min(count, (row["shot_ms"]*FPS+999)//1000)
                     if row["duration_ms"]-row["shot_ms"] > HOLD_MS else count)
            layout = _layout(settings_for(s), _matrix(source + clip))
            filters += [
                f"[{i}:v]{TIMED},{layout},format=yuv420p,"
                f"tpad=stop_mode=clone:stop={shown},trim=end_frame={shown},setpts=N/({FPS}*TB),"
                f"tpad=stop_mode=add:color={INK}:stop={count-shown},setpts=N/({FPS}*TB)[v{i}]"]
            merge.append(f"[v{i}]")
        inputs.extend(["-f", "s16le", "-ar", str(heart.RATE), "-ac", "1", "-i", "sound.pcm"])
        filters.append("".join(merge) + f"concat=n={len(scenes)}:v=1:a=0[base];"
                       f"[{len(scenes)}:a]{LOUD}[audio];"
                       "[base]setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709,"
                       "ass=edit.ass[video]")
        roughcut._run([*inputs, "-filter_complex_threads", "2", "-filter_complex", ";".join(filters),
                       "-map", "[video]", "-map", "[audio]", "-map_metadata", "-1", "-c:v", "libx264",
                       "-threads", "4", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
                       "-r", str(FPS), "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "cut.mp4"],
                      "Vertical encode failed. Check trims and FFmpeg support for libass and H.264.",
                      cwd=work, timeout=240)
        check = roughcut._run(["-progress", "pipe:1", "-i", str(target), "-map", "0:v:0", "-map", "0:a:0",
                               "-af", "volumedetect", "-f", "null", "-"],
                              "Couldn't decode the portrait cut.", timeout=120)
        roughcut._check_audio(check)
        frames = re.findall(r"^frame=(\d+)", check.stdout, re.M)
        if not frames or int(frames[-1]) != sum(r["frames"] for r in timeline["scenes"]):
            raise ValueError("Missing vertical frames. Check the source trims.")
        output.with_suffix(".json").write_text(json.dumps(levels), encoding="utf-8")
        target.replace(output)
    return output
