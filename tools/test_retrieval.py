"""Tests for vcgui/retrieval.py with a fake faiss. No engine, GPU or real index needed (numpy is).

    python tools\\test_retrieval.py

The fake index is a small IVF: each vector sits in the list of its nearest centroid and a search
scans the nprobe nearest lists, so nprobe 1 can come back with fewer than 8 neighbours, as the
VCTK indexes do. The stub infer/rtrvc.py carries the engine's index lines (2.3.260718), and
test_engine_still_has_the_lines checks the real file still has them.
"""

import contextlib
import importlib
import io
import os
import shutil
import sys
import tempfile
import textwrap
import time
import types
import unittest

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "vcgui"))
import retrieval as rv  # noqa: E402

DIM = 16
LIST_SIZES = (3, 5, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30)  # two lists hold fewer than 8 vectors


class FakeIVF:
    """An exact IVF-Flat: lists by nearest centroid, a search scans the nprobe nearest lists.
    Like faiss, reconstruct_batch() needs the id map (make_direct_map) on an IVF index."""

    def __init__(self, vectors, centroids, nprobe=1):
        self.vectors, self.centroids, self.nprobe = vectors, centroids, nprobe
        self.ntotal, self.d = vectors.shape
        self.assign = ((vectors[:, None, :] - centroids[None]) ** 2).sum(2).argmin(1)
        self.full_copies = 0
        self.id_map = False

    def search(self, x, k):
        x = np.asarray(x, dtype=np.float32)
        distances = np.full((len(x), k), np.inf, dtype=np.float32)
        ids = np.full((len(x), k), -1, dtype=np.int64)
        for q, query in enumerate(x):
            lists = np.argsort(((self.centroids - query) ** 2).sum(1), kind="stable")[:self.nprobe]
            found = np.flatnonzero(np.isin(self.assign, lists))
            dist = ((self.vectors[found] - query) ** 2).sum(1).astype(np.float32)
            order = np.lexsort((found, dist))[:k]
            distances[q, :len(order)], ids[q, :len(order)] = dist[order], found[order]
        return distances, ids

    def make_direct_map(self, on=True):
        self.id_map = on

    def rows(self, ids):
        """Like faiss: 1-D int64 keys within 0..ntotal-1 only."""
        ids = np.asarray(ids)
        if ids.ndim != 1 or ids.dtype != np.int64:
            raise ValueError(f"reconstruct_batch needs 1-D int64 keys, got {ids.dtype} {ids.shape}")
        if ids.size and (ids.min() < 0 or ids.max() >= self.ntotal):
            raise RuntimeError("Error in faiss::DirectMap::get: invalid key")
        return self.vectors[ids].copy()

    def reconstruct_batch(self, ids):
        if not self.id_map:
            raise RuntimeError("Error in faiss::DirectMap::get at DirectMap.cpp:86: direct map not initialized")
        return self.rows(ids)

    def reconstruct_n(self, n0=0, ni=-1):
        ni = self.ntotal - n0 if ni == -1 else ni
        if (n0, ni) == (0, self.ntotal):
            self.full_copies += 1
        return self.vectors[n0:n0 + ni].copy()


class FakeFlat(FakeIVF):
    """Not an IVF index: extract_index_ivf() refuses it, and rows need no id map."""

    def make_direct_map(self, on=True):
        raise AssertionError("not an IVF index")

    def reconstruct_batch(self, ids):
        return self.rows(ids)


class NoReconstruct(FakeIVF):
    """Like an index type that can't reconstruct single rows."""

    def reconstruct_batch(self, ids):
        raise RuntimeError("Error in faiss::Index::reconstruct:\nreconstruct not implemented for this type of index")


class NoIdMap(FakeIVF):
    """An IVF index whose ids aren't 0..ntotal-1, so the array id map can't be built."""

    def make_direct_map(self, on=True):
        if on:
            raise RuntimeError("Error in DirectMap::set_type:\ndirect map supported only for sequential ids")


class Approximate(FakeIVF):
    """reconstruct_batch returns slightly different vectors (a lossy code, another decoder)."""

    def reconstruct_batch(self, ids):
        return super().reconstruct_batch(ids) + np.float32(1e-3)


