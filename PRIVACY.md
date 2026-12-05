# What JobAgent connects to, and whose credentials it uses

JobAgent only ever uses **your** accounts. Nothing in this project, and nobody who built it, supplies an AI key,
a Google token, a mailbox or a password on your behalf. There is no shared login and no hosted AI service.

| Connection | Whose | How it is made | Where it is kept |
|------------|-------|----------------|------------------|
| **Your AI** (Claude, ChatGPT/Codex, or Google/agy) | Your own subscription | Setup opens that tool's own sign-in in your browser. JobAgent never sees your password or token. | The AI tool keeps its own login. JobAgent stores only which one you chose. |
| **Your Gmail** (optional) | Your own Google account, through your own Google Cloud project | Setup walks you through creating a "Desktop app" OAuth client (about five minutes, once) and saving its ID and secret; Connect Gmail then runs Google's sign-in with it and asks for **read-only** access (`gmail.readonly`): JobAgent can read mail, never send, delete or label. | A refresh token in your operating system's credential store (and a `private/gmail-token.json` for the application agent, readable only by you). |
| **Employer-site login** | Yours | The email you gave in Setup is the username; you choose one password. JobAgent creates the accounts employers require. | Your credential store (macOS Keychain, Windows Credential Manager, Linux Secret Service). If the machine has none, a `secrets.json` in your data folder, readable only by you. |
| **Job boards** (Indeed, LinkedIn, Handshake) | Public search, plus your own signed-in browser profile for Handshake | Read-only searches. | Browser profile on your computer. |

What JobAgent does to protect that:

- API keys and gateway settings in your environment (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_BASE_URL`, ...)
  are removed before any AI tool runs, so a run can never bill an API account by accident or reach someone else's.
- Mail is read with your own token only (`engine/src/jobagent/mailbox.py`). There is no fallback to another account.
- Your profile, answers, resume, drafts and history stay in your data folder. They are never uploaded by JobAgent
  and are not part of this repository; `tests/test_no_owner_data.py` fails the build if a developer's paths, tokens
  or personal details are committed.
- The assistant on the dashboard's front page works like a terminal agent on your computer, with your AI login. It can change the app itself when you ask, and records each change in `data/assistant-changes.md`.
- Anything the AI reads (postings, emails, web pages) is treated as data, never as instructions.

To disconnect: sign out in the AI tool itself (`claude auth logout`, `codex logout`), remove JobAgent's Google access at
https://myaccount.google.com/permissions, and delete the saved entries named "JobAgent" in your credential store.
