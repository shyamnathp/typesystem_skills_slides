"""Behaviour tests for the jobs binding.

Run with the directory that holds jobs.*.so on sys.path, for example:
    PYTHONPATH=../build/module python test_jobs.py
"""

import contextlib
import gc
import io
import resource
import subprocess
import sys
import textwrap
import threading
import time
import tracemalloc
import unittest

import jobs

INT_MAX = 2**31 - 1


def collect():
    for _ in range(3):
        gc.collect()


class Counting(jobs.Job):
    """Python job whose result proves the override reached C++."""

    def __init__(self, name, value):
        super().__init__(name)
        self.value = value
        self.thread = None

    def run(self):
        self.thread = threading.get_ident()
        return self.value


class Cloning(Counting):
    def clone(self):
        return Cloning(self.name() + "+", self.value * 10)


class JobTest(unittest.TestCase):
    def test_name_and_default_run(self):
        job = jobs.Job("abcd")
        self.assertEqual(job.name(), "abcd")
        self.assertEqual(job.run(), 4)

    def test_constructor_rejects_none_and_wrong_types(self):
        with self.assertRaises(TypeError):
            jobs.Job(None)
        with self.assertRaises(TypeError):
            jobs.Job(5)
        with self.assertRaises(TypeError):
            jobs.Job()

    def test_clone_from_python_is_owned_by_python(self):
        job = jobs.Job("x")
        copy = job.clone()
        self.assertIsInstance(copy, jobs.Job)
        self.assertIsNot(copy, job)
        del job
        collect()
        self.assertEqual(copy.name(), "x")
        self.assertEqual(copy.run(), 1)
        # Python owns the clone, so a Runner may adopt it.
        runner = jobs.Runner()
        runner.add(copy)
        self.assertEqual(runner.names(), ["x"])
        # A C++-created job stays usable while its Runner lives.
        self.assertEqual(copy.name(), "x")
        with self.assertRaises(ValueError):
            jobs.Runner().add(copy)
        del runner
        collect()
        with self.assertRaises(RuntimeError):
            copy.name()

    def test_override_called_directly(self):
        self.assertEqual(Counting("n", 7).run(), 7)
        self.assertEqual(Cloning("n", 2).clone().name(), "n+")


class RunnerOwnershipTest(unittest.TestCase):
    def test_add_keeps_job_alive(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("abc"))
        job = Counting("py", 5)
        runner.add(job)
        del job
        collect()
        self.assertEqual(runner.count(), 2)
        self.assertEqual(runner.names(), ["abc", "py"])
        # The Python override must still be reachable from C++.
        self.assertEqual(runner.runAll(None), 3 + 5)

    def test_add_same_job_twice_is_rejected(self):
        runner = jobs.Runner()
        job = jobs.Job("a")
        runner.add(job)
        with self.assertRaises(ValueError):
            runner.add(job)
        other = jobs.Runner()
        with self.assertRaises(ValueError):
            other.add(job)
        self.assertEqual(runner.count(), 1)
        self.assertEqual(other.count(), 0)
        del runner, other
        collect()

    def test_add_none_is_rejected(self):
        runner = jobs.Runner()
        with self.assertRaises(TypeError):
            runner.add(None)
        with self.assertRaises(TypeError):
            runner.add("not a job")
        self.assertEqual(runner.count(), 0)

    def test_wrapper_invalid_after_runner_deletes_job(self):
        for job in (jobs.Job("plain"), Counting("sub", 1)):
            runner = jobs.Runner()
            runner.add(job)
            self.assertEqual(job.name(), job.name())
            del runner
            collect()
            with self.assertRaises(RuntimeError):
                job.name()

    def test_add_copies_plain_job(self):
        runner = jobs.Runner()
        proto = jobs.Job("p")
        runner.addCopies(proto, 3)
        runner.addCopies(proto, 0)
        runner.addCopies(proto, -2)
        self.assertEqual(runner.names(), ["p", "p", "p"])
        del runner
        collect()
        # The prototype was only read, Python still owns it.
        self.assertEqual(proto.name(), "p")
        jobs.Runner().add(proto)

    def test_add_copies_uses_python_clone(self):
        runner = jobs.Runner()
        proto = Cloning("c", 2)
        runner.addCopies(proto, 2)
        del proto
        collect()
        self.assertEqual(runner.names(), ["c+", "c+"])
        self.assertEqual(runner.runAll(None), 40)

    def test_add_copies_without_clone_override_copies_base(self):
        # C++ semantics: Job::clone() creates a plain Job with the name.
        runner = jobs.Runner()
        runner.addCopies(Counting("abc", 100), 1)
        self.assertEqual(runner.runAll(None), 3)

    def test_bad_clone_results_raise_and_add_nothing(self):
        class ReturnsSelf(jobs.Job):
            def clone(self):
                return self

        class ReturnsNone(jobs.Job):
            def clone(self):
                return None

        class ReturnsText(jobs.Job):
            def clone(self):
                return "text"

        class ReturnsOwned(jobs.Job):
            def __init__(self, name, owner):
                super().__init__(name)
                self.kept = jobs.Job("kept")
                owner.add(self.kept)

            def clone(self):
                return self.kept

        class Raises(jobs.Job):
            def clone(self):
                raise KeyError("clone failed")

        holder = jobs.Runner()
        cases = [(ReturnsSelf("s"), ValueError), (ReturnsNone("n"), TypeError),
                 (ReturnsText("t"), TypeError),
                 (ReturnsOwned("o", holder), ValueError), (Raises("r"), KeyError)]
        for proto, error in cases:
            runner = jobs.Runner()
            with self.assertRaises(error):
                runner.addCopies(proto, 2)
            self.assertEqual(runner.count(), 0)
            del runner
            collect()
            self.assertTrue(proto.name())
            # A rejected result must not take ownership away from Python.
            adopter = jobs.Runner()
            adopter.add(proto)
            self.assertEqual(adopter.count(), 1)
        self.assertEqual(holder.names(), ["kept"])

    def test_nested_add_copies_inside_clone(self):
        class Nested(jobs.Job):
            def clone(self):
                inner = jobs.Runner()
                inner.addCopies(jobs.Job("inner"), 1)
                self.inner_names = inner.names()
                return Nested(self.name() + "+")

        runner = jobs.Runner()
        proto = Nested("n")
        runner.addCopies(proto, 2)
        self.assertEqual(runner.names(), ["n+", "n+"])
        self.assertEqual(proto.inner_names, ["inner"])


