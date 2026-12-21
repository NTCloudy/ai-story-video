"""Word timings for the English captions: every spoken word gets its own entry and keeps its punctuation.

BORDER, NOBODY and the Lake Nyos and methane sentences are narration from real Shorts (2026-11-19, 11-21 and
12-03). Their word lists are read from `render.json` of each release, which keeps the words as Edge returned
them from the point where the old code lost its place. The other sentences are made up for the test.
"""

import unittest

from storyvideo import render, tts
from storyvideo.subtitles import build_cues_en


def timed(words: list[str], step: float = 0.4) -> list[tuple[float, float, str]]:
    """Give each spoken word a slot of `step` seconds with a short gap after it, like Edge does."""
    return [(round(i * step, 3), round(i * step + step - 0.05, 3), w) for i, w in enumerate(words)]


def texts(words: list[tuple[float, float, str]]) -> list[str]:
    return [w for _, _, w in words]


BORDER = ("In 1899, Britain drew a straight border along latitude 22 north. "
          "But in 1902, they drew a separate administrative boundary for local tribes.")
BORDER_SPOKEN = ["In 1899", "Britain", "drew", "a", "straight", "border", "along", "latitude", "22", "north",
                 "But", "in 1902", "they", "drew", "a", "separate", "administrative", "boundary", "for", "local",
                 "tribes"]

NOBODY = ("So Bir Tawil remains a true terra nullius, or nobody's land\u2014habitable, "
          "yet rejected by both nations! Follow for more world mysteries.")
# `render.json` has "land—habitable," as the 11th word and "habitable" as the 12th: the old code gave the whole
# piece of text to the spoken word "land".
NOBODY_SPOKEN = ["So", "Bir", "Tawil", "remains", "a", "true", "terra", "nullius", "or", "nobody's", "land",
                 "habitable", "yet", "rejected", "by", "both", "nations", "Follow", "for", "more", "world",
                 "mysteries"]


class OneBoundaryForTwoWordsTest(unittest.TestCase):
    """Edge sometimes returns a number together with the word next to it: "In 1899", "179 degrees"."""

    def test_a_year_and_the_word_before_it_become_two_words(self):
        out = texts(tts._attach_punct(BORDER, timed(BORDER_SPOKEN)))
        self.assertEqual(out, BORDER.split())

    def test_the_two_words_share_the_time_of_the_boundary(self):
        out = tts._attach_punct("In 1899, Britain drew a line.",
                                [(0.10, 0.90, "In 1899"), (1.00, 1.40, "Britain"), (1.45, 1.70, "drew"),
                                 (1.75, 1.80, "a"), (1.85, 2.20, "line")])
        (s1, e1, w1), (s2, e2, w2) = out[0], out[1]
        self.assertEqual((w1, w2), ("In", "1899,"))
        self.assertAlmostEqual(s1, 0.10)
        self.assertAlmostEqual(e2, 0.90)
        self.assertAlmostEqual(e1, s2)
        self.assertLess(s1, e1)
        self.assertLess(e1 - s1, (e2 - s2) / 3)   # "in" is short to say, "eighteen ninety-nine" is long
        starts = [s for s, _, _ in out]
        self.assertEqual(starts, sorted(starts))

    def test_a_number_takes_more_of_the_time_than_a_word_of_the_same_length(self):
        out = tts._attach_punct("It is minus 179 degrees there.",
                                [(0.0, 0.2, "It"), (0.2, 0.4, "is"), (0.4, 0.8, "minus"), (0.8, 2.4, "179 degrees"),
                                 (2.4, 2.8, "there")])
        (s1, e1, w1), (s2, e2, w2) = out[3], out[4]
        self.assertEqual((w1, w2), ("179", "degrees"))
        self.assertGreater(e1 - s1, e2 - s2)      # "one hundred seventy-nine" against "degrees"
        self.assertAlmostEqual(s1, 0.8)
        self.assertAlmostEqual(e2, 2.4)
        self.assertAlmostEqual(e1, s2)

    def test_a_number_and_the_word_after_it_become_two_words(self):
        text = "Below you lie vast dark lakes and seas of liquid methane and ethane at minus 179 degrees Celsius."
        spoken = ["Below", "you", "lie", "vast", "dark", "lakes", "and", "seas", "of", "liquid", "methane", "and",
                  "ethane", "at", "minus", "179 degrees", "Celsius"]
        self.assertEqual(texts(tts._attach_punct(text, timed(spoken))), text.split())

    def test_a_year_at_the_start_keeps_the_punctuation_of_the_whole_scene(self):
        text = "In 1986 at Lake Nyos, a massive CO2 cloud rushed out at nearly 100 kilometers per hour!"
        spoken = ["In 1986", "at", "Lake", "Nyos", "a", "massive", "CO2", "cloud", "rushed", "out", "at", "nearly",
                  "100", "kilometers", "per", "hour"]
        out = texts(tts._attach_punct(text, timed(spoken)))
        self.assertEqual(out, text.split())
        self.assertIn("Nyos,", out)
        self.assertEqual(out[-1], "hour!")

    def test_captions_show_the_year_as_its_own_word_and_break_at_the_sentence_end(self):
        cues = [c for _, _, c in build_cues_en(tts._attach_punct(BORDER, timed(BORDER_SPOKEN)))]
        joined = " | ".join(cues)
        self.assertNotIn("IN1899", joined)
        self.assertNotIn("IN1902", joined)
        self.assertEqual(cues[0], "IN 1899")            # the comma after the year ends the caption
        self.assertTrue(any(c.endswith("NORTH") for c in cues), joined)
        self.assertTrue(any(c.startswith("BUT") for c in cues), joined)
        self.assertEqual(cues[-1].split()[-1], "TRIBES")


