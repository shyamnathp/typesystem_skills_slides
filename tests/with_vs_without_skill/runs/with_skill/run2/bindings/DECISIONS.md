# Decisions for the jobs binding

The key fact: `Runner::runAll()` runs every job, and the callback, on a
worker thread and then waits for it. Most decisions below follow from that,
or from the fact that `Runner` deletes every job it stores.

Evidence is from `library/src/jobs.cpp` unless noted. Decisions marked
**UNCONFIRMED** were made without asking the user. No tool checks an
ownership rule; the tests in `test_jobs.py` are the only evidence that each
rule behaves as intended.

## Toolchain found

- Python 3.14 at a venv Python.
- shiboken6, shiboken6_generator and PySide6 all 6.12.0a1 (matching).
- `Shiboken6Tools` CMake package in `site-packages/shiboken6_generator/lib/cmake`.
- `dumpcodemodel` is not installed. The inventory was taken from
  `library/include/jobs/jobs.h` by hand (2 classes, 1 `std::function` alias,
  no enums, no free functions).
- `Shiboken6::libshiboken` adds `Py_LIMITED_API=0x030a0000` (seen in
  `build/build.ninja`), so injected code uses only stable-ABI calls.

## Types and names

| Decision | Choice | Reason |
|---|---|---|
| `Job` | `object-type` | Copy constructor deleted; virtual `run()`/`clone()` meant to be overridden. |
| `Runner` | `object-type` | Copy constructor deleted. |
| Namespace `jobs` | `visible="no"` (**UNCONFIRMED**) | Module and namespace share the name. Hidden, Python sees `jobs.Job` instead of `jobs.jobs.Job`. |
| Library build | `add_subdirectory(../library)` | Library sources stay unchanged; its target `jobs_lib` is the `LIBRARY_TARGET`. |
| Output layout | extension and `libjobs_lib.dylib` both in `build/` | The build directory is the module directory; the module finds the library through the build RPATH. |

## Ownership and lifetime

| API | Rule | Evidence |
|---|---|---|
| `Runner.add(job)` | `<parent index="this">`: the Runner owns the job. Its wrapper is invalidated when the Runner is destroyed. | `add()` pushes the pointer into `m_jobs`; `~Runner()` deletes every entry. `parent` was chosen over `define-ownership owner="c++"` because it also invalidates wrappers of native (non-subclass) jobs, e.g. a `job.clone()` result. Tested for both. |
| `Runner.add(None)` | Rejected (`no-null-pointer`, TypeError) | `runAll()` and `names()` dereference every entry; a null entry would crash. |
| `Runner.add(job)` twice, or to two Runners | Rejected with ValueError | Each Runner deletes what it stores, so two stores mean a double delete. Guard: `Shiboken::Object::hasOwnership` before the call. Generated call checked in `jobs_runner_wrapper.cpp`. |
| `Job.clone()` called from Python | Python owns the result (`define-ownership class="target" owner="target"`) | `clone()` returns `new Job(m_name)`. |
| Python override of `clone()` | C++ owns the result (`define-ownership class="native" owner="c++"`) | `addCopies()` stores each result in `m_jobs`; `~Runner()` deletes it. The Python object is kept alive by shiboken, so a subclass copy keeps its Python `run()`. |
| Bad `clone()` override result | `None` or a non-Job: TypeError. A Job Python does not own (e.g. one a Runner already holds): ValueError. Raised from `addCopies()`. | `addCopies()` skips a null result, so the null that goes with the error is safe. Returning `self` works once (the prototype moves into the Runner); the second copy is refused, because storing it twice would double-delete. |

## Threads and errors

| Decision | Choice | Reason |
|---|---|---|
| GIL in `runAll()` | Released around the C++ call | The worker thread needs the GIL to call Python `run()` overrides and the callback, while the caller waits in `join()`. Keeping the GIL would deadlock. Tested with a sleeping job while another Python thread keeps counting. |
| `runAll(onDone)` | Replaced by an `add-function` taking a callable or `None` | `std::function` has no type entry (the generator rejected the original). `None` maps to an empty function, which `runAll()` accepts (`if (onDone)`). The callable is held with `Shiboken::PyObjectHolder` only for the duration of the call. |
| Errors in `onDone` or a `run()` override (**UNCONFIRMED**) | The first error is raised from `runAll()` when it returns. After it, `onDone` is no longer called. Later errors are printed as unraisable. | `runAll()` is synchronous from Python's view, so the caller should see the exception. The C++ loop cannot be stopped, so the remaining jobs still run. Without this, shiboken can only print an error on the worker thread and the job silently counts as 0. |
| How `run()` errors reach `runAll()` | The `run()` override body is replaced by a native `inject-code` that calls `%PYTHON_METHOD_OVERRIDE` and returns. Errors are kept per thread in `jobs_binding_support.h`; the C++ callback that `runAll()` always installs collects them after every job. | A Python override of `run()` is only called from `runAll()`, and the callback runs on the same thread right after each `run()`, so the error is matched to the right `runAll()` call even with several runners in several threads. `%PYTHON_METHOD_OVERRIDE` and the early `return` were verified in the generated `jobs_job_wrapper.cpp`. |
| `run()` override result | Must be an `int` that fits in a C `int` (TypeError / OverflowError otherwise). `bool` is accepted, as it is an `int` in Python. | The default only warns and passes 0 to C++. |
| Changing a Runner while its jobs run | `add()` and `addCopies()` raise RuntimeError | A `run()` override that calls `runner.add(...)` would grow `m_jobs` while the worker thread iterates it (undefined behaviour). With the GIL released, another Python thread could do the same. The guard is a GIL-protected per-Runner counter, so nested `runAll()` calls work. |
| C++ exceptions | `exception-handling="auto-on"` on `add()` and `addCopies()` | `push_back` can throw `std::bad_alloc`, e.g. for a huge `addCopies` count. An exception escaping into Python would end the process. |

## Accepted behaviour, not changed

- `Job(None)` gives a job with an empty name. shiboken converts `None` to an
  empty `std::string`; the library accepts any name. Tested.
- `addCopies(job, n)` with `n <= 0` adds nothing (the library's loop). Tested.
- Arguments are positional only (`runAll(onDone=...)` is refused). This is
  how shiboken generates single-argument methods.

## Known limitations

- `shiboken6-genpyi build/jobs.abi3.so` fails in 6.12.0a1 with
  `NameError: name 'PySide6' is not defined` (pyi_generator.py, find_imports).
  No stub file is shipped. The runtime signatures are correct, e.g.
  `get_signature(jobs.Runner.runAll)` is
  `(self, onDone: collections.abc.Callable[[str, int], None] | None, /) -> int`.
  `help(jobs.Runner.runAll)` still shows a generic `(self, object, /)`.
- `dir(jobs)` lists `Job` and `Runner` twice (the module has a custom
  `__dir__`). `vars(jobs)` has each once. Cosmetic.
- A Python `clone()` override that returns a native job (for example
  `return jobs.Job("x").clone()`) and also keeps a Python reference to it:
  that wrapper is not invalidated when the Runner deletes the job, because a
  native job has no destructor hook and is not a child of the Runner.
  Using that kept reference after the Runner is gone is a use-after-free.
  Ordinary overrides that return a new object and keep no reference are safe.
- The library itself is not thread-safe. The binding refuses changes during
  `runAll()`, but reading (`count()`, `names()`) from another thread during
  `runAll()` is left to the library.
