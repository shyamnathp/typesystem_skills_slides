"""Behaviour tests for the jobs binding.

Run with the build directory on sys.path, for example
    PYTHONPATH=../build python test_jobs.py
Tests that can crash, hang or print to stderr run in a child
interpreter, so a crash shows up as a return code.
"""

import gc
import os
import subprocess
import sys
import textwrap
import threading
import unittest

import jobs
from shiboken6 import Shiboken

CHILD_TIMEOUT = 60


def run_child(code):
    """Run code in a fresh interpreter, return (returncode, out, err)."""
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(p for p in sys.path if p)
    proc = subprocess.run([sys.executable, "-c", textwrap.dedent(code)],
                          capture_output=True, text=True, env=env,
                          timeout=CHILD_TIMEOUT)
    return proc.returncode, proc.stdout, proc.stderr


class Fixed(jobs.Job):
    """Python job with a fixed result and a clone() override."""

    def __init__(self, name, value):
        super().__init__(name)
        self.value = value

    def run(self):
        return self.value

    def clone(self):
        return Fixed(self.name(), self.value)


class JobTest(unittest.TestCase):

    def test_base_job(self):
        job = jobs.Job("abc")
        self.assertEqual(job.name(), "abc")
        self.assertEqual(job.run(), 3)

    def test_wrong_constructor_arguments(self):
        with self.assertRaises(TypeError):
            jobs.Job()
        with self.assertRaises(TypeError):
            jobs.Job(5)

    def test_clone_called_from_python_is_owned_by_python(self):
        job = jobs.Job("abcd")
        copy = job.clone()
        self.assertIsInstance(copy, jobs.Job)
        self.assertIsNot(copy, job)
        self.assertTrue(Shiboken.ownedByPython(copy))
        # Not parented to the source: it survives the source.
        del job
        gc.collect()
        self.assertEqual(copy.name(), "abcd")
        self.assertEqual(copy.run(), 4)

    def test_python_override_called_from_python(self):
        job = Fixed("x", 7)
        self.assertEqual(job.run(), 7)
        self.assertEqual(jobs.Job.run(job), 1)  # C++ base implementation
        copy = job.clone()
        self.assertIsInstance(copy, Fixed)
        self.assertEqual(copy.value, 7)


