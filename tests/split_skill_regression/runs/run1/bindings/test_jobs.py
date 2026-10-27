"""Behaviour tests for the jobs bindings.

Run with the directory holding jobs.abi3.so in JOBS_MODULE_DIR, or
from the default scratch build directory.
"""

import gc
import io
import os
import resource
import subprocess
import sys
import textwrap
import tracemalloc
import unittest
from contextlib import redirect_stderr
from pathlib import Path

MODULE_DIR = os.environ.get(
    "JOBS_MODULE_DIR",
    str(Path(__file__).resolve().parent.parent / "scratch" / "build" / "out"))
sys.path.insert(0, MODULE_DIR)

import jobs  # noqa: E402


class CountingJob(jobs.Job):
    def __init__(self, name, value):
        super().__init__(name)
        self.value = value
        self.calls = 0

    def run(self):
        self.calls += 1
        return self.value


class CloningJob(jobs.Job):
    def __init__(self, name, value=7):
        super().__init__(name)
        self.value = value

    def run(self):
        return self.value

    def clone(self):
        return CloningJob(self.name() + "+", self.value)


class ApiTest(unittest.TestCase):
    def test_coverage(self):
        public = {n for n in dir(jobs) if not n.startswith("_")}
        self.assertTrue({"Job", "Runner"} <= public, public)
        for name in ("name", "run", "clone"):
            self.assertTrue(hasattr(jobs.Job, name), name)
        for name in ("add", "addCopies", "runAll", "count", "names"):
            self.assertTrue(hasattr(jobs.Runner, name), name)

    def test_job_basics(self):
        job = jobs.Job("abcd")
        self.assertEqual(job.name(), "abcd")
        self.assertEqual(job.run(), 4)

    def test_wrong_arguments(self):
        runner = jobs.Runner()
        with self.assertRaises(TypeError):
            jobs.Job()
        with self.assertRaises(TypeError):
            jobs.Job(5)
        with self.assertRaises(TypeError):
            runner.add(5)
        with self.assertRaises(TypeError):
            runner.addCopies("x", 1)
        with self.assertRaises(TypeError):
            runner.runAll(5)
        with self.assertRaises(TypeError):
            runner.runAll()
        self.assertEqual(runner.count(), 0)

    def test_add_none_rejected(self):
        runner = jobs.Runner()
        with self.assertRaises(TypeError):
            runner.add(None)
        self.assertEqual(runner.count(), 0)
        self.assertEqual(runner.runAll(None), 0)

    def test_names_is_a_list_copy(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("a"))
        runner.add(jobs.Job("bb"))
        names = runner.names()
        self.assertEqual(names, ["a", "bb"])
        names.append("x")
        self.assertEqual(runner.names(), ["a", "bb"])


class OwnershipTest(unittest.TestCase):
    def test_runner_keeps_python_job_alive(self):
        runner = jobs.Runner()
        runner.add(CountingJob("p", 5))
        gc.collect()
        self.assertEqual(runner.names(), ["p"])
        self.assertEqual(runner.runAll(None), 5)

    def test_python_job_invalid_after_runner_dies(self):
        runner = jobs.Runner()
        job = CountingJob("p", 5)
        runner.add(job)
        self.assertEqual(job.name(), "p")
        self.assertEqual(runner.runAll(None), 5)
        self.assertEqual(job.calls, 1)
        del runner
        gc.collect()
        with self.assertRaises(RuntimeError):
            job.name()

    def test_factory_job_lifecycle(self):
        # Job.clone on a plain Job returns a native jobs::Job that
        # Python owns.
        factory = jobs.Job("abc").clone()
        self.assertIs(type(factory), jobs.Job)
        self.assertEqual(factory.run(), 3)
        runner = jobs.Runner()
        runner.add(factory)
        self.assertEqual(factory.name(), "abc")
        self.assertEqual(runner.runAll(None), 3)
        del runner
        gc.collect()
        with self.assertRaises(RuntimeError):
            factory.name()

    def test_factory_job_owned_by_python_alone(self):
        factory = jobs.Job("abc").clone()
        self.assertEqual(factory.name(), "abc")
        del factory
        gc.collect()

    def test_same_job_twice_to_one_runner(self):
        runner = jobs.Runner()
        job = jobs.Job("a")
        runner.add(job)
        with self.assertRaises(ValueError):
            runner.add(job)
        self.assertEqual(runner.count(), 1)
        self.assertEqual(runner.runAll(None), 1)

    def test_same_job_to_two_runners(self):
        first = jobs.Runner()
        second = jobs.Runner()
        job = CountingJob("a", 2)
        first.add(job)
        with self.assertRaises(ValueError):
            second.add(job)
        self.assertEqual(second.count(), 0)
        del first
        gc.collect()
        with self.assertRaises(RuntimeError):
            job.name()
        self.assertEqual(second.runAll(None), 0)


