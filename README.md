# Team Leave Portal

This is a local Django and SQLite demo with **10 teams, 110 team members, 12 team leads, one project manager, and one HR account**. All accounts are fictional. The application has no external service dependencies at runtime.

## Run locally

Python 3.11 or later is recommended. Run these commands from the project directory.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_demo
.venv/bin/python manage.py runserver 127.0.0.1:8000
```

Open http://127.0.0.1:8000/. On Windows, replace `.venv/bin/python` with `.venv\Scripts\python.exe`. Keep the server bound to loopback. The app uses Django's console email backend.

To upgrade a previous demo, run `migrate` and then `seed_demo --upgrade`. This adds the new teams and accounts while retaining existing records. It also enables password login for the original fictional accounts.

## Demo credentials

| Role | Name | Username | Password |
| --- | --- | --- | --- |
| Team Member | Maya Sharma | `maya` | `LeaveDemo-maya-26!` |
| Team Lead | Arjun Rao | `arjun` | `LeaveDemo-arjun-26!` |
| Project Manager | Priya Malhotra | `priya` | `LeaveDemo-priya-26!` |
| HR | Leena Das | `leena` | `LeaveDemo-leena-26!` |

The roster includes usernames on member profiles. The original fictional accounts and additional seeded accounts follow the same `LeaveDemo-<username>-26!` password pattern. For example, the second Product Design lead is `rohan` with password `LeaveDemo-rohan-26!`. Accounts added through the Project Manager interface use the initial password entered during setup.

## Present the workflow

1. Sign in as **Maya Sharma**. Request Planned leave for an available workday and enter a reason. You can attach a sample PDF, image, or text file. The pending request reserves days in her balance.
2. Sign out and sign in as **Arjun Rao**. Open **Approvals**, find Maya's request, and use **Approve and forward**. The **Forwarded to manager** view tracks the request.
3. Sign in as **Priya Malhotra**. Review Maya’s forwarded request and record the final decision. Team Lead requests also arrive here directly. Open a team card to see the lead or leads and team roster. Edit the emoji, add a member, or deactivate an account while retaining their history.
4. Sign in as **Leena Das** to view read-only reports. Filter by year, month, and team. Use **Excel** for an .xlsx file or **PDF → Print or save PDF**.
5. As Project Manager, use **Simulate January 1**, open a member profile, and switch between year balances. **Restore today** moves the demo date back. Repeating the simulation does not credit the same annual grant twice.

Planned, Unplanned, and Sick leave share the annual balance. The demo retains the previous annual totals of 28 days for regular members and 32 days for senior specialists. Restricted Holiday uses its own allowance of two days per year. The workweek is Monday through Friday. The migration preserves recorded dates and final decisions and groups previous request categories under Planned or Unplanned. Existing fictional accounts receive generated SAP IDs. The Project Manager can edit those IDs.

## Account recovery

**My account** lets a signed-in user change their username or password using their current password. **Forgot username or password?** sends an email containing the username and a one-time reset link. By default the email is printed in the terminal running Django. To deliver email to an inbox, set `LEAVEBOARD_SMTP_HOST`, `LEAVEBOARD_SMTP_PORT`, `LEAVEBOARD_SMTP_USER`, `LEAVEBOARD_SMTP_PASSWORD`, and `LEAVEBOARD_FROM_EMAIL` for a STARTTLS SMTP service, and use a deliverable address on the member's account.

## Start with fresh sample data

Stop the first server and use a new data directory. This preserves the previous database and uploaded files.

```sh
export LEAVEBOARD_DATA=".demo/fresh"
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_demo
.venv/bin/python manage.py runserver 127.0.0.1:8000
```
