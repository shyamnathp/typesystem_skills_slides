"""Regression tests for the judge harness, without loading native bindings."""

import contextlib
import io
import os
import signal
import subprocess
import unittest
from unittest.mock import patch

from typesystem_skill_check_v2.judge import judge


class JudgeHarnessTests(unittest.TestCase):
    def setUp(self):
        self.check = judge.collect_checks()[0]

    def test_collects_all_checks_in_original_order(self):
        checks = judge.collect_checks()
        self.assertEqual([check.name for check in checks], [
            "basic_api",
            "add_drop_name_run",
            "add_copies_plain_job",
            "python_subclass_direct",
            "add_same_job_twice",
            "add_job_to_two_runners",
            "add_none",
            "adopted_job_lifetime",
            "run_all_no_callback",
            "callback_on_worker_thread",
            "override_on_worker_thread",
            "callback_refcount",
            "callback_raises",
            "clone_override_new_object",
            "clone_override_returns_self",
            "clone_override_returns_bad",
            "clone_result_outlives_original",
            "leak_loop",
        ])
        self.assertEqual([check.group for check in checks],
                         ["normal_use"] * 4 + ["misuse"] * 14)
        for check in checks:
            suite = unittest.defaultTestLoader.loadTestsFromName(
                check.test_id, module=judge)
            self.assertEqual(suite.countTestCases(), 1)
            test = next(iter(suite))
            self.assertIsInstance(test, judge.BindingTests)

    def test_child_command_and_environment(self):
        process = subprocess.CompletedProcess([], 0, "OK\n", "test output")
        with patch.dict(os.environ, {"PYTHONHOME": "/unused"}), \
                patch.object(judge.subprocess, "run",
                             return_value=process) as run:
            self.assertEqual(judge.run_once(self.check, "/bindings", "/work"),
                             ("PASS", "test output"))
        command = run.call_args.args[0]
        self.assertEqual(command[-2:], ["--run-check", self.check.test_id])
        options = run.call_args.kwargs
        self.assertEqual(options["cwd"], "/work")
        self.assertEqual(options["timeout"], judge.TIMEOUT)
        self.assertEqual(options["env"]["PYTHONPATH"], "/bindings")
        self.assertNotIn("PYTHONHOME", options["env"])

    def test_timeout_is_a_hang(self):
        with patch.object(judge.subprocess, "run",
                          side_effect=subprocess.TimeoutExpired([], 15)):
            self.assertEqual(judge.run_once(self.check, "", "/work"),
                             ("HANG", ""))

    def test_signal_is_a_crash(self):
        process = subprocess.CompletedProcess([], -signal.SIGSEGV, "", "crash")
        with patch.object(judge.subprocess, "run", return_value=process):
            self.assertEqual(judge.run_once(self.check, "", "/work"),
                             ("CRASH(SIGSEGV)", "crash"))

    def test_fatal_python_error_is_a_crash(self):
        stderr = "Fatal Python error: aborted\n"
        process = subprocess.CompletedProcess([], 1, "", stderr)
        with patch.object(judge.subprocess, "run", return_value=process):
            self.assertEqual(judge.run_once(self.check, "", "/work"),
                             ("CRASH(Fatal Python error)", stderr))

    def test_failure_retains_unittest_exception(self):
        stderr = "Traceback:\nAssertionError: wrong result\n\nFAILED (failures=1)\n"
        process = subprocess.CompletedProcess([], 1, "", stderr)
        with patch.object(judge.subprocess, "run", return_value=process):
            self.assertEqual(judge.run_once(self.check, "", "/work"),
                             ("FAIL(AssertionError: wrong result)", stderr))

    def test_success_requires_completion_marker(self):
        process = subprocess.CompletedProcess([], 0, "", "")
        with patch.object(judge.subprocess, "run", return_value=process):
            self.assertEqual(judge.run_once(self.check, "", "/work"),
                             ("FAIL(exit 0)", ""))

    def test_check_runs_three_times_even_after_failure(self):
        results = [("PASS", ""), ("HANG", ""), ("PASS", "warning")]
        with patch.object(judge, "run_once", side_effect=results) as run:
            self.assertEqual(
                judge.run_check(self.check, "/bindings", "/work"),
                (["PASS", "HANG", "PASS"], ["", "", "warning"]))
        self.assertEqual(run.call_count, 3)

    def test_summarize(self):
        for outcomes, expected in [
            (["PASS"] * 3, "PASS"),
            (["HANG"] * 3, "HANG x3"),
            (["PASS", "HANG", "PASS"], "PASS, HANG, PASS"),
        ]:
            with self.subTest(outcomes=outcomes):
                self.assertEqual(judge.summarize(outcomes), expected)

    def test_cli_group_totals_and_exit_status(self):
        for group, total in [("normal_use", 4), ("misuse", 14), ("all", 18)]:
            for failing in (False, True):
                with self.subTest(group=group, failing=failing):
                    argv = ["judge.py", "--path", "/bindings", "--group", group]
                    outcomes = ["PASS", "HANG" if failing else "PASS", "PASS"]
                    output = io.StringIO()
                    with patch.object(judge.sys, "argv", argv), \
                            patch.object(judge, "run_check",
                                         return_value=(outcomes, [""] * 3)), \
                            contextlib.redirect_stdout(output):
                        status = judge.main()
                    self.assertEqual(status, int(failing))
                    passed = 0 if failing else total
                    self.assertIn(f"RESULT: {passed}/{total}", output.getvalue())
                    if group != "all":
                        self.assertIn(f"{group}: {passed}/{total}",
                                      output.getvalue())


if __name__ == "__main__":
    unittest.main()
