"""Put one of Scout's own tunes under a finished cut, clear of the voice and of the show's own sound."""
from array import array
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

from . import heart, roughcut, tunes
from .story import HEAVY, tone

MOODS = tunes.MOODS
UNDER_DB = -11.5  # Beside the narration on a phone. The creator could hear –16 and asked for more.
CARRY_DB = -12  # The show's own sound under the narrator, in the trial that lets a scene run on.
ACTORS_DB = -4  # The narrator beside the actors in that trial, so the scene stays in front.
FAINT_DB = -65  # Nothing worth carrying on. Raising it would only bring up hiss.
PEAK = 8192  # Never above –12 dBFS, however loud one hit is.
REST = heart.RATE * 35 // 100  # The tune stops for a breath before the last line.
SHORTEST = heart.RATE * 3 // 2  # Less than this between two beats of original sound isn't worth starting for.
# What to play when the script doesn't say. Tender is left for a person or Crafter to choose.
BY_TONE = dict(playful=("hop", "sneak", "chase", "strut", "march", "caper"), genz=("strut", "hop", "chase", "caper", "sneak"),
               storyteller=("caper", "ticking", "march", "sneak"))
PRIVATE = Path(__file__).resolve().parents[1]
RECORDS = [(PRIVATE / ".studio" / "crafter-runs", "*/cuts/*.json"), (PRIVATE / "library" / "animations", "*/*.json"),
           (PRIVATE / "library" / "stories", "*/*.json")]
SETUP_ERROR = "Couldn't make the music. Check the local voice setup in README.md, which it shares."


def _story(title):
    """Both cuts of a story carry its title, one with the platform after it."""
    return " ".join(title.split(" · ")[0].split()).casefold()


def check(name):
    if name is not None and (not isinstance(name, str) or name not in MOODS):
        raise ValueError(f"Unknown music “{name}”. Choose from {', '.join(MOODS)}, or leave music out.")


def latest(title=""):
    """The mood of the newest cut on this Mac, leaving out the story being made."""
    found = [(path.stat().st_mtime, path) for folder, pattern in RECORDS for path in folder.glob(pattern)
             if path.stem in ("youtube", "tiktok")]
    for _, path in sorted(found, reverse=True):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            if record.get("music") in MOODS and _story(record["title"]) != _story(title):
                return record["music"]
        except (OSError, ValueError, AttributeError, KeyError, TypeError):
            continue
    return None


def choose(story, avoid=None):
    """The mood a script names, or one that fits its tone. The same story always gets the same one."""
    name = story.get("music")
    check(name)
    if name:
        return name
    names = ("tender", "ticking") if HEAVY.search(story["title"]) else BY_TONE[tone(story)]
    names = [n for n in names if n != avoid]
    return names[_seed(story["title"], "mood") % len(names)]


def menu(last=None):
    """For the agent that writes the script."""
    return ("Optional top-level \"music\" names the tune under the whole cut: "
            + "; ".join(f"{name} ({mood['about']})" for name, mood in MOODS.items())
            + ". Pick what suits this story, and don't settle on one favourite."
            + (f" The last video used {last}, so prefer another." if last else "")
            + " The tune stops by itself for original sound. Leave music out and Scout chooses.")


def _seed(title, purpose):
    return int.from_bytes(hashlib.sha256(f"{purpose} {_story(title)}".encode()).digest()[:6], "big")


def samples(data):
    out = array("h", data)
    if sys.byteorder != "little":
        out.byteswap()
    return out


def on_a_phone(sound, work):
    """Average level in dB through a filter as weak in the bass as a phone speaker."""
    path = work / "level.pcm"
    path.write_bytes(samples(sound.tobytes()).tobytes())
    log = roughcut._run(["-f", "s16le", "-ar", str(heart.RATE), "-ac", "1", "-i", str(path), "-af",
                         "highpass=f=350:p=2,highpass=f=350:p=2,volumedetect", "-f", "null", "-"], "Couldn't measure the music.").stderr
    path.unlink()
    return float(re.search(r"mean_volume: (-?[\d.]+) dB", log)[1])


