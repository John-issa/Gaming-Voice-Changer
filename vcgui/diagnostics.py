"""Live audio diagnostics for the engine's stream: how long each audio callback takes, PortAudio's
xrun flags and the index skips of retrieval.py, shown in an "Audio" row of the RVC window and summed
up in the console (and captures/audio-sessions.log) when conversion stops.

Used by app_extras.py: wrap_stream() times every callback into a Session (one per stream, so every
Start, voice switch or timing restart begins at zero) and Extras shows readout() in its Audio row.
Nothing under engine/ is modified.

The audio thread only runs Session.record(): a perf_counter pair around the whole callback, a few
integer counters and one double written into a preallocated ring. No lock, no list or dict built,
no print, Tk or file I/O, and it never raises. Percentiles, the readout and the summary run on the
GUI thread, which is also where the engine opens and closes its stream.

Per block (frames / samplerate of audio: 250 ms at block_time 0.25):
- callback ms: wall time of the whole stream callback, the engine's audio_callback plus the mute
  handling. The stock "Inference time (ms)" label measures the engine's part of the same thing
  (from its first line to the output copy) for the newest block only; the readout shows median /
  p95 / p99 of the newest LIVE_BLOCKS blocks and the worst since Start. The first block is kept
  apart, as tools/rt_render.py does: it carries one-off costs.
- slow: longer than LIMIT (70%) of the block, the project's limit; missed: longer than the block
  itself, so that block's output was late.
- PortAudio's status flags: underflows = output underflows (the cable got a gap), overflows =
  input overflows (mic audio was dropped); input underflows and output overflows are rarer.
- index skips: retrieval.stats()["skipped"], blocks in which the engine searched the index and
  then used none of it (shown when retrieval.py is active).

Delay: the engine opens one duplex stream whose blocksize is the whole RVC block, and nothing in it
drops audio to catch up. So a gap the output device had to insert (an output underflow) is never
made up: what follows reaches the cable that much later, until Stop/Start opens a new stream (or an
input overflow drops mic audio). That is why the readout says "delay may have grown" once output
underflows were counted since Start; it is reasoning, not a measurement. The latency PortAudio
reports for the stream at open is printed too: its buffering as PortAudio sizes it (in WASAPI
shared mode about the buffer capacity, more than the delay measured on the cable). The stock
"Algorithmic delays" label is its output part + block + fade + 10 ms; nothing here estimates delay.
"""

import os
import time
from array import array

RING = 8192             # block times kept for the percentiles (34 min at 0.25 s blocks)
LIVE_BLOCKS = 240       # the on-screen percentiles cover the newest this many blocks (1 min at 0.25 s)
LIMIT = 0.7             # of the block duration: the project's limit for a block's processing time
HOLD_SECONDS = 30.0     # a warning stays on screen this long after the last bad block
READOUT_SECONDS = 1.0   # the readout is recomputed at most this often
STALL_SECONDS = 2.0     # no callback for max(this, 3 blocks): the stream has stopped delivering
# sounddevice.CallbackFlags attributes, in the order they are counted and shown
FLAGS = ("output_underflow", "input_overflow", "input_underflow", "output_overflow")

# readout states: (badge, text colour, background)
OFF = ("OFF", "white", "#757575")
STOPPED = ("STOPPED", "white", "#757575")
STARTING = ("STARTING", "white", "#757575")
OK = ("OK", "white", "#2e7d32")
NEAR_LIMIT = ("NEAR LIMIT", "black", "#f9a825")
DELAY = ("DELAY?", "black", "#f9a825")
STUTTER = ("STUTTER", "white", "#c62828")
NO_AUDIO = ("NO AUDIO", "white", "#c62828")


def percentile(ordered, q):
    """numpy's default (linear) percentile of an ascending list; None if it is empty."""
    if not ordered:
        return None
    pos = (len(ordered) - 1) * q / 100.0
    low = int(pos)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (pos - low)


def positive(value):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def num(value):
    """ms for the screen: one decimal below 10, whole numbers above."""
    return f"{value:.1f}" if value < 10 else f"{value:.0f}"


def latency_text(latency):
    """stream.latency: (input, output) seconds for a duplex stream, one number otherwise."""
    try:
        if isinstance(latency, (tuple, list)) and len(latency) == 2:
            return f"PortAudio latency in {latency[0] * 1000:.1f} ms, out {latency[1] * 1000:.1f} ms"
        if latency is not None:
            return f"PortAudio latency {float(latency) * 1000:.1f} ms"
    except (TypeError, ValueError):
        pass
    return "PortAudio latency unknown"


