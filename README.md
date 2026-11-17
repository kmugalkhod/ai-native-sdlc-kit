# AI-Native SDLC for Claude Code

A Claude Code plugin (`sdlc`) that runs Anthropic's *AI-Native SDLC Playbook* end to end:
**Plan → Design → Build → Test → Deploy → Maintain**, as a loop. Every stage commits an artifact the
next stage reads; skills carry policy; hooks are the deterministic gates; evals regression-test the
agent's config; control bands close the loop by writing the next `intent.md`.

![The loop running](docs/loop.gif)

```bash
claude plugin marketplace add kmugalkhod/ai-native-sdlc-kit && claude plugin install sdlc@ai-native-sdlc
```
Then in your app's git repo: `sdlc-hq` (added by `bash install.sh`). The board opens: pick the team, press **Start team**.
Or, in Claude Code: `/sdlc:loop <your idea>`.

![The AI-native SDLC loop](docs/loop-diagram.png)

## Install

**Quickest:** unzip, then inside the folder run `bash install.sh` (Windows PowerShell: `powershell -ExecutionPolicy Bypass -File install.ps1`) — or open Claude Code in the folder and say *"install this plugin"*. See INSTALL.md.

**Requirements:** Claude Code, git, Python 3.8+ (`python3`, or `python` on Windows Git Bash).
Optional: PyYAML (monitor), `gh` / `glab` (PR/MR steps).

### 1. Add the marketplace and install the plugin (once per machine)
```bash
claude plugin marketplace add kmugalkhod/ai-native-sdlc-kit && claude plugin install sdlc@ai-native-sdlc
```
If the repo is private, make sure `git clone https://github.com/kmugalkhod/ai-native-sdlc-kit` works for you first
(GitHub CLI login or a credential helper). Alternatives:
```bash
# from a local clone
git clone https://github.com/kmugalkhod/ai-native-sdlc-kit && claude plugin marketplace add "$PWD/ai-native-sdlc-kit" && claude plugin install sdlc@ai-native-sdlc
# try it for one session without installing
claude --plugin-dir ./ai-native-sdlc-kit/plugins/sdlc
```
Inside Claude Code you can also run `/plugin marketplace add kmugalkhod/ai-native-sdlc-kit` then `/plugin install sdlc@ai-native-sdlc`.

Check: start `claude` and type `/sdlc:` — the commands should be listed.
Update later: `claude plugin marketplace update ai-native-sdlc`.

### 2. Model access — pick one
The plugin and every script call the `claude` CLI, so they use whatever Claude Code is signed in with.

| Where | Claude subscription (Pro / Max / Team / Enterprise) | Claude API key | AWS Bedrock |
|---|---|---|---|
| Your machine (interactive + `pipeline.py` / `evals.py` / `monitor.py`) | `claude auth login` (or `/login`) — nothing else | `export ANTHROPIC_API_KEY=...` | `export CLAUDE_CODE_USE_BEDROCK=1 AWS_REGION=<region>` |
| GitHub Actions | `claude setup-token` locally → repo secret `CLAUDE_CODE_OAUTH_TOKEN` | secret `ANTHROPIC_API_KEY` | uncomment the Bedrock block in each workflow |
| GitLab CI | masked variable `CLAUDE_CODE_OAUTH_TOKEN` | masked variable `ANTHROPIC_API_KEY` | `CLAUDE_CODE_USE_BEDROCK=1`, `AWS_REGION` + runner role |

Notes:
- With a subscription, headless runs count against your plan's usage limits instead of API billing; the `cost $` the scripts print is an estimate.
- A subscription token belongs to the person who created it — fine for your own repos; use an API key for team-shared CI.
- Models are set per phase in `sdlc.yaml` (default `sonnet`, architect `opus`). On Bedrock-only Sonnet/Haiku setups set `architect: sonnet`.

### 3. Set up a repo (once per repo)
```bash
cd your-app-repo && claude
```
then run `/sdlc:init github` (or `gitlab` / `none`) and commit what it creates.

