# Binding decisions for `jobs`

Toolchain: Python 3.14 venv, shiboken6 / shiboken6_generator / PySide6
6.12.0a1, CMake 4.3, Ninja. No `dumpcodemodel` is installed, so I
inventoried `library/include/jobs/jobs.h` and read `library/src/jobs.cpp`.

Library API: `jobs::Job` (ctor from `std::string`, `name()`, virtual
`run()`, virtual `clone()`), `jobs::DoneCallback`
(`std::function<void(const std::string &, int)>`), and `jobs::Runner`
(`add`, `addCopies`, `runAll`, `count`, `names`).

Only one decision came from the user (D7). I took all the others from the
source, and the evidence is listed with each. No tool checks an ownership
rule. Each one rests on the cited source and on the behaviour tests in
`test_jobs.py`.

| # | Decision | Reason / evidence |
|---|---|---|
| D1 | Python module `jobs`. The C++ namespace `jobs` is hidden (`visible="no"`), so Python has `jobs.Job` and `jobs.Runner`. | Otherwise the names would be `jobs.jobs.Job`. The namespace holds nothing else. |
| D2 | `Job` and `Runner` are `object-type`. | Both delete their copy constructor. `Job` also has virtual functions meant for Python subclasses ("Subclass it and override run()"). |
| D3 | `Runner.add(job)`: the Runner becomes the job's **parent** (`<parent index="this">`). | `Runner::add()` stores the pointer and `~Runner()` deletes it. That is a real owner-and-child relationship. I first tried `define-ownership owner="c++"`. For a job made in C++ by `clone()`, Shiboken invalidated the wrapper as soon as `add()` returned, because it cannot see the later C++ `delete`. With `parent`, the job's wrapper stays usable while the Runner lives and raises `RuntimeError` once the Runner is destroyed, both for jobs created in Python and for jobs created in C++. A Runner is only ever destroyed through its Python wrapper (no API returns one). |
| D4 | `Runner.add()` rejects a job that Python no longer owns (`ValueError`) and rejects `None` (`TypeError`, `no-null-pointer`). | Adding the same job twice, or to two Runners, would delete it twice. `runAll()` and `names()` dereference every stored pointer, so a null job would crash. |
| D5 | `Job.clone()` called from Python returns a new `Job` that Python owns (`define-ownership class="target" owner="target"`). | `Job::clone()` returns `new Job(m_name)`, and nothing keeps that pointer. Set explicitly so the return-value heuristic in the CMake macro does not parent it to `self`. |
| D6 | A Python override of `clone()` (called by `Runner::addCopies`) must return a **new** `Job` that Python owns. `None`, a non-`Job` result, the prototype itself, or a job that Python no longer owns all raise at `addCopies()` (`TypeError` / `ValueError`), and no copy is added. Ownership of an accepted result goes to C++. | `addCopies()` stores the clone and `~Runner()` deletes it. It skips a null result (`if (Job *copy = prototype.clone())`), so a rejected result is safe. The ownership release is written by hand in the success branch only: with `define-ownership class="native"`, the generated code also released *rejected* objects and leaked them. Spotting "returns the prototype" needs the Python prototype. `bindings/jobs_binding_support.h` holds it in a thread-local slot while `addCopies` runs, and nested calls are handled. |
| D7 | **User decision (Q1, option B):** an exception raised by the `runAll()` callback is printed (via `sys.unraisablehook`), and the callback is still called for the next jobs. `runAll()` returns the total. | Asked in `QUESTIONS.md`. I used `PyErr_WriteUnraisable` instead of `PyErr_Print` because `PyErr_Print` ends the process on `SystemExit`. Tests can see the output through `sys.unraisablehook`. |
| D8 | `runAll(onDone)` is replaced by an `add-function` that takes a callable or `None`, and it **releases the GIL** during the call. | `std::function` has no type entry, so the generator drops the original (`mjb_rejected_functions.log`). `runAll()` runs the jobs and the callback on a `std::thread` and blocks in `join()`. If the GIL were held, the worker would deadlock on the first Python override or callback. `None` maps to an empty `std::function`, which the source checks (`if (onDone)`). The callable is used only during the call (the thread is joined), so it is held in a `Shiboken::PyObjectHolder` local to the call. A `std::exception` from starting the thread becomes `RuntimeError`. |
| D9 | A Python `run()` override must return an `int` that fits a C `int`. Otherwise Shiboken prints a `TypeError` / `OverflowError` and the job counts as 0. | By default a wrong type only gave a warning and a made-up 0. The return check bypasses that and reports a real error. Because `run()` is only called on the worker thread, the error can only be printed (see L1). |
| D10 | `Job(None)` raises `TypeError`. | The built-in `std::string` conversion accepts `None` as an empty string. A job name is text. |
| D11 | `exception-handling="auto-on"` for the whole typesystem. | `add()` and `addCopies()` call `push_back`, which can throw `std::bad_alloc`. The generated `catch (const std::exception &)` turns that into a Python exception instead of terminating the process. Not tested: the allocation failure was not forced. |
| D12 | No Python properties or protocols (`__len__` and others) were added. | Not requested. The C++ getters (`name()`, `count()`, `names()`) are kept as methods. |

## Limitations

- **L1.** If a Python `run()` override raises, Shiboken prints the error
  ("Error calling Python override of Job::run()") on the worker thread,
  and the job counts as 0. `runAll()` cannot catch it: the error is
  handled inside generated override code before the binding regains
  control. This matches the user's choice for the callback (D7).
- **L2.** `addCopies()` with a Python subclass that does not override
  `clone()` adds plain `Job` copies, because `Job::clone()` creates a
  `Job`. That is the C++ behaviour.
- **L3.** No API takes a job back out of a Runner. A job wrapper is
  therefore invalid for good once its Runner is destroyed.
- **L4.** Stub generation (`shiboken6-genpyi`) fails in 6.12.0a1 with
  `NameError: name 'PySide6' is not defined`. The incomplete stub was
  deleted. The runtime signatures (`help(jobs)`, wrong-argument
  `TypeError` messages) print without warnings. The `pyi-type`
  annotations are in the XML for when stub generation works.
- **L5.** `dir(jobs)` lists `Job` and `Runner` twice. The module `__dict__`
  holds each once, so this comes from Shiboken's lazy-loading module
  `__dir__`, not from this binding.

## Verification done

- Generator run with the macro's exact options (dry run, plus one real run
  into `scratch/`). The only library entry in the reject logs is the
  intended `Runner::runAll(const DoneCallback&)` (D8). The wrapper files
  generated (`jobs_module_wrapper.cpp`, `jobs_job_wrapper.cpp`,
  `jobs_runner_wrapper.cpp`) match `GENERATED_SOURCES`.
- I checked the generated code by hand: the `add` call remains after the
  ownership guard, the `ClonePrototypeScope` covers the `addCopies` call,
  and the GIL release covers `runAll`.
- The build has no warnings. `test_jobs.py`: 28 tests pass in two fresh
  interpreters and in 20 repeated runs (0 failures).