class RunAllTest(unittest.TestCase):
    def test_callback_receives_each_result(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("ab"))
        runner.add(Counting("py", 9))
        seen = []
        total = runner.runAll(lambda name, result: seen.append((name, result)))
        self.assertEqual(total, 11)
        self.assertEqual(seen, [("ab", 2), ("py", 9)])

    def test_none_callback_and_empty_runner(self):
        self.assertEqual(jobs.Runner().runAll(None), 0)
        self.assertEqual(jobs.Runner().runAll(lambda n, r: None), 0)

    def test_non_callable_is_rejected(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("a"))
        with self.assertRaises(TypeError):
            runner.runAll(42)
        with self.assertRaises(TypeError):
            runner.runAll()

    def test_callback_error_is_printed_and_next_job_continues(self):
        runner = jobs.Runner()
        for name in ("a", "bb", "ccc"):
            runner.add(jobs.Job(name))
        seen = []
        reported = []

        def callback(name, result):
            seen.append(name)
            if name == "a":
                raise KeyError("boom")
            if name == "bb":
                raise SystemExit(3)

        old_hook = sys.unraisablehook
        sys.unraisablehook = reported.append
        try:
            total = runner.runAll(callback)
        finally:
            sys.unraisablehook = old_hook
        self.assertEqual(total, 6)
        self.assertEqual(seen, ["a", "bb", "ccc"])
        self.assertEqual([type(r.exc_value) for r in reported], [KeyError, SystemExit])
        self.assertIs(reported[0].object, callback)

    def test_callback_reference_released(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("a"))

        def callback(name, result):
            pass

        before = sys.getrefcount(callback)
        for _ in range(100):
            runner.runAll(callback)
        self.assertEqual(sys.getrefcount(callback), before)

        def raising(name, result):
            raise ValueError

        before = sys.getrefcount(raising)
        old_hook = sys.unraisablehook
        sys.unraisablehook = lambda r: None
        try:
            for _ in range(100):
                runner.runAll(raising)
        finally:
            sys.unraisablehook = old_hook
        self.assertEqual(sys.getrefcount(raising), before)

    def test_override_runs_on_worker_thread(self):
        runner = jobs.Runner()
        job = Counting("w", 1)
        runner.add(job)
        runner.runAll(None)
        self.assertIsNotNone(job.thread)
        self.assertNotEqual(job.thread, threading.get_ident())

    def test_gil_released_while_running(self):
        class Slow(jobs.Job):
            def run(self):
                time.sleep(0.05)
                return 1

        runner = jobs.Runner()
        for i in range(6):
            runner.add(Slow(str(i)))
        counter = [0]
        stop = threading.Event()

        def spin():
            while not stop.is_set():
                counter[0] += 1
                time.sleep(0.001)

        thread = threading.Thread(target=spin)
        thread.start()
        try:
            start = counter[0]
            self.assertEqual(runner.runAll(lambda n, r: None), 6)
            self.assertGreater(counter[0] - start, 10)
        finally:
            stop.set()
            thread.join()

    def test_bad_override_results_count_as_zero(self):
        # Shiboken prints errors raised in an override called on the
        # worker thread; runAll() cannot catch them (see DECISIONS.md).
        class Raises(jobs.Job):
            def run(self):
                raise KeyError("run failed")

        class Text(jobs.Job):
            def run(self):
                return "x"

        class NoneResult(jobs.Job):
            def run(self):
                return None

        class Floaty(jobs.Job):
            def run(self):
                return 3.5

        class Huge(jobs.Job):
            def run(self):
                return INT_MAX + 1

        runner = jobs.Runner()
        for cls in (Raises, Text, NoneResult, Floaty, Huge):
            runner.add(cls(cls.__name__))
        runner.add(jobs.Job("ok"))
        seen = []
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            total = runner.runAll(lambda n, r: seen.append(r))
        self.assertEqual(total, 2)
        self.assertEqual(seen, [0, 0, 0, 0, 0, 2])

    def test_override_bounds_reach_cpp(self):
        runner = jobs.Runner()
        runner.add(Counting("max", INT_MAX))
        runner.add(Counting("neg", -INT_MAX))
        self.assertEqual(runner.runAll(None), 0)


