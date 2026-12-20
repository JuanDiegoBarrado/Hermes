"""Tests of the readers, writers and listers: the systems Hermes reads from and writes to."""

import datetime as dt
import io
import json
import re
import urllib.error

import pytest
from garminconnect import GarminConnectTooManyRequestsError

from domain.location import Location
from infrastructure.adapters.listers.local_filesystem_lister import LocalFilesystemLister
from infrastructure.adapters.readers import garmin_reader, s3_reader
from infrastructure.adapters.readers.filesystem_reader import FilesystemReader
from infrastructure.adapters.readers.garmin_reader import GarminReader
from infrastructure.adapters.readers.http_reader import HttpReader
from infrastructure.adapters.readers.s3_reader import S3Reader
from infrastructure.adapters.writers import s3_writer
from infrastructure.adapters.writers.filesystem_writer import FilesystemWriter
from infrastructure.adapters.writers.http_writer import HttpWriter
from infrastructure.adapters.writers.s3_writer import S3Writer


def test_writes_a_file_and_reads_it_back(tmp_path):
    """
    Checks: a file is written byte for byte, creating the folders it needs, and over the one there was.

    If it fails: a job couldn't write to a new folder, or would mix its output with the previous one.
    """
    path = str(tmp_path / "new" / "folder" / "out.csv")
    FilesystemWriter(path).write(b"a much longer first version")
    FilesystemWriter(path).write(b"\x00\r\n")

    assert FilesystemReader(path).read() == b"\x00\r\n"


def local(**options) -> LocalFilesystemLister:
    return LocalFilesystemLister(Location("filesystem", options))


def test_lists_the_files_that_match_by_name(tmp_path):
    """
    Checks: a pattern lists the files of its folder whose name matches, in order, each as a location with
    its path and the other options. Neither the folders nor what is inside them are listed.

    If it fails: a job would read files that aren't its own, or the ones already in done/.
    """
    for name in ("b.csv", "a.csv", "a.txt"):
        (tmp_path / name).touch()
    (tmp_path / "done.csv").mkdir()
    (tmp_path / "done.csv" / "old.csv").touch()

    items = local(pattern=f"{tmp_path.as_posix()}/*.csv", extra=1).items()

    assert [item.name for item in items] == ["a.csv", "b.csv"]
    assert items[0].location == Location("filesystem", {"path": f"{tmp_path.as_posix()}/a.csv", "extra": 1})


def test_a_folder_that_does_not_exist_has_nothing_pending(tmp_path):
    """
    Checks: a pattern in a folder that doesn't exist lists nothing.

    If it fails: a job would fail every day until its first file arrives.
    """
    assert local(pattern=f"{tmp_path.as_posix()}/missing/*.csv").items() == []


def test_a_processed_file_goes_to_done_with_the_time(tmp_path):
    """
    Checks: done() moves the file to done/, with the time it was processed in its name, and leaves the
    others.

    If it fails: a file would be read again on every run, or replace an earlier one with the same name.
    """
    (tmp_path / "a.csv").write_bytes(b"1")
    (tmp_path / "b.csv").write_bytes(b"2")
    lister = local(pattern=f"{tmp_path.as_posix()}/*.csv")

    lister.done(lister.items()[0])

    assert [item.name for item in lister.items()] == ["b.csv"]
    [moved] = (tmp_path / "done").iterdir()
    assert re.fullmatch(r"a_\d{14}\.csv", moved.name)
    assert moved.read_bytes() == b"1"


def test_a_file_given_by_its_path_is_not_moved(tmp_path):
    """
    Checks: with `path`, that file is the only item, and done() leaves it where it is.

    If it fails: a job that reads the same file every day would find it only the first time.
    """
    file = tmp_path / "a.csv"
    file.touch()
    lister = local(path=file.as_posix())

    [item] = lister.items()
    lister.done(item)

    assert item.name == "a.csv"
    assert file.exists()


@pytest.mark.parametrize("options", [{}, {"path": "a.csv", "pattern": "*.csv"}], ids=["neither", "both"])
def test_a_folder_needs_a_path_or_a_pattern(options):
    """
    Checks: a location with neither `path` nor `pattern`, or with both (the test id says which), fails
    with a ValueError.

    If it fails: a job that doesn't say what to read would read nothing, without an error.
    """
    with pytest.raises(ValueError):
        local(**options)


def test_reads_the_answer_of_a_url(web):
    """
    Checks: a GET with the headers of the job returns the body of the answer.

    If it fails: the jobs that read an API would get nothing, or couldn't authenticate.
    """
    web.answer = b"[1]"

    assert HttpReader(f"{web.url}/items?page=1", headers={"X-Key": "k"}).read() == b"[1]"
    [request] = web.requests
    assert (request.method, request.path, request.headers["X-Key"]) == ("GET", "/items?page=1", "k")


def test_delivers_the_bytes_to_a_url(web):
    """
    Checks: the bytes are sent as the body of a POST, or of the method the job says, with its headers and
    its user and password as HTTP Basic.

    If it fails: the destination would reject the delivery, or keep an altered file.
    """
    HttpWriter(f"{web.url}/raw/sales", headers={"X-Key": "k"}, basic_auth="jd:s3:cret").write(b"a\n1\n")
    HttpWriter(f"{web.url}/raw/sales", method="PUT").write(b"")

    first, second = web.requests
    assert (first.method, first.path, first.body) == ("POST", "/raw/sales", b"a\n1\n")
    assert (first.headers["X-Key"], first.headers["Authorization"]) == ("k", "Basic amQ6czM6Y3JldA==")
    assert second.method == "PUT"
    assert "Authorization" not in second.headers


