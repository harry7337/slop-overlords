"""Read results and popular titles from pretend services. No account, key or network."""
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from analytics import results, trends
from distribution import accounts, deliver, wire

NOW = datetime(2026, 12, 30, 18, tzinfo=timezone.utc)
SHELF = {"Paper Kites": dict(names={"S00E01": "The First Kite (2001)"}), "The Crew": dict(names={"S01E01": "S01E01"})}


def reply(status=200, headers=None, **data):
    return status, headers or {}, json.dumps(data).encode()


class ResultsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.home, self.store = self.root/"publisher", self.root/"analytics"/"results.sqlite3"
        (self.home/"deliveries").mkdir(parents=True)
        (self.home/"accounts.json").write_text(json.dumps(dict(youtube=dict(id="UC", name="x"), tiktok=dict(id="ch", name="x", organization_id="org"))))
        self.counts, self.nodes, self.asked, self.trouble = {}, [], [], {}
        for change in (patch.object(deliver, "HOME", self.home), patch.object(wire, "call", self.call),
                       patch.object(accounts, "google_token", lambda: "token"), patch.object(accounts, "fetch", lambda name: "key")):
            change.start()
            self.addCleanup(change.stop)

    def post(self, ident, place="youtube", hours=2, work="Paper Kites and the Long Winter", state="published", **run):
        """One delivery with its Crafter run and render record beside it."""
        folder = self.root/"runs"/ident
        (folder/"cuts").mkdir(parents=True)
        if work:
            (folder/"input.json").write_text(json.dumps(dict(topic=f"About {ident}", work=work)))
            (folder/"run.json").write_text(json.dumps(run))
        (folder/"cuts"/f"{place}.json").write_text(json.dumps(dict(render_sha256="sha", duration_ms=4000, scenes=[
            dict(start_ms=0, end_ms=1000, original=True), dict(start_ms=1000, end_ms=4000, original=False)])))
        (self.home/"deliveries"/f"{ident}-{place}.json").write_text(json.dumps(dict(
            story=f"{ident} · {place}", destination=place, state=state, platform_post_id=ident, provider_post_id="p-"+ident, render_sha256="sha",
            published_at=(NOW-timedelta(hours=hours)).isoformat(), manifest=dict(private_ref=str(folder/"cuts"/f"{place}.mp4")))))

    def call(self, method, url, headers=None, body=None, timeout=60):
        self.asked.append((method, url, headers, body))
        self.assertLessEqual(timeout, 15)
        place = "tiktok" if "buffer" in url else "youtube"
        if place in self.trouble:
            if isinstance(self.trouble[place], Exception):
                raise self.trouble[place]
            return self.trouble[place]
        if place == "youtube":
            wanted = parse_qs(urlsplit(url).query)["id"][0].split(",")
            return reply(items=[dict(id=i, statistics=dict(viewCount=str(self.counts[i]), likeCount="2")) for i in wanted if i in self.counts])
        page = int(json.loads(body)["variables"]["after"] or 0)
        return reply(data=dict(posts=dict(edges=[dict(node=n) for n in self.nodes[page:page+2]],
                                          pageInfo=dict(hasNextPage=page+2 < len(self.nodes), endCursor=str(page+2)))))

    def node(self, ident, views, hours, measured=1):
        sent = NOW-timedelta(hours=hours)
        self.nodes.append(dict(id="p-"+ident, sentAt=sent.isoformat(), metricsUpdatedAt=(sent+timedelta(hours=measured)).isoformat(),
                               metrics=[dict(type="views", value=views), dict(type="averageTimeWatched", value=4.5)]))

    def test_posts_know_their_title_and_how_much_original_sound_they_play(self):
        self.post("one", kind="old-and-new", sound="dialogue")
        self.post("two", work="The First Kite")
        self.post("three", work=None)
        self.post("four", state="failed")
        self.post("five", work="Somebody Else's Show")
        found = {p["platform_post_id"]: p for p in results.posts(SHELF, self.home)}
        self.assertEqual({k: p["title"] for k, p in found.items()}, dict(one="Paper Kites", two="Paper Kites", three="Animated stories", five="Somebody Else's Show"))
        self.assertEqual((found["one"]["original"], found["one"]["kind"], found["one"]["sound"], found["one"]["story"]), (25, "old-and-new", "dialogue", "one"))
        self.assertEqual((found["one"]["opens"], found["three"]["opens"]), ("the show", None))
        self.assertEqual((found["two"]["kind"], found["three"]["original"]), (None, None))
        path = self.root/"runs"/"one"/"cuts"/"youtube.json"
        path.write_text(json.dumps(dict(json.loads(path.read_text()), render_sha256="a later edit")))
        self.assertIsNone({p["platform_post_id"]: p for p in results.posts(SHELF, self.home)}["one"]["original"])

    def test_both_platforms_are_read_and_posts_are_put_in_their_order(self):
        for ident, views in (("low", 3), ("high", 90), ("none", 0)):
            self.post(ident)
            self.counts[ident] = views
        for ident, views, hours, measured in (("seen", 40, 30, 1), ("silent", 0, 30, 1), ("new", 0, 2, -0.1), ("best", 70, 30, 1)):
            self.post(ident, "tiktok", hours)
            self.node(ident, views, hours, measured)
        rows = results.posts(SHELF, self.home)
        self.assertEqual(results.refresh(rows, self.store, NOW), [])
        week = results.week(rows, self.store, NOW)
        self.assertEqual([(p["platform_post_id"], p["views"]) for p in week["youtube"]], [("high", 90), ("low", 3), ("none", 0)])
        self.assertEqual([(p["platform_post_id"], p["views"], p["status"]) for p in week["tiktok"]],
                         [("best", 70, "ok"), ("seen", 40, "ok"), ("silent", None, "unavailable"), ("new", None, "pending")])
        self.assertEqual(week["tiktok"][0]["average_seconds"], 4.5)
        self.assertEqual({k: [p["platform_post_id"] for p in v] for k, v in results.top(week).items()}, dict(youtube=["high", "low"], tiktok=["best", "seen"]))
        self.assertEqual(sum("buffer" in url for _, url, *_ in self.asked), 2)

    def test_a_failed_reading_keeps_the_last_one_and_says_so(self):
        self.post("one")
        self.post("clip", "tiktok", 30)
        self.counts["one"] = 12
        self.node("clip", 8, 30)
        rows = results.posts(SHELF, self.home)
        results.refresh(rows, self.store, NOW)
        for trouble, words in ((wire.Lost("No answer."), "No answer."), (reply(500), "It answered 500"), (reply(items=None), "not as expected")):
            self.trouble = dict(youtube=trouble)
            notes = results.refresh(rows, self.store, NOW+timedelta(hours=1))
            self.assertEqual(len(notes), 1)
            self.assertIn(words, notes[0])
            self.assertEqual(results.week(rows, self.store, NOW)["youtube"][0]["views"], 12)
        self.trouble = dict(youtube=reply(403, error=dict(message="Forbidden")), tiktok=wire.Lost("No answer."))
        self.assertEqual(len(results.refresh(rows, self.store, NOW+timedelta(days=1))), 2)
        week = results.week(rows, self.store, NOW+timedelta(days=1))
        self.assertEqual([(week[p][0]["views"], week[p][0]["status"]) for p in ("youtube", "tiktok")], [(12, "permission_denied"), (8, "request_failed")])

    def test_one_row_a_day_and_nothing_from_youtube_after_30_days_or_removal(self):
        self.post("kept")
        self.post("gone")
        self.counts = dict(kept=5, gone=6)
        rows = results.posts(SHELF, self.home)
        for hours in (0, 1, 24):
            results.refresh(rows, self.store, NOW+timedelta(hours=hours))
        def held():
            with sqlite3.connect(self.store) as db:
                return db.execute("SELECT platform_post_id, checkpoint, value, status FROM observations WHERE metric='views' ORDER BY 1, 2").fetchall()
        self.assertEqual(held(), [("gone", 0, 6, "ok"), ("gone", 1, 6, "ok"), ("kept", 0, 5, "ok"), ("kept", 1, 5, "ok")])
        del self.counts["gone"]
        results.refresh(rows, self.store, NOW+timedelta(hours=25))
        self.assertEqual(held(), [("gone", 1, None, "unavailable"), ("kept", 0, 5, "ok"), ("kept", 1, 5, "ok")])
        results.refresh(rows, self.store, NOW+timedelta(days=40))
        self.assertEqual(held(), [])

    def test_a_silent_tiktok_is_pointed_out(self):
        row = lambda views, hours, status="ok", work="x": dict(views=views, at=NOW-timedelta(hours=hours), status=status if views is None else "ok", work=work)
        silent = lambda hours, work="x": row(None, hours, "unavailable", work)
        self.assertIn("any of the newest 3 posts", results.quiet([silent(13), silent(14), silent(15), row(90, 40)], NOW))
        self.assertIn("4 of our 5 posts", results.quiet([row(90, 13), *(silent(20+n) for n in range(4))], NOW))
        self.assertIn("all 3 are film or TV", results.quiet([row(90, 13), *(silent(20+n) for n in range(3))], NOW))
        self.assertIn("all 3 are animated", results.quiet([row(90, 13), *(silent(20+n, None) for n in range(3))], NOW))
        self.assertEqual(results.quiet([silent(2), silent(3), silent(4), row(None, 20, "pending"), row(90, 40)], NOW), "")


