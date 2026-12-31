import json
import os
import time
import uuid

import pytest

from hgraph_position.deals import read_deals
from hgraph_position.feed import Feed, FeedProblem, kafka_topic
from hgraph_position.journal import Journal
from hgraph_position.risk import Risks

KAFKA = os.environ.get("TEST_KAFKA", "")


class FakeTopic:
    def __init__(self, *polls):
        self._polls = list(polls)

    def poll(self):
        found = self._polls.pop(0) if self._polls else []
        if isinstance(found, Exception):
            raise found
        return found

    def is_read(self):
        return not self._polls

    def close(self):
        pass


def _until(check, seconds=20.0):
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, "It did not happen in time"
        time.sleep(0.01)


@pytest.fixture
def run():
    feeds = []

    def _run(connect, journal):
        feed = Feed(connect, journal.add, retry_seconds=0.01)
        feeds.append(feed)
        feed.start()
        return feed

    yield _run
    for feed in feeds:
        feed.stop()


@pytest.fixture
def path(tmp_path):
    return tmp_path / "deals.jsonl"


def test_a_message_is_kept_once_even_after_a_restart(path):
    assert Journal(path).add([b'{"a": 1}', b'{"a": 1}', b'{"a": 2}']) == 2
    assert Journal(path).add([b'{"a": 1}', b'{"a": 3}']) == 1
    assert path.read_text() == '{"a": 1}\n{"a": 2}\n{"a": 3}\n'


def test_a_message_over_several_lines_stays_one(path):
    Journal(path).add([b'{\r\n  "a": 1\n}', '{"name": "A\u2028B"}'.encode()])
    first, second, _ = path.read_text().split("\n")
    assert (json.loads(first), json.loads(second)) == ({"a": 1}, {"name": "A\u2028B"})


def test_a_line_cut_short_by_a_crash_does_not_spoil_the_next(path):
    path.write_text('{"a": 1}\n{"a": ')
    journal = Journal(path)
    journal.add([b'{"a": 2}'])
    journal.add([b'{"a": 3}'])
    assert path.read_text() == '{"a": 1}\n{"a": \n{"a": 2}\n{"a": 3}\n'


def test_the_feed_warns_until_everything_sent_is_read(path, run):
    is_let_through = False

    class Slow(FakeTopic):
        def is_read(self):
            return is_let_through

    feed = run(lambda: Slow([b'{"a": 1}']), Journal(path))
    _until(lambda: path.exists() and path.read_text())
    assert "some may be missing" in feed.warning
    is_let_through = True
    _until(lambda: feed.warning == "")


def test_the_feed_says_what_is_wrong_and_recovers(path, run):
    topics = [FakeTopic([b'{"a": 1}'], FeedProblem("The line is down"))]
    feed = run(lambda: topics.pop(0) if topics else FakeTopic(FeedProblem("The line is down")), Journal(path))
    _until(lambda: feed.warning == "New deals are not arriving: The line is down")
    topics.append(FakeTopic([b'{"a": 1}', b'{"a": 2}']))
    _until(lambda: path.read_text() == '{"a": 1}\n{"a": 2}\n')


def test_the_screen_is_not_told_what_an_unknown_error_names(path, run, caplog):
    def connect():
        raise OSError("No such file: '/secrets/broker.key'")

    feed = run(connect, Journal(path))
    _until(lambda: "not arriving" in feed.warning)
    assert feed.warning == "New deals are not arriving: the log of the server says why"
    assert "/secrets/broker.key" in caplog.text


needs_kafka = pytest.mark.skipif(not KAFKA, reason="TEST_KAFKA is not set")


@needs_kafka
def test_deals_arrive_from_a_real_broker_and_are_read_again_after_a_restart(path, tmp_path, run):
    from kafka import KafkaProducer
    from kafka.admin import KafkaAdminClient, NewTopic

    name = f"deals-{uuid.uuid4()}"
    admin = KafkaAdminClient(bootstrap_servers=KAFKA)
    admin.create_topics([NewTopic(name=name, num_partitions=3, replication_factor=1)])
    admin.close()
    producer = KafkaProducer(bootstrap_servers=KAFKA)

    def send(number):
        producer.send(name, json.dumps({"reference": f"D{number}"}).encode(), key=str(number).encode()).get(10)

    for number in range(5):
        send(number)
    feed = run(lambda: kafka_topic({"bootstrap_servers": KAFKA}, name), Journal(path))
    _until(lambda: feed.warning == "")
    assert len(path.read_text().splitlines()) == 5
    send(5)
    _until(lambda: len(path.read_text().splitlines()) == 6)
    producer.close()

    other = tmp_path / "other.jsonl"
    second = run(lambda: kafka_topic({"bootstrap_servers": KAFKA}, name), Journal(other))
    _until(lambda: second.warning == "")
    assert sorted(other.read_text().splitlines()) == sorted(path.read_text().splitlines())
    assert len(read_deals(other.read_text().split("\n"))[1]) == 6  # they are not whole deals, and are named


@needs_kafka
def test_risk_arrives_from_a_real_broker_and_the_latest_counts(run):
    from kafka import KafkaProducer
    from kafka.admin import KafkaAdminClient, NewTopic

    name = f"risk-{uuid.uuid4()}"
    admin = KafkaAdminClient(bootstrap_servers=KAFKA)
    admin.create_topics([NewTopic(name=name, num_partitions=3, replication_factor=1)])
    admin.close()
    producer = KafkaProducer(bootstrap_servers=KAFKA)
    message = {"reference": "D1", "version": 1, "unit": "MMBTU", "currency": "USD", "figures": []}
    for hour in (10, 12, 11):
        found = {**message, "asOf": f"2026-12-31T{hour}:00:00Z"}
        producer.send(name, json.dumps(found).encode(), key=str(hour).encode()).get(10)
    producer.close()
    risks = Risks()
    feed = run(lambda: kafka_topic({"bootstrap_servers": KAFKA}, name), risks)
    _until(lambda: feed.warning == "")
    assert risks.latest()["D1"].as_of.hour == 12


@needs_kafka
def test_a_topic_that_does_not_exist_is_said_and_not_made():
    name = f"none-{uuid.uuid4()}"
    for _ in range(2):
        with pytest.raises(FeedProblem, match=f"no topic called {name}"):
            kafka_topic({"bootstrap_servers": KAFKA}, name)


def test_a_broker_that_is_not_there_is_an_error(monkeypatch):
    monkeypatch.setattr("hgraph_position.feed._KAFKA_TIMEOUT_MS", 500)
    with pytest.raises(Exception):
        kafka_topic({"bootstrap_servers": "127.0.0.1:1"}, "deals")
