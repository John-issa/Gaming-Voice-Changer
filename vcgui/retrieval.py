"""Voice-index retrieval for the realtime engine: no second copy of the index, a minimum nprobe, and
a count of the blocks where the engine had to skip the index.

Used by hotkey_launcher.py (live) and tools/rt_render.py (offline renders), so both take the same
path. Nothing under engine/ is modified: install() hooks the import of engine/infer/rtrvc.py and
gives that module its own view of faiss, whose read_index() returns an Index wrapper. The faiss
module itself is untouched for everything else.

What rtrvc.py (2.3.260718) does with an index: at load index = faiss.read_index(path), then
big_npy = index.reconstruct_n(0, index.ntotal), a float32 copy of every vector on top of the index
itself (ex02: 740,100 x 768 x 4 bytes = 2.12 GiB). Per audio block it runs
score, ix = index.search(feats, k=8) and, only if every frame got 8 neighbours, reads big_npy[ix].

- ON_DEMAND: reconstruct_n(0, ntotal) returns a stand-in instead of the copy; big_npy[ix] then reads
  just those rows from the index (reconstruct_batch, through an id -> row map of 8 bytes per
  vector that IVF indexes need for it). The search itself is the engine's own call, unchanged, and
  the rows are the stored vectors, so the retrieved features are bit-identical. A probe at load
  compares reconstruct_batch() with reconstruct_n() on a few ids; if the map or the probe fails
  (another index type or faiss build), the engine gets its usual copy ("copy"). If reading rows
  fails later, the copy is made then, once; if that fails too, those blocks use no index.
- MIN_NPROBE: an IVF index that stores a smaller nprobe is searched over this many lists, in
  memory only; the file keeps its value. The downloaded VCTK indexes store 1, which leaves some
  frames with fewer than 8 neighbours, and the engine then uses no index for the whole block. The
  custom ex02 and ears indexes already store 4 and are left as they are.
- Counters: stats() is a snapshot for any thread (the diagnostics readout uses it), and
  start_reporter() prints a console line when blocks were skipped.

The switches are the two constants below. ON_DEMAND = False with MIN_NPROBE = 0 is the engine's
stock retrieval: install() then changes nothing, and nothing is counted.
"""

import importlib.machinery
import os
import sys
import threading
import time
import weakref

ON_DEMAND = True  # read the matched rows from the index instead of keeping the engine's full copy
MIN_NPROBE = 4    # search at least this many IVF lists; 0 keeps each index's stored nprobe

TARGET = "infer.rtrvc"
REPORT_SECONDS = 10.0

_settings = {"on_demand": ON_DEMAND, "min_nprobe": MIN_NPROBE}
_latest = None  # weakref to the newest Index
_loads = 0


def short_error(error):
    text = str(error).strip().splitlines()
    return f"{type(error).__name__}: {text[-1][:160] if text else ''}"  # faiss puts the reason last


# ---------------------------------------------------------------- the index rtrvc sees


class Rows:
    """Stands in for rtrvc's big_npy: rows[ix] reads those rows from the index."""

    def __init__(self, index, name):
        self.index, self.name = index, name  # the faiss index (no reference back to the wrapper)
        self.copy = None     # the engine's full copy, made only if reading rows fails
        self.failure = None

    def __getitem__(self, ix):
        if self.copy is None:
            try:
                import numpy as np
                ids = np.asarray(ix, dtype=np.int64)
                ids = np.where(ids < 0, ids + self.index.ntotal, ids)  # -1 is the last row, as in numpy
                return self.index.reconstruct_batch(ids.ravel()).reshape(ids.shape + (self.index.d,))
            except Exception as e:
                if self.failure is not None:  # the copy failed as well: no second try on the audio
                    raise                     # thread, the engine uses no index for this block
                self.failure = f"reading rows failed ({short_error(e)})"
                print(f"[retrieval] {self.name}: {self.failure}; making the full copy now")
                self.copy = self.index.reconstruct_n(0, self.index.ntotal)
        return self.copy[ix]


