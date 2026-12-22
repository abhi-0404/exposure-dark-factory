# FACTORY.md: a five-seat software factory in Band Desktop

Team: LightsOut (Abhishek Kumar, team of one). Track: exposure.

Repository: https://github.com/abhi-0404/exposure-dark-factory

## 1. What the factory is

Five Claude Code seats work in one Band Desktop room and one Git result repository. A human sends one dispatch message per run. The coordinator plans and hands work off. Three developers build. A reviewer writes independent tests from the spec and decides what passes. The human decides nothing after the dispatch: no design, no verdict, no hint. The room holds two human messages in this run, the dispatch and one infrastructure notice after a sign-in failure (section 7b).

The mandates describe how the factory works, not what it builds. The task and the spec arrive in the dispatch and in each handoff.

Outcome of the run: stage 1 accepted at `f9a94f7` and stage 2 accepted at `1cac2f0`. Stages 3 and 4 were not started before the 21:00 IST stop (section 8a).

## 2. Seats

Every seat runs the Claude Code harness. Each has a mandate file in `mandates/` named after its handle. Each mandate starts with its `Harness:`, `Model:` and `Effort:` lines.

| Seat | Handle | Mandate file | Harness | Model | Effort | Owns | Never does |
|---|---|---|---|---|---|---|---|
| Coordinator | `coordinator-r2` | `mandates/coordinator-r2.md` | Claude Code | claude-sonnet-5-5 | medium | Planning, handoffs, accept or reject decisions, the final report | Writes product code or tests |
| Service Developer | `service-developer-r2` | `mandates/service-developer-r2.md` | Claude Code | claude-sonnet-5-5 | high | Transport, validation, storage, start-up, packaging, run instructions | Edits files owned by other seats |
| Logic Developer | `logic-developer-r2` | `mandates/logic-developer-r2.md` | Claude Code | claude-opus-5-5 | high | Domain rules and decision logic as pure modules, measured against a baseline | Edits transport or storage |
| Interface Developer | `interface-developer-r2` | `mandates/interface-developer-r2.md` | Claude Code | claude-sonnet-5-5 | high | Everything a person looks at, or another part the coordinator assigns | Edits service core files |
| Reviewer | `reviewer-r2` | `mandates/reviewer-r2.md` | Claude Code | claude-opus-5-5 | high | Independent tests from the spec, clean-container reruns, verdicts | Changes product code |

The handle suffix `-r2` keeps the submitted seats apart from the practice seats. `usage.json` lists two Opus sessions and three Sonnet sessions, which matches two Opus seats and three Sonnet seats.

Band registration (from `create-seats-final.sh`). The full handle is `kumarabhishek82929/<role>-r2`. Every seat uses the harness Claude Code, the transport `claude-code-cli`, and the same working directory, the result repository.

| Display name | Full handle | Harness | Model | Effort | Band description |
|---|---|---|---|---|---|
| Coordinator R2 | `kumarabhishek82929/coordinator-r2` | Claude Code | claude-sonnet-5-5 | medium | Plans work, hands it off and decides what is accepted |
| Service Developer R2 | `kumarabhishek82929/service-developer-r2` | Claude Code | claude-sonnet-5-5 | high | Builds the service core, storage and packaging |
| Logic Developer R2 | `kumarabhishek82929/logic-developer-r2` | Claude Code | claude-opus-5-5 | high | Builds domain rules and decision logic |
| Interface Developer R2 | `kumarabhishek82929/interface-developer-r2` | Claude Code | claude-sonnet-5-5 | high | Builds user interfaces and assigned components |
| Reviewer R2 | `kumarabhishek82929/reviewer-r2` | Claude Code | claude-opus-5-5 | high | Independently tests and reviews every change |

## 3. Workflow per stage

The run takes the stages in order. Stage N+1 opens only after stage N is accepted.

