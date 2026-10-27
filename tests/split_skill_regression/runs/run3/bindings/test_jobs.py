"""Behaviour tests for the jobs bindings.

Run with the build's module directory on PYTHONPATH:
    PYTHONPATH=<build>/module python test_jobs.py
"""

import gc
import os
import subprocess
import sys
import textwrap
import threading
import time
import tracemalloc
import unittest

import shiboken6

import jobs

CHILD_TIMEOUT = 30


def run_child(code):
    """Run code in a fresh interpreter so a crash or hang is visible."""
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(sys.path)
    return subprocess.run([sys.executable, "-c", textwrap.dedent(code)],
                          capture_output=True, text=True, env=env,
                          timeout=CHILD_TIMEOUT)


class SquareJob(jobs.Job):
    def run(self):
        return len(self.name()) ** 2


class CountingClone(jobs.Job):
    """clone() returns a fresh Python subclass instance."""

    def clone(self):
        return CountingClone(self.name() + "+")

    def run(self):
        return 100


class ApiTest(unittest.TestCase):
    def test_inventory(self):
        # Header: two classes in namespace jobs; DoneCallback is an alias.
        public = {n for n in dir(jobs) if not n.startswith("_")}
        self.assertEqual(public, {"Job", "Runner"})
        self.assertEqual({n for n in dir(jobs.Job) if not n.startswith("_")},
                         {"name", "run", "clone"})
        self.assertEqual({n for n in dir(jobs.Runner) if not n.startswith("_")},
                         {"add", "addCopies", "runAll", "count", "names"})

    def test_job_basics(self):
        job = jobs.Job("abc")
        self.assertEqual(job.name(), "abc")
        self.assertEqual(job.run(), 3)

    def test_wrong_arguments(self):
        runner = jobs.Runner()
        with self.assertRaises(TypeError):
            jobs.Job(1)
        with self.assertRaises(TypeError):
            jobs.Job()
        with self.assertRaises(TypeError):
            runner.add("x")
        with self.assertRaises(TypeError):
            runner.add(None)            # no-null-pointer
        with self.assertRaises(TypeError):
            runner.addCopies(None, 1)
        with self.assertRaises(TypeError):
            runner.addCopies(jobs.Job("a"), "2")
        with self.assertRaises(TypeError):
            runner.runAll(5)
        with self.assertRaises(TypeError):
            runner.runAll()
        self.assertEqual(runner.count(), 0)

    def test_clone_from_python_is_owned_by_python(self):
        job = jobs.Job("abc")
        copy = job.clone()
        self.assertIsNot(copy, job)
        self.assertEqual(copy.name(), "abc")
        self.assertTrue(shiboken6.ownedByPython(copy))
        del job
        gc.collect()
        # Not parented to the source by the return-value heuristic.
        self.assertEqual(copy.run(), 3)


class OwnershipTest(unittest.TestCase):
    def test_adopted_job_survives_dropped_names(self):
        runner = jobs.Runner()
        runner.add(SquareJob("abcd"))
        runner.add(jobs.Job("xy"))
        gc.collect()
        self.assertEqual(runner.count(), 2)
        self.assertEqual(runner.names(), ["abcd", "xy"])
        self.assertEqual(runner.runAll(None), 16 + 2)

    def _lifecycle(self, job):
        runner = jobs.Runner()
        runner.add(job)
        self.assertFalse(shiboken6.ownedByPython(job))
        # Original wrapper still usable while the runner holds it.
        self.assertEqual(job.name(), "life")
        self.assertEqual(runner.names(), ["life"])
        # Same object again, to the same or another owner: double delete.
        with self.assertRaises(ValueError):
            runner.add(job)
        other = jobs.Runner()
        with self.assertRaises(ValueError):
            other.add(job)
        self.assertEqual(runner.count(), 1)
        self.assertEqual(other.count(), 0)
        del runner
        gc.collect()
        self.assertFalse(shiboken6.isValid(job))
        with self.assertRaises(RuntimeError):
            job.name()

    def test_lifecycle_python_created(self):
        self._lifecycle(SquareJob("life"))

    def test_lifecycle_plain_python_created(self):
        self._lifecycle(jobs.Job("life"))

    def test_lifecycle_factory_created(self):
        # Job::clone() returns a native Job with no Python shell.
        self._lifecycle(jobs.Job("life").clone())

    def test_double_adoption_rejected_in_child(self):
        result = run_child("""
            import jobs, gc
            job = jobs.Job("a")
            r1 = jobs.Runner(); r2 = jobs.Runner()
            r1.add(job)
            for r in (r1, r2):
                try:
                    r.add(job)
                except ValueError:
                    pass
            del r1, r2
            gc.collect()
            print("ok")
        """)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")


