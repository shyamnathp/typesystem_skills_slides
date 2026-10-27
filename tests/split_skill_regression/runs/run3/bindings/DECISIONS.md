# Decisions for the jobs bindings

Source evidence is from `library/include/jobs/jobs.h` and `library/src/jobs.cpp`.
No generator, compiler or import check proves an ownership rule. Each rule below rests on
the cited source and on the behaviour tests in `test_jobs.py`.

| ID | Status | Behaviour | Evidence | Validation |
|----|--------|-----------|----------|------------|
| D1 | UNCONFIRMED | `namespace jobs` hidden (`visible="no"`): Python sees `jobs.Job`, `jobs.Runner`, not `jobs.jobs.Job`. | Module and namespace share the name. | `test_inventory` |
| D2 | From source | `Job` and `Runner` are `object-type`. | Both delete their copy constructor; `Job` has virtual `run()`/`clone()` and the header says "Subclass it". | Build; subclass tests |
| D3 | From source | `Runner.add(job)`: the Runner owns the job (`parent index="this"`). `None` raises TypeError. Adopting a job that Python no longer owns (same runner twice, or a second runner) raises ValueError. | `add()` pushes into `m_jobs`, with no duplicate check; `~Runner()` deletes every element; `runAll()`/`names()` dereference every element. | `test_lifecycle_*` (Python-created shell, plain, factory-created), `test_double_adoption_rejected_in_child` |
| D4 | UNCONFIRMED (None handling) | `Job.clone()` from Python: the caller owns the new Job (`define-ownership target/target`). A Python `clone()` override called by `addCopies`: an accepted result goes to C++. `None` means "no copy". A non-Job raises TypeError. `self`, or a job Python no longer owns, raises ValueError. | `clone()` returns `new Job(m_name)`; `addCopies()` skips a null result (`if (Job *copy = ...)`), pushes the rest into `m_jobs`, and `~Runner()` deletes them. | `CloneOverrideTest` |
| D5 | UNCONFIRMED (None, error policy) | `Runner.runAll(onDone)` takes a callable or `None`. The GIL is released for the call. The first exception raised by `onDone` is re-raised from `runAll`; later callbacks are skipped, but the remaining jobs still run. A C++ `std::exception` becomes RuntimeError. | `std::function` has no type entry, so the original is rejected. `runAll()` checks `if (onDone)`. It calls `onDone` and `run()` on a `std::thread` while the caller waits in `join()`, so holding the GIL would deadlock. The callback is not stored after the call. | `RunAllTest`, `MemoryTest` |
| D6 | UNCONFIRMED | An exception, a wrong type or an `int` overflow from a Python `run()` override is printed, and that job counts as 0 in the total. `runAll` does not raise. | `run()` is called on the worker thread, where no Python frame can receive the error; the generated override prints it. | `test_run_override_errors_are_printed_and_count_zero` |
| D7 | From source | `exception-handling="auto-on"` on the typesystem, for generated calls. | `std::string` and `std::vector` can throw `bad_alloc`. | Build |
| D8 | UNCONFIRMED | No Python protocols added (`count()` is not mapped to `__len__`). | Not requested. | `test_inventory` |

## Limitations

- `addCopies` is not atomic. When a `clone()` override raises or is rejected, copies already
  made stay in the runner, and the C++ loop continues. The error is raised when `addCopies`
  returns.
- While `runAll` runs with the GIL released, another Python thread that calls `add` or
  `addCopies` on the same runner races on `m_jobs`. The library has no lock.
- A subclass that does not override `clone()` gets base `Job::clone()` copies: plain `Job`s that
  use the C++ `run()`.
- Stubs: `shiboken6-genpyi` fails with `NameError: name 'PySide6' is not defined` (skill
  known-issues entry 7, reproduced on 6.12.0a1). No `.pyi` is shipped.
- `dir(jobs)` lists each class twice after first use. Stock `PySide6.QtCore` 6.12.0a1 does the
  same (`QMetaObject`), so it is a libshiboken lazy-loading defect, not this typesystem.
