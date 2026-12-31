# agenticbots

One folder per project.

| Project | What it does | License |
|---|---|---|
| [applypilot](applypilot/) | Finds jobs, tailors a resume for each, and fills in applications. Start with [SETUP.md](applypilot/SETUP.md). | AGPL-3.0, modified from [Pickle-Pixel/ApplyPilot](https://github.com/Pickle-Pixel/ApplyPilot) |
| [job-application-skill](job-application-skill/) | A Claude Code skill that applies to jobs in your own signed-in Chrome, built around Handshake. Start with [SETUP.md](job-application-skill/SETUP.md). | MIT, modified from [LuizFelipeBarbosa/job-application-skill](https://github.com/LuizFelipeBarbosa/job-application-skill) |
| [joblog](joblog/) | The application log both bots share. | MIT, partly adapted from job-application-skill |
| [tracker](tracker/) | Connects both bots to a Google Sheet application tracker. | MIT |

## Which job bot to use

| | applypilot | job-application-skill |
|---|---|---|
| Best for | Searching many boards and ranking what to apply to | A specific posting, or a site you are signed in to |
| Browser | Separate, empty Chrome profile | Your own Chrome, with your logins |
| Access | Browser tools only | Whatever your Claude Code session allows, including Gmail |
| Needs | Python, Node.js, a Gemini or OpenAI key | Claude in Chrome, `uv`, a Mac for saved passwords |

They are separate programs that share one record of applications, [joblog](joblog/), so they never apply to the same job twice. Keep the whole repository together: both bots refuse to run without it.

Keep personal data and API keys out of this repository. ApplyPilot stores its own in `~/.applypilot/`; the skill uses `job-application-skill/private/`, which git ignores.
