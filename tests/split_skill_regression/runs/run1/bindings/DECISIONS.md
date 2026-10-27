# Decisions for the `jobs` bindings

Ownership rules are not checked by the generator, the compiler or an import.
Each rule below rests on the source evidence named, and on the test in
`test_jobs.py` that exercises it.

| ID | Status | Behaviour | Evidence | Decision | Validation |
|----|--------|-----------|----------|----------|------------|
| D1 | UNCONFIRMED | Python path of the classes | Module and C++ namespace are both `jobs`; wrapping the namespace gives `jobs.jobs.Job` | `namespace-type visible="no"`: `jobs.Job`, `jobs.Runner` | `ApiTest.test_coverage` |
| D2 | From source | `Runner.add(job)` ownership | `jobs.cpp`: `add` stores in `m_jobs`, `~Runner` deletes each | `parent index="this"`; reject a Job Python does not own (`ValueError`), so no double delete; `no-null-pointer` because `runAll`/`names` dereference every entry | `OwnershipTest.*` (Python-created and factory-created, twice to one owner, to two owners, invalid after owner dies) |
| D3 | Partly UNCONFIRMED | `Job.clone()` ownership and override result | `clone` returns `new Job(m_name)`; `addCopies` stores the result, `~Runner` deletes it; `addCopies` tests the result for null | Python call side: `owner="target"`. Override side: `owner="c++"`. Override result checked: wrong type gives `TypeError`, `self` or a Job Python does not own gives `ValueError`, raised from `addCopies`. **UNCONFIRMED:** `None` is accepted as "no copy" because the C++ caller skips null | `CloneOverrideTest.*` |
| D4 | From source | `runAll(onDone)` threading | `runAll` runs jobs and `onDone` on a `std::thread` and joins it | GIL released around the C++ call; callback takes the GIL; `None` means no callback (`if (onDone)`); callback is held only for the call | `test_python_override_on_worker_thread_no_deadlock`, refcount tests, memory test |
| D5 | UNCONFIRMED | Adding jobs while `runAll` runs | `runAll` iterates `m_jobs` while calling Python; `push_back` can reallocate it | `add`/`addCopies` raise `RuntimeError` while that Runner is inside `runAll` | `test_add_from_callback_rejected`, `test_add_from_run_override_rejected`, `test_nested_run_all_then_add` |
| D6 | UNCONFIRMED | Exception raised by `onDone` | No error contract in C++ | First exception is kept, later `onDone` calls are skipped, all jobs still run, exception raised from `runAll` | `test_callback_exception_propagates_once` |
| D7 | UNCONFIRMED | Exception or bad result from a Python `run()` override | Overrides run on the worker thread; the generated override prints the error and returns 0; a non-int gives `RuntimeWarning` and 0 | Generator behaviour kept | `test_add_from_run_override_rejected`, `test_run_override_bad_return` |
| D8 | UNCONFIRMED | C++ exceptions | `std::thread` and `push_back` can throw | `exception-handling="auto-on"`; `runAll` catches in its own snippet; both give `RuntimeError` | Not exercised: no way to make the library throw on demand |
| D9 | UNCONFIRMED | Python API shape | Not requested | C++ names kept (`addCopies`, `runAll`); no `__len__` or properties added | `ApiTest.test_coverage` |

## Remaining limitations

- Stub generation fails with `NameError: name 'PySide6' is not defined`
  (skill known issue 7, reproduced with 6.12.0a1). No `.pyi` is delivered.
- The library has no API to take a Job back from a Runner, so the
  take/re-adopt part of the composed lifecycle cannot be tested.
- If `push_back` inside `add` throws, the generated code still sets the
  parent. The Job would then be kept alive but never deleted. Not reproduced.
