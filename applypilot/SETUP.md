# Setup

Based on [Pickle-Pixel/ApplyPilot](https://github.com/Pickle-Pixel/ApplyPilot) (AGPL-3.0). Run it on your own computer, not a cloud machine: it needs a visible Chrome window.

## 1. Install

You need Python 3.11+, Node.js 18+, Chrome, and Claude Code (signed in). From this folder:

```bash
python3 -m venv .venv && source .venv/bin/activate
```

```bash
pip install -e ".[dev]"
```

```bash
playwright install chromium
```

## 2. Configure

```bash
applypilot init
```

Have ready: your resume as a **.txt** file (add the PDF too if you like), target titles, location, salary floor, and a Gemini or OpenAI API key.

- List every real skill. The bot answers "no" to any skill that is not in your profile or resume.
- Leave the job site password blank if the bot should never create accounts. Otherwise, use one you use nowhere else. It is stored in plain text in `~/.applypilot/profile.json`, and the agent sees it.
- Your resume and profile are sent to the AI provider you choose, and to Claude when applying.

Then check the setup:

```bash
applypilot doctor
```

## 3. Find jobs and prepare documents

```bash
applypilot run
```

```bash
applypilot dashboard
```

Read several resumes in `~/.applypilot/tailored_resumes/` before going further.

## 4. Rehearse, then apply

Fill in forms without submitting:

```bash
applypilot apply --dry-run --limit 3
```

What it entered is in `~/.applypilot/logs/`. "Do not submit" is an instruction to the agent, not a technical lock, so watch the first few.

Submit one real application:

```bash
applypilot apply --url "JOB_URL"
```

Submit up to five from the queue, best score first:

```bash
applypilot apply --limit 5
```

See results:

```bash
applypilot status
```

Applications marked `captcha`, `email_application`, or `needs_human_answer` are yours to finish by hand.

## 5. Keep applying without approvals

After a few good dry runs, leave this running:

```bash
applypilot autopilot
```

It searches, prepares documents, and submits, then repeats every 6 hours until you press Ctrl+C. It never asks before submitting. It stops at 20 applications a day. To change that:

```bash
applypilot autopilot --daily-limit 40 --every 3
```

Keep the computer awake and online. On a Mac:

```bash
caffeinate -i applypilot autopilot
```

It still leaves CAPTCHAs, email-only applications, and required questions your profile cannot answer for you. If Claude hits a usage limit, it keeps the queue and tries again next round.

## No double applications

Before applying, the bot reserves the job in a log it shares with the other bots in this repository. See [joblog](../joblog/). If a run times out or you skip a job midway, the application may already have gone through, so the job is marked `unsure` and never retried. Check those by hand.

## Good to know

- **Account risk:** LinkedIn and some other boards prohibit automation and may restrict accounts. The bot's Chrome starts signed out. Be careful about signing in to an account you care about.
- **Signup codes:** the bot cannot read your email by default. Setting `APPLYPILOT_GMAIL=1` in `~/.applypilot/.env` allows read-only tools through a third-party Gmail server, which needs its own sign-in. A malicious page could try to misuse that access.

## Changes from upstream

Safety:
- The agent gets browser tools only. Upstream gave it unrestricted access to the computer, plus Gmail sending, while it read untrusted pages.
- It starts with an empty Chrome profile instead of a copy of yours, which would include your logged-in sessions.
- CAPTCHA solving is removed. The bot stops and hands the job to you.

Accuracy:
- No assumed answers on felonies, background checks, age, or skills.
- Forms get your real most recent job title, not the headline tailored to the posting.
- Resumes cannot add "closely related" skills. A resume that fails the fabrication check is not used.

Bugs fixed:
- Dry runs were recorded as submitted applications.
- Same-title jobs from one board overwrote each other's resume and cover letter.
- `--url` skipped new jobs and could match a different job.
- Location settings were ignored, which dropped every non-remote job.
- The job board was used as the company name.
- Resume files sat outside the folder that current Playwright MCP allows uploads from.
- A hung agent never timed out, and skipping a job with Ctrl+C could kill the whole program.
- CI had no tests to run and failed lint.

## Google Sheet tracker

To have the bot check and update your own tracker, follow [tracker](../tracker/). Do this before applying if other bots or people also apply for you.
