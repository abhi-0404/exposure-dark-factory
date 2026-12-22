# Exposure factory: five Claude Code seats in one Band room

Team: LightsOut (Abhishek Kumar, team of one). Track: exposure.

A five-seat Claude Code software factory in one Band Desktop room. A human sends one dispatch. A coordinator plans, three developers build, and an independent reviewer tests each stage from the spec before the coordinator accepts it. This run reached **stage 2 of 4**. Stages 3 and 4 were not started.

Repository: https://github.com/abhi-0404/exposure-dark-factory
Factory notes (seats, flags, dispatch, incident, costs, lessons): [FACTORY.md](FACTORY.md)
Room log: [room.json](room.json)

Isolated all-stage run on a fresh clone: see checks/ note in the submission.

## Results

Every value comes from `room.json`, `usage.json` and the Git history. A host-mode run is not an isolated run, and each line says which mode it used.

| Measure | Result |
|---|---|
| Stage 1 | Accepted at `f9a94f7`. Reviewer: shipped checks 8/8, 411 reviewer tests passed |
| Stage 2 | Accepted at `1cac2f0`. Reviewer: shipped stage 2 12/12 plus stage 1 8/8, 664 reviewer tests passed, 13/13 dashboard browser tests |
| Stages 3 and 4 | Not started before the 21:00 IST stop |
| How the checks ran | Run by the reviewer seat in host mode, from a clean `git archive` and a `docker build` |
| Dispatch to final report | 18:21 IST (dispatch) to 20:58 IST (coordinator final report) |
| Delivery time | 2h 36m 29s, first to last seat text message |
| Room messages | 1035 |
| Human messages | 2: the dispatch and one infrastructure notice after a sign-in failure (FACTORY.md, section 7b). No design input, approval, verdict or hint |
| Commits | 22, all mapped to a seat. Reviewer 9, Logic Developer 5, Service Developer 4, Interface Developer 3, Coordinator 1 |
| Defect caught and fixed | Crane version order (`0` must be newer than `0~1`), found by the reviewer, fixed in `4d5fab9` |
| Plan quality, stage 2 | Reviewer measured loss 59.8% lower than the stage-2 starting policy on one simulated quarter (local estimate, not the judged score) |
| Tokens | 5 seat sessions. Opus 5.5 (2 seats): 239,092 output, 43.8M cache read. Sonnet 5.5 (3 seats): 156,089 output, 23.2M cache read. Source: `usage.json` |
| Spend | No metered API spend. The seats ran on 5 Claude subscription accounts |
| Usage-limit stalls | None. Two seats lost their sign-in once (FACTORY.md, section 7b) |
| Exposure score | Set by the judges on held quarters. Not measured here |

## Evidence

These tables were derived from `room.json` and the Git history of this repository. Every row can be checked against `room.json` by message id.

### Autonomy ledger

Every message from a human. Total: **2**. Times are UTC (IST is UTC+5:30).

| Time | Type | Message id | First 160 chars | Note |
|---|---|---|---|---|
| 2026-12-22 12:51:00Z | text | ad6c2594-a8e4-4253-ba5f-f29c15d6f459 | @Coordinator R2 You are the lead seat for our factory. Coordinate the other seats, @kumarabhishek82929/service-developer-r2, @kumarabhishek82929/logic-developer | dispatch (first human message, to the coordinator, before any seat text message) |
| 2026-12-22 13:55:54Z | text | 76579a6f-edbe-4caa-9e3c-9d1ca4fc13e7 | @Coordinator R2 Infrastructure notice, not a change to the task: your turn failed at 19:04 IST with "OAuth session expired", and your seat was restarted at 19:1 | infrastructure notice, no task change |

The incident behind the second message is in FACTORY.md, section 7b.

### Commit to seat

Seat is the seat whose `git commit` tool call produced the commit. All 22 commits map to a seat. All commits carry the repository owner's Git identity, because every seat used the machine's identity. `room.json` is the attribution record, and the history is unmodified.

