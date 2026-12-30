"""A local, disposable voice preview. Never used as a release render."""
from pathlib import Path
import re
import subprocess
import tempfile

from scout.model import DiscoveryError
from scout.storage import ffmpeg
from . import heart, importer, story

FPS = 24
RATE = heart.RATE
SAMPLES_PER_FRAME = RATE // FPS
MAX_SECONDS = heart.MAX_SECONDS
MOST = 60  # Scenes in one cut. A conversation uses one for each of its shots.


def _run(args, error, *, cwd=None, timeout=60):
    try:
        # Without -y, FFmpeg keeps a file that is already there and still reports success.
        return subprocess.run([ffmpeg(), "-nostdin", "-y", "-hide_banner", "-nostats", "-xerror",
                               *args], capture_output=True, timeout=timeout, cwd=cwd, text=True,
                              errors="replace", check=True)
    except DiscoveryError as exc:
        raise ValueError(str(exc)) from exc
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(error) from exc


def _check_audio(result):
    peak = re.search(r"max_volume:\s*([-0-9.]+) dB", result.stderr)
    if not peak or float(peak[1]) < -60:
        raise ValueError("The draft voice was silent. Check the narration text.")


def _voice(folder, index):
    original = folder / f"{index}.wav"
    pcm = folder / f"{index}.pcm"
    # Measure decoded speech, including any pauses added by the local voice.
    result = _run(["-protocol_whitelist", "file", "-format_whitelist", "wav",
                   "-i", str(original), "-map", "0:a:0", "-af", "volumedetect",
                   "-ac", "1", "-ar", str(RATE), "-t", str(MAX_SECONDS + 1),
                   "-f", "s16le", str(pcm)],
                  "Couldn't read the draft voice. Check the Kokoro Heart setup.")
    _check_audio(result)
    return pcm, pcm.stat().st_size // 2


def original(scene):
    return not scene["narration"] and bool(scene["visual"].get("sound_ref"))


def sound_trim(root, scene, folder):
    """Read only the current trim of the verified, separate mono audio."""
    ref = scene["visual"]["sound_ref"]
    start, end = scene["source_in_ms"], scene["source_out_ms"]
    output = folder / f"{Path(ref).stem}-{start}-{end}.pcm"
    if output.is_symlink():
        raise ValueError("Unsafe original audio cache.")
    # Take the whole of the last frame. A few missing samples would click between two shots of one conversation.
    first = start*RATE//1000
    samples = (root/ref).read_bytes()[2*first:2*(first + ((end-start)*FPS+999)//1000*SAMPLES_PER_FRAME)]
    if not samples:
        raise ValueError("Original audio trim is empty.")
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        path = Path(temp)/"trim.pcm"
        path.write_bytes(samples)
        path.replace(output)
    return output


def _compose(root, scenes, folder, target, speed):
    inputs, filters, pairs = [], [], []
    frame_count = 0
    for i, scene in enumerate(scenes):
        visual = scene["visual"]
        start, end = scene["source_in_ms"], scene["source_out_ms"]
        if not 0 <= start < end <= visual["duration_ms"]:
            raise ValueError(f"Check the trim for scene {i + 1}.")
        if not original(scene) and not scene["narration"].strip():
            raise ValueError(f"Add narration to scene {i + 1} to hear the draft.")
        importer.verify(root, visual)

    lines = [s["narration"] for s in scenes if not original(s)]
    if lines:
        heart.synthesize(lines, folder, speed)
    spoken = iter(range(len(lines)))
    for i, scene in enumerate(scenes):
        visual = scene["visual"]
        start, end = scene["source_in_ms"], scene["source_out_ms"]
        if original(scene):
            voice = sound_trim(root, scene, folder)
            samples = voice.stat().st_size // 2
        else:
            voice, samples = _voice(folder, next(spoken))
        # At 24 fps each frame spans exactly 1,000 samples. Round up both tracks
        # together. Heart already includes the breath after each line.
        duration = end - start
        frames = max((duration * FPS + 999) // 1000,
                     (samples + SAMPLES_PER_FRAME - 1) // SAMPLES_PER_FRAME)
        frame_count += frames
        if frame_count > MAX_SECONDS * FPS:
            raise ValueError("Shorten the narration or trims to fit the three-minute draft preview.")
        inputs.extend(["-protocol_whitelist", "file", "-threads", "1", "-f", "mov",
                       "-ss", f"{start / 1000:.3f}", "-t", f"{duration / 1000:.3f}",
                       "-i", str(root / visual["preview_ref"]), "-f", "s16le", "-ar", str(RATE),
                       "-ac", "1", "-i", str(voice)])
        filters.extend([
            f"[{2*i}:v]fps={FPS}:start_time=0,scale=960:540:force_original_aspect_ratio=decrease:"
            "force_divisible_by=2,pad=960:540:(ow-iw)/2:(oh-ih)/2,setsar=1,"
            f"tpad=stop_mode=clone:stop={frames},trim=end_frame={frames},setpts=N/({FPS}*TB)[v{i}]",
            f"[{2*i+1}:a]apad=whole_len={frames * SAMPLES_PER_FRAME},asetpts=PTS-STARTPTS[a{i}]",
        ])
        pairs.append(f"[v{i}][a{i}]")
    filters.append("".join(pairs) + f"concat=n={len(scenes)}:v=1:a=1[v][a]")
    _run([*inputs, "-filter_complex_threads", "2", "-filter_complex", ";".join(filters),
          "-r", str(FPS), "-map", "[v]", "-map", "[a]", "-map_metadata", "-1", "-c:v", "libx264",
          "-threads", "2", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
          "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", str(target)],
         "Couldn't combine the clips and narration. Check the selected trims and FFmpeg.")
    check = _run(["-progress", "pipe:1", "-i", str(target), "-map", "0:v:0", "-map", "0:a:0",
                  "-af", "volumedetect", "-f", "null", "-"],
                 "Couldn't decode the narrated preview. Check the selected clips.")
    _check_audio(check)
    frames = re.findall(r"^frame=(\d+)", check.stdout, re.M)
    if not frames or int(frames[-1]) != frame_count:
        raise ValueError("The preview is missing frames. Try a longer trim for each scene.")


def build(root: Path, episode: dict, output: Path) -> None:
    """Render all saved trims and lines privately, replacing output only on success."""
    scenes = episode["scenes"]
    if not 1 <= len(scenes) <= MOST:
        raise ValueError(f"A narrated draft needs between 1 and {MOST} scenes.")
    try:
        with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
            folder = Path(tmp)
            target = folder / "review.mp4"
            _compose(root, scenes, folder, target, story.pace(episode))
            target.replace(output)
    except OSError as exc:
        raise ValueError("Check free space and write access for the studio preview.") from exc