STUB_RTRVC = '''
import faiss
import numpy as np


class RVC:
    """The index lines of engine/infer/rtrvc.py (2.3.260718); torch replaced by numpy."""

    def __init__(self, index_path, index_rate):
        if index_rate != 0:
            self.index = faiss.read_index(index_path)
            self.big_npy = self.index.reconstruct_n(0, self.index.ntotal)
        self.index_path = index_path
        self.index_rate = index_rate

    def change_index_rate(self, new_index_rate):
        if new_index_rate != 0 and self.index_rate == 0:
            self.index = faiss.read_index(self.index_path)
            self.big_npy = self.index.reconstruct_n(0, self.index.ntotal)
        self.index_rate = new_index_rate

    def retrieve(self, feats):
        """The retrieved features for one block, or None where the engine skips the index."""
        if hasattr(self, "index") and self.index_rate != 0:
            npy = feats.astype("float32")
            score, ix = self.index.search(npy, k=8)
            if (ix >= 0).all():
                weight = np.square(1 / score)
                weight /= weight.sum(axis=1, keepdims=True)
                npy = np.sum(
                    self.big_npy[ix] * np.expand_dims(weight, axis=2), axis=1
                )
                return npy
        return None
'''


def make_data(seed=0):
    rng = np.random.default_rng(seed)
    centroids = (rng.normal(size=(len(LIST_SIZES), DIM)) * 4).astype(np.float32)
    vectors = np.concatenate([c + rng.normal(size=(n, DIM)).astype(np.float32) * 0.5
                              for c, n in zip(centroids, LIST_SIZES)]).astype(np.float32)
    perm = rng.permutation(len(vectors))
    return vectors[perm], centroids


def make_batches(centroids, count=40, frames=21, seed=1):
    """Query blocks; every 4th one sits on a sparse list, so nprobe 1 comes back short there."""
    rng = np.random.default_rng(seed)
    batches = []
    for b in range(count):
        centre = centroids[b % 2] if b % 4 == 0 else centroids[rng.integers(2, len(centroids))]
        batches.append((centre + rng.normal(size=(frames, DIM)) * 0.5).astype(np.float32))
    return batches


class RetrievalTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="retrieval-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        os.makedirs(os.path.join(self.tmp, "infer"))
        for name, text in (("__init__.py", ""), ("rtrvc.py", STUB_RTRVC)):
            with open(os.path.join(self.tmp, "infer", name), "w", encoding="utf-8") as f:
                f.write(textwrap.dedent(text))
        self.vectors, self.centroids = make_data()
        self.batches = make_batches(self.centroids)
        self.opened, self.writes = [], []
        kinds = {"ivf1.index": (FakeIVF, 1), "ivf4.index": (FakeIVF, 4), "ivf8.index": (FakeIVF, 8),
                 "flat.index": (FakeFlat, len(LIST_SIZES)), "noreconstruct.index": (NoReconstruct, 4),
                 "noidmap.index": (NoIdMap, 4), "approx.index": (Approximate, 4)}

        def read_index(path, io_flags=0):
            cls, nprobe = kinds[path]
            index = cls(self.vectors, self.centroids, nprobe)
            self.opened.append(index)
            return index

        def extract_index_ivf(index):
            if isinstance(index, FakeFlat):
                raise RuntimeError("not an IVF index")
            return index

        self.faiss = types.ModuleType("faiss")
        self.faiss.read_index, self.faiss.extract_index_ivf = read_index, extract_index_ivf
        self.faiss.write_index = lambda *args: self.writes.append(args)
        saved_path, saved_meta = sys.path[:], sys.meta_path[:]
        saved_modules = {k: sys.modules.get(k) for k in ("faiss", "infer", "infer.rtrvc")}
        saved_settings = dict(rv._settings)

        def restore():
            sys.path[:], sys.meta_path[:] = saved_path, saved_meta
            for k, v in saved_modules.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v
            rv._settings.update(saved_settings)
            rv._latest = None

        self.addCleanup(restore)
        sys.path.insert(0, self.tmp)
        sys.modules["faiss"] = self.faiss
        rv._latest = None

    def rtrvc(self, on_demand, min_nprobe):
        """A fresh import of the stub rtrvc after install(), as realtime_gui imports it."""
        sys.meta_path[:] = [f for f in sys.meta_path if not isinstance(f, rv.ImportHook)]
        for name in ("infer.rtrvc", "infer"):
            sys.modules.pop(name, None)
        with contextlib.redirect_stdout(io.StringIO()):
            self.installed = rv.install(on_demand, min_nprobe)
        return importlib.import_module("infer.rtrvc")

    def rvc(self, module, path, index_rate=0.5):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rvc = module.RVC(path, index_rate)
        self.load_output = out.getvalue()
        return rvc

    def retrieve_all(self, rvc):
        return [rvc.retrieve(b) for b in self.batches]

    def assert_same(self, got, want):
        self.assertEqual(len(got), len(want))
        for i, (a, b) in enumerate(zip(got, want)):
            if b is None:
                self.assertIsNone(a, f"block {i}")
            else:
                self.assertIsNotNone(a, f"block {i}")
                self.assertEqual(a.dtype, b.dtype)
                self.assertTrue(np.array_equal(a, b), f"block {i} differs")

    def stock(self, path):
        rvc = self.rvc(self.rtrvc(False, 0), path)
        self.assertEqual(self.opened[-1].full_copies, 1)
        return self.retrieve_all(rvc)

    # -------- rows on demand

    def test_on_demand_matches_stock_bit_for_bit_without_the_copy(self):
        for path in ("ivf4.index", "ivf1.index", "flat.index"):  # ivf1 at its stored nprobe skips blocks
            with self.subTest(path=path):
                want = self.stock(path)
                rvc = self.rvc(self.rtrvc(True, 0), path)
                self.assertIsInstance(rvc.index, rv.Index)
                self.assertIs(rvc.big_npy, rvc.index.rows)
                self.assert_same(self.retrieve_all(rvc), want)
                self.assertEqual(self.opened[-1].full_copies, 0)  # the copy was never made
                s = rv.stats()
                self.assertEqual((s["path"], s["fallback"], s["vectors"], s["dim"]),
                                 ("on-demand", None, len(self.vectors), DIM))
                self.assertIn("rows on demand", self.load_output)
        self.assertTrue(any(b is None for b in self.stock("ivf1.index")))  # skipped blocks were covered

    def test_rows_behave_like_the_copy_for_any_ids(self):
        rvc = self.rvc(self.rtrvc(True, 0), "ivf4.index")
        for ids in (np.array([[0, 5], [7, 1]]), np.array([3, 3, 9]), 4, np.array([[-1, 0]])):
            self.assertTrue(np.array_equal(rvc.big_npy[ids], self.vectors[ids]), ids)
        self.assertEqual(self.opened[-1].full_copies, 0)

    def test_other_reconstruct_ranges_pass_through(self):
        rvc = self.rvc(self.rtrvc(True, 0), "ivf4.index")
        self.assertTrue(np.array_equal(rvc.index.reconstruct_n(3, 2), self.vectors[3:5]))
        self.assertEqual(rvc.index.d, DIM)  # other attributes are the faiss index's

    # -------- fallback

    def test_fallback_when_rows_cannot_be_read(self):
        for path, reason in (("noreconstruct.index", "reconstruct not implemented"),
                             ("noidmap.index", "no id map (RuntimeError: direct map supported only")):
            with self.subTest(path=path):
                want = self.stock(path)
                rvc = self.rvc(self.rtrvc(True, 0), path)
                self.assert_same(self.retrieve_all(rvc), want)
                self.assertEqual(self.opened[-1].full_copies, 1)  # the engine's own copy, as stock
                self.assertIsInstance(rvc.big_npy, np.ndarray)
                s = rv.stats()
                self.assertEqual(s["path"], "copy")
                self.assertIn(reason, s["fallback"])
                self.assertIn("rows on demand unavailable", self.load_output)

    def test_fallback_when_reconstructed_vectors_differ(self):
        want = self.stock("approx.index")
        rvc = self.rvc(self.rtrvc(True, 0), "approx.index")
        self.assert_same(self.retrieve_all(rvc), want)
        self.assertEqual(rv.stats()["path"], "copy")
        self.assertIn("other vectors", rv.stats()["fallback"])
        self.assertFalse(self.opened[-1].id_map)  # the unused id map was dropped again

    def test_fallback_when_reading_rows_fails_later(self):
        want = self.stock("ivf4.index")
        rvc = self.rvc(self.rtrvc(True, 0), "ivf4.index")
        got = self.retrieve_all(rvc)[:10]
        index = self.opened[-1]
        index.reconstruct_batch = lambda ids: (_ for _ in ()).throw(MemoryError("out of memory"))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            got += [rvc.retrieve(b) for b in self.batches[10:]]
        self.assert_same(got, want)
        self.assertEqual(index.full_copies, 1)  # made once, at the first failure
        s = rv.stats()
        self.assertEqual(s["path"], "copy")
        self.assertIn("MemoryError", s["fallback"])
        self.assertIn("making the full copy now", out.getvalue())

    def test_a_failed_copy_is_not_tried_again(self):
        rvc = self.rvc(self.rtrvc(True, 0), "ivf4.index")
        index, copies = self.opened[-1], []

        def fail(*args):
            copies.append(args)
            raise MemoryError("out of memory")

        index.reconstruct_batch = index.reconstruct_n = fail
        with contextlib.redirect_stdout(io.StringIO()):
            for _ in range(3):
                with self.assertRaises(MemoryError):
                    rvc.big_npy[np.zeros((2, 8), dtype=np.int64)]
        self.assertEqual(len(copies), 4)  # three row reads and one copy attempt, not three

    # -------- switch

    def test_switched_off_is_the_stock_path(self):
        module = self.rtrvc(False, 0)
        self.assertFalse(self.installed)
        self.assertIs(module.faiss, self.faiss)  # not hooked at all
        self.assertFalse(any(isinstance(f, rv.ImportHook) for f in sys.meta_path))
        rvc = self.rvc(module, "ivf1.index")
        self.assertIs(type(rvc.index), FakeIVF)
        self.assertEqual(rvc.index.nprobe, 1)
        self.assertIsInstance(rvc.big_npy, np.ndarray)
        self.assertIsNone(rv.stats())

    def test_switched_off_after_install_gives_the_bare_index(self):
        module = self.rtrvc(True, 4)
        self.assertIsInstance(module.faiss, rv.FaissView)
        self.rvc(module, "ivf1.index")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(rv.install(False, 0))
        rvc = self.rvc(module, "ivf1.index")
        self.assertIs(type(rvc.index), FakeIVF)
        self.assertEqual(rvc.index.nprobe, 1)
        self.assertIsNone(rv.stats())

    def test_defaults_come_from_the_constants(self):
        module = self.rtrvc(None, None)
        self.assertEqual(rv._settings, {"on_demand": rv.ON_DEMAND, "min_nprobe": rv.MIN_NPROBE})
        self.assertEqual(self.installed, bool(rv.ON_DEMAND or rv.MIN_NPROBE))
        self.assertIsNotNone(module)

    def test_already_imported_module_is_patched_in_place(self):
        module = self.rtrvc(False, 0)
        with contextlib.redirect_stdout(io.StringIO()):
            rv.install(True, 0)
        self.assertIsInstance(module.faiss, rv.FaissView)
        self.assertIs(module.faiss.extract_index_ivf, self.faiss.extract_index_ivf)

    # -------- nprobe

    def test_min_nprobe_raises_only_smaller_stored_values(self):
        module = self.rtrvc(True, 4)
        for path, stored, searched in (("ivf1.index", 1, 4), ("ivf4.index", 4, 4), ("ivf8.index", 8, 8),
                                       ("flat.index", None, None)):
            with self.subTest(path=path):
                rvc = self.rvc(module, path)
                s = rv.stats()
                self.assertEqual((s["stored_nprobe"], s["nprobe"]), (stored, searched))
                if stored is not None:
                    self.assertEqual(self.opened[-1].nprobe, searched)
                    self.assertEqual(rvc.index.faiss_index.nprobe, searched)
                    self.assertIn(f"nprobe {searched}" + (f" (file: {stored})" if stored != searched else ","),
                                  self.load_output)
        self.assertEqual(self.writes, [])  # in memory only: no index file is written

    def test_min_nprobe_zero_keeps_the_stored_value(self):
        rvc = self.rvc(self.rtrvc(True, 0), "ivf1.index")
        self.assertEqual((rv.stats()["stored_nprobe"], rv.stats()["nprobe"]), (1, 1))
        self.assertEqual(rvc.index.nprobe, 1)

    def test_min_nprobe_alone_keeps_the_engine_copy(self):
        rvc = self.rvc(self.rtrvc(False, 4), "ivf1.index")
        self.assertTrue(self.installed)
        self.assertIsInstance(rvc.big_npy, np.ndarray)
        self.assertEqual(self.opened[-1].full_copies, 1)
        self.assertEqual((rv.stats()["path"], rv.stats()["nprobe"]), ("copy", 4))

    # -------- counters

    def test_skipped_blocks_are_counted(self):
        want = self.stock("ivf1.index")
        skipped = sum(b is None for b in want)
        self.assertGreater(skipped, 0)
        for on_demand in (True, False):
            with self.subTest(on_demand=on_demand):
                rvc = self.rvc(self.rtrvc(on_demand, 0 if on_demand else 1), "ivf1.index")
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    self.retrieve_all(rvc)
                self.assertEqual(out.getvalue(), "")  # the audio path prints nothing, skipped or not
                s = rv.stats()
                self.assertEqual((s["searches"], s["skipped"]), (len(self.batches), skipped))
                self.assertGreater(s["search_ms"], 0)
        rvc = self.rvc(self.rtrvc(True, 4), "ivf1.index")
        got = self.retrieve_all(rvc)
        self.assertFalse(any(b is None for b in got))  # nprobe 4 finds 8 neighbours everywhere
        self.assertEqual((rv.stats()["searches"], rv.stats()["skipped"]), (len(self.batches), 0))

    def test_change_index_rate_loads_through_the_adapter(self):
        module = self.rtrvc(True, 4)
        rvc = self.rvc(module, "ivf1.index", index_rate=0)
        self.assertFalse(hasattr(rvc, "index"))
        self.assertIsNone(rv.stats())
        with contextlib.redirect_stdout(io.StringIO()):
            rvc.change_index_rate(0.5)
        self.assertIsInstance(rvc.index, rv.Index)
        self.assertEqual((rv.stats()["nprobe"], rv.stats()["path"]), (4, "on-demand"))

    def test_skip_report(self):
        module = self.rtrvc(True, 0)
        rvc = self.rvc(module, "ivf1.index")
        line, seen = rv.skip_report(None)
        self.assertIsNone(line)
        self.retrieve_all(rvc)
        line, seen = rv.skip_report(seen)
        s = rv.stats()
        self.assertIn(f"{s['skipped']} of {s['searches']}", line)
        self.assertIn("nprobe 1", line)
        self.assertEqual(rv.skip_report(seen), (None, seen))  # nothing new: no line
        rvc.retrieve(self.batches[0])  # a sparse-list block: skipped again
        line, seen = rv.skip_report(seen)
        self.assertIn("1 more block", line)
        rvc = self.rvc(module, "ivf1.index")  # a new load starts from zero
        self.assertIsNone(rv.skip_report(seen)[0])
        rvc.retrieve(self.batches[0])
        self.assertIn("1 more block(s): 1 of 1", rv.skip_report(seen)[0])

    def test_reporter_thread_prints_outside_the_audio_thread(self):
        rvc = self.rvc(self.rtrvc(True, 0), "ivf1.index")
        lines = []
        rv.start_reporter(interval=0.05, out=lines.append)
        self.retrieve_all(rvc)
        deadline = time.monotonic() + 5
        while not lines and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertTrue(lines and lines[0].startswith("[retrieval] index skipped"), lines)

    def test_stats_drop_the_index(self):
        self.rvc(self.rtrvc(True, 0), "ivf4.index")  # nothing keeps this RVC
        self.assertIsNone(rv.stats())  # stats() holds only a weak reference to its index


class EngineAnchorTest(unittest.TestCase):
    def test_engine_still_has_the_lines(self):
        path = os.path.join(REPO, "engine", "infer", "rtrvc.py")
        if not os.path.isfile(path):
            self.skipTest("engine not installed")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        for line in ("import faiss",
                     "self.index = faiss.read_index(index_path)",
                     "self.big_npy = self.index.reconstruct_n(0, self.index.ntotal)",
                     "self.index = faiss.read_index(self.index_path)",
                     "score, ix = self.index.search(npy, k=8)",
                     "if (ix >= 0).all():",
                     "self.big_npy[ix] * np.expand_dims(weight, axis=2), axis=1"):
            self.assertIn(line, text)
        self.assertEqual(text.count("big_npy"), 3)  # assigned twice, read once: nothing else uses it
        with open(os.path.join(REPO, "engine", "realtime_gui.py"), encoding="utf-8") as f:
            self.assertIn("from infer import rtrvc", f.read())  # the module name the import hook waits for


if __name__ == "__main__":
    unittest.main(verbosity=2)
