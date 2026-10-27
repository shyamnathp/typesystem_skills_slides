# Open questions

Q1. Should the classes be `jobs.Job` (namespace hidden) or `jobs.jobs.Job`?
Recommendation, used: `jobs.Job`.

Q2. If the `runAll()` callback raises, what should happen?
Recommendation, used: re-raise the first exception from `runAll()` after
it returns and skip later callbacks. The jobs still all run because the
C++ loop cannot be stopped. Alternative: print and continue.

Q3. If a Python `run()` override raises or returns a non-int, should
`runAll()` raise? Today the error is printed on the worker thread and the
job counts as 0. Recommendation, used: keep this for now. Raising from
`runAll()` needs extra code in the generated override to carry the error
across threads; do it only if callers rely on it.

Q4. Do you want Python conveniences such as `len(runner)` (from `count()`)
or a `name` property? Recommendation, used: none until needed.

Q5. Should `Job(None)` be an error? Recommendation, used: yes, `TypeError`.
