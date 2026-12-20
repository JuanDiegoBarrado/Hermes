<div align="center">

# Hermes

**The messenger of the data: it fetches data from wherever it lives, shapes it, and delivers it on a schedule.
Each job is one YAML file.**

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![pandas](https://img.shields.io/badge/pandas-3.0-150458?logo=pandas&logoColor=white)](https://pandas.pydata.org/)
[![Docker Compose](https://img.shields.io/badge/Docker%20Compose-one%20command-2496ED?logo=docker&logoColor=white)](https://docs.docker.com/compose/)
[![Garmin Connect](https://img.shields.io/badge/Garmin%20Connect-reader-007CC3?logo=garmin&logoColor=white)](https://connect.garmin.com/)
[![Raspberry Pi](https://img.shields.io/badge/Raspberry%20Pi%205-supported-A22846?logo=raspberrypi&logoColor=white)](https://www.raspberrypi.com/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

[What it is](#what-it-is) · [Quickstart](#quickstart) · [Writing a job](#writing-a-job) · [Server mode](#server-mode)

</div>

---

## What it is

Hermes is a small extraction service. A **job** reads data from an origin (a folder, a URL, S3, Garmin
Connect...), runs it through Python functions you write, and writes it to a destination in the format you choose.
Run a job once from the command line, or leave Hermes in **server mode** to run every job on its cron.

It is the producer of [Omnis](https://github.com/JuanDiegoBarrado/Omnis): the jobs it ships deliver the Garmin
activities, the daily health summary and the gym's Excels to Omnis's storage, as CSV, every morning.

```mermaid
flowchart LR
    subgraph Origins
        FS[(Folder)]
        HTTP[HTTP GET]
        S3[(S3)]
        G[Garmin Connect]
    end
    subgraph Hermes["Hermes · one job"]
        direction LR
        R[read<br/>bytes] --> B[before<br/>on the bytes] --> P[parse<br/>DataFrame] --> A[after<br/>on the DataFrame] --> S[serialize<br/>bytes]
    end
    subgraph Destinations
        FS2[(Folder)]
        HTTP2[HTTP POST<br/>e.g. Omnis storage]
        S32[(S3)]
    end
    Origins --> R
    S --> Destinations
```

- **A job is data, not code**: its origin, its destination and its schedule live in `jobs/<job>.yaml`. Python is only
  for shaping the data, in plain functions in `transforms/`.
- **Folders work as landing zones**: a job can read every pending file of a folder and move each one to `done/` as
  soon as its output is written, so each run only sees what is pending.
- **Secrets stay out of the jobs**: `${VARIABLE}` in a job is read from the environment or the `.env`.
- **Failures don't go unnoticed**: a failed job e-mails you, and one broken job never stops the others.
- **Changes apply live**: the server reads the jobs and transforms again on every pass. Adding or editing a job
  needs no restart.

## Quickstart

You need Python 3.11+, or Docker.

```bash
git clone https://github.com/JuanDiegoBarrado/Hermes.git
cd Hermes
cp .env.example .env          # and fill in what your jobs use (see Configuration)
python -m venv .venv
.venv/bin/pip install -r requirements.txt          # .venv\Scripts\pip on Windows
```

Run the example job, which reads a character from a public API and keeps three of its columns:

```bash
.venv/bin/python src/main.py run simpsons_personajes
cat output/simpsons_personajes.csv
```

Run the commands from the Hermes folder: the relative paths of the jobs (`output/...`) are relative to the folder you
run from.

| Command | What it does |
|---|---|
| `python src/main.py run <job>` | Runs that job once, whether it has a schedule or `enabled` or not. |
| `python src/main.py serve` | Server mode: runs every job with a `schedule` and `enabled` on its cron, until Ctrl+C. |
| `python src/main.py serve <job> ...` | Server mode, but only for the jobs named, even disabled ones. |

### With Docker

On the machine where Omnis runs (a Raspberry Pi 5 included), from this folder:

```bash
cp .env.example .env          # HERMES_UID is Omnis's AIRFLOW_UID; set the OMNIS_STORAGE_* variables
docker compose up -d --build
docker compose logs -f hermes
```

The container runs `serve`, restarts with the machine, and reaches Omnis's storage on its host
(`http://host.docker.internal:9000`). `jobs/` and `transforms/` are mounted from this folder, so editing them needs
no rebuild; only a change in `src/` does. To run one job now:

```bash
docker compose exec hermes python src/main.py run garmin_activities
```

Hermes runs as `HERMES_UID`, which has to be Omnis's `AIRFLOW_UID`. That's the user `omnis-storage` saves the
uploaded Excels as, and with any other user Hermes can't move them to `done/`. `output/` and `.garminconnect/` come
with the repo, so they belong to you and not to root.

## Writing a job

A job is a YAML file in `jobs/`, and its name is the file name: `jobs/garmin_activities.yaml` is the job
`garmin_activities`.

```yaml
origin:
  location:
    system: filesystem                          # where it reads; the other keys are its options
    pattern: input/ventas/*.xlsx
  format: xlsx                                  # how to parse what it reads
transforms:                                     # optional, and so are before and after
  before:                                       # on the bytes read, before parsing
    - name: ventas.fix_encoding
  after:                                        # on the DataFrame, before serializing
    - name: ventas.select
      options:                                  # arguments of the function (optional)
        columns: [fecha, importe]
destination:
  location:
    system: http
    url: ${OMNIS_STORAGE_DATA_DIR}/raw/ventas   # ${...}: from the environment or the .env
    basic_auth: ${OMNIS_STORAGE_AUTH}
  format: csv                                   # how to write it
schedule:                                       # optional: without it, the job only runs when asked
  cron: "0 6 * * *"                             # every day at 06:00
  timezone: Europe/Madrid                       # optional: the local time by default
enabled: true                                   # optional (true by default); false: serve skips it
```

### Systems

| `system` | As origin | As destination | Options |
|---|:---:|:---:|---|
| `filesystem` | ✅ | ✅ | `path`, or `pattern` in an origin (see [Landing zones](#landing-zones)) |
| `http` | ✅ GET | ✅ POST | `url`, `headers`; in a destination, `method` (`POST`) and `basic_auth` (`user:password`) |
| `s3` | ✅ | ✅ | `bucket`, `key`. boto3 finds the credentials (environment, `~/.aws`, a role...) |
| `garmin` | ✅ | | `dataset` (`activities` or `daily_summary`), `date` (`today`, `yesterday` or `YYYY-MM-DD`; `yesterday` by default), `days` (`1`), `tokenstore` (`~/.garminconnect`) |

### Formats

| `format` | Read (origin) | Written (destination) |
|---|:---:|:---:|
| `csv` | ✅ | ✅ UTF-8, no index |
| `json` | ✅ a list of objects, or one object as one row | ✅ a list of objects, one per row |
| `yaml` | ✅ a list of objects | ✅ a list of objects, one per row, empty values as `null` |
| `xlsx` | ✅ every sheet, with a `sheet` column saying which it came from | |

### Transforms

A transform is a public function of a file in `transforms/`, named `<file>.<function>`: `gimnasio.series` is
`series` in `transforms/gimnasio.py`. A `before` takes and returns the bytes read; an `after` takes and returns a
pandas DataFrame. Its `options` are passed to it as keyword arguments, and they run in the order listed:

```python
# transforms/simpsons.py
def select_columns(data: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """Keeps only those columns, in that order."""
    return data[columns]
```

Functions starting with `_` are helpers, not transforms. A job whose transforms don't exist fails before it reads
anything.

### Landing zones

With `path`, a `filesystem` origin reads that file on every run and leaves it where it is. With **`pattern`**, it
reads every file of the folder whose name matches (`*`, `?`, `[...]`, in the name only, not in subfolders), by
name order, and **moves each one to `done/`** in that folder, as `<name>_<YYYYMMDDHHMMSS><ext>` (UTC), as soon as its
output is written. Each run then only sees what is pending:

```
input/ventas/
├── enero.xlsx            ← pending: the next run reads it
└── done/
    └── diciembre_20261127060002.xlsx
```

If one file fails, the others are still processed, and the job fails at the end naming each file that failed and why.
The ones that failed stay pending for the next run.

In a destination, every text option can say where each file goes:

- **`{name}`**: the name of the file read, without its extension (only with an origin that has files).
- **`{timestamp}`**: when it is written, as `YYYYMMDDHHMMSS` (UTC).

```yaml
destination:
  location:
    system: filesystem
    path: output/ventas/{name}_{timestamp}.csv
  format: csv
```

### Variables

`${NAME}`, anywhere in a job, is replaced by that environment variable when the job is read (a variable already set
wins over the `.env`). A job that uses an undefined variable is not valid, so credentials and paths that change
between machines live in the `.env` and never in the repo.

## Server mode

`serve` runs on a loop: it runs the jobs that are due, one after another, and sleeps until the next fire, or
`HERMES_WAKEUP_SECONDS` at most (900 s by default), to check the clock and the jobs again.

- **Which jobs**: those with a `schedule` and `enabled` (the default), or with `serve <job> ...` the ones named, even
  disabled ones. A job without `schedule` is never served.
- **Live changes**: the jobs and transforms are read again on every pass. A new job, a changed cron or a disabled
  one apply without restarting.
- **Missed fires**: if several fires went by (the machine slept, or a job ran longer than its interval), only the
  last one runs, and the rest are logged as missed. One that runs later than `HERMES_WAKEUP_SECONDS` is logged as
  late. What would have run while the server was stopped is not run when it starts.
- **Failures**: a failed job is logged and, if the e-mail is set up, e-mailed to `ALERT_EMAIL` with its error. The
  server keeps going.
- **Broken job files**: a disabled job that can't be read (bad YAML, an undefined variable...) is logged as a warning
  and skipped. An enabled one, or one named in `serve`, fails the whole pass: no job runs, nothing is e-mailed, and it
  is retried on the next pass.
- **Stopping**: Ctrl+C or SIGTERM (`docker stop`, systemd...) lets the job running finish, then exits. A second
  Ctrl+C stops at once.

> [!WARNING]
> **On Windows, stopping isn't immediate.** Server mode is meant for Linux (a Raspberry Pi, say). It works on
> Windows, but there Ctrl+C doesn't interrupt the sleep between passes: the server stops when the sleep ends, which
> can take up to `HERMES_WAKEUP_SECONDS`. To quit at once, close the window or kill the process (a job running is cut
> short), or lower `HERMES_WAKEUP_SECONDS` in the `.env`. On Linux, Ctrl+C and SIGTERM cut the sleep at once.

## The jobs it ships

| Job | Reads | Delivers to Omnis | When |
|---|---|---|---|
| `garmin_activities` | Yesterday's Garmin activities | `raw/activities` | Daily, 06:00 |
| `garmin_daily_summary` | Yesterday's summary, sleep, HRV, training readiness and weight | `raw/daily_summary` | Daily, 06:00 |
| `series_gimnasio` | The gym's Excels uploaded to Omnis's `temp/series_gimnasio/` (the valid rows of the `series_*` sheets) | `raw/series_gimnasio` | Daily, 06:00 |
| `simpsons_personajes` | A character of a public API | `output/simpsons_personajes.csv` | When asked (example) |

The Garmin jobs log in with the session tokens in `.garminconnect/` (mounted at `~/.garminconnect` in Docker), and
don't keep any password.

## Configuration

Every setting is an environment variable, read from `.env` when it isn't set (`.env.example` is the template; `.env`
is never committed).

| Variable | What it is | Default |
|---|---|---|
| `HERMES_WAKEUP_SECONDS` | In server mode, the longest it sleeps before checking the clock and the jobs again | `900` |
| `HERMES_UID` | Docker only: the user the container runs as. It has to be Omnis's `AIRFLOW_UID` | `1000` |
| `ALERT_EMAIL` | Who gets an e-mail when a job fails in server mode | (no e-mails) |
| `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD` | The SMTP server the e-mails go through, and its user, who is also the sender. Gmail: `smtp.gmail.com` and an app password, not the account's | (no e-mails) |
| `SMTP_PORT` | `465` uses TLS, any other STARTTLS | `587` |
| `OMNIS_STORAGE_DATA_DIR` | URL of Omnis's storage, with no `/` at the end. Docker: `http://host.docker.internal:<STORAGE_PORT>` | |
| `OMNIS_STORAGE_AUTH` | One of Omnis's `STORAGE_USERS`, as `user:password` | |
| `OMNIS_STORAGE_TEMP_DIR` | Omnis's `omnis-storage/data/temp` on this machine, relative to Hermes or absolute, with no `/` at the end | |

The e-mails are sent only when `ALERT_EMAIL`, `SMTP_HOST`, `SMTP_USER` and `SMTP_PASSWORD` are all set. Setting
only some logs a warning on start. The `OMNIS_STORAGE_*` variables are only needed by the jobs that use them, and any
other variable can be used in a job as `${NAME}`.

## Layout

Hermes follows a hexagonal architecture: the domain and the use cases know nothing about YAML, HTTP or Garmin, and
every system or format is an adapter behind a port.

```
jobs/                     one YAML per job
transforms/               the functions the jobs call, one file per subject
src/
├── main.py               wires the adapters together and starts the CLI
├── domain/               Job, Origin, Destination, Location, Schedule, Transformation
├── application/
│   ├── ports/            what the use cases need: Reader, Writer, Parser, Serializer, Lister, Notifier, repositories
│   ├── factories/        pick the adapter of each system or format
│   └── services/         the use cases: run a job, run the jobs that are due
└── infrastructure/
    ├── adapters/         readers, writers, parsers, serializers, listers, the e-mail notifier, the repositories
    └── cli/              run and serve
output/                   where the example job writes
.garminconnect/           Garmin's session tokens (not committed)
```

**Adding a system or a format** is an adapter and one line: write a class that implements its port (a `Reader`
takes its location's options as arguments and returns bytes), and add it to its factory in `src/main.py`. The jobs
can use it straight away.

## License

Hermes is released under the [MIT License](LICENSE).

---

<sub>This README was written by Claude Opus 5.5 (Claude Code) and reviewed by Juan Diego Barrado Daganzo.</sub>
