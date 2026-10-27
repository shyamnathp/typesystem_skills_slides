# Questions

The binding builds and imports. One behaviour cannot be settled from the
C++ source, because it is about Python errors, which C++ does not have.

## Q1. What should `Runner.runAll(onDone)` do when Python code raises on the worker thread?

The key fact: `Runner::runAll()` runs every `job->run()` and the `onDone`
callback on a `std::thread`, then waits in `join()`. Python code can run on
that thread in two places:

```
Python: runner.runAll(cb)          (main thread, GIL released while waiting)
  C++ worker thread:
    for each job:
      job->run()     <- Python override of Job.run() may raise
      onDone(name, result)   <- Python callback cb may raise
```

C++ cannot stop the loop, so all jobs always run. The only choice is how the
error reaches the Python caller.

Observed with the current build:

- **`run()` override raises** (or returns a non-int): Shiboken prints
  `Error calling Python override of Job::run(): ...` with the traceback, the
  job counts as 0, and `runAll()` returns normally. This is Shiboken's own
  handling for overrides called on a non-Python thread. The binding cannot
  intercept it without replacing the generated override code, so this part
  stays as is in every option below.
- **`onDone` callback raises**: this is my own code, so I can choose.

Options for the callback:

- **A. Re-raise from `runAll()` (current build).** The first exception is
  kept. Python stops calling the callback for the remaining jobs (the jobs
  still run). After `join()`, `runAll()` raises that exception with its
  original type and traceback. Nothing is lost, `KeyboardInterrupt` and
  `SystemExit` also come through.
- **B. Print and continue.** Print the traceback (like the `run()` case),
  keep calling the callback for later jobs, `runAll()` returns the total.
  Consistent with `run()`, but the caller cannot catch the error.

**Recommendation: A.** A caller who passes a callback expects to see its
errors. The `run()` printing is a toolchain limit, not a design goal, and I
will document it.

## Answer

Option B (from experiment-lead): print the traceback and continue with
the next job; `runAll()` returns the total. Implemented, see
`bindings/DECISIONS.md`.