| Commit | Time | Seat | Subject | Evidence message id |
|---|---|---|---|---|
| fdef9f5 | 2026-12-22 12:54:54Z | Service Developer R2 | stage-1: thin service: Dockerfile, RUN.md, HTTP server, fsynced journal, /health | 47251839-5ad6-46a6-969c-13b5b97c8dd5 |
| 898c987 | 2026-12-22 12:55:24Z | Reviewer R2 | stage-1 tests: reviewer contract checks (auth, validation, order, releases, advisories, scans, tokens) | 5bdacb86-adee-4637-ad6c-a865ea2d4b27 |
| 793f718 | 2026-12-22 12:57:33Z | Logic Developer R2 | stage-1 engine: domain state, rules, planner, unit tests | 32fb2899-70ef-477d-b082-dbb6c6d33356 |
| 6055944 | 2026-12-22 12:57:37Z | Interface Developer R2 | stage-1: api layer (routing, auth, check order, validation, idempotency, journal replay, export/import) | 7a3662ab-95ae-48a7-b6a4-ca72ffc1f90a |
| 0913de2 | 2026-12-22 13:04:15Z | Service Developer R2 | stage-1: group-commit fsync before any response (50-way write burst 0.73s -> 0.13s) | 6c56109e-93da-4e0a-af99-ea9f193c4abe |
| 6238970 | 2026-12-22 13:06:02Z | Reviewer R2 | stage-1 tests: reviewer exposure, summary and plan checks | f9f715db-8974-47db-9b7b-5ef3217ed0a2 |
| 4f95854 | 2026-12-22 13:06:03Z | Reviewer R2 | stage-1 tests: reviewer retry, transfer, concurrency, restart and quarter-loss checks | f9f715db-8974-47db-9b7b-5ef3217ed0a2 |
| 1700aed | 2026-12-22 13:16:57Z | Reviewer R2 | stage-1 tests: fix two reviewer test mistakes (empty bearer header, cross-caller key) | 75f035bb-1687-4ae5-8c6d-d9e7fd4acc29 |
| 15b1dfa | 2026-12-22 13:19:54Z | Logic Developer R2 | stage-1 planner: value exposures over a 7-day horizon, weight by window gap | e39f6daa-c59f-4ea2-9bfb-4d3a34353cea |
| f9a94f7 | 2026-12-22 13:20:45Z | Logic Developer R2 | stage-1 planner: hash-seed independent value sums so journal replay rebuilds the same plans | 644d2af6-c9d0-4cc4-bb0c-ec0c24359ea9 |
| c5e625d | 2026-12-22 13:56:44Z | Coordinator R2 | stage-2: copy of accepted stage-1 (f9a94f7) as the starting point | 3b403abf-b8e9-46fb-b07c-344d762a25f6 |
| 32e43ca | 2026-12-22 14:02:33Z | Reviewer R2 | stage-2 tests: carry reviewer stage-1 tests over to stage-2 shapes (ecosystem, yanks, freezes) | 463e6ace-b74a-4e34-86f4-eb85db37b62a |
| d90a1fe | 2026-12-22 14:02:34Z | Reviewer R2 | stage-2 tests: reviewer ecosystem, version order, slot, yank and freeze checks | 463e6ace-b74a-4e34-86f4-eb85db37b62a |
| 83e25e4 | 2026-12-22 14:02:45Z | Interface Developer R2 | stage-2 api: ecosystems, yanks, freezes, /dashboard page, stage-1 import, raw-body idempotency fingerprint | c9195dca-967a-40d3-a0db-9028236e8a9c |
| c675ac7 | 2026-12-22 14:03:46Z | Service Developer R2 | stage-2: legacy_import (stage-1 export conversion), RUN.md for stage 2 | b7edc74e-edb0-4f73-bba4-d0ce941fa776 |
| 03c2bf6 | 2026-12-22 14:04:20Z | Service Developer R2 | stage-2 server: send a str payload as text/html (dashboard) | e876201e-0839-43e2-950c-d9d329c7b35d |
| 088de7e | 2026-12-22 14:04:43Z | Logic Developer R2 | stage-2 engine: ecosystems and version orders, yanks, freezes, shared-slot planner | 1e736065-b882-4b04-ba68-a8daa1ffb582 |
| e6a4c54 | 2026-12-22 14:05:39Z | Reviewer R2 | stage-2 tests: reviewer dashboard (Playwright), stage-1 import and stage-2 quarter-loss checks | 8d935a44-eb63-44c9-a3df-4f8ee2120ea0 |
| 3ee5ed9 | 2026-12-22 14:07:36Z | Reviewer R2 | stage-2 tests: crane '~' cases where a part is just 0 | f5dc0e48-d875-4b2e-b9de-b02feda5f31a |
| 4660a9a | 2026-12-22 14:08:41Z | Interface Developer R2 | stage-2 api: idempotency fingerprint ignores an explicit plain ecosystem | 6e0a91b1-4d61-4667-b016-7a00f236ae90 |
| 4d5fab9 | 2026-12-22 14:13:02Z | Logic Developer R2 | stage-2 versions: crane part keeps a leading empty-run pair so "0" is newer than "0~1" | abe4918c-1e8c-479c-917d-5432af8bf038 |
| 1cac2f0 | 2026-12-22 14:39:14Z | Reviewer R2 | stage-2 tests: fix two reviewer test mistakes; dashboard uses full Chromium like the harness | 8b85892a-34e2-4b09-ae63-b0713771801e |