class CloneOverrideTest(unittest.TestCase):
    def test_add_copies_native(self):
        runner = jobs.Runner()
        runner.addCopies(jobs.Job("xyz"), 3)
        self.assertEqual(runner.names(), ["xyz"] * 3)
        self.assertEqual(runner.runAll(None), 9)

    def test_add_copies_zero_and_negative(self):
        runner = jobs.Runner()
        runner.addCopies(jobs.Job("xyz"), 0)
        runner.addCopies(jobs.Job("xyz"), -5)
        self.assertEqual(runner.count(), 0)

    def test_python_clone_override_reaches_cpp(self):
        runner = jobs.Runner()
        proto = CloningJob("c", 7)
        runner.addCopies(proto, 3)
        del proto
        gc.collect()
        self.assertEqual(runner.names(), ["c+"] * 3)
        # The copies are Python objects whose run() override returns 7.
        self.assertEqual(runner.runAll(None), 21)

    def test_clone_returns_self_rejected(self):
        class SelfClone(jobs.Job):
            def clone(self):
                return self

        runner = jobs.Runner()
        proto = SelfClone("s")
        for count in (1, 2):
            with self.assertRaises(ValueError):
                runner.addCopies(proto, count)
            self.assertEqual(runner.count(), 0)
        # The prototype is still Python's, so a Runner may adopt it.
        other = jobs.Runner()
        other.add(proto)
        self.assertEqual(other.count(), 1)
        del other
        gc.collect()
        with self.assertRaises(RuntimeError):
            proto.name()
        proto = SelfClone("s")
        self.assertEqual(proto.name(), "s")
        del runner
        gc.collect()
        self.assertEqual(proto.name(), "s")

    def test_clone_returns_owned_job_rejected(self):
        owner = jobs.Runner()
        owned = jobs.Job("o")
        owner.add(owned)

        class StealClone(jobs.Job):
            def clone(self):
                return owned

        runner = jobs.Runner()
        with self.assertRaises(ValueError):
            runner.addCopies(StealClone("s"), 1)
        self.assertEqual(runner.count(), 0)
        self.assertEqual(owner.runAll(None), 1)

    def test_clone_returns_wrong_type(self):
        class BadClone(jobs.Job):
            def clone(self):
                return "text"

        runner = jobs.Runner()
        with self.assertRaises(TypeError):
            runner.addCopies(BadClone("b"), 2)
        self.assertEqual(runner.count(), 0)
        self.assertEqual(runner.runAll(None), 0)

    def test_clone_returns_none(self):
        class NoClone(jobs.Job):
            def clone(self):
                return None

        runner = jobs.Runner()
        runner.addCopies(NoClone("n"), 2)
        self.assertEqual(runner.count(), 0)

    def test_clone_raises(self):
        class RaisingClone(jobs.Job):
            def clone(self):
                raise KeyError("boom")

        runner = jobs.Runner()
        with self.assertRaises(KeyError):
            runner.addCopies(RaisingClone("r"), 2)
        self.assertEqual(runner.count(), 0)

    def test_clone_returns_native_factory_job(self):
        class FactoryClone(jobs.Job):
            def clone(self):
                return jobs.Job("native").clone()

        runner = jobs.Runner()
        runner.addCopies(FactoryClone("f"), 2)
        self.assertEqual(runner.names(), ["native", "native"])
        self.assertEqual(runner.runAll(None), 12)

    def test_python_clone_call_owns_result(self):
        copy = CloningJob("c", 3).clone()
        self.assertIsInstance(copy, CloningJob)
        gc.collect()
        self.assertEqual(copy.name(), "c+")
        runner = jobs.Runner()
        runner.add(copy)
        self.assertEqual(runner.runAll(None), 3)