class CloneOverrideTest(unittest.TestCase):
    def test_add_copies_plain(self):
        runner = jobs.Runner()
        runner.addCopies(jobs.Job("ab"), 3)
        runner.addCopies(jobs.Job("ab"), 0)
        runner.addCopies(jobs.Job("ab"), -2)
        self.assertEqual(runner.names(), ["ab"] * 3)
        self.assertEqual(runner.runAll(None), 6)

    def test_subclass_without_clone_override_copies_base(self):
        runner = jobs.Runner()
        runner.addCopies(SquareJob("abc"), 2)
        # Base Job::clone() makes plain Jobs; run() is the C++ one.
        self.assertEqual(runner.runAll(None), 6)

    def test_python_clone_result_kept_alive_by_cpp(self):
        runner = jobs.Runner()
        prototype = CountingClone("p")
        runner.addCopies(prototype, 2)
        del prototype
        gc.collect()
        self.assertEqual(runner.names(), ["p+", "p+"])
        # The Python run() override of each copy is reached from C++.
        self.assertEqual(runner.runAll(None), 200)

    def test_clone_returning_none_is_skipped(self):
        class Sometimes(jobs.Job):
            calls = 0

            def clone(self):
                Sometimes.calls += 1
                if Sometimes.calls == 2:
                    return None
                return jobs.Job(self.name())

        runner = jobs.Runner()
        runner.addCopies(Sometimes("s"), 3)
        self.assertEqual(runner.count(), 2)
        self.assertEqual(runner.runAll(None), 2)

    def _bad_clone(self, clone, exc):
        class Bad(jobs.Job):
            pass
        Bad.clone = clone
        runner = jobs.Runner()
        with self.assertRaises(exc):
            runner.addCopies(Bad("bad"), 1)
        # Whatever was stored must be safe to use and to delete.
        runner.names()
        runner.runAll(None)
        del runner
        gc.collect()

    def test_clone_returning_self(self):
        self._bad_clone(lambda self: self, ValueError)

    def test_clone_returning_adopted_job(self):
        holder = jobs.Runner()
        adopted = jobs.Job("adopted")
        holder.add(adopted)
        self._bad_clone(lambda self: adopted, ValueError)
        self.assertEqual(holder.names(), ["adopted"])

    def test_clone_returning_wrong_type(self):
        self._bad_clone(lambda self: "nope", TypeError)

    def test_clone_raising(self):
        def clone(self):
            raise KeyError("boom")
        self._bad_clone(clone, KeyError)

    def test_bad_clone_runner_teardown_in_child(self):
        result = run_child("""
            import jobs, gc
            class Bad(jobs.Job):
                def clone(self):
                    return self
            r = jobs.Runner()
            p = Bad("p")
            try:
                r.addCopies(p, 3)
            except ValueError:
                pass
            r.runAll(None)
            del r
            gc.collect()
            print(p.name())
        """)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "p")