Five commits (793f718, 15b1dfa, f9a94f7, 088de7e, 4d5fab9) carry a `Co-Authored-By` trailer in their message. The Logic Developer seat wrote that trailer itself. The history was left unmodified, because the room log cites these hashes.

### Review loop and defects

Reviewer messages containing: finding, defect, fail, bug, reject. Only the first row is a defect that changed the work. The second is a status report and the third is the stage-2 accept verdict, which mentions failures it explains. The reviewer also corrected two mistakes in its own tests at stage 1 (1700aed) and two at stage 2 (1cac2f0).

| Time | Message id | Words | Reviewer message | Follow-up commit |
|---|---|---|---|---|
| 2026-12-22 14:07:30Z | 97b4dabe-be53-4e80-97ae-c75c144ab97f | finding, defect, bug | @Logic Developer R2 @Coordinator R2 Early stage-2 finding (pre-handoff, at e6a4c54, in stage-2/engine/versions.py `_crane_part`). Requirement: in stage-2 "crane", `~` is older than the end of a run. D | 4d5fab9 (Logic Developer R2, 2026-12-22 14:13:02Z) cited by Logic Developer R2 in 04cd17d7-0b6b-4f68-a7b7-5f551194ca22 |
| 2026-12-22 14:39:42Z | 042fd293-57c3-4365-bacd-cf6892e79a21 | defect, fail, bug | @Coordinator R2 Stage-2 review status. This is not a verdict yet. On e6a4c54 (before the crane fix), my stage-2 suite ran 649 passed, 9 failed and 15 errors. None of these is a product defect beyond t | none cited yet |
| 2026-12-22 15:27:52Z | 7ac59b8e-232f-4091-b774-1e0f47127026 | fail, bug | @Coordinator R2 @Logic Developer R2 @Interface Developer R2 @Service Developer R2 REVIEW VERDICT stage 2: ACCEPT 1cac2f06a40e79f9fa7b0bce0f03aa966c866700. That is HEAD. Product code is unchanged since | none cited yet |

## What Exposure is

Exposure is a backend that tracks which software an organization's deployments run, which published advisories that software is exposed to, and which upgrades to make each day with the maintenance slots available. A test harness plays the world and asks the service for one patch plan a day. The four stages widen the service:

