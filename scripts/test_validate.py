#!/usr/bin/env python3
"""Tests for the card picture rules in validate.py.

Standard library only, like the validator. Every picture is built here, a few hundred bytes of
real animated WebP written to a temporary folder, so no binary files sit in the repo.

Usage: scripts/test_validate.py
"""

import contextlib
import io
import json
import pathlib
import struct
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import validate  # noqa: E402

# One white pixel as a lossless WebP picture (the body of a VP8L chunk). Every frame of a test
# file is this pixel, so the files are real WebP that webpmux and the app's decoder can read.
PIXEL = bytes.fromhex("2f0000000007d0fffef7bfff8188e87f00")


def chunk(tag, body):
    return tag + struct.pack("<I", len(body)) + body + (b"\0" if len(body) & 1 else b"")


def riff(chunks):
    return b"RIFF" + struct.pack("<I", 4 + len(chunks)) + b"WEBP" + chunks


def u24(value):
    return value.to_bytes(3, "little")


def loop_webp(frames, side=800, loop_count=0, pad=0):
    """An animated WebP of side x side. frames is how long each frame stays up, in ms."""
    chunks = chunk(b"VP8X", bytes([0x02, 0, 0, 0]) + u24(side - 1) + u24(side - 1))
    if loop_count is not None:  # None leaves the ANIM chunk out
        chunks += chunk(b"ANIM", bytes(4) + struct.pack("<H", loop_count))
    for ms in frames:
        # x, y, width - 1, height - 1, duration, flags, then the frame's picture
        chunks += chunk(b"ANMF", u24(0) + u24(0) + u24(0) + u24(0) + u24(ms) + b"\0" + chunk(b"VP8L", PIXEL))
    if pad:
        # A chunk readers skip, to make a file of a chosen size.
        chunks += chunk(b"PADD", bytes(pad))
    return riff(chunks)


def still_webp():
    return riff(chunk(b"VP8L", PIXEL))


# The loop the README describes: a short hold, the action at 15 frames a second, a long hold.
GOOD_LOOP = [300] + [67] * 30 + [1000]