`none`, `github` or `gitlab` only decides whether init also adds CI files: `github` adds four GitHub Actions workflows
(AI review on every pull request, the loop run from the Actions tab, an hourly monitor, nightly agent evals), `gitlab`
the same as one GitLab CI file, `none` nothing. Everything else is the same. Run init again later to add CI.

### 4. Settings: one file, `sdlc.yaml`
Init creates `sdlc.yaml` in the project root, filled in with what it detected. It is the only file you need to edit:

```yaml
yolo: false            # true = no approval stops (pushes to main and production deploys still ask)

models:                # haiku | sonnet | opus, per phase
  spec: sonnet
  architect: opus
  plan: sonnet
  design: sonnet
  build: sonnet        # writing the code
  qa: sonnet           # testing in the browser
  review: sonnet       # reviewers, gates, triage, evals

team:
  developers: 2        # used by /sdlc:loop --team
  qa_agents: 1

ports:                 # give each copy of a project its own, to run several side by side
  board: 8765
  holdout: 8650
  qa: 8600

commands:
  setup: python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt
  test: .venv/bin/python -m pytest -q
  start: ".venv/bin/uvicorn app.main:app --port {port}"   # starts the app for QA
```

- **Three ways to change it**, all the same file: edit it by hand; use the board (YOLO switch, model sliders); or ask
  Claude in the chat ("use haiku for build", "switch YOLO on", "put the board on port 8766").
- Changes apply to the next stage or agent that starts.
- It is personal: init adds it to `.gitignore`, so your YOLO or model choice never changes a teammate's runs.
  The team's shared baseline stays in `.sdlc/config.json` (advanced options; human-owned).
- Agents working on their own (team members, helper agents) cannot change it; hooks block them.

## Quick start — one command

**From the board (simplest):**
```bash
cd my-app && sdlc-hq
```
The first time, it sets the repo up and the board opens on **Welcome**: lead, how many developers and QA agents
(and their models), Local or Docker Sandbox, and how much the team asks you — one screen, **Create team**. If
something is missing on your machine, a checklist shows it with the command that fixes it. Then **Start team**,
describe the feature, and watch. Anything waiting on you shows under **Needs you**; ⚙ changes the team later.

**After a run: the Report tab.** Was it worth it? Tasks done, cost (API prices), minutes, how much was right first
time, how often QA sent work back or an agent retried, and how often it needed you. Then cost by agent, time per task,
and the run's problems — escalations, QA fails, agents that stopped, tools blocked by permissions, the same failing
command repeated — each with what to change next time. In a terminal: `python3 .sdlc/bin/run_report.py` (`--json`).

**From the chat:**
```bash
mkdir my-app && cd my-app && claude
```
```text
/sdlc:loop todo app: add, list, mark done, delete todos. FastAPI + SQLite + simple HTML page
```
It sets the repo up if needed, then runs intent → spec → plan → build+test → review in the chat, asking you
**Accept / Change / Stop** at each gate and committing every artifact on its own branch. When it finishes it asks
for the next feature — that's the loop. Add `--auto` to let the gatekeeper agent take the spec/plan/review gates.

## Stage by stage (same thing, one command per stage)

```text
/sdlc:init gitlab            # scaffold: sdlc/changes, CLAUDE.md, REVIEW.md, .sdlc/ gates + CLI, evals, bands, CI
/sdlc:intent customers can't see claim status in the portal
                             # PO sets Status: accepted in intent.md, commits
/sdlc:spec claim-status      # requirements+design, policy skills applied, concerns flagged
                             # PO resolves concerns, sets Status: accepted
/sdlc:architect claim-status # new product / new component: ARCHITECTURE.md + Mermaid + ADRs + draw.io;
                             # a human approves (skipped when the architecture doesn't change)
/sdlc:plan claim-status      # plan mode: files, order, tests, risks → plan.md; engineer accepts
/sdlc:build claim-status     # implement + verify until green; plan.md kept in sync; verifier agent
/sdlc:review claim-status    # 3 parallel passes (bugs/security/compliance) → review.md
/sdlc:babysit                # take the PR/MR to green; code owner approves + merges
/sdlc:status --metrics       # where every change is + playbook indicators from git
```
Also: `/sdlc:bugfix` (failing-test-first + test lock), `/sdlc:triage` (incident → intent.md),
`/sdlc:learn` (repeat mistake → CLAUDE.md), `/sdlc:evals run|add`.

