"""Tests for the jobs bindings.

Run with the module directory on sys.path, for example:
    PYTHONPATH=build/module python bindings/test_jobs.py
"""

import contextlib
import copy
import gc
import io
import threading
import unittest
import warnings

import shiboken6  # noqa: F401 - loads shibokensupport
import jobs
from shibokensupport.signature import get_signature


class PyJob(jobs.Job):
    """Python subclass that overrides run()."""

    def __init__(self, name, value):
        super().__init__(name)
        self.value = value
        self.threads = []

    def run(self):
        self.threads.append(threading.get_ident())
        return self.value


class CloningJob(jobs.Job):
    """Python subclass that overrides clone()."""

    def run(self):
        return 100

    def clone(self):
        return CloningJob(self.name())


class FailingJob(jobs.Job):
    def run(self):
        raise RuntimeError("run failed")


class TestModule(unittest.TestCase):
    def test_names(self):
        self.assertEqual(jobs.Job.__module__, "jobs")
        self.assertEqual(jobs.Runner.__module__, "jobs")
        self.assertFalse(hasattr(jobs, "jobs"))


class TestJob(unittest.TestCase):
    def test_base_job(self):
        job = jobs.Job("hello")
        self.assertEqual(job.name(), "hello")
        self.assertEqual(job.run(), 5)

    def test_unicode_name(self):
        job = jobs.Job("hé")
        self.assertEqual(job.name(), "hé")
        self.assertEqual(job.run(), 3)  # UTF-8 bytes

    def test_not_copyable(self):
        with self.assertRaises(TypeError):
            copy.copy(jobs.Job("x"))

    def test_clone_from_python_is_python_owned(self):
        job = jobs.Job("abc")
        copy = job.clone()
        self.assertIsNot(copy, job)
        self.assertEqual(copy.name(), "abc")
        del copy
        gc.collect()  # must not crash or leak a dangling object

    def test_clone_override_from_python(self):
        copy = CloningJob("x").clone()
        self.assertIsInstance(copy, CloningJob)


class TestRunner(unittest.TestCase):
    def test_empty(self):
        runner = jobs.Runner()
        self.assertEqual(runner.count(), 0)
        self.assertEqual(runner.names(), [])
        self.assertEqual(runner.runAll(None), 0)

    def test_add_and_run_base_jobs(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("a"))
        runner.add(jobs.Job("bcd"))
        gc.collect()  # the Runner owns the jobs now
        self.assertEqual(runner.count(), 2)
        self.assertEqual(runner.names(), ["a", "bcd"])
        self.assertEqual(runner.runAll(None), 4)

    def test_python_override_runs_on_worker_thread(self):
        runner = jobs.Runner()
        job = PyJob("p", 42)
        runner.add(job)
        self.assertEqual(runner.runAll(None), 42)
        self.assertEqual(len(job.threads), 1)
        self.assertNotEqual(job.threads[0], threading.get_ident())

    def test_python_subclass_kept_alive_by_runner(self):
        runner = jobs.Runner()
        runner.add(PyJob("p", 7))
        gc.collect()
        # The Python override must still be called.
        self.assertEqual(runner.runAll(None), 7)

    def test_callback(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("ab"))
        runner.add(PyJob("x", 10))
        calls = []

        def on_done(name, result):
            calls.append((name, result, threading.get_ident()))

        self.assertEqual(runner.runAll(on_done), 12)
        self.assertEqual([c[:2] for c in calls], [("ab", 2), ("x", 10)])
        self.assertTrue(all(c[2] != threading.get_ident() for c in calls))

    def test_callback_lambda_and_bound_method(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("abc"))
        seen = []

        class Collector:
            def done(self, name, result):
                seen.append((name, result))

        runner.runAll(lambda n, r: seen.append(r))
        runner.runAll(Collector().done)
        self.assertEqual(seen, [3, ("abc", 3)])

    def test_callback_exception_is_reraised(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("a"))
        runner.add(jobs.Job("b"))
        calls = []

        def on_done(name, result):
            calls.append(name)
            raise ValueError("boom")

        with self.assertRaisesRegex(ValueError, "boom"):
            runner.runAll(on_done)
        self.assertEqual(calls, ["a"])  # later callbacks are skipped
        # The runner is still usable.
        self.assertEqual(runner.runAll(None), 2)

    def test_callback_wrong_arity_raises(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("a"))
        with self.assertRaises(TypeError):
            runner.runAll(lambda: None)

    def test_callback_not_callable(self):
        runner = jobs.Runner()
        with self.assertRaises(TypeError):
            runner.runAll(42)

    def test_run_override_exception(self):
        runner = jobs.Runner()
        runner.add(FailingJob("f"))
        runner.add(jobs.Job("ab"))
        # The override runs on the worker thread, outside any Python
        # call, so shiboken prints the error to stderr and the
        # override yields 0. runAll() must not crash or raise.
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            total = runner.runAll(None)
        self.assertEqual(total, 2)
        self.assertIn("run failed", stderr.getvalue())

    def test_add_none_rejected(self):
        runner = jobs.Runner()
        with self.assertRaises(TypeError):
            runner.add(None)
        self.assertEqual(runner.count(), 0)

    def test_add_twice_rejected(self):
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

    def test_job_invalid_after_runner_deleted(self):
        runner = jobs.Runner()
        job = PyJob("p", 1)
        runner.add(job)
        del runner
        gc.collect()
        with self.assertRaises(RuntimeError):
            job.name()

    def test_add_copies_base(self):
        runner = jobs.Runner()
        proto = jobs.Job("abcd")
        runner.addCopies(proto, 3)
        self.assertEqual(runner.count(), 3)
        self.assertEqual(runner.names(), ["abcd"] * 3)
        self.assertEqual(runner.runAll(None), 12)
        # The prototype stays owned by Python.
        self.assertEqual(proto.name(), "abcd")

    def test_add_copies_python_clone(self):
        runner = jobs.Runner()
        runner.addCopies(CloningJob("c"), 2)
        gc.collect()
        self.assertEqual(runner.count(), 2)
        self.assertEqual(runner.runAll(None), 200)
        del runner
        gc.collect()

    def test_add_copies_clone_returns_none(self):
        class NoClone(jobs.Job):
            def clone(self):
                return None

        runner = jobs.Runner()
        runner.addCopies(NoClone("n"), 3)
        self.assertEqual(runner.count(), 0)

    def test_add_copies_none_prototype(self):
        with self.assertRaises(TypeError):
            jobs.Runner().addCopies(None, 1)

    def test_signatures(self):
        with warnings.catch_warnings():
            warnings.simplefilter("error")  # parser warnings fail
            self.assertEqual(
                str(get_signature(jobs.Runner.runAll)),
                "(self, onDone: Callable[[str, int], NoneType] | None, /)"
                " -> int")
            self.assertEqual(str(get_signature(jobs.Runner.names)),
                             "(self, /) -> List[str]")
            self.assertEqual(str(get_signature(jobs.Runner.add)),
                             "(self, job: jobs.Job, /) -> None")


if __name__ == "__main__":
    unittest.main(verbosity=2)