class Index:
    """The faiss index as rtrvc sees it: searched as before and counted, its rows read on demand."""

    def __init__(self, index, name, rows=None, nprobe=None, stored_nprobe=None, fallback=None, load=0):
        self.faiss_index, self.ntotal = index, index.ntotal
        self.name, self.rows = name, rows  # rows: a Rows stand-in, or None for the engine's copy
        self.nprobe, self.stored_nprobe = nprobe, stored_nprobe
        self.fallback, self.load = fallback, load
        self.searches = self.skipped = 0  # written by the audio thread only
        self.search_seconds = 0.0

    @property
    def on_demand(self):
        return self.rows is not None and self.rows.copy is None

    def reconstruct_n(self, n0=0, ni=-1, *args, **kwargs):
        if self.rows is not None and n0 == 0 and ni in (-1, self.ntotal) and not args and not kwargs:
            return self.rows
        return self.faiss_index.reconstruct_n(n0, ni, *args, **kwargs)

    def search(self, x, k, **kwargs):
        start = time.perf_counter()
        distances, ids = self.faiss_index.search(x, k, **kwargs)
        self.searches += 1
        if ids.size and ids.min() < 0:  # rtrvc's (ix >= 0).all() fails: no index for this block
            self.skipped += 1
        self.search_seconds += time.perf_counter() - start
        return distances, ids

    def __getattr__(self, name):  # d, metric_type, ... of the faiss index
        if name == "faiss_index":  # not set yet: no recursion
            raise AttributeError(name)
        return getattr(self.faiss_index, name)


def add_id_map(faiss, index, on=True):
    """Give an IVF index its id -> row map (or drop it). None, or why it can't be made."""
    try:
        ivf = faiss.extract_index_ivf(index)
    except Exception:
        return None  # not IVF: reconstruct works without a map, or the probe says why not
    try:
        ivf.make_direct_map(on)
    except Exception as e:
        return f"no id map ({short_error(e)})"
    return None


def probe(index, count=16):
    """None if reconstruct_batch() returns exactly what reconstruct_n() does, else why not."""
    try:
        import numpy as np
        n = int(index.ntotal)
        if n == 0:
            return "empty index"
        ids = np.unique(np.linspace(0, n - 1, count).astype(np.int64))
        rows = index.reconstruct_batch(ids)
        if rows.shape != (len(ids), index.d):
            return f"reconstruct_batch returned shape {rows.shape}"
        for row, i in zip(rows, ids):
            if not np.array_equal(row, index.reconstruct_n(int(i), 1)[0]):
                return "reconstruct_batch returns other vectors than reconstruct_n"
    except Exception as e:
        return short_error(e)
    return None


def set_min_nprobe(faiss, index, minimum):
    """(stored, searched) nprobe of an IVF index, raised to `minimum` in memory; (None, None) if not IVF."""
    try:
        ivf = faiss.extract_index_ivf(index)
        stored = int(ivf.nprobe)
    except Exception:
        return None, None
    if minimum and stored < minimum:
        ivf.nprobe = int(minimum)
    return stored, int(ivf.nprobe)


def load(faiss, path, *args):
    """faiss.read_index() for rtrvc: the Index wrapper, or the bare index when both switches are off."""
    global _latest, _loads
    index = faiss.read_index(path, *args)
    if not (_settings["on_demand"] or _settings["min_nprobe"]):
        _latest = None
        return index
    name = os.path.basename(str(path))
    stored, nprobe = set_min_nprobe(faiss, index, _settings["min_nprobe"])
    rows = fallback = None
    if _settings["on_demand"]:
        fallback = add_id_map(faiss, index) or probe(index)
        if fallback is None:
            rows = Rows(index, name)
        else:
            add_id_map(faiss, index, on=False)
    _loads += 1
    wrapper = Index(index, name, rows, nprobe, stored, fallback, _loads)
    _latest = weakref.ref(wrapper)
    print(load_line(wrapper))
    return wrapper


def load_line(index):
    if index.nprobe is None:
        lists = "not IVF"
    elif index.nprobe != index.stored_nprobe:
        lists = f"nprobe {index.nprobe} (file: {index.stored_nprobe})"
    else:
        lists = f"nprobe {index.nprobe}"
    gib = index.ntotal * index.faiss_index.d * 4 / 2 ** 30
    if index.on_demand:
        rows = f"rows on demand (no {gib:.2f} GiB copy)"
    elif index.fallback:
        rows = f"full {gib:.2f} GiB copy (rows on demand unavailable: {index.fallback})"
    else:
        rows = f"full {gib:.2f} GiB copy"
    return f"[retrieval] {index.name}: {index.ntotal:,} vectors, {lists}, {rows}"


# ---------------------------------------------------------------- install


class FaissView:
    """rtrvc's `faiss`: read_index() goes through load(), everything else is faiss itself."""

    def __init__(self, faiss):
        self.faiss = faiss

    def read_index(self, path, *args):
        return load(self.faiss, path, *args)

    def __getattr__(self, name):
        if name == "faiss":
            raise AttributeError(name)
        return getattr(self.faiss, name)