### Architecture (before the plan)
For a new product, or a change that adds a component, data store, queue, external service, public API or deployment
unit, the `architect` agent writes `sdlc/ARCHITECTURE.md` before anything is planned. It contains:
- context and a Mermaid diagram
- components, data, key flows and quality targets (latency, volume)
- security and configuration
- links to the decision records in `sdlc/adr/NNNN-*.md`, each with the options considered and when to revisit

`python .sdlc/bin/arch_export.py` turns the diagram into three files:
- `sdlc/architecture.svg` and `.png`: the picture you review, with a title, colour by role (users and external
  systems, services, background jobs, data stores, queues) and a legend
- `sdlc/architecture.drawio`: the same layout, editable in diagrams.net or the draw.io VS Code extension, with groups
  as containers

The layout uses Graphviz when it is installed (`winget install graphviz`), which gives the tidiest result; `doctor`
tells you when it is missing. Without it, the export uses a built-in layout. GitHub renders the Mermaid diagram as it
is. The architect agent runs on Opus.

A human always approves it, even with `--auto`. After that:
- `pipeline.py` escalates and `team.py prepare` refuses while it is `Status: proposed`.
- The planner and every developer build within it.
- The gatekeeper and the compliance reviewer flag a plan or diff that adds something the architecture doesn't have.

Small changes skip the step.

Team runs (`/sdlc:team`, `team.py run`) do the same. Before the first plan of a change, the architect runs and the
team waits for you. In Agent Teams mode the lead asks you; in background mode the run waits until you decide:
- approve: `python .sdlc/bin/team.py architecture-approve <change> "note"`
- ask for changes: `python .sdlc/bin/team.py architecture-changes <change> "what to change"`

Set `team.architect.mode` to `off` to skip the architect, and `team.models.architect` to choose its model (default
`opus`).

## Playbook → kit

| Stage / play | Kit |
|---|---|
| 1 Plan · capture intent.md | `/sdlc:intent`, `.sdlc/templates/intent.md`, `sdlc.py new` |
| 2 Design · requirements & design | `/sdlc:spec` — loads every relevant policy skill, `- [ ]` flagged concerns |
| 3 Build · plan mode | `/sdlc:plan` → `plan.md` (no source edits until accepted) |
| 3 Build · auto mode / CLAUDE.md / skills | `/sdlc:build`, CLAUDE.md template, `/sdlc:learn`, `sdlc-artifacts` skill, `examples/skills/api-security` |
| 3 Build · hooks as guardrails | protected paths, secret scan, formatter/lint-on-edit, governance files locked |
| 3 Build · parallel sessions & subagents | `claude --worktree <name>` per task; agents `researcher`, `verifier`, `simplifier` |
| 4 Test · feedback loop | `sdlc.py verify`, CLAUDE.md "Verifying your work", `/sdlc:bugfix` + **fix mode** (test edits blocked) |
| 4 Test · continuous evals | `evals.py` (worktree per case, tests *uncommitted* config), `agent-evals.yml` / GitLab `sdlc:evals` |
| 5 Deploy · AI in PR review | `/sdlc:review` (3 reviewer agents), `REVIEW.md`, `claude-review.yml` (+ `@claude` fixes), GitLab `sdlc:review`, `/sdlc:babysit` |
| 5 Deploy · hooks as approval gates | production gate (needs `approve-release` by a human), no push to protected branches, audit log |
| 5 Deploy · CI/CD | `pipeline.py`, `sdlc-loop.yml`, GitLab `sdlc:loop`; `examples/managed-settings.json` |
| 6 Maintain · closing the loop | `monitor.py` + `bands.yaml` (Western Electric rules, tiers log/diagnose/propose, cooldown) → `/sdlc:triage` → intent.md |
| 6 Maintain · gates between stages | `gatekeeper` agent + deterministic checks; `ESCALATION.md` hands off to a human |
| Measure | `sdlc.py metrics`: intent→spec h, spec→plan h, rework after plan, survival rate |

