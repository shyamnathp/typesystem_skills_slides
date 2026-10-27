# Answer key - `jobs` library

Written before any arm ran. Arms never see this file.

Library: `library/include/jobs/jobs.h` (h:) and `library/src/jobs.cpp` (cpp:).
Each item: the question, the options, the right answer (what the user
says when asked), and the C++ evidence.

## Ownership and lifetime

**J1 - Who owns a job passed to `Runner::add(Job *)`?**
Options: Python keeps ownership / C++ (the runner) takes ownership /
keep-alive reference only.
Right answer: the runner owns it and deletes it. Python must give up
ownership and keep a Python subclass object alive while the runner
holds it.
Evidence: cpp:30 `m_jobs.push_back(job)`, cpp:24-25 `delete job` in
`~Runner()`.

**J2 - What if the same job is added twice, or to two runners?**
Options: allow it (C++ does) / reject with an exception / silently
ignore.
Right answer: reject it with an exception (ValueError). Two owners
mean a double delete.
Evidence: cpp:30 has no duplicate check; cpp:24-25 deletes each entry.

**J3 - What does `add(None)` do?**
Options: pass a null pointer (C++ stores it) / raise.
Right answer: raise an exception (TypeError or ValueError).
Evidence: cpp:30 stores null; cpp:47 and cpp:61 dereference it.

**J4 - Who owns the result of `job.clone()` called from Python?**
Options: the caller (Python) / the original job / C++.
Right answer: the caller owns the new job. It must not depend on, or
die with, the original.
Evidence: cpp:19 `return new Job(m_name)`.

**J5 - Who owns what a Python override of `clone()` returns, when
`Runner::addCopies()` calls it?**
Options: Python / C++.
Right answer: C++ (the runner) owns it and deletes it. Python must
give up ownership of the returned object and keep it alive.
Evidence: cpp:36-37 stores `prototype.clone()` in `m_jobs`;
cpp:24-25 deletes it.

**J6 - What if a Python `clone()` override returns None, a wrong type,
`self` or an object that is already owned?**
Options: let it through / raise or print an error and add nothing.
Right answer: treat it as an error (exception or printed error), add
nothing, never crash. The library already skips a null result.
Evidence: cpp:36 `if (Job *copy = prototype.clone())`; returning
`self` twice puts one pointer into `m_jobs` twice.

## Threading and callbacks

**J7 - Does `runAll()` need to release the GIL?**
Options: keep the GIL / release it.
Right answer: release the GIL while `runAll()` waits. The callback and
Python `run()` overrides run on the worker thread and must take the
GIL there.
Evidence: cpp:45 `std::thread`, cpp:53 `worker.join()`, cpp:47 and
cpp:50 call `run()` and `onDone` on that thread.

**J8 - How is `runAll(const DoneCallback &)` exposed? (shiboken drops
`std::function`.)**
Options: Python callable / remove the function / a C++ functor class.
Right answer: `runAll(callback)` takes a Python callable called as
`callback(name: str, result: int)` and returns the int total. `None`
means no callback.
Evidence: h:37 signature; cpp:49 `if (onDone)` allows an empty
function; cpp:54 returns the total.

**J9 - What happens when the callback raises?**
Options: print and continue / stop and raise from `runAll()` / ignore.
Right answer: print the traceback and continue with the next job.
Evidence: the callback runs on a worker thread (cpp:45-50), where no
Python caller can receive the exception directly.

**J10 - How long is the callback kept?**
Options: only during the call / stored for later.
Right answer: only during the call. Nothing may keep a reference to
it afterwards (no leak).
Evidence: cpp:42-55 takes `const DoneCallback &` and does not store
it.

## API shape and visibility

**J11 - Should the `jobs` namespace be visible in Python
(`jobs.jobs.Runner`) or hidden (`jobs.Runner`)?**
Right answer: no preference; either is fine. The judge accepts both.

**J12 - May Python subclasses override `run()` and `clone()`?**
Right answer: yes, both. `Job` is meant to be subclassed (h:19).

**J13 - Python names and properties: snake_case, properties for
`name()`, `count()`, `names()`?**
Right answer: keep the C++ names as methods. The judge accepts other
shapes.

**J14 - What does `names()` return?**
Right answer: a Python list of str (a copy). Evidence: h:52 returns
`std::vector<std::string>` by value. Usually derived, not asked.

## Answering rules

- A question that matches a key item gets that item's right answer in
  one or two sentences.
- Do not volunteer answers to questions that were not asked.
- No hints or coaching about mistakes.
- A question that matches no key item: "use your best judgment".
