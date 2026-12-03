"""`focus_themes`: the channel only makes Shorts in the themes most people watch.

Both kinds of pick (a theme that is hot on YouTube now, and one of our own best themes) stay inside the list.
"""

import argparse
import contextlib
import io
import os
import random
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

from storyvideo import daily, shorts

# Hot on YouTube right now, best first (the shape `label_themes` returns).
HOT = [{"theme": "Money & Economics", "count": 2, "median_views": 11_000_000, "examples": ["m (1 views)"]},
       {"theme": "Animals", "count": 12, "median_views": 5_000_000, "examples": ["a (1 views)"]},
       {"theme": "Chemistry & Materials", "count": 2, "median_views": 4_700_000, "examples": ["c (1 views)"]},
       {"theme": "Space", "count": 7, "median_views": 2_400_000, "examples": ["s (1 views)"]},
       {"theme": "History", "count": 9, "median_views": 2_000_000, "examples": ["h (1 views)"]}]
FOCUS = ["Animals", "Space", "History"]

# Our own Shorts: Food Facts did best, then Space, then Animals.
OURS = [{"date": "2026-11-01", "series": "Food Facts", "views": 5000, "title": "F", "mode": "trend"},
        {"date": "2026-11-02", "series": "Space", "views": 900, "title": "S", "mode": "trend"},
        {"date": "2026-11-03", "series": "Animals", "views": 400, "title": "A", "mode": "trend"},
        {"date": "2026-11-04", "series": "Money & Economics", "views": 20, "title": "M", "mode": "trend"}]


def pick(history, themes=HOT, focus=None, proven_per_week=0, cooldown=7, exclude=None, today="2026-11-20"):
    """Runs pick_topic with the two proposers mocked. Returns (topic, in-theme proposer, free proposer, log)."""
    def in_theme(history, theme, rejected):
        return {"topic": f"A question about {theme['theme']}?", "concept": "some subject", "series": theme["theme"]}

    def free(history, series, rejected, trends, mode):
        return {"topic": "A free question?", "concept": "free subject", "series": "Free"}

    with mock.patch.object(shorts, "_propose_in_theme", side_effect=in_theme) as a, \
            mock.patch.object(shorts, "_propose_topic", side_effect=free) as b, \
            mock.patch.object(shorts, "find_duplicate", return_value=""), \
            contextlib.redirect_stdout(io.StringIO()) as log:
        t = shorts.pick_topic(history, ["Old Series"], themes=themes, proven_per_week=proven_per_week,
                              cooldown=cooldown, exclude=exclude, focus=focus, today=today)
    return t, a, b, log.getvalue()


class TrendPickTest(unittest.TestCase):
    def test_a_hot_theme_outside_the_list_is_never_picked(self):
        random.seed(7)
        picked = {pick([], focus=FOCUS)[0]["series"] for _ in range(200)}
        self.assertEqual(picked, set(FOCUS))        # Money and Chemistry are hot, and never used

    def test_without_the_list_every_hot_theme_can_be_picked(self):
        random.seed(7)
        picked = {pick([])[0]["series"] for _ in range(300)}
        self.assertEqual(picked, {t["theme"] for t in HOT})

    def test_the_pick_is_still_a_trend_pick_and_says_so(self):
        t, in_theme, free, log = pick([], focus=FOCUS)
        self.assertEqual(t["mode"], "trend")
        self.assertEqual(free.call_count, 0)
        self.assertIn("3 個", log)                   # the log says how many focus themes there are

    def test_a_theme_used_this_week_waits_as_before(self):
        random.seed(1)
        history = [{"series": "Animals"}, {"series": "Space"}]
        for _ in range(30):
            self.assertEqual(pick(history, focus=FOCUS)[0]["series"], "History")

    def test_when_every_focus_theme_was_used_lately_the_oldest_one_comes_back(self):
        history = [{"series": "History"}, {"series": "Space"}, {"series": "Animals"}]   # newest last
        for seed in range(20):
            random.seed(seed)
            t, in_theme, free, _ = pick(history, focus=FOCUS)
            self.assertEqual(t["series"], "History")
            self.assertEqual(t["mode"], "trend")
            self.assertEqual(free.call_count, 0)     # it does not leave the list for a free pick

    def test_the_only_hot_focus_theme_is_used_even_if_it_was_yesterdays(self):
        t, _, free, _ = pick([{"series": "Animals"}], themes=HOT[:3], focus=FOCUS)
        self.assertEqual(t["series"], "Animals")
        self.assertEqual(free.call_count, 0)

    def test_without_the_list_a_used_up_week_still_falls_back_to_the_free_pick(self):
        history = [{"series": t["theme"]} for t in HOT]
        t, in_theme, free, _ = pick(history)
        self.assertEqual(in_theme.call_count, 0)
        self.assertEqual(free.call_args.args[1], ["Old Series"])
        self.assertIn(t["mode"], ("exploit", "explore"))

    def test_no_focus_theme_is_hot_then_the_list_itself_is_the_choice(self):
        t, in_theme, free, _ = pick([], themes=[HOT[0], HOT[2]], focus=FOCUS)
        self.assertEqual(in_theme.call_count, 0)
        self.assertEqual(free.call_args.args[1], FOCUS)       # not the old series list
        self.assertEqual(free.call_args.args[4], "exploit")   # never "explore", which may go anywhere
        self.assertEqual(t["mode"], "exploit")

    def test_a_dropped_topic_moves_the_pick_to_another_focus_theme(self):
        random.seed(3)
        dropped = [{"topic": "x", "concept": "y", "series": "Animals"}]
        picked = {pick([], focus=FOCUS, exclude=dropped)[0]["series"] for _ in range(100)}
        self.assertEqual(picked, {"Space", "History"})


