"""Run Kokoro Heart once per draft in its own local Python environment."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import wave

HOME = Path(__file__).resolve().parents[1] / ".venv-heart"
FILES = {
    "model.onnx": "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5",
    "voices.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
}
VOICE = "af_heart"
SPEED = 0.88
LANGUAGE = "en-us"
RATE = 24000
PAUSE_MS = 300
MAX_SECONDS = 180
SETUP_ERROR = "Kokoro Heart is unavailable. Check the local voice setup in README.md."


def cache_key(speed=None):
    return ["kokoro-onnx-0.5.0-v3", FILES, VOICE, speed or SPEED, LANGUAGE, PAUSE_MS]


def synthesize(lines, folder, speed=None):
    # Send plain text on stdin. The isolated worker only writes numbered WAVs in
    # the temporary review directory and does not need access to the episode.
    try:
        subprocess.run([str(HOME / "bin/python"), "-I", str(Path(__file__).resolve()), str(speed or SPEED)],
                       cwd=folder, input=json.dumps(lines).encode(), capture_output=True,
                       check=True, timeout=120)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Kokoro Heart timed out. Try shortening the narration.") from exc
    except subprocess.CalledProcessError as exc:
        if exc.returncode == 2:
            raise ValueError("Shorten the narration to fit the three-minute draft preview.") from exc
        if exc.returncode == 3:
            raise ValueError("Kokoro Heart couldn't read a passage. Check the text or split it up.") from exc
        raise ValueError(SETUP_ERROR) from exc
    except OSError as exc:
        raise ValueError(SETUP_ERROR) from exc


ONES = ("", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
        "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen")
TENS = ("", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")


def _pair(n):
    return ONES[n] if n < 20 else TENS[n//10] + ("-" + ONES[n % 10] if n % 10 else "")


def _year(match):
    n, plural = int(match[1]), match[2]
    last = "hundred" if n % 100 == 0 else "oh " + ONES[n % 100] if n % 100 < 10 else _pair(n % 100)
    if plural:
        last = last[:-1] + "ies" if last.endswith("y") else last + "s"
    return f"{_pair(n//100)} {last}"


def _money(match):
    article, sign, amount, scale = match.groups()
    unit = {"$": "dollar", "£": "pound", "€": "euro"}[sign]
    return f"{article or ''}{amount}{scale or ''} {unit}{'' if article or amount == '1' and not scale else 's'}"


def spoken(line):
    """Spell out what Kokoro misreads. It says 1859 as a plain number, 10,000 as "ten, zero zero zero"
    and $5 as "dollar five"."""
    line = re.sub(r"(?<![\w$£€.,-])(1[1-9]\d\d|20[1-9]\d)(s?)(?!\w|[.,]\d)", _year, line)
    line = re.sub(r"(\b[Aa]n? )?([$£€])(\d+(?:[.,]\d+)*)( (?:hundred|thousand|million|billion|trillion)\b)?", _money, line)
    return re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", line)


def _number(n):
    for size, name in ((10**9, "billion"), (10**6, "million"), (1000, "thousand"), (100, "hundred")):
        if n >= size:
            return f"{_number(n//size)} {name}" + (" " + _number(n % size) if n % size else "")
    return _pair(n) or "zero"


def aloud(line):
    """Every number as the words a listener hears. For timing and checking, never for the voice itself."""
    return re.sub(r"\d{1,12}", lambda m: _number(int(m[0])), spoken(line))


def passages(line):
    """Keep adjacent sentences together, splitting long lines before inference."""
    text = " ".join(spoken(line).replace("[", " ").replace("]", " ").split())
    while len(text) > 220:
        stops = list(re.finditer(r"(?<=[.!?]) ", text[:221]))
        cut = stops[-1].start() if stops else text.rfind(" ", 0, 221)
        if cut <= 0:
            raise ValueError("Word too long")
        yield text[:cut]
        text = text[cut+1:]
    if not text:
        raise ValueError("Empty narration")
    yield text


def _render(lines, speed):
    # These dependencies are optional for Scout, the editor and fixture tests.
    import numpy as np
    import onnxruntime
    from kokoro_onnx import Kokoro

    for name, expected in FILES.items():
        with (HOME / name).open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                sys.exit(1)
    onnxruntime.disable_telemetry_events()
    engine = Kokoro(str(HOME / "model.onnx"), str(HOME / "voices.bin"))
    remaining = RATE * MAX_SECONDS
    pause = RATE * PAUSE_MS // 1000
    for index, line in enumerate(lines):
        with wave.open(f"{index}.wav", "wb") as output:
            output.setparams((1, 2, RATE, 0, "NONE", ""))
            for part in passages(line):
                sounds = engine.tokenizer.phonemize(part, LANGUAGE)
                # Kokoro may silently truncate a very long phoneme sequence.
                if not 0 < len(sounds) <= 500:
                    raise ValueError("Invalid phoneme count")
                audio, rate = engine.create(sounds, VOICE, speed=speed, is_phonemes=True)
                if rate != RATE or not audio.size or not np.isfinite(audio).all() or abs(audio).max() < 0.001:
                    raise ValueError("Invalid audio")
                remaining -= len(audio) + pause
                if remaining < 0:
                    sys.exit(2)
                output.writeframes((audio.clip(-1, 1) * 32767).astype("<i2").tobytes())
                output.writeframes(bytes(2 * pause))


if __name__ == "__main__":
    try:
        _render(json.load(sys.stdin), float(sys.argv[1]))
    except ValueError:
        sys.exit(3)
