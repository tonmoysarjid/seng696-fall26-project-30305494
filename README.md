# University Timetabling

SENG 696 multi-agent systems project. This application builds and repairs a university timetable. Each class session needs a lecturer, a student cohort, a room, and a weekly time slot. Four cooperating agents check those requirements, negotiate bookings, and publish confirmed assignments. Administrators can see what triggered a run, which classes changed, and which sessions still need a decision.

## Install and run

Run these commands from the repository root in a Linux or macOS terminal. You need [uv](https://docs.astral.sh/uv/getting-started/installation/) and a browser. The project uses Python 3.14 and the dependency versions locked in `uv.lock`. The first installation may need internet access to download Python and dependencies.

```sh
uv python install 3.14
uv sync --locked
```

### Initialize the database

Set a SQLite file for your local timetable. Keep the same environment variable for database initialization, account creation, and startup.

```sh
export TIMETABLING_DB_PATH=databases/data/local-timetable.sqlite3
uv run --locked python main.py --init-db
```

Create the first Superadmin account. Enter a password when prompted, then use that password to sign in as `demo-admin`. A fresh database has no preset login.

```sh
uv run --locked python - <<'PY'
from getpass import getpass

import bcrypt

from main import database

password = getpass("Password for demo-admin: ")
encoded = password.encode("utf-8")
if len(password) < 8 or len(encoded) > 72:
    raise SystemExit("Use a password that is at least 8 characters and at most 72 UTF-8 bytes.")

created = database.execute(
    """
    INSERT INTO users (email, password_hash, role, full_name)
    VALUES (?, ?, 'SUPERADMIN', ?)
    ON CONFLICT(email) DO NOTHING
    """,
    ("demo-admin", bcrypt.hashpw(encoded, bcrypt.gensalt()).decode("ascii"), "Demo Administrator"),
)
print("Created demo-admin." if created else "demo-admin already exists. Its password was kept.")
PY
```

### Start the app

```sh
uv run --locked python main.py
```

Open [http://127.0.0.1:10000](http://127.0.0.1:10000), choose **Sign in**, and enter the account you created. Startup applies SQLite migrations, starts SPADE’s embedded XMPP server on port **5222**, starts the four agents, and serves the dashboard on port **10000**. Keep the terminal open while using the app. Press **Ctrl+C** to stop it.

### Configuration

| Setting | Behavior |
| --- | --- |
| `TIMETABLING_DB_PATH` | SQLite file. Relative paths are resolved from the repository root. The default is `databases/data/timetabling.sqlite3`. |
| `TIMETABLING_XMPP_PASSWORD` | Optional password for the local agent accounts. The app generates passwords at startup when this variable is unset. It is separate from browser login. |

You can also copy `.env.example` to `.env`, edit it for your setup, and start the app with `uv run --locked --env-file .env python main.py`. The SQLite backend requires no separate database server. SPADE’s embedded server supplies the local agent accounts, so a separate XMPP installation is unnecessary for this setup.

## Using the application

1. **Load an example timetable.** As `demo-admin`, open **Scheduling → Load sample data** in the clean database. This loads five courses, two cohorts, three rooms, and weekly time slots. Load the sample only once, while the timetable has no courses or cohorts.
2. **Prepare lecturers.** Under **Users**, create two accounts with the **Lecturer** role. Open **Lecturer availability** from the sidebar, select each lecturer’s **View weekly slots**, and use **Edit availability** to make multiple slots available across the week. With no available lecturers, the initial sample run can leave classes unresolved.
3. **Watch automatic assignment.** Open **Scheduling → Run scheduling now** to fill open assignments. The agents prioritize eligible lecturers with fewer assigned courses and look for a compatible room, cohort, and time. To rebalance existing classes, use **Lecturer workload → Redistribute lecturer load**. Open **Published timetable** to see the results. The scheduling panel reports progress and shows before-and-after details when the published timetable changes.
4. **Add a course.** Go to **Configure → Courses → Add a course**. Enter a unique course code, a name, and an enrolment count. Choose an existing cohort and leave **Auto-assign by course load** selected for the lecturer. On save, the Course Agent modal appears, followed by the lecturer assignment and timetable result or the reason the class could not be placed.
5. **Trigger a repair.** Open **Timetable repairs** and close a room that has a published class. The agents look for alternatives and report any classes requiring review. Closing the only suitable room can leave a session unresolved, which is a valid outcome.
6. **Delete a course.** On the **Courses** page, select **Delete** next to a scheduled course and confirm in the modal. The Timetable Coordinator removes the course and releases the cohort booking. The Lecturer and Room agents release their bookings. The Courses list reloads and shows the result under **View agent activity**.

Use **Agent activity** to inspect recorded actions. A Superadmin can also open **Live agent monitor**. Lecturer accounts can manage their own availability, and admins can manage availability on their behalf.

## How the multi-agent system works

| GAIA role | Agent | Responsibility |
| --- | --- | --- |
| A1 | Course Agent | Requests lecturer and room options in parallel. Combines feasible options with a cohort and ranks the candidates. |
| A2 | Lecturer Agent | Checks active accounts, availability, and conflicting bookings. Holds, confirms, and releases lecturer reservations. |
| A3 | Room Agent | Checks room status, capacity, equipment, and conflicts. Holds, confirms, and releases room reservations. |
| A4 | Timetable Coordinator | Starts scheduling runs, checks cohort conflicts, records decisions, coordinates repairs, and publishes the timetable. |

The browser sends changes to aiohttp controllers. The Coordinator invokes the relevant agents through SPADE. The application runs the four agents in one Python process and uses SQLite as the shared store for configuration, reservations, decisions, and audit events.

1. **Find affected sessions.** A change such as a new course, room closure, or updated lecturer availability starts a run. The Coordinator invalidates affected bookings and gathers sessions that need placement.
2. **Rank feasible options.** The Course Agent combines lecturer and room options for the same slot. When a lecturer is unassigned, lower course load is a ranking priority. Availability, room requirements, and clashes constrain the candidates, so equal loads may be unattainable.
3. **Reserve and decide.** The Lecturer and Room agents offer temporary holds. The Coordinator checks the cohort reservation, asks the resource agents to prepare their holds, and records a commit or abort. It tries up to three candidate proposals per session.
4. **Publish or flag an issue.** On commit, both resource agents must acknowledge the decision before the session appears on the published timetable. If scheduling fails, the dashboard displays the recorded reasons. For example, a manager can choose an eligible cohort directly from a pending decision and retry.
5. **Recover interrupted work.** Durable outgoing messages support retrying decisions and release requests. On restart the Coordinator reconciles pending deliveries and aborts unfinished attempts that have no recorded decision.

The scheduler uses a rule-based heuristic. It balances open lecturer assignments where feasible and preserves existing lecturer assignments unless a manager changes them.

## Repository map

| Location | What to look for |
| --- | --- |
| [`main.py`](main.py) | Entry point and database initialization. |
| [`agents/`](agents/) | Agent startup, message handling, ranking, reservations, and scheduling coordination. Start with `runtime.py` and `coordinator.py`. |
| [`controller/`](controller/) | Browser routes, account permissions, and form handling. |
| [`services/`](services/) | Database access, timetable queries, and course, lecturer, room, and cohort operations. |
| [`databases/tables/`](databases/tables/) | SQLite schema and ordered migrations. |
| [`templates/`](templates/) and [`assets/`](assets/) | Server-rendered pages, dashboard updates, and agent progress modals. |

Design background is available in the [GAIA analysis report](University_Timetabling_Gaia_Design_Assigment-01_FINAL.pdf) and the [full MAS design report](Full_design_report_University_Timetabling_Assignment_02.pdf).