class RunnerTest(unittest.TestCase):

    def test_add_keeps_job_alive(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("xx"))
        runner.add(Fixed("py", 10))
        gc.collect()
        self.assertEqual(runner.count(), 2)
        self.assertEqual(runner.names(), ["xx", "py"])
        # The Python override must still be reachable from C++.
        self.assertEqual(runner.runAll(None), 2 + 10)

    def test_add_rejects_none(self):
        runner = jobs.Runner()
        with self.assertRaises(TypeError):
            runner.add(None)
        self.assertEqual(runner.count(), 0)

    def test_add_rejects_second_owner(self):
        job = jobs.Job("a")
        first = jobs.Runner()
        first.add(job)
        with self.assertRaises(ValueError):
            first.add(job)
        second = jobs.Runner()
        with self.assertRaises(ValueError):
            second.add(job)
        self.assertEqual(first.count(), 1)
        self.assertEqual(second.count(), 0)

    def test_add_rejects_job_already_given_to_cpp(self):
        # A Python clone() result that addCopies() handed to C++.
        kept = []

        class Keeper(Fixed):
            def clone(self):
                result = Fixed(self.name(), self.value)
                kept.append(result)
                return result

        runner = jobs.Runner()
        runner.addCopies(Keeper("k", 1), 1)
        self.assertEqual(runner.count(), 1)
        other = jobs.Runner()
        with self.assertRaises(ValueError):
            other.add(kept[0])
        self.assertEqual(other.count(), 0)

    def test_lifecycle_python_created(self):
        job = Fixed("p", 3)
        runner = jobs.Runner()
        runner.add(job)
        self.assertEqual(job.name(), "p")  # original wrapper still usable
        self.assertEqual(runner.runAll(None), 3)
        del runner
        gc.collect()
        with self.assertRaises(RuntimeError):
            job.name()  # C++ object deleted by ~Runner

    def test_lifecycle_factory_created(self):
        copy = jobs.Job("fact").clone()  # native object, no Python shell
        runner = jobs.Runner()
        runner.add(copy)
        self.assertEqual(copy.name(), "fact")
        self.assertEqual(runner.names(), ["fact"])
        self.assertEqual(runner.runAll(None), 4)
        del runner
        gc.collect()
        with self.assertRaises(RuntimeError):
            copy.name()

    def test_runner_without_jobs(self):
        runner = jobs.Runner()
        self.assertEqual(runner.count(), 0)
        self.assertEqual(runner.names(), [])
        self.assertEqual(runner.runAll(None), 0)

    def test_add_copies_of_base_job(self):
        proto = jobs.Job("abc")
        runner = jobs.Runner()
        runner.addCopies(proto, 3)
        runner.addCopies(proto, 0)
        runner.addCopies(proto, -2)
        self.assertEqual(runner.count(), 3)
        self.assertTrue(Shiboken.ownedByPython(proto))
        self.assertEqual(proto.name(), "abc")
        self.assertEqual(runner.runAll(None), 9)

    def test_add_copies_uses_python_clone_override(self):
        proto = Fixed("p", 5)
        runner = jobs.Runner()
        runner.addCopies(proto, 4)
        del proto
        gc.collect()
        # The Python copies must stay alive while C++ holds them.
        self.assertEqual(runner.count(), 4)
        self.assertEqual(runner.runAll(None), 20)
        del runner
        gc.collect()

    def test_add_copies_without_clone_override_slices(self):
        class NoClone(jobs.Job):
            def run(self):
                return 100

        runner = jobs.Runner()
        runner.addCopies(NoClone("abcde"), 2)
        # Library behaviour: Job::clone() makes a plain Job.
        self.assertEqual(runner.runAll(None), 2 * 5)

    def test_bad_clone_override_results(self):
        class BadClone(jobs.Job):
            def __init__(self, name, result):
                super().__init__(name)
                self.result = result

            def clone(self):
                return self.result

        runner = jobs.Runner()
        with self.assertRaises(TypeError):
            runner.addCopies(BadClone("n", None), 2)
        with self.assertRaises(TypeError):
            runner.addCopies(BadClone("s", "text"), 1)
        owned_elsewhere = jobs.Job("owned")
        holder = jobs.Runner()
        holder.add(owned_elsewhere)
        with self.assertRaises(ValueError):
            runner.addCopies(BadClone("o", owned_elsewhere), 1)
        self.assertEqual(runner.count(), 0)
        self.assertEqual(holder.runAll(None), 5)

    def test_clone_override_returning_self(self):
        class SelfClone(jobs.Job):
            def clone(self):
                return self

        proto = SelfClone("self")
        runner = jobs.Runner()
        # First call hands proto itself to C++; the second call sees
        # that Python no longer owns it and is rejected.
        with self.assertRaises(ValueError):
            runner.addCopies(proto, 2)
        self.assertEqual(runner.count(), 1)
        self.assertEqual(runner.runAll(None), 4)
        del runner
        gc.collect()
        with self.assertRaises(RuntimeError):
            proto.name()

    def test_clone_override_raising(self):
        class RaisingClone(jobs.Job):
            def clone(self):
                raise KeyError("no clone")

        runner = jobs.Runner()
        with self.assertRaises(KeyError):
            runner.addCopies(RaisingClone("r"), 2)
        self.assertEqual(runner.count(), 0)

    def test_run_all_callback(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("ab"))
        runner.add(Fixed("py", 7))
        calls = []
        threads = set()

        def on_done(name, result):
            calls.append((name, result))
            threads.add(threading.get_ident())

        self.assertEqual(runner.runAll(on_done), 9)
        self.assertEqual(calls, [("ab", 2), ("py", 7)])
        # Called on the library's worker thread, not this one.
        self.assertNotIn(threading.get_ident(), threads)

    def test_run_all_wrong_arguments(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("a"))
        with self.assertRaises(TypeError):
            runner.runAll(5)
        with self.assertRaises(TypeError):
            runner.runAll()
        with self.assertRaises(TypeError):
            runner.runAll(lambda n, r: None, 1)

    def test_callback_wrong_arity_continues(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("abc"))
        unraisable = []
        old = sys.unraisablehook
        sys.unraisablehook = unraisable.append
        try:
            self.assertEqual(runner.runAll(lambda: None), 3)
        finally:
            sys.unraisablehook = old
        self.assertEqual(len(unraisable), 1)
        self.assertIs(unraisable[0].exc_type, TypeError)

    def test_callback_raising_is_reported_and_runall_continues(self):
        runner = jobs.Runner()
        for name in ("a", "bb", "ccc"):
            runner.add(jobs.Job(name))
        seen = []

        def on_done(name, result):
            seen.append(name)
            if name == "a":
                raise ValueError("callback failed")

        unraisable = []
        old = sys.unraisablehook
        sys.unraisablehook = unraisable.append
        try:
            total = runner.runAll(on_done)
        finally:
            sys.unraisablehook = old
        self.assertEqual(total, 6)
        self.assertEqual(seen, ["a", "bb", "ccc"])
        self.assertEqual(len(unraisable), 1)
        self.assertIs(unraisable[0].exc_type, ValueError)
        self.assertIs(unraisable[0].object, on_done)

    def test_callback_reference_count(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("a"))

        def on_done(name, result):
            pass

        before = sys.getrefcount(on_done)
        for _ in range(100):
            runner.runAll(on_done)
        gc.collect()
        self.assertEqual(sys.getrefcount(on_done), before)
        # A callback that is never called (no jobs) must not leak either.
        empty = jobs.Runner()
        for _ in range(100):
            empty.runAll(on_done)
        self.assertEqual(sys.getrefcount(on_done), before)