1. **Dispatch.** The human sends one message to `coordinator-r2`. It names the track, the result repository, the spec files and the time limit. It does not choose a design or give a verdict. The only later human message is an infrastructure notice after a seat process failed (section 7b).
2. **Plan.** The coordinator reads the stage spec only when the stage starts. It checks that every seat is in the room, then splits the work by component with one owner per file.
3. **Handoff.** The coordinator posts the complete task and the complete spec text to each seat by `@handle`, split into numbered parts when long. A link, a path or a message id is not enough. Each handoff names the repository path, the owned files and the evidence it expects back.
4. **Build.** The three developers build at the same time. The service developer first commits a thin version that builds, starts and answers its health check from a clean container. Each developer commits in small steps and stages only its own paths.
5. **Independent tests.** The reviewer starts with the developers. It lists every requirement in the spec, including the ones the shipped checks do not cover, and writes acceptance tests from that list without reading the implementation.
6. **Review.** Each developer posts the full commit hash to `@reviewer-r2` and `@coordinator-r2`. The reviewer checks out that exact hash, builds from a clean container, follows `RUN.md` literally, runs its own tests and the shipped checks, and reads the code for special-cased test data.
7. **Verdict.** A rejection gives the requirement, the reproduction, expected and actual results, and a severity. It goes to the owning developer and to the coordinator. The owner reproduces it, fixes the cause, commits and posts the new hash. The reviewer retests the fix and what it could have broken.
8. **Acceptance.** The coordinator accepts only when the reviewer names the full commit hash, lists the commands and results, and has no open blocking finding.
9. **Copy forward.** The coordinator has the accepted folder copied to the next stage folder and widened to the next spec. The earlier folder is final once the next spec is open.
10. **Final check.** The dispatch asks for the last check of each stage with `--mode isolated`, the mode the judges use. This run did not reach a recorded isolated result by the stop, so every stage result in this file names the mode it was run in (section 8a). If a stage cannot be finished before the time limit, its folder is removed and the last accepted folder stays.

## 4. Design choices and what they cost

| Choice | Reason | What it costs | Measured |
|---|---|---|---|
| Five seats, one owner per file | Developers build in parallel and never edit the same file | More handoffs, and each carries the full spec | 1035 room messages; 37 seat text messages, 36 of them handoffs; 435 tool calls |
| Coordinator writes no code or tests | Decisions stay separate from building | Long spec text pasted into every handoff | Coordinator: 8 text messages, 36 tool calls, 1 commit (the stage-2 copy) |
| Reviewer writes tests from the spec before code arrives | Tests do not copy the implementation, and spec gaps surface early | Two seats read the same spec, and the reviewer can misread it | 1 product defect found and fixed (crane order). The reviewer corrected 2 mistakes in its own stage-1 tests and 2 in its stage-2 tests |
| Opus for logic and review, Sonnet for the rest | Judgment work gets the stronger model | Higher price per token on two seats | Opus 239,092 output tokens, Sonnet 156,089 (section 5) |
| Acceptance on a full commit hash with commands and results | The record shows exactly what was tested | One extra round trip per stage | 2 acceptances, one per stage |
| One shared checkout, no amend, rebase, squash, stash or branch switch | Every commit traces back to a room message | Seats wait for each other; staging needs care | 22 commits, all mapped to a seat (section 6a) |
| Copy each accepted stage forward | Requirements build up the way they do on real work | Stage 1 cannot plan for later stages | Stage results: section 8a |
| Keep a committed working version; drop an unfinished stage | Protects the deadline | A late stage can be lost | Stages 3 and 4 were not started; no unfinished folder had to be removed |
| One Claude account and config folder per seat | Built so that one seat hitting its usage limit does not stall the others (section 7). No usage limit was hit in this run | Five accounts to set up and keep logged in. Two of the five accounts were also used by another session on the same machine, which broke two seats' sign-in (section 7b) | Usage-limit stalls: none; sign-in failures: 2 seats (section 7b) |
| Clean seat configuration: no global `CLAUDE.md`, no hooks, auto memory off | No hidden human input; the mandate is the only instruction we wrote | Seats lose personal shortcuts | Section 7 lists what was and was not removed |

## 5. Costs

Delivery time is the time from the first to the last seat text message in the room.

| Measure | Result |
|---|---|
| Run start | 18:21 IST (dispatch) |
| Run end | 20:58 IST (coordinator final report) |
| Delivery time | 2h 36m 29s (first to last seat text message); dispatch to last commit 1h 48m 14s |
| Stage results, each with its check mode | Stage 1: accepted at `f9a94f7`, shipped checks 8/8, host mode. Stage 2: accepted at `1cac2f0`, shipped stage 2 12/12 plus stage 1 8/8, host mode. Stages 3 and 4: not started |
| Room messages (all seats and humans) | 1035 |
| Human messages | 2: the dispatch and one infrastructure notice (section 7b) |
| Seat restarts outside the room | 2 (section 7b) |
| Commits per seat | Reviewer 9, Logic Developer 5, Service Developer 4, Interface Developer 3, Coordinator 1 (total 22) |
| Tokens and model spend | See the table below. No metered API spend |
| Usage-limit stalls | None |

