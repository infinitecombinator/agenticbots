# tracker

Connects the job bots to a Google Sheet application tracker.

- **Before each application**, the bots read the `Applications` tab and skip anything already there from the last two years. If the sheet cannot be reached, they stop rather than risk a duplicate.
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

## Expected layout

`Applications` columns: date, company, role, location, salary, years of experience, referral, response date, interview, next steps, resume file, notes. The daily count uses Chicago time and the constants at the top of `Code.gs`. If a week has no block yet, the row is still added and only the count is skipped.
