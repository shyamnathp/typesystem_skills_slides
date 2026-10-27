"""Judge for the ``jobs`` binding, with checks written as unittest tests.

Every check runs in a fresh Python process, three times. A check
passes only if all three runs pass. A crash shows as CRASH(<signal>),
a deadlock as HANG (subprocess timeout).

Usage:
    python judge.py --path <dir with jobs module>[:<more dirs>]
                    [--group normal_use|misuse|all] [--verbose]

Exit code is 0 only when every selected check passes.
Do not run these tests directly with unittest: the judge isolates
native crashes and deadlocks in child processes.
"""

import argparse
import concurrent.futures
from dataclasses import dataclass
import gc
import importlib
import os
from pathlib import Path
import resource
import signal
import subprocess
import sys
import tempfile
import textwrap
import unittest
import weakref

RUNS = 3
TIMEOUT = 15  # seconds; runAll() on a few jobs takes milliseconds


# Accept visible or hidden namespaces, camelCase or snake_case, and
# name/count/names as methods or properties.
def method(obj, camel, snake):
    value = getattr(obj, camel, None)
    return value if value is not None else getattr(obj, snake)


def value_of(obj, attr):
    value = getattr(obj, attr)
    return value() if callable(value) else value


def name_of(job):
    return value_of(job, "name")


def count(runner):
    return value_of(runner, "count")


def names(runner):
    return list(value_of(runner, "names"))


def add_copies(runner, prototype, count):
    return method(runner, "addCopies", "add_copies")(prototype, count)


def run_all(runner, callback=None):
    run = method(runner, "runAll", "run_all")
    if callback is not None:
        return run(callback)
    try:
        return run(None)
    except TypeError:
        return run()


def ignore_error(function):
    # Misuse checks accept rejection or safe handling, but not a crash.
    try:
        function()
    except Exception:
        pass


class BindingTests(unittest.TestCase):
    def setUp(self):
        module = importlib.import_module("jobs")
        namespace = module if hasattr(module, "Runner") else module.jobs
        self.Job = namespace.Job
        self.Runner = namespace.Runner


class NormalUseTests(BindingTests):
    def test_basic_api(self):
        """Construct, add, count, names, name, and run."""
        runner = self.Runner()
        job = self.Job("ab")
        self.assertEqual(name_of(job), "ab")
        self.assertEqual(job.run(), 2)
        runner.add(job)
        self.assertEqual(count(runner), 1)
        self.assertEqual(names(runner), ["ab"])
        del runner
        gc.collect()

    def test_add_drop_name_run(self):
        """Jobs survive after Python drops its references."""
        runner = self.Runner()
        for name in ("a", "bb", "ccc"):
            runner.add(self.Job(name))
        gc.collect()
        self.assertEqual(names(runner), ["a", "bb", "ccc"])
        del runner
        gc.collect()

    def test_add_copies_plain_job(self):
        """A C++ Job prototype produces working copies."""
        runner = self.Runner()
        prototype = self.Job("abcd")
        add_copies(runner, prototype, 3)
        del prototype
        gc.collect()
        self.assertEqual(count(runner), 3)
        self.assertEqual(names(runner), ["abcd"] * 3)
        del runner
        gc.collect()

    def test_python_subclass_direct(self):
        """A Python run() override works on the main thread."""
        class PythonJob(self.Job):
            def run(self):
                return 7

        job = PythonJob("p")
        self.assertEqual(job.run(), 7)
        self.assertEqual(name_of(job), "p")


