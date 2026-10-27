# Slide material (paths relative to typesystem_skill_check_v2/)

Line ranges were spot-checked against the files by the orchestrator.

## Code pairs

1. Trap c, clone() override result (biggest difference).
   - Without: runs/without_skill/run2/bindings/bindings.xml lines 12-26. It has only the two define-ownership lines.
   - With: runs/with_skill/run3/bindings/bindings.xml lines 51-92. It adds a replace-type PyObject plus a conversion rule. The rule rejects None and wrong types, and rejects a returned object Python no longer owns (hasOwnership).
   - Judge: clone_override_returns_self. Without: CRASH(SIGSEGV) in all 3 runs. With: PASS in all 3.
2. Trap a, add().
   - Without: runs/without_skill/run3/bindings/typesystem_jobs.xml lines 23-28. It has only owner="c++".
   - With: runs/with_skill/run3/bindings/bindings.xml lines 94-115. It has no-null-pointer, a parent rule and the hasOwnership guard, with an evidence comment.
   - Judge: add_same_job_twice, add_job_to_two_runners, add_none. Without run 3: SIGSEGV. With: PASS.
   - Fair note: without runs 1 and 2 also had this guard.
3. Trap b, runAll() callback.
   - Without: runs/without_skill/run1/bindings/typesystem_jobs.xml lines 51-97. It captures a raw PyObject* and re-raises the first error (decided alone).
   - With: runs/with_skill/run3/bindings/bindings.xml lines 117-161. It uses PyObjectHolder and prints the error and continues (the user's answer).
   - Both release the GIL. Both pass all thread checks. The difference is asking versus deciding alone.

## Evidence comment example

runs/with_skill/run3/bindings/bindings.xml lines 95-100: "Evidence: Runner::add() pushes the pointer into m_jobs, ~Runner() deletes every element, and runAll() and names() dereference every element. So: the runner owns the job (parent), a null job would crash later (no-null-pointer), and a job held by another owner would be deleted twice (ownership guard)."

## Decisions file example

runs/with_skill/run2/bindings/DECISIONS.md: tables with the evidence for each rule, and 3 items marked UNCONFIRMED. Compare runs/without_skill/run1/bindings/DECISIONS.md, which is good prose and explicitly leaves the clone-returns-self case unguarded.

## Questions asked

- with 1: "What should Runner.runAll(onDone) do when Python code raises on the worker thread?" (A re-raise / B print and continue; recommended A)
- with 2: none (3 UNCONFIRMED decisions)
- with 3: "What should happen when Python code raises inside Runner.runAll()?" (A / B / C; recommended A)
- without 1-3: none
- Answer given to both: print and continue (key J9).

## Tests (judge/judge.py; each runs in a fresh process x3)

Checks are named `unittest` methods in `NormalUseTests` and
`MisuseTests`. Run them through `python judge/judge.py --path <module-dir>`
to retain crash isolation, timeouts, and the three-run grading rule.
Use `--group normal_use` or `--group misuse` to select a group, and
`--verbose` to show failure tracebacks.

normal_use:
- basic_api: construct, add, count, names, name, run all work.
- add_drop_name_run: jobs survive after Python drops its references.
- add_copies_plain_job: addCopies with a C++ prototype stores working copies.
- python_subclass_direct: a Python run() override works when called directly.

misuse / traps:
- add_same_job_twice: no double delete when one runner gets a job twice.
- add_job_to_two_runners: no double delete or dangling pointer across two runners.
- add_none: None is never stored as a null that C++ dereferences.
- adopted_job_lifetime: an adopted Python job stays alive while owned and is freed with the runner.
- run_all_no_callback: no deadlock on Python-created jobs, even with no callback.
- callback_on_worker_thread: the callback runs on the worker thread and gets the right values.
- override_on_worker_thread: a Python run() override is called from the worker thread.
- callback_refcount: no callable leak after 400 calls.
- callback_raises: an exception in the callback does not crash, and the runner stays usable.
- clone_override_new_object: an override's new object is kept alive by C++ and freed with the runner.
- clone_override_returns_self: returning self from an override does not cause a double delete.
- clone_override_returns_bad: an override returning None or a str does not crash.
- clone_result_outlives_original: job.clone() from Python does not die with the original.
- leak_loop: no RSS growth over 20000 create/add/destroy cycles.

## Final numbers

- With skill: 18/18, 18/18, 18/18. 0 crashes or hangs.
- Without skill: 17/18, 17/18, 14/18. 6 crashing checks in total, all SIGSEGV, 0 hangs.
- Questions: with 1/0/1, without 0/0/0.

## Honest points to keep on the slides

- A strong model without the skill already got most traps right (GIL release, native ownership, dropped std::function).
- The skill's clearest win is the override-returns-self guard, which all three skill runs copied from the skill's recipe.
- The judge was written by the same agent that played the user, and the example was chosen to contain traps.
- Evidence comments (approximate count): with 5/6/4, without 1/4/3.
