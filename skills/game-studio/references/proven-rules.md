# Proven rules: code with one exact right answer

Most game work is judged by eye or by feel. Some of it is not: a damage or XP formula, a loot
table, a save round-trip, a state machine, a generator rule such as "every area is reachable".
That code has one right answer for every input, so it is checked by machine over many inputs,
never by a reviewer's opinion and never by a handful of hand-picked cases.

Use this page when a task touches such code. It does not apply to looks, readability, feel or
balance targets: those have no theorem to state.

## 1. What qualifies

A rule qualifies when all three hold:

- it is a pure function of its inputs (and a seed): no rendering, timing or engine state;
- its right answer can be written as a statement that is true for every input ("damage is never
  negative", "saving then loading gives the same state", "the XP needed rises with every level",
  "drop chances of a table sum to 1", "every room can be reached from the entrance");
- the game can call it without starting a scene (a headless script or the test runner).

A rule that fails the third point is first moved out of the scene code by a `feature-dev` task;
that refactor is its own task with its own check.

## 2. Level 1: invariants over many seeds (always)

Every qualifying rule gets its statements written as an invariant test that runs the real game
code over a fixed seed list plus a bounded random batch (the batch seed is printed, so a failure
can be replayed).

- The acceptance check names the command, the count and the result:
  `run_tests.sh invariants_loot passes: 0 violations over seeds 1-50 plus 5,000 random inputs`.
- A violation is reported with the smallest failing input the worker can find, and it is fixed in
  the rule, never by narrowing the invariant. A wrong invariant is replaced on a `designer`
  ruling (`check replace ... --why`).
- The invariant is the specification. A `designer` states it in the design doc first; the worker
  who writes the rule does not invent it.

Level 1 needs no new tool and catches most defects of this kind. Stop here unless level 2 is set
up in the project.

## 3. Level 2: a Lean model as referee (where the project has Lean)

Lean checks proofs about code written in Lean. It cannot read the game's own language, so the
game code is never "proven". What Lean adds is a second version of the rule to compare the game
against. The task says which of two purposes it serves, because they end in different places:

| | Regression referee (the default) | Independent referee |
|---|---|---|
| For | catching a later change that alters behaviour nobody meant to alter | finding defects in the rule as it stands |
| Model written from | the design doc; where the doc is silent, the game code as it behaves today | the design doc only |
| The doc is silent or disagrees with the code | model today's behaviour, add the line to the **not modelled / from code** list at the top of the Lean file, carry on | stop that part; a `designer` states the rule first |
| Done when | the comparison runs in the project's regular gate and can fail | the proofs cover the doc's invariants |

Use the independent purpose only when the user asks for it for a named rule set. A regression
referee is not a doc audit and not a bug hunt: gaps it meets on the way are recorded once (below)
and do not hold the task.

1. **Model.** The rule is written again as a small runnable Lean function.
2. **Proofs.** Statements of section 1 are proven for the model as Lean theorems. A proof is
   accepted only when `lake build` finishes with no error and the file contains no `sorry`,
   `admit` or new `axiom`: an agent's claim that it proved something is never evidence. For a
   regression referee, prove the invariants the doc already states; a statement that resists
   proof goes on the not-modelled list, it does not hold the task.
3. **Comparison.** The same inputs go through the model and the game code; every disagreement is
   a defect in one of them. The model prints its answers to a file, the game's test reads that
   file. The input count and seed are in the log.
   - A state machine is compared as **operation sequences**: one input is a start state plus a
     list of operations, both sides print the whole state after every operation, and the first
     differing step is reported.
   - The gate run uses **fixed seeds** and a stated time limit, so it fails only when the code,
     the model or the data changed. Fresh-seed runs are a separate, occasional task; a
     disagreement they find is one finding, with the seed.

Acceptance checks for a regression referee, all four, each one the task's own worker can pass:

- `lake build` in `<lean_dir>` passes, and `grep -rn "sorry\|admit\|axiom" <lean_dir>/<Rule>.lean`
  finds nothing (evidence: the build log);
- the comparison run reports 0 disagreements over N inputs on the fixed seeds (evidence: the
  comparison log);
- it can fail: with one answer line changed by hand, the same command exits non-zero and names
  that input (evidence: the log of that run);
- the project's regular test gate runs the comparison (evidence: a gate log showing its line).

Gaps met on the way (the doc is silent, the doc and the code disagree, a part is left out) are
**one S3 finding per rule set** for a `designer`, listing them all, filed without `--check` so it
holds nothing. A disagreement between the model and the game that is a defect in the game is an
ordinary finding.

An independent referee adds one step after the task is done, never a check on the task itself: a
single review task (`add --from X --after X`, `designer` or `qa`) compares the theorem list with
the doc's invariants. Its verdict is passed or failed per invariant; it is not repeated.

Words to use: the **model** is proven; the **game code** agrees with the model on N inputs. Never
write that game code is proven, verified or formally correct.

## 4. Setting Lean up (once per project, a worker task)

- Install the Lean toolchain manager (`elan`) and create one Lake project in the folder named by
  `project.md` (`lean_dir`, for example `tools/lean_rules/`), with the Lean version pinned in
  `lean-toolchain`. Check the licence rules in `licences.md` first (Lean and its standard
  library are Apache 2.0).
- One Lean file per rule set, plus one runnable entry point that reads inputs and prints answers.
- No dependency on a large proof library unless a proof needs it: it adds a long first build.
- A project with no `lean_dir` in `project.md` uses level 1 only.

## 5. Who does what

| Step | Role |
|---|---|
| List the rules that qualify, with file and function | `surveyor` |
| State the invariants in the design doc | `designer` |
| Move a rule out of scene code so it can be called headless | `feature-dev` |
| Write the invariant test (level 1) | `feature-dev` or `qa` |
| Write the Lean model, proofs and comparison run (level 2) | `feature-dev`, strongest tier |
| Confirm the theorems match the design doc (independent referee only, one review) | a different worker, `designer` or `qa` |

## 6. Limits

- A proof shows the model has the stated properties. It says nothing about properties nobody
  stated, so a weak statement gives a true but useless proof.
- Agreement on N random inputs is strong evidence, not proof, for the game code.
- The model must be kept in step: a rule change is a change to the doc, the model and the game
  code in the same task. A gate disagreement after a meant change is fixed in the model, in that
  task; after an unmeant one, in the game code.
- A regression referee written partly from the code shares the code's present defects in those
  parts. That is its stated cost; the not-modelled / from-code list says where.
