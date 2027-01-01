# joblog

One record of every job you have applied to, shared by all the bots in this repository. A bot reserves a job here before it applies. If the job is already taken, it moves on.

The log is `~/.agenticbots/joblog.db` on your computer. It is never committed. It needs only Python 3.9+, with nothing to install.

```bash
python3 joblog/joblog.py list
```

Record a job you applied to yourself, so the bots skip it:

```bash
python3 joblog/joblog.py add "JOB_URL" --company "Acme" --title "Analyst"
```

Let the bots try a job again, using its number from `list`:

```bash
python3 joblog/joblog.py remove 12
```

For ApplyPilot, also run `applypilot apply --reset-failed` afterwards.

| Status | Meaning |
|---|---|
| `applied` | Submitted |
| `unsure` | May have been submitted. Check your email or the job site. |
| `in_progress` | A bot is on it, or stopped without cleaning up |

## What counts as the same job

- The same job link, ignoring tracking tags, or the same job number on Workday, Greenhouse, Lever, Ashby, iCIMS, SmartRecruiters, or Handshake.
- The same company, whatever the role. Set `JOBLOG_SAME_COMPANY=allow` to apply to different roles at one company; the same title there is still blocked.

It can miss a match when the company name is written differently on two sites and the links do not lead to the same application page.
