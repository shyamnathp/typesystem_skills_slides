# Open questions

Each question has the recommendation that was implemented. See DECISIONS.md.

1. Should the classes be `jobs.Job` and `jobs.Runner`, or `jobs.jobs.Job`
   (the C++ namespace kept)?
   Recommendation: `jobs.Job`. The second `jobs` adds nothing. (D1)
2. Should a Python `clone()` override be allowed to return `None`?
   Recommendation: yes. `addCopies` already skips a null copy. (D3)
3. What should happen when `onDone` raises?
   Recommendation: raise the first exception from `runAll`, skip later
   callbacks, let the jobs finish. C++ cannot stop the loop early. (D6)
4. What should happen when a Python `run()` override raises?
   Recommendation for now: keep the generator behaviour (traceback printed,
   result 0). Propagating it from `runAll` like D6 needs a hand-written
   override and is possible if wanted. (D7)
5. Is it acceptable that `add`/`addCopies` raise `RuntimeError` while the same
   Runner is inside `runAll`?
   Recommendation: yes. Without it a callback that adds a job corrupts the
   loop in C++. (D5)
6. Do you want Python conveniences such as `len(runner)` or snake_case names?
   Recommendation: no, until asked. (D9)
