# Decisions for the `jobs` binding

Evidence comes from `library/include/jobs/jobs.h` and
`library/src/jobs.cpp` (unchanged). The tests named here are in
`test_jobs.py`. No generator, compiler or import check proves an ownership
rule. The tests are the only evidence for these rules.

| # | Behaviour | Decision | Evidence / reason | Status | Test |
|---|---|---|---|---|---|
| 1 | Exceptions raised in Python code during `runAll()` (callback or `run()` override) | Print the traceback, continue with the next job, `runAll()` returns the total. A raising or invalid `run()` override counts as 0. | Library runs jobs on a worker thread and has no error path. | **User decision (Q1, option B)** | `test_callback_raising_is_reported_and_runall_continues`, `test_run_override_raising_prints_and_continues`, `test_run_override_bad_results` |
| 2 | How callback errors are printed | `PyErr_WriteUnraisable(callback)` (goes through `sys.unraisablehook`, prints "Exception ignored in: <callback>" plus traceback), not `PyErr_Print()`. | `PyErr_Print()` turns `SystemExit` raised in the callback into process exit from the worker thread. `WriteUnraisable` prints every exception type and never exits, which matches "print and continue". | Own decision | `test_callback_system_exit_does_not_end_process`, `test_callback_wrong_arity_continues` |
| 3 | Python names | The `jobs` C++ namespace is hidden (`visible="no"`): `jobs.Job`, `jobs.Runner`. | Module and namespace have the same name; `jobs.jobs.Job` adds nothing. The header has only one namespace. | Own decision | all tests |
| 4 | `Job`, `Runner` type kind | `object-type` both. | Copy constructors deleted; `Job` has virtuals meant to be overridden ("Subclass it and override run()"). | Derived | - |
| 5 | `Runner::add(Job*)` ownership | `parent index="this"`: the runner owns the job. The Python wrapper stays usable while the runner lives, and is invalidated when the runner is destroyed. | `add()` stores the pointer in `m_jobs`; `~Runner()` deletes every element. A real owner/child destruction relationship, so `parent` rather than `define-ownership c++` (which would invalidate a factory-created wrapper at once). The parent link also keeps a Python subclass object (and its overrides) alive. | Derived | `test_add_keeps_job_alive`, `test_lifecycle_python_created`, `test_lifecycle_factory_created` |
| 6 | `add(None)` | Rejected with `TypeError` (`no-null-pointer`). | `add()` stores null without a check; `runAll()` and `names()` then dereference it and crash. | Derived | `test_add_rejects_none` |
| 7 | Adding a job that already has an owner | Rejected with `ValueError` ("this Job already belongs to a Runner"). Checks that Python still owns the wrapper (`Shiboken::Object::hasOwnership`). | `~Runner()` deletes each element with no duplicate check. Adding the same job twice, or to two runners, or adding a job that C++ already took over through `addCopies`, would delete it twice. Generated wrapper checked: the library call is still emitted after the guard. | Derived | `test_add_rejects_second_owner`, `test_add_rejects_job_already_given_to_cpp` |
| 8 | `Job::clone()` called from Python | Python owns the result (`define-ownership class="target" owner="target"`). | `Job::clone()` returns `new Job(m_name)`. Without the explicit rule the return-value heuristic (enabled by the CMake macro) would parent the copy to its source. | Derived | `test_clone_called_from_python_is_owned_by_python` |
| 9 | Result of a Python `clone()` override | C++ owns it (`define-ownership class="native" owner="c++"`). The result must be a `Job` that Python owns: `None` or a wrong type gives `TypeError`, a job that is already owned elsewhere gives `ValueError`. A rejected result becomes a null pointer. | `addCopies()` stores each clone in `m_jobs`, `~Runner()` deletes it. `addCopies()` skips a null clone (`if (Job *copy = prototype.clone())`), so rejecting is safe. `addCopies()` is called from Python, so the stored error is raised at that call. Copies made before the bad result stay in the runner. | Derived | `test_add_copies_uses_python_clone_override`, `test_bad_clone_override_results`, `test_clone_override_returning_self`, `test_clone_override_raising` |
| 10 | Result of a Python `run()` override | Must be an `int` that fits in a C `int`. Otherwise a `TypeError`/`OverflowError` is printed (on the worker thread) and the job counts as 0. | Without this, shiboken's pre-check only warns and hands C++ a made-up 0. Follows decision 1. | Own decision, follows Q1 | `test_run_override_bad_results` |
| 11 | `runAll(const DoneCallback&)` | Replaced by `runAll(onDone)` taking a callable or `None`; `None` means no callback. The argument is required (no default), like in C++. Not callable / not `None` gives `TypeError`. The callable is held by `Shiboken::PyObjectHolder` only for the call. | shiboken has no `std::function` conversion (reject log: "Cannot find type entry for std::function"). `runAll()` checks `if (onDone)`, so an empty function is valid. `onDone` is only used during the call (captured by reference in the worker lambda, not stored). | Derived | `test_run_all_callback`, `test_run_all_wrong_arguments`, `test_callback_reference_count` |
| 12 | GIL during `runAll()` | Released around the library call; the callback wrapper takes the GIL with `Shiboken::GilState`; generated overrides take it themselves. | `runAll()` starts a `std::thread` and waits in `join()`. Holding the GIL there deadlocks on the first Python call from the worker. This is required for correctness, not a choice. | Derived | `test_gil_released_while_running` (overrides + callback on worker, Python thread advances) |
| 13 | Subclass without a `clone()` override used with `addCopies()` | Left as library behaviour: copies are plain `Job`s (base `run()`). | `Job::clone()` returns `new Job(m_name)`. Changing this would change library semantics. Users who subclass and use `addCopies()` must override `clone()`. | Own decision (documented) | `test_add_copies_without_clone_override_slices` |
| 14 | `addCopies(prototype, count)` with `count <= 0` | No special handling: adds nothing. | The loop `for (i = 0; i < count; ++i)` is simply skipped. | Derived | `test_add_copies_of_base_job` |
| 15 | Limited API | Built with `Py_LIMITED_API=0x030a0000`. Injected code only uses stable-ABI calls (`PyObject_CallFunctionObjArgs`, `PyErr_WriteUnraisable`, `PyLong_*`). | Propagated by the `Shiboken6::libshiboken` target (seen in `build.ninja`); not a free choice. | Derived | build |

## Excluded or changed API

- `Runner::runAll(const DoneCallback&)`: the C++ signature is not bound.
  It is replaced by the Python-callable version (decision 11).
- `jobs::DoneCallback` (a `std::function` typedef): no Python type. Pass
  any callable `(name: str, result: int)`.
- Deleted copy constructors and assignment operators: not bound
  (C++ deletes them).

## Known limitations (toolchain 6.12.0a1)

- `shiboken6-genpyi` fails for this module with
  `NameError: name 'PySide6' is not defined` in
  `pyi_generator.find_imports`, even when PySide6 is imported first. So no
  `.pyi` file is produced, and the incomplete stub was removed. Methods
  also have no `__signature__` attribute at run time. The signatures that
  shiboken shows in `TypeError` messages are correct, for example
  `jobs.Runner.addCopies(prototype: jobs.Job, count: int, /)`.
- `dir(jobs)` lists `Job` and `Runner` twice, but `jobs.__dict__` has each
  only once. The cause is the module's `__dir__`, which shiboken
  generates. This is cosmetic.
- Errors from `run()` overrides on the worker thread are printed by
  shiboken ("Error calling Python override of Job::run(): ..."). They do
  not go through `sys.unraisablehook`, unlike callback errors.