class Session:
    """One stream's counters. record() runs on the audio thread; everything else only reads."""

    def __init__(self, samplerate=None, blocksize=None, ring=RING):
        self.rate = positive(samplerate)
        self.blocksize = blocksize if isinstance(blocksize, int) and blocksize > 0 else None
        self.latency = None          # stream.latency, set at open
        self.opened = None           # clock() at open (GUI thread)
        self.preset = ""             # switching voices changes the picker before this stream closes
        self.times = array("d", bytes(8 * ring))  # callback seconds of the blocks after the first
        self.pos = 0                 # next slot in times
        self.blocks = 0              # callbacks recorded, including the first
        self.frames = 0              # frames of the newest block
        self.first = None            # the first block's seconds
        self.flags = [0] * len(FLAGS)        # blocks with each status flag, after the first
        self.first_flags = [0] * len(FLAGS)  # the same for the first block
        self.slow = self.missed = 0
        self.worst = 0.0
        self.last = None             # clock() at the end of the newest callback
        self.closed = False

    def record(self, start, end, frames, status):
        """One callback, on the audio thread: no lock, nothing built but floats, never raises."""
        try:
            seconds = end - start
            n = self.blocks
            if status:  # a sounddevice.CallbackFlags is falsy when no flag is set
                counts = self.flags if n else self.first_flags
                for i in range(len(FLAGS)):
                    if getattr(status, FLAGS[i], False):
                        counts[i] += 1
            if n:
                self.times[self.pos] = seconds
                self.pos = (self.pos + 1) % len(self.times)
                if seconds > self.worst:
                    self.worst = seconds
                if self.rate and frames:
                    block = frames / self.rate
                    if seconds > LIMIT * block:
                        self.slow += 1
                        if seconds > block:
                            self.missed += 1
            else:
                self.first = seconds
            self.frames = frames
            self.last = end
            self.blocks = n + 1
        except Exception:
            pass

    # -------- readers (GUI thread)

    def block_seconds(self):
        frames = self.frames or self.blocksize
        return frames / self.rate if frames and self.rate else None

    def times_ms(self, count=None):
        """Sorted ms of the newest `count` blocks after the first (None: all the ring holds)."""
        pos, held = self.pos, min(max(self.blocks - 1, 0), len(self.times))
        count = held if count is None else min(count, held)
        if count <= pos:
            picked = self.times[pos - count:pos]
        else:
            picked = self.times[len(self.times) - (count - pos):] + self.times[:pos]
        return sorted(t * 1000 for t in picked)


