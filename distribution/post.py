"""The writing half. A fresh agent writes the post, code checks it, and only the creator can approve it."""
from datetime import datetime, timedelta, timezone
import getpass
import hashlib
import json
from pathlib import Path
import re
from uuid import uuid4

from scout.storage import digest
from studio import agent, qa
from . import deliver, review

INSTRUCTIONS = Path(__file__).with_name("publisher.md")
CATEGORIES = {"1": "Film & Animation", "23": "Comedy", "24": "Entertainment", "27": "Education"}
# TikTok requires a label on realistic AI audio, and Heart is a realistic AI voice. YouTube asks about realistic scenes and
# people, which these cuts don't invent. The creator can change either in post.json before approving.
AI_LABEL = dict(youtube=False, tiktok=True)
# YouTube shows each viewer the title and caption in their own language, and searches them too. TikTok and Buffer have no such field.
LANGUAGES = dict(hi="Hindi", es="Spanish", pt="Portuguese", id="Indonesian")
CONTRACT = f"""Return only one JSON object, without markdown fences. Give one key for each cut in the brief.
"youtube": {{"title", "caption", "hashtags", "category", "translations"}}. category is "1" Film & Animation, "23" Comedy,
"24" Entertainment or "27" Education. translations has one key each for {", ".join(f'"{k}" {v}' for k, v in LANGUAGES.items())}, and each holds {{"title", "caption"}}.
"tiktok": {{"caption", "hashtags", "cover_ms"}}. cover_ms is a whole number inside the cut.
hashtags is a list of words without the # sign or spaces. Leave hashtags out of the caption. No other keys."""
KEYS = dict(youtube={"title", "caption", "hashtags", "category"}, tiktok={"caption", "hashtags", "cover_ms"})
CONFIRMS = ("You've watched this whole cut, and its script, footage and music are fine to post publicly.",
            "The account, words, label and timing above are exactly what you want.")
JUDGED = ("picture", "story")  # A reviewer's opinion, which the creator can overrule. A fault this Mac measured can't be.


def prepare(path, home=deliver.HOME, instructions=INSTRUCTIONS, again=None):
    """Write the brief. The agent gets the words, shot notes and times. The video stays here.
    With again, it also gets its last post and what the post check wants fixed."""
    cuts, task = {}, {}
    for video in qa.find(path):
        platform = next((p for p in KEYS if p in video.stem), None)
        sha = digest(video)
        render = qa._record(video, sha)
        if not platform or not render or video.is_symlink():
            raise ValueError(f"{video.name} has no matching scene list beside it. Use the folder the cut was rendered to.")
        cuts[platform] = dict({k: render[k] for k in ("episode_id", "revision", "render_id", "render_sha256", "duration_ms")},
                              story=render["title"], private_ref=str(video.resolve()),
                              lines=[words for s in render["scenes"] if (words := s["line"] or s.get("says"))])
        task[platform] = dict(title=render["title"].split(" · ")[0], duration_ms=render["duration_ms"],
                              scenes=[{k: s[k] for k in ("start_ms", "end_ms", "line", "says", "label", "shot") if s.get(k) not in (None, "")}
                                      for s in render["scenes"]])
    folder = home / "runs" / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8])
    folder.mkdir(mode=0o700, parents=True)
    prompt = (instructions.read_text(encoding="utf-8").strip() + "\n\n## Output\n" + CONTRACT + "\n\n## Cuts\n"
              + json.dumps(task, ensure_ascii=False))
    if again:
        last = {p: {k: v for k, v in made.items() if k != "ai_label"} for p, made in posts(again)[0].items()}
        prompt += ("\n\n## Your last post\n" + json.dumps(last, ensure_ascii=False) + "\n\n## Fix these\n"
                   + json.dumps(review.findings(again), ensure_ascii=False) + "\nChange only what these need and return the whole post again.")
    (folder / "prompt.md").write_text(prompt, encoding="utf-8")
    deliver.save(folder / "run.json", dict(cuts=cuts, prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest()))
    return folder