Tokens come from `usage.json`, written by `harness usage`. It lists model ids, token counts and times only. Five seat sessions are counted.

| Model | Seats | Input | Cache write | Cache read | Output |
|---|---|---|---|---|---|
| claude-opus-5-5 | 2 (Logic Developer, Reviewer) | 510 | 549,751 | 43,797,412 | 239,092 |
| claude-sonnet-5-5 | 3 (Coordinator, Service Developer, Interface Developer) | 446 | 522,523 | 23,194,870 | 156,089 |

The seats ran on 5 Claude subscription accounts. No API key was used and no metered API spend was incurred. We do not give a dollar figure, because none was billed.

## 6. Bad results the factory caught

Beyond the shipped checks: the reviewer's suite at `f9a94f7` (stage 1) ran 411 test cases, all passed, against 8 shipped checks for stage 1. At stage 2 the reviewer's suite ran 664 tests, plus 13/13 dashboard browser tests, against 12 shipped stage-2 checks and 8 shipped stage-1 checks.

The reviewer committed its first spec tests (`898c987`, 12:55:24Z) before the engine (`793f718`, 12:57:33Z) and the API (`6055944`, 12:57:37Z). The service developer's thin service (`fdef9f5`, 12:54:54Z) came first, as the workflow asks.

A defect counts only when it changed the work. One did:

| Stage | Finding | Owner | Reviewer test | Fix | Retest |
|---|---|---|---|---|---|
| 2 | Crane version order: a part that is just `0` must be newer than `0~1` (`engine/versions.py`, `_crane_part`) | Logic Developer R2 | `3ee5ed9` (14:07:36Z) and message 97b4dabe-be53-4e80-97ae-c75c144ab97f (14:07:30Z) | `4d5fab9` (14:13:02Z) "0 is newer than 0~1" | Reviewer's stage-2 verdict at `1cac2f0` (message 7ac59b8e-232f-4091-b774-1e0f47127026) |

Before the fix the reviewer's stage-2 suite ran 649 passed, 9 failed and 15 errors at `e6a4c54` (status message 042fd293-57c3-4365-bacd-cf6892e79a21). At the accepted commit it ran 664 passed. The reviewer's own report says every remaining failure or error it saw was a request that got no answer within 1 second, the first write after a reset.

The reviewer also corrected two mistakes in its own stage-1 tests (`1700aed`, empty bearer header and cross-caller key) and two in its stage-2 tests (`1cac2f0`, including using full Chromium for the dashboard like the harness). That is review of the reviewer.

Total product defects fixed after a reviewer finding: 1.

## 6b. Decision quality, measured locally

Label for every number here: **local estimate on the published simulator, not the judged score.** The Exposure score comes from held quarters we cannot see.

Stage 2: the reviewer measured loss 59.8% lower than the stage-2 starting policy on one full simulated quarter (the `world_2` simulator). Source: the reviewer's progress report in `room.json`.

Stage 1: no decision-quality number is claimed here.

The timing risk: the reviewer saw occasional 0.6 to 1.9 second write stalls on the Docker Desktop host, and they hit the stage-1 and stage-2 images equally. A late answer scores a held quarter 0, so this is the main score risk.

## 6a. Commit to seat

The seat is the one whose `git commit` tool call produced the commit, read from `room.json` (subject text in the command, hash in the result, or the call and result time window). All 22 commits map to a seat.

