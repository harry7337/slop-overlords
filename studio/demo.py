"""Create a small offline Scout library for trying the scene editor."""
import argparse
from pathlib import Path
import subprocess

from scout.engine import Scout
from scout.model import Candidate, DiscoveryError
from scout.storage import Library, ffmpeg, now, save


# A single square travels across the same frame in three different takes.
TAKES = {
    "Amber crossing": ("0xffb454", "16+68*t", "74"),
    "Mint crossing": ("0x79e0b8", "16+68*t", "110"),
    "Amber return": ("0xffb454", "288-68*t", "74"),
}


class _LocalLibrary(Library):
    def _download(self, candidate, destination):
        # Use Scout's normal preview verification and receipt writer, with no HTTP.
        color, x, y = TAKES[candidate.title]
        graph = (f"color=c=0x162234:s=336x180:r=24:d=4[back];"
                 f"color=c={color}:s=32x32:r=24:d=4[box];"
                 f"[back][box]overlay=x={x}:y={y}")
        subprocess.run([ffmpeg(), "-nostdin", "-loglevel", "error", "-n", "-f", "lavfi",
                        "-i", graph, "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-f", "mp4", str(destination)], check=True, timeout=20)
        return destination.stat().st_size


class _DemoScout(Scout):
    def discover(self, search):
        candidates = []
        for title in TAKES:
            if not title.endswith(search["query"]):
                continue
            slug = title.lower().replace(" ", "-")
            clip = Candidate(
                provider="commons", title=title, rights="open", silent=True, duration=4,
                page_url=f"https://example.invalid/scout-demo/{slug}",
                media_url=f"https://upload.wikimedia.org/scout-demo/{slug}.mp4",
                credit="Scout demo", license="Synthetic fixture",
                note="Generated locally with FFmpeg. The catalog URLs are placeholders.",
            )
            self.library.acquire(clip)
            candidates.append(clip)
        return candidates, now()


def build(directory: Path) -> Path:
    """Write synthetic clips, receipts and a ranked report to a new directory."""
    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    scout = _DemoScout(directory, offline=True)
    scout.library = _LocalLibrary(directory, 1_000_000)
    work = "Synthetic footage · Scout demo"
    report = scout.run({"topics": [
        {"id": "movement", "title": "How a cut reverses screen direction", "work": work,
         "needs": [
             {"kind": "scene", "label": "A square travels right", "start": 0.25, "end": 3.75,
              "searches": [{"provider": "commons", "query": "crossing", "title_contains": "crossing"}]},
             {"kind": "scene", "label": "The square travels left",
              "searches": [{"provider": "commons", "query": "return", "title_contains": "return"}]},
         ]},
        {"id": "blocked", "title": "What happens outside the frame?", "work": work,
         "needs": [{"kind": "scene", "label": "The turn beyond the edge",
                    "links": [{"type": "reference", "title": "Missing take",
                               "url": "https://example.invalid/scout-demo/turn",
                               "note": "Demo reference only. No clip available."}]}]},
    ]})
    path = directory / "report.json"
    save(path, report)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, metavar="NEW_DIRECTORY")
    args = parser.parse_args()
    try:
        print(build(args.directory))
    except (OSError, DiscoveryError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
