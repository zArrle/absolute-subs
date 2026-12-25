"""A new version's texts are taken from the day on which players get it."""
import datetime
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))

from new_texts import newest, numbers, out_from  # noqa: E402

LOG = [("f", "2027-01-26T08:00:00+00:00", "CNRELWin7.4.0_R50300000"),       # a Tuesday
       ("e", "2027-01-25T08:00:00+00:00", "CNRELWin7.4.0_R50290000"),
       ("d", "2026-12-24T08:15:01+00:00", "CNRELWin7.3.0_R50170760"),
       ("c", "2026-12-20T10:45:50-03:00", "Add .gitattributes"),
       ("b", "2026-12-14T00:33:17-03:00", "CNRELWin7.3.0_R49815652")]


def when(text):
    return datetime.datetime.fromisoformat(text)


class New(unittest.TestCase):
    def test_wednesdays(self):
        for came, out in (("2026-12-14T00:33:17-03:00", "2026-12-16T06:00:00+00:00"),       # two days before
                          ("2026-12-23T02:00:17+01:00", "2026-12-23T06:00:00+00:00"),       # the day itself
                          ("2026-12-23T09:00:00+00:00", "2026-12-30T06:00:00+00:00")):      # after it
            self.assertEqual(out_from(when(came)), when(out))

    def test_not_before_the_game_shows_them(self):
        self.assertEqual(newest(LOG, when("2027-01-26T18:23:00+00:00")), ("d", "7.3.0"))
        self.assertEqual(newest(LOG, when("2027-01-27T06:23:00+00:00")), ("f", "7.4.0"))
        self.assertEqual(newest(LOG), ("f", "7.4.0"))

    def test_nothing_to_go_by(self):
        self.assertEqual(newest([("a", "2026-12-24T08:15:01+00:00", "Add .gitattributes")]), (None, ""))

    def test_versions_in_order(self):
        self.assertLess(numbers("7.9.0"), numbers("7.10.0"))
        self.assertLess(numbers(""), numbers("1.0.0"))


if __name__ == "__main__":
    unittest.main()
