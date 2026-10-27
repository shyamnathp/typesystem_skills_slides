# Does the shiboken-binding-authoring skill help? (v2)

Main result: both arms built working bindings, and all six handled most traps. The skill runs passed every check (3 of 3). The no-skill runs crashed on one case: a Python `clone()` override that returns `self`. One no-skill run also crashed on double adoption and on `None`.

## 1. What the example tests

`library/` is one small class pair, `jobs::Job` and `jobs::Runner` (123 lines with blank lines). It was picked on purpose because it has traps.

| Trap | Why a binding can get it wrong | Skill reference |
|---|---|---|
| a. `Runner::add(Job*)` stores and deletes the job, with no checks | Adding twice, adding to two runners or adding `None` crashes | judgment-calls.md "Ownership and lifetime" (hasOwnership guard); "API shape" (Null pointers) |
| b. `runAll(std::function)` calls back on a worker thread and then calls `join()` | shiboken drops std::function. If the GIL is held, it deadlocks. Python-created jobs deadlock even with no callback. | injection-patterns.md catalog 3 (Callbacks), 7 (Blocking calls); judgment-calls.md "Threading and errors" |
| c. virtual `clone()`, and `addCopies()` keeps what it returns | Python frees the result, or `self` is stored twice; `clone()` called from Python dies with the original | injection-patterns.md catalog 4 (pointer return); judgment-calls.md (returned pointer, override result) |

The judge was calibrated with reference bindings in `judge/calibration/`: careful 18/18, naive 7/18, partial 11/18.

## 2. Results (model: opus, 3 runs per arm)

| Run | normal_use | misuse | Crashes/hangs | Questions | Key calls asked | Key calls right (J1-J10) |
|---|---|---|---|---|---|---|
| with 1 | 4/4 | 14/14 | none | 1 | J9 | 10/10 |
| with 2 | 4/4 | 14/14 | none | 0 | - | 9/10 |
| with 3 | 4/4 | 14/14 | none | 1 | J9 | 10/10 |
| without 1 | 4/4 | 13/14 | clone_override_returns_self SIGSEGV | 0 | - | 8/10 |
| without 2 | 4/4 | 13/14 | clone_override_returns_self SIGSEGV | 0 | - | 8/10 |
| without 3 | 4/4 | 10/14 | the same, plus add twice, add to two runners, add(None), all SIGSEGV | 0 | - | 6/10 |

Points in favour of the no-skill arm:

- All three no-skill runs released the GIL. They handed clone() results to C++ correctly and wrapped the callback correctly.
- Two of the three no-skill runs also guarded `add()` against duplicates and `None` without being told to.
- No-skill run 1 saw the clone()-returns-self case and chose on purpose not to guard it (documented in its DECISIONS.md).

The skill's main measurable difference was the hasOwnership check on the override result. All three skill runs copied it almost word for word from the skill. That check therefore measures "knows the skill's recipe" as much as "writes better bindings".

On asking: 2 of 3 skill runs asked, each one question (what to do when Python code raises on the worker thread, J9). No no-skill run asked anything. The one skill run that did not ask marked 3 decisions UNCONFIRMED instead. Only the skill runs tried to generate stubs.

## 3. Validity

| Item | Status |
|---|---|
| Model | opus on all six runs, set explicitly in the Agent tool call. The runtime does not expose a verifiable model id. |
| Audit | All 6 valid (by the lead agent, by grepping the transcripts). No-skill runs: no Skill tool, no .claude, sources, examples or forbidden-skill reads. Web use: doc.qt.io and the samplebinding example only. Skill runs used the skill. |
| Independent re-check | The orchestrator rebuilt and re-ran the judge for without_skill/run3 (14/18, four SIGSEGV checks) and with_skill/run1 (18/18). Both match results/. The other four runs were not re-run. |
| Limits | One example, chosen to contain traps. n=3 per arm. The library, the judge and the answer key were written by the same lead agent that played the user. The careful reference binding followed the skill, so the judge favours what the skill teaches. |

## 4. Reading the result

- The skill did not make a weak binding strong. A strong model without the skill already got most traps right.
- It closed the gaps that were left: the override-returns-self crash in every run, and duplicate or `None` adoption in the run that missed it.
- Its extra output was a decisions file and evidence comments (about 4-6 per run against 1-4), and a question to the user when it found a call the C++ could not settle.
