"""Behaviour tests for the jobs binding.

Run with the build directory on PYTHONPATH:
    PYTHONPATH=../build python test_jobs.py
"""

import gc
import resource
import subprocess
import sys
import threading
import time
import tracemalloc
import unittest

import jobs
from shiboken6 import Shiboken
from shibokensupport.signature import get_signature


class Value(jobs.Job):
    """Python subclass: run() returns a stored value or raises it."""

    def __init__(self, name, value):
        super().__init__(name)
        self.value = value

    def run(self):
        if isinstance(self.value, BaseException):
            raise self.value
        return self.value

    def clone(self):
        return Value(self.name() + "+", self.value * 10)


def is_deleted(obj):
    try:
        obj.name()
    except RuntimeError as e:
        return "already deleted" in str(e)
    return False


class ApiTest(unittest.TestCase):

    def test_public_surface(self):
        names = {n for n in dir(jobs) if not n.startswith("_")}
        self.assertEqual(names, {"Job", "Runner"})
        self.assertEqual({n for n in dir(jobs.Job) if not n.startswith("_")},
                         {"name", "run", "clone"})
        self.assertEqual({n for n in dir(jobs.Runner) if not n.startswith("_")},
                         {"add", "addCopies", "runAll", "count", "names"})

    def test_signatures(self):
        self.assertEqual(
            str(get_signature(jobs.Runner.runAll)),
            "(self, onDone: collections.abc.Callable[[str, int], None] | None, /) -> int")
        self.assertEqual(str(get_signature(jobs.Job.clone)), "(self, /) -> jobs.Job")

    def test_plain_job(self):
        job = jobs.Job("abc")
        self.assertEqual(job.name(), "abc")
        self.assertEqual(job.run(), 3)

    def test_wrong_arguments(self):
        with self.assertRaises(TypeError):
            jobs.Job(1)
        runner = jobs.Runner()
        with self.assertRaises(TypeError):
            runner.add("x")
        with self.assertRaises(TypeError):
            runner.add(None)
        with self.assertRaises(TypeError):
            runner.addCopies(None, 1)
        with self.assertRaises(TypeError):
            runner.runAll(5)
        with self.assertRaises(TypeError):
            runner.runAll()
        self.assertEqual(runner.count(), 0)

    def test_none_name_is_empty_string(self):
        # Recorded decision: std::string accepts None as "" (shiboken).
        self.assertEqual(jobs.Job(None).name(), "")

    def test_negative_count_adds_nothing(self):
        runner = jobs.Runner()
        runner.addCopies(jobs.Job("a"), -5)
        self.assertEqual(runner.count(), 0)


