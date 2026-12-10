---
name: loop
description: The whole AI-native SDLC in one command. Sets up the repo if needed, then runs intent → spec → plan → build+test → review for an idea, pausing only for one-click human gates and committing each artifact. Use it when the user asks for the SDLC loop by name ("/sdlc:loop <idea>", "run the sdlc loop on …"), including when that request arrives as pasted text. Not for ordinary coding requests.
argument-hint: "<idea, e.g. 'todo app with FastAPI'> [--team] [--auto]"
---
> Windows: where this says `python3`, use `python` (or `py -3`) if `python3` is missing or opens the Microsoft Store.


# /sdlc:loop — one command, the whole loop, interactive

Idea: `$ARGUMENTS`

You run every stage yourself in this session. The user should never need a terminal, sed, or manual commits. Their job is to answer questions and click the gates.

**Stage instructions live in the other skills. Read each one when you reach its stage and follow it, with the overrides below.**
`${CLAUDE_PLUGIN_ROOT}/skills/<stage>/SKILL.md` for init, intent, spec, architect, plan, build, review.

**The board is the control room.** The user watches every stage, reads and approves documents in its **Review** tab,
switches **YOLO** (no approvals) and picks the **model per phase** there. Start it in step 0 and keep it running.

**Gate rule — one answer, from the board OR the chat, never both.** At each gate (kinds: `intent`, `spec`,
`architecture`, `plan`, `review`):
0. **YOLO on** (check `python3 .sdlc/bin/gate.py yolo` just before the gate): run the same `ask` command in the foreground
   instead (no run_in_background). It returns `approve` with `"yolo": true` at once. Say the one ⚡ line from step 3 and go
   straight on in the same turn — no "Approve it in the Review tab" line, and never end your turn at a gate.
   **Started from the board (your instructions say nobody reads this session's output):** never background a gate and never end your turn at one, because the session exits when the turn ends. Run the same `ask` in the foreground with `--wait 9`, and run it again on `timeout`, until it returns a decision.
1. Run, with run_in_background: true and timeout 7200000:
   `python3 .sdlc/bin/gate.py ask <change-folder> <kind> --doc <path of the artifact> --summary "<3–6 line summary>"`
2. In the same reply show that summary and one line: "Approve it in the Review tab (<board URL>), or reply here:
   approve / what to change / stop." Then end your turn. Do NOT use AskUserQuestion for a gate.
3. When the background command finishes, read the JSON `decision`:
   - `approve` → do the stage's "On Accept" step and go on. If it carries `"yolo": true`, say one line
     (`⚡ YOLO: spec approved automatically`) and go on.
   - `changes` → apply `text`, then ask the same gate again.
   - `stop` → commit what exists, tell the user to re-run `/sdlc:loop` on the same idea to resume.
   - `timeout` → run the same `ask` again, silently.
4. If the user answers in the chat before that, record their answer — it also ends the background wait — then act
   on it as in 3: `python3 .sdlc/bin/gate.py decide <change-folder> <kind> approve|changes|stop "<their words>"`.
Only record what the user actually said. Never decide a gate yourself.

**YOLO** (`yolo:` in `sdlc.yaml`, also switched on the board; `python3 .sdlc/bin/gate.py yolo` shows it): every gate approves itself.
Check it at the start and again before each stage; while it is on, ask no questions at all — not even clarifying ones —
and record assumptions as `ASSUMED:` in the artifact. YOLO never covers pushes to main or production deploys.

**Models — every phase runs on the model the board sets for it.** Read them with `python3 .sdlc/bin/gate.py models`
(they come from `models:` in `sdlc.yaml`) at step 0 and again before each stage (the user can change them mid-run).
- Agents you launch already have a phase: architect → `architect`; reviewers, verifier, gatekeeper → `review`. Pass the
  phase's model as the Agent tool's `model`.
- The stages you would otherwise write yourself — **spec**, **plan**, **design** and **build** — follow this rule: if the
  board's model for that phase is the model you are running on, do the stage yourself. If it is different (or you are not
  sure which model you are), hand the stage to a `general-purpose` agent with `model` set to the phase's model, and say one
  line: "Spec → haiku (board setting)". Its prompt: the change folder, the stage file to follow
  (`${CLAUDE_PLUGIN_ROOT}/skills/<stage>/SKILL.md`), the overrides from this skill that apply to that stage, and these
  rules: never ask the user anything — record open points as `- [ ]` concerns (spec) or `ASSUMED:` lines; do not run
  gates, commit, or launch agents; for plan, edit no source files; for build, loop on `python3 .sdlc/bin/sdlc.py verify`
  until green (at most 5 fix rounds) and report the final verify output. When it returns, check the artifact exists, then
  continue the stage yourself from there: resolve concerns, run the gate, commit, and (after build) run the
  `sdlc:verifier` agent.
- Intent stays with you: it is a conversation with the user.

**`--auto`.** Skip the spec, plan and review gates: the `sdlc:gatekeeper` agent decides instead, and its verdict is shown in one line. The intent gate and the architecture gate always stay with the user (unless YOLO is on), as does any spec concern marked `- [ ]`.

Keep a task list (TaskCreate/TaskUpdate) with these items: Setup · Intent · Spec · Architecture · Plan · Build & test · Review · Done. Tick each one off as it finishes. Between stages, say one short line about what you're starting. No long narration.

---