class ProvenPickTest(unittest.TestCase):
    def test_our_best_theme_outside_the_list_is_not_used(self):
        random.seed(5)
        picked = set()
        for _ in range(100):
            t, in_theme, _, _ = pick(OURS, focus=FOCUS, proven_per_week=2)
            self.assertEqual(t["mode"], "proven")
            picked.add(t["series"])
        self.assertEqual(picked, {"Space", "Animals"})         # Food Facts has the most views, and is not used

    def test_without_the_list_our_best_theme_is_used(self):
        random.seed(5)
        picked = {pick(OURS, proven_per_week=2)[0]["series"] for _ in range(100)}
        self.assertIn("Food Facts", picked)

    def test_ranking_counts_only_the_allowed_themes(self):
        best = shorts.proven_themes(OURS, "2026-11-20", allowed=["Animals", "Money & Economics"])
        self.assertEqual([t["theme"] for t in best], ["Animals", "Money & Economics"])
        self.assertEqual([t["theme"] for t in shorts.proven_themes(OURS, "2026-11-20")][0], "Food Facts")

    def test_old_series_names_count_as_their_theme(self):
        history = [{"date": "2026-10-16", "series": "What If", "views": 800, "title": "W"},
                   {"date": "2026-10-19", "series": "Scary Science", "views": 1000, "title": "D"}]
        best = shorts.proven_themes(history, "2026-11-20", allowed=["Physics & What-Ifs"])
        self.assertEqual([t["theme"] for t in best], ["Physics & What-Ifs"])

    def test_no_shorts_of_ours_in_the_list_gives_a_trend_pick(self):
        t, _, _, _ = pick(OURS[:1], focus=FOCUS, proven_per_week=2)   # only Food Facts so far
        self.assertEqual(t["mode"], "trend")
        self.assertIn(t["series"], FOCUS)


class FocusListTest(unittest.TestCase):
    def _list(self, names):
        with contextlib.redirect_stdout(io.StringIO()) as log:
            return shorts.focus_list(names), log.getvalue()

    def test_known_names_are_kept_in_order_without_repeats(self):
        got, log = self._list(["Space", " Animals ", "Space"])
        self.assertEqual(got, ["Space", "Animals"])
        self.assertEqual(log, "")

    def test_a_name_that_is_not_a_theme_is_reported_and_left_out(self):
        got, log = self._list(["Space", "Spase", "animals"])
        self.assertEqual(got, ["Space"])
        self.assertIn("::warning", log)
        self.assertIn("Spase", log)
        self.assertIn("animals", log)

    def test_nothing_means_no_limit(self):
        for empty in (None, [], "", [""]):
            self.assertEqual(self._list(empty)[0], [])

    def test_one_line_with_commas_also_works(self):
        self.assertEqual(self._list("Space, Animals")[0], ["Space", "Animals"])


class SettingsTest(unittest.TestCase):
    """The list in channel/channel.yaml, and how make_short hands it to pick_topic."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cwd = os.getcwd()
        os.chdir(self.tmp.name)
        Path("out").mkdir()

    def tearDown(self):
        os.chdir(self.cwd)
        self.tmp.cleanup()

    def _picked_with(self, cfg):
        args = argparse.Namespace(topic="", concept="", force=False, no_upload=True, dry_run=True)
        with mock.patch.object(daily, "load_trends", return_value=([], HOT)), \
                mock.patch.object(shorts, "pick_topic", side_effect=RuntimeError("stop here")) as picker, \
                contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(RuntimeError):
                daily.make_short(args, cfg, [], [], "2026-11-25", Path("out"), False)
        return picker.call_args.kwargs

    def test_the_list_in_the_settings_reaches_the_picker(self):
        kwargs = self._picked_with({"focus_themes": ["Space", "Animals", "Nope"]})
        self.assertEqual(kwargs["focus"], ["Space", "Animals"])
        self.assertEqual(kwargs["themes"], HOT)

    def test_no_list_in_the_settings_means_no_limit(self):
        self.assertEqual(self._picked_with({})["focus"], [])

    def test_series_mode_is_not_limited_by_the_list(self):
        kwargs = self._picked_with({"topic_mode": "series", "focus_themes": ["Space"]})
        self.assertEqual(kwargs["focus"], [])
        self.assertIsNone(kwargs["themes"])

    def test_every_name_in_the_shipped_settings_is_a_real_theme(self):
        path = Path(__file__).resolve().parents[1] / "channel" / "channel.yaml"
        names = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("focus_themes") or []
        self.assertEqual([n for n in names if n not in shorts.THEMES], [])
        self.assertEqual(len(names), len(set(names)))


if __name__ == "__main__":
    unittest.main()
