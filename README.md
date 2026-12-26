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

[What it is](#what-it-is) · [Quickstart](#quickstart) · [Your workspace](#your-workspace) ·
[Writing an extraction](#writing-an-extraction) · [Writing a job](#writing-a-job) · [Uploading files](#uploading-files) ·
[Server mode](#server-mode) · [Logs](#logs) · [From version 1 to 2](#from-version-1-to-2)

</div>

---

## What it is

Hermes is a small extraction service. A **job** reads data from an origin (a folder, a URL, S3, Garmin
Connect...), runs it through Python functions you write, and writes it to a destination in the format you choose. An
**extraction** is a group of jobs that run together, on the same schedule. Run one from the command line, or leave
Hermes in **server mode** to run each on its cron.

```mermaid
flowchart LR
    subgraph Origins
        IN[(Files left<br/>in data/input)]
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
        HTTP2[HTTP POST]
        S32[(S3)]
    end
    Origins --> R
    S --> Destinations
```

- **A job is data, not code**: its origin and its destination live in a YAML file. Python is only for shaping the data,
  in plain functions.
- **An extraction is a folder**: its schedule, its jobs and the functions they call, all together.
- **Everything of yours is in one folder**, the [workspace](#your-workspace): updating Hermes never touches it.
- **Folders work as landing zones**: a job can read every pending file of a folder and move each one to `done/` as
  soon as its output is written, so each run only sees what is pending.
- **Secrets stay out of the jobs**: `${VARIABLE}` in a job is read from the environment or the `.env`.
- **Failures don't go unnoticed**: a failed extraction e-mails you, every run leaves its [log](#logs), and one broken
  job never stops the others.
- **Changes apply live**: the server reads the extractions again on every pass. Adding or editing a job needs no
  restart.

Hermes is one of the tools of [Pantheum](https://github.com/JuanDiegoBarrado/Pantheum), and needs none of the others.

## Quickstart

You need Docker with Compose v2 (or Python 3.11+, see [Without Docker](#without-docker)).

```bash
git clone https://github.com/JuanDiegoBarrado/Hermes.git
cd Hermes
cp .env.example .env
cp -r examples/extractions workspace/
docker compose up -d --build
```

Hermes is now in [server mode](#server-mode). Run one of the [examples](#the-examples) by hand, which reads a
character from a public API and keeps three of its columns:

```bash
docker compose exec hermes python src/main.py run simpsons
cat workspace/data/output/simpsons_personajes.csv
```

From here on, add your own extractions to `workspace/extractions/` and delete the examples you don't want. Hermes picks
up the changes by itself.

On Linux (a Raspberry Pi 5 included), `HERMES_UID` in the `.env` has to be the output of `id -u`. Hermes runs as that
user, so what it writes in the workspace is yours and not root's.

| Command | What it does |
|---|---|
| `python src/main.py run` | Runs once, now, every extraction that is `enabled`, with or without a schedule. |
| `python src/main.py run <extraction>` | Runs once that extraction, even if it is disabled. |
| `python src/main.py run <extraction>/<job>` | Runs once only that job, even if it is disabled. |
| `python src/main.py run ... --log` | The same, with the [log](#logs) in a file instead of on the screen. |
| `python src/main.py serve` | Server mode: runs every extraction with a `schedule` and `enabled` on its cron, until Ctrl+C. |
| `python src/main.py serve <extraction> ...` | Server mode, but only for the extractions named, even disabled ones. |

`run` exits with 0 if everything went well, and with 1 if something failed or doesn't exist.

### Without Docker

From the folder of Hermes, after copying the `.env` and the examples as above:

```bash
python -m venv .venv
.venv/bin/pip install -r engine/requirements.txt          # .venv\Scripts\pip on Windows
.venv/bin/python engine/src/main.py run simpsons
```

## Your workspace

`workspace/` is the only folder you touch. The repo has it empty and ignores what you put in it, so a `git pull`
never conflicts with your extractions.

```
workspace/
├── extractions/
│   └── <extraction>/             your extractions, one folder each
│       ├── <extraction>.yaml     its schedule
│       ├── jobs/                 its jobs, one YAML each
│       └── transforms/           the functions they call
└── data/
    ├── input/                    the files left for Hermes, in one folder per job
    ├── output/                   what the jobs write with the system output
    ├── logs/                     the log of each run, in one folder per extraction
    └── garmin/                   the tokens of your Garmin session, if you use it
```

**To keep it in a repo of your own**, copy it out of Hermes and say where it is in the `.env`, with an absolute path
or one relative to the folder of Hermes:

```bash
cp -r workspace ../my-hermes && git -C ../my-hermes init
# In the .env:  WORKSPACE_DIR=../my-hermes
```

> [!IMPORTANT]
> `data/.gitignore` is what keeps your data and tokens out of that repo. To empty `data/`, delete what is inside its
> folders, not `data/` itself.

A `WORKSPACE_DIR` that doesn't exist, or has no `extractions/` in it, is an error: Hermes doesn't start.

## Writing an extraction

An extraction is a folder of `extractions/`, and its name is the folder's. What makes it an extraction is a YAML file in
it that says when it runs. The file can have any name, `<extraction>.yaml` being the usual one, and everything in it is
optional, so it can be empty:

```yaml
# extractions/tienda/tienda.yaml
schedule:                                       # without it, the extraction only runs when asked
  cron: "0 6 * * *"                             # every day at 06:00
  timezone: Europe/Madrid                       # the local time by default
enabled: true                                   # true by default; false: it only runs if you ask for it by its name
```

- **What goes together**: the jobs that run at the same time and deliver to the same place, for instance. The schedule is
  that of the extraction, and a job has none of its own.
- **The jobs are independent.** They run one after another, but don't count on the order: if one fails, or its file isn't
  valid, the others run all the same, and the extraction fails at the end naming those that did.
- **Two extractions share nothing.** Both can have a job or a transform with the same name, and each job only finds the
  transforms of its own extraction.
- **Only one YAML** directly in the folder: with two, the extraction isn't valid, as there is no telling which one counts.
  A folder without any is ignored, with a warning.

## Writing a job

A job is a YAML file in the `jobs/` of its extraction, and its name is the file name: `extractions/tienda/jobs/ventas.yaml`
is the job `ventas` of `tienda`, and `tienda/ventas` in the commands, the logs and the e-mails.

```yaml
origin:
  location:
    system: input                               # where it reads; the other keys are its options
    pattern: ventas/*.xlsx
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
    url: ${DELIVERY_URL}/ventas                 # ${...}: from the environment or the .env
    basic_auth: ${DELIVERY_AUTH}
  format: csv                                   # how to write it
  skip_empty: true                              # optional (false by default); true: data without rows isn't written
enabled: true                                   # optional (true by default); false: its extraction skips it
```

By default, data without rows is still written: a CSV with only its header. With `skip_empty: true` nothing is
written, the job ends fine and, if the origin lists files, the file read counts as processed. It suits a
destination that gets a new file each time (an http endpoint, a path with `{timestamp}`), where an empty one adds
nothing; with a fixed path, the output of the last run with rows stays there.

### Systems

| `system` | As origin | As destination | Options |
|---|:---:|:---:|---|
| `input` | ✅ | | `path` or `pattern` (see [Landing zones](#landing-zones)), inside `data/input/` |
| `output` | | ✅ | `path`, inside `data/output/` |
| `filesystem` | ✅ | ✅ | The same options, anywhere on the machine: an absolute path, or one relative to the folder Hermes runs from |
| `http` | ✅ GET | ✅ POST | `url`, `headers`; in a destination, `method` (`POST`) and `basic_auth` (`user:password`) |
| `s3` | ✅ | ✅ | `bucket`, `key`. boto3 finds the credentials (environment, `~/.aws`, a role...) |
| `garmin` | ✅ | | `dataset` (`activities` or `daily_summary`), `date` (`today`, `yesterday` or `YYYY-MM-DD`; `yesterday` by default), `days` (`1`), `tokenstore` (`data/garmin/`) |

Use `input` and `output` unless you need a folder outside the workspace. They can't leave theirs: a path that does,
with `..` or by being absolute, is an error. In Docker, `filesystem` only sees the folders mounted in the container,
so any other has to be added to the volumes of the compose.

### Formats

| `format` | Read (origin) | Written (destination) |
|---|:---:|:---:|
| `csv` | ✅ | ✅ UTF-8, no index |
| `json` | ✅ a list of objects, or one object as one row | ✅ a list of objects, one per row |
| `yaml` | ✅ a list of objects | ✅ a list of objects, one per row, empty values as `null` |
| `xlsx` | ✅ every sheet, with a `sheet` column saying which it came from | |

### Transforms

A transform is a public function of a file in the `transforms/` of the extraction, named `<file>.<function>`:
`gimnasio.series` is `series` in `transforms/gimnasio.py`. A `before` takes and returns the bytes read; an `after`
takes and returns a pandas DataFrame. Its `options` are passed to it as keyword arguments, and they run in the order
listed:

```python
# extractions/simpsons/transforms/simpsons.py
def select_columns(data: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """Keeps only those columns, in that order."""
    return data[columns]
```

Functions starting with `_` are helpers, not transforms. A job whose transforms don't exist fails before it reads
anything.

### Landing zones

With `path`, an `input` or `filesystem` origin reads that file on every run and leaves it where it is (to upload a
new version of it with the same name, use a PUT: see [Uploading files](#uploading-files)). With **`pattern`**, it
reads every file of the folder whose name matches (`*`, `?`, `[...]`, in the name only, not in subfolders), by
name order, and **moves each one to `done/`** in that folder, as `<name>_<YYYYMMDDHHMMSS><ext>` (UTC), as soon as its
output is written. Each run then only sees what is pending:

```
data/input/ventas/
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
    system: output
    path: ventas/{name}_{timestamp}.csv
  format: csv
```

### Variables

`${NAME}`, anywhere in a job, is replaced by that environment variable when the job is read (a variable already set
wins over the `.env`). A job that uses an undefined variable is not valid, so credentials and paths that change
between machines live in the `.env` and never in the repo. The YAML of an extraction has no variables.

## Uploading files

If whoever has the files can't write in `data/input/`, Hermes has a small HTTP server that leaves them there. It is
optional. In the `.env`:

```bash
COMPOSE_PROFILES=input                # starts it with docker compose up -d
INPUT_USERS=uploader:a-password       # name:password pairs separated by commas
INPUT_PORT=9001
```

Create the folder of the job, and upload a file to it:

```bash
mkdir -p workspace/data/input/ventas
curl -u uploader:a-password --data-binary @enero.xlsx http://localhost:9001/input/ventas/enero.xlsx
```

A file that a job reads with `path` on every run, and that you upload again with the same name, goes with a PUT
(`-T` in curl), which replaces it:

```bash
curl -u uploader:a-password -T finanzas.xlsx http://localhost:9001/input/finanzas/finanzas.xlsx
```

- **It only takes files in**: it doesn't list, send or delete them. It sees `data/input/` and nothing else.
- **The folder must exist**: a mistyped one is an error (404), instead of a file that no job reads.
- **POST adds, PUT replaces**: if `enero.xlsx` is still pending, a POST keeps the new one as `enero_2.xlsx`, and a
  PUT puts it in its place (the answer is 200 instead of 201, with `"replaced": true`).
- **A job never reads half a file**: it shows up in its folder when it is whole, and an upload that is cut off
  leaves the file it would have replaced as it was. The limit is 50 MB.

> [!WARNING]
> It speaks plain HTTP, so the password and the files travel unencrypted. Keep its port in your local network or a
> VPN, or put it behind a proxy with HTTPS.

## Server mode

`serve` runs on a loop: it runs the extractions that are due, one after another, and sleeps until the next fire, or
`HERMES_WAKEUP_SECONDS` at most (900 s by default), to check the clock and the extractions again.

- **Which extractions**: those with a `schedule` and `enabled` (the default), or with `serve <extraction> ...` the ones
  named, even disabled ones. One without `schedule` is never served. Of each, every job that is `enabled` runs.
- **Live changes**: the extractions, their jobs and their transforms are read again on every pass. A new job, a changed
  cron or a disabled extraction apply without restarting.
- **Missed fires**: if several fires went by (the machine slept, or another extraction ran for longer), only the last one
  runs, and the rest are logged as missed. One that runs later than `HERMES_WAKEUP_SECONDS` is logged as late. What
  would have run while the server was stopped is not run when it starts.
- **Failures**: the other jobs of the extraction run all the same and, if the e-mail is set up, `ALERT_EMAIL` gets one
  e-mail for the extraction, with the error of each job that failed. The server keeps going.
- **Broken files**: a job that can't be read (bad YAML, an undefined variable...) is one more failed job, unless it is
  disabled, and then it is skipped. An extraction whose own YAML can't be read doesn't run until it can: it is e-mailed
  when Hermes finds out, and not again on every pass. The other extractions go on.
- **Stopping**: Ctrl+C or SIGTERM (`docker stop`, systemd...) lets what is running finish, then exits. A second
  Ctrl+C stops at once.

> [!WARNING]
> **On Windows, stopping isn't immediate.** Server mode is meant for Linux (a Raspberry Pi, say). It works on
> Windows, but there Ctrl+C doesn't interrupt the sleep between passes: the server stops when the sleep ends, which
> can take up to `HERMES_WAKEUP_SECONDS`. To quit at once, close the window or kill the process (a job running is cut
> short), or lower `HERMES_WAKEUP_SECONDS` in the `.env`. On Linux, Ctrl+C and SIGTERM cut the sleep at once.

## Logs

In server mode, every run of an extraction leaves its log in the workspace, named after the local time it started:
`data/logs/<extraction>/2026-12-27_06-00-00.log`. It says how each job went, with the whole error of the ones that
failed:

```
06:00:00 INFO    tienda: 3 jobs
06:00:01 INFO    tienda/clientes: done
06:00:01 INFO    tienda/historico: skipped, it is disabled
06:00:02 ERROR   tienda/ventas: failed
Traceback (most recent call last):
  ...
06:00:02 ERROR   tienda: 1 of 2 jobs failed (ventas)
```

Only what isn't part of a run goes to the screen (`docker compose logs hermes`): what is planned and for when, the
missed fires, and how each run ended.

`run` writes everything on the screen, and with `--log` it leaves the same files as the server. That of a single job has
its name behind: `2026-12-27_18-20-05_ventas.log`. If a log can't be written, the extraction runs all the same and its
log goes to the screen.

## The examples

`examples/extractions/` has two extractions to try and to start yours from. Copy what you want to the workspace.

| Job | Reads | Writes | When |
|---|---|---|---|
| `simpsons/personajes` | A character of a public API | `data/output/simpsons_personajes.csv` | When asked |
| `health/series_gimnasio` | The Excels of gym series left in `data/input/series_gimnasio/` (the valid rows of the `series_*` sheets) | A POST to `${DELIVERY_URL}/series_gimnasio` | Daily, 06:00 |
| `health/garmin_activities` | Yesterday's Garmin activities | `data/output/garmin/` | Disabled |
| `health/garmin_daily_summary` | Yesterday's summary, sleep, HRV, training readiness and weight | `data/output/garmin/` | Disabled |

**`health/series_gimnasio`** chains Hermes with whatever takes its files: any server that takes a POST, as
[Omnis](https://github.com/JuanDiegoBarrado/Omnis) does. `DELIVERY_URL` and `DELIVERY_AUTH` say which. With the
[input server](#uploading-files) on, there is an Excel of made-up series to try it:

```bash
mkdir -p workspace/data/input/series_gimnasio
curl -u uploader:change-me --data-binary @examples/input/series_gimnasio/ejemplo.xlsx \
  http://localhost:9001/input/series_gimnasio/ejemplo.xlsx
docker compose exec hermes python src/main.py run health/series_gimnasio
```

**The jobs of Garmin** log in with the tokens of a session of
[garminconnect](https://github.com/cyberjunky/python-garminconnect), which go in `data/garmin/`. Hermes doesn't keep
any password. To turn them on, put the tokens there and delete their `enabled: false`.

## Configuration

Every setting is an environment variable, read from `.env` when it isn't set (`.env.example` is the template; `.env`
is never committed).

| Variable | What it is | Default |
|---|---|---|
| `WORKSPACE_DIR` | Where your [workspace](#your-workspace) is, absolute or relative to the folder of Hermes | `./workspace` |
| `TZ` | Docker only: the time zone of the logs, and of the extractions that don't say theirs | `UTC` |
| `HERMES_WAKEUP_SECONDS` | In server mode, the longest it sleeps before checking the clock and the extractions again | `900` |
| `HERMES_UID` | Docker only: the user the containers run as, which has to own the workspace | `1000` |
| `COMPOSE_PROFILES` | Docker only: `input` to start the [input server](#uploading-files) | (not started) |
| `INPUT_USERS` | Who can upload files, as `name:password` pairs separated by commas | |
| `INPUT_PORT` | The port of the input server on this machine | `9001` |
| `ALERT_EMAIL` | Who gets an e-mail when an extraction fails in server mode | (no e-mails) |
| `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD` | The SMTP server the e-mails go through, and its user, who is also the sender. Gmail: `smtp.gmail.com` and an app password, not the account's | (no e-mails) |
| `SMTP_PORT` | `465` uses TLS, any other STARTTLS | `587` |

The e-mails are sent only when `ALERT_EMAIL`, `SMTP_HOST`, `SMTP_USER` and `SMTP_PASSWORD` are all set. Setting
only some logs a warning on start. Any other variable can be used in a job as
`${NAME}`: `DELIVERY_URL` and `DELIVERY_AUTH`, in `.env.example`, are those of the example `health/series_gimnasio`.

From the container, another service of the same machine is at `http://host.docker.internal:<its port>`.

## From version 1 to 2

Version 1 had every job in `jobs/`, each with its own schedule, and every transform in `transforms/`. Version 2 doesn't
read that layout: with it, Hermes doesn't start. In your workspace, for each group of jobs:

1. Create `extractions/<name>/`, and move its jobs to the `jobs/` of that folder and the files with their transforms to its
   `transforms/`. The transforms keep their names. A file that two extractions use has to be in both.
2. Create `extractions/<name>/<name>.yaml` with the `schedule` of its jobs, and delete it from each of them: a job with a
   `schedule` isn't valid. Jobs with different schedules go in different extractions.
3. Add `enabled: false` to the jobs that had no `schedule`, if you don't want them to run with the rest. They can still be
   run by hand.

Then delete the old `jobs/` and `transforms/`. Nothing changes in `data/` nor in the `.env`. In your scripts,
`run <job>` is now `run <extraction>/<job>`, and `serve` takes extractions.

## Layout

Hermes follows a hexagonal architecture: the domain and the use cases know nothing about YAML, HTTP or Garmin, and
every system or format is an adapter behind a port.

```
engine/
├── src/
│   ├── main.py               wires the adapters together and starts the CLI
│   ├── input_server.py       the server to upload files, which runs on its own
│   ├── domain/               Extraction, Job, Origin, Destination, Location, Schedule, Transformation
│   ├── application/
│   │   ├── ports/            what the use cases need: Reader, Writer, Parser, Serializer, Lister, Notifier, RunLog, repositories
│   │   ├── factories/        pick the adapter of each system or format
│   │   └── services/         the use cases: run a job, run an extraction, run the extractions that are due
│   └── infrastructure/
│       ├── adapters/         readers, writers, parsers, serializers, listers, the e-mail notifier, the logs, the repositories
│       └── cli/              run and serve
└── tests/
examples/                     two extractions and an Excel to copy to the workspace
workspace/                    yours
```

**Adding a system or a format** is an adapter and one line: write a class that implements its port (a `Reader`
takes its location's options as arguments and returns bytes), and add it to its factory in `engine/src/main.py`. The
jobs can use it straight away.

### Tests

```bash
.venv/bin/pip install -r engine/requirements-dev.txt
.venv/bin/python -m pytest engine
```

They need no network nor Docker. Every test starts with a docstring that says what it checks and what is broken if it
fails.

## License

Hermes is released under the [MIT License](LICENSE).

---

<sub>This README was written by Claude Opus 5.5 (Claude Code) and reviewed by Juan Diego Barrado Daganzo.</sub>
