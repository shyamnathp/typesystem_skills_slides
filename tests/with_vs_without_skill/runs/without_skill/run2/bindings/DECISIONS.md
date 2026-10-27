# Binding decisions for `jobs`

No questions went to the user. The C++ source settles every point below,
or the choice only affects binding safety, not library behaviour.

## Build

| Decision | Reason |
|---|---|
| `CMakeLists.txt` pulls in `../library` with `add_subdirectory` | The library has no install or export rules. Building it in the same project gives the `jobs_lib` target that `shiboken_generator_create_binding` needs, with no change to the library. |
| `-I../library/include` passed through `SHIBOKEN_EXTRA_OPTIONS` | The helper only adds the bindings directory to shiboken's include path. `bindings.h` includes `<jobs/jobs.h>`. |
| `FORCE_LIMITED_API` | The installed `libshiboken6.abi3.6.12.dylib` is a limited-API (abi3) build. The module is built the same way, so it is `jobs.abi3.so`. |
| Module and `libjobs_lib.dylib` go to `build/module/`, with rpath `@loader_path` (`$ORIGIN` on Linux) | The module finds the library next to itself. Only `PYTHONPATH=build/module` is needed. |
| Extra `add_custom_command(... APPEND DEPENDS glue/jobs.cpp)` | The helper only lists the headers and the XML as inputs. Without this, editing the glue file would not regenerate the wrappers. |

## Typesystem

| Decision | Reason |
|---|---|
| `namespace-type name="jobs" visible="no"` | The C++ namespace has the same name as the module. Visible, it would give `jobs.jobs.Job`. Hidden, the classes are `jobs.Job` and `jobs.Runner`. |
| `Job` and `Runner` are `object-type` | Both delete their copy constructor. `Job` is polymorphic and meant to be subclassed. |
| `Runner.add(job)`: ownership moves to C++ | `~Runner()` deletes every added job. If Python kept ownership, the job would be deleted twice. Moving ownership also keeps a Python subclass alive after the caller drops its reference, so its `run()` override still works. |
| `Runner.add(None)` raises `TypeError` | C++ would store `nullptr` and `runAll()` would dereference it (crash). |
| `Runner.add(job)` raises `ValueError` if the job is already owned by C++ | Adding the same job twice, or to two runners, makes two owners that both delete it (crash). Every `Job` that Python can see was created in Python, so "Python no longer owns it" means "a Runner already has it". This is stricter than the C++ API, which has the same bug but no guard. |
| `Job.clone()` called from Python: the caller owns the result | It returns a new object. |
| `Job.clone()` overridden in Python and called by C++ (`addCopies`): ownership of the returned object moves to C++ | `addCopies()` stores the clone and `~Runner()` deletes it. Tested: the Python clone stays alive and its `run()` is called. A `None` return is skipped by `addCopies()`, as in C++. |
| `runAll(const DoneCallback &)` replaced by an added `runAll(onDone)` that takes a Python callable or `None` | `DoneCallback` is a `std::function`. Shiboken has no type entry for it and rejects the function (`mjb_rejected_functions.log`). The glue (`glue/jobs.cpp`, snippet `runner-runall`) wraps the callable in a `DoneCallback`. `None` maps to an empty function, which C++ already handles (`if (onDone)`). |
| `runAll()` releases the GIL while it waits | It runs the jobs on a worker thread and joins it. The worker calls Python (the callback and any `run()` override). If the calling thread kept the GIL, the worker would wait for it forever. The callback wrapper takes the GIL itself (`Shiboken::GilState`); shiboken's generated overrides do the same. |
| An exception in the callback is re-raised from `runAll()`; later callbacks are skipped | The callback runs on the worker thread, so the exception cannot propagate there. The first one is kept and raised once `runAll()` returns. The jobs themselves still all run, because the C++ loop cannot be stopped from outside. |
| An exception in a Python `run()` override is printed, and that job counts as 0 | This is shiboken's standard behaviour for an override called outside a Python call (here: on the worker thread). Changing it would mean replacing the generated override. |
| `pyi-type="typing.Optional[typing.Callable[[str, int], None]]"` on `onDone` | Without it the signature shows `object`. The unqualified `Optional[Callable[...]]` spelling is not understood by shiboken's signature parser and causes runtime warnings. |
| Error message in `add()` glue says `Runner.add:` and not `add():` | Shiboken treats injected code containing `add(` as code that calls the C++ function itself, and drops its own call. Found during testing: `add()` silently did nothing. |
| `names()` needs no extra declaration | Shiboken's built-in `std::vector<std::string>` conversion turns it into `list[str]`. |