def units(text):
    return len(text.encode("utf-16-le")) // 2


def worded(name, texts, said, tags=(), translated=False):
    """Nothing empty, nothing that belongs somewhere else, and no number the video never says."""
    if not all(isinstance(t, str) and t.strip() == t and t for t in texts):
        raise ValueError(f"The {name} post has an empty part.")
    text = " ".join(texts)
    if re.search(r"https?:|www\.|@\w|#|[<>]", text):
        raise ValueError(f"Leave links, @ names, hashtags and angle brackets out of the {name} text.")
    for number in re.findall(r"\d[\d,.]*\d|\d", " ".join([text, *tags])):
        if not number.isascii():
            raise ValueError(f"Write {number} with the digits 0 to 9 in the {name} post.")
        plain = re.sub(r"(?<=\d)\.(?=\d{3}(?!\d))", ",", number) if translated else number  # 20.000 is 20,000 in Spanish.
        if not set(qa.words(plain)) <= said:
            raise ValueError(f"The {name} post says {number}, but the video never does.")


def checked(posts, cuts):
    """Hold the platform limits and catch anything the video doesn't back up."""
    if not isinstance(posts, dict) or posts.keys() != cuts.keys():
        raise ValueError(f"Write one post for each cut: {', '.join(cuts)}.")
    for platform, post in posts.items():
        name = deliver.NAMES[platform]
        if not isinstance(post, dict) or post.keys() - {"ai_label", *(["translations"] if platform == "youtube" else [])} != KEYS[platform]:
            raise ValueError(f"The {name} post needs exactly {', '.join(sorted(KEYS[platform]))}.")
        texts, tags = [post["caption"], *([post["title"]] if platform == "youtube" else [])], post["hashtags"]
        if not isinstance(tags, list) or not 3 <= len(tags) <= 5 or len({str(t).lower() for t in tags}) != len(tags) \
                or not all(isinstance(t, str) and re.fullmatch(r"(?!\d+$)\w{2,30}", t) for t in tags):
            raise ValueError(f"Give {name} three to five different hashtags, each one word without the # sign.")
        said = set(qa.words(" ".join([cuts[platform]["story"], *cuts[platform]["lines"]])))
        worded(name, texts, said, tags)
        if units(post["caption"]) > 400:
            raise ValueError(f"Keep the {name} caption under 400 characters.")
        if platform == "youtube" and (units(post["title"]) > 100 or "\n" in post["title"] or post["category"] not in CATEGORIES):
            raise ValueError("YouTube needs a one-line title of up to 100 characters and a listed category.")
        if not isinstance(post.get("translations", {}), dict):
            raise ValueError("translations needs a title and a caption for each language.")
        for code, words in post.get("translations", {}).items():
            if code not in LANGUAGES or not isinstance(words, dict) or words.keys() != {"title", "caption"}:
                raise ValueError(f"Each translation needs a title and a caption, in one of {', '.join(LANGUAGES.values())}.")
            worded(LANGUAGES[code], words.values(), said, translated=True)
            if units(words["title"]) > 100 or "\n" in words["title"] or units(words["caption"]) > 400:
                raise ValueError(f"Keep the {LANGUAGES[code]} title to one line of up to 100 characters and its caption under 400.")
        if platform == "tiktok" and (type(post["cover_ms"]) is not int or not 0 <= post["cover_ms"] < cuts[platform]["duration_ms"]):
            raise ValueError("Choose a TikTok cover inside the cut.")
        if type(post.setdefault("ai_label", AI_LABEL[platform])) is not bool:
            raise ValueError("ai_label is true or false.")
    return posts


def finish(folder):
    run = deliver.read(folder / "run.json")
    if not (folder / "answer.md").is_file():
        raise ValueError(f"Save the agent's reply as {folder/'answer.md'} first.")
    made = checked(json.loads(agent.plain((folder / "answer.md").read_text(encoding="utf-8"))), run["cuts"])
    if "youtube" in made and made["youtube"].get("translations", {}).keys() != LANGUAGES.keys():  # Older posts have none.
        raise ValueError(f"Translate the YouTube title and caption into {', '.join(LANGUAGES.values())}.")
    deliver.save(folder / "post.json", made)
    return folder