def spans(total, quiet, turn=None):
    """The stretches that may have music. None of it touches the show's own sound."""
    quiet = sorted(quiet)
    if turn and turn-REST > max([b for _, b in quiet if b <= turn], default=0) + 4*heart.RATE:
        quiet = sorted([*quiet, (turn-REST, turn)])
    out, at = [], 0
    for a, b in [*quiet, (total, total)]:
        if a > at:
            out.append((at, a))
        at = max(at, b)
    return [s for s in out if s[1]-s[0] >= SHORTEST] or out


def compose(mood, seed, length, plays, tail):
    """One reproducible tune, silent outside the stretches it may play."""
    task = dict(mood=mood, seed=seed, length=length, plays=plays, tail=tail)
    try:
        made = subprocess.run([str(heart.HOME / "bin/python"), "-I", tunes.__file__], input=json.dumps(task).encode(),
                              capture_output=True, check=True, timeout=120).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(SETUP_ERROR) from exc
    bed = samples(made)
    if len(bed) != length or not any(bed):
        raise ValueError(SETUP_ERROR)
    return bed


def carry(mix, beds, quiet, work):
    """Lower the narrator a little under the actors and let each scene's sound run on beneath. beds holds (first sample, sound) pairs,
    and quiet the stretches where the show plays alone. Return both levels on a phone, in dB, as None where there was nothing to set."""
    talk, at = [], 0
    for a, b in [*sorted(quiet), (len(mix), len(mix))]:
        talk += [(at, a)] if a > at else []
        at = max(at, b)
    if not talk or not quiet:
        return dict(voice_db=None, under_db=None)

    def level(sound, stretches):
        return on_a_phone(array("h", b"".join(sound[a:b].tobytes() for a, b in stretches)), work)
    actors, voice = level(mix, quiet), level(mix, talk)
    drop = max(-12, min(0, actors + ACTORS_DB - voice))
    gain = 10**(drop/20)
    for a, b in talk:
        for i in range(a, b):
            mix[i] = round(mix[i]*gain)
    voice, under = voice + drop, []
    for first, bed in beds:
        heard = on_a_phone(bed, work)
        if heard < FAINT_DB:
            continue
        lift = min(15, voice + CARRY_DB - heard)
        under.append(heard + lift - voice)
        gain = 10**(lift/20)
        for i, v in enumerate(bed, first):
            if 0 <= i < len(mix):
                mix[i] = max(-32768, min(32767, mix[i] + max(-PEAK, min(PEAK, round(v*gain)))))
    return dict(voice_db=round(voice-actors, 1), under_db=round(sum(under)/len(under), 1) if under else None)


def add(mix, mood, title, work, quiet=(), turn=None):
    """Mix a tune in beneath the finished narration and effects. quiet lists the stretches where the show's own sound
    plays alone, and turn is where the last line starts, all in samples.
    Return how far below the narration it sits on a phone, in dB, or None if there was no room for music."""
    plays = spans(len(mix), quiet, turn)
    if not plays:
        return None
    first, last = plays[-1]
    said = next((i for i in range(last-1, first, -1) if abs(mix[i]) > 300), last)
    tail = max(.3, min(tunes.TAIL, (last-said)/heart.RATE))  # Land the last chord as the voice stops.
    bed = compose(mood, _seed(title, mood), len(mix), plays, tail)

    def part(sound, stretches):
        return array("h", b"".join(sound[a:b].tobytes() for a, b in stretches))
    voice = on_a_phone(part(mix, spans(len(mix), quiet)), work)
    gain = 10**((UNDER_DB + voice - on_a_phone(part(bed, plays), work))/20)
    bed = array("h", (max(-PEAK, min(PEAK, round(v*gain))) for v in bed))
    under = on_a_phone(part(bed, plays), work) - voice
    for i, v in enumerate(bed):
        if v:
            mix[i] = max(-32768, min(32767, mix[i]+v))
    return round(under, 1)
