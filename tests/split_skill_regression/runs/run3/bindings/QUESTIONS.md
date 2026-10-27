# Open questions

Each question has the recommendation that the bindings currently implement. See DECISIONS.md.

1. **Python names (D1).** Should the classes be `jobs.Job` / `jobs.Runner`, or
   `jobs.jobs.Job`, mirroring the C++ namespace?
   Recommendation: `jobs.Job`. The extra level repeats the module name.

2. **`clone()` override returning `None` (D4).** Should `None` mean "make no copy", or should
   it raise?
   Recommendation: no copy. `addCopies()` already skips a null clone.

3. **`runAll(None)` (D5).** Should `None` be accepted as "no callback"?
   Recommendation: yes. `runAll()` checks `if (onDone)`.

4. **Exceptions in `onDone` (D5).** Re-raise the first one from `runAll` (skipping later
   callbacks), or print and continue?
   Recommendation: re-raise. The callback is synchronous from the caller's view.

5. **Exceptions in a `run()` override (D6).** They are printed and the job counts as 0. Should
   they also be re-raised from `runAll`?
   Recommendation: keep printing for now. Re-raising needs a hand-written `run()` override that
   hands the error back across the worker thread. Worth doing if users subclass `Job` often.

6. **Concurrent use during `runAll`.** Should the binding stop other Python threads from
   changing a runner while `runAll` runs?
   Recommendation: document it only. The C++ library is not thread-safe either.

7. **Protocols (D8).** Add `__len__` from `count()`?
   Recommendation: not unless asked.
