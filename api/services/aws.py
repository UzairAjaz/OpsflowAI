from __future__ import annotations

import json

import boto3
from botocore.config import Config

from app.config import settings


def sqs_client():
    session = boto3.Session(
        profile_name=settings.aws_profile or None,
        region_name=settings.aws_region,
    )
    return session.client(
        "sqs",
        config=Config(
            connect_timeout=2,
            read_timeout=2,
            retries={"max_attempts": 1},
        ),
    )


def queue_depth(client, queue_url: str) -> int:
    attributes = client.get_queue_attributes(
        QueueUrl=queue_url,
        AttributeNames=["ApproximateNumberOfMessages"],
    ).get("Attributes", {})
    return int(attributes.get("ApproximateNumberOfMessages", "0"))


def resolve_dlq_url(client) -> str | None:
    if settings.sqs_dlq_queue_url:
        return settings.sqs_dlq_queue_url
    if not settings.sqs_alert_queue_url:
        return None

    attributes = client.get_queue_attributes(
        QueueUrl=settings.sqs_alert_queue_url,
        AttributeNames=["RedrivePolicy"],
    ).get("Attributes", {})
    raw_policy = attributes.get("RedrivePolicy")
    if not raw_policy:
        return None
    try:
        policy = json.loads(raw_policy)
    except (TypeError, json.JSONDecodeError):
        return None
    arn = policy.get("deadLetterTargetArn")
    if not arn:
        return None
    name = str(arn).rsplit(":", 1)[-1]
    return client.get_queue_url(QueueName=name).get("QueueUrl")


def dlq_depth() -> int | None:
    client = sqs_client()
    url = resolve_dlq_url(client)
    if not url:
        return None
    return queue_depth(client, url)


__all__ = ["dlq_depth", "queue_depth", "resolve_dlq_url", "sqs_client"]
