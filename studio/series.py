"""Cut two private, editable drafts from an episode folder and a local shot list."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, ExitStack
import json
import math
import os
from pathlib import Path
import re
import shutil
import tempfile

from scout.storage import digest, prepare_preview, DiscoveryError
from . import agent, archive, diagram, editor, excerpts, heart, music, roughcut, story, vertical
from .animate import CUTS as TARGETS
from .picker import ADULT
from .store import Store, now, uid

LABELS = {"youtube": "YouTube Shorts", "tiktok": "TikTok"}
BEAT_MS = 6000  # The longest sound that may play without words. Dialogue has subtitles to hold it, so it may run longer.
BLEND = 2  # Frames a scene's sound overlaps its neighbours, so it never drops out as the narrator starts or stops.
PHONE_LEVEL = .17  # Average brightness, from 0 to 1, that a dark shot is lifted towards.
# Dialogue sits in the centre of a surround mix, and a plain mono mix buries it under the score. A film also whispers
# and shouts further apart than a phone speaker can follow, so bring those closer together.
SPEECH = "pan=mono|c0<FC+0.4*FL+0.4*FR,acompressor=threshold=-30dB:ratio=3:attack=10:release=250:knee=6:makeup=2"


def number(value, low, high):
    return type(value) in (float, int) and low <= value <= high


def beat_frames(row):
    """Whole frames only, because rounding up could run past the shot."""
    return row["original_ms"] * vertical.FPS // 1000


def _carries_on(before, row):
    """A conversation is one unbroken take of sound over several shots, so each has to start where the last one stopped."""
    return ("original_ms" in before and "original_ms" in row
            and all(before.get(k) == row.get(k) for k in ("episode", "extra", "gain_db", "speech"))
            and abs(before["start"] + beat_frames(before)/vertical.FPS - row["start"]) <= .002)


def validate(spec):
    if (not isinstance(spec, dict) or not isinstance(spec.get("tone"), str)
            or spec["tone"] not in story.TONES):
        raise ValueError("Choose a narration tone.")
    music.check(spec.get("music"))
    rows = spec.get("scenes")
    if not isinstance(rows, list) or not 2 <= len(rows) <= roughcut.MOST:
        raise ValueError(f"Use 2 to {roughcut.MOST} scenes.")
    for i, row in enumerate(rows):
        if (not isinstance(row, dict) or not isinstance(row.get("episode"), str)
                or not re.fullmatch(r"S\d{2}E\d{2}", row["episode"])
                or not number(row.get("start"), 0, 86400)
                or (row.get("pan") is not None and not number(row["pan"], 0, 1))
                or any(type(row.get(k, False)) is not bool for k in ("extra", "joined", "speech", "square"))
                or (row.get("square") and row.get("pan") is None)):
            raise ValueError("Check the episode code, start time, crop and extra flag.")
        if "original_ms" in row:
            longest = excerpts.SOUND_MS if row.get("speech") else BEAT_MS
            if (type(row["original_ms"]) is not int or not 125 <= row["original_ms"] <= longest
                    or "line" in row or not number(row.get("gain_db", 0), -18, 18)):
                raise ValueError(f"Use 125–{longest} ms of original sound without a line, gain from −18 to +18 dB.")
        elif row.keys() & {"gain_db", "joined", "speech"}:
            raise ValueError("Only original audio can set gain or join another shot.")
        if row.get("joined") and (not i or not _carries_on(rows[i-1], row)):
            raise ValueError("A joined shot has to carry straight on from the one before.")
    if len({row.get("extra", False) for row in rows}) != 2:
        raise ValueError("Include shared scenes and at least one extra TikTok scene.")
    if not any(not s.get("extra") and "line" in s for s in rows):
        raise ValueError("Include shared narration.")
    for text in [spec.get("title"), spec.get("work"), *(s.get("line") for s in rows if "original_ms" not in s)]:
        if (not isinstance(text, str) or not 0 < len(text.strip()) <= 4000
                or not text.isprintable() or ADULT.search(text)):
            raise ValueError("Provide a non-adult title, work and narration for each scene.")


def listed(media):
    """The private media list the library writes, or nothing for a plain folder. It gives films a code too."""
    return json.loads(media.read_text(encoding="utf-8")) if media.suffix == ".json" else {}


def _matches(media, codes, records):
    matches, found = {code: [] for code in codes}, []
    for source in media if isinstance(media, (list, tuple)) else [media]:
        if source.suffix == ".json":
            data = listed(source)
            for code, name in data["files"].items():
                if code not in matches:
                    continue
                path = Path(name)
                row = records.get((data.get("title"), code))
                if row and row["path"] == name and not path.is_symlink():
                    matches[code].append((path, row))
                else:
                    found.append((path, {code}))
        else:
            found += [(path, set(re.findall(r"(?<![A-Z0-9])S\d{2}E\d{2}(?!\d)", path.stem.upper(), re.ASCII)))
                      for path in source.rglob("*") if source.resolve() in path.resolve().parents]
    for path, coded in found:
        if path.suffix.lower() not in (".mkv", ".mp4") or path.is_symlink() or not path.is_file():
            continue
        for code in coded:
            if code in matches:
                matches[code].append((path.resolve(), None))
    for code, paths in matches.items():
        if len(paths) != 1:
            raise ValueError(f"Expected one local video for {code}, found {len(paths)}.")
    return {code: paths[0] for code, paths in matches.items()}


def locate(media, codes):
    """Local-only lookup for callers that don't manage a download lifetime."""
    return {code: (path, digest(path)) for code, (path, _) in _matches(media, codes, {}).items()}


