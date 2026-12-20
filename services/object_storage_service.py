"""
ObjectStorageService — Lightweight pure-Python S3-compatible client for Neon Object Storage.

Uses AWS Signature Version 4 (path-style addressing) over `requests` so Vercel stays
well under the 250 MB serverless bundle limit without pulling in boto3/botocore.

Environment variables (injected by Neon / `neon env pull`):
- AWS_ACCESS_KEY_ID
- AWS_SECRET_ACCESS_KEY
- AWS_ENDPOINT_URL_S3
- AWS_REGION
- NEON_STORAGE_BUCKET (optional, defaults to "uploads")
"""

import hashlib
import hmac
import os
import re
import uuid
from datetime import datetime, timezone
from urllib.parse import quote, urlencode, urlparse

import requests

# Ensure .env / .env.local are loaded locally without overriding existing env vars
import db as _db  # noqa: F401

_SAFE_KEY_CHARS_RE = re.compile(r"[^A-Za-z0-9._/\-]+")


def _hmac_sha256(key_bytes, msg_str):
    return hmac.new(key_bytes, msg_str.encode("utf-8"), hashlib.sha256).digest()


def _signing_key(secret_key, date_stamp, region, service="s3"):
    k_date = _hmac_sha256(("AWS4" + secret_key).encode("utf-8"), date_stamp)
    k_region = _hmac_sha256(k_date, region)
    k_service = _hmac_sha256(k_region, service)
    return _hmac_sha256(k_service, "aws4_request")


def _encode_path_segment(segment):
    return quote(str(segment), safe="-_.~")


def _encode_key(key):
    clean = str(key or "").lstrip("/")
    return "/".join(_encode_path_segment(part) for part in clean.split("/") if part)


def _sanitize_filename(filename):
    base = os.path.basename(str(filename or "file"))
    cleaned = _SAFE_KEY_CHARS_RE.sub("_", base).strip("._")
    return (cleaned or "upload.bin")[:120]


class ObjectStorageError(RuntimeError):
    """Raised when Neon Object Storage is unconfigured or returns an error."""