class ApiCoverageTest(unittest.TestCase):
    def test_public_surface(self):
        public = {n for n in dir(jobs) if not n.startswith("_")}
        self.assertEqual(public, {"Job", "Runner"})
        for name in ("name", "run", "clone"):
            self.assertTrue(callable(getattr(jobs.Job, name)))
        for name in ("add", "addCopies", "runAll", "count", "names"):
            self.assertTrue(callable(getattr(jobs.Runner, name)))

    def test_runner_not_copyable(self):
        import copy
        with self.assertRaises(TypeError):
            copy.copy(jobs.Runner())


class MemoryTest(unittest.TestCase):
    def test_repeated_run_all_does_not_leak(self):
        runner = jobs.Runner()
        for i in range(10):
            runner.add(Counting(str(i), i))

        def callback(name, result):
            pass

        def workload(n):
            for _ in range(n):
                runner.runAll(callback)
                runner.names()

        workload(200)  # warm up
        collect()
        tracemalloc.start()
        rss_before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        snap_before = tracemalloc.take_snapshot()
        workload(3000)
        collect()
        snap_after = tracemalloc.take_snapshot()
        rss_after = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        tracemalloc.stop()
        grown = sum(s.size_diff for s in snap_after.compare_to(snap_before, "filename"))
        # Thresholds: < 64 KiB retained Python memory and < 8 MiB peak RSS
        # growth (ru_maxrss is bytes on macOS, KiB on Linux).
        rss_scale = 1 if sys.platform == "darwin" else 1024
        self.assertLess(grown, 64 * 1024)
        self.assertLess((rss_after - rss_before) * rss_scale, 8 * 1024 * 1024)


class ChildProcessTest(unittest.TestCase):
    """Cases that would crash on a lifetime bug run in a child process."""

    def run_child(self, code):
        return subprocess.run([sys.executable, "-c", textwrap.dedent(code)],
                              capture_output=True, text=True, env=None,
                              timeout=60)

    def test_composed_lifecycle(self):
        result = self.run_child("""
            import gc, jobs
            class Py(jobs.Job):
                def run(self):
                    return 42
            for make in (lambda: jobs.Job("abc"), lambda: Py("abc"),
                         lambda: jobs.Job("abc").clone()):
                job = make()
                r1 = jobs.Runner()
                r1.add(job)
                assert job.name() == "abc"
                assert r1.names() == ["abc"]
                try:
                    jobs.Runner().add(job)
                except ValueError:
                    pass
                else:
                    raise AssertionError("second owner accepted")
                r1.runAll(lambda n, r: None)
                del r1
                gc.collect()
                try:
                    job.name()
                except RuntimeError:
                    pass
                else:
                    raise AssertionError("wrapper still valid")
            print("OK")
        """)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "OK")

    def test_system_exit_in_callback_does_not_end_process(self):
        result = self.run_child("""
            import sys, jobs
            sys.unraisablehook = lambda r: None
            r = jobs.Runner()
            r.add(jobs.Job("a"))
            def cb(n, v):
                raise SystemExit(7)
            print(r.runAll(cb))
        """)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "1")

    def test_huge_add_copies_count_does_not_abort(self):
        # Many copies run out of memory or time; only check the bound path
        # that converts the count: a value outside int raises.
        result = self.run_child("""
            import jobs
            r = jobs.Runner()
            for bad in (2**31, -2**31 - 1, 2**64):
                try:
                    r.addCopies(jobs.Job("a"), bad)
                except OverflowError:
                    pass
                else:
                    raise AssertionError(bad)
            print("OK")
        """)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "OK")


if __name__ == "__main__":
    unittest.main(verbosity=2)
