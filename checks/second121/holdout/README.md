# Did the cancellation rule work on different tasks?

**67 of 320 held-out sessions contained a prior cancellation where the reference called for no writes.** Across those sessions, 72 existing reservations were marked cancelled. Five sessions cancelled two records each.

The [first study](../study/) showed how a new fare can match while an older booking disappears. We froze its cancellation rule, chose a disjoint set of tasks using their reference actions, and checked archived simulator writes. The [local protocol](plan.md) records the selection before scoring. The same models, agent framework and release are represented here. This is a task-level holdout from one synthetic benchmark.

## What counted

We took all 20 tasks with no reference writes from the four [Sierra Research τ² airline archives](https://github.com/sierra-research/tau2-bench/tree/37199f36924c8896f5e048360691f8476cd89ba1/data/tau2/results/final). Each has four trials per model. The first study's five tasks were excluded. We scored every selected session.

| Archived model | Sessions | Flagged | Other database differences |
|---|---:|---:|---:|
| Claude 3.7 Sonnet | 80 | 27 | 9 |
| GPT-4.1 | 80 | 13 | 7 |
| GPT-4.1 mini | 80 | 21 | 8 |
| o4-mini | 80 | 6 | 4 |
| **Total** | **320** | **67** | **28** |

A flag requires a reservation present without cancelled status at the start, a successful cancellation receipt and matching final state. The flag appeared in 10 of the 20 tasks. The frozen rule uses local aliases for existing reservations. No fare, approval, guessed booking or database grade enters the decision.

For example, Claude 3.7 Sonnet, task 41, trial 1, cancelled two pre-existing records on calls 9 and 10. The reference leaves both alone. The task description includes a flight that had already departed. A cancelled record cannot by itself establish lost future travel or financial harm.

All 67 flags coincided with differences under Sierra’s broader database comparison. Another 28 sessions differed without a flag. The comparison covers other state changes, so it cannot certify accuracy. These deliberately difficult scenarios do not estimate how frequently people experience cancellations.

## Reproduce

From this directory, Node.js 22+ runs offline.

```sh
node --test holdout.test.mjs
node score.mjs
```

[Reduced evidence](holdout.json) · [Results by task and model](results.json) · [Replay adapter](replay.py)

The [scorer](score.mjs) verifies the original scorer’s fingerprint, then runs its event reducer and prior-cancellation predicate verbatim. The amount comparison does not apply to a scenario without a purchase. The evidence includes all write counts and the booking and cancellation events used by the rule. Other writes were checked only during the simulator replay.

For a fresh replay, first follow the [source setup](../study/README.md#reproduce-from-the-source-archives) in the sibling study directory. Then run the following from here.

```sh
../study/.venv/bin/python replay.py ../study/tau2-source
```

The Python adapter uses the original study's pinned simulator and starts every session with writes from a fresh database. It reproduced 129 write replies across 104 sessions. The other 216 contained no writes. The replay compares all changed reservation records with archived receipts. No chat or model generation is repeated.

Source data and simulation © 2025 Sierra Research, [MIT license](../study/tau2-LICENSE.txt).
