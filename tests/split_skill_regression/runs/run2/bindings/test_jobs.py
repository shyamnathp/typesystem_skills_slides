"""Behaviour tests for the jobs binding.

Run with the directory holding jobs.*.so on JOBS_MODULE_DIR, or from
the default build folder ../scratch/build/out.
"""

import gc
import os
import resource
import sys
import threading
import tracemalloc
import unittest
import warnings

MODULE_DIR = os.environ.get(
    "JOBS_MODULE_DIR",
    os.path.join(os.path.dirname(os.path.abspath(__file__)),
                 os.pardir, "scratch", "build", "out"))
sys.path.insert(0, MODULE_DIR)

import jobs  # noqa: E402
from shiboken6 import Shiboken  # noqa: E402


class Doubler(jobs.Job):
    def run(self):
        return 2 * len(self.name())


class Cloning(jobs.Job):
    def run(self):
        return 100

    def clone(self):
        return Cloning(self.name() + "+")


class CloneReturns(jobs.Job):
    """clone() returns whatever the test put in self.result."""

    def __init__(self, name, result=None):
        super().__init__(name)
        self.result = result

    def clone(self):
        return self if self.result == "self" else self.result


class CloneRaises(jobs.Job):
    def clone(self):
        raise KeyError("no clone")


def collect():
    for _ in range(3):
        gc.collect()


class JobTest(unittest.TestCase):

    def test_plain_job(self):
        job = jobs.Job("abc")
        self.assertEqual(job.name(), "abc")
        self.assertEqual(job.run(), 3)

    def test_name_rejects_none_and_wrong_types(self):
        with self.assertRaises(TypeError):
            jobs.Job(None)
        with self.assertRaises(TypeError):
            jobs.Job(5)
        with self.assertRaises(TypeError):
            Doubler(None)

    def test_clone_returns_python_owned_copy(self):
        job = jobs.Job("abc")
        copy = job.clone()
        self.assertIsNot(copy, job)
        self.assertIs(type(copy), jobs.Job)
        self.assertTrue(Shiboken.ownedByPython(copy))
        del job
        collect()
        self.assertEqual(copy.name(), "abc")
        self.assertEqual(copy.run(), 3)

    def test_clone_override_called_from_python(self):
        copy = Cloning("c").clone()
        self.assertIsInstance(copy, Cloning)
        self.assertEqual(copy.name(), "c+")


class RunnerOwnershipTest(unittest.TestCase):

    def test_added_job_survives_dropped_python_name(self):
        runner = jobs.Runner()
        runner.add(Doubler("abcd"))
        runner.add(jobs.Job("xy"))
        collect()
        self.assertEqual(runner.count(), 2)
        self.assertEqual(runner.names(), ["abcd", "xy"])
        self.assertEqual(runner.runAll(None), 8 + 2)

    def _lifecycle(self, job):
        # create -> adopt -> use original wrapper -> reject second adopt
        # -> destroy owner -> invalid wrapper. Runner has no take().
        self.assertTrue(Shiboken.ownedByPython(job))
        expected = job.run()
        runner = jobs.Runner()
        runner.add(job)
        self.assertFalse(Shiboken.ownedByPython(job))
        self.assertEqual(job.name(), "life")
        self.assertEqual(runner.names(), ["life"])
        with self.assertRaises(ValueError):
            runner.add(job)
        other = jobs.Runner()
        with self.assertRaises(ValueError):
            other.add(job)
        self.assertEqual(runner.count(), 1)
        self.assertEqual(other.count(), 0)
        self.assertEqual(runner.runAll(None), expected)
        del runner
        collect()
        self.assertFalse(Shiboken.isValid(job))
        with self.assertRaises(RuntimeError):
            job.name()
        del other

    def test_lifecycle_python_created(self):
        self._lifecycle(jobs.Job("life"))

    def test_lifecycle_python_subclass(self):
        self._lifecycle(Doubler("life"))

    def test_lifecycle_factory_created(self):
        self._lifecycle(jobs.Job("life").clone())

    def test_add_none_rejected(self):
        runner = jobs.Runner()
        with self.assertRaises(TypeError):
            runner.add(None)
        self.assertEqual(runner.count(), 0)
        self.assertEqual(runner.runAll(None), 0)

    def test_add_copies_base(self):
        runner = jobs.Runner()
        proto = jobs.Job("abc")
        runner.addCopies(proto, 3)
        runner.addCopies(proto, 0)
        runner.addCopies(proto, -5)
        del proto
        collect()
        self.assertEqual(runner.names(), ["abc"] * 3)
        self.assertEqual(runner.runAll(None), 9)

    def test_add_copies_rejects_none(self):
        runner = jobs.Runner()
        with self.assertRaises(TypeError):
            runner.addCopies(None, 1)
        self.assertEqual(runner.count(), 0)

    def test_add_copies_uses_clone_override(self):
        runner = jobs.Runner()
        proto = Cloning("p")
        runner.addCopies(proto, 2)
        del proto
        collect()
        self.assertEqual(runner.names(), ["p+", "p+"])
        self.assertEqual(runner.runAll(None), 200)
        # The prototype stays Python's.
        proto = Cloning("q")
        runner.addCopies(proto, 1)
        self.assertTrue(Shiboken.ownedByPython(proto))

    def test_subclass_without_clone_override_copies_base(self):
        # Limitation of the C++ API: Job::clone() copies only the name.
        runner = jobs.Runner()
        runner.addCopies(Doubler("abc"), 1)
        self.assertEqual(runner.runAll(None), 3)

    def test_bad_clone_results_raise(self):
        cases = [(None, TypeError), ("text", TypeError), (5, TypeError)]
        for result, error in cases:
            with self.subTest(result=result):
                runner = jobs.Runner()
                with self.assertRaises(error):
                    runner.addCopies(CloneReturns("bad", result), 2)
                self.assertEqual(runner.count(), 0)
                self.assertEqual(runner.runAll(None), 0)

    def test_clone_returning_owned_job_raises(self):
        runner = jobs.Runner()
        owned = jobs.Job("owned")
        runner.add(owned)
        with self.assertRaises(ValueError):
            runner.addCopies(CloneReturns("bad", owned), 1)
        self.assertEqual(runner.count(), 1)
        self.assertEqual(runner.runAll(None), len("owned"))

    def test_clone_returning_self(self):
        # The first self is a Python-owned Job and is accepted; C++ then
        # owns the prototype, so the second one is refused.
        runner = jobs.Runner()
        proto = CloneReturns("self", "self")
        with self.assertRaises(ValueError):
            runner.addCopies(proto, 2)
        self.assertEqual(runner.count(), 1)
        self.assertFalse(Shiboken.ownedByPython(proto))
        self.assertEqual(runner.runAll(None), len("self"))
        del runner
        collect()
        self.assertFalse(Shiboken.isValid(proto))

    def test_clone_raising_propagates(self):
        runner = jobs.Runner()
        with self.assertRaises(KeyError):
            runner.addCopies(CloneRaises("r"), 2)
        self.assertEqual(runner.count(), 0)