def write(path, home=deliver.HOME, again=None):
    folder = prepare(path, home, again=again)
    (folder / "answer.md").write_text(agent.ask((folder / "prompt.md").read_text(encoding="utf-8"), folder) + "\n", encoding="utf-8")
    return finish(folder)


def posts(folder):
    """The saved post as it stands, including any edits the creator made to post.json."""
    run = deliver.read(folder / "run.json")
    if not (folder / "post.json").is_file():
        raise ValueError(f"No post yet. Run ./publisher write --finish {folder} first.")
    return checked(deliver.read(folder / "post.json"), run["cuts"]), run["cuts"]


def accounts(home=deliver.HOME):
    path = home / "accounts.json"
    return deliver.read(path) if path.is_file() else {}


def manifest(platform, post, cut, release, account):
    """Everything the approval covers, in one record. The upload is built from this and nothing else."""
    body = {k: post[k] for k in ("title", "category", "cover_ms", "ai_label") if k in post}
    tags = "\n\n" + " ".join(f"#{t}" for t in post["hashtags"])
    body.update(text=post["caption"] + tags, hashtags=post["hashtags"])
    if post.get("translations"):  # Hashtags stay the same in every language, so each one leads to the same place.
        body["translations"] = {code: dict(title=t["title"], text=t["caption"] + tags) for code, t in post["translations"].items()}
    return dict({k: cut[k] for k in ("story", "episode_id", "revision", "render_id", "render_sha256", "private_ref", "duration_ms")},
                schema_version=2, destination=platform, account=account, post=body, release=release)


def moment(text, now=None):
    """The creator types local time. The record keeps UTC."""
    try:
        when = datetime.strptime(text, "%Y-%m-%d %H:%M").astimezone(timezone.utc)
    except ValueError:
        raise ValueError('Write the time like "2027-01-15 18:00", in your own time zone.') from None
    if when < (now or datetime.now(timezone.utc)) + timedelta(minutes=30):
        raise ValueError("Choose a time at least 30 minutes away.")
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def reviewed(sha, runs=qa.RUNS):
    """The newest QA verdict on this exact file, and the fixes the creator could accept if it isn't a pass."""
    found = [r for r in map(deliver.read, runs.glob("*/report.json")) if r["render_sha256"] == sha]
    if not found:
        return None, None
    report = max(found, key=lambda r: r["reviewed_at"])
    checks, fixes = report.get("checks", {}), [f for f in report.get("findings", []) if f["severity"] == "fix"]
    judged = (checks.keys() == set(qa.CHECKS) and all(v == "pass" or (v == "fix" and k in JUDGED) for k, v in checks.items())
              and all(f["check"] in JUDGED for f in fixes))
    if report["status"] != "revise" or not fixes or not judged:
        return report["status"], None
    return "revise", dict(qa_run_id=report["run_id"], fixes=[{k: f[k] for k in ("check", "start_ms", "end_ms", "problem", "fix")} for f in fixes])


def accepting(fix):
    t = fix["start_ms"]/1000
    return f"QA asked for a {fix['check']} fix at {int(t//60)}:{t%60:04.1f}, and you're posting the cut without it. {fix['problem']}"


def draft(folder, platforms, release, home=deliver.HOME):
    written, cuts = posts(folder)
    known = accounts(home)
    for p in platforms or cuts:
        if p not in cuts:
            raise ValueError(f"This run has no {deliver.NAMES[p]} cut.")
        yield p, manifest(p, written[p], cuts[p], release or dict(mode="now"), known.get(p))


def standing(home=deliver.HOME):
    """The creator's permission to post without being asked each time, if it is on. Deleting the file turns it off."""
    path = home / "standing.json"
    if not path.is_file():
        return None
    given = deliver.read(path)
    if (not isinstance(given, dict) or given.keys() != {"given_at", "words", "daily_limit"} or type(given["daily_limit"]) is not int
            or given["daily_limit"] < 1 or not all(isinstance(given[k], str) and given[k].strip() for k in ("given_at", "words"))):
        raise ValueError(f"{path} needs given_at, the creator's words and a daily_limit.")
    return given