class DashBetweenTwoWordsTest(unittest.TestCase):
    """ "land—habitable" is one piece of text and two spoken words."""

    def test_each_word_gets_its_own_entry_and_nothing_is_repeated(self):
        out = texts(tts._attach_punct(NOBODY, timed(NOBODY_SPOKEN)))
        self.assertEqual(len(out), len(NOBODY_SPOKEN))
        self.assertEqual(out[10:13], ["land\u2014", "habitable,", "yet"])

    def test_the_words_after_the_dash_keep_their_punctuation(self):
        out = texts(tts._attach_punct(NOBODY, timed(NOBODY_SPOKEN)))
        self.assertEqual(out[16], "nations!")
        self.assertEqual(out[-1], "mysteries.")

    def test_captions_do_not_glue_or_repeat_the_two_words(self):
        cues = [c for _, _, c in build_cues_en(tts._attach_punct(NOBODY, timed(NOBODY_SPOKEN)))]
        joined = " ".join(cues)
        self.assertNotIn("LANDHABITABLE", joined)
        self.assertEqual(joined.split().count("HABITABLE"), 1)
        self.assertEqual(joined.split().count("LAND"), 1)
        self.assertTrue(any(c.endswith("NATIONS") for c in cues), cues)
        self.assertTrue(any(c.startswith("FOLLOW") for c in cues), cues)

    def test_an_en_dash_between_two_words_works_the_same(self):
        out = texts(tts._attach_punct("It is cold\u2013dry air, mostly.", timed(["It", "is", "cold", "dry", "air",
                                                                                 "mostly"])))
        self.assertEqual(out, ["It", "is", "cold\u2013", "dry", "air,", "mostly."])

    def test_a_dash_with_spaces_is_skipped_as_before(self):
        out = texts(tts._attach_punct("Nobody's land \u2014 habitable, yet empty.",
                                      timed(["Nobody's", "land", "habitable", "yet", "empty"])))
        self.assertEqual(out, ["Nobody's", "land", "habitable,", "yet", "empty."])


class KeepsItsPlaceTest(unittest.TestCase):
    def test_a_spoken_word_that_is_not_in_the_text_does_not_cost_the_later_punctuation(self):
        out = texts(tts._attach_punct("Alpha beta. Gamma delta.", timed(["Alpha", "um", "beta", "Gamma", "delta"])))
        self.assertEqual(out, ["Alpha", "um", "beta.", "Gamma", "delta."])

    def test_a_plain_sentence_is_unchanged(self):
        text = "Elemental gallium has a low melting point of twenty-nine point seven six degrees Celsius, " \
               "liquifying easily from human warmth."
        spoken = [w.strip(".,") for w in text.split()]
        self.assertEqual(texts(tts._attach_punct(text, timed(spoken))), text.split())

    def test_times_of_ordinary_words_are_untouched(self):
        words = [(0.0, 0.31, "Why"), (0.33, 0.52, "does"), (0.55, 0.61, "no"), (0.64, 1.02, "country")]
        out = tts._attach_punct("Why does no country?", words)
        self.assertEqual([(s, e) for s, e, _ in out], [(s, e) for s, e, _ in words])
        self.assertEqual(texts(out), ["Why", "does", "no", "country?"])

    def test_no_words_gives_no_words(self):
        self.assertEqual(tts._attach_punct("Anything at all.", []), [])


class HighlightStillMatchesTest(unittest.TestCase):
    """The yellow word of each caption is found by matching the caption's words with these entries."""

    def setUp(self):
        render.configure("short")

    def tearDown(self):
        render.configure("landscape")

    def test_every_caption_of_both_scenes_finds_its_words(self):
        for text, spoken in ((BORDER, BORDER_SPOKEN), (NOBODY, NOBODY_SPOKEN)):
            words = tts._attach_punct(text, timed(spoken))
            slots = render.word_slots([(0.0, words)])
            self.assertEqual(len(slots), len(words))
            j = 0
            for a, b, cue in build_cues_en(words):
                events, j = render.highlight_events(a + render.LEAD, b + render.LEAD, cue, slots, j)
                self.assertEqual(len(events), len(cue.split()), cue)
            self.assertEqual(j, len(slots))

    def test_the_picture_can_switch_on_a_year(self):
        words = tts._attach_punct(BORDER, timed(BORDER_SPOKEN))
        year = next(s for s, _, w in words if w == "1902,")
        dur = render.LEAD + words[-1][1] + render.TAIL
        cuts = render.shot_cuts(2, dur, words, "1902")
        self.assertEqual(len(cuts), 3)
        self.assertAlmostEqual(cuts[1], render.LEAD + year)


if __name__ == "__main__":
    unittest.main()
