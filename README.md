# University Timetabling

This SENG 696 project builds and repairs a university timetable. Each class needs a lecturer, a student cohort, a room with enough seats and the required equipment, and a weekly time slot. Four agents work together to find suitable bookings. When they cannot place a class, the dashboard explains what needs attention.

## How GAIA shaped the project

GAIA is a way to design a multi-agent system by describing what each agent is responsible for, what it can change, and how it works with the others. In this project, that means giving the Course, Lecturer, and Room agents separate jobs and having the Timetable Coordinator bring their decisions together.

| Agent | What it does |
| --- | --- |
| Course Agent | Reads a class’s requirements, compares options from the Lecturer and Room agents, and proposes a suitable booking. |
| Lecturer Agent | Checks who is available, helps distribute the teaching load, and manages lecturers’ bookings. |
| Room Agent | Checks rooms for capacity, equipment, and availability. It also reserves and releases rooms. |
| Timetable Coordinator | Checks that the cohort is free, coordinates repairs, and publishes confirmed classes or flags them for review. |

GAIA also asks what must always be true and what the agents should do to finish a task. For example, a lecturer, room, or cohort cannot be booked for two classes at once. When a room closes, the Room Agent checks for alternatives, the Course Agent looks for a suitable placement, and the Coordinator publishes the replacement once the checks pass. If there is no suitable replacement, the class appears under **Unresolved courses**.

For the full role descriptions and interaction diagrams, see the [GAIA analysis report](University_Timetabling_Gaia_Design_Assigment-01_FINAL.pdf) and the [MAS design report](Full_design_report_University_Timetabling_Assignment_02.pdf).

## Install and run

Open a terminal in the project folder. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) if you don’t already have it, then run these commands to set up Python 3.14 and the project’s dependencies.

```sh
uv python install 3.14
uv sync --locked
```

### Initialize the database

These commands create a separate local timetable. Run the remaining setup steps in the same terminal.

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

Open [http://127.0.0.1:10000](http://127.0.0.1:10000) in a browser and sign in as `demo-admin`. The four agents start with the application. Keep the terminal open while using the app. Press **Ctrl+C** to stop it.

## Try the application

1. **Load sample data.** Sign in as `demo-admin` and open **Scheduling → Load sample data**. A fresh timetable gets five courses, two cohorts, three rooms, and a set of weekly time slots.
2. **Make lecturers available.** Create two Lecturer accounts under **Users**. Open **Lecturer availability**, choose **View weekly slots** for each person, and mark several slots available. Lecturers can also do this themselves under **My availability**.
3. **Schedule and review.** Use **Scheduling → Run scheduling now** to fill open assignments. Check **Published timetable** for confirmed classes and **Unresolved courses** for anything the agents couldn’t place. **Agent activity** shows what each agent did.
4. **Try a change.** Close a booked room under **Timetable repairs**, or sign in as a lecturer and use **My availability → Free up one slot**. Watch the agents try to move affected classes and review the result.
5. **Share the teaching load.** Use **Scheduling → Lecturer workload → Redistribute lecturer load** to move existing classes to lecturers with lighter loads who are free at the current class time.

## Project files

- [`main.py`](main.py) starts the application.
- [`agents/`](agents/) contains the four agents and their scheduling work.
- [`controller/`](controller/), [`templates/`](templates/), and [`assets/`](assets/) provide the dashboard and its interactions.
- [`services/`](services/) and [`databases/`](databases/) manage the timetable data.