class ObjectStorageService:
    """Private branch-scoped S3 storage client for uploaded resumes and artifacts."""

    @staticmethod
    def _config():
        access_key = (os.environ.get("AWS_ACCESS_KEY_ID") or "").strip()
        secret_key = (os.environ.get("AWS_SECRET_ACCESS_KEY") or "").strip()
        endpoint = (os.environ.get("AWS_ENDPOINT_URL_S3") or "").strip().rstrip("/")
        region = (os.environ.get("AWS_REGION") or "us-east-1").strip()
        bucket = (os.environ.get("NEON_STORAGE_BUCKET") or "uploads").strip().strip("/")
        return access_key, secret_key, endpoint, region, bucket

    @staticmethod
    def is_configured():
        access_key, secret_key, endpoint, _, bucket = ObjectStorageService._config()
        return bool(access_key and secret_key and endpoint and bucket)

    @staticmethod
    def get_status():
        _, _, endpoint, region, bucket = ObjectStorageService._config()
        return {
            "provider": "neon_object_storage",
            "configured": ObjectStorageService.is_configured(),
            "bucket": bucket,
            "region": region,
            "has_endpoint": bool(endpoint),
        }

    @staticmethod
    def build_resume_key(filename, user_id=None):
        owner = f"user_{int(user_id)}" if user_id else "guest"
        safe_name = _sanitize_filename(filename)
        return f"audits/{owner}/{uuid.uuid4().hex}_{safe_name}"

    @staticmethod
    def _signed_request(method, key, body=b"", content_type=None, timeout=20):
        access_key, secret_key, endpoint, region, bucket = ObjectStorageService._config()
        if not (access_key and secret_key and endpoint and bucket):
            raise ObjectStorageError("Neon Object Storage env vars (AWS_*) are not configured.")

        parsed = urlparse(endpoint)
        base_path = parsed.path.rstrip("/")
        encoded_key = _encode_key(key)
        canonical_uri = f"{base_path}/{_encode_path_segment(bucket)}/{encoded_key}"
        url = f"{parsed.scheme}://{parsed.netloc}{canonical_uri}"

        now = datetime.now(timezone.utc)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = now.strftime("%Y%m%d")
        payload_bytes = body if isinstance(body, (bytes, bytearray)) else bytes(body or b"")
        payload_hash = hashlib.sha256(payload_bytes).hexdigest()

        canonical_headers_map = {
            "host": parsed.netloc,
            "x-amz-content-sha256": payload_hash,
            "x-amz-date": amz_date,
        }
        headers = {
            "x-amz-content-sha256": payload_hash,
            "x-amz-date": amz_date,
        }
        if content_type:
            canonical_headers_map["content-type"] = content_type
            headers["Content-Type"] = content_type

        sorted_header_keys = sorted(canonical_headers_map.keys())
        canonical_headers = "".join(f"{k}:{canonical_headers_map[k].strip()}\n" for k in sorted_header_keys)
        signed_headers = ";".join(sorted_header_keys)

        canonical_request = "\n".join([
            method.upper(),
            canonical_uri,
            "",  # empty query string
            canonical_headers,
            signed_headers,
            payload_hash,
        ])

        credential_scope = f"{date_stamp}/{region}/s3/aws4_request"
        string_to_sign = "\n".join([
            "AWS4-HMAC-SHA256",
            amz_date,
            credential_scope,
            hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
        ])

        sig_key = _signing_key(secret_key, date_stamp, region, "s3")
        signature = hmac.new(sig_key, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

        headers["Authorization"] = (
            f"AWS4-HMAC-SHA256 Credential={access_key}/{credential_scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        )

        resp = requests.request(
            method.upper(),
            url,
            data=payload_bytes if method.upper() == "PUT" else None,
            headers=headers,
            timeout=timeout,
        )
        return resp

    @staticmethod
    def put_object(key, data_bytes, content_type="application/octet-stream"):
        resp = ObjectStorageService._signed_request(
            "PUT", key, body=data_bytes, content_type=content_type
        )
        if resp.status_code not in (200, 201, 204):
            raise ObjectStorageError(f"Object upload failed (HTTP {resp.status_code}).")
        return {
            "key": key,
            "etag": resp.headers.get("ETag", "").strip('"'),
            "size": len(data_bytes),
            "content_type": content_type,
        }

    @staticmethod
    def get_object(key):
        resp = ObjectStorageService._signed_request("GET", key)
        if resp.status_code == 404:
            return None, ""
        if resp.status_code != 200:
            raise ObjectStorageError(f"Object download failed (HTTP {resp.status_code}).")
        return resp.content, resp.headers.get("Content-Type", "application/octet-stream")

    @staticmethod
    def head_object(key):
        resp = ObjectStorageService._signed_request("HEAD", key)
        if resp.status_code == 404:
            return {"exists": False}
        if resp.status_code != 200:
            raise ObjectStorageError(f"Object head failed (HTTP {resp.status_code}).")
        return {
            "exists": True,
            "content_length": int(resp.headers.get("Content-Length") or 0),
            "content_type": resp.headers.get("Content-Type", ""),
            "etag": resp.headers.get("ETag", "").strip('"'),
        }

    @staticmethod
    def delete_object(key):
        if not key:
            return False
        resp = ObjectStorageService._signed_request("DELETE", key)
        if resp.status_code in (200, 204):
            return True
        if resp.status_code == 404:
            return False
        raise ObjectStorageError(f"Object delete failed (HTTP {resp.status_code}).")

    @staticmethod
    def presign_get_url(key, expires_in=300):
        access_key, secret_key, endpoint, region, bucket = ObjectStorageService._config()
        if not (access_key and secret_key and endpoint and bucket):
            raise ObjectStorageError("Neon Object Storage env vars (AWS_*) are not configured.")

        parsed = urlparse(endpoint)
        base_path = parsed.path.rstrip("/")
        encoded_key = _encode_key(key)
        canonical_uri = f"{base_path}/{_encode_path_segment(bucket)}/{encoded_key}"

        now = datetime.now(timezone.utc)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = now.strftime("%Y%m%d")
        credential_scope = f"{date_stamp}/{region}/s3/aws4_request"

        query_params = [
            ("X-Amz-Algorithm", "AWS4-HMAC-SHA256"),
            ("X-Amz-Credential", f"{access_key}/{credential_scope}"),
            ("X-Amz-Date", amz_date),
            ("X-Amz-Expires", str(max(1, min(604800, int(expires_in))))),
            ("X-Amz-SignedHeaders", "host"),
        ]
        canonical_qs = "&".join(
            f"{quote(k, safe='-_.~')}={quote(v, safe='-_.~')}"
            for k, v in sorted(query_params, key=lambda pair: (pair[0], pair[1]))
        )
        canonical_headers = f"host:{parsed.netloc}\n"
        canonical_request = "\n".join([
            "GET",
            canonical_uri,
            canonical_qs,
            canonical_headers,
            "host",
            "UNSIGNED-PAYLOAD",
        ])
        string_to_sign = "\n".join([
            "AWS4-HMAC-SHA256",
            amz_date,
            credential_scope,
            hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
        ])
        sig_key = _signing_key(secret_key, date_stamp, region, "s3")
        signature = hmac.new(sig_key, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
        return f"{parsed.scheme}://{parsed.netloc}{canonical_uri}?{canonical_qs}&X-Amz-Signature={signature}"
