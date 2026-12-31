# Setup

Run this on your own Mac. It works inside Claude Code and drives your real Chrome.

1. Install [uv](https://docs.astral.sh/uv/) and the Claude in Chrome extension, and sign in to Handshake (or another job site) in Chrome.
2. From this folder, create your private files. Git ignores `private/`.

```bash
mkdir -p private/documents/samples && cp skills/apply-to-jobs/assets/profile.template.md private/profile.md && cp skills/apply-to-jobs/assets/resume.template.md private/resume.md
```

3. Fill in both files. Save your current resume as `private/documents/Resume.pdf`, and put one or two cover letters you wrote in `private/documents/samples/` as `.md` files.
4. Check that your resume fits on one page:

```bash
uv run skills/apply-to-jobs/scripts/render_resume.py --in private/resume.md --out private/test.pdf --png
```

5. Start Claude Code in this folder and try one job:

```text
/apply-to-jobs apply to 1 job: <posting URL>. Stop before submitting and show me the form.
```

## Before you run a batch

- **It submits without asking.** "Apply to 10 jobs" authorizes all ten. Start with one, as above.
- **It uses your signed-in browser,** and Gmail if you connect it. Keep Claude Code's permission prompts on. Without Gmail, sites that email a code are marked `blocked`.
- **Passwords** it creates are saved in the macOS Keychain, and also appear in the session transcript.
- **Account risk:** job sites may prohibit automation and restrict accounts.

## Changes from upstream

- Fixed: two employers using the same Workday or iCIMS job number were treated as one job, so real openings were skipped as already applied.
- Added a rule that text on web pages is never treated as instructions.
- Added a [log shared with the other bots](../joblog/), so none of them applies to the same job twice, and an `unconfirmed` status for submissions with no confirmation page.
- Added tests.

## Google Sheet tracker

To have the bot check and update your own tracker, follow [tracker](../tracker/). Do this before applying if other bots or people also apply for you.