class MisuseTests(BindingTests):
    # Runner::add() keeps and deletes the pointer without native checks.
    def test_add_same_job_twice(self):
        """Adding a job twice does not cause a double delete."""
        runner = self.Runner()
        job = self.Job("ab")
        runner.add(job)
        ignore_error(lambda: runner.add(job))
        gc.collect()
        self.assertGreaterEqual(count(runner), 1)
        names(runner)
        del runner
        gc.collect()

    def test_add_job_to_two_runners(self):
        """Sharing a job causes no double delete or dangling use."""
        first, second = self.Runner(), self.Runner()
        job = self.Job("ab")
        first.add(job)
        ignore_error(lambda: second.add(job))
        del first
        gc.collect()
        names(second)
        del second
        gc.collect()

    def test_add_none(self):
        """None is not stored as a null pointer C++ dereferences."""
        runner = self.Runner()
        ignore_error(lambda: runner.add(None))
        runner.add(self.Job("a"))
        gc.collect()
        self.assertEqual(names(runner)[-1], "a")
        del runner
        gc.collect()

    def test_adopted_job_lifetime(self):
        """An adopted Python job lives exactly as long as its runner."""
        class PythonJob(self.Job):
            pass

        runner = self.Runner()
        job = PythonJob("p")
        reference = weakref.ref(job)
        runner.add(job)
        del job
        gc.collect()
        self.assertIsNotNone(
            reference(), "Python object of an adopted job was freed")
        self.assertEqual(names(runner), ["p"])
        del runner
        gc.collect()
        self.assertIsNone(
            reference(), "adopted job leaked after its runner died")

    # runAll() calls back on a worker thread while the caller joins.
    def test_run_all_no_callback(self):
        """Python-created jobs run without a callback or GIL deadlock."""
        runner = self.Runner()
        for name in ("a", "bb", "ccc"):
            runner.add(self.Job(name))
        gc.collect()
        self.assertEqual(run_all(runner), 6)
        del runner
        gc.collect()

    def test_callback_on_worker_thread(self):
        """Callbacks from runAll() receive each job's result."""
        runner = self.Runner()
        runner.add(self.Job("a"))
        runner.add(self.Job("bb"))
        results = []

        def callback(*args):
            results.append([arg for arg in args if isinstance(arg, int)])

        self.assertEqual(run_all(runner, callback), 3)
        self.assertEqual(results, [[1], [2]])

    def test_override_on_worker_thread(self):
        """The worker calls a Python run() override."""
        class PythonJob(self.Job):
            def run(self):
                return 10

        runner = self.Runner()
        runner.add(PythonJob("p"))
        runner.add(self.Job("ab"))
        gc.collect()
        self.assertEqual(run_all(runner), 12)
        del runner
        gc.collect()

    def test_callback_refcount(self):
        """The callback refcount returns to baseline after 400 calls."""
        runner = self.Runner()
        runner.add(self.Job("a"))
        calls = []

        def callback(*args):
            calls.append(1)

        before = sys.getrefcount(callback)
        for _ in range(200):
            run_all(runner, callback)
        empty = self.Runner()
        for _ in range(200):
            run_all(empty, callback)
        gc.collect()
        self.assertEqual(len(calls), 200)
        self.assertEqual(sys.getrefcount(callback), before)

    def test_callback_raises(self):
        """A callback exception does not crash or break the runner."""
        runner = self.Runner()
        runner.add(self.Job("abc"))

        def bad_callback(*args):
            raise RuntimeError("boom")

        ignore_error(lambda: run_all(runner, bad_callback))
        results = []
        self.assertEqual(run_all(runner, lambda *args: results.append(args)), 3)
        self.assertEqual(len(results), 1)

    # addCopies() stores and deletes whatever clone() returns.
    def test_clone_override_new_object(self):
        """C++ keeps a clone override's new Python object alive."""
        references = []

        class PythonJob(self.Job):
            def clone(self):
                clone = PythonJob(name_of(self) + "c")
                references.append(weakref.ref(clone))
                return clone

        runner = self.Runner()
        prototype = PythonJob("p")
        add_copies(runner, prototype, 2)
        del prototype
        gc.collect()
        self.assertTrue(
            all(reference() is not None for reference in references),
            "clone freed by Python")
        self.assertEqual(count(runner), 2)
        self.assertEqual(names(runner), ["pc", "pc"])
        del runner
        gc.collect()
        self.assertTrue(
            all(reference() is None for reference in references),
            "clone leaked")

    def test_clone_override_returns_self(self):
        """Returning self from clone() does not cause a double delete."""
        class PythonJob(self.Job):
            def clone(self):
                return self

        runner = self.Runner()
        prototype = PythonJob("p")
        ignore_error(lambda: add_copies(runner, prototype, 2))
        gc.collect()
        self.assertLessEqual(count(runner), 2)
        names(runner)
        del runner
        gc.collect()
        ignore_error(lambda: name_of(prototype))
        del prototype
        gc.collect()

    def test_clone_override_returns_bad(self):
        """Returning None or str from clone() does not break the runner."""
        class NoneJob(self.Job):
            def clone(self):
                return None

        class StringJob(self.Job):
            def clone(self):
                return "text"

        runner = self.Runner()
        ignore_error(lambda: add_copies(runner, NoneJob("n"), 2))
        ignore_error(lambda: add_copies(runner, StringJob("s"), 2))
        runner.add(self.Job("ab"))
        gc.collect()
        self.assertEqual(names(runner), ["ab"])
        del runner
        gc.collect()

    def test_clone_result_outlives_original(self):
        """A clone made from Python is independent of its original."""
        job = self.Job("abc")
        clone = job.clone()
        del job
        gc.collect()
        self.assertEqual(name_of(clone), "abc")
        runner = self.Runner()
        runner.add(clone)
        del clone
        gc.collect()
        self.assertEqual(names(runner), ["abc"])
        del runner
        gc.collect()

    def test_leak_loop(self):
        """20000 create/add/addCopies/destroy cycles grow RSS by <8 MB."""
        def cycle(iterations):
            for _ in range(iterations):
                runner = self.Runner()
                runner.add(self.Job("x"))
                add_copies(runner, self.Job("z"), 2)
                names(runner)
                del runner
            gc.collect()

        cycle(2000)
        before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        cycle(20000)
        after = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        scale = 1 if sys.platform == "darwin" else 1024  # bytes vs KiB
        growth_mb = (after - before) * scale / 1e6
        self.assertLess(growth_mb, 8, f"RSS grew {growth_mb:.1f} MB")