| Commit | Time (UTC) | Seat | Subject |
|---|---|---|---|
| fdef9f5 | 12:54:54 | Service Developer R2 | stage-1: thin service: Dockerfile, RUN.md, HTTP server, fsynced journal, /health |
| 898c987 | 12:55:24 | Reviewer R2 | stage-1 tests: reviewer contract checks |
| 793f718 | 12:57:33 | Logic Developer R2 | stage-1 engine: domain state, rules, planner, unit tests |
| 6055944 | 12:57:37 | Interface Developer R2 | stage-1: api layer |
| 0913de2 | 13:04:15 | Service Developer R2 | stage-1: group-commit fsync before any response |
| 6238970 | 13:06:02 | Reviewer R2 | stage-1 tests: reviewer exposure, summary and plan checks |
| 4f95854 | 13:06:03 | Reviewer R2 | stage-1 tests: retry, transfer, concurrency, restart and quarter-loss checks |
| 1700aed | 13:16:57 | Reviewer R2 | stage-1 tests: fix two reviewer test mistakes |
| 15b1dfa | 13:19:54 | Logic Developer R2 | stage-1 planner: value exposures over a 7-day horizon |
| f9a94f7 | 13:20:45 | Logic Developer R2 | stage-1 planner: hash-seed independent value sums (accepted stage 1) |
| c5e625d | 13:56:44 | Coordinator R2 | stage-2: copy of accepted stage-1 as the starting point |
| 32e43ca | 14:02:33 | Reviewer R2 | stage-2 tests: carry stage-1 tests over to stage-2 shapes |
| d90a1fe | 14:02:34 | Reviewer R2 | stage-2 tests: ecosystem, version order, slot, yank and freeze checks |
| 83e25e4 | 14:02:45 | Interface Developer R2 | stage-2 api: ecosystems, yanks, freezes, /dashboard page, stage-1 import |
| c675ac7 | 14:03:46 | Service Developer R2 | stage-2: legacy_import, RUN.md for stage 2 |
| 03c2bf6 | 14:04:20 | Service Developer R2 | stage-2 server: send a str payload as text/html (dashboard) |
| 088de7e | 14:04:43 | Logic Developer R2 | stage-2 engine: ecosystems and version orders, yanks, freezes, shared-slot planner |
| e6a4c54 | 14:05:39 | Reviewer R2 | stage-2 tests: dashboard (Playwright), stage-1 import, quarter-loss checks |
| 3ee5ed9 | 14:07:36 | Reviewer R2 | stage-2 tests: crane '~' cases where a part is just 0 |
| 4660a9a | 14:08:41 | Interface Developer R2 | stage-2 api: idempotency fingerprint ignores an explicit plain ecosystem |
| 4d5fab9 | 14:13:02 | Logic Developer R2 | stage-2 versions: crane fix, "0" is newer than "0~1" |
| 1cac2f0 | 14:39:14 | Reviewer R2 | stage-2 tests: fix two reviewer test mistakes (accepted stage 2) |

All commits carry the repository owner's Git identity, because every seat used the machine's identity. Git shows one author. `room.json` is the attribution record, and the history is unmodified. The README holds the same table with message ids.

Five commits (`793f718`, `15b1dfa`, `f9a94f7`, `088de7e`, `4d5fab9`) carry a `Co-Authored-By` trailer. The Logic Developer seat wrote that trailer itself. We did not rewrite history, because the room log cites these hashes.

## 7. Failure handling

### Bad work

- **Independent reruns.** The reviewer never relies on another seat's reported result. It rebuilds from a clean container and runs the checks itself.
- **Not tuned to the tests.** Every developer mandate says to build from the full spec in the handoff, treat the shipped checks as a small sample, and never special-case test data. The reviewer reads the code for special-casing and for rules that are missing or guessed.
- **Repeat failure.** If the same finding fails twice, the coordinator asks the owner and the reviewer for the root cause before another attempt.
- **Time limit.** The coordinator keeps a working committed version at all times and stops adding scope in time for a final review. An unfinished stage is removed.
- **No human rescue by design.** After the dispatch no seat asks the human anything. If a seat cannot proceed, the coordinator records the blocker and the evidence as the stage outcome. In this run no seat asked the human anything. The one later human message was an infrastructure notice about a failed sign-in (section 7b).

### The shared usage limit (lesson from the practice run)

In the practice run all five seats ran Claude Code under one shared Claude account and one shared config folder. That account reached its 5-hour usage limit and all five seats stalled together. The run could not continue without a human, which the submitted run does not allow.

What we built for the submitted run (a design choice, only partly tested by this run: no usage limit was hit):

- Each seat starts through its own wrapper, `<WORKSPACE>/band-work/final/seat-bin/<role>.cmd`. The wrapper sets `CLAUDE_CONFIG_DIR` to a clean folder, `<WORKSPACE>/band-work/final/seat-config/<role>/`, and then starts the Claude Code executable. The full files are in section 9a.
- Each seat folder was signed in to its own Claude account. Each account has its own usage limit. No credential file is part of this repository.
- Each config folder starts empty. Its `settings.json` turns auto memory off (`autoMemoryEnabled: false`), turns all hooks off (`disableAllHooks: true`) and blanks the commit and PR attribution lines.
- Global `CLAUDE.md` files are excluded by `claudeMdExcludes` in the repository's `.claude/settings.local.json`. Seats get the context mode `local_config`, strict MCP config and no spawn sandbox. The only instruction we wrote for a seat is its mandate, passed with `--instructions-file`.
- Not removed: each seat folder also holds account-synced Claude Code skills (document, PDF, slide, spreadsheet and research helpers). They are not instructions we wrote and the mandates do not use them. We did not count skill loads.

