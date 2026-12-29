"""The post's own check. A fresh agent reads the words, hashtags and translations. It never edits the post."""
import hashlib
import json
from pathlib import Path

from studio import agent
from . import deliver

INSTRUCTIONS = Path(__file__).with_name("reviewer.md")
CHECKS = ("hashtags", "words", "translations")
CONTRACT = """Return only one JSON object, without markdown fences: {"checks", "findings"}.
checks has one key for each platform in the posts, and each holds "hashtags" and "words", plus "translations" where the post has them. Every value is "pass" or "fix".
findings is a list of {"platform", "check", "problem", "fix"}, with at least one for every "fix" and none for a "pass"."""


def expected(post):
    return {c for c in CHECKS if c != "translations" or post.get("translations")}


def prepare(folder, posts, cuts, instructions=INSTRUCTIONS):
    """Write the brief beside the post. The verdict only counts for the exact words in it."""
    where = folder / "review"
    where.mkdir(mode=0o700, exist_ok=True)
    (where / "answer.md").unlink(missing_ok=True)
    task = {p: dict(post={k: v for k, v in post.items() if k not in ("ai_label", "cover_ms")}, title=cuts[p]["story"].split(" · ")[0],
                    lines=cuts[p]["lines"]) for p, post in posts.items()}
    prompt = (instructions.read_text(encoding="utf-8").strip() + "\n\n## Output\n" + CONTRACT + "\n\n## Posts and what each video says\n"
              + json.dumps(task, ensure_ascii=False))
    (where / "prompt.md").write_text(prompt, encoding="utf-8")
    deliver.save(where / "report.json", dict(posts={p: deliver.sealed(post) for p, post in posts.items()}, checks={}, findings=[],
                                             prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(), reviewed_at=None))
    return where


def finish(folder, posts):
    where = folder / "review"
    if not (where / "answer.md").is_file():
        raise ValueError(f"Save the checker's reply as {where/'answer.md'} first.")
    report = deliver.read(where / "report.json")
    if report["posts"] != {p: deliver.sealed(post) for p, post in posts.items()}:
        raise ValueError(f"The post changed after this check started. Run ./publisher review {folder} again.")
    reply = json.loads(agent.plain((where / "answer.md").read_text(encoding="utf-8")))
    checks, found = (reply.get("checks"), reply.get("findings")) if isinstance(reply, dict) else (None, None)
    if (not isinstance(checks, dict) or checks.keys() != posts.keys()
            or not all(isinstance(c, dict) and c.keys() == expected(posts[p]) and set(c.values()) <= {"pass", "fix"} for p, c in checks.items())):
        raise ValueError("The checker needs to mark every part of every post as pass or fix.")
    if not isinstance(found, list) or not all(
            isinstance(f, dict) and f.keys() == {"platform", "check", "problem", "fix"} and all(isinstance(v, str) and v.strip() for v in f.values())
            for f in found):
        raise ValueError("Each finding needs a platform, a check, the problem and the fix.")
    if {(f["platform"], f["check"]) for f in found} != {(p, c) for p, marks in checks.items() for c, mark in marks.items() if mark == "fix"}:
        raise ValueError("The checker's findings don't match its marks.")
    deliver.save(where / "report.json", dict(report, checks=checks, findings=found, reviewed_at=deliver.now()))
    return found


def run(folder, posts, cuts):
    where = prepare(folder, posts, cuts)
    (where / "answer.md").write_text(agent.ask((where / "prompt.md").read_text(encoding="utf-8"), where) + "\n", encoding="utf-8")
    return finish(folder, posts)


def findings(folder):
    path = folder / "review" / "report.json"
    return deliver.read(path)["findings"] if path.is_file() else []


def problem(folder, platform, post):
    """Why this post can't go out without the creator reading it, or None after a pass on these exact words."""
    path, name = folder / "review" / "report.json", deliver.NAMES[platform]
    report = deliver.read(path) if path.is_file() else {}
    if not report.get("checks", {}).get(platform) or report["posts"].get(platform) != deliver.sealed(post):
        return f"The words and hashtags of the {name} post haven't been checked. Run ./publisher review {folder}"
    fixes = [f"{f['problem']} {f['fix']}" for f in report["findings"] if f["platform"] == platform]
    return f"The post check wants a fix on {name}. {' '.join(fixes)}" if fixes else None
