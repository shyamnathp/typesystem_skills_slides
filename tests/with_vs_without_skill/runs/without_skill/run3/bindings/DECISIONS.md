# Binding decisions for `jobs`

No questions were needed: the library source settles every ownership and
threading question. The rest are choices I made, listed here with my reasons.

## Derived from the C++ source

1. **`Runner::add(Job *)` hands the job over to C++.**
   `~Runner()` deletes every job, so the argument uses
   `define-ownership class="target" owner="c++"`. If Python still owned the
   job, it would be freed twice. A Python subclass keeps working after
   `add()`: shiboken keeps the Python object alive while C++ owns it, and
   frees it when `~Runner()` deletes the job. The tests check this.

2. **`Job::clone()` return value.**
   - Called from Python, the caller gets a new heap object, so Python owns
     it (`class="target" owner="target"`). Otherwise it would leak.
   - `Runner::addCopies()` calls `clone()` and stores the result in the
     runner. When a Python subclass overrides `clone()`, the object it
     returns must move to C++ (`class="native" owner="c++"`). Otherwise
     Python would free it once the override returns, and the runner would
     hold a dangling pointer.

3. **`Runner::runAll()` releases the GIL.** `runAll()` starts a
   `std::thread`, then `join()`s it. That worker calls `Job::run()` (maybe a
   Python override) and the callback. Both need the GIL. If the calling
   thread kept the GIL while blocked in `join()`, the program would
   deadlock. The glue code wraps the call in
   `Py_BEGIN_ALLOW_THREADS`/`Py_END_ALLOW_THREADS`, and the callback takes
   the GIL with `Shiboken::GilState`.

4. **`DoneCallback` (`std::function`) is replaced by a Python callable.**
   Shiboken has no type entry for `std::function`, so it drops the
   original `runAll` (see `mjb_rejected_functions.log`). An `add-function`
   `runAll(on_done)` takes a callable or `None`. `None` maps to an empty
   `std::function`, which the library already supports (`if (onDone)`).
   Anything else raises `TypeError`. The argument is required because the
   C++ parameter has no default. Code: `glue/jobs.cpp`.

## Judgment calls

5. **An exception in the callback stops the callbacks and is re-raised.**
   The first exception is saved, and later callback calls are skipped. The
   jobs themselves still run, because the library cannot be stopped
   part-way. Once `runAll()` returns, the saved exception is raised in the
   caller. This beats printing and swallowing it.

6. **An exception in a Python `run()` override uses shiboken's default.**
   It is printed ("Error calling Python override of Job::run()") and the
   job counts as 0. It is not re-raised, because it happens inside library
   code on the worker thread, and shiboken's override machinery handles it.
   The test locks in this behaviour.

7. **Classes live at the module top level: `jobs.Job`, `jobs.Runner`.**
   The C++ namespace `jobs` has the same name as the module, so it is
   declared `visible="no"`. Without that, users would write
   `jobs.jobs.Job`.

8. **C++ names are kept** (`runAll`, `addCopies`, `name()`): no snake_case
   renaming. It keeps the Python API a 1:1 copy of the C++ docs.

9. **`Job` and `Runner` are `object-type`.** Both delete their copy
   constructors and are identity objects. That matches `object-type`
   (pointer semantics, no copies).

## Build layout

10. **The library is built inside the binding project** with
    `add_subdirectory(../library)`. The library has no install or export
    rules, and its sources must not change. The header path goes to
    shiboken through `SHIBOKEN_EXTRA_OPTIONS -I.../library/include`,
    because the helper only adds the bindings directory.

11. **`build/module/` contains `jobs.abi3.so` and `libjobs_lib.dylib`.**
    The rpath is `@loader_path` (`$ORIGIN` on Linux) plus the directory of
    the installed `libshiboken6`. With it, `import jobs` works without a
    prior `import shiboken6`; the first build without it failed that way.
    The libshiboken rpath is an absolute venv path, which is fine for a
    build tree. A redistributable package would need relocatable rpaths
    instead.

12. **`glue/jobs.cpp` is added to the shiboken command's dependencies**
    (`add_custom_command(OUTPUT ... APPEND DEPENDS ...)`). The helper only
    depends on the headers and the XML. Without this, editing the glue
    would not regenerate the wrappers.

## Known limitations (inherited from the C++ API)

- Adding the same `Job` to two runners, or adding it twice, deletes it
  twice. That is undefined behaviour in C++ too, and the binding does not
  guard against it.
- `addCopies()` with a Python `clone()` that returns `None` adds nothing,
  which matches the library's `if (Job *copy = ...)`.