class OwnershipTest(unittest.TestCase):

    def test_added_python_job_lives_in_runner(self):
        runner = jobs.Runner()
        runner.add(Value("v", 7))          # no Python name left
        gc.collect()
        self.assertEqual(runner.runAll(None), 7)   # Python run() still used
        self.assertEqual(runner.names(), ["v"])

    def test_added_job_wrapper_invalid_after_runner_dies(self):
        runner = jobs.Runner()
        py_job = Value("py", 1)
        factory_job = jobs.Job("factory").clone()  # native, not a subclass
        self.assertTrue(Shiboken.ownedByPython(factory_job))
        self.assertFalse(Shiboken.createdByPython(factory_job))
        runner.add(py_job)
        runner.add(factory_job)
        self.assertFalse(Shiboken.ownedByPython(py_job))
        self.assertFalse(Shiboken.ownedByPython(factory_job))
        # Still usable while the runner lives.
        self.assertEqual(py_job.name(), "py")
        self.assertEqual(factory_job.name(), "factory")
        self.assertEqual(runner.runAll(None), 1 + 7)
        del runner
        gc.collect()
        self.assertTrue(is_deleted(py_job))
        self.assertTrue(is_deleted(factory_job))

    def test_same_job_twice_rejected(self):
        runner = jobs.Runner()
        other = jobs.Runner()
        job = jobs.Job("once")
        runner.add(job)
        with self.assertRaisesRegex(ValueError, "already belongs to a Runner"):
            runner.add(job)
        with self.assertRaisesRegex(ValueError, "already belongs to a Runner"):
            other.add(job)
        self.assertEqual(runner.count(), 1)
        self.assertEqual(other.count(), 0)
        del runner, other
        gc.collect()
        self.assertTrue(is_deleted(job))

    def test_clone_from_python_is_owned_by_python(self):
        clone = jobs.Job("abc").clone()
        self.assertEqual(clone.name(), "abc")
        self.assertTrue(Shiboken.ownedByPython(clone))
        del clone
        gc.collect()

    def test_add_copies_with_python_clone(self):
        runner = jobs.Runner()
        prototype = Value("p", 2)
        runner.addCopies(prototype, 3)
        del prototype
        gc.collect()
        self.assertEqual(runner.names(), ["p+"] * 3)
        # The copies are Python objects kept alive by C++ ownership:
        # their run() returns 20, not len(name).
        self.assertEqual(runner.runAll(None), 60)

    def test_add_copies_with_native_clone(self):
        runner = jobs.Runner()
        prototype = jobs.Job("abcd")
        runner.addCopies(prototype, 2)
        self.assertEqual(runner.runAll(None), 8)
        self.assertEqual(prototype.name(), "abcd")  # prototype not taken

    def test_bad_clone_results(self):
        class Clone(jobs.Job):
            def __init__(self, mode):
                super().__init__("c")
                self.mode = mode
                self.kept = jobs.Job("kept")

            def clone(self):
                if self.mode == "raise":
                    raise OSError("nope")
                return {"none": None, "str": "x", "owned": self.kept}[self.mode]

        cases = {"none": TypeError, "str": TypeError, "raise": OSError}
        for mode, error in cases.items():
            with self.subTest(mode=mode):
                runner = jobs.Runner()
                with self.assertRaises(error):
                    runner.addCopies(Clone(mode), 2)
                self.assertEqual(runner.count(), 0)   # null results skipped
                self.assertEqual(runner.runAll(None), 0)

        # A Job that a Runner already owns must not be stored twice.
        runner = jobs.Runner()
        prototype = Clone("owned")
        runner.add(prototype.kept)
        with self.assertRaisesRegex(ValueError, "new Job that Python owns"):
            runner.addCopies(prototype, 1)
        self.assertEqual(runner.count(), 1)

    def test_clone_returning_self_is_taken_once(self):
        class SelfClone(jobs.Job):
            def clone(self):
                return self

        runner = jobs.Runner()
        prototype = SelfClone("s")
        with self.assertRaisesRegex(ValueError, "new Job that Python owns"):
            runner.addCopies(prototype, 2)
        self.assertEqual(runner.count(), 1)     # stored once, not twice
        self.assertEqual(runner.runAll(None), 1)
        del runner
        gc.collect()
        self.assertTrue(is_deleted(prototype))