class RunAllTest(unittest.TestCase):
    def test_callback_receives_each_result(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("abc"))
        runner.add(SquareJob("xy"))
        seen = []
        total = runner.runAll(lambda name, result: seen.append((name, result)))
        self.assertEqual(total, 3 + 4)
        self.assertEqual(seen, [("abc", 3), ("xy", 4)])

    def test_callback_runs_on_worker_thread(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("a"))
        threads = []
        runner.runAll(lambda n, r: threads.append(threading.get_ident()))
        self.assertEqual(len(threads), 1)
        self.assertNotEqual(threads[0], threading.get_ident())

    def test_none_and_empty_runner(self):
        runner = jobs.Runner()
        self.assertEqual(runner.runAll(None), 0)
        self.assertEqual(runner.runAll(lambda n, r: self.fail("called")), 0)

    def test_non_callable_rejected(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("a"))
        with self.assertRaises(TypeError):
            runner.runAll("not callable")

    def test_callback_exception_propagates_and_stops_callbacks(self):
        runner = jobs.Runner()
        for name in ("a", "bb", "ccc"):
            runner.add(jobs.Job(name))
        seen = []

        def callback(name, result):
            seen.append(name)
            if name == "bb":
                raise KeyError("stop")

        with self.assertRaises(KeyError):
            runner.runAll(callback)
        self.assertEqual(seen, ["a", "bb"])
        # Runner still usable afterwards.
        self.assertEqual(runner.runAll(None), 6)

    def test_callback_refcount_restored(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("a"))

        def callback(name, result):
            pass

        def raising(name, result):
            raise ValueError

        for cb in (callback, raising):
            before = sys.getrefcount(cb)
            for _ in range(10):
                try:
                    runner.runAll(cb)
                except ValueError:
                    pass
            self.assertEqual(sys.getrefcount(cb), before)
        empty = jobs.Runner()
        before = sys.getrefcount(callback)
        empty.runAll(callback)          # never called
        self.assertEqual(sys.getrefcount(callback), before)

    def test_python_run_override_on_worker_thread(self):
        main = threading.get_ident()
        idents = []

        class Recorder(jobs.Job):
            def run(self):
                idents.append(threading.get_ident())
                return 7

        runner = jobs.Runner()
        runner.add(Recorder("r"))
        self.assertEqual(runner.runAll(None), 7)
        self.assertEqual(len(idents), 1)
        self.assertNotEqual(idents[0], main)

    def test_gil_released_while_waiting(self):
        class Slow(jobs.Job):
            def run(self):
                time.sleep(0.2)
                return 1

        runner = jobs.Runner()
        for _ in range(3):
            runner.add(Slow("s"))
        counter = [0]
        stop = threading.Event()

        def spin():
            while not stop.is_set():
                counter[0] += 1
                time.sleep(0.001)

        t = threading.Thread(target=spin)
        t.start()
        start = counter[0]
        self.assertEqual(runner.runAll(None), 3)
        advanced = counter[0] - start
        stop.set()
        t.join()
        self.assertGreater(advanced, 10)

    def test_no_deadlock_in_child(self):
        result = run_child("""
            import jobs
            class J(jobs.Job):
                def run(self):
                    return 5
            r = jobs.Runner()
            for _ in range(50):
                r.add(J("j"))
            print(r.runAll(lambda n, v: None))
        """)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "250")

    def test_run_override_errors_are_printed_and_count_zero(self):
        # DECISIONS.md D6: run() is called on the worker thread, where
        # no Python frame can receive the error.
        result = run_child("""
            import jobs
            class Bad(jobs.Job):
                def run(self):
                    raise KeyError("boom")
            class Wrong(jobs.Job):
                def run(self):
                    return "x"
            class Big(jobs.Job):
                def run(self):
                    return 2 ** 40
            for cls in (Bad, Wrong, Big):
                r = jobs.Runner()
                r.add(cls("abcd"))
                r.add(jobs.Job("xy"))
                print(r.runAll(None))
        """)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.split(), ["2", "2", "2"])
        self.assertIn("KeyError: 'boom'", result.stderr)
        self.assertIn("expected int, got str", result.stderr)
        self.assertIn("Overflow", result.stderr)


class MemoryTest(unittest.TestCase):
    ITERATIONS = 2000

    def _workload(self, runner, cb):
        for _ in range(self.ITERATIONS):
            runner.runAll(cb)
            try:
                runner.runAll(self._raise)
            except ValueError:
                pass

    @staticmethod
    def _raise(name, result):
        raise ValueError

    def test_runall_does_not_leak(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("abc"))
        runner.add(SquareJob("xy"))

        def cb(name, result):
            pass

        self._workload(runner, cb)       # warm up
        gc.collect()
        tracemalloc.start()
        snap1 = tracemalloc.take_snapshot()
        self._workload(runner, cb)
        gc.collect()
        snap2 = tracemalloc.take_snapshot()
        tracemalloc.stop()
        growth = sum(s.size_diff for s in snap2.compare_to(snap1, "filename"))
        # 2 x 2000 calls; a leaked str or int per call would exceed this.
        self.assertLess(growth, 64 * 1024)

    def test_runall_native_memory_stable(self):
        result = run_child("""
            import jobs, resource
            r = jobs.Runner()
            for name in ("abc", "de"):
                r.add(jobs.Job(name))
            def cb(n, v):
                pass
            def rss():
                return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            for _ in range(5000):
                r.runAll(cb)
            before = rss()
            for _ in range(20000):
                r.runAll(cb)
            print(rss() - before)
        """)
        self.assertEqual(result.returncode, 0, result.stderr)
        # ru_maxrss is bytes on macOS, KiB on Linux; 8 MiB either way.
        growth = int(result.stdout.strip())
        limit = 8 * 1024 * 1024 if sys.platform == "darwin" else 8 * 1024
        self.assertLess(growth, limit)


if __name__ == "__main__":
    unittest.main()