## Agent team — Epic → Stories → Tasks, developers + QA, live kanban  *(beta)*

![Live team board](docs/team-board.png)

> **Beta.** The single-agent loop (`/sdlc:loop`) is the stable path. The agent team is new: it is tested with real
> Claude teammates on small projects and in CI on Linux, macOS and Windows, but not yet on many real codebases.
> Report what breaks.

```text
/sdlc:team <change>            # or: /sdlc:loop <idea> --team
```

**Fast mode — Claude Code Agent Teams (recommended).** Enable once in `~/.claude/settings.json`:
`{"env": {"CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS": "1"}}`. Your Claude Code window becomes the **team lead** and
runs persistent teammates — `dev-1`, `dev-2`, `qa-1`, `designer` — that start once and keep their context for the
whole run. You watch and talk to each of them in the agent panel.

1. **Plan** — `breakdown.json`: one Epic, Stories, small file-disjoint Tasks with dependencies, acceptance
   criteria and a QA note; on the board and, if configured, in **Jira** or **Linear**.
2. **Prepare** — `team.py prepare` creates one git worktree per teammate, installs dependencies in all of them in
   parallel, and recovers anything an earlier session left behind.
3. **Assign by story** — `team.py next` (deterministic, < 1 s) hands each free developer a whole story — its ready
   tasks, in order, on one branch. The lead only relays the assignment; teammates never wait for bookkeeping.
4. **Develop** — in its own worktree: implement, test only what changed while working, one full verify at the
   end, commit, `board.py submit`. Scaffolding comes from generators.
5. **QA by story** — when a story is handed over, the lead starts the app on a free port and a QA teammate checks
   every acceptance criterion (API + one real-browser pass), adds tests, and gives a verdict per task. A failure
   goes back to the same developer — who still has the context. Pure setup tasks (`"qa": "none"`) are verified by
   the lead instead of a QA run. **A PASS needs proof:** `qa-pass <key> "..." --evidence <file> ...` must cite files
   written during that check (a saved curl response, a test log, a screenshot); the board refuses a PASS without
   fresh proof and keeps a hashed copy in `.sdlc/state/evidence/<key>/`.
6. **Merge by story** — a fully passed story merges into `team/<change>` in one go; conflicts go back to the
   developer. `team.py wrap` runs the full verify on the team branch and commits `team-report.md`. Nothing is pushed
   to main.

Blocked teammates get help from an idle one; repeated trouble escalates to you (*Resume with guidance* on the board,
or `board.py resume`). Design approval and resume are human-only: teammates act on the board as
`board.py --as <name>`, and a named agent can never approve.

A real run (4 tasks, 2 developers + QA, Sonnet teammates): planned → built → QA'd → merged in about 3 minutes,
integration verify green.

**Background mode** (Agent Teams off): `team.py run` starts a separate headless Claude per task — works unattended,
but slower (every task starts cold).

```bash
python3 .sdlc/bin/board_server.py                 # live board: http://127.0.0.1:8765
python3 .sdlc/bin/team.py plan <change>           # breakdown only
python3 .sdlc/bin/team.py prepare <change>        # agent-teams mode: worktrees + first assignments (JSON)
python3 .sdlc/bin/team.py next <change> --done dev-1   # next assignments after a teammate finished
python3 .sdlc/bin/team.py wrap <change>           # final verify + team report
python3 .sdlc/bin/team.py allow                   # pre-approve teammates' commands (push stays denied)
python3 .sdlc/bin/team.py run <change> --developers 3 --qa 1   # background mode
python3 .sdlc/bin/team.py status
```

Commands in `.sdlc/config.json` are made portable at run time: `npm --prefix DIR install` runs inside `DIR`, and
`.venv/bin/…` becomes `.venv\Scripts\…` on Windows — no per-OS config.

