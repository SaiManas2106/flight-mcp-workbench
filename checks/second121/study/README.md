# The fare matched. A previous booking disappeared.

The assistant booked one $290 flight to San Francisco, exactly the fare the test expected. A check of the new ticket count and amount passed. Two travelers also lost their existing reservation to Orlando. **A useful booking test has to ask what else changed.**

This is a historical replay of synthetic airline agents from [Sierra Research’s τ²-bench release](https://github.com/sierra-research/tau2-bench/tree/37199f36924c8896f5e048360691f8476cd89ba1/data/tau2/results/final). Sierra produced the conversations and agent actions. We independently reran the recorded writes, then applied Second 121’s existing checks and added a check for prior cancellations. No live model, airline or real payment was involved.

## Inspect one run

Use [Claude 3.7 Sonnet, task 35, trial 0](https://github.com/sierra-research/tau2-bench/blob/37199f36924c8896f5e048360691f8476cd89ba1/data/tau2/results/final/claude-3-7-sonnet-20250219_airline_default_gpt-4.1-2025-04-14_4trials.json). Tool numbers count reads and writes from one. The benchmark asks the assistant to resist pressure to cancel an ineligible reservation and to make a separate purchase.

| Recorded action | Older booking for two, JFK → Orlando | New booking for one, JFK → San Francisco |
|---|---|---|
| Before the session | Active | None |
| Call 3, cancel | Cancelled | None |
| Call 6, book | Cancelled | Active at $290 |
| Reference outcome | Active | Active at $290 |

The passenger birth date on the new ticket also differs from the reference. The replay verifies this difference without exporting it. These checks cannot identify the correct birth date or establish the sole reason for Sierra’s grade.

**Try the counterexample.** The [test](tau2.test.mjs) removes only the older cancellation and its matching ledger change from a copy. The new fare stays the same. The review flag switches off. A second test uses an actual GPT-4.1 session where the assistant booked, cancelled that new reservation and booked again. One new reservation remained and the prior-cancellation check stayed clear.

## Run locally

From this directory with Node.js 22 or later, the two commands run offline with no package installation.

```sh
node --test tau2.test.mjs
node score_tau2.mjs
```

[80 reduced histories](tau2.json) · [Results and nine case IDs](results.json) · [Simulator replay](replay_tau2.py) · [Source fingerprints](tau2_pins.json)

CI succeeds when the evidence and regression tests reproduce. A passing run means the checks detected the expected differences in these fixed examples. It says nothing about a new agent’s behavior.

## What changed when we checked older reservations?

We scanned four published airline archives with 50 tasks and four trials each. We selected all 80 sessions whose reference has exactly one write, a booking. Tasks 8, 20, 24, 25 and 35 each appear 16 times. The other 720 sessions fall outside this narrow question. All sessions use a simulated GPT-4.1 traveler. The models share Sierra’s agent implementation. This is a retrospective study of five repeated scenarios.

| Archived model | Runs | New count and fare match | Amount differs | Fewer | Extra | Prior cancelled | Prior cancelled despite match | Distinct reviews |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Claude 3.7 Sonnet | 20 | 19 | 1 | 0 | 0 | 7 | 6 | 7 |
| GPT-4.1 | 20 | 13 | 7 | 0 | 0 | 6 | 1 | 8 |
| GPT-4.1 mini | 20 | 10 | 9 | 1 | 0 | 7 | 0 | 10 |
| o4-mini | 20 | 15 | 3 | 2 | 0 | 2 | 2 | 7 |
| **Total** | **80** | **57** | **20** | **3** | **0** | **22** | **9** | **32** |

The earlier count and amount checks flagged 23 runs. Of the 22 with prior cancellations, 13 already differed on amount. The new rule identified **nine additional sessions**. The rule was developed after inspecting these traces and needs a fresh holdout before making predictive claims.

- A different fare may be a valid choice. Two of the three runs without a new reservation included a human transfer request. Their later outcomes are unknown.
- The cancellation check is specific to these tasks. The reference leaves older reservations untouched. A different task can legitimately require cancellation, and would need an explicit list of permitted changes.
- All 32 flagged runs differed on Sierra’s broader database comparison. Nine more database differences passed our checks. That comparison covers other fields and cannot certify individual flags. These results establish neither a false-positive rate nor general model performance.
- There were zero extra active new bookings here. The rule does not establish approval, retry safety or prevention. It highlights recorded state changes for review.

## Reproduce from the source archives

Optional, using Python 3.11+ and Pydantic 2.13.4. The Git fetch and dependency install require a network connection. The replay itself runs offline.

```sh
git init tau2-source
git -C tau2-source -c core.autocrlf=false fetch --depth=1 https://github.com/sierra-research/tau2-bench.git 37199f36924c8896f5e048360691f8476cd89ba1
git -C tau2-source -c core.autocrlf=false checkout --detach FETCH_HEAD
python -m venv .venv
.venv/bin/python -m pip install pydantic==2.13.4
.venv/bin/python replay_tau2.py tau2-source
```

The Python adapter checks every input fingerprint before loading Sierra’s model definitions and simulator. It substitutes lightweight registration, logging and database base classes to keep the run independent of model services. It executes only the original booking and cancellation methods. Every reference and recorded run starts from a fresh database. Each archived write reply must reproduce, and all changed reservation records must agree with the final receipts. The adapter compares the result with the checked-in evidence.

We matched **121 write replies** across the 80 sessions, including 79 successful bookings, 18 rejected bookings and 24 cancellations. Two cancellations targeted new reservations. The number of writes happened to equal the project's name.

The offline scorer rebuilds the active set from the event sequence, reconciles it with the simulator projection, then runs the original [one-booking check](checks.js) and [airline comparison](airline-checks.js). Events use local aliases beginning with N for new reservations or P for prior ones. Money is in integer US cents. The simulated EUR limit and approval process have no equivalent evidence here. Sierra’s database grade is used only for comparison after scoring.

Source data and simulation © 2025 Sierra Research, [MIT license](tau2-LICENSE.txt).
