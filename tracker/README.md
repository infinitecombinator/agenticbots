# tracker

Connects the job bots to a Google Sheet application tracker.

- **Before each application**, the bots read the `Applications` tab and skip anything already there from the last two years. If the sheet cannot be reached, they stop rather than risk a duplicate.
- **While applying**, they reserve the job in a `Bot Claims` tab, created on first use, so bots on other computers can see it.
- **After each confirmed submission**, they add a new row 2 and add 1 to that day's cell on the `Accountability ` tab. They never overwrite a formula.

## Set up once

1. Open the spreadsheet and choose **Extensions > Apps Script**. If there is code there already, stop and keep a copy.
2. Paste in all of [Code.gs](Code.gs) and save.
3. Choose `setup` in the toolbar, click **Run**, and approve access. Copy the token from the execution log.
4. Click **Deploy > New deployment > Web app**. Set *Execute as* to **Me** and *Who has access* to **Anyone**. Click Deploy and copy the web app URL.
5. In this repository, run the command below and paste both when asked:

```bash
python3 joblog/joblog.py connect
```

"Anyone" only means the bots need no Google sign-in. Every request needs the token, so keep it private. It is stored in `~/.agenticbots/tracker.json`, outside this repository. To cut off access, delete the deployment.

If you update `Code.gs` later, paste in the new version, then choose **Deploy > Manage deployments > Edit > New version**. The URL stays the same.

## Running other bots at the same time

Bots outside this repository must use the `Bot Claims` tab too. Add these instructions to each of them:

```text
Another bot also applies for the same candidate. Coordinate with it through the "Bot Claims" tab of the tracker. This is in addition to your other duplicate checks.

Columns A-G: Claimed at (UTC), Company, Role, Link, Bot, Status, ID. If the tab is missing, create it with that header row and format it as plain text.

1. Before opening an application, read the tab. Skip the job if the same link, or the same company and role, is listed as "unsure", or as "applying" and claimed less than 2 hours ago.
2. Otherwise add a row in the first empty row below all others: current UTC time like 2027-01-01T18:00:00Z, company, role, application link, your name, applying. Leave ID blank.
3. Re-read the tab. If a higher row still covers the same job by the rule in step 1, clear your row and skip the job.
4. If you have been on one application for more than 90 minutes, stop and clear your row.
5. After a confirmed submission, add the Applications row first, then clear your claim row. If you gave up without submitting, just clear it.
6. If you may have submitted but saw no confirmation, change Status to "unsure" and leave the row for a person to check.

Clear the cells of your own row only, and re-read the tab right before you do. Never delete rows or change another bot's row.
```

Rows marked `unsure` block every bot. Check them by hand: if the application went through, add it to `Applications`, then clear the row.

## Expected layout

`Applications` columns: date, company, role, location, salary, years of experience, referral, response date, interview, next steps, resume file, notes. The daily count uses Chicago time and the constants at the top of `Code.gs`. If a week has no block yet, the row is still added and only the count is skipped.
