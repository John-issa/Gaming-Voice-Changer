"""Tests for vcgui/diagnostics.py and the timing in app_extras.wrap_stream. No engine, audio devices or GUI.

    python tools\\test_diagnostics.py

Streams, PortAudio status flags and the clock are fakes; the clock only moves when a test moves it.
"""

import io
import os
import shutil
import sys
import tempfile
import types
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "vcgui"))
import app_extras as ax  # noqa: E402
import diagnostics as dg  # noqa: E402

RATE, FRAMES = 48000, 12000  # a 250 ms block, as at block_time 0.25


class Clock:
    def __init__(self, now=100.0):
        self.now = now

    def __call__(self):
        return self.now


class Flags:
    """sounddevice.CallbackFlags as the callback gets it: falsy without flags, one property per flag."""

    def __init__(self, *names):
        self.names = names

    def __bool__(self):
        return bool(self.names)

    def __getattr__(self, name):
        if name in dg.FLAGS or name == "priming_output":
            return name in self.names
        raise AttributeError(name)


class Raising:
    def __bool__(self):
        return True

    def __getattr__(self, name):
        raise RuntimeError("broken status")


def feed(session, seconds, frames=FRAMES, status=None, start=0.0):
    """Record one block per entry of seconds."""
    for s in seconds:
        session.record(start, start + s, frames, status)
        start += 1.0


class Out(list):
    def copy(self):
        return Out(self)

    def fill(self, value):
        self[:] = [value] * len(self)


def fake_sd(**attrs):
    """A sounddevice stand-in whose Stream keeps its callback and reports a rate, block size and latency."""
    closed = []

    class Stream:
        def __init__(self, callback=None, samplerate=None, blocksize=None, **kwargs):
            self.callback = callback
            self.samplerate = attrs.get("samplerate", samplerate)
            self.blocksize = blocksize
            self.latency = attrs.get("latency", (0.01, 0.19))

        def close(self):
            closed.append(self)

    return types.SimpleNamespace(Stream=Stream, closed=closed)


class PercentileTest(unittest.TestCase):
    def test_matches_numpys_linear_default(self):
        values = [20.0, 25.0, 30.0, 200.0, 300.0]
        self.assertEqual(dg.percentile(values, 50), 30.0)
        self.assertAlmostEqual(dg.percentile(values, 95), 280.0)   # numpy.percentile(values, 95)
        self.assertAlmostEqual(dg.percentile(values, 99), 296.0)
        self.assertEqual(dg.percentile(values, 100), 300.0)
        self.assertEqual(dg.percentile([7.0], 99), 7.0)
        self.assertIsNone(dg.percentile([], 50))