@contextmanager
def sources(media, codes, *, handoff=False):
    """Lease just the required files, sharing a verified copy across Spotter handoffs."""
    from . import library
    home = archive.HOME
    inputs = media if isinstance(media, (list, tuple)) else [media]
    managed = any(p.suffix == ".json" and p.resolve().parent == library.LISTS.resolve() for p in inputs)
    if not managed:
        yield locate(media, codes)
        return
    with ExitStack() as stack:
        paths = {Path(path) for src in inputs if src.suffix == ".json"
                 for code, path in listed(src)["files"].items() if code in codes}
        for path in sorted(paths):
            stack.enter_context(archive.lock(archive.source_lock(home, path)))
        selected = _matches(media, codes, archive.catalog(home))
        files, cached = {}, {}
        for code, (path, row) in sorted(selected.items(), key=lambda item: (item[1][1] or {}).get("sha256", "")):
            if row and not path.exists():
                sha = row["sha256"]
                if sha not in cached:
                    cached[sha] = stack.enter_context(archive.restored(row, home, handoff=handoff))
                files[code] = cached[sha]
            else:
                checksum = digest(path)
                if row and row["sha256"] != checksum:
                    raise ValueError("A local source differs from its archived version.")
                files[code] = path, checksum
        yield files


def timing(spec, folder, limits=None):
    """Speak every line, then name everything that has to change at once, with what was measured, so one more try is enough."""
    rows = spec["scenes"]
    audio, chars = vertical.takes([s["line"] for s in rows if "line" in s], folder, story.pace(spec))
    spoken = iter(audio)
    frames = [beat_frames(s) if "original_ms" in s else math.ceil(next(spoken).stat().st_size / (2 * roughcut.SAMPLES_PER_FRAME))
              for s in rows]
    if limits is not None and len(limits) != len(frames):
        raise ValueError("Each selected shot needs a duration limit.")
    long = {p: sum(f for f, s in zip(frames, rows) if p == "tiktok" or not s.get("extra")) / vertical.FPS for p in TARGETS}
    wrong = [f"The {p} cut runs {long[p]:.1f} s. Keep it between {low//1000} and {high//1000}."
             for p, (low, high) in TARGETS.items() if not low <= long[p]*1000 <= high]
    if wrong:
        wrong += [f"The {p} cut runs {long[p]:.1f} s, which fits." for p, (low, high) in TARGETS.items() if low <= long[p]*1000 <= high]
        wrong.append("Seconds each line takes: " + "; ".join(f"“{s['line']}” {f/vertical.FPS:.1f}" for f, s in zip(frames, rows) if "line" in s) + ".")
    over = [f"“{s.get('line', '')}” runs {math.ceil(f*1000/vertical.FPS)} ms, its shot {limit} ms"
            for f, s, limit in zip(frames, rows, limits or ()) if f*1000 > limit*vertical.FPS]
    if over:
        wrong.append("Shorten each line that outlasts its verified shot, or give it a longer one: " + "; ".join(over) + ".")
    if wrong:
        raise agent.Unusable("\n".join(wrong))
    return frames, chars


