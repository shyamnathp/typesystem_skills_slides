# Decisions

No tool checks an ownership rule. Each rule below rests on the source
evidence named, plus the behaviour test named.

| ID | Status | Decision | Evidence | Test |
|----|--------|----------|----------|------|
| D1 | UNCONFIRMED | Namespace `jobs` hidden (`visible="no"`): classes are `jobs.Job`, `jobs.Runner`, not `jobs.jobs.Job`. | User asked for module `jobs`; the namespace repeats the name. | import / `dir()` |
| D2 | Derived | `Job` and `Runner` are `object-type`. | Both delete their copy constructor; `Job` has virtual `run()`/`clone()`. | build |
| D3 | Derived | `Runner.add(job)`: Runner becomes the parent; `None` rejected; a job that already has a C++ owner raises `ValueError`. | `jobs.cpp`: `add()` stores in `m_jobs`, `~Runner()` deletes every entry (adding twice = double delete); `runAll()` calls `job->run()` with no null check. | `test_lifecycle_*`, `test_add_none_rejected` |
| D4 | Derived | `Job.clone()`: caller owns the result (`target`/`target`); C++ owns what a Python override returns (`native`/`c++`). Override result is checked: `None`/wrong type gives `TypeError`, a job Python does not own gives `ValueError`. | `jobs.cpp`: `clone()` returns `new Job(...)`; `addCopies()` stores the clone and `~Runner()` deletes it; `addCopies()` skips a null clone. | `test_clone_*`, `test_bad_clone_results_raise`, `test_add_copies_uses_clone_override` |
| D5 | UNCONFIRMED | `runAll(onDone)`: takes a callable or `None` (required argument, as in C++). The first exception from the callback is re-raised after `runAll()` returns; later callbacks are skipped; jobs still all run. | `jobs.cpp`: callback used only during the call, invoked on a worker thread. Error policy is not in the source (Q2). | `test_callback_*` |
| D6 | Derived | GIL released for `runAll()`; callback takes the GIL. | `jobs.cpp`: worker thread calls `run()` and the callback while the caller blocks in `join()`; holding the GIL would deadlock Python overrides. | `test_gil_released_while_running` |
| D7 | Derived | C++ exceptions from `runAll()` become `RuntimeError`. | `std::thread` construction can throw `std::system_error`; the GIL is released at that point. Not exercised by a test (cannot force thread creation failure). | none |
| D8 | UNCONFIRMED | `Job(None)` raises `TypeError`. | The std::string converter turned `None` into `""` (observed, 6.12.0a1); a C++ name cannot be null. | `test_name_rejects_none_and_wrong_types` |
| D9 | UNCONFIRMED | Python `run()` override that raises or returns a non-int on the worker thread: kept generated behaviour (traceback / `RuntimeWarning` printed, C++ gets 0). | Q3. | `test_run_override_error_is_printed_and_counts_zero` |
| D10 | UNCONFIRMED | No Python protocols (`__len__` from `count()`, etc.) and no properties added. | Not requested (Q4). | none |

Not exposed: the `jobs::DoneCallback` alias (replaced by a Python callable).
Known limitation (C++ API): `addCopies()` on a Python subclass that does not
override `clone()` stores base `Job` copies.