| Stage | Adds | Status |
|---|---|---|
| 1 | Fleet, feed, scans, exposures with fix-by days, daily patch plan | Accepted at `f9a94f7` |
| 2 | Four package ecosystems, upgrades that share a slot, operations dashboard | Accepted at `1cac2f0` |
| 3 | Releases that require other packages, top-level packages behind an exposure, reading the past | Not started |
| 4 | Amended and withdrawn advisories, late scans, accepted risk, failed upgrades | Not started |

## The factory in one picture

```mermaid
flowchart LR
  H[Human: dispatch] --> C[coordinator-r2]
  C -->|full task and spec| SD[service-developer-r2]
  C -->|full task and spec| LD[logic-developer-r2]
  C -->|full task and spec| ID[interface-developer-r2]
  C -->|full task and spec| R[reviewer-r2]
  SD -->|full commit hash| R
  LD -->|full commit hash| R
  ID -->|full commit hash| R
  R -->|verdict| C
```

Each seat runs Claude Code through its own wrapper, its own Claude account and an empty config folder. Seats, flags, the dispatch text and the sign-in incident are in [FACTORY.md](FACTORY.md).

## How to build and run each stage

Each stage folder is a complete service. Build its `Dockerfile` and talk to it over HTTP. The exact commands are in `stage-N/RUN.md`: [stage-1/RUN.md](stage-1/RUN.md), [stage-2/RUN.md](stage-2/RUN.md). They follow this shape (stage 2 shown):

```sh
cd stage-2
docker build -t exposure-stage-2 .
docker run --rm -p 8080:8080 -e PORT=8080 -v exposure-data:/data exposure-stage-2
curl -i http://localhost:8080/health
```

Stage 2 also serves a dashboard page at `/dashboard` (commit 83e25e4). Use `exposure-stage-1` for stage 1, which has no UI.

To check a stage with the event harness, run this from the kickoff folder `starfield-buildathon-2026/`. Each `--out` folder must be new.

```sh
PYTHONUTF8=1 python -m harness run --track exposure --repo <path to this repository> --stage N --mode isolated --out <new folder>
```

To check the layout and mandates offline:

```sh
python -m harness check <path to this repository> --track exposure
```

## Repository layout

| Path | What it holds |
|---|---|
| `README.md` | This file |
| `FACTORY.md` | Seats, workflow, design choices, costs, failure handling, how to reproduce |
| `mandates/` | One file per seat, named after its handle. Each names its harness, model and effort |
| `room.json` | The full Band room download. Simulator test tokens are replaced with `[REDACTED]`, nothing else is changed |
| `usage.json` | Tokens and times per model, from `harness usage` |
| `stage-1/` | Complete service for stage 1: `Dockerfile`, `RUN.md`, source and tests |
| `stage-2/` | Stage 1 carried forward and widened: ecosystems, shared slots, dashboard |

`stage-3/` and `stage-4/` are not in the repository because they were not reached.

## Known limits

- Two stages of four. The run stopped at 21:00 IST with stages 3 and 4 not started.
- The stage checks above ran in host mode, not isolated mode. They were run by the reviewer seat, not by the harness's isolated runner.
- The reviewer saw occasional 0.6 to 1.9 second write stalls on the Docker Desktop host. One harness run flaked on it and a rerun passed. A late answer scores a held quarter 0, so this is the main score risk.
- All seats are Claude models, so the reviewer can share blind spots with the developers.
- The shipped checks are a small share of each stage's tests. A green run is not proof of a finished stage.

## Read in this order

1. [FACTORY.md](FACTORY.md) for the design and how to stand it up.
2. `mandates/` for what each seat is told.
3. `room.json` for the handoffs, the reviews and the fixes.
4. `stage-1/` and `stage-2/` for the code.

## Reuse this factory

1. Copy `mandates/` and change the `Harness:`, `Model:` and `Effort:` lines to match your seats.
2. Create seats with the same roles, each with its own config folder and an account that no other session uses (FACTORY.md, sections 7b and 9).
3. Write a dispatch with your task and spec. Keep the mandates free of your problem's details.
