# Runbook

How the live app is set up, and what to do when something goes wrong.

## How it runs

```
merge to main ─> CI passes ─> build and test one image ─> migrate the database ─> Render ─> check the live app
every 6 hours ─> load the newest register ─> check the live app ─> heartbeat
```

| Part | Where | Database login |
|---|---|---|
| API | Render, free plan, Frankfurt | `visa_api`: can only read |
| Update job | GitHub Actions, `update.yml` | `visa_ingest`: can change data, not tables |
| Migrations | GitHub Actions, `deploy.yml` | the owner: can do anything |
| Database | Neon, free plan, Frankfurt | |

## First-time setup

Keep passwords and connection strings in GitHub, Render and a password manager. Never put them in a
file, a chat or a screenshot.

In GitHub, secrets and variables are under **Settings > Secrets and variables > Actions**.

1. **Create the database.** In [Neon](https://console.neon.tech), create a project with PostgreSQL 18 in
   AWS Europe (Frankfurt). Click **Connect**, turn **connection pooling off**, and save the string
   as a GitHub secret called `MIGRATIONS_DATABASE_URL`.
2. **Create the tables.** In GitHub, open **Actions > Deploy > Run workflow**. It stores the image and
   creates the tables and the two logins. It then says Render isn't set up, which is right for now.
3. **Give the logins passwords.** Make two different passwords of 32 letters and numbers in a password
   manager. Avoid symbols, because they need special treatment in a connection string. In Neon's
   **SQL Editor**, run:
   ```sql
   ALTER ROLE visa_api LOGIN PASSWORD 'the first password';
   ALTER ROLE visa_ingest LOGIN PASSWORD 'the second password';
   ```
   Then clear the editor and delete the query from its history. The connection string for each login is
   the one from step 1 with the user name and password replaced.
4. **Load the register.** Save the `visa_ingest` string as a GitHub secret called
   `INGEST_DATABASE_URL`. Open **Actions > Update data > Run workflow** and run `update`.
5. **Make the image public**, so Render can download it. On your GitHub profile, open **Packages >
   visa-sponsor-assistant > Package settings** and change its visibility.
6. **Create the service.** In [Render](https://dashboard.render.com), choose **New > Blueprint** and this
   repository. When it asks for `DATABASE_URL`, give it the `visa_api` string.
7. **Connect GitHub to Render.** From the Render service, copy **Settings > Deploy Hook** into a GitHub
   secret called `RENDER_DEPLOY_HOOK_URL`. Copy the service's address, without a slash at the end, into
   a GitHub *variable* called `LIVE_URL`.
8. **Get told when updates stop.** In [Healthchecks.io](https://healthchecks.io), create a check with a
   period of 12 hours and a grace time of 12 hours. Save its ping URL as a GitHub secret called
   `HEARTBEAT_URL`.
9. **Try it.** Run **Deploy** again, then **Update data** with `update`. Both should be green.
10. **Test the alert.** Run **Update data** with `test-the-alert`. It fails on purpose, and GitHub should
    email you. If not, check **GitHub > Settings > Notifications > Actions**.

## The app is broken after a deployment

Go back first, then find the cause.

1. In GitHub, open the last good run of **Deploy** and copy its version, 7 characters such as `1a2b3c4`.
2. Open **Actions > Deploy > Run workflow**, enter the version and run it. It uses the image stored
   then, so nothing is rebuilt, and checks that this version is running.
3. Fix the problem, or revert the commit on `main`. The next merge deploys `main` again.

The tables stay as they are. That's why a migration must always work with the version of the app before
it: add a column in one release, and remove the old one in a later release.

## The data is wrong

1. Open **Actions > Update data > Run workflow** and run `rollback`. The version before becomes live,
   and the bad file isn't loaded again.
2. Check a search on the live app.

If it says there is no earlier version, only one has ever been loaded.

## An update failed

The live data is still the last good version. Open the failed run and read the last lines.

| Message | What to do |
|---|---|
| `entries would disappear` or `has only` | Compare the file on GOV.UK with the last one. If the change is real, run `accept` with the version number shown after "Rejected as version". If not, wait for GOV.UK to fix it |
| `already rejected` | The same file is still on GOV.UK. As above |
| Different columns, or unreadable rows | GOV.UK changed the file. The code in `ingestion/register.py` needs to change |
| GOV.UK didn't answer | Wait for the next run |
| The live app check failed | The data is loaded, but the app has a problem. Open the Render logs |

`dry-run` shows what an update would change and saves nothing.

## The heartbeat stopped

No update has succeeded for a day. If there are failed runs, see above. If there are no runs, GitHub
stopped the schedule: it does this after 60 days without activity in a public repository. Open
**Actions > Update data** and enable it.

## A password leaked

1. In Neon's SQL Editor, give that login a new password, as in step 3 of the setup.
2. Replace it in GitHub (`INGEST_DATABASE_URL`) or Render (`DATABASE_URL`).
3. For the owner, use **Reset password** in Neon and replace `MIGRATIONS_DATABASE_URL`.

For the deploy hook, use **Regenerate hook** in Render and replace `RENDER_DEPLOY_HOOK_URL`.

## Limits of the free plans

Checked on 29 December 2026.

- **Render** sleeps after 15 minutes without visitors, and the next visit takes about a minute. All free
  services in the account share 750 hours a month, so don't add a monitor that calls the app every few
  minutes: it would keep it awake all month.
- **Neon** allows 100 compute hours, 5 GB of traffic and 1 GB of data a month. The database sleeps after
  5 minutes. One loaded register uses about 64 MB.
- **The rate limit** is 60 requests a minute for one visitor and 300 for everyone. To change it, set
  `RATE_LIMIT_PER_VISITOR` and `RATE_LIMIT_IN_TOTAL` in Render.
