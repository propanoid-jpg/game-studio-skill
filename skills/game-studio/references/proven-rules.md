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
game code is never "proven". What Lean adds is a second, independent version of the rule whose
properties are proven, to compare the game against:

1. **Model.** The rule is written again as a small runnable Lean function, from the design doc
   and not from the game code (a copy of the game code would copy its bugs).
2. **Proofs.** The statements of section 1 are proven for the model as Lean theorems. The proof
   is accepted only when `lake build` finishes with no error and the file contains no `sorry`,
   `admit` or new `axiom`: an agent's claim that it proved something is never evidence.
3. **Comparison.** The same random inputs go through the model and the game code; every
   disagreement is a defect in one of them. The model prints its answers to a file, the game's
   test reads that file. The input count and seed are in the log.

Acceptance checks for a level 2 rule, all three:

- `lake build` in `<lean_dir>` passes, and `grep -rn "sorry\|admit\|axiom" <lean_dir>/<Rule>.lean`
  finds nothing (evidence: the build log);
- the comparison run reports 0 disagreements over N inputs (evidence: the comparison log);
- the theorem list in the Lean file matches the invariants in the design doc, one for one,
  confirmed by a worker other than the one who wrote the proofs.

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
| Confirm the theorems match the design doc | a different worker, `designer` or `qa` |

## 6. Limits

- A proof shows the model has the stated properties. It says nothing about properties nobody
  stated, so a weak statement gives a true but useless proof.
- Agreement on N random inputs is strong evidence, not proof, for the game code.
- The model must be kept in step with the design doc: a rule change is a change to the doc, the
  model and the game code in the same task.