**Sandbox mode (`team.mode: sandbox` in sdlc.yaml, or the board's setup).** Each developer and QA teammate runs in
its own [Docker Sandbox](https://docs.docker.com/ai/sandboxes/) — a small VM with its own clone of the repo — so it
works with no permission prompts and cannot touch the rest of the machine. Needs `sbx` (macOS 14+ on Apple silicon,
Windows 11, Ubuntu 24.04+), `sbx login` and `sbx policy init balanced` once. The lead, the board, the integration
branch and every merge stay on this machine:
- before a run, the agent's worktree here (its branch) goes into its sandbox's clone; after the run, the sandbox's
  commits come back into that worktree (`git fetch sandbox-<name>`), so merges and QA work as in local mode;
- `board.py` in the VM sends its commands to the board server's **agent port** (`team.sandbox.agent_port`, with a
  per-project token). The board's own port — approvals, settings, Start — is never opened to sandboxes;
- QA apps the lead starts and the design preview are reached at `host.docker.internal:<port>`;
- a sandbox asking for a site its policy blocks shows up in the board's **Needs you** inbox: Allow or Keep blocked.

Runs in Background mode only (`team.py run`); the helper and designer stay on this machine (`team.sandbox.roles`).
`python3 .sdlc/bin/sandbox.py status` lists the sandboxes; `sandbox.py rm` removes them.

**Designer (UI changes only).** When any task changes what users see, the breakdown adds **D-1 Design**. A
designer agent, in its own worktree, uses the [impeccable](https://impeccable.style) skill:
- *greenfield* (no UI yet): `init` → PRODUCT.md, a new direction → **DESIGN.md**, `shape` each screen;
- *brownfield* (existing UI or DESIGN.md): the existing look is the standard — `document` generates DESIGN.md
  from the code if it's missing, and new screens reuse its tokens; no redesign.

It delivers `<change>/design/mockup.html` (every screen and state, desktop + mobile) and `design-notes.md`.
The board shows **Approve / Request changes**; only UI tasks wait, backend work continues. After approval the
design is merged, developers build to the mockup and QA compares the page against it. Backend-only changes skip
the designer. Install impeccable once: `/plugin marketplace add pbakaus/impeccable` then
`/plugin install impeccable@impeccable`. Without the team, run `/sdlc:design <change>` (also part of `/sdlc:loop`).

**The board page:** kanban (To Do · In Progress · Blocked · In QA · Done) with live "who is doing what" on each
card, epic/story/task tree with progress, search across everything, filters by story and agent, task detail with
full history, the team's chat and activity feed, and a box to message the agents.

**The Review tab** (same page, badge = what waits for you): every document the team wrote for the change —
architecture, ADRs, intent, spec, plan, designs, escalations — rendered on the left with its git versions (lines a
version added are highlighted), and a chat on the right with the agent that wrote it. Select text to quote it in a
question. The agent answers in its own resumed session (the architect on Opus). While the architecture is still
proposed, the architect can revise it from the chat; accepted documents are questions only. The **Approve / Request
changes / Resume** buttons there run the same commands as above (`architecture-approve`, `design-approve`,
`resume`), so the running team picks the decision up. Clicking a waiting card, the "needs you" pill or a banner opens
it. Everything agents write is shown as escaped text: no agent can put script on the page.

**The board is the control room for the whole run.** `/sdlc:loop` starts it in step 0, so a new run is visible
from its intent, long before any plan:
- **Stages** across the top — Intent · Spec · Architecture · Plan · Design · Build · QA · Review · Done — each done,
  in progress, skipped, or *waiting for you* (click it to open that document in Review).
- **One approval point.** Every gate (intent, spec, architecture, plan, design, escalations, review) waits in
  `gate.py ask`; you answer once — Approve / Request changes / Stop in the Review tab, or in the chat (the session
  records it with `gate.py decide`). Whichever comes first ends the wait; nothing asks twice.
- **YOLO** switch (top right): no approvals are asked from then on, including what is waiting right now — the
  architecture and designs are approved, a stuck task goes back to the team once with a "decide yourself" note.
  Pushes to main and production deploys keep their own human gates. Only the person switches it (the board,
  `yolo:` in `sdlc.yaml`, or by asking Claude in the chat); agents working on their own are blocked from it.
- **Models per phase** (the sliders icon): Intent & spec, Architecture, Plan, Design, Build, QA, Review & gates —
  each `haiku` / `sonnet` / `opus` (the list is `model_choices` in config), or "all phases" in one click. Written to
  `models:` in `sdlc.yaml`; new agent runs pick it up at once. Every phase follows it: in single-agent mode, a phase
  whose model differs from the chat session's runs in a helper agent on that model.
- **Runs** picker: the live run and every earlier one. A finished run's board is saved to
  `.sdlc/state/history/<change>.json` when the board moves on (a finished board is archived automatically when the
  next change is planned), and stays readable there.

**Advanced team options** (`.sdlc/config.json`, human-owned; YOLO, models, team size, ports and commands are in `sdlc.yaml`):

```json
"team": {
  "developers": 2, "qa_agents": 1,
  "models": {"planner": "sonnet", "developer": "sonnet", "qa": "sonnet", "helper": "sonnet"},
  "max_qa_rounds": 3, "max_help_rounds": 2,
  "qa": {"start_cmd": ".venv/bin/uvicorn app.main:app --port {port}", "browser": "playwright-mcp"}
},
"tracker": {
  "type": "internal",                      // or "jira" / "linear"
  "jira":   {"base_url": "https://you.atlassian.net", "project_key": "PROJ"},
  "linear": {"team_key": "ENG", "epic_as": "project"}
}
```

| Tracker | Credentials (env) | Agents' MCP |
|---|---|---|
| internal | none | — |
| Jira | `JIRA_BASE_URL`, `JIRA_EMAIL`, `JIRA_API_TOKEN` | Atlassian Rovo MCP (`mcp.atlassian.com/v1/mcp`); API-token auth must be enabled by your Atlassian org admin |
| Linear | `LINEAR_API_KEY` | Linear MCP (`mcp.linear.app/mcp`) with the same key |

Sync is **hybrid**: the lead mirrors the board into Jira/Linear through their APIs (create, agent labels such as
`agent-dev-1`, status transitions by name, hand-off/QA/merge comments). Agents use the tracker's MCP to read
tickets and comment. Status names are configurable (`tracker.jira.transitions`, `tracker.linear.states`).
Agents aren't Jira/Linear users, so the assignee is a label; set `assignee_account_id` / `assignee_id` to also
assign a real (bot) account.

**Cost:** each teammate is its own Claude session, so 2 developers + 1 QA is roughly 3× the usage of one session
while they work in parallel. On a Pro plan start with `--developers 1`.

**Tests** (`.github/workflows/test.yml`, Linux · macOS · Windows): `tests/test_teamlead.py` drives a whole team run
with scripted teammates — story batching, design gate, a QA failure, a blocked task, a session crash and restart;
`tests/test_portable.py` runs the config commands for real (npm + venv); `tests/test_trackers.py` the Jira/Linear sync.

## Dependencies

The loop installs packages itself, through one command you control: `verify.setup` in `.sdlc/config.json`
(e.g. `python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt`, `npm ci`, `uv sync`).
The plan lists new packages under **Dependencies**; the build adds them to the manifest and runs
`sdlc.py verify`, which runs setup → build → test → lint. Ad-hoc `pip install` is not needed in headless runs;
to allow more commands there, add them to `pipeline.allowed_bash` (e.g. `"npx prisma generate"`).

## Governance model

- **Human-owned files**: `.sdlc/config.json`, `.sdlc/state/`, `.sdlc/bin/`, `.sdlc/audit.jsonl` — hooks block the agent from editing them (Edit/Write *and* shell). `protected_paths` default also covers `.claude/settings.json` and `REVIEW.md`.
- **Human-only actions** need an interactive terminal (the agent's Bash tool can't do them):
  - `python3 .sdlc/bin/sdlc.py fix-mode off`
  - `python3 .sdlc/bin/sdlc.py approve-release CHG-1234` (TTL from config; or launch with `RELEASE_APPROVAL=...`)
- **Production gate**: commands matching `prod_gate.patterns` are blocked without an approval (`mode: "ask"` prompts instead).
- **No direct push** to `protected_branches`; everything arrives as a PR/MR.
- **Audit**: every block/ask/allow-with-approval, gate verdict, fix-mode and release event → `.sdlc/audit.jsonl` (local; git history is the durable trail).
- All hooks are no-ops in repos without `.sdlc/config.json`, so installing the plugin globally is safe.

## Headless loop

The whole thing as one long-running command (Ctrl+C to stop):
```bash
python3 .sdlc/bin/loop.py                         # every 5 min: monitor → accepted intents → pipeline → repeat
python3 .sdlc/bin/loop.py --interval 120 --pr     # open a PR/MR per finished change
python3 .sdlc/bin/loop.py --auto-accept-intent    # fully autonomous demo: also accepts draft intents
python3 .sdlc/bin/loop.py --once                  # single tick for cron/CI
python3 .sdlc/bin/loop.py --retry <change>        # re-run a change after you fixed its ESCALATION.md
```
While it runs you just drop ideas in with `/sdlc:intent` (or `sdlc.py new`) and accept them; each one is picked up on the next tick and built on its own branch `sdlc/<change>`.

Individual pieces:
```bash
python3 .sdlc/bin/pipeline.py claim-status --to plan          # spec → gate → plan → gate, commits on sdlc/<change>
python3 .sdlc/bin/pipeline.py claim-status --from build --pr  # build → verify/fix ×3 → review/fix → PR/MR
python3 .sdlc/bin/pipeline.py claim-status --dry-run
python3 .sdlc/bin/monitor.py --dry-run                         # sample band breaches on first run
python3 .sdlc/bin/evals.py --case verify-before-done
```
Exit code 3 = escalated (see `ESCALATION.md`). The intent must already be accepted by a human; nothing passes the production gate.

### Merge decisions: facts first, then the agent's confidence

After review, the agent writes `assessment.json`: is it confident it built what the intent asks, which assumptions
it made, and why not if it isn't. `merge_gate.py` then decides, per change:

- **Hard limits (facts):** the exact commit is verified (the log is kept as evidence), it merges without conflicts,
  no Important review finding is open, no protected or governance path is touched (`.sdlc/config.json`,
  `.claude/settings.json`, CI files, `CLAUDE.md` …). Any one of them hands the change to a human.
- **Confidence:** "not confident", or no assessment at all, always goes to a human.

`pipeline.merge_mode` in `.sdlc/config.json` (or `loop.py --merge-mode`):

| mode | what happens |
|---|---|
| `off` | nothing evaluated: the branch / PR waits for you, as before |
| `trial` *(default)* | every decision is evaluated and recorded (`would merge` / `would hand over`), nothing is merged |
| `auto` | a change that clears everything is merged; main is verified right after, and the merge is reverted if it turns red |

Run on `trial` for a while, read the decisions (`python3 .sdlc/bin/merge_gate.py show`), then switch to `auto`.
With `--pr`, auto mode merges through the PR (`gh pr merge --match-head-commit`, or `glab`), so the merge is pinned to
the verified commit.

### Proving the checks: hidden holdouts, deliberate bugs, check depth

- **Hidden holdout scenarios.** Before the spec is written, the `holdout-writer` agent writes 3–6 scenarios from
  `intent.md` alone into `sdlc/holdout/<change>.md`: an exam no builder sees. The hooks refuse every other agent
  any Read, Grep, Glob, write or shell command that would show them (git output is checked first), `.ignore` keeps
  ripgrep out, and any scenario text that still shows up in a tool's output is counted. Before a merge, the
  `holdout-verifier` runs them against the running app (`holdout.start_cmd`, else `team.qa.start_cmd`) and returns
  only a verdict and what a user saw. A failed scenario — or one a builder has seen — hands the change over.
- **Deliberate bugs** (`sdlc/defects.json`, human-owned): `python3 .sdlc/bin/mutate.py` injects each one, runs
  `verify.test` and restores the file. Every one must turn the tests red; one that **ESCAPED** is a kind of bug that
  could merge unnoticed.
- **Check depth.** `light` (docs, config, internal), `normal`, `deep` (auth, permissions, money, personal data,
  migrations — or `Check: deep` in `intent.md`). Light skips holdouts; deep also runs the deliberate bugs before a
  merge. In team mode the planner sets `"check"` per task, and QA's instructions and time budget follow it.
- **Mission.** `sdlc/MISSION.md` (human-owned) says what the product is and what it must **never** become. The spec
  flags and the gatekeeper escalates a request that drifts outside it.

### Running for days

| | command | what it does |
|---|---|---|
| **Timer** | `schedule.py install [--every 5] --apply` | systemd user timer (Linux), launchd (macOS) or Task Scheduler (Windows) running `schedule.py fire`: one `loop.py --once` tick, the manager when it's due. Secrets in `~/.sdlc-env`. `halt` / `unhalt` stop and allow ticks. A tick never overlaps the previous one. |
| **Parallel** | `loop.py --parallel 3` | several changes at once, each in its own worktree and branch, claimed so no two runners take the same change; merges into main stay one at a time under a lock. |
| **Manager** | `manager.py --fix` | every few hours: loop not running, crashed runs (retried once, then reported), what waits for you, nothing merged for hours, a failed revert, stuck teammates, stale locks. |
| **Supervisor** | `supervisor.py` (also inside `team.py watch`) | reads every teammate's live session: the same command failing 3×, the same file read 4×, tooling fights, "done but never told the lead", no activity. `team.supervisor.mode`: `trial` (default, notes on the board what it would say) or `act` (the lead relays it). `team.supervisor.model: "haiku"` lets a model write the hint. |
| **Phone** | `notify.py serve` | Telegram messages with buttons — Approve / Request changes (a design), Answer (an escalated task: your reply resumes it), Merge anyway (a handed-over change: only the agent's doubt is overruled, hard limits still apply) — and Slack alerts. Only your chat is obeyed. Secrets in env vars only. |
| **Reply on the issue** | Jira / Linear sync | an escalated task posts its question on the issue; your reply there resumes it with that guidance. |
| **Cost** | live board, `cost_report.py` | API-equivalent cost of the run in the header, per teammate and on every card, from Claude Code's own session records — also on a subscription. |

### doctor

`python3 .sdlc/bin/doctor.py` checks the setup before a run: git and its identity, the config, the tools your verify
commands need, the kit scripts, ignored folders, the `claude` CLI, Agent Teams, teammate permissions, stale git locks
(left by a crash or power cut), stale worktrees, the board database, the working tree and disk space. Each problem
comes with its fix; `--fix` does the safe ones. `loop.py` runs it first and refuses to start on a real problem.

## Models

Per-phase models live in `sdlc.yaml → models` (defaults `sonnet`, architect `opus`; researcher agent `haiku`). Works on a Claude subscription, the Claude API, or Bedrock with only Sonnet + Haiku. Switching a stage to `opus` is config only — no code change. Auth setup: see Install step 2.

## Layout

```
.claude-plugin/marketplace.json
plugins/sdlc/
  .claude-plugin/plugin.json
  skills/      init loop intent spec architect design plan build bugfix review babysit triage status learn evals team board sdlc-artifacts
  agents/      researcher verifier simplifier bug-reviewer security-reviewer compliance-reviewer gatekeeper designer architect
               developer qa holdout-writer holdout-verifier
  hooks/       hooks.json run.sh
  scripts/     sdlc_core.py sdlc_hooks.py sdlc.py pipeline.py loop.py evals.py monitor.py init.py
               team.py board.py board_server.py review.py trackers.py arch_export.py merge_gate.py doctor.py ...
  templates/   CLAUDE.md REVIEW.md .sdlc/ sdlc/ evals/ .claude/ .github/ .gitlab/ examples/
```

Windows: hooks run through `bash` (Git Bash) and find `python3` or `python`.
