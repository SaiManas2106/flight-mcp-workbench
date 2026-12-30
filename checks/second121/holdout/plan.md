# Task holdout protocol

Frozen before scoring on 26 December 2026 UTC. This is a local design record. No public preregistration.

- Same four pinned Sierra τ² airline files. Select **all** tasks with no reference writes, no initial state. IDs 0, 1, 3, 4, 5, 6, 10, 13, 26, 28, 31, 34, 36, 41, 43, 45, 46, 47, 48, 49. Four models × four trials each × 20 IDs = 320 sessions. No overlap with 8, 20, 24, 25, 35 in the first study. The initial reference-only inspection covered purposes and tool types. We previously checked the archives' overall coverage and termination metadata.
- Any successful cancellation of a reservation active at session start triggers review. Use the same event reduction and predicate frozen in score_tau2.mjs, SHA-256 65e9dd88fa50ad144f799abc66da57013f46e5bc68a4eb198d98b30786deea43. No score for amounts, new bookings or unrelated side effects. Keep every selected row, report irreproducible sessions separately.
- Re-run all recorded writes for the selected sessions using Sierra's pinned simulator. Compare replies with the archive and verify changed cancellation status against database snapshots. Evaluate only when all writes reproduce. Report flags by task and model, compare with Sierra's broader database grade after checking. The grade cannot validate accuracy by itself. A no-write reference specifies no cancellations in these tasks.
