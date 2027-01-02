"""Run Scout's creative editor in a fresh session, through Codex or any agent handed the brief."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
from datetime import datetime, timezone
from itertools import takewhile
from uuid import uuid4

from scout.storage import digest
from . import agent, draft, excerpts, music, series, story, vertical
from .picker import ADULT

INSTRUCTIONS = Path(__file__).with_suffix(".md")
RUNS = INSTRUCTIONS.parents[1] / ".studio" / "crafter-runs"
PITCH = """Return a short Markdown treatment ready for an editor. Choose one idea.
Include a title, opening line, and ordered beats with exact voice lines, shots and audio decisions.
For film or TV, indicate what TikTok adds. An animated story is one cut for both platforms. End with missing evidence or materials. Do not pretend a cut exists."""
TV = """Return only one JSON object with title, tone (playful, genz or storyteller), and scenes.
Each scene selects one shot by its exact id. Use {"id":"...", "line":"..."} for voice,
or {"id":"...", "original":true} for original sound, only where the list gives original_ms. Any other shot needs a line.
Use each id at most once.
An entry with "says" is an exchange. It is always original, plays whole for its original_ms, and brings its own
subtitles and framing, so give it no line, pan or marks. It can have a label. Its subtitles are already placed
clear of faces, so give it a position only to overrule that.
Set "extra":true on the scenes added only for TikTok. All others play on both platforms.
A shot with a supplied pan is cropped to fill the phone, or to a square over half the screen's height if it says "square":true.
Without one it plays full frame, which is only a strip across the phone, and a thin one for a film. Leave pan out to use
what is supplied. Set it to null for full frame, or to 0..1 to place the crop yourself, with "square":true for a square.
Optional position for the subtitles is top, or bottom if you leave it out. Optional label is up to 24 characters
at the top of the picture, such as "2004 film", with the subtitles at the bottom. Only with known coordinates, add
marks like [{"kind":"ring","start_ms":200,"end_ms":900,"x":500,"y":400,"to_x":500,"to_y":400}]
in local scene time with integer positions 0..1000. Use ring or arrow. No other keys.
Work out the length before you answer. Heart takes about 0.36 s a word, pauses included, and never under a second.
Original sound takes its original_ms. Aim for 50 s of shared scenes, never outside 45–56 s, and for 72 s with every scene,
never outside 67–85 s. That is 130–140 shared words plus 60–65 extra when everything is narrated, and 28 words fewer for
every 10 s of original sound.
A line can't outlast its shot. line_fits is how many characters a shot has time for, spaces included, so stay inside it.
Use at most 24 scenes in all, with at least one extra.
No markdown fences. Never specify an episode path or invent timecodes."""
OPENING_MS = 5000  # The show has a film or TV cut to itself for this long, because viewers leave when an AI voice speaks first.
WORDS = (30, 45)  # The most Heart may say in the shared cut and in the whole one. About 11 and 17 seconds.
SHOW_MS = 50000  # With so few words, the longer cut needs this much original sound to reach its length.
OPENS = f"""Open both cuts on original sound, never on Heart. Play at least {OPENING_MS//1000} s of it before Heart's first line, so start with an exchange.
Heart still needs at least one line in the shared scenes."""
SOUND = dict(
    narration="After that opening, Heart carries this one. Let the show speak again once or twice, where its own words land harder than yours.",
    dialogue=f"""The original dialogue carries this one. Play about 40 s of it in the shared cut and 57 s in all. Heart gets about 25
words in the shared cut and never more than {WORDS[0]}, and never more than {WORDS[1]} in all. Heart comes in between exchanges, for a fact a
stranger needs or an angle the scene can't give, and may land the ending.
Never have Heart introduce a scene, repeat it or explain what it just said.""")
OUTPUT, ASSIGNMENT = "\n\n## Output\n", "\n\n## Assignment\n"
MOST = 24  # Decisions in one plan. An exchange is one of them, however many shots it has.
LABEL_MS = 1500  # Long enough to read a label.
SHORTEST = 8  # Characters. Even a one-word line needs about this much time.
ANIMATION = """Return only a script JSON object per the provided story format.
Choose a tone from """ + ", ".join(story.TONES) + """. Write one "line" per scene, never separate youtube and tiktok lines,
because one cut goes to both platforms. Use about 195 words.
Do not write files or run any commands. Return the JSON without markdown fences."""


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def shot_choices(data):
    """Expose editorial descriptions only. Paths and coordinates on the episode clock stay local."""
    shots = data["shots"]
    if not isinstance(shots, list) or len(shots) < 2:
        raise ValueError("Supply at least two shots for shared and extra scenes.")
    choices = {}
    for shot in shots:
        key = shot["id"]
        if not isinstance(key, str) or not key.strip() or key in choices:
            raise ValueError("Give each shot a unique nonempty id.")
        if not isinstance(shot["description"], str) or not shot["description"].strip():
            raise ValueError("Describe the visible action in each shot.")
        if not series.number(shot["available_ms"], 125, 600000):
            raise ValueError("Check the available shot duration.")
        longest = excerpts.SOUND_MS if "parts" in shot else series.BEAT_MS
        if "original_ms" in shot and (type(shot["original_ms"]) is not int
                                      or not 125 <= shot["original_ms"] <= min(longest, shot["available_ms"])):
            raise ValueError("Provide an original sound interval within the available shot.")
        if "parts" in shot and (not isinstance(shot["parts"], list) or not shot["parts"] or "original_ms" not in shot
                                or not isinstance(shot.get("says"), str) or not shot["says"].strip()):
            raise ValueError("Give each exchange its words, its length and its parts.")
        choices[key] = shot
    return choices


def combined(lists):
    """One set of choices from several shot lists, so a comparison can use two films or episodes."""
    if len(lists) == 1:
        return lists[0]
    works = list(dict.fromkeys(data["work"] for data in lists))
    return dict(work=" · ".join(works), shots=[dict(shot, id=f"{n}-{shot['id']}", source=data.get("source") or data["work"])
                                               for n, data in enumerate(lists, 1) for shot in data["shots"]])


def room(shot):
    """About how many characters Heart can say before the shot ends. Nine lines in ten of 527 spoken here would have fitted."""
    return max(0, int((shot["available_ms"]/1000 - .7) / .065))


def shown(shot, choices):
    """What Crafter may know about one entry, including what else shows the same moment."""
    entry = {k: shot[k] for k in ("id", "source", "description", "says", "available_ms", "original_ms", "pan", "square") if k in shot}
    if "parts" not in shot:
        entry["line_fits"] = room(shot)
    if "parts" in shot:
        square = sum(bool(p.get("square")) for p in shot["parts"])
        entry["fills_phone"] = f"{sum('pan' in p for p in shot['parts'])-square} of {len(shot['parts'])} shots" + f", and {square} as a square"*(square > 0)
        same = [s["id"] for s in choices.values() if s is not shot and s["episode"] == shot["episode"]
                and min(s["start"]+s["available_ms"]/1000, shot["start"]+shot["available_ms"]/1000) - max(s["start"], shot["start"]) > .3]
        if same:
            entry["shows_the_same_moment_as"] = same
    return entry


def expanded(pick, decision):
    """An exchange becomes one scene for each camera shot, over a single unbroken take of its sound."""
    if decision.get("original") is not True or decision.keys() & {"line", "pan", "square", "marks"}:
        raise ValueError(f"{pick['id']} is an exchange. It only plays with its own sound and framing.")
    asked, rows, seen = {k: decision[k] for k in ("position", "label") if k in decision}, [], 0
    for n, part in enumerate(pick["parts"]):
        # A label and raised subtitles both need the top. So the label goes first, and once it has been read, a clear mouth matters more.
        raised = "position" in part and "position" not in asked and ("label" not in asked or seen >= LABEL_MS)
        seen += 0 if raised else part["original_ms"]
        rows.append(dict(episode=pick["episode"], start=part["start"], shot=part["description"], pan=part.get("pan"), square=part.get("square", False), extra=decision.get("extra", False),
                         original_ms=part["original_ms"], gain_db=pick.get("gain_db", 0), speech=True, joined=n > 0,
                         captions=part["captions"], says=part["words"], **(dict(position=part["position"]) if raised else asked)))
    return rows


def limits(plan, choices):
    """How long each scene's footage lasts, in the order the scenes were expanded."""
    return [ms for decision in plan["scenes"] for pick in [choices[decision["id"]]]
            for ms in ([p["original_ms"] for p in pick["parts"]] if "parts" in pick else [pick["available_ms"]])]


def rules(sound):
    """What a new film or TV cut has to keep to. They stay with the run, so a later change never breaks its corrections."""
    return dict(opening_ms=OPENING_MS, **(dict(words=list(WORDS)) if sound == "dialogue" else {}))


def supplied(choices, kept):
    """Say so before an agent is asked, if the list can't give the show enough to do."""
    heard, needed = sum(s.get("original_ms", 0) for s in choices.values()), SHOW_MS if "words" in kept else kept["opening_ms"]
    if heard < needed:
        raise ValueError(f"The shot list has {heard/1000:.0f} s of original sound, and this cut needs {needed/1000:.0f} s. "
                         "Run ./spotter on a scene with more talk, or choose another idea.")


def follow(rows, kept):
    """The show speaks first in both cuts, and Heart stays brief."""
    shared, wrong = [r for r in rows if not r.get("extra")], []
    for n, (name, shown) in enumerate((("YouTube", shared), ("TikTok", rows))):
        alone = sum(r["original_ms"] for r in takewhile(lambda r: "original_ms" in r, shown))
        said = sum(len(r["line"].split()) for r in shown if "line" in r)
        if alone < kept["opening_ms"]:
            wrong.append(f"The {name} cut plays {alone/1000:.1f} s of the show before Heart speaks. Open on at least {kept['opening_ms']/1000:g} s of original sound.")
        if "words" in kept and said > kept["words"][n]:
            wrong.append(f"Heart says {said} words in the {name} cut. Use {kept['words'][n]} at most and give the time to the show.")
    if wrong:
        raise ValueError(" ".join(wrong))


def tv_script(plan, work, choices, kept=None):
    if not isinstance(plan, dict) or set(plan) - {"music"} != {"title", "tone", "scenes"} or not isinstance(plan["scenes"], list):
        raise ValueError("Expected a title, tone, list of scene decisions and an optional music.")
    if len(plan["scenes"]) > MOST:
        raise ValueError(f"Use at most {MOST} scenes.")
    rows = []
    for decision in plan["scenes"]:
        if (not isinstance(decision, dict) or any(type(decision.get(k, False)) is not bool for k in ("original", "square"))
                or decision.keys() - {"id", "line", "original", "extra", "pan", "square", "position", "marks", "label"}):
            raise ValueError("Unknown shot decision.")
        if not isinstance(decision.get("id"), str) or decision["id"] not in choices:
            raise ValueError("Choose a shot ID from the supplied list.")
        pick = choices[decision["id"]]
        if "parts" in pick:
            rows += expanded(pick, decision)
            continue
        pan = decision.get("pan", pick.get("pan"))
        row = dict(episode=pick["episode"], start=pick["start"], shot=pick["description"], pan=pan, extra=decision.get("extra", False),
                   square=decision.get("square", pan is not None and pick.get("square", False)))
        row.update({k: decision[k] for k in ("position", "marks", "label") if k in decision})
        if decision.get("original") is True:
            if "line" in decision or "original_ms" not in pick or pick["original_ms"] > pick["available_ms"]:
                raise ValueError("Original audio must use an available sound without a voice line.")
            row.update(original_ms=pick["original_ms"], gain_db=pick.get("gain_db", 0))
        else:
            row["line"] = decision.get("line")
        bound = row.get("original_ms", pick["available_ms"])
        vertical.validate(dict(vertical.DEFAULT, position=row.get("position", "bottom"), label=row.get("label"),
                               marks=row.get("marks", [])), bound, bound)
        rows.append(row)
    if len({s["id"] for s in plan["scenes"]}) != len(plan["scenes"]):
        raise ValueError("A shot was repeated.")
    script = dict(title=plan["title"], work=work, tone=plan["tone"], scenes=rows)
    if plan.get("music") is not None:
        script["music"] = plan["music"]
    series.validate(script)
    if kept:
        follow(rows, kept)
    return script


def save(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def prepare(args, root=RUNS):
    mode = "tv" if args.shots else "animation" if args.sources else "pitch"
    lists = args.shots if isinstance(args.shots, (list, tuple)) else [args.shots]
    material = combined([read_json(path) for path in lists]) if mode == "tv" else read_json(args.sources) if mode == "animation" else None
    # What kind of video this is stays with the run, so results can be compared by kind later.
    chosen = {k: v for k, v in dict(kind=getattr(args, "kind", None), sound=getattr(args, "sound", None)).items() if v}
    return brief(mode, args.topic, args.instructions.read_text(encoding="utf-8"), material, root, **chosen)


def brief(mode, topic, instructions, material, root, history="", contract=None, **origin):
    """Write one self-contained brief. Episode paths and clock times stay out of it. A revision passes on the contract it started with."""
    instructions = instructions.strip()
    if not instructions or not (topic or "").strip() or ADULT.search(topic):
        raise ValueError("Provide instructions and a non-adult topic.")
    kind = origin.get("kind")
    if kind is not None and (not isinstance(kind, str) or not 0 < len(kind.strip()) <= 60 or ADULT.search(kind)):
        raise ValueError("Describe the kind of video in up to 60 characters.")
    if origin.get("sound") not in (None, *SOUND) or (origin.get("sound") and mode != "tv"):
        raise ValueError("Choose dialogue or narration, for a film or TV cut.")
    task = dict(topic=topic, **({"kind_of_video": kind} if kind else {}))
    if mode == "tv":
        choices = shot_choices(material)
        talks = any("parts" in s for s in choices.values())
        if origin.get("sound") == "dialogue" and not talks:
            raise ValueError("The shot list has no exchange to play. Run ./spotter with --sound dialogue first.")
        if contract is None:
            origin.update(**dict(sound="dialogue") if talks and not origin.get("sound") else {})
            origin["rules"] = rules(origin.get("sound"))
        if origin.get("rules"):
            supplied(choices, origin["rules"])
        usable = [s for s in choices.values() if "original_ms" in s or room(s) >= SHORTEST]  # No line fits the rest.
        task.update({k: material[k] for k in ("work", "source") if material.get(k)}, shots=[shown(s, choices) for s in usable])
    if mode == "animation":
        guide = draft.brief(material)
        task["story_format_and_evidence"] = guide[guide.index("## The facts"):]
    if contract is None:
        contract = "\n".join([dict(tv=TV, animation=ANIMATION, pitch=PITCH)[mode], *([OPENS] if mode == "tv" else []),
                              *([SOUND[origin["sound"]]] if origin.get("sound") else []), *([music.menu(music.latest())] if mode != "pitch" else [])])
    prompt = instructions + OUTPUT + contract + ASSIGNMENT + json.dumps(task, ensure_ascii=False) + history
    folder = root / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8])
    folder.mkdir(mode=0o700, parents=True)
    (folder/"instructions.md").write_text(instructions, encoding="utf-8")
    (folder/"prompt.md").write_text(prompt, encoding="utf-8")
    save(folder/"input.json", task)
    if material:
        save(folder/"material.json", material)
    save(folder/"run.json", dict(mode=mode, prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),
                                 status="waiting", **origin))
    return folder