Intended effect: one seat reaching its limit stalls that seat, not the room. Per-seat accounts are built for usage limits. No usage limit was hit in this run, so that effect was not observed. The failure we did hit was a sign-in shared with another session, which this design did not cover (section 7b).

Open limit: a stalled seat still blocks any stage that needs its files. Isolation reduces the blast radius. It does not remove the dependency.

### 7b. Incident: two seats lost their sign-in (19:04 IST)

At 19:04:50 IST the turns of Coordinator R2 and Interface Developer R2 failed with "OAuth session expired and could not be refreshed". Each seat's config folder held a copy of its account's sign-in. Another Claude session on the same machine used the same two accounts and refreshed their logins at 18:46 and 18:51, which invalidated the copies once the seats tried to refresh.

Effect: Reviewer R2's stage-1 report (message 2571b06a-7969-432a-a31d-760fd6dc8d03, 19:04:48) arrived during the coordinator's failed turn and was never processed. No seat was waiting on anything else, so all seats went idle from 19:05 until the coordinator resumed at about 19:27, after the notice. About 22 minutes were lost. The factory did not detect this on its own. That is the gap.

Recovery, outside the room: at 19:17 fresh sign-in files were copied into the two seat folders, and both seats were restarted with `band restart` at 19:18. Mandates, models, code and the repository were not touched. At 19:25 IST (message 76579a6f-edbe-4caa-9e3c-9d1ca4fc13e7, 13:55:54Z) we posted one infrastructure notice to `@coordinator-r2`. Verbatim:

```text
@Coordinator R2 Infrastructure notice, not a change to the task: your turn failed at 19:04 IST with "OAuth session expired", and your seat was restarted at 19:18 after its sign-in was restored. The Reviewer R2 message 2571b06a-7969-432a-a31d-760fd6dc8d03 (19:04:48 IST) arrived during that failed turn and was never processed. Read it and continue the dispatched task. No other input will follow.
```

The notice names the failed turn and the unprocessed message, and says to continue the dispatched task. It carries no design, no verdict, no test result and no debugging hint. No seat had asked the human anything. We count it as human input: the room holds **two human messages**, the dispatch (18:21 IST) and this notice (19:25 IST). Everything after it (accepting stage 1, opening stage 2, building, reviewing) was decided in the room: the coordinator's stage-1 acceptance is message 8e5551d8-e51e-4273-beba-e0c670a7cc6f (13:57:05Z, 19:27 IST), citing `f9a94f7cb47eea42278357437a84d3a73d209ed9`.

Cost: about 22 minutes of idle time, which stays inside our delivery time.

What it taught us: per-seat accounts protect against usage limits, not against a sign-in that another session refreshes. And the coordinator is a single point of failure for a message that lands during a failed turn. Next run: each seat gets its own independent login on an account no other session uses; a watchdog reports sign-in errors in the room; and one generic mandate line says "re-send a report that has no acknowledgement after ten minutes". We did not change the mandates for this run.

Autonomy ledger (from `room.json`; the same table is in the README):

| Time (UTC) | Message id | Note |
|---|---|---|
| 2026-12-22 12:51:00 | ad6c2594-a8e4-4253-ba5f-f29c15d6f459 | Dispatch, first human message, before any seat text message |
| 2026-12-22 13:55:54 | 76579a6f-edbe-4caa-9e3c-9d1ca4fc13e7 | Infrastructure notice, no task change |

### Other failures in this run

- **Shared Git identity.** Every seat commits with the one Git identity of the machine, so Git shows one author. Section 6a maps each commit to a seat from the room log. Next run: set `GIT_AUTHOR_NAME`, `GIT_AUTHOR_EMAIL`, `GIT_COMMITTER_NAME` and `GIT_COMMITTER_EMAIL` per seat in each wrapper.
- **Unwanted commit trailer.** Five commits by the Logic Developer seat carry a `Co-Authored-By` trailer the seat wrote itself (section 6a). Next run: add a generic mandate line on commit message content.
- **Host write stalls.** The Docker Desktop host showed occasional 0.6 to 1.9 second write stalls. One reviewer harness run flaked on it and a rerun passed (reviewer progress report in `room.json`). Checks run one at a time for this reason.
- **Timeouts in the reviewer's suite.** At the stage-2 review the reviewer's 664 passing tests came with 6 failures or errors that were all requests unanswered within 1 second: 4 on stage 2 and 2 on the stage-1 build used to make export files.

