"""Prepare the private audition using the studio's existing local Heart worker."""
import hashlib
import json
from pathlib import Path
import sys
import wave

from studio import heart

HERE = Path(__file__).resolve().parent


def speak(root):
    folder = root / "speech"
    folder.mkdir(exist_ok=True, mode=0o700)
    lines = (HERE / "script.txt").read_text().splitlines()
    texts = [s.replace("/", " ").replace("|", " ") for s in lines]
    keys = [hashlib.sha256(json.dumps([heart.cache_key(), t]).encode()).hexdigest() for t in texts]
    missing = [i for i, k in enumerate(keys) if not (folder / (k + ".wav")).is_file()]
    if missing:
        import tempfile
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            heart.synthesize([texts[i] for i in missing], tmp)
            for j,i in enumerate(missing):
                (Path(tmp) / f"{j}.wav").replace(folder / (keys[i] + ".wav"))
    start = 0
    with wave.open(str(root / "heart.wav"), "wb") as out:
        out.setparams((1, 2, heart.RATE, 0, "NONE", ""))
        for i,(k,line) in enumerate(zip(keys,lines)):
            with wave.open(str(folder / (k+".wav"))) as w:
                assert (w.getnchannels(),w.getsampwidth(),w.getframerate()) == (1,2,heart.RATE)
                data = w.readframes(w.getnframes())
            out.writeframes(data)
            dur = len(data)/2/heart.RATE
            print(f"{i:2}  {start:6.2f} + {dur:4.2f}   {line}")
            start += dur
    print(start)


if __name__ == "__main__":
    speak(Path(sys.argv[1]))
