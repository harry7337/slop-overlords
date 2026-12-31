"""Write, approve and upload synthetic cuts against pretend services. No account, key, model or network."""
import base64
from contextlib import redirect_stdout
from datetime import datetime, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
import os
from pathlib import Path
import tempfile
from threading import Barrier, Thread
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from urllib.request import urlopen

from distribution import __main__ as cli, accounts, deliver, post, review, tiktok, wire, youtube

LINES = dict(youtube="In 1932 the army lost to 986 emus.", tiktok="The emus won. Nobody filed the paperwork.")
ANSWER = dict(youtube=dict(title="The army that lost to birds", caption="Australia's Emu War, told by the losing side.",
                           hashtags=["EmuWar", "Australia", "History"], category="27",
                           translations=dict(hi=dict(title="वह सेना जो पक्षियों से हार गई", caption="ऑस्ट्रेलिया का इमू युद्ध, हारने वालों की ज़ुबानी।"),
                                             es=dict(title="El ejército que perdió contra 986 emúes", caption="La guerra del emú, contada por los perdedores."),
                                             pt=dict(title="O exército que perdeu para aves", caption="A Guerra dos Emus, contada por quem perdeu."),
                                             id=dict(title="Tentara yang kalah dari burung", caption="Perang Emu, diceritakan oleh yang kalah."))),
              tiktok=dict(caption="They sent machine guns. The birds had legs.", hashtags=["emuwar", "history", "australia"], cover_ms=1500))
CHANNELS = dict(youtube=dict(id="UC-1", name="Test channel"), tiktok=dict(id="ch-1", name="test.tok", organization_id="org-1"))