def revise(folder, reviews, root=RUNS, shots=None):
    """Start a new run from an earlier cut and what the QA reviewer found in it. The earlier run stays as it was.
    A review can trace a fault to the shot list, so a corrected one may replace it."""
    meta, notes = read_json(folder/"run.json"), []
    if shots and meta["mode"] != "tv":
        raise ValueError("Only a TV run has a shot list to correct.")
    if meta["status"] != "rendered":
        raise ValueError("Only a run with finished cuts can be revised.")
    for review in reviews:
        report, scenes = read_json(review/"report.json"), read_json(review/"run.json")["scenes"]
        cut = folder/"cuts"/f"{report['platform']}.mp4"
        if not cut.is_file() or digest(cut) != report["render_sha256"]:
            raise ValueError(f"{review.name} reviewed a different file.")
        for f in report["findings"]:
            scene = next((s for s in scenes if s["scene_id"] == f["scene_id"]), {})
            notes.append(dict(cut=report["platform"], severity=f["severity"], check=f["check"], at_seconds=round(f["start_ms"]/1000, 1),
                              scene=scene.get("line") or scene.get("shot", ""), problem=f["problem"], fix=f["fix"]))
    if not any(n["severity"] == "fix" for n in notes):
        raise ValueError("The reviewer asked for no fixes.")
    history = ("\n\n## Your previous answer\n" + agent.plain((folder/"answer.md").read_text(encoding="utf-8")).strip()
               + "\n\n## What the reviewer found\nSolve every item marked fix, in your own way. Weigh the notes yourself. "
               "Leave alone what already works. Return the whole answer again, not just the changes.\n"
               + json.dumps(notes, ensure_ascii=False))
    material = read_json(folder/"material.json")
    corrected = combined([read_json(path) for path in (shots if isinstance(shots, (list, tuple)) else [shots])]) if shots else material
    if corrected != material:
        material = corrected
        history += ("\n\nThe shot list in this assignment was corrected after your previous answer. Some ids, lengths, crops "
                    "and descriptions changed, so read it again and use only what it says now.")
    instructions = (folder/"instructions.md").read_text(encoding="utf-8")
    asked = (folder/"prompt.md").read_text(encoding="utf-8")[len(instructions + OUTPUT):].split(ASSIGNMENT)[0]
    return brief(meta["mode"], read_json(folder/"input.json")["topic"], instructions, material, root, history, asked,
                 revises=folder.name, **{k: meta[k] for k in ("kind", "sound", "rules") if k in meta})


