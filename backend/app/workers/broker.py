"""Dramatiq broker configuration (Redis).

Dramatiq was chosen over Celery for its smaller surface area, sane defaults
(acks-late, retries with backoff) and simple actor model - see docs/architecture.md.
"""

import dramatiq
from dramatiq.brokers.redis import RedisBroker
from dramatiq.brokers.stub import StubBroker

from app.core.config import get_settings


def setup_broker() -> dramatiq.Broker:
    s = get_settings()
    broker: dramatiq.Broker = StubBroker() if s.environment == "test" else RedisBroker(url=s.redis_url)
    dramatiq.set_broker(broker)
    return broker


broker = setup_broker()
