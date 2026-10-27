# Tests behind the slides

Two tests of the `shiboken-binding-authoring` skill. Both bind the same small C++ library (`jobs`:
`Job` and `Runner`) and are scored by the same judge: 4 normal-use checks and 14 misuse checks, each
run in a fresh interpreter three times. A crash or a hang fails a check.

| Test | Question | Folder |
|---|---|---|
| 1. With vs without the skill | Does the skill change the binding? | `with_vs_without_skill/` |
| 2. Split skill and token load | Does the shortened, step-gated skill still work, and how many tokens does it load? | `split_skill_regression/` |

## Test 1: with vs without the skill (3 runs per arm)

| Arm | Judge score | Crashes | Key calls right (of 10) | Questions asked |
|---|---|---|---|---|
| with skill, run 1 / 2 / 3 | 18/18, 18/18, 18/18 | none | 10, 9, 10 | 1, 0, 1 |
| without skill, run 1 / 2 / 3 | 17/18, 17/18, 14/18 | `clone()` override returning `self` in all three; also double add, add to two runners and `add(None)` in run 3 | 8, 8, 6 | 0, 0, 0 |

- The no-skill runs already released the GIL and wrapped the callback correctly.
- The skill closed the remaining gaps. It also asked the user about a call the C++ could not settle.
- The skill's `hasOwnership` recipe was copied almost word for word. The score therefore measures
  "knows the recipe" as well as "writes a better binding".

## Test 2: split skill and token load (3 runs, skill only)

The skill's injection recipes were split into one file per recipe, and each reference was tied to
the workflow step that needs it. The same judge scored three new runs.

| Run | Judge score | Skill files opened | Note |
|---|---|---|---|
| 1 | 18/18 once the CMake prefix path was supplied | 10 of 15 | As delivered it did not configure. The prefix-path rule was only in the worked example, which the step-gate had deferred. Moved into `cmake.md`. |
| 2 | 18/18 | 10 of 15 | |
| 3 | 18/18 | 10 of 15 | |

| Skill load | Tokens (bytes / 4) |
|---|---|
| All 15 files | about 24.9k |
| Opened per run (SKILL.md, cmake, judgment calls, pitfalls, recipe index, 3 recipes, verification, known issues) | about 18k (about 25% less) |

Runs 1 and 3 also found that a recipe claimed its ownership check stops an override that returns
`self`. It does not when Python still holds the object. The recipe was corrected.

## Run it

```
PY=<python of a venv with shiboken6-generator> sh with_vs_without_skill/judge/score_run.sh \
    <run dir> <results dir> <scratch build dir>
```

A run dir holds `bindings/` and a `library/` copy. `judge/audit.py` needs `REPO=<pyside-setup
checkout>` and an agent transcript, which are not included.

## Limits

- One library, chosen to contain traps. Three runs per arm. Opus on all runs.
- The library, judge and answer key were written by the same agent that played the user.
- Test 2 used a reconstructed prompt. The original was not saved. Its judge covers behaviour, not the
  ownership key calls. File lists and token counts are self-reported or estimated.
- Test 2 ran on a working copy of the skill that is not yet in a commit.
