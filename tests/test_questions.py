from datetime import date, datetime, timezone
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scout.model import DiscoveryError
from studio import questions


DAY = date(2026, 12, 28)


def item(ident=1, day=27, month=12, **changes):
    stamp = int(datetime(2026, month, day, 12, tzinfo=timezone.utc).timestamp())
    return dict(dict(question_id=ident, title="Why does he &quot;wave&quot;?", tags=["plot-explanation", "a-film"],
                     body="<p>He waves <b>twice</b> &amp; leaves.</p>", view_count=5, creation_date=stamp,
                     link=f"https://movies.stackexchange.com/questions/{ident}/x"), **changes)


def page(*items, **extra):
    return BytesIO(json.dumps(dict(items=items, **extra)).encode())


@patch("studio.questions.network.request")
class QuestionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def test_cleans_text_and_drops_unusable_rows(self, request):
        request.return_value = page(
            item(1), item(2, tags=["identify-this-movie"]), item(3, link="https://example.org/3"),
            item(4, link="http://movies.stackexchange.com/4"), item(5, day=1), item(6, title=""), {"title": "x"})
        leads = questions.recent(DAY, self.folder)
        self.assertEqual([x["lead_id"] for x in leads], ["q-1"])
        self.assertEqual((leads[0]["title"], leads[0]["text"]), ('Why does he "wave"?', "He waves twice & leaves."))

    def test_saved_pages_are_reused_and_work_offline(self, request):
        with self.assertRaisesRegex(ValueError, "Run online first"):
            questions.recent(DAY, self.folder, offline=True)
        request.return_value = page(item())
        first = questions.recent(DAY, self.folder)
        self.assertEqual(questions.recent(DAY, self.folder), first)
        self.assertEqual(questions.recent(DAY, self.folder, offline=True), first)
        self.assertEqual(request.call_count, 1)

    def test_failures_stay_private_and_are_not_saved(self, request):
        for failure in (DiscoveryError("internal hostname"), OSError("disk")):
            request.side_effect = failure
            with self.assertRaises(ValueError) as result:
                questions.recent(DAY, self.folder)
            self.assertEqual(str(result.exception), questions.FAILED)
        request.side_effect = None
        for body in (b"{", b"[]", b'{"items": 3}', b"x" * (questions.LIMIT + 1)):
            request.return_value = BytesIO(body)
            with self.assertRaises(ValueError):
                questions.recent(DAY, self.folder)
        self.assertFalse(list(self.folder.iterdir()))

    @patch("studio.questions.time.sleep")
    def test_provider_backoff_is_respected(self, sleep, request):
        request.return_value = page(item(), backoff=12)
        questions.recent(DAY, self.folder)
        sleep.assert_called_once_with(12)

    def test_older_questions_rotate_daily_and_exclude_recent_ones(self, request):
        rows = [item(i, day=1, month=6) for i in range(25)] + [item(99, day=20)]
        request.side_effect = lambda *a, **k: page(*rows)
        days = [[x["lead_id"] for x in questions.catalogue(date(2026, 12, d), self.folder)] for d in (26, 27, 28)]
        self.assertEqual([len(d) for d in days], [10, 10, 10])
        self.assertFalse(set(days[0]) & set(days[1]))
        self.assertNotIn("q-99", sum(days, []))
        self.assertEqual(days[2], [x["lead_id"] for x in questions.catalogue(DAY, self.folder)])