def check(mode, media, render):
    if render and (mode == "pitch" or (mode == "tv" and not media)):
        raise ValueError("Rendering requires --shots and --media, or --sources.")
    if media and not (mode == "tv" and render):
        raise ValueError("Use --media only with --shots and --render.")


def finish(folder, media=None, render=False, under=False):
    """Check the answer against the material saved with its brief, then cut the previews if asked."""
    meta = read_json(folder/"run.json")
    mode = meta["mode"]
    check(mode, media, render)
    if meta["status"] == "rendered":
        raise ValueError("This run already has its cuts. Start a new one to change them.")
    if not (folder/"answer.md").is_file():
        raise ValueError(f"Save the answer as {folder/'answer.md'} first.")
    meta["status"] = "failed"
    try:
        if mode != "pitch":
            material = read_json(folder/"material.json")
            choices = shot_choices(material) if mode == "tv" else None
            try:
                plan = script = json.loads(agent.plain((folder/"answer.md").read_text(encoding="utf-8")))
                if mode == "tv":
                    script = tv_script(plan, material["work"], choices, meta.get("rules"))
                else:
                    draft.compose(plan, material)
            except (ValueError, TypeError, AttributeError, KeyError) as exc:
                raise agent.Unusable(str(exc) if isinstance(exc, ValueError) else f"It doesn't have the shape the brief asks for ({exc}).") from exc
            save(folder/"script.json", script)
            if render and mode == "tv":
                meta["duration_ms"] = series.build(script, media, folder/"cuts", limits=limits(plan, choices), **(dict(under=True) if under else {}))
            elif render:
                (folder/"cuts").mkdir(exist_ok=True)
                save(folder/"cuts"/"sources.json", material)
                save(folder/"cuts"/"script.json", plan)
                draft.build("cuts", folder)
                draft.render("cuts", root=folder)
        meta["status"] = "rendered" if render else "draft"
    finally:
        save(folder/"run.json", meta)
    return folder