## 8. Is it generic?

- The mandates name no endpoint, field, error code or test id. They describe ownership, handoffs and rejection rules.
- The track and the spec live in the dispatch, which the rules allow.
- Reuse: copy `mandates/`, change the `Harness:`, `Model:` and `Effort:` lines, create seats with the same roles, and write a new dispatch.

## 8a. Stage results and timing

Each line names its check mode. A host-mode run is not an isolated run, and we do not call it one. The reviewer seat ran these checks in host mode, from a clean `git archive` and a `docker build`.

| Stage | Shipped checks result |
|---|---|
| 1 | Accepted at `f9a94f7`. Shipped checks 8/8, 411 reviewer tests, host mode |
| 2 | Accepted at `1cac2f0`. Shipped stage 2 12/12 plus stage 1 8/8, 664 reviewer tests, 13/13 dashboard browser tests, host mode |
| 3 | Not started |
| 4 | Not started |

Isolated all-stage run on a fresh clone: see checks/ note in the submission.

Timing (IST): `stage-1/` last changed at 18:50:45 (`f9a94f7`). Stage 1 was accepted at 19:27:05, after the sign-in incident. `stage-2/` was created at 19:26:44 (`c5e625d`). Stage 2 was accepted at `1cac2f0` (reviewer verdict 20:57:52). The coordinator's final report came at 20:58. Stages 3 and 4 were not started before the 21:00 stop.

Privacy and redaction: `room.json` is the full Band download. Only simulator test tokens (the bearer strings the shipped checks use) are replaced with `[REDACTED]`. Nothing else was changed.

## 9. How to reproduce

Prerequisites: Python 3.12 or newer, Git, a running Docker daemon, Band Desktop, Claude Code installed, and one Claude account per seat.

1. Get the kickoff repository and work from its `starfield-buildathon-2026/` folder.
2. Create the harness environment (the kickoff guide shows `venv` and `pip` as an alternative):

   ```powershell
   uv venv --python 3.12 ../band-work/.venv
   uv pip install --python ../band-work/.venv/Scripts/python.exe -r harness/requirements.txt
   ../band-work/.venv/Scripts/python.exe -m playwright install chromium
   ```

3. Create the result repository and give every seat the same absolute path to it:

   ```sh
   mkdir -p ../band-work/final/result-final
   git -C ../band-work/final/result-final init -b main
   ```

4. Make one wrapper and one clean config folder per seat, and write the repository's `.claude/settings.local.json`. The exact files are in section 9a. Start each wrapper once and sign in to that seat's own Claude account.
5. Put the mandates in the result repository as `mandates/<role>-r2.md`, with the seat suffix in the file name.
6. Create the five seats with the `band agent create` commands in section 9a. Add `--dry-run` first to probe the configuration without creating anything.
7. Check that a direct `@handle` message reaches each seat and that each replies.
8. Send the dispatch text from section 9a to `coordinator-r2`, with your own paths and time limit. It is the only task input. Send nothing else unless a seat process fails (section 7b).
9. After the run, from `starfield-buildathon-2026/`, check each stage with a new `--out` folder each time:

   ```sh
   PYTHONUTF8=1 ../band-work/.venv/Scripts/python.exe -m harness run --track exposure --repo ../band-work/final/result-final --stage 1 --mode isolated --out ../band-work/final/checks/s1-final
   PYTHONUTF8=1 ../band-work/.venv/Scripts/python.exe -m harness run --track exposure --repo ../band-work/final/result-final --all --mode isolated --out ../band-work/final/checks/all-final
   ```