def settings(row, frames):
    pan = row.get("pan")
    ms = frames * 1000 // vertical.FPS
    drawing = row.get("diagram")
    if drawing is not None:
        span = drawing.get("span_ms") if isinstance(drawing, dict) else None
        if type(span) is not int or not 0 < span <= 180000:
            raise ValueError("Check the drawing duration.")
        diagram.validate(drawing, span, span)
        drawing = diagram.fit(drawing, ms, ms)
        if not drawing:
            raise ValueError("The drawing doesn't fit this line.")
    v = dict(vertical.DEFAULT, framing="fit" if pan is None else "square" if row.get("square") else "fill",
             pan_x=500 if pan is None else round(1000*pan), diagram=drawing,
             position=row.get("position", "bottom"), captions=row.get("captions"), label=row.get("label"),
             marks=[row["mark"]] if "mark" in row else row.get("marks", []))
    vertical.validate(v, ms, ms)
    return v


def _demux(path):
    return "matroska" if path.suffix.lower() == ".mkv" else "mov"


def sounds(rows, frames, files, folder):
    """The show's own sound for each scene that plays it. A conversation is taken once and shared out by the frame,
    so it runs on unbroken while the picture cuts between its shots."""
    out, i = [None]*len(rows), 0
    while i < len(rows):
        j = i+1
        while j < len(rows) and rows[j].get("joined"):
            j += 1
        if "original_ms" in rows[i]:
            row, path = rows[i], files[rows[i]["episode"]][0]
            _sound(path, _demux(path), round(row["start"]*1000), sum(frames[i:j]), row.get("gain_db", 0), folder/"take.pcm",
                   SPEECH + "," if row.get("speech") else "")
            take = memoryview((folder/"take.pcm").read_bytes())
            for k in range(i, j):
                size = 2*frames[k]*roughcut.SAMPLES_PER_FRAME
                out[k], take = bytes(take[:size]), take[size:]
        i = j
    return out


