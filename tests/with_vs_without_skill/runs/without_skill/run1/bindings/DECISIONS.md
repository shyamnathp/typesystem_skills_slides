# Binding decisions for `jobs`

No questions were needed: the C++ sources settle ownership and threading.
Each decision below gives the reason.

## Module layout

- **Namespace `jobs` is hidden (`visible="no"`).** The module is already
  named `jobs`, so the classes are `jobs.Job` and `jobs.Runner`, not
  `jobs.jobs.Job`.
- **`Job` and `Runner` are `object-type`.** Both delete their copy
  constructor and have identity semantics (`Job` is polymorphic).
- **No extra declarations for `std::string` or
  `std::vector<std::string>`.** shiboken converts both out of the box
  (`names()` returns a `list[str]`).

## Ownership

- **`Runner.add(job)`: the runner becomes the job's parent
  (`<parent index="this" action="add"/>`).** Reason: `Runner::~Runner()`
  deletes every stored job. The parent link stops Python from deleting
  the job too, and keeps a Python subclass alive (with its `run()`
  override) after the caller drops its reference. When the runner is
  deleted, the job wrapper is invalidated, and using it raises
  `RuntimeError` instead of crashing.
- **`Runner.add(None)` raises `TypeError`.** Reason: `runAll()` calls
  `job->run()` without a null check, so a null job crashes the process.
- **`Runner.add(job)` raises `ValueError` if C++ already owns the job**
  (it was added to this or another runner before). Reason: the library
  would delete it twice. The check uses `Shiboken::Object::hasOwnership`.
- **`Job.clone()` return value:** `define-ownership class="target"
  owner="target"` means a clone made from Python is owned by Python.
  `class="native" owner="c++"` means that when a Python subclass
  overrides `clone()` and `Runner::addCopies` calls it, C++ takes over
  the returned object (the runner deletes it) and its Python side stays
  alive. Reason: `clone()` returns `new Job(...)` and `addCopies` stores
  the result.
- **Not guarded: a Python `clone()` override that returns an object
  already owned elsewhere** (for example `self`, or a job already in a
  runner). That breaks the library's contract and would lead to a double
  delete. Guarding it would need code inside the generated virtual
  override, which is out of proportion for an obvious misuse.

## `Runner.runAll(onDone)` and threads

- **Replaced with an added function `runAll(onDone: object) -> int`.**
  shiboken rejects the original because it cannot convert
  `std::function` (`DoneCallback`). It is listed in
  `mjb_rejected_functions.log`, so no `remove` entry is needed.
- **`onDone` accepts a callable or `None`.** `None` maps to an empty
  `std::function`, which the library already checks (`if (onDone)`).
  Anything else raises `TypeError`. The argument stays required, as in
  C++, and so it is positional only (shiboken supports keywords only for
  arguments with defaults).
- **The GIL is released for the whole C++ call.** Reason: the library
  runs jobs and `onDone` on a `std::thread` and the calling thread waits
  in `join()`. If the caller kept the GIL, the worker would deadlock as
  soon as it needs Python (a Python `run()` override or `onDone`).
- **The callback takes the GIL itself (`Shiboken::GilState`).** Python
  `run()` overrides already do this in the generated code.
- **An exception in `onDone` is re-raised from `runAll()` on the calling
  thread.** The first error is stored (`Shiboken::Errors::Stash`), later
  callbacks are skipped, and the C++ loop finishes normally (the library
  has no way to stop early). Reason: re-raising is what a Python caller
  expects, and an exception left on the worker thread would be lost.
- **Not changed: an exception in a Python `run()` override on the worker
  thread is printed by shiboken and that job counts as `0`.** That is
  shiboken's default for virtual overrides called without a Python
  caller on the same thread. Changing it would need custom code in the
  generated override.
- **Not guarded: calling methods on the same `Runner` from another
  Python thread while `runAll()` runs.** The library itself is not
  thread-safe for that, and the binding cannot fix it.

## Build

- **The bindings CMake project builds the unmodified library with
  `add_subdirectory(../library)`** and links the module to `jobs_lib`.
  The library's include directories are passed to shiboken from the
  target's `INTERFACE_INCLUDE_DIRECTORIES`.
- **`Shiboken6Tools` is found through the selected Python** (it lives in
  `shiboken6_generator/lib/cmake`). Configure with
  `-DPython_EXECUTABLE=<venv python>`.
- **`--language-level=c++17`** matches the library's C++ standard.
- **Pitfall found while building:** the text `add(` inside the `add()`
  inject-code snippet (in an error message) made shiboken think the
  snippet makes the C++ call itself, so it silently dropped the call.
  The messages now say `Runner.add:` and the XML has a comment about it.