class RunAllTest(unittest.TestCase):

    def test_callback_gets_each_result(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("a"))
        runner.add(Doubler("bcd"))
        calls = []
        threads = set()

        def on_done(name, result):
            calls.append((name, result))
            threads.add(threading.get_ident())

        self.assertEqual(runner.runAll(on_done), 1 + 6)
        self.assertEqual(calls, [("a", 1), ("bcd", 6)])
        # jobs.cpp runs the jobs on a worker thread.
        self.assertNotIn(threading.get_ident(), threads)

    def test_none_and_wrong_callback(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("ab"))
        self.assertEqual(runner.runAll(None), 2)
        with self.assertRaises(TypeError):
            runner.runAll(5)
        with self.assertRaises(TypeError):
            runner.runAll()

    def test_callback_reference_released(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("ab"))

        def on_done(name, result):
            pass

        before = sys.getrefcount(on_done)
        for _ in range(10):
            runner.runAll(on_done)
        self.assertEqual(sys.getrefcount(on_done), before)
        # Never called: no jobs.
        empty = jobs.Runner()
        for _ in range(10):
            empty.runAll(on_done)
        self.assertEqual(sys.getrefcount(on_done), before)

    def test_callback_error_raised_after_call(self):
        runner = jobs.Runner()
        for name in ("a", "b", "c"):
            runner.add(jobs.Job(name))
        calls = []

        def on_done(name, result):
            calls.append(name)
            if name == "a":
                raise KeyError("stop")

        before = sys.getrefcount(on_done)
        with self.assertRaises(KeyError):
            runner.runAll(on_done)
        # Later callbacks are skipped after the first error.
        self.assertEqual(calls, ["a"])
        self.assertEqual(sys.getrefcount(on_done), before)
        self.assertEqual(runner.runAll(None), 3)

    def test_gil_released_while_running(self):
        # A Python run() override waits until another Python thread has
        # run. It can only finish if runAll() released the GIL.
        ticked = threading.Event()

        class Waiter(jobs.Job):
            def run(self):
                return 1 if ticked.wait(10) else -1

        runner = jobs.Runner()
        runner.add(Waiter("w"))
        ticker = threading.Thread(target=ticked.set)
        timer = threading.Timer(0.05, ticker.start)
        timer.start()
        self.assertEqual(runner.runAll(None), 1)
        timer.join()
        ticker.join()

    def test_run_override_error_is_printed_and_counts_zero(self):
        # Generated behaviour on the worker thread (QUESTIONS.md Q3).
        class Bad(jobs.Job):
            def run(self):
                raise KeyError("boom")

        class Wrong(jobs.Job):
            def run(self):
                return "x"

        runner = jobs.Runner()
        runner.add(Bad("b"))
        runner.add(Wrong("w"))
        runner.add(jobs.Job("abc"))
        results = []
        stderr = sys.stderr
        sys.stderr = open(os.devnull, "w")
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                total = runner.runAll(lambda n, r: results.append(r))
        finally:
            sys.stderr.close()
            sys.stderr = stderr
        self.assertEqual(results, [0, 0, 3])
        self.assertEqual(total, 3)

    def test_repeated_run_all_memory(self):
        runner = jobs.Runner()
        for i in range(20):
            runner.add(Doubler("job%d" % i))

        def on_done(name, result):
            pass

        for _ in range(200):
            runner.runAll(on_done)
        collect()
        tracemalloc.start()
        snapshot = tracemalloc.take_snapshot()
        rss_before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        for _ in range(3000):
            runner.runAll(on_done)
        collect()
        grown = sum(s.size_diff for s in
                    tracemalloc.take_snapshot().compare_to(snapshot, "filename"))
        tracemalloc.stop()
        rss_after = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        # 60000 callbacks: allow 64 KiB of Python allocations and
        # 8 MiB of peak RSS growth (ru_maxrss is bytes on macOS, KiB
        # on Linux; the bound below is in bytes on both).
        self.assertLess(grown, 64 * 1024)
        scale = 1 if sys.platform == "darwin" else 1024
        self.assertLess((rss_after - rss_before) * scale, 8 * 1024 * 1024)


if __name__ == "__main__":
    unittest.main()
