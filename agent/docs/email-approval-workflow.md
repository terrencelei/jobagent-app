# Email approval form and automatic applications

## Applicant's requested workflow

For robotics and mechanical-design roles, email a link to a browser form containing drafted
responses to missing questions. Let the applicant edit the responses and explicitly approve or
hold each role. After approval, display an approved/submission-in-progress page and automatically
start the selected applications using the approved wording. Do not ask for the same approval again
in chat. Google remains excluded until the applicant explicitly resumes it.

Use the hosted form, not the earlier HTML-attachment/download/email-reply workflow. Opening the
link, viewing drafts, or testing the form does not authorize an application. The applicant must
submit the explicit confirmation. Additional notes hold that role for interpretation.

## Operator instructions

1. Read the current job, approved profile, original resume, answer bank and employer form. Draft
   missing answers without inventing qualifications. Include the role link, location, pay and
   timing constraints, fixed-answer summary, editable missing answers, and any role-specific
   exception requiring approval.
2. Create a new private request with its own storage directory, immutable ID/version, expiry,
   random 256-bit bearer secret, loopback port and pinned job/profile/plan/resume digest. The
   configuration shape and validation live in `src/approval-portal.mjs`; worker materialization
   lives in `src/approval-worker.mjs`. Do not overwrite an existing approved request or its state.
3. Start `node tools/approval-server.mjs PATH_TO_PRIVATE_CONFIG`. Expose only this loopback web
   service through HTTPS. Check `/health`, authenticated form loading and the visible drafts.
   Use a separate fixture request for submission tests; never submit a real form as a test.
4. Email the applicant the private HTTPS approval link, with its bearer secret in the URL
   fragment (`#token=SECRET`). Read the recipient from the private profile. The email should say:
   review/edit the drafts, choose approve or hold, and submit to authorize automatic applications.
   Explain that the same link becomes the progress page. Keep the link out of GitHub and logs.
5. Confirm the email was sent and save its message ID privately. Then create the `armed` file
   in that request's storage directory. The server's two-second watcher requires both this file
   and a persisted approval before it starts work. Arming by itself authorizes nothing.
6. Check `approval.json`, `status.json`, the runner process and job logs when approval arrives.
   The worker serially prepares, verifies, approves and submits the exact approved package.
   Changes to the resume or answers invalidate that package. A held role does not block other
   approved roles. Each run stores its approval evidence under the private request directory.
7. Keep the progress page truthful: approved/queued, preparing, submitting, email-code needed,
   human-verification needed, uncertain, receipt pending, or receipt verified. Background work
   may have no visible browser. An approval acknowledgement is not an employer receipt.
8. Supply an employer's emailed code through the authenticated progress page or existing code
   handoff. Human challenges require applicant intervention. Reconcile uncertain outcomes
   before any retry; never delete state or locks just to force another submission.
9. Verify the employer's mailbox receipt for the exact role, run `confirm-receipt`, and update
   the job tracker. The portal watcher itself has no mailbox credentials and does not complete
   this final check autonomously.

## Running and recovering the service

The current Mac deployment uses LaunchAgents for the portal and HTTPS tunnel. The Mac must stay
awake and online. A Cloudflare Quick Tunnel URL changes when its process restarts: verify the new
address and email a replacement link without changing the approved package. A restarted runner
marks interrupted work for reconciliation; it resumes only untouched queued work. Do not assume
the watcher is stopped just because a browser window is absent.

Store configuration, tokens, recipient details, email IDs, approved responses, artifacts and
runtime state only in ignored private directories. Commit reusable instructions and code, not
live links or personal information. See the [README](../README.md#browser-approval-portal-and-automatic-runner)
and [verification troubleshooting](verification-troubleshooting.md).

## Checkpoint: September 25, 2026

The browser form was emailed, all three selected roles were explicitly approved, and the watcher
started the batch. The current outcomes are:

| Role | Verified outcome | Next step |
| --- | --- | --- |
| Rocket Lab — Mechanical Engineer I (Future Grad 2027) | Submitted; employer email receipt verified and tracker updated | Do not reapply |
| GrayMatter Robotics — Robotics Engineer (New Grad): Government Projects | Ashby displayed a possible-spam rejection; no receipt verified | Supported manual verification/support route; preserve approved package |
| Shield AI — Engineer I, Electromechanical (R6042) | Filled and verified; visible-browser submission and one delayed retry left a verification error; no receipt verified | Applicant completes human verification; check mailbox before marking submitted |

Waiting several minutes did not resolve the Shield AI error. The reason for GrayMatter's spam
classification remains unknown. The safe handoff preserves prior state and the approved
fingerprint. A handoff window has a finite waiting period; inspect current state and processes
before attempting to reopen one. Do not infer a successful submission from this checkpoint.