class Web:
    """Wikipedia and YouTube, as far as the picker asks them."""
    def __init__(self):
        self.calls, self.trouble, self.ready = [], {}, "2026/12/28"
        self.about = {"Paper Kites": "Series of novels", "Paper Kites (TV series)": "2026 television series", "The Crew (TV series)": "American television series",
                      "The Crew": "Topics referred to by the same term", "Big Film": "2026 film by Ann Example", "Ann Example": "Film director (born 1980)", "Old Show": "Indian television series",
                      "XXX (film)": "2002 action film", "Kite Maker": "Character in Paper Kites", "List of films of 2026": "Film list", "Quiet Village": "Village in Wales"}
        self.views = {"Paper Kites": 10, "Paper Kites (TV series)": 10, "The Crew (TV series)": 50, "Big Film": 7, "Old Show": 100}
        self.shorts = {"Paper Kites": [("a", "Paper Kites old vs new", 50, []), ("b", "Unrelated", 900, []), ("c", "Best scene #paperkites", 70, []), ("d", "Paper Kites nsfw", 80, []), ("e", "Paper Kites old vs new", 40, [])],
                       "The Crew": [("f", "The Crew went fishing", 99, ["fun"]), ("g", "The Crew S1 best scene", 5, [])]}

    def call(self, method, url, headers=None, body=None, timeout=60):
        parts, q = urlsplit(url), {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        self.calls.append((parts.netloc, parts.path, q, headers))
        assert timeout <= 15 and method == "GET"
        if parts.netloc in self.trouble:
            return self.trouble[parts.netloc]
        if "/top" in parts.path:
            if not parts.path.endswith(self.ready):
                return reply(404)
            india = "/IN/" in parts.path
            names = ["Old_Show", "Big_Film", "XXX_(film)"] if india else ["Main_Page", "Ann_Example", "Big_Film", "Kite_Maker", "List_of_films_of_2026", "Quiet_Village"]
            rows = [dict(article=n, project="en.wikipedia") for n in names] + ([dict(article="कुछ", project="hi.wikipedia")] if india else [])
            return reply(items=[dict(articles=rows)])
        if parts.netloc == "en.wikipedia.org":
            names = q["titles"].split("|")
            pages = [dict(title=n, ns=0, description=self.about[n]) if n in self.about else dict(title=n, ns=0, missing=True) for n in names]
            if q["prop"] == "description":
                return reply(query=dict(redirects=[{"from": "The Crew (film series)", "to": "The Crew (TV series)"}], pages=pages))
            half, more = names[:2] if "pvicontinue" not in q else names[2:], "pvicontinue" not in q  # A long answer arrives in two parts.
            pages = [dict(p, **(dict(pageviews=self.days(p["title"])) if p["title"] in half else {})) for p in pages]
            return reply(**({"continue": dict(pvicontinue="x")} if more else {}), query=dict(pages=pages))
        if parts.path.endswith("/search"):
            return reply(items=[dict(id=dict(videoId=v[0])) for v in self.shorts[q["q"]]])
        if q.get("chart"):
            rows = [("PT50S", "The funniest film scene"), ("PT2H", "A whole film"), ("PT20S", "Dad jokes")]
            return reply(items=[dict(id=t, snippet=dict(title=t), statistics=dict(viewCount="9"), contentDetails=dict(duration=d)) for d, t in rows])
        return reply(items=[dict(id=i, snippet=dict(title=t, tags=tags), statistics=dict(viewCount=str(n))) for rows in self.shorts.values() for i, t, n, tags in rows if i in q["id"].split(",")])

    def days(self, name):
        """A month of steady reading, then three days at five times that for the new series. The newest day isn't ready."""
        usual, end = self.views[name], date(2026, 12, 28)
        days = {(end-timedelta(days=n)).isoformat(): usual*(5 if n < 3 and name == "Paper Kites (TV series)" else 1) for n in range(3 if name == "Big Film" else 33)}
        return {**days, "2026-12-29": None}


class TrendsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store, self.web = Path(temp.name)/"trends.json", Web()
        for change in (patch.object(wire, "call", self.web.call), patch.object(accounts, "google_token", lambda: "token"), patch.object(trends.time, "sleep", lambda s: None)):
            change.start()
            self.addCleanup(change.stop)

    def refresh(self, hours=0, titles=("Paper Kites", "The Crew")):
        return trends.refresh(titles, self.store, NOW+timedelta(hours=hours))

    def test_titles_are_measured_against_their_usual_level(self):
        found, notes = self.refresh()
        wiki = found["wikipedia"]
        self.assertEqual((notes, wiki["day"]), ([], "2026-12-28"))
        kites, crew = wiki["titles"]["Paper Kites"], wiki["titles"]["The Crew"]
        self.assertEqual((kites["now"], kites["usual"], kites["times"], kites["rising"], kites["also"]), (60, 20, 3.0, True, ["Kite Maker"]))
        self.assertEqual([p["page"] for p in kites["pages"]], ["Paper Kites (TV series)", "Paper Kites"])
        self.assertEqual((crew["now"], crew["times"], crew["rising"], len(crew["pages"])), (50, 1.0, False, 1))
        # People, lists, villages and adult pages are left out. A page without a history is new.
        self.assertEqual([(r["page"], r["times"], r["rising"], r["india"]) for r in wiki["elsewhere"]], [("Old Show", 1.0, False, True), ("Big Film", None, True, True)])

    def test_other_peoples_videos_are_listed_and_never_added_up(self):
        found, _ = self.refresh()
        self.assertEqual(found["shorts"]["titles"], {"Paper Kites": [dict(title="Best scene #paperkites", views=70), dict(title="Paper Kites old vs new", views=50)],
                                                     "The Crew": [dict(title="The Crew S1 best scene", views=5)]})
        self.assertEqual(found["chart"]["videos"], [dict(title="The funniest film scene", views=9)])

    def test_requests_say_nothing_about_the_creator(self):
        self.refresh()
        for host, _, _, headers in self.web.calls:
            self.assertEqual(headers, {"Authorization": "Bearer token"} if "googleapis" in host else {"User-Agent": "MediaScout/0.1 (personal film research)"})

    def test_a_recent_answer_is_reused_until_a_title_is_added(self):
        self.refresh()
        count = len(self.web.calls)
        self.refresh(3)
        self.assertEqual(len(self.web.calls), count)
        self.web.shorts["Night Bakery"] = []
        found, _ = self.refresh(3, ("Paper Kites", "The Crew", "Night Bakery"))
        self.assertIn("Night Bakery", found["shorts"]["titles"])
        count = len(self.web.calls)
        self.refresh(8)
        self.assertGreater(len(self.web.calls), count)

    def test_one_source_failing_leaves_the_others_and_its_own_last_answer(self):
        self.refresh()
        self.web.trouble["wikimedia.org"] = reply(429, {"Retry-After": "40"})
        self.web.calls.clear()
        found, notes = self.refresh(5)
        self.assertEqual(notes, ["Wikipedia didn't answer properly. It asked us to wait 40 seconds. These numbers are from 5 hours ago."])
        self.assertLessEqual(sum(host == "wikimedia.org" for host, *_ in self.web.calls), 2)  # It doesn't keep asking.
        self.assertEqual(found["wikipedia"]["titles"]["Paper Kites"]["now"], 60)
        self.assertEqual(found["shorts"]["at"], (NOW+timedelta(hours=5)).isoformat())
        self.web.trouble["www.googleapis.com"] = reply(500)
        found, notes = self.refresh(31*24)
        self.assertEqual((found, len(notes)), ({}, 3))  # Nothing older than 30 days is kept.
        self.assertTrue(all("nothing saved" in n for n in notes))

    def test_a_missing_sign_in_only_affects_youtube(self):
        with patch.object(accounts, "google_token", side_effect=ValueError("Connect YouTube first.")):
            found, notes = self.refresh()
        self.assertEqual((list(found), notes), (["wikipedia"], ["YouTube's lists are not up to date. Connect YouTube first."]))


if __name__ == "__main__":
    unittest.main()