class RunAllTest(unittest.TestCase):

    def test_callback_receives_each_job(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("a"))
        runner.add(Value("b", 5))
        seen = []
        self.assertEqual(runner.runAll(lambda name, res: seen.append((name, res))), 6)
        self.assertEqual(seen, [("a", 1), ("b", 5)])
        self.assertEqual(runner.runAll(None), 6)

    def test_callback_runs_on_worker_thread(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("a"))
        threads = []
        runner.runAll(lambda *_: threads.append(threading.get_ident()))
        self.assertNotEqual(threads, [threading.get_ident()])

    def test_callback_reference_released(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("a"))

        def callback(name, result):
            pass

        before = sys.getrefcount(callback)
        for _ in range(10):
            runner.runAll(callback)
        self.assertEqual(sys.getrefcount(callback), before)
        empty = jobs.Runner()
        empty.runAll(callback)                 # never called
        self.assertEqual(sys.getrefcount(callback), before)

    def test_callback_error_raised_from_run_all(self):
        runner = jobs.Runner()
        runner.add(jobs.Job("a"))
        runner.add(jobs.Job("bb"))
        calls = []

        def callback(name, result):
            calls.append(name)
            raise ValueError("callback failed")

        with self.assertRaisesRegex(ValueError, "callback failed"):
            runner.runAll(callback)
        self.assertEqual(calls, ["a"])          # skipped after the error
        self.assertEqual(runner.runAll(None), 3)

    def test_run_override_bad_results_raise(self):
        cases = [("text", TypeError), (None, TypeError), (3.5, TypeError),
                 (2 ** 40, OverflowError), (-2 ** 40, OverflowError),
                 (KeyError("boom"), KeyError)]
        for value, error in cases:
            with self.subTest(value=value):
                runner = jobs.Runner()
                runner.add(Value("bad", value))
                runner.add(jobs.Job("abcd"))
                seen = []
                with self.assertRaises(error):
                    runner.runAll(lambda name, res: seen.append(name))
                self.assertEqual(seen, [])
                self.assertEqual(runner.count(), 2)

    def test_run_override_good_results(self):
        for value, expected in [(True, 1), (0, 0), (-3, -3), (2 ** 31 - 1, 2 ** 31 - 1)]:
            runner = jobs.Runner()
            runner.add(Value("v", value))
            self.assertEqual(runner.runAll(None), expected)

    def test_first_of_several_errors_is_raised(self):
        runner = jobs.Runner()
        runner.add(Value("a", KeyError("first")))
        runner.add(Value("b", KeyError("second")))
        with self.assertRaisesRegex(KeyError, "first"):
            runner.runAll(None)

    def test_python_call_of_base_run(self):
        job = Value("abc", 9)
        self.assertEqual(job.run(), 9)
        self.assertEqual(jobs.Job.run(job), 3)  # C++ implementation

    def test_runner_cannot_change_while_running(self):
        errors = []

        class Mutate(jobs.Job):
            def run(self):
                for call in (lambda: runner.add(jobs.Job("x")),
                             lambda: runner.addCopies(jobs.Job("y"), 1)):
                    try:
                        call()
                    except RuntimeError as e:
                        errors.append(str(e))
                return 1

        runner = jobs.Runner()
        runner.add(Mutate("m"))
        self.assertEqual(runner.runAll(None), 1)
        self.assertEqual(errors, ["cannot change a Runner while its jobs are running"] * 2)
        self.assertEqual(runner.count(), 1)
        runner.add(jobs.Job("after"))            # allowed again
        self.assertEqual(runner.count(), 2)

    def test_nested_run_all_of_other_runner(self):
        inner = jobs.Runner()
        inner.add(jobs.Job("abc"))

        class Nested(jobs.Job):
            def run(self):
                return inner.runAll(None)

        outer = jobs.Runner()
        outer.add(Nested("n"))
        self.assertEqual(outer.runAll(None), 3)

    def test_gil_released_while_running(self):
        class Sleep(jobs.Job):
            def run(self):
                time.sleep(0.2)
                return 1

        counter = [0]
        stop = threading.Event()

        def spin():
            while not stop.is_set():
                counter[0] += 1
                time.sleep(0.001)

        runner = jobs.Runner()
        runner.add(Sleep("s"))
        thread = threading.Thread(target=spin)
        thread.start()
        try:
            runner.runAll(None)
        finally:
            stop.set()
            thread.join()
        self.assertGreater(counter[0], 10)

    def test_repeated_run_all_memory(self):
        runner = jobs.Runner()
        for i in range(20):
            runner.add(Value(f"v{i}", i))

        def callback(name, result):
            pass

        def workload(n):
            for _ in range(n):
                runner.runAll(callback)

        workload(200)                             # warm up
        gc.collect()
        tracemalloc.start()
        rss_before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        snap_before = tracemalloc.take_snapshot()
        workload(2000)
        gc.collect()
        snap_after = tracemalloc.take_snapshot()
        rss_after = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        tracemalloc.stop()
        py_growth = sum(s.size_diff for s in snap_after.compare_to(snap_before, "filename"))
        self.assertLess(py_growth, 64 * 1024)
        # ru_maxrss is bytes on macOS, KiB on Linux; 8 MiB either way.
        limit = 8 * 1024 * 1024 if sys.platform == "darwin" else 8 * 1024
        self.assertLess(rss_after - rss_before, limit)


class CrashTest(unittest.TestCase):
    """Cases that would crash on a wrong lifetime rule, run in a child."""

    def run_child(self, code):
        proc = subprocess.run([sys.executable, "-c", "import gc, jobs\n" + code],
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def test_runner_destroyed_with_mixed_jobs(self):
        out = self.run_child(
            "class P(jobs.Job):\n"
            "    def run(self): return 1\n"
            "r = jobs.Runner()\n"
            "keep = [P('a'), jobs.Job('b').clone(), jobs.Job('c')]\n"
            "for j in keep: r.add(j)\n"
            "r.addCopies(P('d'), 2)\n"
            "r.runAll(None)\n"
            "del r\n"
            "gc.collect()\n"
            "for j in keep:\n"
            "    try: j.name()\n"
            "    except RuntimeError: print('invalid')\n")
        self.assertEqual(out.split(), ["invalid"] * 3)

    def test_unraised_runner_shutdown(self):
        # Runner alive at interpreter exit, holding Python jobs.
        self.run_child(
            "class P(jobs.Job):\n"
            "    def run(self): return 1\n"
            "r = jobs.Runner()\n"
            "r.add(P('a'))\n"
            "r.addCopies(P('b'), 2)\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