def patch(module):
    if not isinstance(getattr(module, "faiss", None), FaissView):
        module.faiss = FaissView(module.faiss)


class ImportHook:
    """sys.meta_path entry: patches infer.rtrvc right after it runs (realtime_gui imports it late,
    after setting OMP_NUM_THREADS, so it can't be imported ahead of the GUI)."""

    def find_spec(self, fullname, path=None, target=None):
        if fullname != TARGET:
            return None
        spec = importlib.machinery.PathFinder.find_spec(fullname, path)
        if spec is None or not hasattr(spec.loader, "exec_module"):
            return spec
        run = spec.loader.exec_module

        def exec_module(module):
            run(module)
            patch(module)

        spec.loader.exec_module = exec_module
        return spec


def install(on_demand=None, min_nprobe=None):
    """Route rtrvc's index loading through load(). None takes the switch from the constants above.

    Call before realtime_gui (or rt_render) imports infer.rtrvc; an already imported one is patched
    in place. Returns False, and changes nothing, when both switches are off (stock retrieval).
    """
    _settings["on_demand"] = ON_DEMAND if on_demand is None else bool(on_demand)
    _settings["min_nprobe"] = MIN_NPROBE if min_nprobe is None else max(0, int(min_nprobe))
    if not (_settings["on_demand"] or _settings["min_nprobe"]):
        print("[retrieval] stock: the engine keeps a full copy of the index and each file's nprobe")
        return False
    if TARGET in sys.modules:
        patch(sys.modules[TARGET])
    if not any(isinstance(f, ImportHook) for f in sys.meta_path):
        sys.meta_path.insert(0, ImportHook())
    rows = "rows on demand" if _settings["on_demand"] else "full copy of the index"
    lists = f"nprobe at least {_settings['min_nprobe']}" if _settings["min_nprobe"] else "each file's nprobe"
    print(f"[retrieval] {rows}, {lists} (switches: vcgui/retrieval.py)")
    return True


# ---------------------------------------------------------------- counters


def stats():
    """Counters of the newest loaded index, or None (stock retrieval, or no index loaded yet).

    A new dict each call; safe from any thread at any rate (it reads numbers the audio thread bumps):
      index           the index file name
      load            1 for the first index loaded in this process, 2 for the next (Start, a voice switch)
      vectors, dim    the index size
      path            "on-demand" (rows read from the index) or "copy" (the engine's own full copy)
      fallback        why rows on demand is not used for this index, or None
      nprobe          IVF lists searched per query; stored_nprobe is the file's value (None: not IVF)
      searches        index searches since the load: one per audio block, plus the warm-up at Start
      skipped         searches where a frame got fewer than 8 neighbours: that block used no index
      search_ms       total time spent in those searches, ms (search_ms / searches = mean per block)
    """
    index = _latest() if _latest is not None else None
    if index is None:
        return None
    failure = index.rows.failure if index.rows is not None else None
    return {"index": index.name, "load": index.load, "vectors": int(index.ntotal),
            "dim": int(index.faiss_index.d), "path": "on-demand" if index.on_demand else "copy",
            "fallback": index.fallback or failure, "nprobe": index.nprobe,
            "stored_nprobe": index.stored_nprobe, "searches": index.searches, "skipped": index.skipped,
            "search_ms": round(index.search_seconds * 1000, 3)}


def skip_report(seen):
    """(console line or None, new seen): a line when more blocks were skipped since `seen`."""
    s = stats()
    if s is None:
        return None, seen
    load, reported = seen if seen is not None and seen[0] == s["load"] else (s["load"], 0)
    if s["skipped"] <= reported:
        return None, (load, reported)
    pct = 100.0 * s["skipped"] / max(1, s["searches"])
    lists = f"nprobe {s['nprobe']}" if s["nprobe"] is not None else "not IVF"
    line = (f"[retrieval] index skipped on {s['skipped'] - reported} more block(s): {s['skipped']} of "
            f"{s['searches']} ({pct:.1f}%) since {s['index']} loaded, {lists} (a frame had < 8 neighbours)")
    return line, (load, s["skipped"])


def start_reporter(interval=REPORT_SECONDS, out=print):
    """Daemon thread: every `interval` s, a console line if the engine skipped the index again."""

    def run():
        seen = None
        while True:
            time.sleep(interval)
            line, seen = skip_report(seen)
            if line:
                out(line)

    thread = threading.Thread(target=run, name="retrieval-report", daemon=True)
    thread.start()
    return thread
