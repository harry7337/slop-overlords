"""Write the post for a finished cut, approve it, then upload it to YouTube and TikTok."""
import argparse
from datetime import datetime, timezone
import getpass
import json
import os
from pathlib import Path
import subprocess
import sys

from . import accounts, deliver, post, tiktok, wire, youtube

STATES = dict(draft="Private draft", queued="Scheduled", sending="Uploading", uncertain="Not sure it arrived", failed="Failed",
              manual_required="Needs you", published="Live", cancelled="Removed")


def local(utc):
    return datetime.strptime(utc, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).astimezone().strftime("%a %d %b %Y, %H:%M %Z")


def timing(platform, release):
    if release["mode"] == "at":
        return f"Public on {local(release['at'])}"
    if release["mode"] == "now":
        return "Public straight away"
    return "Private on YouTube until you publish it in YouTube Studio" if platform == "youtube" else "A draft in Buffer until you schedule it there"


def shown(platform, m):
    p = m["post"]
    lines = [f"{deliver.NAMES[platform]} · {m['account']['name'] if m['account'] else 'not connected'}",
             f"  Video    {m['private_ref']} ({m['duration_ms']/1000:.1f} s)", f"  When     {timing(platform, m['release'])}"]
    if platform == "youtube":
        lines += [f"  Title    {p['title']}", f"  Category {post.CATEGORIES[p['category']]}"]
    else:
        lines.append(f"  Cover    {p['cover_ms']/1000:.1f} s")
    lines += ["  Text     " + p["text"].replace("\n", "\n           "), f"  AI label {'On' if p['ai_label'] else 'Off'}"]
    return "\n".join(lines)


def ask(platform, m, text):
    if text == post.CONFIRMS[0]:
        print("\n" + shown(platform, m) + "\n")
    return input(f"{text}\nType yes to confirm: ").strip().lower() == "yes"


