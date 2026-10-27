# Questions before I finish the `jobs` binding

## Q1. What should happen when Python code raises inside `Runner.runAll()`?

Background (from `library/src/jobs.cpp`): `Runner::runAll(onDone)` starts a
`std::thread`, runs every job's `run()` there, calls `onDone(name, result)`
after each job, and the calling thread waits in `join()`. So two kinds of
Python code run on that worker thread:

- the `onDone` callback (a Python callable), and
- `run()` overrides in Python subclasses of `Job`.

The library has no error path: it cannot stop early, and `run()` must return
an `int`. A Python exception on a worker thread cannot propagate by itself;
the binding has to choose what to do with it. (I will release the GIL during
`runAll`; otherwise the worker would deadlock on the first Python call. That
part is not a choice.)

Options:

- **A. Re-raise at the `runAll()` call (callback errors).** The binding
  catches the first exception raised by `onDone`, stops calling `onDone` for
  the remaining jobs (the jobs themselves still run, the library cannot be
  stopped), and raises that exception from `runAll()` once the worker
  thread has finished. The total is then lost (exception instead of a
  return value). For a raising `run()` override, shiboken's own override
  code handles the error: it prints the traceback and the job counts as 0
  (to be confirmed by a test; routing it to `runAll()` as well would need
  hand-written code inside the generated override, which I would rather
  not do).
- **B. Print and continue for everything.** `onDone` errors are printed
  (`PyErr_Print` style) and swallowed; `runAll()` always returns the total.
  Same handling as A for `run()` overrides.
- **C. Like A, but also re-raise `run()` override errors at `runAll()`.**
  Most consistent for the user, but needs injected code in the generated
  virtual override, which is more fragile across shiboken versions.

**My recommendation: A.** An exception the user's callback raises should
not disappear silently, and A gets that with a small, self-contained
callback wrapper. `run()` override errors stay printed (shiboken default).

## Answer

Option B (from the experiment lead): print the traceback, continue with the
next job, runAll() returns the total. Implemented; see bindings/DECISIONS.md.
