"""Tests for the jobs shiboken binding.

Run with the build directory on sys.path, for example:
    PYTHONPATH=../build python -m unittest test_jobs -v
"""

import gc
import subprocess
import sys
import threading
import unittest

import jobs


class CountingJob(jobs.Job):
    """Python job overriding run(); records the calling thread."""

    def __init__(self, name, value):
        super().__init__(name)
        self.value = value
        self.threads = []

    def run(self):
        self.threads.append(threading.get_ident())
        return self.value


class CloningJob(jobs.Job):
    """Python job overriding clone() and run()."""

    def __init__(self, name, value):
        super().__init__(name)
        self.value = value

    def run(self):
        return self.value

    def clone(self):
        return CloningJob(self.name() + "-copy", self.value * 10)


class FailingJob(jobs.Job):
    def run(self):
        raise RuntimeError("job failed")


class JobTest(unittest.TestCase):
    def test_name_and_default_run(self):
        job = jobs.Job("abcd")
        self.assertEqual(job.name(), "abcd")
        self.assertEqual(job.run(), 4)

    def test_utf8_name(self):
        # run() returns the std::string size, i.e. UTF-8 bytes.
        job = jobs.Job("héllo")
        self.assertEqual(job.name(), "héllo")
        self.assertEqual(job.run(), 6)

    def test_not_copyable(self):
        self.assertFalse(hasattr(jobs.Job, "__copy__"))

    def test_clone_from_python(self):
        job = jobs.Job("xyz")
        copy = job.clone()
        self.assertIsNot(copy, job)
        self.assertEqual(copy.name(), "xyz")
        del job
        gc.collect()
        self.assertEqual(copy.run(), 3)

    def test_python_clone_override(self):
        copy = CloningJob("a", 2).clone()
        self.assertIsInstance(copy, CloningJob)
        self.assertEqual(copy.name(), "a-copy")


class RunnerTest(unittest.TestCase):
    def test_empty(self):
        runner = jobs.Runner()
        self.assertEqual(runner.count(), 0)
        self.assertEqual(runner.names(), [])
        self.assertEqual(runner.runAll(None), 0)

    def test_add_and_run_without_callback(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("a"))
        runner.add(jobs.Job("bcd"))
        self.assertEqual(runner.count(), 2)
        self.assertEqual(runner.names(), ["a", "bcd"])
        self.assertEqual(runner.runAll(None), 4)

    def test_callback_runs_on_worker_thread(self):
        # This also proves runAll() releases the GIL: otherwise the
        # worker thread would deadlock acquiring it for on_done.
        runner = jobs.Runner()
        runner.add(jobs.Job("ab"))
        runner.add(jobs.Job("cde"))
        calls = []

        def on_done(name, result):
            calls.append((name, result, threading.get_ident()))

        self.assertEqual(runner.runAll(on_done), 5)
        self.assertEqual([c[:2] for c in calls], [("ab", 2), ("cde", 3)])
        main = threading.get_ident()
        self.assertTrue(all(c[2] != main for c in calls))

    def test_python_run_override_on_worker_thread(self):
        runner = jobs.Runner()
        job = CountingJob("p", 7)
        runner.add(job)
        runner.add(jobs.Job("abc"))
        self.assertEqual(runner.runAll(None), 10)
        self.assertEqual(len(job.threads), 1)
        self.assertNotEqual(job.threads[0], threading.get_ident())

    def test_runner_keeps_python_job_alive(self):
        runner = jobs.Runner()
        runner.add(CountingJob("p", 5))
        gc.collect()
        # The override must still be reachable after the Python
        # reference is gone.
        self.assertEqual(runner.runAll(None), 5)

    def test_runner_deletes_jobs(self):
        runner = jobs.Runner()
        job = CountingJob("p", 1)
        runner.add(job)
        del runner
        gc.collect()
        with self.assertRaises(RuntimeError):
            job.name()

    def test_add_copies_plain(self):
        runner = jobs.Runner()
        runner.addCopies(jobs.Job("ab"), 3)
        self.assertEqual(runner.names(), ["ab", "ab", "ab"])
        self.assertEqual(runner.runAll(None), 6)

    def test_add_copies_python_clone(self):
        runner = jobs.Runner()
        prototype = CloningJob("p", 2)
        runner.addCopies(prototype, 2)
        del prototype
        gc.collect()
        self.assertEqual(runner.names(), ["p-copy", "p-copy"])
        # The copies are Python objects whose run() override must
        # survive while C++ owns them.
        self.assertEqual(runner.runAll(None), 40)

    def test_add_copies_clone_returning_none(self):
        class NoClone(jobs.Job):
            def clone(self):
                return None

        runner = jobs.Runner()
        runner.addCopies(NoClone("x"), 3)
        self.assertEqual(runner.count(), 0)

    def test_add_none_rejected(self):
        with self.assertRaises(TypeError):
            jobs.Runner().add(None)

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

    def test_non_callable_rejected(self):
        with self.assertRaises(TypeError):
            jobs.Runner().runAll(42)

    def test_callback_exception_propagates(self):
        runner = jobs.Runner()
        for name in ("a", "b", "c"):
            runner.add(jobs.Job(name))
        calls = []

        def on_done(name, result):
            calls.append(name)
            raise KeyError(name)

        with self.assertRaises(KeyError) as ctx:
            runner.runAll(on_done)
        self.assertEqual(ctx.exception.args, ("a",))
        # No further Python calls after the first error.
        self.assertEqual(calls, ["a"])
        # The runner is still usable.
        self.assertEqual(runner.runAll(None), 3)

    def test_run_override_exception_does_not_crash(self):
        runner = jobs.Runner()
        runner.add(FailingJob("f"))
        runner.add(jobs.Job("ab"))
        # A failing override yields 0 for that job (shiboken prints
        # the error, since it happens on a thread with no Python
        # caller).
        self.assertEqual(runner.runAll(None), 2)

    def test_interpreter_exit_with_live_runner(self):
        # Python jobs owned by a Runner that is alive at exit must
        # not crash the interpreter shutdown.
        code = (
            "import jobs\n"
            "class J(jobs.Job):\n"
            "    def run(self):\n"
            "        return 1\n"
            "r = jobs.Runner()\n"
            "r.add(J('a'))\n"
            "r.addCopies(jobs.Job('bb'), 2)\n"
            "assert r.runAll(lambda n, v: None) == 5\n"
        )
        proc = subprocess.run([sys.executable, "-c", code],
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()
