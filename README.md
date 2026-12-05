# JobAgent

**The job search that runs itself.** JobAgent is a desktop app for students of any major. It finds the
roles you want across job boards and employers' own career sites, ranks every posting against your
background, and fills in and submits applications in the background, with a resume and cover letter
tailored to each role. It asks you only when a question genuinely needs you, so you can keep studying,
working and living your life while it applies.

## How it fits together

| Directory  | What it is |
|------------|------------|
| [`engine/`](engine/)   | The local engine and dashboard (Python, FastAPI): discovery, eligibility and fit ranking, the application queue, and **Setup**, which turns a student's major, target roles, industries and places into their search. |
| [`agent/`](agent/)     | The application agent (Node, Playwright) that fills in employer application forms. |
| [`desktop/`](desktop/) | The desktop app (Electron, macOS and Windows): runs the engine quietly in the background with a tray icon, launch at login and notifications. |
| [`backend/`](backend/) | Optional hosted service (accounts, Stripe, an AI gateway). **Not used by the app:** each student connects their own AI subscription instead. |

```
 desktop app ──starts──▶ engine (localhost) ──runs──▶ application agent (browser)
                              │                               │
                              └─ model calls ─▶ the student's own Claude / Codex / agy CLI,
                                                signed in to their subscription
```

**Bring your own AI.** Setup's "Your AI" card signs the student in to the subscription they already pay for
(Claude, ChatGPT/Codex or Google/Antigravity) through that tool's own browser login. JobAgent never sees the
password or token, strips stray API keys from every model call, and moves to another connected AI when a plan
runs out. Install at least one of the tools first (links shown in Setup).

Everything a student enters stays on their computer: profile and search in a per-user folder, and
secrets (employer-site password, Gmail token, the chosen AI) in the operating system's credential store.

See [PRIVACY.md](PRIVACY.md) for exactly which accounts JobAgent connects to (yours only) and where each credential lives.

## Run it locally

```bash
# engine + dashboard (a fresh install opens Setup)
cd engine && python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]"
JOBAGENT_HOME=~/JobAgentDev .venv/bin/jobagent serve

# application agent
cd agent && npm ci && npx playwright install chromium

# desktop app
cd desktop && npm ci && npm start
```

## Tests

Each part has its own suite (`python -m pytest -q` in `engine/` and `backend/`, `npm test` in `agent/` and
`desktop/`); `.github/workflows/ci.yml` runs them all on every push.

## Status

Working: Setup for any major, the generated search, ranking with location and dream-company preferences,
the application agent, sign-in with the student's own AI subscription, and the desktop shell.
Next: bundling Python and the agent into signed installers, moving the agent's private folder into the
per-user data folder, employer packs for more industries, and a private beta.

Copyright © 2026 JobAgent. All rights reserved.