def person():
    """Approving and signing in are the creator's own steps. A script or an agent has no terminal to answer from."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise ValueError("Run this yourself in a terminal. Only the creator can do this step.")


def newest(run, home):
    if run:
        return run
    found = sorted((home / "runs").glob("*/run.json"))
    if not found:
        raise ValueError("No posts yet. Run ./publisher write with a finished cut.")
    return found[-1].parent


def connect(args):
    person()
    if args.platform == "youtube":
        if not args.client:
            raise ValueError("Add the client file you downloaded from Google: ./publisher connect youtube path/to/client.json")
        found = youtube.account(accounts.google_sign_in(args.client))
        print(f"The sign-in is in your Keychain. You can delete {args.client}.")
    else:
        key = getpass.getpass("Paste your Buffer API key (it stays hidden): ").strip()
        found = tiktok.account(key, args.account)
        accounts.keep("tiktok", key)
    args.home.mkdir(mode=0o700, parents=True, exist_ok=True)
    deliver.save(args.home / "accounts.json", dict(post.accounts(args.home), **{args.platform: found}))
    print(f"Connected {deliver.NAMES[args.platform]}: {found['name']}")


def write(args):
    if bool(args.path) == bool(args.finish):
        raise ValueError("Give a finished cut or its folder, or --finish with a run.")
    if args.handoff:
        folder = post.prepare(args.path, args.home)
        print(f"{folder}\nGive a fresh agent only prompt.md from that folder.\n"
              f"Save its reply there as answer.md, then run ./publisher write --finish {folder}")
        return
    folder = post.finish(args.finish) if args.finish else post.write(args.path, args.home)
    print(folder)
    for platform, m in post.draft(folder, None, None, args.home):
        print("\n" + shown(platform, m))
    print(f"\nChange anything in {folder/'post.json'}. Then run ./publisher approve")


def approve(args):
    permission = post.standing(args.home) if args.standing else None
    if args.standing and not permission:
        raise ValueError("The standing permission is off. Run ./publisher approve in a terminal instead.")
    if not permission:
        person()
    folder = newest(args.run, args.home)
    if permission and (args.at or args.draft) and "youtube" in (args.platform or post.posts(folder)[1]):
        raise ValueError("The creator wants YouTube posts public as soon as they are sent. Leave out --at and --draft, or add --platform tiktok.")
    release = dict(mode="at", at=post.moment(args.at)) if args.at else dict(mode="now") if args.now else dict(mode="draft") if args.draft else None
    done = post.approve(folder, args.platform, release, ask, args.home, permission=permission)
    print(f"\nApproved: {', '.join(deliver.NAMES[p] for p in done) or 'nothing'}." + (" Next, run ./publisher send --live" if done else ""))


def send(args):
    folder, bad = newest(args.run, args.home), False
    for platform in args.platform or post.posts(folder)[1]:
        m, approval = post.approved(folder, platform)
        held = post.holds(folder, platform, args.home) if approval else ["You haven't approved it yet."]
        if not args.live:
            m = m or next(iter(post.draft(folder, [platform], None, args.home)))[1]
            print("\n" + shown(platform, m) + "\n  Request  " + json.dumps(
                youtube.request(m["post"], m["release"]) if platform == "youtube" else
                tiktok.request(m["post"], m["release"], m["account"] or dict(id="<not connected>")), ensure_ascii=False))
            print("  Held     " + " ".join(held) if held else "  Ready. Add --live to upload it.")
            continue
        try:
            if held and not (m and deliver.settled(m, args.home)):
                raise wire.Refused(" ".join(held))
            if args.resend:
                person()
                if input(f"Is the video definitely not on {deliver.NAMES[platform]}? Type yes: ").strip().lower() != "yes":
                    continue
            told(deliver.send(m, approval, args.home, args.resend))
        except (ValueError, OSError) as exc:  # One platform's trouble never stops the other.
            bad = True
            print(f"{deliver.NAMES[platform]}: {exc}")
    if not args.live:
        print("\nNothing was sent.")
    return bad


def told(record):
    print(f"{deliver.NAMES[record['destination']]}: {STATES[record['state']]}. {record['story'].split(' · ')[0]}"
          + "".join(f"\n  {part}" for part in (record.get("permalink"), record.get("note")) if part))


def main(argv=None):
    os.umask(0o077)
    parser = argparse.ArgumentParser(prog="publisher", description=__doc__)
    parser.set_defaults(home=deliver.HOME)
    steps = parser.add_subparsers(dest="step", required=True)
    step = steps.add_parser("connect", help="Sign in once. Keys go in the macOS Keychain")
    step.add_argument("platform", choices=deliver.ROUTES)
    step.add_argument("client", type=Path, nargs="?", help="YouTube only: the Desktop app client file from Google")
    step.add_argument("--account", help="TikTok only: which account, if Buffer has several")
    step = steps.add_parser("write", help="Have an agent write the title, caption and hashtags")
    step.add_argument("path", type=Path, nargs="?", help="A cut, or a folder with both cuts")
    how = step.add_mutually_exclusive_group()
    how.add_argument("--handoff", action="store_true", help="Only write the brief, for a fresh agent to answer")
    how.add_argument("--finish", type=Path, metavar="RUN", help="Check a run whose answer.md is saved")
    step = steps.add_parser("approve", help="Approve the exact video and post, in a terminal or on the standing permission")
    step.add_argument("run", type=Path, nargs="?", help="Defaults to the newest run")
    step.add_argument("--platform", action="append", choices=deliver.ROUTES)
    step.add_argument("--standing", action="store_true", help="Use the creator's standing permission. Needs a full QA pass")
    when = step.add_mutually_exclusive_group()
    when.add_argument("--draft", action="store_true", help="Upload privately and publish by hand (the default for TikTok)")
    when.add_argument("--at", metavar='"2027-01-15 18:00"', help="Go public at this local time")
    when.add_argument("--now", action="store_true", help="Go public as soon as it is sent (the default for YouTube)")
    step = steps.add_parser("send", help="Show what would be uploaded. Add --live to upload approved posts")
    step.add_argument("run", type=Path, nargs="?", help="Defaults to the newest run")
    step.add_argument("--platform", action="append", choices=deliver.ROUTES)
    step.add_argument("--live", action="store_true", help="Really upload")
    step.add_argument("--resend", action="store_true", help="Creator only: send again after checking the platform by hand")
    steps.add_parser("status", help="Check every upload on its platform")
    args = parser.parse_args(argv)
    try:
        if args.step == "status":
            found = deliver.refresh(args.home)
            for record in found:
                told(record)
            if not found:
                print("Nothing has been uploaded yet.")
            return 0
        return int(bool(dict(connect=connect, write=write, approve=approve, send=send)[args.step](args)))
    except (ValueError, KeyError, TypeError, OSError, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