10. Download the room (Band console, room menu, **Download**, **Download full session**) and save it as `room.json` in the result repository, replacing simulator test tokens with `[REDACTED]`. Then write `usage.json`:

    ```sh
    ../band-work/.venv/Scripts/python.exe -m harness usage <WORKSPACE>/band-work/final/result-final \
      --home <WORKSPACE>/band-work/final/seat-config/coordinator \
      --home <WORKSPACE>/band-work/final/seat-config/service-developer \
      --home <WORKSPACE>/band-work/final/seat-config/logic-developer \
      --home <WORKSPACE>/band-work/final/seat-config/interface-developer \
      --home <WORKSPACE>/band-work/final/seat-config/reviewer \
      --out <WORKSPACE>/band-work/final/result-final/usage.json
    ```

    The seats log under their own config folders, so each one needs its own `--home`. The workspace argument must be the exact seat working directory.

11. Run `python -m harness check` on the result repository and fix anything it reports.

## 9a. Seat files, flags and dispatch

`<WORKSPACE>` is the folder that holds `band-work/`. `<CLAUDE_EXE>` is the path of the Claude Code executable. `<BAND_EXE>` is the Band command line (`%LOCALAPPDATA%/Band/band.exe` on Windows). No sign-in file or token is part of this repository: each seat folder was signed in to its own Claude account by starting its wrapper once.

### Seat creation flags

Run once per seat. Only the role, display name, model, effort and description change. Every seat uses `--session <handle>` and the result repository as `--cwd`.

```sh
R=<WORKSPACE>/band-work/final/result-final
F=<WORKSPACE>/band-work/final

<BAND_EXE> agent create --name "<Display Name> R2" --handle <role>-r2 --session <role>-r2 \
  --description "<description>" \
  --cwd "$R" --transport claude-code-cli \
  --runtime-model <model> --runtime-effort <effort> \
  --spawn-command "<WORKSPACE>\band-work\final\seat-bin\<role>.cmd" \
  --claude-permission-mode auto --claude-context-mode local_config \
  --no-spawn-sandbox --claude-strict-mcp-config \
  --instructions-file "$R/mandates/<role>-r2.md" --json
```

The five seats, in the order they were created:

| `<role>` | `<Display Name>` | `<model>` | `<effort>` | `<description>` |
|---|---|---|---|---|
| `coordinator` | Coordinator | `claude-sonnet-5-5` | `medium` | Plans work, hands it off and decides what is accepted |
| `service-developer` | Service Developer | `claude-sonnet-5-5` | `high` | Builds the service core, storage and packaging |
| `logic-developer` | Logic Developer | `claude-opus-5-5` | `high` | Builds domain rules and decision logic |
| `interface-developer` | Interface Developer | `claude-sonnet-5-5` | `high` | Builds user interfaces and assigned components |
| `reviewer` | Reviewer | `claude-opus-5-5` | `high` | Independently tests and reviews every change |

What the flags do:

- `--transport claude-code-cli` runs the seat as the Claude Code command line.
- `--spawn-command` starts the seat through its own wrapper (next block), not the default executable.
- `--claude-permission-mode auto` lets the seat work without asking the human to approve each action.
- `--claude-context-mode local_config` makes the seat read the configuration folder the wrapper sets, not the account-wide one.
- `--no-spawn-sandbox` runs the seat directly on the machine, so it can use Git, Docker and the harness.
- `--claude-strict-mcp-config` loads no extra tool servers.
- `--instructions-file` passes the mandate. It is the only instruction we wrote for the seat.

### Per-seat wrapper

One file per seat, `<WORKSPACE>\band-work\final\seat-bin\<role>.cmd`:

```bat
@echo off
set "CLAUDE_CONFIG_DIR=<WORKSPACE>\band-work\final\seat-config\<role>"
"<CLAUDE_EXE>" %*
```

`CLAUDE_CONFIG_DIR` moves everything Claude Code keeps (sign-in, settings, memory, session logs) into a folder that belongs to this seat alone. That gives each seat its own account and its own usage limit, and it is why `harness usage` needs one `--home` per seat.

### Per-seat settings.json

One file per seat, `<WORKSPACE>\band-work\final\seat-config\<role>\settings.json`:

```json
{
  "autoMemoryEnabled": false,
  "disableAllHooks": true,
  "attribution": { "commit": "", "pr": "" }
}
```

- `autoMemoryEnabled: false` starts every seat with empty memory, so nothing carries over from earlier sessions.
- `disableAllHooks: true` runs no hook scripts, so nothing outside the mandate and the room changes a seat's behaviour.
- `attribution.commit` and `attribution.pr` are empty, so Claude Code adds no credit line of its own to a commit message or a pull request. (A seat can still write one in the message text itself, as section 6a shows.)

### Repository settings.local.json