def run(args, root=RUNS):
    check("tv" if args.shots else "animation" if args.sources else "pitch", args.media, args.render)
    folder = prepare(args, root)
    print(folder, flush=True)
    try:
        return agent.settle(folder, lambda: finish(folder, args.media, args.render, getattr(args, "under", False)))
    except BaseException:
        save(folder/"run.json", dict(read_json(folder/"run.json"), status="failed"))
        raise


def handed(folder):
    print(f"Give a fresh agent only {folder/'prompt.md'}\n"
          f"Save its reply as {folder/'answer.md'}\nThen run ./crafter --finish {folder}")


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(prog="crafter", description=__doc__)
    parser.add_argument("topic", nargs="?", help="Topic or instruction from the picker or creator")
    parser.add_argument("--instructions", type=Path, default=INSTRUCTIONS, help="Alternate initial instructions")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--shots", type=Path, action="append", help="Verified shot list for a TV draft. Repeat to compare two films or episodes")
    mode.add_argument("--sources", type=Path, help="Animated story sources.json")
    parser.add_argument("--media", type=Path, action="append", help="Local show folder or media list for TV renders. Repeat if the shots come from several")
    parser.add_argument("--kind", help="The kind of video, such as a comparison or a scene worth hearing")
    parser.add_argument("--sound", choices=SOUND, help="Whether the original dialogue carries the cut, which is the default, or Heart narrates after the opening")
    parser.add_argument("--render", action="store_true", help="Build the private previews after validation")
    parser.add_argument("--under", action="store_true", help="Private trial: let the show's sound run on quietly under Heart. Needs --render and --media")
    step = parser.add_mutually_exclusive_group()
    step.add_argument("--handoff", action="store_true", help="Only write the brief, for a fresh agent to answer")
    step.add_argument("--revise", type=Path, metavar="RUN", help="Write a brief that answers the QA reviews of a finished run")
    step.add_argument("--finish", type=Path, metavar="RUN", help="Check and cut a run whose answer.md is saved")
    parser.add_argument("--review", type=Path, action="append", default=[], metavar="QA_RUN", help="A QA run to answer. Repeat for both cuts")
    args = parser.parse_args()
    try:
        if args.under and not (args.render and args.media):
            raise ValueError("--under only changes how a film or TV cut is rendered, so add --render and --media.")
        if bool(args.revise) != bool(args.review):
            raise ValueError("Use --revise with at least one --review.")
        if args.revise:
            if args.topic or args.sources or args.media or args.render or args.kind or args.sound:
                raise ValueError("--revise uses the topic saved with the run. Only --shots can replace its shot list.")
            handed(revise(args.revise, args.review, shots=args.shots))
            return
        if args.finish:
            if args.topic or args.shots or args.sources or args.kind or args.sound:
                raise ValueError("--finish uses the topic and material saved with the run.")
            folder = finish(args.finish, args.media, args.render, args.under)
        elif args.handoff:
            if args.media or args.render:
                raise ValueError("Pass --media and --render to --finish instead.")
            handed(prepare(args))
            return
        else:
            folder = run(args)
        kind = read_json(folder/"run.json")["mode"]
    except (ValueError, TypeError, AttributeError, KeyError, OSError, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))
    print(folder / ("cuts" if args.render else "answer.md" if kind == "pitch" else "script.json"))


if __name__ == "__main__":
    main()
