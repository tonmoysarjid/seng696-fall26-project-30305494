# University Timetabling

University Timetabling is a SENG 696 project by Md. Sarjid Obedy. Four cooperating agents build and repair a weekly timetable using lecturer availability, cohort schedules, and room capacity and equipment. The dashboard shows published bookings, unresolved classes, and the agents’ activity.

[Install and run](#install-and-run) · [Try the demo](#try-the-application) · [See the app](#application-tour) · [Explore the design](#how-gaia-shaped-the-project)

![University Timetabling home page showing the four scheduling agents](docs/screenshots/home.webp)

## What you can do

| Task | Where to start |
| --- | --- |
| Configure courses, cohorts, rooms, and weekly slots | **Courses**, **Cohorts**, **Rooms**, and **Time slots** |
| Set teaching availability | **Lecturer availability** or **My availability** |
| Run the agents and review changes | **Scheduling → Latest scheduling run** |
| View the weekly schedule | **Published timetable** |
| Respond to a room closure or lecturer change | **Timetable repairs** |

## Application tour

<details open>
<summary>Published timetable</summary>

The weekly view shows confirmed classes. Use the cohort and lecturer filters to narrow the timetable, or switch to **List**.

![Weekly timetable with the sample courses published after a scheduling run](docs/screenshots/timetable.webp)

</details>

<details>
<summary>Review a room closure</summary>

The agents retry affected bookings after a room closes. If a replacement cannot meet the course requirements, the dashboard shows the reason under **Unresolved courses**.

![Unresolved courses view showing Distributed Systems after Room 303 closes](docs/screenshots/repair.webp)

</details>

## How GAIA shaped the project

GAIA is a way to design a multi-agent system by describing what each agent is responsible for, what it can change, and how it works with the others. In this project, that means giving the Course, Lecturer, and Room agents separate jobs and having the Timetable Coordinator bring their decisions together.

| GAIA role | Running agent | What it does |
| --- | --- | --- |
| R1 · Course Representative | Course Agent | Reads a class’s requirements, compares options from the Lecturer and Room agents, and proposes a suitable booking. |
| R2 · Lecturer Representative | Lecturer Agent | Checks who is available, helps distribute the teaching load, and manages lecturers’ bookings. |
| R3 · Room Representative | Room Agent | Checks rooms for capacity, equipment, and availability. It also reserves and releases rooms. |
| R4 · Timetable Coordinator | Timetable Coordinator | Checks that the cohort is free, coordinates repairs, and publishes confirmed classes or flags them for review. |

GAIA calls rules that must always hold **safety** properties. Here, a lecturer, room, or cohort cannot be booked for overlapping classes. **Liveness** describes the progress a role must make. For example, the Coordinator processes a scheduling request and reaches an outcome by confirming a booking or recording why the session remains unresolved.

For the full role descriptions and interaction diagrams, see the [GAIA analysis report](University_Timetabling_Gaia_Design_Assigment-01_FINAL.pdf) and the [MAS design report](Full_design_report_University_Timetabling_Assignment_02.pdf).

## How the agents schedule a class

The four Python agents use SPADE to exchange messages over the application’s embedded XMPP server. The [messaging code](agents/messaging.py) uses the ontology tag `timetabling.v1` to identify timetabling messages. A request’s JSON body carries the action and its data.

```mermaid
flowchart LR
    A["Coordinator requests a placement"] --> B["Course Agent gathers and ranks options"]
    B --> C["Lecturer and Room agents place holds"]
    C --> D{"Reservations confirmed and cohort free?"}
    D -->|Yes| E["Coordinator publishes the booking"]
    D -->|No| F{"Another option to try?"}
    F -->|Yes| C
    F -->|No| G["Dashboard shows the unresolved reason"]
```

The Course Agent requests lecturer and room options in parallel. The Coordinator checks the cohort schedule before publishing any proposed booking.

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
4. **Try a room repair.** Find **Distributed Systems** in **Published timetable** and note its booking in **Room 303**. The course has 55 students and requires computers, and Room 303 is the only sample room that meets both requirements. Under **Timetable repairs → Room bookings**, select **Room 303** and click **Close room**. Check **Latest scheduling run** and **Unresolved courses** for the outcome. Reopen the room through **Rooms → Edit**, then check the new run and verify the booking in **Published timetable**.
5. **Share the teaching load.** Use **Scheduling → Lecturer workload → Redistribute lecturer load** to move existing classes to lecturers with lighter loads who are free at the current class time.

## Project files

- [`main.py`](main.py) starts the application.
- [`agents/`](agents/) contains the four agents and their scheduling work.
- [`controller/`](controller/), [`templates/`](templates/), and [`assets/`](assets/) provide the dashboard and its interactions.
- [`services/`](services/) and [`databases/`](databases/) manage the timetable data.

## Project scope

The application schedules classes by cohort. Individual student enrolment, personal student timetables, and exam scheduling are outside the current scope. Future work could add student accounts, integrate with university calendars, and extend scheduling to exams or multiple campuses.
