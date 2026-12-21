"""The list of our videos for the daily check: at most 50 ids in one request.

12/05: the channel reached 51 videos. The check asked the API for all of them in one request, got no video back,
and printed "FOUND 0 of 51" with no video line and no reason. The day before, with 50 videos, it printed 50.
"""

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from storyvideo import youtube

TOO_MANY = "too many ids in one request"
NO_QUOTA = "The request cannot be completed because you have exceeded your quota."


def item(vid: str, title: str = "A title #shorts", details: dict | None = None, **status) -> dict:
    st = {"privacyStatus": "public", "uploadStatus": "processed", "madeForKids": False}
    st.update(status)
    return {"id": vid, "snippet": {"channelId": "UC1", "title": title}, "status": st,
            "contentDetails": {"duration": "PT43S", "contentRating": {}, **(details or {})}}


class Api:
    """Stands in for videos.list. It gives no video for more than 50 ids in one request, as on 12/05.
    `fail`: the number of the request that fails with a quota error (1 = the first)."""

    def __init__(self, fail: int = 0):
        self.asked: list[list[str]] = []
        self.fail = fail

    def get(self, url, headers=None, timeout=None, params=None):
        ids = params["id"].split(",")
        self.asked.append(ids)
        r = mock.Mock()
        if len(ids) > 50:
            r.status_code, body = 400, {"error": {"code": 400, "message": TOO_MANY}}
        elif len(self.asked) == self.fail:
            r.status_code, body = 403, {"error": {"code": 403, "message": NO_QUOTA}}
        else:
            r.status_code, body = 200, {"items": [item(i) for i in ids]}
        r.json.return_value = body
        return r


def ids(n: int) -> list[str]:
    return [f"video{i:03d}" for i in range(n)]


class DetailsTest(unittest.TestCase):
    def details(self, n: int, api: Api):
        with mock.patch.object(youtube.requests, "get", side_effect=api.get), \
                mock.patch.object(youtube, "access_token", return_value="token"):
            return youtube.video_details(ids(n))

    def test_51_videos_are_asked_for_in_two_requests(self):
        api = Api()
        items, error = self.details(51, api)
        self.assertEqual([len(a) for a in api.asked], [50, 1])
        self.assertEqual([v["id"] for v in items], ids(51))      # every video, in the order of the history
        self.assertEqual(error, "")

    def test_50_videos_are_still_one_request(self):
        api = Api()
        items, error = self.details(50, api)
        self.assertEqual([len(a) for a in api.asked], [50])
        self.assertEqual(len(items), 50)

    def test_120_videos_are_three_requests(self):
        api = Api()
        items, _ = self.details(120, api)
        self.assertEqual([len(a) for a in api.asked], [50, 50, 20])
        self.assertEqual(len(items), 120)

    def test_no_videos_no_request(self):
        api = Api()
        self.assertEqual(self.details(0, api), ([], ""))
        self.assertEqual(api.asked, [])

    def test_a_failed_request_is_reported_and_the_other_videos_are_still_listed(self):
        api = Api(fail=1)
        items, error = self.details(51, api)
        self.assertEqual([v["id"] for v in items], ids(51)[50:])
        self.assertIn("HTTP 403", error)
        self.assertIn("exceeded your quota", error)

    def test_an_answer_that_is_not_json_is_reported_too(self):
        def broken(url, headers=None, timeout=None, params=None):
            r = mock.Mock(status_code=502)
            r.json.side_effect = ValueError("not json")
            return r
        with mock.patch.object(youtube.requests, "get", side_effect=broken), \
                mock.patch.object(youtube, "access_token", return_value="token"):
            items, error = youtube.video_details(ids(3))
        self.assertEqual((items, error), ([], "HTTP 502"))


class LineTest(unittest.TestCase):
    def test_the_line_is_the_one_the_daily_check_reads(self):
        line = youtube.video_line(item("XFg7v9yarBM", "Why Skyscrapers Have Giant Steel Balls #shorts"))
        self.assertEqual(line, "VIDEO XFg7v9yarBM UC1 public processed  Why Skyscrapers Have Giant Steel Balls "
                               "#shorts | kids: False | rating: {} | region: {} | synthetic: None | dur: PT43S")

    def test_an_age_rating_a_blocked_region_and_a_rejection_show_in_the_line(self):
        v = item("abc", details={"contentRating": {"ytRating": "ytAgeRestricted"},
                                 "regionRestriction": {"blocked": ["DE"]}},
                 uploadStatus="rejected", rejectionReason="copyright", privacyStatus="private")
        line = youtube.video_line(v)
        self.assertIn("private rejected copyright A title", line)
        self.assertIn('rating: {"ytRating": "ytAgeRestricted"}', line)
        self.assertIn('region: {"blocked": ["DE"]}', line)


class CommandTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cwd = os.getcwd()
        os.chdir(self.tmp.name)
        Path("channel").mkdir()
        history = [{"date": "d", "video_id": v} for v in ids(51)] + [{"date": "not uploaded"}]
        Path("channel/history.json").write_text(json.dumps(history), encoding="utf-8")

    def tearDown(self):
        os.chdir(self.cwd)
        self.tmp.cleanup()

    def run_command(self, api: Api):
        with mock.patch.object(youtube.requests, "get", side_effect=api.get), \
                mock.patch.object(youtube, "access_token", return_value="token"), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            code = youtube.main(["videos"])
        return code, out.getvalue().splitlines()

    def test_with_51_videos_every_one_is_listed(self):
        code, lines = self.run_command(Api())
        self.assertEqual(code, 0)
        self.assertEqual(len([x for x in lines if x.startswith("VIDEO ")]), 51)
        self.assertEqual(lines[-1], "FOUND 51 of 51")

    def test_a_failure_of_the_api_is_on_the_found_line_and_fails_the_step(self):
        code, lines = self.run_command(Api(fail=2))
        self.assertEqual(code, 1)
        self.assertEqual(len([x for x in lines if x.startswith("VIDEO ")]), 50)
        self.assertEqual(lines[-1], f"FOUND 50 of 51 | YouTube API error: HTTP 403 {NO_QUOTA}")


class WorkflowTest(unittest.TestCase):
    def test_the_check_workflow_lists_the_videos_with_the_command(self):
        text = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "yt-check.yml").read_text(
            encoding="utf-8")
        self.assertIn("python -m storyvideo.youtube check", text)
        self.assertIn("python -m storyvideo.youtube videos", text)
        self.assertNotIn('"id": ids', text)              # the one request for every id is gone


if __name__ == "__main__":
    unittest.main()