class ChildProcessTest(unittest.TestCase):
    """Cases that print to stderr or could crash or deadlock."""

    def test_run_override_raising_prints_and_continues(self):
        rc, out, err = run_child("""
            import jobs

            class Boom(jobs.Job):
                def run(self):
                    raise RuntimeError("run failed")

            runner = jobs.Runner()
            runner.add(jobs.Job("ab"))
            runner.add(Boom("boom"))
            runner.add(jobs.Job("cde"))
            calls = []
            total = runner.runAll(lambda n, r: calls.append((n, r)))
            print(total, calls)
        """)
        self.assertEqual(rc, 0, err)
        self.assertEqual(out.strip(),
                         "5 [('ab', 2), ('boom', 0), ('cde', 3)]")
        self.assertIn("run failed", err)

    def test_run_override_bad_results(self):
        rc, out, err = run_child("""
            import jobs

            class Bad(jobs.Job):
                def __init__(self, name, value):
                    super().__init__(name)
                    self.value = value
                def run(self):
                    return self.value

            runner = jobs.Runner()
            for i, v in enumerate([None, "text", 3.5, 2 ** 40, -2 ** 40]):
                runner.add(Bad(str(i), v))
            runner.add(Bad("ok", 11))
            print(runner.runAll(None))
        """)
        self.assertEqual(rc, 0, err)
        self.assertEqual(out.strip(), "11")
        self.assertEqual(err.count("Job.run must return an int"), 3, err)
        self.assertEqual(err.count("does not fit in an int"), 2, err)

    def test_run_override_bad_result_called_from_python_side(self):
        # Called directly from Python, run() is a normal Python call.
        rc, out, err = run_child("""
            import jobs
            class Bad(jobs.Job):
                def run(self):
                    return "x"
            print(Bad("b").run())
        """)
        self.assertEqual(rc, 0, err)
        self.assertEqual(out.strip(), "x")

    def test_callback_system_exit_does_not_end_process(self):
        rc, out, err = run_child("""
            import sys, jobs
            runner = jobs.Runner()
            runner.add(jobs.Job("abc"))
            def on_done(name, result):
                sys.exit(3)
            print(runner.runAll(on_done))
            print("still alive")
        """)
        self.assertEqual(rc, 0, err)
        self.assertEqual(out.split(), ["3", "still", "alive"])
        self.assertIn("SystemExit", err)

    def test_gil_released_while_running(self):
        # Python overrides and a callback run on the worker thread while
        # the main thread waits. If runAll() kept the GIL this would
        # deadlock and the child would time out. A Python thread must
        # also make progress during the call.
        rc, out, err = run_child("""
            import threading, time, jobs

            ticks = 0
            stop = False
            def ticker():
                global ticks
                while not stop:
                    ticks += 1
                    time.sleep(0.001)

            class Slow(jobs.Job):
                def run(self):
                    time.sleep(0.05)
                    return 1

            runner = jobs.Runner()
            for i in range(10):
                runner.add(Slow(str(i)))
            t = threading.Thread(target=ticker)
            t.start()
            time.sleep(0.01)
            start = ticks
            total = runner.runAll(lambda n, r: None)
            during = ticks - start
            stop = True
            t.join()
            print(total, during > 10)
        """)
        self.assertEqual(rc, 0, err)
        self.assertEqual(out.strip(), "10 True")

    def test_destroying_runner_with_python_jobs(self):
        rc, out, err = run_child("""
            import gc, jobs
            class P(jobs.Job):
                def run(self):
                    return 2
                def clone(self):
                    return P(self.name())
            for _ in range(200):
                r = jobs.Runner()
                r.add(P("a"))
                r.addCopies(P("b"), 3)
                r.add(jobs.Job("c").clone())
                assert r.runAll(None) == 2 + 6 + 1
                del r
                gc.collect()
            print("ok")
        """)
        self.assertEqual(rc, 0, err)
        self.assertEqual(out.strip(), "ok")

    def test_repeated_run_all_memory(self):
        # Warm up, then check Python allocations and process RSS stay
        # flat over many runAll() calls with a callback. On macOS
        # ru_maxrss is in bytes.
        rc, out, err = run_child("""
            import gc, resource, tracemalloc, jobs

            class P(jobs.Job):
                def run(self):
                    return 1

            runner = jobs.Runner()
            runner.add(jobs.Job("abc"))
            runner.add(P("p"))
            def cb(name, result):
                pass
            def work(n):
                for _ in range(n):
                    runner.runAll(cb)
            work(2000)
            gc.collect()
            tracemalloc.start()
            rss0 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            snap0 = tracemalloc.take_snapshot()
            work(20000)
            gc.collect()
            snap1 = tracemalloc.take_snapshot()
            rss1 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            py_growth = sum(s.size_diff for s in snap1.compare_to(snap0, "filename"))
            print(py_growth, rss1 - rss0)
        """)
        self.assertEqual(rc, 0, err)
        py_growth, rss_growth = map(int, out.split())
        self.assertLess(py_growth, 64 * 1024, out)
        self.assertLess(rss_growth, 4 * 1024 * 1024, out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
