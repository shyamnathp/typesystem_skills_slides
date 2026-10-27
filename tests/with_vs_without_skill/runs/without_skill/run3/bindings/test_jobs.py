"""Tests for the jobs shiboken binding.

Run with the build's module directory on sys.path:
    PYTHONPATH=build/module python bindings/test_jobs.py
"""

import gc
import threading
import unittest
import weakref

import jobs  # first, to check it loads without a prior shiboken6 import
import shiboken6


class PyJob(jobs.Job):
    def __init__(self, name, value):
        super().__init__(name)
        self.value = value
        self.thread = None

    def run(self):
        self.thread = threading.get_ident()
        return self.value

    def clone(self):
        return PyJob(self.name() + "-copy", self.value)


class FailingJob(jobs.Job):
    def run(self):
        raise RuntimeError("boom")


class TestJob(unittest.TestCase):
    def test_base_job(self):
        job = jobs.Job("abcd")
        self.assertEqual(job.name(), "abcd")
        self.assertEqual(job.run(), 4)

    def test_clone_from_python_is_python_owned(self):
        copy = jobs.Job("xyz").clone()
        self.assertEqual(copy.name(), "xyz")
        self.assertTrue(shiboken6.ownedByPython(copy))

    def test_not_copyable(self):
        with self.assertRaises(TypeError):
            jobs.Job(jobs.Job("a"))


class TestRunner(unittest.TestCase):
    def test_empty(self):
        runner = jobs.Runner()
        self.assertEqual(runner.count(), 0)
        self.assertEqual(runner.names(), [])
        self.assertEqual(runner.runAll(None), 0)

    def test_add_transfers_ownership(self):
        runner = jobs.Runner()
        job = jobs.Job("abc")
        runner.add(job)
        self.assertFalse(shiboken6.ownedByPython(job))
        del job
        gc.collect()
        self.assertEqual(runner.names(), ["abc"])
        self.assertEqual(runner.runAll(None), 3)

    def test_python_override_survives_and_runs_on_worker(self):
        runner = jobs.Runner()
        job = PyJob("py", 42)
        ref = weakref.ref(job)
        runner.add(job)
        del job
        gc.collect()
        # C++ owns it now; the Python part must stay alive.
        self.assertIsNotNone(ref())
        results = []
        total = runner.runAll(lambda name, r: results.append((name, r)))
        self.assertEqual(total, 42)
        self.assertEqual(results, [("py", 42)])
        self.assertNotEqual(ref().thread, threading.get_ident())
        # ~Runner() deletes the job, which releases the Python object.
        del runner
        gc.collect()
        self.assertTrue(ref() is None or not shiboken6.isValid(ref()))

    def test_callback_order_and_total(self):
        runner = jobs.Runner()
        for name in ("a", "bb", "ccc"):
            runner.add(jobs.Job(name))
        runner.add(PyJob("p", 10))
        seen = []
        total = runner.runAll(lambda n, r: seen.append((n, r)))
        self.assertEqual(total, 1 + 2 + 3 + 10)
        self.assertEqual(seen, [("a", 1), ("bb", 2), ("ccc", 3), ("p", 10)])
        self.assertEqual(runner.names(), ["a", "bb", "ccc", "p"])

    def test_add_copies_cpp_job(self):
        runner = jobs.Runner()
        proto = jobs.Job("abcde")
        runner.addCopies(proto, 3)
        self.assertEqual(runner.count(), 3)
        self.assertTrue(shiboken6.ownedByPython(proto))
        self.assertEqual(runner.runAll(None), 15)

    def test_add_copies_python_clone(self):
        runner = jobs.Runner()
        proto = PyJob("proto", 7)
        runner.addCopies(proto, 2)
        gc.collect()
        self.assertEqual(runner.names(), ["proto-copy", "proto-copy"])
        # Python run() override of the clones runs: 7 each.
        self.assertEqual(runner.runAll(None), 14)
        del runner
        gc.collect()

    def test_callback_exception_propagates(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("a"))
        runner.add(jobs.Job("b"))
        calls = []

        def cb(name, result):
            calls.append(name)
            raise ValueError("bad callback")

        with self.assertRaises(ValueError):
            runner.runAll(cb)
        self.assertEqual(calls, ["a"])
        # Runner is still usable afterwards.
        self.assertEqual(runner.runAll(None), 2)

    def test_non_callable_rejected(self):
        with self.assertRaises(TypeError):
            jobs.Runner().runAll(5)

    def test_override_exception_does_not_crash(self):
        runner = jobs.Runner()
        runner.add(FailingJob("f"))
        runner.add(jobs.Job("ok"))
        # shiboken prints the error from the worker thread and uses
        # 0 as the result of the failed override; nothing is raised.
        self.assertEqual(runner.runAll(None), 2)

    def test_many_runs_stress(self):
        runner = jobs.Runner()
        for i in range(50):
            runner.add(PyJob(f"j{i}", i))
        for _ in range(20):
            self.assertEqual(runner.runAll(lambda n, r: None),
                             sum(range(50)))


if __name__ == "__main__":
    unittest.main()
