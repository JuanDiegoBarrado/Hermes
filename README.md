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

[What it is](#what-it-is) · [Quickstart](#quickstart) · [Your workspace](#your-workspace) · [Writing a job](#writing-a-job) ·
[Uploading files](#uploading-files) · [Server mode](#server-mode)

</div>

---

## What it is

Hermes is a small extraction service. A **job** reads data from an origin (a folder, a URL, S3, Garmin
Connect...), runs it through Python functions you write, and writes it to a destination in the format you choose.
Run a job once from the command line, or leave Hermes in **server mode** to run every job on its cron.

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

- **A job is data, not code**: its origin, its destination and its schedule live in `jobs/<job>.yaml`. Python is only
  for shaping the data, in plain functions in `transforms/`.
- **Everything of yours is in one folder**, the [workspace](#your-workspace): updating Hermes never touches it.
- **Folders work as landing zones**: a job can read every pending file of a folder and move each one to `done/` as
  soon as its output is written, so each run only sees what is pending.
- **Secrets stay out of the jobs**: `${VARIABLE}` in a job is read from the environment or the `.env`.
- **Failures don't go unnoticed**: a failed job e-mails you, and one broken job never stops the others.
- **Changes apply live**: the server reads the jobs and transforms again on every pass. Adding or editing a job
  needs no restart.

Hermes is one of the tools of [Pantheum](https://github.com/JuanDiegoBarrado/Pantheum), and needs none of the others.

## Quickstart

You need Docker with Compose v2 (or Python 3.11+, see [Without Docker](#without-docker)).

```bash
git clone https://github.com/JuanDiegoBarrado/Hermes.git
cd Hermes
cp .env.example .env
cp -r examples/jobs examples/transforms workspace/
docker compose up -d --build
```

Hermes is now in [server mode](#server-mode). Run one of the [examples](#the-examples) by hand, which reads a
character from a public API and keeps three of its columns:

```bash
docker compose exec hermes python src/main.py run simpsons_personajes
cat workspace/data/output/simpsons_personajes.csv
```

From here on, add your own jobs to `workspace/jobs/` and delete the examples you don't want. Hermes picks up the
changes by itself.

On Linux (a Raspberry Pi 5 included), `HERMES_UID` in the `.env` has to be the output of `id -u`. Hermes runs as that
user, so what it writes in the workspace is yours and not root's.

| Command | What it does |
|---|---|
| `python src/main.py run <job>` | Runs that job once, whether it has a schedule or `enabled` or not. |
| `python src/main.py serve` | Server mode: runs every job with a `schedule` and `enabled` on its cron, until Ctrl+C. |
| `python src/main.py serve <job> ...` | Server mode, but only for the jobs named, even disabled ones. |

### Without Docker

From the folder of Hermes, after copying the `.env` and the examples as above:

```bash
python -m venv .venv
.venv/bin/pip install -r engine/requirements.txt          # .venv\Scripts\pip on Windows
.venv/bin/python engine/src/main.py run simpsons_personajes
```

## Your workspace

`workspace/` is the only folder you touch. The repo has it empty and ignores what you put in it, so a `git pull`
never conflicts with your jobs.

```
workspace/
├── jobs/                 your jobs, one YAML each
├── transforms/           the functions they call
└── data/
    ├── input/            the files left for Hermes, in one folder per job
    ├── output/           what the jobs write with the system output
    └── garmin/           the tokens of your Garmin session, if you use it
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

A `WORKSPACE_DIR` that doesn't exist, or has no `jobs/` in it, is an error: Hermes doesn't start.

## Writing a job

A job is a YAML file in the `jobs/` of the workspace, and its name is the file name: `jobs/ventas.yaml` is the job
`ventas`.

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
schedule:                                       # optional: without it, the job only runs when asked
  cron: "0 6 * * *"                             # every day at 06:00
  timezone: Europe/Madrid                       # optional: the local time by default
enabled: true                                   # optional (true by default); false: serve skips it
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
between machines live in the `.env` and never in the repo.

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

## The examples

`examples/` has jobs to try and to start yours from. Copy what you want to the workspace.

| Job | Reads | Writes | When |
|---|---|---|---|
| `simpsons_personajes` | A character of a public API | `data/output/simpsons_personajes.csv` | When asked |
| `series_gimnasio` | The Excels of gym series left in `data/input/series_gimnasio/` (the valid rows of the `series_*` sheets) | A POST to `${DELIVERY_URL}/series_gimnasio` | Daily, 06:00 |
| `garmin_activities` | Yesterday's Garmin activities | `data/output/garmin/` | Disabled |
| `garmin_daily_summary` | Yesterday's summary, sleep, HRV, training readiness and weight | `data/output/garmin/` | Disabled |

**`series_gimnasio`** chains Hermes with whatever takes its files: any server that takes a POST, as
[Omnis](https://github.com/JuanDiegoBarrado/Omnis) does. `DELIVERY_URL` and `DELIVERY_AUTH` say which. With the
[input server](#uploading-files) on, there is an Excel of made-up series to try it:

```bash
mkdir -p workspace/data/input/series_gimnasio
curl -u uploader:change-me --data-binary @examples/input/series_gimnasio/ejemplo.xlsx \
  http://localhost:9001/input/series_gimnasio/ejemplo.xlsx
docker compose exec hermes python src/main.py run series_gimnasio
```

**The jobs of Garmin** log in with the tokens of a session of
[garminconnect](https://github.com/cyberjunky/python-garminconnect), which go in `data/garmin/`. Hermes doesn't keep
any password. To turn them on, put the tokens there and delete `enabled: false`.

## Configuration

Every setting is an environment variable, read from `.env` when it isn't set (`.env.example` is the template; `.env`
is never committed).

| Variable | What it is | Default |
|---|---|---|
| `WORKSPACE_DIR` | Where your [workspace](#your-workspace) is, absolute or relative to the folder of Hermes | `./workspace` |
| `TZ` | Docker only: the time zone of the jobs that don't say theirs | `UTC` |
| `HERMES_WAKEUP_SECONDS` | In server mode, the longest it sleeps before checking the clock and the jobs again | `900` |
| `HERMES_UID` | Docker only: the user the containers run as, which has to own the workspace | `1000` |
| `COMPOSE_PROFILES` | Docker only: `input` to start the [input server](#uploading-files) | (not started) |
| `INPUT_USERS` | Who can upload files, as `name:password` pairs separated by commas | |
| `INPUT_PORT` | The port of the input server on this machine | `9001` |
| `ALERT_EMAIL` | Who gets an e-mail when a job fails in server mode | (no e-mails) |
| `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD` | The SMTP server the e-mails go through, and its user, who is also the sender. Gmail: `smtp.gmail.com` and an app password, not the account's | (no e-mails) |
| `SMTP_PORT` | `465` uses TLS, any other STARTTLS | `587` |

The e-mails are sent only when `ALERT_EMAIL`, `SMTP_HOST`, `SMTP_USER` and `SMTP_PASSWORD` are all set. Setting
only some logs a warning on start. Any other variable can be used in a job as
`${NAME}`: `DELIVERY_URL` and `DELIVERY_AUTH`, in `.env.example`, are those of the example `series_gimnasio`.

From the container, another service of the same machine is at `http://host.docker.internal:<its port>`.

## Layout

Hermes follows a hexagonal architecture: the domain and the use cases know nothing about YAML, HTTP or Garmin, and
every system or format is an adapter behind a port.

```
engine/
├── src/
│   ├── main.py               wires the adapters together and starts the CLI
│   ├── input_server.py       the server to upload files, which runs on its own
│   ├── domain/               Job, Origin, Destination, Location, Schedule, Transformation
│   ├── application/
│   │   ├── ports/            what the use cases need: Reader, Writer, Parser, Serializer, Lister, Notifier, repositories
│   │   ├── factories/        pick the adapter of each system or format
│   │   └── services/         the use cases: run a job, run the jobs that are due
│   └── infrastructure/
│       ├── adapters/         readers, writers, parsers, serializers, listers, the e-mail notifier, the repositories
│       └── cli/              run and serve
└── tests/
examples/                     jobs, transforms and an Excel to copy to the workspace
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