def used_today(platform, home=deliver.HOME):
    """Stories approved under the standing permission since midnight here. A second try at one story counts once."""
    today, found = datetime.now().astimezone().date(), set()
    for data in map(deliver.read, (home / "runs").glob(f"*/{platform}.approved.json")):
        at = datetime.strptime(data["approval"]["approved_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        if data["approval"].get("standing") and at.astimezone().date() == today:
            found.add(deliver.story(data["manifest"]["story"]))
    return found


def approve(folder, platforms, release, ask, home=deliver.HOME, runs=qa.RUNS, permission=None):
    """Record the creator's yes for one exact file, post, account and time.
    With the standing permission nobody is asked, so only a full QA pass and a passing post check will do, and the record says so."""
    out, written = [], posts(folder)[0]
    for platform, record in list(draft(folder, platforms, release, home)):
        name = deliver.NAMES[platform]
        if not record["account"]:
            raise ValueError(f"Connect {name} first, with ./publisher connect {platform}.")
        verdict, accepted = reviewed(record["render_sha256"], runs)
        if permission:
            if verdict != "pass":
                raise ValueError(f"The {name} cut needs a full QA pass to go out on the standing permission. Its last result is {verdict or 'missing'}. "
                                 "The creator can still approve it in a terminal.")
            unready = review.problem(folder, platform, written[platform])
            if unready:
                raise ValueError(unready)
            done = used_today(platform, home)
            if deliver.story(record["story"]) not in done and len(done) >= permission["daily_limit"]:
                raise ValueError(f"{name} already has {len(done)} posts on today's standing permission, which is the limit.")
        elif verdict != "pass" and not accepted:
            raise ValueError(f"The {name} cut hasn't passed QA. Its last result is {verdict or 'missing'}. Run ./qa with --frames and finish that first.")
        if digest(Path(record["private_ref"])) != record["render_sha256"]:
            raise ValueError(f"The {name} cut changed after the post was written. Write the post again.")
        questions = [] if permission else [CONFIRMS[0], *(accepting(f) for f in (accepted or {}).get("fixes", [])), CONFIRMS[1]]
        if not all(ask(platform, record, text) for text in questions):
            continue
        approval = dict(approval_id=uuid4().hex, stage="final", episode_id=record["episode_id"], revision=record["revision"],
                        subject_sha256=deliver.sealed(record), reviewer_id="standing permission" if permission else getpass.getuser(),
                        approved_at=deliver.now(), revoked_at=None, confirmed=questions, accepted=accepted, standing=permission)
        deliver.save(folder / f"{platform}.approved.json", dict(approval=approval, manifest=record))
        out.append(platform)
    return out


def holds(folder, platform, home=deliver.HOME, runs=qa.RUNS):
    """Everything standing between this post and the platform."""
    record, approval = approved(folder, platform)
    out = deliver.check(record, approval)
    if approval:
        (_, latest), = draft(folder, [platform], record["release"], home)
        if latest != record:
            out.append("The post or the connected account changed after you approved it. Approve it again.")
        verdict, open_now = reviewed(record["render_sha256"], runs)
        if verdict != "pass" and (not open_now or open_now != approval.get("accepted")):
            out.append("A newer QA review of this cut didn't pass.")
        if approval.get("standing") and not standing(home):
            out.append("The standing permission is off, so the creator needs to approve this in a terminal.")
        elif (approval.get("standing") or {}).get("slot"):
            from . import batch
            try:
                if not batch.active(home, approval["standing"]):
                    out.append("This scheduled approval expired.")
            except (ValueError, KeyError, OSError, TypeError):
                out.append("Scheduled publishing is off or changed.")
    return out


def approved(folder, platform):
    path = folder / f"{platform}.approved.json"
    if not path.is_file():
        return None, None
    data = deliver.read(path)
    return data["manifest"], data["approval"]