class RepoCase(unittest.TestCase):
    """Runs the validator against a temporary folder standing in for the repo."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = pathlib.Path(folder.name).resolve()
        patch = mock.patch.object(validate, "ROOT", self.root)
        patch.start()
        self.addCleanup(patch.stop)

    def write(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def card_errors(self, data, name="media/10.44/card.webp", **fields):
        """The errors for one card picture, as a list of messages."""
        self.write(name, data)
        entry = {"url": name, "type": "webp", "alt": "A finger drags a tile", "width": 800, "height": 800}
        entry.update(fields)
        errors = []
        validate.check_feature_media(entry, "media", lambda where, message: errors.append(message))
        return errors

    def assertOneError(self, errors, *words):
        self.assertEqual(len(errors), 1, errors)
        for word in words:
            self.assertIn(word, errors[0])


class WebpInfoTest(RepoCase):
    def test_reads_every_frame_not_only_the_first(self):
        path = self.write("loop.webp", loop_webp([1000, 67, 67, 40, 500]))
        self.assertEqual(validate.webp_info(path), ((800, 800), 0, [1000, 67, 67, 40, 500]))

    def test_canvas_and_loop_count(self):
        path = self.write("loop.webp", loop_webp([100], side=640, loop_count=3))
        self.assertEqual(validate.webp_info(path), ((640, 640), 3, [100]))

    def test_a_still_has_no_loop_count_and_no_frames(self):
        path = self.write("still.webp", still_webp())
        self.assertEqual(validate.webp_info(path), (None, None, []))

    def test_not_webp(self):
        path = self.write("picture.webp", b"\x89PNG\r\n\x1a\n" + bytes(32))
        self.assertIsNone(validate.webp_info(path))

    def test_cut_short(self):
        data = loop_webp(GOOD_LOOP)
        for keep in (len(data) - 1, len(data) - 20, 40):
            path = self.write("cut.webp", data[:keep])
            self.assertIsNone(validate.webp_info(path), keep)

    def test_a_frame_chunk_that_runs_past_the_end(self):
        data = bytearray(loop_webp(GOOD_LOOP))
        last = data.rindex(b"ANMF")
        data[last + 4:last + 8] = struct.pack("<I", 4096)
        self.assertIsNone(validate.webp_info(self.write("bad.webp", bytes(data))))

    def test_a_header_length_that_is_not_the_file_length(self):
        # A length that is too short would end the reading before any chunk, and the file
        # would pass with nothing checked.
        data = bytearray(loop_webp([10] * 200, side=2000, loop_count=2))
        for length in (0, 3, 4, len(data) - 10, len(data)):
            data[4:8] = struct.pack("<I", length)
            self.assertIsNone(validate.webp_info(self.write("bad.webp", bytes(data))), length)


class CardLoopTest(RepoCase):
    def test_a_good_loop_passes(self):
        self.assertEqual(self.card_errors(loop_webp(GOOD_LOOP)), [])

    def test_returns_the_file_size(self):
        data = loop_webp(GOOD_LOOP)
        self.write("media/10.44/card.webp", data)
        entry = {"url": "media/10.44/card.webp", "width": 800, "height": 800}
        self.assertEqual(validate.check_feature_media(entry, "media", self.fail), len(data))

    def test_length_limits(self):
        self.assertEqual(self.card_errors(loop_webp([100] * 30)), [])  # 3.00 s
        self.assertEqual(self.card_errors(loop_webp([100] * 80)), [])  # 8.00 s
        self.assertOneError(self.card_errors(loop_webp([100] * 29 + [99])), "plays for 2.999 s", "between 3 and 8 seconds")
        self.assertOneError(self.card_errors(loop_webp([100] * 80 + [50])), "plays for 8.05 s", "between 3 and 8 seconds")

    def test_no_frame_under_50_ms(self):
        self.assertEqual(self.card_errors(loop_webp([50] * 60)), [])
        self.assertOneError(self.card_errors(loop_webp([1000] + [50] * 40 + [49] + [1000])), "1 frame(s) shorter than 50 ms", "frame 42 of 43, 49 ms")

    def test_a_short_frame_after_the_first_is_found(self):
        # The first frame is fine; the old check stopped there.
        self.assertOneError(self.card_errors(loop_webp([1000] + [33] * 90 + [1000])), "90 frame(s) shorter than 50 ms", "frame 2 of 92, 33 ms")

    def test_at_most_150_frames(self):
        self.assertEqual(self.card_errors(loop_webp([50] * 150)), [])
        self.assertOneError(self.card_errors(loop_webp([50] * 151)), "has 151 frames", "150 or fewer")

    def test_every_broken_rule_is_reported(self):
        # Played twice, 200 frames, 2 seconds, 10 ms a frame.
        errors = self.card_errors(loop_webp([10] * 200, loop_count=2))
        self.assertEqual(len(errors), 4, errors)

    def test_an_animation_with_no_frames(self):
        self.assertOneError(self.card_errors(loop_webp([])), "has no frames")

    def test_a_still_has_no_loop_rules(self):
        self.assertEqual(self.card_errors(still_webp()), [])

    def test_loop_count_must_be_0(self):
        self.assertOneError(self.card_errors(loop_webp(GOOD_LOOP, loop_count=1)), "play 1 time(s)", "loop count 0")

    def test_square_and_the_size_the_entry_says(self):
        self.assertOneError(self.card_errors(loop_webp(GOOD_LOOP, side=640)), "is 640 x 640, not the 800 x 800")
        errors = self.card_errors(loop_webp(GOOD_LOOP), height=600)
        self.assertEqual(len(errors), 2, errors)
        self.assertIn("square", errors[0])

    def test_1_mb_a_card(self):
        size = len(loop_webp(GOOD_LOOP, pad=2))
        self.assertEqual(self.card_errors(loop_webp(GOOD_LOOP, pad=2 + validate.MAX_FEATURE_MEDIA_BYTES - size)), [])
        self.assertOneError(self.card_errors(loop_webp(GOOD_LOOP, pad=4 + validate.MAX_FEATURE_MEDIA_BYTES - size)), "1048578 bytes", "1 MB or less")

    def test_cut_short_is_an_error(self):
        self.assertOneError(self.card_errors(loop_webp(GOOD_LOOP)[:-30]), "not a WebP file the validator can read")

    def test_a_wrong_header_length_is_an_error(self):
        data = bytearray(loop_webp([10] * 200, side=2000, loop_count=2))
        data[4:8] = struct.pack("<I", 4)
        self.assertOneError(self.card_errors(bytes(data)), "not a WebP file the validator can read")

    def test_frames_need_a_loop_count(self):
        self.assertOneError(self.card_errors(loop_webp(GOOD_LOOP, loop_count=None)), "has frames but no loop count")
        # Its frames are still checked.
        errors = self.card_errors(loop_webp([67] * 20, loop_count=None))
        self.assertEqual(len(errors), 2, errors)
        self.assertIn("plays for 1.34 s", errors[1])


class SectionPictureTest(RepoCase):
    def section_errors(self, data, name="media/10.44/picture.webp"):
        """The errors for one picture under a notes section."""
        self.write(name, data)
        errors = []
        validate.check_media([{"url": name, "type": "webp", "alt": "What it shows"}], ["A line."], "section", lambda where, message: errors.append(message))
        return errors

    def test_a_still_and_a_small_loop_pass(self):
        self.assertEqual(self.section_errors(still_webp()), [])
        self.assertEqual(self.section_errors(loop_webp(GOOD_LOOP)), [])

    def test_a_big_animation_is_refused(self):
        self.assertOneError(self.section_errors(loop_webp(GOOD_LOOP, side=2000)), "is an animation of 2000 x 2000")
        self.assertOneError(self.section_errors(loop_webp(GOOD_LOOP, side=2000, loop_count=None)), "is an animation of 2000 x 2000")

    def test_cut_short_is_an_error(self):
        self.assertOneError(self.section_errors(loop_webp(GOOD_LOOP, side=2000)[:-30]), "not a WebP file the validator can read")


class FeedTest(RepoCase):
    def feed_errors(self, cards):
        """The errors for a feed whose one release has a card per (file name, file bytes)."""
        lines = [f"Line number {n}." for n in range(len(cards))]
        features = []
        for n, (name, data) in enumerate(cards):
            self.write(name, data)
            features.append({
                "title": f"Card {n}", "text": "What you can now do.", "covers": lines[n],
                "media": {"url": name, "type": "webp", "alt": "What it shows", "width": 800, "height": 800},
            })
        doc = {
            "schemaVersion": 1, "product": "SolOS", "device": "jagar", "channel": "alpha", "updatedAt": "2026-12-04",
            "releases": [{
                "version": "1.0.18-alpha.10.44", "date": "2026-12-04", "title": "What's new in 10.44",
                "sections": [{"type": "new", "title": "What's New", "items": lines}],
                "features": features,
            }],
        }
        return validate.check(self.write("v1/jagar/alpha.json", json.dumps(doc).encode()))

    def test_a_release_with_loops_passes(self):
        self.assertEqual(self.feed_errors([(f"media/10.44/card-{n}.webp", loop_webp(GOOD_LOOP)) for n in range(3)]), [])

    def test_a_bad_loop_names_the_card_and_the_file(self):
        errors = self.feed_errors([("media/10.44/a.webp", loop_webp(GOOD_LOOP)), ("media/10.44/b.webp", loop_webp([67] * 20))])
        self.assertEqual(errors, [
            "v1/jagar/alpha.json: releases[0] (1.0.18-alpha.10.44) features[1] media: "
            "'media/10.44/b.webp' plays for 1.34 s; keep a card's loop between 3 and 8 seconds"
        ])

    def test_4_mb_a_release(self):
        big = loop_webp(GOOD_LOOP, pad=900 * 1024)
        self.assertEqual(self.feed_errors([(f"media/10.44/card-{n}.webp", big) for n in range(4)]), [])
        errors = self.feed_errors([(f"media/10.44/card-{n}.webp", big) for n in range(5)])
        self.assertOneError(errors, "feature pictures add up to", "under 4 MB")


class InternalTwinTest(unittest.TestCase):
    def test_an_internal_release_may_sit_under_its_alpha_or_beta_twin(self):
        self.assertTrue(validate.internal_twin("1.0.18-internal.10.46", "1.0.18-alpha.10.46"))
        self.assertTrue(validate.internal_twin("1.0.19-internal.10.47", "1.0.19-beta.10.47"))

    def test_only_the_same_number_is_a_twin(self):
        self.assertFalse(validate.internal_twin("1.0.19-internal.10.48", "1.0.19-beta.10.47"))
        self.assertFalse(validate.internal_twin("1.1.0-internal.10.47", "1.0.19-beta.10.47"))
        self.assertFalse(validate.internal_twin("1.0.19-beta.10.47", "1.0.19-internal.10.47"))
        self.assertFalse(validate.internal_twin("1.0.19-alpha.10.47", "1.0.19-beta.10.47"))


class PublishedFeedTest(unittest.TestCase):
    def test_every_feed_file_in_the_repo_passes(self):
        out, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(errors):
            code = validate.main([])
        self.assertEqual(code, 0, errors.getvalue())


if __name__ == "__main__":
    unittest.main()