One file in the result repository, `.claude/settings.local.json`. Claude Code reads it for every seat, because every seat works in this folder:

```json
{
  "claudeMdExcludes": [
    "D:/Claude/**/CLAUDE.md",
    "D:/personal/CLAUDE.md",
    "d:/personal/CLAUDE.md",
    "C:/Users/<USER>/.claude/CLAUDE.md"
  ],
  "autoMemoryEnabled": false,
  "disableAllHooks": true,
  "attribution": { "commit": "", "pr": "" }
}
```

- `claudeMdExcludes` keeps the owner's own `CLAUDE.md` files out of every seat. Claude Code walks up the folder tree from the working directory and would otherwise load them. List every `CLAUDE.md` that sits above your result repository or in your user folder. The paths above are the ones on the original machine, with the user name replaced by `<USER>`.
- The other three settings repeat the per-seat file, so the repository stays clean even if a seat folder is misconfigured.

### The dispatch (the task; the only other human message is in section 7b)

This text was sent once, as one message, to `kumarabhishek82929/coordinator-r2` at 18:21 IST. The only other human message in the run is the infrastructure notice in section 7b. It is reproduced verbatim. The paths and times are those of the original machine and run, so change them to yours:

```text
You are the lead seat for our factory. Coordinate the other seats, @kumarabhishek82929/service-developer-r2, @kumarabhishek82929/logic-developer-r2, @kumarabhishek82929/interface-developer-r2 and @kumarabhishek82929/reviewer-r2. Deliver as many stages as you can finish well, in order, each as a complete, buildable service.

Track: exposure
Result repository: D:/personal/hackathons/band-work/final/result-final (the only repository to commit to)
Deliverables: stage-1/, then stage-2/, stage-3/ and stage-4/, each with its own Dockerfile, RUN.md and source
Specifications: D:/personal/hackathons/starfield-buildathon-2026/challenges/exposure/spec/stage-1.md to stage-4.md
Test material for stage N: D:/personal/hackathons/starfield-buildathon-2026/challenges/exposure/test/ (stage_N/, world_N.py, and the shared held.py, conftest.py and fixtures.py)

Start with stage 1. Open a stage's spec, tests and simulator only when that stage starts, and start it only after the stage before it is accepted. Then copy the accepted folder forward and extend the copy. Do not change a stage folder once the next spec is open. Build to the specification, not to the shipped checks, which are a small part of the full suite. Include the complete task and the complete spec text of the current stage in every delegated handoff.

This is a Windows machine with Docker running. Run checks from D:/personal/hackathons/starfield-buildathon-2026 in Git Bash, with a new --out folder name each time:
PYTHONUTF8=1 ../band-work/.venv/Scripts/python.exe -m harness run --track exposure --repo ../band-work/final/result-final --stage 1 --out ../band-work/final/checks/s1-01
Change the stage number for later stages. Add --mode isolated for the final check. Run one check at a time, since parallel checks overload the machine.

Time limit: stop at 21:00 local time (run `date` to check). By then every stage folder in the repository must be accepted; remove an unfinished one. Leave README.md, FACTORY.md and mandates/ alone.

No human will answer after this message. Finish with one report: the accepted full commit hash of each stage, the checks run and their results, defects found and fixed, and known gaps.
```

The last paragraph was true of design input and false of infrastructure: one infrastructure notice followed (section 7b).

## 10. Known limits

- **Scope.** The dispatch covers four stages with a hard stop. Stages 1 and 2 were accepted. Stages 3 and 4 were not started (section 8a).
- **Check mode.** Stage results are host-mode runs by the reviewer seat. An isolated all-stage run on a fresh clone is noted in the submission, not claimed here.
- **Single point of failure.** The coordinator is the only seat that accepts stages. A message that lands during its failed turn is lost (section 7b).
- **Shared sign-in.** Seat accounts were also used by another session on the same machine. That broke two seats' sign-in once (section 7b).
- **One laptop.** Seats, the harness and Docker share one machine. A check that runs while a seat generates can fail on timing alone, so checks run one at a time.
- **One model family.** Every seat runs a Claude model, so the reviewer shares blind spots with the developers.
- **Hidden checks.** The shipped checks are a small share of each stage's tests. A green run is not proof of a finished stage.
- **Exposure score.** The held quarters are not in the package. The score is unknown until judging.
- **Platform.** The kickoff guide advises WSL2 on Windows for the Python steps. This run used Git Bash.