class YouTube:
    """Holds one resumable upload the way Google documents it."""
    def __init__(self):
        self.videos, self.session, self.body, self.starts, self.got, self.trouble, self.channel = {}, None, None, 0, b"", [], "UC-1"

    def call(self, method, url, headers=None, body=None, timeout=60):
        path, query = urlsplit(url).path, parse_qs(urlsplit(url).query)
        assert headers["Authorization"] == "Bearer token"
        if path.endswith("/channels"):
            return self.reply(200, items=[dict(id=self.channel, snippet=dict(title="Test channel"))])
        if path.endswith("/videos") and method == "GET":
            return self.reply(200, items=[v for k, v in self.videos.items() if k == query["id"][0]])
        trouble = self.trouble.pop(0) if self.trouble else None
        if method == "POST":
            if trouble == "refuse":
                return self.reply(403, error=dict(message="The <b>quota</b> is used up."))
            if trouble == "full":
                return self.reply(400, error=dict(message="The user has exceeded the number of videos they may upload."))
            assert query["part"] == [",".join(json.loads(body))], "YouTube ignores a part that isn't named"
            self.starts, self.got, self.body, self.size = self.starts+1, b"", json.loads(body), int(headers["X-Upload-Content-Length"])
            self.session = f"https://upload.example/{self.starts}"
            return 200, {"Location": self.session}, b""
        if url != self.session or trouble == "expired":
            return self.reply(404)
        if headers["Content-Range"].startswith("bytes */"):
            if trouble == "drop":
                raise wire.Lost("No answer.")
        else:
            start = int(headers["Content-Range"].split()[1].split("-")[0])
            assert start == len(self.got), "bytes must continue where they stopped"
            data = body.read()
            assert len(data) == int(headers["Content-Length"])
            self.got += data[:len(data)//2] if trouble == "half" else data
        if len(self.got) < self.size:
            if trouble == "half":
                raise wire.Lost("No answer.")
            return 308, {"Range": f"bytes=0-{len(self.got)-1}"} if self.got else {}, b""
        self.videos.setdefault("vid-1", dict(id="vid-1", snippet=dict(self.body["snippet"], publishedAt="2027-01-01T00:00:00Z"),
                                             status=dict(self.body["status"], uploadStatus="uploaded"),
                                             localizations=dict(self.body.get("localizations", {}), en=dict(title="", description=""))))
        if trouble == "silent":
            raise wire.Lost("No answer.")
        return self.reply(201, **self.videos["vid-1"])

    @staticmethod
    def reply(*code, **data):
        return code[0], {}, json.dumps(data).encode()


class Buffer:
    def __init__(self):
        self.posts, self.files, self.trouble, self.row = [], [], None, dict(id="ch-1", name="test.tok", service="tiktok", isDisconnected=False,
                                                                            isLocked=False, isQueuePaused=False)
        self.looks = self.asked = 0

    def call(self, method, url, headers=None, body=None, timeout=60):
        assert headers["Authorization"] == "Bearer key"
        if url == tiktok.UPLOADS:
            if self.trouble == "file":
                raise wire.Lost("No answer.")
            names = dict(part.split() for part in headers["Upload-Metadata"].split(","))
            assert base64.b64decode(names["organizationId"]) == b"org-1"
            self.files.append(body.read())
            return 201, {}, json.dumps(dict(id=f"file-{len(self.files)}", status="ready")).encode()
        ask = json.loads(body)
        query, given = ask["query"], ask["variables"].get("input", {})
        self.asked += 1  # Buffer counts all of these. Files have a limit of their own.
        if self.trouble == "full" or self.trouble == "full-post" and "createPost" in query or self.trouble == "full-look" and "post(" in query:
            return 429, {"Retry-After": "2407043"}, b"{}"
        if "organizations" in query:
            return self.data(account=dict(organizations=[dict(id="org-1")]))
        if "channels(" in query:
            return self.data(channels=[self.row, dict(self.row, id="ch-2", service="youtube")])
        if "createPost" in query:
            if self.trouble == "refuse":
                return self.data(createPost=dict(__typename="LimitReachedError", message="Ten posts are already waiting."))
            made = dict(id=f"post-{len(self.posts)+1}", status="draft" if given["saveToDraft"] else "scheduled", dueAt=given.get("dueAt"), sentAt=None,
                        externalLink=None, channelId=given["channelId"], text=given["text"], error=None,
                        assets=[dict(id=given["assets"][0]["video"]["id"])])
            if self.trouble in ("sharing", "bounced", "full-look"):  # What Buffer really answers when it shares a post straight away.
                made["status"] = "sending"
            if self.trouble != "vanish":
                self.posts.append(made)
            if self.trouble in ("silent", "vanish"):
                raise wire.Lost("No answer.")
            return self.data(createPost=dict(__typename="PostActionSuccess", post=made))
        if "posts(" in query:
            since = given["filter"]["createdAt"]["start"]
            return self.data(posts=dict(edges=[dict(node=p) for p in self.posts if since <= deliver.now()]))
        found = [p for p in self.posts if p["id"] == given["id"]]
        self.looks += 1
        if found and self.looks > 1 and self.trouble in ("sharing", "bounced"):
            found[0].update(dict(status="sent", sentAt="2027-01-01T00:01:35.000Z", externalLink="https://tiktok.com/@test/video/7")
                            if self.trouble == "sharing" else dict(status="error", error=dict(message="TikTok said no.")))
        return self.data(post=found[0]) if found else (200, {}, json.dumps(
            dict(data=None, errors=[dict(message="Not found", extensions=dict(code="NOT_FOUND"))])).encode())

    @staticmethod
    def data(**data):
        return 200, {}, json.dumps(dict(data=data)).encode()


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home, self.runs, self.cuts = self.root/"publisher", self.root/"qa", self.root/"cuts"
        self.cuts.mkdir()
        for platform in LINES:
            self.cut(platform)
        self.home.mkdir()
        deliver.save(self.home/"accounts.json", CHANNELS)
        self.google, self.buffer = YouTube(), Buffer()
        def call(method, url, *args, **kwargs):
            service = self.google if "googleapis" in url or "upload.example" in url else self.buffer
            return service.call(method, url, *args, **kwargs)
        for target, value in ((wire, dict(call=call)), (accounts, dict(google_token=lambda: "token", fetch=lambda name: "key"))):
            patcher = patch.multiple(target, **value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.object(youtube.time, "sleep")
        patcher.start()
        self.addCleanup(patcher.stop)

    def cut(self, platform, content=b"picture and sound", verdict="pass", title="The Emu War", **review):
        video = self.cuts/f"{platform}.mp4"
        video.write_bytes(content + platform.encode())
        sha = hashlib.sha256(video.read_bytes()).hexdigest()
        deliver.save(video.with_suffix(".json"), dict(
            render_id=f"cut-{platform}", render_sha256=sha, episode_id=None, revision=None, title=f"{title} · {deliver.NAMES[platform]}", duration_ms=50000,
            scenes=[dict(scene_id="a", start_ms=0, end_ms=50000, line=LINES[platform], original=False, shot="An emu.", marks=[])]))
        report = self.runs/f"{platform}-{len(list(self.runs.glob('*')))}"
        report.mkdir(parents=True)
        deliver.save(report/"report.json", dict(run_id=report.name, render_sha256=sha, status=verdict, reviewed_at=f"2027-01-01T00:00:{len(list(self.runs.glob('*'))):02}Z", **review))
        return video

    def written(self, answer=ANSWER, **marks):
        folder = post.prepare(self.cuts, self.home)
        (folder/"answer.md").write_text("```json\n" + json.dumps(answer) + "\n```")
        self.judged(post.finish(folder), **marks)
        return folder

    def judged(self, folder, findings=None, **marks):
        """The checker's answer. Everything passes unless a mark says otherwise."""
        written, cuts = post.posts(folder)
        where = review.prepare(folder, written, cuts)
        checks = {p: dict(dict.fromkeys(sorted(review.expected(w)), "pass"), **marks.get(p, {})) for p, w in written.items()}
        if findings is None:
            findings = [dict(platform=p, check=c, problem="It says EmuWars.", fix="Use EmuWar.") for p, m in checks.items() for c, v in m.items() if v == "fix"]
        (where/"answer.md").write_text(json.dumps(dict(checks=checks, findings=findings)))
        return review.finish(folder, written)

    def approved(self, platform, release=None, folder=None):
        folder = folder or self.written()
        self.assertEqual(post.approve(folder, [platform], release or dict(mode="draft"), lambda *a: True, self.home, self.runs), [platform])
        return post.approved(folder, platform)

    def send(self, platform, release=None, **kwargs):
        return deliver.send(*self.approved(platform, release), home=self.home, **kwargs)


class WritingTests(Case):
    def test_brief_holds_the_script_and_no_path(self):
        brief = (post.prepare(self.cuts, self.home)/"prompt.md").read_text()
        self.assertIn(LINES["youtube"], brief)
        self.assertNotIn(str(self.root), brief)

    def test_limits_and_claims_the_video_never_makes(self):
        cuts = deliver.read(post.prepare(self.cuts, self.home)/"run.json")["cuts"]
        def changed(platform, **fields):
            return dict(ANSWER, **{platform: dict(ANSWER[platform], **fields)})
        good = post.checked(changed("youtube", title="986 emus against one army"), cuts)
        self.assertEqual((good["youtube"]["ai_label"], good["tiktok"]["ai_label"]), (False, True))
        for bad in (dict(youtube=ANSWER["youtube"]), changed("youtube", title="x"*101), changed("youtube", title="1,000 emus"), changed("youtube", category="10"),
                    changed("youtube", caption="See https://example.com"), changed("tiktok", caption="Ask @someone"), changed("tiktok", hashtags=["a b", "c", "d"]),
                    changed("tiktok", hashtags=["emu", "Emu", "war"]), changed("tiktok", cover_ms=50000), changed("tiktok", cover_ms=1.5),
                    changed("tiktok", caption="x"*401), changed("tiktok", caption=""), changed("tiktok", extra=1), changed("tiktok", ai_label="no")):
            with self.subTest(bad), self.assertRaises(ValueError):
                post.checked(json.loads(json.dumps(bad)), cuts)

    def test_the_post_may_use_words_the_show_says(self):
        path = self.cuts/"youtube.json"
        cut = json.loads(path.read_text())
        cut["scenes"].append(dict(cut["scenes"][0], scene_id="b", line="", says="Turn to page 394.", label="2004 film", original=True))
        path.write_text(json.dumps(cut))
        folder = post.prepare(self.cuts, self.home)
        task = json.loads((folder/"prompt.md").read_text().split("## Cuts\n")[1])["youtube"]["scenes"][-1]
        self.assertEqual((task["says"], task["label"], "line" in task), ("Turn to page 394.", "2004 film", False))
        cuts = deliver.read(folder/"run.json")["cuts"]
        self.assertEqual(cuts["youtube"]["lines"], [LINES["youtube"], "Turn to page 394."])
        post.checked(dict(ANSWER, youtube=dict(ANSWER["youtube"], title="Why page 394?")), cuts)
        with self.assertRaisesRegex(ValueError, "says 394"):
            post.checked(dict(ANSWER, tiktok=dict(ANSWER["tiktok"], caption="Why page 394?")), cuts)

    def test_translations_hold_the_same_limits_and_numbers(self):
        cuts = deliver.read(post.prepare(self.cuts, self.home)/"run.json")["cuts"]
        cuts["youtube"]["lines"].append("There were 20,000 emus.")
        def changed(code="es", **fields):
            answer = json.loads(json.dumps(ANSWER))
            answer["youtube"]["translations"].setdefault(code, dict(title="T", caption="C")).update(fields)
            return answer
        for good in (changed(title="El ejército contra 20.000 emúes"), changed("hi", title="20,000 इमू")):
            post.checked(good, cuts)
        for bad in (changed(title="Contra 50.000 emúes"), changed("hi", title="९८६ इमू"), changed(title="x"*101), changed(title="a\nb"), changed(caption=""),
                    changed(caption="Más en #historia"), changed(caption="x"*401), changed(notes="x"), changed("xx"),
                    dict(ANSWER, youtube=dict(ANSWER["youtube"], translations=["hi"])), dict(ANSWER, tiktok=dict(ANSWER["tiktok"], translations={}))):
            with self.subTest(bad["youtube"]["translations"]), self.assertRaises(ValueError):
                post.checked(bad, cuts)

    def test_a_new_post_needs_every_language_and_an_older_one_still_works(self):
        plain = dict(ANSWER, youtube={k: v for k, v in ANSWER["youtube"].items() if k != "translations"})
        with self.assertRaisesRegex(ValueError, "Hindi, Spanish, Portuguese, Indonesian"):
            self.written(plain)
        folder = self.written()
        deliver.save(folder/"post.json", plain)
        self.judged(folder)
        m, _ = self.approved("youtube", folder=folder)
        self.assertNotIn("translations", m["post"])
        self.assertNotIn("localizations", youtube.request(m["post"], m["release"]))

    def test_a_cut_without_its_scene_list_is_turned_away(self):
        (self.cuts/"tiktok.json").unlink()
        with self.assertRaisesRegex(ValueError, "tiktok.mp4 has no matching scene list"):
            post.prepare(self.cuts, self.home)


class PostCheckTests(Case):
    def test_newest_uses_creation_of_run_record_over_random_suffix(self):
        older = self.home / "runs" / "20261229T123456Z-ffffffff" / "run.json"
        newer = self.home / "runs" / "20261229T123456Z-00000000" / "run.json"
        for i, path in enumerate((older, newer)):
            path.parent.mkdir(parents=True)
            path.touch()
            os.utime(path, (100 + i / 10, 100 + i / 10))
        self.assertEqual(cli.newest(None, self.home), newer.parent)
        self.assertEqual(cli.newest(older.parent, self.home), older.parent)

    def test_brief_holds_the_post_and_the_script_and_no_path(self):
        folder = self.written()
        brief = (folder/"review"/"prompt.md").read_text()
        for part in ("EmuWar", LINES["tiktok"], ANSWER["youtube"]["translations"]["hi"]["title"], "India"):
            self.assertIn(part, brief)
        self.assertNotIn(str(self.root), brief)

    def test_the_answer_has_to_be_complete_and_agree_with_itself(self):
        folder = self.written()
        fix = dict(platform="youtube", check="hashtags", problem="Misspelt.", fix="EmuWar.")
        for marks, findings in ((dict(youtube=dict(hashtags="fix")), []), ({}, [fix]), (dict(youtube=dict(hashtags="maybe")), []),
                                (dict(youtube=dict(extra="pass")), []), (dict(youtube=dict(hashtags="fix")), [dict(fix, fix="")]),
                                (dict(youtube=dict(hashtags="fix")), [dict(fix, check="words")])):
            with self.subTest(marks=marks, findings=findings), self.assertRaises(ValueError):
                self.judged(folder, findings, **marks)
        self.assertEqual(self.judged(folder, [fix], youtube=dict(hashtags="fix")), [fix])

    def test_nothing_goes_out_unread_without_a_pass_on_the_exact_words(self):
        deliver.save(self.home/"standing.json", dict(given_at="2026-12-29", words="Just post them.", daily_limit=5))
        def go(folder, platform="youtube"):
            return post.approve(folder, [platform], dict(mode="now"), None, self.home, self.runs, permission=post.standing(self.home))
        folder = self.written(youtube=dict(hashtags="fix"))
        with self.assertRaisesRegex(ValueError, "wants a fix on YouTube. It says EmuWars. Use EmuWar."):
            go(folder)
        self.assertEqual(go(folder, "tiktok"), ["tiktok"])  # The other platform's post was fine.
        self.assertEqual(post.approve(folder, ["youtube"], dict(mode="now"), lambda *a: True, self.home, self.runs), ["youtube"])  # The creator read it.
        self.judged(folder)
        self.assertEqual(go(folder), ["youtube"])
        saved = deliver.read(folder/"post.json")
        deliver.save(folder/"post.json", dict(saved, youtube=dict(saved["youtube"], hashtags=["Emus", "Australia", "History"])))
        with self.assertRaisesRegex(ValueError, "haven't been checked"):
            go(folder)
        with self.assertRaisesRegex(ValueError, "changed after this check started"):
            review.finish(folder, post.posts(folder)[0])

    def test_a_fix_goes_back_to_the_writer_once(self):
        asked = []
        def ask(prompt, folder, images=()):
            asked.append(prompt)
            if folder.name != "review":
                return json.dumps(ANSWER)
            bad = len(asked) == 2
            return json.dumps(dict(checks=dict(youtube=dict(hashtags="fix" if bad else "pass", words="pass", translations="pass"),
                                               tiktok=dict(hashtags="pass", words="pass")),
                                   findings=[dict(platform="youtube", check="hashtags", problem="Misspelt.", fix="Use EmuWar.")] if bad else []))
        with patch.object(post.agent, "ask", ask), patch.object(cli.deliver, "HOME", self.home), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.main(["write", str(self.cuts)]), 0)
        self.assertEqual(len(asked), 4)
        self.assertNotIn("Fix these", asked[0])
        self.assertIn("Use EmuWar.", asked[2])
        self.assertIn("Post check: passed", out.getvalue())
        newest = cli.newest(None, self.home)
        self.assertIsNone(review.problem(newest, "youtube", post.posts(newest)[0]["youtube"]))


class ApprovalTests(Case):
    def test_needs_a_connected_account_a_pass_and_both_answers(self):
        folder = self.written()
        self.assertEqual(post.approve(folder, None, dict(mode="draft"), lambda p, m, text: text == post.CONFIRMS[0], self.home, self.runs), [])
        self.cut("youtube", verdict="revise")
        with self.assertRaisesRegex(ValueError, "hasn't passed QA. Its last result is revise"):
            self.approved("youtube", folder=folder)
        (self.home/"accounts.json").unlink()
        with self.assertRaisesRegex(ValueError, "Connect TikTok first"):
            self.approved("tiktok", folder=folder)

    def test_the_creator_can_accept_an_open_picture_or_story_fix(self):
        def review(findings=(("picture", "fix", "Walt walks past."), ("story", "note", "A slow start.")), **checks):
            self.cut("youtube", verdict="incomplete" if "missing" in checks.values() else "revise",
                     checks=dict(dict.fromkeys(("file", "narration", "subtitles", "picture", "story"), "pass"), **checks),
                     findings=[dict(check=c, severity=s, start_ms=6250, end_ms=9292, problem=p, fix="Cut it.") for c, s, p in findings])
        folder, asked = self.written(), []
        def answer(says):
            def ask(platform, m, text):
                asked.append(text)
                return says(text)
            return post.approve(folder, ["youtube"], dict(mode="draft"), ask, self.home, self.runs)
        def holds():
            return post.holds(folder, "youtube", self.home, self.runs)
        review(picture="fix")
        self.assertEqual(answer(lambda text: "Walt walks past" not in text), [])
        self.assertEqual(post.approved(folder, "youtube"), (None, None))
        asked.clear()
        self.assertEqual(answer(lambda text: True), ["youtube"])
        self.assertEqual((asked[0], asked[2], len(asked)), (*post.CONFIRMS, 3))
        self.assertIn("0:06.2", asked[1])
        approval = post.approved(folder, "youtube")[1]
        self.assertEqual((approval["confirmed"], [f["problem"] for f in approval["accepted"]["fixes"]]), (asked, ["Walt walks past."]))
        self.assertEqual(holds(), [])
        review(picture="fix")  # The same words in a newer review are still a newer review.
        self.assertIn("newer QA review", holds()[0])
        review()
        self.cut("youtube")
        self.assertEqual(holds(), [])
        for checks in (dict(subtitles="fix"), dict(picture="fix", file="fix"), dict(picture="missing"), dict(picture="fix", story="missing")):
            review([(c, "fix", "Broken.") for c, v in checks.items() if v == "fix"], **checks)
            with self.subTest(checks), self.assertRaisesRegex(ValueError, "hasn't passed QA"):
                answer(lambda text: True)

    def test_the_standing_permission_needs_a_full_pass_and_has_a_limit(self):
        given = dict(given_at="2026-12-29", words="Just go ahead and post them.", daily_limit=1)
        def go(folder):
            return post.approve(folder, ["youtube"], dict(mode="now"), None, self.home, self.runs, permission=post.standing(self.home))
        folder, picture = self.written(), dict(check="picture", severity="fix", start_ms=0, end_ms=900, problem="Too dark.", fix="Swap it.")
        self.assertIsNone(post.standing(self.home))
        deliver.save(self.home/"standing.json", given)
        self.cut("youtube", verdict="revise", findings=[picture],
                 checks=dict(dict.fromkeys(("file", "narration", "subtitles", "story"), "pass"), picture="fix"))
        with self.assertRaisesRegex(ValueError, "full QA pass"):  # Only the creator can overrule an open fix.
            go(folder)
        self.cut("youtube")
        self.assertEqual(go(folder), ["youtube"])
        approval = post.approved(folder, "youtube")[1]
        self.assertEqual((approval["reviewer_id"], approval["confirmed"], approval["standing"]), ("standing permission", [], given))
        self.assertEqual(post.holds(folder, "youtube", self.home, self.runs), [])
        self.assertEqual(go(folder), ["youtube"])  # The same story again is still one story.
        self.cut("youtube", content=b"another", title="The Pig War")
        with self.assertRaisesRegex(ValueError, "which is the limit"):
            go(self.written())
        (self.home/"standing.json").unlink()
        self.assertIn("standing permission is off", " ".join(post.holds(folder, "youtube", self.home, self.runs)))
        deliver.save(self.home/"standing.json", dict(given, daily_limit=0))
        with self.assertRaisesRegex(ValueError, "daily_limit"):
            post.standing(self.home)

    def test_any_change_after_approval_holds_the_post(self):
        folder = self.written()
        m, approval = self.approved("youtube", folder=folder)
        def holds():
            return post.holds(folder, "youtube", self.home, self.runs)
        self.assertEqual(holds(), [])
        saved = deliver.read(folder/"post.json")
        deliver.save(folder/"post.json", dict(saved, youtube=dict(saved["youtube"], title="Another title")))
        self.assertIn("post or the connected account changed", holds()[0])
        deliver.save(folder/"post.json", saved)
        deliver.save(self.home/"accounts.json", dict(CHANNELS, youtube=dict(id="UC-2", name="Other")))
        self.assertEqual(len(holds()), 1)
        deliver.save(self.home/"accounts.json", CHANNELS)
        self.cut("youtube", verdict="revise")
        self.assertIn("newer QA review", holds()[0])
        for broken in (dict(m, post=dict(m["post"], title="Swapped")), dict(m, release=dict(mode="now")), dict(m, render_sha256="0"*64)):
            with self.subTest(broken), self.assertRaises(wire.Refused):
                deliver.send(broken, approval, self.home)
        with self.assertRaisesRegex(wire.Refused, "haven't approved"):
            deliver.send(m, None, self.home)
        self.cut("youtube", content=b"a new render")
        with self.assertRaisesRegex(wire.Refused, "video file changed"):
            deliver.send(m, approval, self.home)
        self.assertEqual((self.google.starts, self.google.videos), (0, {}))

    def test_local_time_becomes_utc_and_must_be_ahead(self):
        now = datetime(2027, 1, 15, 12, tzinfo=timezone.utc)
        later = datetime(2027, 1, 15, 18, tzinfo=timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M")
        self.assertEqual(post.moment(later, now), "2027-01-15T18:00:00Z")
        for bad in ("tomorrow", datetime(2027, 1, 15, 12, 10, tzinfo=timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M")):
            with self.assertRaises(ValueError):
                post.moment(bad, now)
        m, approval = self.approved("youtube", dict(mode="at", at="2027-01-15T18:00:00Z"))
        self.assertEqual(deliver.check(m, approval, "2027-01-15T17:00:00Z"), [])
        self.assertIn("time has passed", deliver.check(m, approval, "2027-01-15T18:00:00Z")[0])


class YouTubeTests(Case):
    def test_posts_go_public_as_soon_as_they_are_sent_unless_told_otherwise(self):
        folder = self.written()
        self.assertEqual(post.approve(folder, None, None, lambda *a: True, self.home, self.runs), ["youtube", "tiktok"])
        self.assertEqual([post.approved(folder, p)[0]["release"] for p in ("youtube", "tiktok")], [dict(mode="now")]*2)
        self.assertEqual(post.holds(folder, "youtube", self.home, self.runs), [])
        record = deliver.send(*post.approved(folder, "youtube"), home=self.home)
        self.assertEqual((record["state"], self.google.body["status"]["privacyStatus"]), ("published", "public"))
        self.assertNotIn("publishAt", self.google.body["status"])
        m = post.approved(folder, "tiktok")[0]
        sent = tiktok.request(m["post"], m["release"], m["account"], "file-1")
        self.assertEqual((sent["mode"], sent["saveToDraft"], "dueAt" in sent), ("shareNow", False, False))

    def test_an_agent_cannot_schedule_or_hide_a_post(self):
        folder = self.written()
        deliver.save(self.home/"standing.json", dict(given_at="2026-12-29", words="Publish, don't schedule.", daily_limit=5))
        def refused(*extra):
            with patch.object(cli.deliver, "HOME", self.home), patch.object(cli.sys, "stderr", io.StringIO()) as err, self.assertRaises(SystemExit):
                cli.main(["approve", str(folder), "--standing", *extra])
            return err.getvalue()
        for extra in (["--at", "2099-01-01 18:00"], ["--draft"], ["--platform", "tiktok", "--at", "2099-01-01 18:00"]):
            with self.subTest(extra):
                self.assertIn("public as soon as they are sent", refused(*extra))
        self.assertEqual((self.google.starts, self.buffer.files), (0, []))

    def test_each_kind_of_release(self):
        for release, state, status in ((dict(mode="draft"), "draft", "private"), (dict(mode="at", at="2099-01-01T10:00:00Z"), "queued", "private"),
                                       (dict(mode="now"), "published", "public")):
            with self.subTest(release):
                self.google.videos.clear()
                for old in (self.home/"deliveries").glob("*.json"):
                    old.unlink()
                record = self.send("youtube", release)
                self.assertEqual((record["state"], self.google.body["status"]["privacyStatus"]), (state, status))
                self.assertEqual(self.google.body["status"].get("publishAt"), release.get("at"))
                self.assertEqual(record["permalink"], "https://www.youtube.com/shorts/vid-1")
                self.assertNotIn("session", record)
        self.assertEqual(self.google.got, (self.cuts/"youtube.mp4").read_bytes())
        self.assertEqual(self.google.body["snippet"]["description"], "Australia's Emu War, told by the losing side.\n\n#EmuWar #Australia #History")

    def test_viewers_elsewhere_get_the_words_in_their_own_language(self):
        record = self.send("youtube")
        self.assertEqual({self.google.body["snippet"][k] for k in ("defaultLanguage", "defaultAudioLanguage")}, {"en"})
        self.assertEqual(set(self.google.body["localizations"]), set(post.LANGUAGES))
        self.assertEqual(self.google.body["localizations"]["hi"], dict(title="वह सेना जो पक्षियों से हार गई",
                         description="ऑस्ट्रेलिया का इमू युद्ध, हारने वालों की ज़ुबानी।\n\n#EmuWar #Australia #History"))
        self.assertIsNone(record["note"])

    def test_status_says_when_the_live_post_is_not_what_was_approved(self):
        self.send("youtube")
        video = self.google.videos["vid-1"]
        self.assertIsNone(deliver.refresh(self.home)[0]["note"])
        video["snippet"]["description"] = "Australia's Emu War, told by the losing side."
        del video["localizations"]["hi"]
        video["contentDetails"] = dict(regionRestriction=dict(blocked=["IN", "PK"]))
        note = deliver.refresh(self.home)[0]["note"]
        self.assertIn("Blocked in 2 countries, including India", note)
        self.assertIn("doesn't show what was approved: caption or hashtags, hi translation", note)
        video["contentDetails"] = dict(regionRestriction=dict(allowed=["GB"]))
        self.assertIn("Only viewable in 1 countries, and India is not one of them", deliver.refresh(self.home)[0]["note"])

    def test_a_dropped_upload_carries_on_from_the_right_byte(self):
        self.google.trouble = [None, "half", None, "half"]
        self.assertEqual(self.send("youtube")["state"], "draft")
        self.assertEqual((self.google.got, self.google.starts), ((self.cuts/"youtube.mp4").read_bytes(), 1))

    def test_a_lost_reply_finds_the_video_that_was_made(self):
        self.google.trouble = [None, "silent"]
        self.assertEqual(self.send("youtube")["platform_post_id"], "vid-1")
        self.assertEqual((len(self.google.videos), self.google.starts), (1, 1))

    def test_an_expired_session_waits_for_the_creator(self):
        self.google.trouble = [None, "half", "expired", "expired", "expired", "expired"]
        m, approval = self.approved("youtube")
        record = deliver.send(m, approval, self.home)
        self.assertEqual(record["state"], "uncertain")
        self.google.trouble = ["expired"]*4
        self.assertEqual(deliver.send(m, approval, self.home)["state"], "uncertain")
        self.assertEqual(self.google.starts, 1)
        self.google.trouble = []
        self.assertEqual(deliver.send(m, approval, self.home, resend=True)["state"], "draft")
        self.assertEqual((self.google.starts, len(deliver.read(deliver.path_for(m, self.home))["attempts"])), (2, 3))

    def test_a_refusal_can_be_tried_again(self):
        self.google.trouble = ["refuse"]
        m, approval = self.approved("youtube")
        record = deliver.send(m, approval, self.home)
        self.assertEqual((record["state"], record["note"]), ("failed", "YouTube answered 403. The quota is used up."))
        self.assertEqual(deliver.send(m, approval, self.home)["state"], "draft")

    def test_a_different_channel_never_receives_the_video(self):
        self.google.channel = "UC-9"
        with self.assertRaisesRegex(wire.Refused, "different YouTube channel"):
            self.send("youtube")
        self.assertEqual((self.google.starts, list((self.home/"deliveries").glob("*.json"))), (0, []))

    def test_status_follows_release_claims_and_removal(self):
        self.send("youtube")
        video = self.google.videos["vid-1"]
        video["contentDetails"] = dict(regionRestriction=dict(blocked=["AU", "US"]))
        self.assertIn("Blocked in 2 countries", deliver.refresh(self.home)[0]["note"])
        video["status"]["privacyStatus"] = "public"
        self.assertEqual(deliver.refresh(self.home)[0]["state"], "published")
        self.google.videos.clear()
        self.assertEqual(deliver.refresh(self.home)[0]["state"], "cancelled")


class TikTokTests(Case):
    def test_each_kind_of_release(self):
        m, _ = self.approved("tiktok", dict(mode="at", at="2099-01-01T10:00:00Z"))
        sent = tiktok.request(m["post"], m["release"], m["account"], "file-1")
        self.assertEqual((sent["mode"], sent["dueAt"], sent["saveToDraft"]), ("customScheduled", "2099-01-01T10:00:00Z", False))
        self.assertEqual(sent["metadata"], dict(tiktok=dict(isAiGenerated=True)))
        self.assertEqual(sent["assets"], [dict(video=dict(id="file-1", metadata=dict(thumbnailOffset=1500)))])
        self.assertEqual(tiktok.request(m["post"], dict(mode="now"), m["account"])["mode"], "shareNow")
        self.assertEqual(self.send("tiktok")["state"], "draft")
        self.assertEqual(self.buffer.files, [(self.cuts/"tiktok.mp4").read_bytes()])

    def test_status_says_when_the_caption_or_hashtags_are_missing(self):
        self.send("tiktok")
        self.assertIsNone(deliver.refresh(self.home)[0]["note"])
        self.buffer.posts[0]["text"] = ANSWER["tiktok"]["caption"]
        self.assertIn("doesn't show the caption and hashtags", deliver.refresh(self.home)[0]["note"])

    def test_a_lost_reply_is_matched_by_its_file_and_never_sent_twice(self):
        self.buffer.trouble = "silent"
        self.assertEqual((self.send("tiktok")["state"], len(self.buffer.posts)), ("draft", 1))

    def test_no_matching_post_waits_for_the_creator(self):
        self.buffer.trouble = "vanish"
        m, approval = self.approved("tiktok")
        self.assertEqual(deliver.send(m, approval, self.home)["state"], "uncertain")
        self.buffer.trouble = None
        self.assertEqual(deliver.send(m, approval, self.home)["state"], "uncertain")
        self.assertEqual((self.buffer.posts, len(self.buffer.files)), ([], 1))
        self.assertEqual(deliver.send(m, approval, self.home, resend=True)["state"], "draft")

    def test_refusals_leave_nothing_behind(self):
        for trouble, note in (("file", "nothing was posted"), ("refuse", "Ten posts are already waiting")):
            self.buffer.trouble = trouble
            record = self.send("tiktok")
            self.assertEqual(record["state"], "failed")
            self.assertIn(note, record["note"])
        self.buffer.trouble = None
        self.buffer.row["isDisconnected"] = True
        with self.assertRaisesRegex(wire.Refused, "Reconnect"):
            self.send("tiktok")
        self.assertEqual(self.buffer.posts, [])

    def test_status_picks_up_the_live_link_a_failure_and_removal(self):
        self.send("tiktok", dict(mode="now"))
        self.buffer.posts[0].update(status="sent", sentAt="2027-01-01T00:00:00Z", externalLink="https://www.tiktok.com/@test.tok/video/123")
        record, = deliver.refresh(self.home)
        self.assertEqual((record["state"], record["platform_post_id"], record["published_at"]), ("published", "123", "2027-01-01T00:00:00Z"))
        self.buffer.posts[0].update(status="error", error=dict(message="TikTok is down."))
        self.assertIn("TikTok is down.", deliver.refresh(self.home, again=True)[0]["note"])
        deliver.save(next((self.home/"deliveries").glob("*.json")), record)
        self.buffer.posts.clear()
        self.assertEqual(deliver.refresh(self.home, again=True)[0]["state"], "cancelled")

    def test_a_post_confirmed_live_costs_no_more_buffer_requests(self):
        self.send("tiktok", dict(mode="now"))
        self.assertEqual(self.buffer.asked, 2)  # One for the account and one for the post.
        self.buffer.posts[0].update(status="sent", sentAt="2027-01-01T00:00:00Z", externalLink="https://www.tiktok.com/@test.tok/video/123")
        for step, state, asked in ((["status"], "Live", 3), (["status"], "Live", 3), (["status", "--all"], "Live", 4)):
            out = io.StringIO()
            with self.subTest(asked), patch.object(deliver, "HOME", self.home), redirect_stdout(out):
                self.assertEqual(cli.main(step), 0)
                self.assertIn(f"TikTok: {state}. The Emu War\n  https://www.tiktok.com/@test.tok/video/123", out.getvalue())
                self.assertEqual(self.buffer.asked, asked)

    def test_a_full_buffer_says_when_to_try_again_and_leaves_nothing_behind(self):
        self.buffer.trouble = "full"
        with self.assertRaisesRegex(tiktok.Full, r"limit is used up\. Try again after \d\d \w+ \d{4}, \d\d:\d\d\."):
            self.send("tiktok")
        self.assertEqual((self.buffer.files, list((self.home/"deliveries").glob("*.json"))), ([], []))
        self.assertEqual(tiktok._wait(None), "Try again later.")
        self.buffer.trouble = None
        self.assertEqual(self.send("tiktok")["state"], "draft")


class OnceTests(Case):
    def test_two_workers_and_repeats_make_one_post(self):
        m, approval = self.approved("tiktok")
        gate, results = Barrier(4), []
        def work():
            gate.wait()
            results.append(deliver.send(m, approval, self.home)["state"])
        threads = [Thread(target=work) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual((len(results), len(self.buffer.posts), len(self.buffer.files)), (4, 1, 1))
        self.assertEqual(deliver.send(m, approval, self.home)["state"], "draft")

    def test_a_new_version_waits_until_the_old_post_is_gone(self):
        self.send("youtube")
        self.cut("youtube", content=b"a better cut")
        with self.assertRaisesRegex(wire.Refused, "already has a YouTube post"):
            self.send("youtube")
        self.google.videos.clear()
        deliver.refresh(self.home)
        self.assertEqual(self.send("youtube")["state"], "draft")

    def test_one_platform_failing_leaves_the_other_alone(self):
        folder = self.written()
        for platform in LINES:
            self.approved(platform, folder=folder)
        self.google.channel, out = "UC-9", io.StringIO()
        with patch.object(deliver, "HOME", self.home), patch.object(post.holds, "__defaults__", (self.home, self.runs)), redirect_stdout(out):
            self.assertEqual(cli.main(["send", str(folder)]), 0)
            self.assertIn("Nothing was sent.", out.getvalue())
            self.assertEqual((self.google.starts, self.buffer.files), (0, []))
            self.assertEqual(cli.main(["send", str(folder), "--live"]), 1)
        self.assertIn("TikTok: Private draft", out.getvalue())
        self.assertEqual((self.google.starts, len(self.buffer.posts)), (0, 1))

    def test_an_answer_nobody_understands_is_not_a_failure(self):
        with patch.object(tiktok, "_state", side_effect=KeyError("status")):
            self.assertEqual(self.send("tiktok")["state"], "uncertain")

    def test_only_a_person_can_approve_or_connect(self):
        folder = self.written()
        with patch.object(cli.deliver, "HOME", self.home), patch.object(cli.sys, "stderr", io.StringIO()) as err:
            with self.assertRaises(SystemExit):
                cli.main(["approve", str(folder), "--standing"])
        self.assertIn("standing permission is off", err.getvalue())
        for args in (["approve", str(folder)], ["connect", "tiktok"]):
            with patch.object(cli.sys, "stdin", io.StringIO("yes\nyes\n")), patch.object(cli.sys, "stderr", io.StringIO()) as err:
                with self.assertRaises(SystemExit):
                    cli.main(args)
            self.assertIn("Run this yourself", err.getvalue())


class RealSocketTests(unittest.TestCase):
    """The one part the pretend services skip: real requests, over a server on this Mac."""
    def test_status_308_streamed_files_redirects_and_drops(self):
        seen = {}
        class Handler(BaseHTTPRequestHandler):
            def do_PUT(self):
                seen["body"], seen["range"] = self.rfile.read(int(self.headers["Content-Length"])), self.headers["Content-Range"]
                self.send_response(308)
                self.send_header("Range", "bytes=0-41")
                self.end_headers()
            def do_GET(self):
                if self.path == "/drop":
                    return self.connection.close()
                seen["followed"] = self.path == "/next"
                self.send_response(302)
                self.send_header("Location", "/next")
                self.end_headers()
            def log_message(self, *args):
                pass
        with HTTPServer(("127.0.0.1", 0), Handler) as server, tempfile.TemporaryFile() as file:
            Thread(target=server.serve_forever, kwargs=dict(poll_interval=.02), daemon=True).start()
            base = f"http://127.0.0.1:{server.server_port}"
            file.write(b"x"*100)
            file.seek(40)
            status, headers, _ = wire.call("PUT", base, {"Content-Length": "60", "Content-Range": "bytes 40-99/100"}, file)
            self.assertEqual((status, headers["Range"], len(seen["body"]), seen["range"]), (308, "bytes=0-41", 60, "bytes 40-99/100"))
            self.assertEqual(wire.call("GET", base)[0], 302)
            self.assertFalse(seen["followed"])
            with self.assertRaises(wire.Lost):
                wire.call("GET", base + "/drop")
            server.shutdown()
        with self.assertRaises(ValueError):
            wire.call("GET", "http://example.com")

    def test_google_sign_in_checks_the_state_and_keeps_the_key_off_disk(self):
        kept, asked = {}, {}
        def browser(url):
            asked.update({k: v[0] for k, v in parse_qs(urlsplit(url).query).items()})
            def visit():
                for code, state in (("planted", "wrong"), ("one-time", asked["state"])):
                    try:
                        urlopen(f"{asked['redirect_uri']}/?code={code}&state={state}", timeout=5).read()
                    except OSError:
                        pass
            Thread(target=visit, daemon=True).start()
        def form(url, **fields):
            asked["form"] = fields
            return dict(access_token="token", refresh_token="refresh", scope=accounts.SCOPES)
        with tempfile.TemporaryDirectory() as tmp, patch.object(accounts, "_form", form), patch.object(accounts, "keep", kept.__setitem__):
            client = Path(tmp)/"client.json"
            client.write_text(json.dumps(dict(installed=dict(client_id="id", client_secret="secret"))))
            self.assertEqual(accounts.google_sign_in(client, browser, 10), "token")
            client.write_text(json.dumps(dict(web={})))
            with self.assertRaisesRegex(ValueError, "Desktop app"):
                accounts.google_sign_in(client, browser, 1)
        proof = base64.urlsafe_b64encode(hashlib.sha256(asked["form"]["code_verifier"].encode()).digest()).rstrip(b"=").decode()
        self.assertEqual((asked["code_challenge"], asked["code_challenge_method"]), (proof, "S256"))
        self.assertEqual((asked["form"]["code"], json.loads(kept["youtube"])["refresh"]), ("one-time", "refresh"))


if __name__ == "__main__":
    unittest.main()