class RunAllTest(unittest.TestCase):
    def test_callback_receives_each_result(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("ab"))
        runner.add(CountingJob("p", 10))
        seen = []
        total = runner.runAll(lambda name, result: seen.append((name, result)))
        self.assertEqual(total, 12)
        self.assertEqual(seen, [("ab", 2), ("p", 10)])

    def test_callback_refcount_restored(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("ab"))

        def callback(name, result):
            pass

        before = sys.getrefcount(callback)
        for _ in range(10):
            runner.runAll(callback)
        self.assertEqual(sys.getrefcount(callback), before)

    def test_uncalled_callback_refcount_restored(self):
        runner = jobs.Runner()

        def callback(name, result):
            pass

        before = sys.getrefcount(callback)
        self.assertEqual(runner.runAll(callback), 0)
        self.assertEqual(sys.getrefcount(callback), before)

    def test_callback_exception_propagates_once(self):
        runner = jobs.Runner()
        counted = [CountingJob(f"j{i}", 1) for i in range(3)]
        for job in counted:
            runner.add(job)
        calls = []

        def callback(name, result):
            calls.append(name)
            raise ValueError("stop " + name)

        with self.assertRaises(ValueError) as ctx:
            runner.runAll(callback)
        self.assertEqual(str(ctx.exception), "stop j0")
        # Later callbacks are skipped, all jobs still ran.
        self.assertEqual(calls, ["j0"])
        self.assertEqual([j.calls for j in counted], [1, 1, 1])
        # The runner is usable afterwards.
        self.assertEqual(runner.runAll(None), 3)

    def test_add_from_callback_rejected(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("a"))

        def callback(name, result):
            runner.add(jobs.Job("late"))

        with self.assertRaises(RuntimeError):
            runner.runAll(callback)
        self.assertEqual(runner.names(), ["a"])

        def copies(name, result):
            runner.addCopies(jobs.Job("late"), 100)

        with self.assertRaises(RuntimeError):
            runner.runAll(copies)
        self.assertEqual(runner.names(), ["a"])
        # Adding works again once runAll returned.
        runner.add(jobs.Job("bb"))
        self.assertEqual(runner.runAll(None), 3)

    def test_nested_run_all_then_add(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("abc"))
        inner = []

        def callback(name, result):
            inner.append(runner.runAll(None))

        self.assertEqual(runner.runAll(callback), 3)
        self.assertEqual(inner, [3])
        runner.add(jobs.Job("d"))
        self.assertEqual(runner.count(), 2)

    def test_add_from_run_override_rejected(self):
        runner = jobs.Runner()

        class Adder(jobs.Job):
            def run(self):
                runner.add(jobs.Job("late"))
                return 1

        runner.add(Adder("adder"))
        err = io.StringIO()
        with redirect_stderr(err):
            total = runner.runAll(None)
        # An exception in run() on the worker thread is printed and the
        # result is 0.
        self.assertEqual(total, 0)
        self.assertIn("cannot add jobs", err.getvalue())
        self.assertEqual(runner.names(), ["adder"])

    def test_run_override_bad_return(self):
        class BadRun(jobs.Job):
            def run(self):
                return "x"

        runner = jobs.Runner()
        runner.add(BadRun("b"))
        runner.add(jobs.Job("cc"))
        self.assertEqual(runner.runAll(None), 2)

    def test_python_override_on_worker_thread_no_deadlock(self):
        # Runs in a child so that a deadlock shows as a timeout.
        code = textwrap.dedent(f"""
            import sys
            sys.path.insert(0, {MODULE_DIR!r})
            import jobs
            class J(jobs.Job):
                def run(self):
                    return 41
            r = jobs.Runner()
            r.add(J("j"))
            seen = []
            print(r.runAll(lambda n, v: seen.append(v)), seen)
            """)
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True,
                              text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "41 [41]")

    def test_repeated_run_all_memory(self):
        runner = jobs.Runner()
        for i in range(5):
            runner.add(CountingJob(f"j{i}", i))

        def callback(name, result):
            pass

        for _ in range(500):
            runner.runAll(callback)
        gc.collect()
        tracemalloc.start()
        rss_before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        snap_before = tracemalloc.take_snapshot()
        for _ in range(5000):
            runner.runAll(callback)
        gc.collect()
        snap_after = tracemalloc.take_snapshot()
        rss_after = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        tracemalloc.stop()
        growth = sum(s.size_diff for s in snap_after.compare_to(snap_before, "filename"))
        self.assertLess(growth, 64 * 1024)
        # ru_maxrss is bytes on macOS, kilobytes on Linux.
        scale = 1 if sys.platform == "darwin" else 1024
        self.assertLess((rss_after - rss_before) * scale, 8 * 1024 * 1024)


if __name__ == "__main__":
    unittest.main()