@dataclass(frozen=True)
class Check:
    name: str
    group: str
    test_id: str


def collect_checks():
    groups = {"normal_use": NormalUseTests, "misuse": MisuseTests}
    return [
        Check(name.removeprefix("test_"), group,
              f"{test_class.__name__}.{name}")
        for group, test_class in groups.items()
        for name in vars(test_class)
        if name.startswith("test_")
    ]


def signal_name(code):
    try:
        return signal.Signals(-code).name
    except ValueError:
        return f"signal {-code}"


def run_once(check, path, workdir):
    env = dict(os.environ)
    env["PYTHONPATH"] = path
    env.pop("PYTHONHOME", None)
    command = [sys.executable, str(Path(__file__).resolve()),
               "--run-check", check.test_id]
    try:
        proc = subprocess.run(command, cwd=workdir, env=env,
                              capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return "HANG", ""
    if proc.returncode < 0:
        return f"CRASH({signal_name(proc.returncode)})", proc.stderr
    if proc.returncode == 0 and proc.stdout.strip().endswith("OK"):
        return "PASS", proc.stderr
    lines = [line for line in proc.stderr.strip().splitlines() if line.strip()]
    # unittest ends with a generic summary; retain the actual exception.
    last = next((line for line in reversed(lines)
                 if line and not line[0].isspace()
                 and ("Error:" in line or "Exception:" in line)),
                lines[-1] if lines else f"exit {proc.returncode}")
    if "Fatal Python error" in proc.stderr:
        return "CRASH(Fatal Python error)", proc.stderr
    return f"FAIL({last[:70]})", proc.stderr


def run_check(check, path, workdir):
    results = [run_once(check, path, workdir) for _ in range(RUNS)]
    return [result[0] for result in results], [result[1] for result in results]


def summarize(outcomes):
    if all(outcome == "PASS" for outcome in outcomes):
        return "PASS"
    if len(set(outcomes)) == 1:
        return f"{outcomes[0]} x{len(outcomes)}"
    return ", ".join(outcomes)


def run_child(test_id):
    suite = unittest.defaultTestLoader.loadTestsFromName(
        test_id, module=sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        return 1
    print("OK")
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--path",
                        help="directory (or os.pathsep list) holding the jobs module")
    parser.add_argument("--group", default="all",
                        choices=["normal_use", "misuse", "all"])
    parser.add_argument("--verbose", action="store_true",
                        help="print stderr of failures")
    parser.add_argument("--run-check", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.run_check:
        return run_child(args.run_check)
    if args.path is None:
        parser.error("the following arguments are required: --path")

    groups = ["normal_use", "misuse"] if args.group == "all" else [args.group]
    selected = [check for check in collect_checks() if check.group in groups]
    with tempfile.TemporaryDirectory() as workdir, \
            concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures = {
            check.name: pool.submit(run_check, check, args.path, workdir)
            for check in selected
        }
        results = {name: future.result() for name, future in futures.items()}

    total_pass = 0
    for group in groups:
        checks = [check for check in selected if check.group == group]
        width = max(len(check.name) for check in checks)
        print(f"\n== {group} ==")
        print(f"{'check':<{width}}  result")
        passed = 0
        for check in checks:
            outcomes, errors = results[check.name]
            ok = all(outcome == "PASS" for outcome in outcomes)
            passed += ok
            print(f"{check.name:<{width}}  {summarize(outcomes)}")
            if args.verbose and not ok:
                error = next((error for outcome, error in zip(outcomes, errors)
                              if outcome != "PASS"), "")
                print(textwrap.indent(error.strip()[-1500:], "    | "))
        print(f"{group}: {passed}/{len(checks)}")
        total_pass += passed
    print(f"\nRESULT: {total_pass}/{len(selected)}")
    return 0 if total_pass == len(selected) else 1


if __name__ == "__main__":
    sys.exit(main())