def test_a_delivery_that_is_rejected_fails(web):
    """
    Checks: an answer of 401 when delivering, or of 500 when reading, is an error.

    If it fails: a file would be moved to done/ although nobody took it.
    """
    web.status = 401
    with pytest.raises(urllib.error.HTTPError):
        HttpWriter(web.url).write(b"x")
    web.status = 500
    with pytest.raises(urllib.error.HTTPError):
        HttpReader(web.url).read()


def test_basic_auth_needs_a_user_and_a_password():
    """
    Checks: basic_auth without a colon fails with a ValueError.

    If it fails: a password written alone would be sent as a user, and the delivery be rejected far from
    its cause.
    """
    with pytest.raises(ValueError):
        HttpWriter("http://example.com", basic_auth="secret")


def test_reads_and_writes_s3_objects(monkeypatch):
    """
    Checks: the writer puts the bytes in the bucket and key of the job, and the reader gets them.

    If it fails: the jobs that use S3 would read or overwrite another object.
    """
    objects = {}

    class Client:
        def put_object(self, Bucket, Key, Body):
            objects[Bucket, Key] = Body

        def get_object(self, Bucket, Key):
            return {"Body": io.BytesIO(objects[Bucket, Key])}

    # Both modules share the same boto3
    assert s3_reader.boto3 is s3_writer.boto3
    monkeypatch.setattr(s3_writer.boto3, "client", lambda service: Client())

    S3Writer(bucket="b", key="k/x.csv").write(b"1")

    assert objects == {("b", "k/x.csv"): b"1"}
    assert S3Reader(bucket="b", key="k/x.csv").read() == b"1"


class FakeGarmin:
    """Stands in for garminconnect's client: answers with what it was asked."""

    failing: dict[str, Exception] = {}
    tokenstore: str | None = None

    def login(self, tokenstore):
        FakeGarmin.tokenstore = tokenstore

    def get_activities_by_date(self, start, end):
        return [{"activityId": 1, "start": start, "end": end}]

    def __getattr__(self, name):
        def answer(day):
            if name in self.failing:
                raise self.failing[name]
            return {"asked": name, "day": day}

        answer.__name__ = name
        return answer


@pytest.fixture
def garmin(monkeypatch):
    monkeypatch.setattr(garmin_reader, "Garmin", FakeGarmin)
    monkeypatch.setattr(FakeGarmin, "failing", {})
    return FakeGarmin


def test_reads_the_activities_of_the_days_asked(garmin, tmp_path):
    """
    Checks: with date and days, the activities asked for are those of the days that end in that date,
    logging in with the tokens of the folder given.

    If it fails: days would be skipped or repeated, or the login would look for the tokens elsewhere.
    """
    reader = GarminReader("activities", date="2026-03-10", days=3, tokenstore=str(tmp_path))

    assert json.loads(reader.read()) == [{"activityId": 1, "start": "2026-03-08", "end": "2026-03-10"}]
    assert garmin.tokenstore == str(tmp_path)


@pytest.mark.parametrize("date, days_ago", [("today", 0), ("yesterday", 1)])
def test_understands_today_and_yesterday(garmin, date, days_ago):
    """
    Checks: "today" and "yesterday" are those days on this machine.

    If it fails: the daily jobs would read another day's data.
    """
    [activity] = json.loads(GarminReader("activities", date=date).read())

    assert activity["end"] == (dt.date.today() - dt.timedelta(days=days_ago)).isoformat()


def test_reads_a_summary_per_day_and_leaves_empty_what_is_missing(garmin):
    """
    Checks: the daily summary is one object per day with the answer of each endpoint. One that fails is
    left as null.

    If it fails: a day without sleep data, say, would leave the whole day without any.
    """
    garmin.failing = {"get_sleep_data": KeyError("no sleep")}

    days = json.loads(GarminReader("daily_summary", date="2026-03-10", days=2).read())

    assert [day["date"] for day in days] == ["2026-03-09", "2026-03-10"]
    assert days[1]["summary"] == {"asked": "get_user_summary", "day": "2026-03-10"}
    assert days[1]["sleep"] is None
    assert days[1]["hrv"]["asked"] == "get_hrv_data"


@pytest.mark.parametrize(
    "failing",
    [
        pytest.param({"get_user_summary": KeyError("down")}, id="no summary"),
        pytest.param({"get_sleep_data": GarminConnectTooManyRequestsError("slow down")}, id="too many requests"),
    ],
)
def test_the_daily_summary_fails_without_what_it_needs(garmin, failing):
    """
    Checks: without the day's summary, or when Garmin rejects the requests (the test id says which), the
    read fails.

    If it fails: an empty day would be delivered as if it were the real one.
    """
    garmin.failing = failing

    with pytest.raises((KeyError, GarminConnectTooManyRequestsError)):
        GarminReader("daily_summary", date="2026-03-10").read()


def test_rejects_a_garmin_dataset_that_does_not_exist():
    """
    Checks: a dataset other than activities and daily_summary fails with a ValueError.

    If it fails: a mistyped dataset would read the daily summary.
    """
    with pytest.raises(ValueError):
        GarminReader("sleep")
