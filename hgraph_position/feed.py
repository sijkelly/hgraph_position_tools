"""
Keeps receiving messages from a Kafka topic, on a background thread.

The topic is read from its start every time, and what is already held is skipped.  So nothing is missed after a
restart, and nothing here can take a message away from whatever else reads the topic.
"""

import logging
import threading
import time
from typing import Any, Callable, Mapping, Protocol

__all__ = ("Feed", "FeedProblem", "Topic", "kafka_topic")

logger = logging.getLogger(__name__)

_CHECK_SECONDS = 5.0
_KAFKA_TIMEOUT_MS = 10_000


class FeedProblem(ConnectionError):
    """What is wrong with a topic, in words that anybody using the screen may read."""


class Topic(Protocol):
    def poll(self) -> list[bytes]:
        """Wait up to about half a second for messages."""

    def is_read(self) -> bool:
        """Say whether everything sent so far has been polled.  Raises if the topic cannot be reached."""

    def close(self) -> None: ...


class Feed:
    """
    :param connect: Opens the topic at its start.  Called again after a failure.
    :param keep: Takes the messages.  They must be safe once it returns.
    :param what: What the messages are, in the plural, to say on the screen.
    :param retry_seconds: How long to wait after a failure.
    """

    def __init__(
        self,
        connect: Callable[[], Topic],
        keep: Callable[[list[bytes]], Any],
        *,
        what: str = "deals",
        retry_seconds: float = 5.0,
    ):
        self._connect = connect
        self._keep = keep
        self._what = what
        self._retry_seconds = retry_seconds
        self._stopping = threading.Event()
        self._thread = threading.Thread(target=self._run, name=f"{what} feed", daemon=True)
        self._warning = f"Still reading the {what} sent so far, so some may be missing"

    @property
    def warning(self) -> str:
        """Why messages may be missing, or empty if they are arriving."""
        return self._warning

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stopping.set()
        self._thread.join(timeout=30)

    def _run(self) -> None:
        while not self._stopping.is_set():
            topic = None
            try:
                topic = self._connect()
                self._read(topic)
            except Exception as exc:  # whatever is wrong, keep trying and say so on the screen
                logger.warning("New %s are not arriving: %s", self._what, exc)
                # The text of any other error may name files or accounts, which are not for the screen
                why = exc if isinstance(exc, FeedProblem) else "the log of the server says why"
                self._warning = f"New {self._what} are not arriving: {why}"
                self._stopping.wait(self._retry_seconds)
            finally:
                if topic is not None:
                    topic.close()

    def _read(self, topic: Topic) -> None:
        check_at = 0.0
        while not self._stopping.is_set():
            messages = topic.poll()
            if messages:
                self._keep(messages)
            if time.monotonic() >= check_at:
                is_read = topic.is_read()
                if is_read:
                    self._warning = ""
                check_at = time.monotonic() + (_CHECK_SECONDS if is_read else 0.5)


def kafka_topic(connection: Mapping[str, Any], name: str) -> Topic:
    """
    :param connection: Where the broker is and how to sign in to it, for a ``KafkaConsumer``.
    :raises FeedProblem: If the topic does not exist.
    """
    from kafka import KafkaConsumer, TopicPartition

    consumer = KafkaConsumer(
        **connection,
        group_id=None,
        enable_auto_commit=False,
        auto_offset_reset="earliest",
        allow_auto_create_topics=False,
        request_timeout_ms=_KAFKA_TIMEOUT_MS,
        bootstrap_timeout_ms=_KAFKA_TIMEOUT_MS,
    )

    def partitions() -> list[Any]:
        return [TopicPartition(name, each) for each in sorted(consumer.partitions_for_topic(name) or ())]

    class KafkaTopic:
        def __init__(self) -> None:
            self._partitions = partitions()
            if not self._partitions:
                raise FeedProblem(f"There is no topic called {name}")
            consumer.assign(self._partitions)
            consumer.seek_to_beginning()

        def poll(self) -> list[bytes]:
            found = consumer.poll(timeout_ms=500)
            return [record.value for records in found.values() for record in records if record.value is not None]

        def is_read(self) -> bool:
            if partitions() != self._partitions:
                raise FeedProblem(f"{name} has changed, so it is being read again")
            ends = consumer.end_offsets(self._partitions)
            return all((consumer.position(each) or 0) >= end for each, end in ends.items())

        def close(self) -> None:
            consumer.close()

    try:
        return KafkaTopic()
    except Exception:
        consumer.close()
        raise
