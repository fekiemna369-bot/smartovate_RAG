"""Factories for the boto3 clients used by the application."""

import boto3
from botocore.config import Config


def bedrock_runtime_client(region: str):
    """Bedrock runtime client with botocore's adaptive client-side rate limiting.

    Application-level retries (see ``resilience.py``) come on top of these.
    """
    config = Config(
        region_name=region,
        retries={"max_attempts": 3, "mode": "adaptive"},
        read_timeout=60,
        connect_timeout=10,
    )
    return boto3.client("bedrock-runtime", config=config)


def s3_client(region: str):
    """S3 client using SigV4 (required for presigned URLs on recent buckets)."""
    return boto3.client(
        "s3", config=Config(region_name=region, signature_version="s3v4")
    )