class SessionTest(unittest.TestCase):
    def test_budget_comes_from_frames_and_samplerate(self):
        s = dg.Session(RATE, FRAMES)
        feed(s, [0.5, 0.170, 0.180, 0.240, 0.251, 0.020])  # the first block is kept apart
        self.assertEqual(s.blocks, 6)
        self.assertEqual(s.first, 0.5)
        self.assertAlmostEqual(s.block_seconds(), 0.25)
        self.assertEqual((s.slow, s.missed), (3, 1))              # over 175 ms: 180, 240, 251; over 250: 251
        self.assertAlmostEqual(s.worst, 0.251)
        self.assertEqual([round(t, 6) for t in s.times_ms()], [20.0, 170.0, 180.0, 240.0, 251.0])
        s = dg.Session(RATE)
        feed(s, [0.0, 0.3], frames=24000)                          # 500 ms blocks: 300 ms is fine
        self.assertEqual((s.slow, s.missed), (0, 0))
        self.assertAlmostEqual(s.block_seconds(), 0.5)

    def test_status_flags_are_counted_and_the_first_block_kept_apart(self):
        s = dg.Session(RATE, FRAMES)
        s.record(0, 0.01, FRAMES, Flags("output_underflow", "input_underflow"))  # stream start
        s.record(0, 0.01, FRAMES, Flags())                                        # no flags: falsy
        s.record(0, 0.01, FRAMES, None)
        s.record(0, 0.01, FRAMES, Flags("input_overflow"))
        s.record(0, 0.01, FRAMES, Flags("output_underflow", "priming_output"))
        s.record(0, 0.01, FRAMES, Flags("output_underflow", "output_overflow"))
        self.assertEqual(dict(zip(dg.FLAGS, s.flags)),
                         {"output_underflow": 2, "input_overflow": 1, "input_underflow": 0, "output_overflow": 1})
        self.assertEqual(dict(zip(dg.FLAGS, s.first_flags)),
                         {"output_underflow": 1, "input_overflow": 0, "input_underflow": 1, "output_overflow": 0})

    def test_ring_keeps_the_newest_blocks(self):
        s = dg.Session(RATE, FRAMES, ring=8)
        feed(s, [1.0] + [i / 1000 for i in range(1, 21)])          # blocks 1..20 ms after the first
        self.assertEqual([round(t) for t in s.times_ms()], list(range(13, 21)))
        self.assertEqual([round(t) for t in s.times_ms(3)], [18, 19, 20])
        self.assertAlmostEqual(s.worst, 0.020)                      # worst and counts cover every block
        self.assertEqual(s.pos, 4)                                  # so the newest 5 wrap around the end
        self.assertEqual([round(t) for t in s.times_ms(5)], [16, 17, 18, 19, 20])

    def test_record_never_raises(self):
        s = dg.Session(None, None)                                  # no rate: no budget, still timed
        feed(s, [0.1, 0.9])
        self.assertEqual((s.blocks, s.slow, s.missed, s.block_seconds()), (2, 0, 0, None))
        s = dg.Session(RATE, FRAMES)
        s.record(0, 0.1, FRAMES, Raising())                         # a broken status object
        s.record(0, 0.1, None, None)                                # no frame count
        s.record(None, 0.1, FRAMES, None)                           # no start time
        self.assertEqual(s.blocks, 1)
        s.record(0, 0.3, "12000", None)                             # nonsense frames: no raise either


class ReadoutTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.lines = []
        self.skips = {"index": "x.index", "nprobe": 4, "skipped": 0, "searches": 1}
        self.diag = dg.Diagnostics(clock=self.clock, index_stats=lambda: dict(self.skips), out=self.lines.append)
        self.stream = fake_sd().Stream(samplerate=RATE, blocksize=FRAMES)

    def open(self):
        s = self.diag.new_session(RATE, FRAMES)
        self.diag.opened(s, self.stream)
        return s

    def later(self, seconds=dg.READOUT_SECONDS):
        self.clock.now += seconds
        return self.diag.readout(True)

    def test_off_before_the_first_start(self):
        self.assertEqual(self.diag.readout(True)[0], "OFF")
        self.assertIsNone(self.diag.readout(True))                  # not due yet, nothing changed

    def test_stream_open_line_reports_the_block_and_portaudio_latency(self):
        self.open()
        self.assertEqual(self.lines, ["[audio] stream open: 12000 frames at 48000 Hz = 250 ms blocks, "
                                      "limit 175 ms, PortAudio latency in 10.0 ms, out 190.0 ms"])

    def test_states_and_exact_text(self):
        s = self.open()
        self.assertEqual(self.diag.readout(True)[:2], ("STARTING", "white"))  # a new session: shown at once
        feed(s, [0.160, 0.020, 0.024, 0.031], start=self.clock.now)
        self.clock.now += 3.5
        s.last = self.clock.now
        self.assertEqual(self.diag.readout(True),
                         ("OK", "white", "#2e7d32",
                          "median 24 · p95 30 · p99 31 (12%) · worst 31 ms of 250 | missed 0 · underflows 0 · overflows 0"))
        feed(s, [0.200], start=self.clock.now)                      # over 70% of the block
        s.last = self.clock.now
        self.assertEqual(self.later()[0], "NEAR LIMIT")
        feed(s, [0.300], start=self.clock.now)                      # missed
        s.last = self.clock.now
        badge, fg, bg, text = self.later()
        self.assertEqual((badge, bg), ("STUTTER", "#c62828"))
        self.assertEqual(text, "median 31 · p95 280 · p99 296 (118%) · worst 300 ms of 250 | slow 2 · missed 1 · "
                               "underflows 0 · overflows 0")
        s.last = self.clock.now + dg.HOLD_SECONDS
        self.assertEqual(self.later(dg.HOLD_SECONDS)[0], "OK")      # the warning holds 30 s, the counts stay
        s.record(0, 0.01, FRAMES, Flags("output_underflow"))
        s.last = self.clock.now
        badge, _, _, text = self.later()
        self.assertEqual(badge, "STUTTER")
        self.assertTrue(text.endswith("underflows 1 · overflows 0\ndelay may have grown since Start: Stop/Start resets it"))
        s.last = self.clock.now + dg.HOLD_SECONDS
        self.assertEqual(self.later(dg.HOLD_SECONDS)[:3], ("DELAY?", "black", "#f9a825"))  # until a new stream

    def test_index_skips_and_rare_flags_show_only_when_nonzero(self):
        s = self.open()
        feed(s, [0.1, 0.02], start=self.clock.now)
        s.record(0, 0.02, FRAMES, Flags("input_underflow", "output_overflow"))
        s.last = self.clock.now
        self.skips["skipped"] = 3
        text = self.later(0.1)[3]
        self.assertTrue(text.endswith("· overflows 0\ninput underflows 1 · output overflows 1 · index skips 3"), text)

    def test_stall_and_stop(self):
        s = self.open()
        self.clock.now += dg.STALL_SECONDS + 0.5                     # no callback since the stream opened
        badge, _, _, text = self.diag.readout(True)
        self.assertEqual(badge, "NO AUDIO")
        self.assertIn("no audio callback for 2 s", text)
        feed(s, [0.1, 0.02], start=self.clock.now)
        s.last = self.clock.now
        self.assertEqual(self.later()[0], "OK")
        self.assertEqual(self.diag.readout(False)[0], "STOPPED")    # flag_vc went down: shown at once
        self.diag.closed(s)
        badge, _, _, text = self.diag.readout(True)
        self.assertEqual(badge, "STOPPED")
        self.assertTrue(text.startswith("last run: median 20 · "), text)

    def test_restart_starts_from_zero(self):
        s = self.open()
        feed(s, [0.1, 0.3, 0.3], start=self.clock.now)
        s.last = self.clock.now
        self.assertEqual(self.diag.readout(True)[0], "STUTTER")
        self.diag.closed(s)
        s2 = self.open()
        self.assertIsNot(s2, s)
        feed(s2, [0.1, 0.02], start=self.clock.now)
        s2.last = self.clock.now
        badge, _, _, text = self.diag.readout(True)                  # a new session is shown at once
        self.assertEqual(badge, "OK")                                # the old warning doesn't carry over
        self.assertIn("missed 0", text)


class SummaryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="vcgui-diag-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.lines = []
        self.log = os.path.join(self.tmp, "captures", "audio-sessions.log")
        self.diag = dg.Diagnostics(clock=Clock(), out=self.lines.append, log_path=self.log, context=lambda: "ex02",
                                   index_stats=lambda: {"index": "x.index", "nprobe": 4, "skipped": 2, "searches": 7})

    def test_voice_switch_logs_the_preset_that_produced_the_audio(self):
        selected = "ex02"
        self.diag.context = lambda: selected
        for next_voice in ("ears-p033", "ears-p105"):
            session = self.diag.new_session(RATE, FRAMES)
            self.diag.opened(session, fake_sd().Stream(samplerate=RATE, blocksize=FRAMES))
            feed(session, [0.1, 0.02])
            selected = next_voice  # Extras.switch updates active before it returns stop_vc
            self.diag.closed(session)
        with open(self.log, encoding="utf-8") as f:
            presets = [line.split(" | ", 1)[0].split()[-1] for line in f]
        self.assertEqual(presets, ["ex02", "ears-p033"])

    def test_stop_prints_one_line_and_logs_it(self):
        s = self.diag.new_session(RATE, FRAMES)
        self.diag.opened(s, fake_sd().Stream(samplerate=RATE, blocksize=FRAMES))
        s.record(0, 0.160, FRAMES, Flags("output_underflow"))
        feed(s, [0.020, 0.025, 0.030, 0.200, 0.300])
        s.record(0, 0.02, FRAMES, Flags("input_overflow"))
        self.diag.closed(s)
        self.diag.closed(s)                                          # close() twice: one summary
        expected = ("0:02 min, 7 blocks of 250 ms | callback ms median 27.5, p95 275.0, p99 295.0 (118%), "
                    "worst 300.0, first block 160.0 | over 70%: 2, missed: 1 | output underflows 0, "
                    "input overflows 1, input underflows 0, output overflows 0; first block: output underflow | "
                    "index skipped 2 of 7 searches (x.index, nprobe 4) | PortAudio latency in 10.0 ms, out 190.0 ms")
        self.assertEqual(self.lines[1:], ["[audio] stopped: " + expected])
        with open(self.log, encoding="utf-8") as f:
            logged = f.read().splitlines()
        self.assertEqual(len(logged), 1)
        self.assertRegex(logged[0], r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d ex02 \| ")
        self.assertTrue(logged[0].endswith(" | " + expected))

    def test_empty_stream_is_not_logged_and_a_bad_log_path_is_dropped(self):
        s = self.diag.new_session(RATE, FRAMES)
        self.diag.closed(s)
        self.assertFalse(os.path.exists(self.log))
        blocker = os.path.join(self.tmp, "file")
        open(blocker, "w").close()
        self.diag.log_path = os.path.join(blocker, "audio.log")      # its folder is a file
        for _ in range(2):
            s = self.diag.new_session(RATE, FRAMES)
            feed(s, [0.1, 0.02])
            self.diag.closed(s)
        self.assertEqual(sum("could not write" in line for line in self.lines), 1)
        self.assertIsNone(self.diag.log_path)

    def test_without_rate_or_index(self):
        diag = dg.Diagnostics(clock=Clock(), out=self.lines.append)
        s = diag.new_session()
        diag.opened(s, types.SimpleNamespace())
        feed(s, [0.1])
        diag.closed(s)
        self.assertEqual(self.lines, ["[audio] stream open: block size unknown, PortAudio latency unknown",
                                      "[audio] stopped: 1 blocks | callback ms: only the first block, first block 100.0 | "
                                      "over 70%: 0, missed: 0 | output underflows 0, input overflows 0, input underflows 0, "
                                      "output overflows 0; first block: no flags | PortAudio latency unknown"])


class WrapStreamTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.lines = []
        self.diag = dg.Diagnostics(clock=self.clock, out=self.lines.append)
        self.mute = ax.Mute()
        self.sd = fake_sd()
        quiet = io.StringIO()
        self._stdout, sys.stdout = sys.stdout, quiet
        self.addCleanup(setattr, sys, "stdout", self._stdout)
        self.assertTrue(ax.wrap_stream(self.sd, self.mute, self.diag))

    def engine(self, seconds, raises=None, seen=None):
        """An engine callback that takes `seconds` on the fake clock (one entry per block)."""
        times = list(seconds)

        def callback(indata, outdata, frames, time, status):
            if seen is not None:
                seen.append(list(indata))
            self.clock.now += times.pop(0)
            outdata[:] = [0.5] * len(outdata)
            if raises:
                raise raises

        return callback

    def test_each_callback_is_timed_with_its_flags(self):
        stream = self.sd.Stream(callback=self.engine([0.15, 0.03, 0.26]), samplerate=RATE, blocksize=FRAMES)
        session = self.diag.session
        self.assertIs(stream._vcgui_session, session)
        for status in (None, Flags("input_overflow"), Flags()):
            stream.callback([0.1] * 4, Out([0.0] * 4), FRAMES, None, status)
        self.assertEqual(session.blocks, 3)
        self.assertAlmostEqual(session.first, 0.15)
        self.assertEqual([round(t) for t in session.times_ms()], [30, 260])
        self.assertEqual((session.missed, session.flags[1]), (1, 1))

    def test_restart_gets_a_fresh_session_and_a_late_old_callback_stays_in_the_old_one(self):
        old = self.sd.Stream(callback=self.engine([0.01, 0.3, 0.01]), samplerate=RATE, blocksize=FRAMES)
        for _ in range(2):
            old.callback([0.0], Out([0.0]), FRAMES, None, Flags("output_underflow"))
        old.close()
        first = self.diag.session
        new = self.sd.Stream(callback=self.engine([0.01]), samplerate=RATE, blocksize=FRAMES)
        self.assertIsNot(self.diag.session, first)
        self.assertEqual((self.diag.session.blocks, self.diag.session.missed, self.diag.session.flags), (0, 0, [0] * 4))
        old.callback([0.0], Out([0.0]), FRAMES, None, None)
        new.callback([0.0], Out([0.0]), FRAMES, None, None)
        self.assertEqual((first.blocks, self.diag.session.blocks), (3, 1))
        self.assertEqual(sum(line.startswith("[audio] stopped: ") for line in self.lines), 1)
        self.assertEqual(self.sd.closed, [old])                       # the real close still ran

    def test_an_engine_error_still_propagates_and_the_block_is_counted(self):
        stream = self.sd.Stream(callback=self.engine([0.02], raises=ValueError("engine")), samplerate=RATE,
                                blocksize=FRAMES)
        with self.assertRaises(ValueError):                          # PortAudio aborts the stream, as stock
            stream.callback([0.0], Out([0.0]), FRAMES, None, None)
        self.assertEqual(self.diag.session.blocks, 1)

    def test_bad_statuses_and_frames_never_escape_the_callback(self):
        stream = self.sd.Stream(callback=self.engine([0.01] * 3), samplerate=RATE, blocksize=FRAMES)
        for frames, status in ((FRAMES, Raising()), (None, None), ("x", Flags("input_overflow"))):
            stream.callback([0.0], Out([0.0]), frames, None, status)

    def test_diagnostics_failures_never_stop_the_stream(self):
        self.diag.opened = lambda session, stream: 1 / 0
        self.diag.closed = lambda session: 1 / 0
        stream = self.sd.Stream(callback=self.engine([0.01]), samplerate=RATE, blocksize=FRAMES)
        out = Out([0.0])
        stream.callback([0.0], out, FRAMES, None, None)
        self.assertEqual(out, [0.5])
        stream.close()
        self.assertIn("stats unavailable", sys.stdout.getvalue())
        self.assertIn("no summary", sys.stdout.getvalue())

    def test_mute_still_works_with_the_timing(self):
        seen = []
        stream = self.sd.Stream(callback=self.engine([0.01] * 3, seen=seen), samplerate=RATE, blocksize=FRAMES)
        sent = []
        for muted in (False, True, False):
            self.mute.on = muted
            out = Out([0.0, 0.0])
            stream.callback(Out([0.3, 0.3]), out, FRAMES, None, None)
            sent.append(list(out))
        self.assertEqual(sent, [[0.5, 0.5], [0.0, 0.0], [0.5, 0.5]])  # (a list: fade_out falls back to fill)
        self.assertEqual(seen, [[0.3, 0.3], [0.0, 0.0], [0.0, 0.0]])  # deaf through the block unmute lands in
        self.assertEqual(self.diag.session.blocks, 3)

    def test_without_diagnostics_nothing_is_timed(self):
        sd = fake_sd()
        ax.wrap_stream(sd, self.mute)
        stream = sd.Stream(callback=self.engine([0.01]), samplerate=RATE, blocksize=FRAMES)
        stream.callback([0.0], Out([0.0]), FRAMES, None, None)
        stream.close()
        self.assertIsNone(stream._vcgui_session)
        self.assertEqual(self.lines, [])

    def test_streams_without_a_callback_are_left_alone(self):
        stream = self.sd.Stream(samplerate=RATE)
        self.assertIsNone(stream.callback)
        self.assertIsNone(self.diag.session)


if __name__ == "__main__":
    unittest.main(verbosity=2)