class Diagnostics:
    """The current stream's Session, the window readout and the stop summary."""

    def __init__(self, clock=time.perf_counter, index_stats=None, log_path=None, context=None, out=print):
        self.clock = clock              # the audio thread's timer too
        self.index_stats = index_stats  # retrieval.stats, or None
        self.log_path = log_path        # one line per stopped stream, or None
        self.context = context          # () -> a word for the log line (the active preset)
        self.out = out
        self.session = None
        self._shown, self._due = None, 0.0
        self._hold = None  # [session, bad count, when it last rose, slow count, when it last rose]

    # -------- the engine's stream (opened and closed on the GUI thread)

    def new_session(self, samplerate=None, blocksize=None):
        return Session(samplerate, blocksize)

    def opened(self, session, stream):
        session.rate = positive(getattr(stream, "samplerate", None)) or session.rate
        blocksize = getattr(stream, "blocksize", None)
        if isinstance(blocksize, int) and blocksize > 0:
            session.blocksize = blocksize
        session.latency = getattr(stream, "latency", None)
        session.opened = self.clock()
        if self.context is not None:
            try:
                session.preset = self.context() or ""
            except Exception:
                pass  # an unavailable label must not prevent audio from starting
        self.session = session
        block = session.block_seconds()
        size = (f"{session.blocksize} frames at {session.rate:g} Hz = {block * 1000:.0f} ms blocks, "
                f"limit {LIMIT * block * 1000:.0f} ms") if block else "block size unknown"
        self.out(f"[audio] stream open: {size}, {latency_text(session.latency)}")

    def closed(self, session):
        """The stream was closed: print its summary and append it to the log (once)."""
        if session is None or session.closed:
            return
        session.closed = True
        if not session.blocks:
            return
        line = self.summary(session)
        self.out(f"[audio] stopped: {line}")
        if self.log_path:
            head = time.strftime("%Y-%m-%d %H:%M:%S")
            head = f"{head} {session.preset}".rstrip()
            try:
                os.makedirs(os.path.dirname(self.log_path), exist_ok=True)
                with open(self.log_path, "a", encoding="utf-8") as f:
                    f.write(f"{head} | {line}\n")
            except OSError as e:
                self.out(f"[audio] could not write {self.log_path}: {e}")
                self.log_path = None

    # -------- text

    def index(self):
        try:
            return self.index_stats() if self.index_stats else None
        except Exception:
            return None

    def summary(self, s):
        """The stop line: everything counted for session s, in one line to paste."""
        t = s.times_ms()
        block = s.block_seconds()
        if block:
            seconds = round(s.blocks * block)
            head = f"{seconds // 60}:{seconds % 60:02d} min, {s.blocks} blocks of {block * 1000:.0f} ms"
        else:
            head = f"{s.blocks} blocks"
        if t:
            p99 = percentile(t, 99)
            timing = (f"callback ms median {percentile(t, 50):.1f}, p95 {percentile(t, 95):.1f}, "
                      f"p99 {p99:.1f}{f' ({p99 / (block * 1000):.0%})' if block else ''}, worst {s.worst * 1000:.1f}")
            if s.blocks - 1 > len(t):
                timing += f" (percentiles of the last {len(t)} blocks)"
        else:
            timing = "callback ms: only the first block"
        if s.first is not None:
            timing += f", first block {s.first * 1000:.1f}"
        flags = ", ".join(f"{name.replace('_', ' ')}s {count}" for name, count in zip(FLAGS, s.flags))
        first = ", ".join(name.replace("_", " ") for name, count in zip(FLAGS, s.first_flags) if count)
        parts = [head, timing, f"over 70%: {s.slow}, missed: {s.missed}",
                 f"{flags}; first block: {first or 'no flags'}"]
        info = self.index()
        if info:
            lists = f"nprobe {info.get('nprobe')}" if info.get("nprobe") is not None else "not IVF"
            parts.append(f"index skipped {info.get('skipped')} of {info.get('searches')} searches "
                         f"({info.get('index')}, {lists})")
        parts.append(latency_text(s.latency))
        return " | ".join(parts)

    def screen(self, s, live=True):
        """The readout's detail: timing of the newest blocks (all of them if not live) and the counts
        since Start; a second line only for what is rare (other flags, index skips, the delay hint)."""
        t = s.times_ms(LIVE_BLOCKS if live else None)
        if not t:
            return "no audio blocks yet" if live else "no audio blocks"
        block = s.block_seconds()
        p99 = percentile(t, 99)
        timing = (f"median {num(percentile(t, 50))} · p95 {num(percentile(t, 95))} · p99 {num(p99)}"
                  + (f" ({p99 / (block * 1000):.0%})" if block else "")
                  + f" · worst {num(s.worst * 1000)} ms" + (f" of {block * 1000:.0f}" if block else ""))
        counts = ([f"slow {s.slow}"] if s.slow else []) + [
            f"missed {s.missed}", f"underflows {s.flags[0]}", f"overflows {s.flags[1]}"]
        notes = []
        if s.flags[2]:
            notes.append(f"input underflows {s.flags[2]}")
        if s.flags[3]:
            notes.append(f"output overflows {s.flags[3]}")
        info = self.index()
        if info and info.get("skipped"):
            notes.append(f"index skips {info['skipped']}")
        if s.flags[0] and live:
            notes.append("delay may have grown since Start: Stop/Start resets it")
        return "\n".join([timing + " | " + " · ".join(counts)] + ([" · ".join(notes)] if notes else []))

    # -------- the window readout (GUI thread)

    def readout(self, running=True, now=None):
        """(badge, text colour, background, detail) for the Audio row, or None when not due yet."""
        now = self.clock() if now is None else now
        s = self.session
        key = (s, s is not None and s.closed, bool(running))
        if key == self._shown and now < self._due:
            return None
        self._shown, self._due = key, now + READOUT_SECONDS
        if s is None:
            return OFF + ("callback times and audio errors show here after Start",)
        if s.closed or not running:
            return STOPPED + ("last run: " + self.screen(s, live=False),)
        last = s.last if s.last is not None else s.opened
        since = now - last if last is not None else 0.0
        if since > max(STALL_SECONDS, 3 * (s.block_seconds() or 0)):
            return NO_AUDIO + (f"no audio callback for {since:.0f} s: the stream has stalled (see the console)",)
        if s.blocks < 2:  # the first block is kept out of the numbers
            return STARTING + (self.screen(s),)
        hold = self._hold
        if hold is None or hold[0] is not s:
            hold = self._hold = [s, 0, None, 0, None]
        bad = s.missed + sum(s.flags)
        if bad > hold[1]:
            hold[1], hold[2] = bad, now
        if s.slow > hold[3]:
            hold[3], hold[4] = s.slow, now
        if hold[2] is not None and now - hold[2] < HOLD_SECONDS:
            state = STUTTER
        elif hold[4] is not None and now - hold[4] < HOLD_SECONDS:
            state = NEAR_LIMIT
        elif s.flags[0]:
            state = DELAY
        else:
            state = OK
        return state + (self.screen(s),)
