#!/usr/bin/env python3
"""Inicializa el entorno: buckets S3 (lakeFS, Langfuse) + repo lakeFS `media` con rama main.
Idempotente. Uso: uv run python scripts/bootstrap.py
"""

import os

import boto3
import httpx

S3 = os.environ.get("STUDIO_S3_ENDPOINT", "http://localhost:8333")
BUCKET = os.environ.get("STUDIO_LAKEFS_BUCKET", "lakefs-media")
LAKEFS = os.environ.get("STUDIO_LAKEFS_ENDPOINT", "http://localhost:8000")
AUTH = (os.environ.get("STUDIO_LAKEFS_ACCESS_KEY", "AKIAIOSFOLQUICKSTART"),
        os.environ.get("STUDIO_LAKEFS_SECRET_KEY", "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"))
REPO = os.environ.get("STUDIO_LAKEFS_REPO", "media")

s3 = boto3.client("s3", endpoint_url=S3, aws_access_key_id=os.environ.get("STUDIO_S3_ACCESS_KEY", "studio"),
                  aws_secret_access_key=os.environ.get("STUDIO_S3_SECRET_KEY", "studio-secret"))
existing = [b["Name"] for b in s3.list_buckets().get("Buckets", [])]
for bucket in (BUCKET, os.environ.get("LANGFUSE_S3_EVENT_UPLOAD_BUCKET", "langfuse")):
    if bucket not in existing:
        s3.create_bucket(Bucket=bucket)
        print(f"bucket creado: {bucket}")

with httpx.Client(base_url=f"{LAKEFS}/api/v1", auth=AUTH, timeout=30) as c:
    if c.get(f"/repositories/{REPO}").status_code == 404:
        c.post("/repositories", json={"name": REPO, "storage_namespace": f"s3://{BUCKET}/{REPO}",
                                      "default_branch": "main"}).raise_for_status()
        print(f"repo lakeFS creado: {REPO}")
    print("ok: entorno listo")