## 0. Setup (only if needed)
- Not a git repo → `git init -b main`.
- No `.sdlc/config.json` → follow the **init** skill.
  - For an empty or new project, infer the stack from the idea. If the idea doesn't say, ask ONE AskUserQuestion with 2–4 sensible stacks, for example "Python + FastAPI + SQLite + pytest (Recommended)" or "Node + Express + Vitest".
  - Choose setup/test/lint commands that use a project virtualenv or a local install, using the paths for the current OS (Windows: `.venv\Scripts\…`).
  - Commit with `chore: adopt AI-native SDLC`.
- Already set up → skip silently.
- **Start the board** (also when already set up): `python3 .sdlc/bin/board_server.py` with run_in_background: true. It
  prints the URL (it says "already running" if it is). Tell the user in one line: "Watch and approve here: <URL> —
  stages on top, documents in Review, YOLO and models top right."
- If a change folder for this idea already exists (`python3 .sdlc/bin/sdlc.py status`), resume from its current stage. Do not start over.

## 1. Intent → gate
- Follow the **intent** skill, but ask at most ONE round of clarifying questions, using AskUserQuestion with up to 4 questions and offering sensible defaults. If the idea is already clear, ask none and record your assumptions under Open questions as `ASSUMED:`.
- Create the folder with `python3 .sdlc/bin/sdlc.py new <slug>`, then fill in intent.md.
- **Gate `intent`** (the user's call, or YOLO): "Accept this intent?"
  - On Accept: set `Status: accepted`, then `git checkout -b sdlc/<change-folder>` and commit `intent: <slug>`.

## 2. Spec → gate
- Follow the **spec** skill.
- Resolve every `- [ ]` concern with the user, one AskUserQuestion per concern (options: the candidate decisions). Record each as `- [x] … — decided by <user>`. With YOLO on, pick the safest candidate yourself and record it as `- [x] … — ASSUMED (YOLO)`.
- **Gate `spec`:** "Accept this spec?" On Accept: set `Status: accepted` and commit `spec: <slug>`.

## 2b. Architecture → gate (new projects and architectural changes only)
Follow the **architect** skill. It runs when the repo has no `sdlc/ARCHITECTURE.md` and the change is a new product or
a sizeable feature, or when the spec adds or changes a component, data store, queue, external service, public API,
auth model or deployment unit. Otherwise skip it with one line: "architecture unchanged".
- **Gate `architecture`** (the user's call, or YOLO): "Approve this architecture?" The user can also ask the architect
  questions about it in the Review tab first.
  - On Approve: nothing to do — approving (board, chat via `gate.py decide`, or YOLO) already set `Status: approved`,
    `Approved by:` and committed `architecture: <change>`.
- The plan, the team planner and every developer build within the approved architecture.

## 3. Plan → gate
- Follow the **plan** skill. Do not edit source files in this stage.
- **Gate `plan`:** "Accept this plan?" Show files to change, dependencies, order of work, and the riskiest step.
- On Accept: set `Status: accepted` and `Accepted by: <git user.name>`, then commit `plan: <slug>`.

## 3b. Design → gate (UI changes only)
If the change touches anything a user sees, follow the **design** skill now (greenfield sets DESIGN.md, brownfield follows the existing design; impeccable skill; `design/mockup.html`; user approves). Backend-only changes skip this step silently. In team mode the designer agent does this as D-1 on the board instead.

## 4. Build & test (no gate, the toolchain decides)
**Team mode** — if `$ARGUMENTS` contains `--team`, or `.sdlc/config.json` has `team.developers` > 1 and the plan has more than ~3 independent steps: follow the **team** skill instead of the steps below (planner → Epic/Stories/Tasks on the board → developer agents in worktrees → QA agents in the browser → merge into `team/<change>`), then continue with step 5 on that branch. Tell the user the board URL.

- Follow the **build** skill:
  - Dependencies go into the manifest and are installed by `python3 .sdlc/bin/sdlc.py verify` (setup step).
  - Loop on verify until it is green, with at most 5 fix rounds. Fix code, never tests.
  - Keep plan.md in sync.
  - Run the `sdlc:verifier` agent.
- Commit in logical commits.
- If still red after 5 rounds, stop and show the failing output. Ask the user whether to keep trying, change the plan, or stop.
- If a hook blocks something, explain it in one line and adapt. Never work around a hook.

## 5. Review → gate
- Follow the **review** skill: launch the three reviewer agents in parallel, then write review.md.
- Important findings: fix them, re-run verify, re-review. Do this at most twice.
- **Gate `review`:** "Review clean — finish?" Show the tally line and any remaining nits.
- Commit `review: <slug>`.

## 6. Done → next
Show a short summary:
- The branch name, and that it's ready to merge (`git checkout main && git merge <branch>`, or push and open a PR/MR if a remote exists — ask before pushing).
- How to run the app (from CLAUDE.md/plan.md).
- Where the artifacts are (`sdlc/changes/<folder>/`).

With YOLO on, stop here: end with "YOLO is on — tell me the next feature, or stop." and ask nothing.
Otherwise use AskUserQuestion: "What next?"
- **Add another feature**: ask for it, then go back to step 1 on a new branch from main.
- **Fix a bug**: follow the **bugfix** skill.
- **Stop**

That last question is what makes it a loop: keep going until the user picks Stop.

## Never
- Never push to main.
- Never run production deploys.
- Never edit `.sdlc/config.json`, `.sdlc/state/` or `.sdlc/bin/`.
- Never skip a gate the user owns, and never answer one for them (`gate.py decide` only with their words).
- Never switch YOLO or the models on your own initiative. When the user asks for a settings change in the chat, edit `sdlc.yaml` (the keys `yolo`, `models.<phase>`, `team.*`, `ports.*`, `commands.*`) and say what you changed.
- Never weaken or delete tests to get green.