def beds(rows, frames, files, folder):
    """Where the narrator speaks, the scene we just heard runs on from the moment it stopped, as (first sample, sound) pairs for this cut.
    Actors sit in the centre of a film's sound, so leaving that out keeps them from talking under the narrator."""
    out, at, i = [], 0, 0
    while i < len(rows):
        j = i+1
        while j < len(rows) and "line" in rows[j] and "line" in rows[i]:
            j += 1
        if "line" in rows[i]:
            before = rows[i-1] if i else None
            source, start = (before, before["start"] + frames[i-1]/vertical.FPS) if before else (rows[i], rows[i]["start"])
            early, late = BLEND if i else 0, BLEND if j < len(rows) else 0
            path, demux = files[source["episode"]][0], _demux(files[source["episode"]][0])
            try:
                _sound(path, demux, round((start - early/vertical.FPS)*1000), sum(frames[i:j])+early+late, 0, folder/"bed.pcm", _away(path, demux))
                bed = music.samples((folder/"bed.pcm").read_bytes())
                for n, ramp in ((early or 1, 1), (late or vertical.FPS//2, -1)):  # Ease in and out, slower at the very end.
                    ramp_over = n*roughcut.SAMPLES_PER_FRAME
                    for k in range(min(ramp_over, len(bed))):
                        bed[k if ramp > 0 else -1-k] = round(bed[k if ramp > 0 else -1-k]*k/ramp_over)
                out.append(((at-early)*roughcut.SAMPLES_PER_FRAME, bed))
            except ValueError:
                pass  # The film ends there or falls silent, so the narrator speaks alone.
        at += sum(frames[i:j])
        i = j
    return out


def _away(path, demux):
    """A mix without the actors, as far as the film's sound allows."""
    log = roughcut._run(["-protocol_whitelist", "file", "-f", demux, "-i", str(path), "-map", "0:a:0", "-t", "0.1", "-f", "null", "-"],
                        "Couldn't read the film's sound.").stderr
    kind = re.search(r"Audio: .*?\b(mono|stereo|[57]\.1)\b", log)
    return {"mono": "", "stereo": "pan=mono|c0=0.7*FL-0.7*FR,"}.get(kind[1] if kind else "mono", "pan=mono|c0=0.7*FL+0.7*FR,")


def _sound(path, demux, start, frames, gain, target, mix=""):
    """Extract only the requested beat. Never retain a whole episode audio track."""
    samples = frames * roughcut.SAMPLES_PER_FRAME
    duration = samples / heart.RATE
    filters = (f"{mix}aresample={heart.RATE}:first_pts=0,atrim=end_sample={samples},asetpts=N/SR/TB,"
               f"volume={gain}dB,afade=t=in:d=0.015,afade=t=out:st={duration-.08:.6f}:d=0.08,"
               "alimiter=limit=0.82:level=false:latency=true")
    roughcut._run(["-protocol_whitelist", "file", "-f", demux, "-ss", f"{start/1000:.3f}",
                   "-i", str(path), "-map", "0:a:0", "-vn", "-sn", "-dn",
                   "-af", filters, "-ac", "1", "-ar", str(heart.RATE), "-f", "s16le", str(target)],
                  "Could not extract the selected episode sound.")
    if target.stat().st_size != 2*samples or not any(target.read_bytes()):
        raise ValueError("Original sound is incomplete or silent. Check the source interval.")


def lift(path, demux, start, frames):
    """Brighten a shot too dark for a phone. Keeps black as black and leaves normal shots alone."""
    log = roughcut._run(["-protocol_whitelist", "file", "-f", demux, "-ss", f"{start/1000:.3f}", "-threads", "3",
                         "-t", f"{frames/vertical.FPS:.3f}", "-i", str(path), "-map", "0:v:0", "-an", "-sn", "-dn",
                         "-vf", "fps=12,scale=320:-2,format=yuv420p,signalstats,metadata=print:file=-", "-f", "null", "-"],
                        "Unable to measure how dark the shot is.").stdout
    def middle(key):
        found = sorted(float(v) for v in re.findall(rf"signalstats\.{key}=([\d.]+)", log))
        return max(0, (found[len(found)//2] - 16) / 219) if found else 1
    level, black = middle("YAVG"), min(.04, .6*middle("YLOW"))
    if level >= PHONE_LEVEL:
        return 1, ""
    level = max(.004, (level - black) / (1 - black))
    gamma = round(max(1, min(2, math.log(level) / math.log(PHONE_LEVEL))), 2)
    return gamma, (f",lutyuv=y='clip(16+219*pow(max(0,(val-16)/219-{black:.4f})/{1-black:.4f},{1/gamma:.4f}),16,235)'"
                   f",eq=saturation={1 + (gamma-1)/2:.3f}")


def select(root, media, row, frames, work, heard=None):
    path, checksum = media
    start = round(row["start"] * 1000)
    code = row["episode"]
    demux = _demux(path)
    assets = root / "assets"
    assets.mkdir(mode=0o700, exist_ok=True)
    gamma, brighten = lift(path, demux, start, frames)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        raw, proxy = Path(tmp)/"shot.mp4", Path(tmp)/"proxy.mp4"
        roughcut._run(["-protocol_whitelist", "file", "-f", demux, "-ss", f"{start/1000:.3f}",
                       "-threads", "3", "-i", str(path), "-map", "0:v:0", "-an", "-sn", "-dn",
                       "-map_metadata", "-1", "-map_chapters", "-1",
                       "-vf", f"{vertical.TIMED},format=yuv420p{brighten}",
                       "-frames:v", str(frames), "-c:v", "libx264", "-crf", "16", "-preset", "veryfast",
                       "-threads", "3", "-fs", str(excerpts.MAX_BYTES), str(raw)],
                      f"Unable to extract the requested shot from {code}.")
        ext, duration = prepare_preview(raw, proxy)
        if round(duration * vertical.FPS) != frames:
            raise ValueError(f"Not enough frames in {code} at {start/1000:g}s. Check the trim and size.")
        key = editor.digest([checksum, start, frames])
        receipt = dict(title=f"{work} · {code} · {start/1000:g}s", page_url="", credit=f"{work} · {code}",
                       basis="Creator-supplied episode. Check the license for this use.",
                       constraints="Private review. Verify terms and credit before approval.",
                       origin="episode", episode_sha256=checksum, in_ms=start, lift=gamma, confirmed=False, reviewer=None,
                       shot_key=key, asset_id=uid(), destinations=[], expires_at=None, cost_usd=None,
                       imported_at=now(), extension=ext, size_bytes=raw.stat().st_size, duration_ms=round(duration*1000),
                       sha256=digest(raw), preview_sha256=digest(proxy))
        if heard is not None:
            sound = Path(tmp)/"sound.pcm"
            sound.write_bytes(heard)
            receipt.update(sound_sha256=digest(sound), gain_db=row.get("gain_db", 0))
        clip = excerpts.visual(receipt)
        if "sound_ref" in clip:
            sound.replace(root / clip["sound_ref"])
        raw.replace(root / clip["private_ref"])
        proxy.replace(root / clip["preview_ref"])
        return clip


def episode_for(spec, platform, clips):
    ident = uid()
    scenes, needs = [], []
    for row, (clip, v, frames) in zip(spec["scenes"], clips):
        if platform == "youtube" and row.get("extra"):
            continue
        label = clip["source"]["title"]
        terms = story.usage_defaults(clip["source"])
        terms.update(evidence=label + " · SHA256 " + clip["receipt"]["episode_sha256"],
                     usage_decision_id=None, sha256=clip["sha256"], expires_at=None,
                     reviewer_id=None, allowed_destinations=[])
        needs.append(dict(label=label, kind="scene", required=True, covered=True, sources=[clip["source"]]))
        scenes.append(dict(scene_id=uid(), need_index=len(scenes), label=label, narration=row.get("line", ""),
                           claims=[dict(text=row["line"], kind="theory", sources=[], review_status="creative")]
                           if "line" in row else [],
                           usage=terms, usage_decision_id=None, alternatives=[clip], visual=clip, proposal=None,
                           source_in_ms=0, source_out_ms=frames*1000//vertical.FPS, vertical=v))
    title = spec["title"] + " · " + LABELS[platform]
    topic = dict(id=ident, title=title, work=spec["work"], needs=needs, status="ready",
                 reason="Local excerpts for review.", required=len(needs), covered=len(needs))
    return dict(episode_id=ident, topic_id=ident, title=title, work=spec["work"], topic=topic,
                revision=1, state="draft", created_at=now(), tone=spec["tone"], music=spec["music"], destinations=[platform], scenes=scenes)


def _says(row):
    """The show's own words in this scene. A subtitle that runs on over a cut is in both scenes, but its words are in one."""
    if "original_ms" not in row:
        return ""
    return row.get("says", " ".join(" ".join(c["text"].split()) for c in row.get("captions") or []))


def build(spec, media, output, *, limits=None, under=False):
    """Use a new private studio. Publish the pair locally only when both drafts decode. under is a private trial that lets
    the show's sound run on beneath the narrator."""
    validate(spec)
    if output.exists():
        raise ValueError("Use a fresh directory for the two cuts.")
    output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        root = Path(tmp)/"pair"
        cache = root/"reviews"/"vertical"
        cache.mkdir(parents=True)
        frames, chars = timing(spec, cache, limits)
        rows = spec["scenes"]
        edits = [settings(row, n) for row, n in zip(rows, frames)]
        with sources(media, {s["episode"] for s in rows}) as files:
            heard = sounds(rows, frames, files, Path(tmp))
            kept = {p: beds(*zip(*((r, f) for r, f in zip(rows, frames) if p == "tiktok" or not r.get("extra"))), files, Path(tmp))
                    for p in TARGETS} if under else {}
            with ThreadPoolExecutor(3) as pool:
                made = pool.map(lambda job: select(root, files[job[0]["episode"]], job[0], job[1], spec["work"], job[2]), zip(rows, frames, heard))
                clips = list(zip(made, edits, frames))
        report = root/"report.json"
        report.write_text(json.dumps(dict(generated_at=now(), offline=True, downloaded_bytes=0,
                                          destinations=list(LABELS.values()), topics=[])))
        store = Store(root, report, "local-creator")
        results = {}
        spec = dict(spec, music=music.choose(spec, music.latest(spec["title"])))  # Both cuts share a tune.
        for platform in TARGETS:
            episode = episode_for(spec, platform, clips)
            if editor.problems(episode, root, allow_pending=True):
                raise ValueError("Check the local scene details.")
            plan, audio, _ = vertical.plan(root, episode, cache)
            video = vertical.render(root, episode, plan, audio, cache, kept.get(platform))
            shutil.copyfile(video, root/f"{platform}.mp4")
            (root/f"{platform}.srt").write_text(plan["srt"], encoding="utf-8")
            shown = [s for s in rows if platform == "tiktok" or not s.get("extra")]
            vertical.record(root/f"{platform}.mp4", episode["title"], [
                dict(scene_id=r["scene_id"], start_ms=r["start_ms"], end_ms=r["end_ms"], line=s.get("line", ""),
                     original="original_ms" in s, joined=s.get("joined", False), says=_says(s), label=s.get("label"), shot=s.get("shot", ""),
                     marks=[dict(kind=m["kind"], start_ms=r["start_ms"]+m["start_ms"], end_ms=r["start_ms"]+m["end_ms"])
                            for m in vertical.settings_for(e)["marks"]])
                for s, e, r in zip(shown, episode["scenes"], plan["scenes"])], episode["episode_id"], episode["revision"],
                **json.loads(video.with_suffix(".json").read_text(encoding="utf-8")))
            with store.transaction() as db:
                store.append(db, episode)
                if platform == "tiktok":
                    store.usage(db, episode, "vertical_voice", chars, "characters")
                    size = sum(c["receipt"]["size_bytes"] for c, _, _ in clips)
                    size += sum((root/c["sound_ref"]).stat().st_size for c, _, _ in clips if "sound_ref" in c)
                    store.usage(db, episode, "media_snapshot", size, "bytes")
            results[platform] = plan["duration_ms"]
        root.rename(output)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("script", "media", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        result = build(json.loads(args.script.read_text(encoding="utf-8")), args.media, args.output)
    except (ValueError, OSError, DiscoveryError) as exc:
        parser.error(str(exc))
    for platform, ms in result.items():
        print(f"{platform}.mp4 · {ms/1000:.2f}s · private review")


if __name__ == "__main__":
    main()
