from __future__ import annotations

import hashlib
import hmac
import io
import re
import time
import uuid
from pathlib import Path
from urllib.parse import quote

from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import PROJECT_ROOT, settings
from observability.logging import get_logger

log = get_logger(stage="api.avatar_storage")

_ALLOWED_CONTENT_TYPES = {"image/png", "image/jpeg", "image/webp", "application/octet-stream", ""}
_ALLOWED_FORMATS = {"PNG", "JPEG", "WEBP"}
_KEY_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\.png$")
_TENANT_SAFE = re.compile(r"[^A-Za-z0-9_.-]+")


class AvatarValidationError(ValueError):
    pass


class AvatarStorageError(RuntimeError):
    pass


def process_avatar_image(data: bytes, content_type: str | None = None) -> tuple[bytes, str]:
    """Validate, orient, strip metadata, resize, and re-encode an uploaded avatar as PNG."""
    if not data:
        raise AvatarValidationError("Avatar image is empty.")
    if len(data) > settings.avatar_max_upload_bytes:
        raise AvatarValidationError(
            f"Avatar image must be {settings.avatar_max_upload_bytes // 1024} KB or smaller."
        )
    normalized_type = (content_type or "").split(";", 1)[0].strip().lower()
    if normalized_type not in _ALLOWED_CONTENT_TYPES:
        raise AvatarValidationError("Unsupported image type. Upload a PNG, JPEG, or WebP image.")

    try:
        with Image.open(io.BytesIO(data)) as image:
            image_format = (image.format or "").upper()
            if image_format not in _ALLOWED_FORMATS:
                raise AvatarValidationError(
                    "Unsupported image format. Upload a PNG, JPEG, or WebP image."
                )
            width, height = image.size
            if width <= 0 or height <= 0:
                raise AvatarValidationError("Avatar image has invalid dimensions.")
            if max(width, height) > settings.avatar_max_dimension:
                raise AvatarValidationError(
                    f"Avatar dimensions must be {settings.avatar_max_dimension}x"
                    f"{settings.avatar_max_dimension} or smaller."
                )
            try:
                image.load()
            except Exception as exc:
                raise AvatarValidationError("Avatar image could not be decoded.") from exc
            try:
                oriented = ImageOps.exif_transpose(image)
            except Exception:
                oriented = image
            has_alpha = oriented.mode in {"RGBA", "LA"} or "transparency" in oriented.info
            target_mode = "RGBA" if has_alpha else "RGB"
            if oriented.mode != target_mode:
                oriented = oriented.convert(target_mode)
            oriented.thumbnail(
                (settings.avatar_thumbnail_size, settings.avatar_thumbnail_size),
                Image.Resampling.LANCZOS,
            )
            output = io.BytesIO()
            # Re-encoding as PNG strips EXIF/metadata and avoids SVG/GIF script vectors.
            oriented.save(output, format="PNG", optimize=True)
            return output.getvalue(), "image/png"
    except AvatarValidationError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
        raise AvatarValidationError("Invalid or corrupted avatar image.") from exc


def _storage_root() -> Path:
    root = Path(settings.avatar_upload_dir).expanduser()
    if not root.is_absolute():
        root = PROJECT_ROOT / root
    root.mkdir(parents=True, exist_ok=True)
    return root.resolve()


def _s3_key(key: str) -> str:
    prefix = settings.avatar_s3_prefix.strip("/")
    return f"{prefix}/{key}" if prefix else key


def _s3_client():
    if settings.avatar_storage_backend != "s3":
        raise AvatarStorageError("Avatar storage is not S3-backed")
    if not settings.avatar_s3_bucket:
        raise AvatarStorageError("AVATAR_S3_BUCKET is not configured")
    try:
        import boto3

        session_kwargs: dict[str, str] = {}
        profile = settings.avatar_s3_profile or settings.aws_profile
        if profile:
            session_kwargs["profile_name"] = profile
        region = settings.avatar_s3_region or settings.aws_region
        if region:
            session_kwargs["region_name"] = region
        session = boto3.Session(**session_kwargs)
        return session.client(
            "s3",
            endpoint_url=settings.avatar_s3_endpoint_url or None,
        )
    except Exception as exc:
        raise AvatarStorageError(f"Avatar S3 storage is unavailable: {exc}") from exc


def save_avatar_image(
    *,
    tenant_id: str,
    user_id: uuid.UUID,
    data: bytes,
    content_type: str | None = None,
) -> tuple[str, str]:
    processed, mime = process_avatar_image(data, content_type)
    safe_tenant = _TENANT_SAFE.sub("_", tenant_id or "tenant")[:64] or "tenant"
    key = f"{safe_tenant}/{user_id}-{uuid.uuid4().hex}.png"
    if settings.avatar_storage_backend == "s3":
        try:
            client = _s3_client()
            client.put_object(
                Bucket=settings.avatar_s3_bucket,
                Key=_s3_key(key),
                Body=processed,
                ContentType=mime,
                CacheControl="private, max-age=3600",
            )
        except AvatarStorageError:
            raise
        except Exception as exc:
            raise AvatarStorageError(f"Could not store avatar upload: {exc}") from exc
    else:
        target = _storage_root() / key
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(processed)
    return key, mime


def delete_avatar_key(key: str | None) -> None:
    if not key or not _KEY_PATTERN.match(key):
        return
    try:
        if settings.avatar_storage_backend == "s3":
            client = _s3_client()
            client.delete_object(
                Bucket=settings.avatar_s3_bucket,
                Key=_s3_key(key),
            )
        else:
            target = (_storage_root() / key).resolve()
            root = _storage_root()
            if root in target.parents and target.is_file():
                target.unlink()
    except Exception as exc:
        log.bind(key=key, error=str(exc)).warning("failed to delete stored avatar")


def _signing_key() -> bytes:
    secret = settings.secrets_encryption_key or settings.auth_jwt_secret
    return hashlib.sha256(secret.encode("utf-8")).digest()


def _signature(key: str, expires: int) -> str:
    return hmac.new(
        _signing_key(),
        f"{key}|{expires}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def resolve_avatar_url(
    avatar_url: str | None,
    avatar_storage_key: str | None,
) -> str | None:
    if avatar_url:
        return avatar_url
    if avatar_storage_key:
        try:
            return signed_avatar_url(avatar_storage_key)
        except AvatarStorageError as exc:
            log.bind(error=str(exc)).warning(
                "could not sign stored avatar URL; falling back to initials"
            )
    return None


def signed_avatar_url(key: str, *, ttl_seconds: int | None = None) -> str:
    ttl = max(60, int(ttl_seconds or settings.avatar_signed_url_ttl_seconds))
    if settings.avatar_storage_backend == "s3":
        try:
            client = _s3_client()
            return str(
                client.generate_presigned_url(
                    "get_object",
                    Params={
                        "Bucket": settings.avatar_s3_bucket,
                        "Key": _s3_key(key),
                    },
                    ExpiresIn=ttl,
                )
            )
        except AvatarStorageError:
            raise
        except Exception as exc:
            raise AvatarStorageError(f"Could not sign avatar URL: {exc}") from exc
    expires = int(time.time()) + ttl
    signature = _signature(key, expires)
    encoded = quote(key, safe="/")
    return (
        f"/api/v1/users/avatars/{encoded}"
        f"?expires={expires}&signature={signature}"
    )


def verify_signed_avatar(key: str, *, expires: int, signature: str) -> bool:
    if not key or not _KEY_PATTERN.match(key):
        return False
    if not signature:
        return False
    if expires < int(time.time()):
        return False
    expected = _signature(key, int(expires))
    return hmac.compare_digest(expected, signature.strip())


def local_avatar_path(key: str) -> Path | None:
    if not _KEY_PATTERN.match(key):
        return None
    root = _storage_root()
    candidate = (root / key).resolve()
    if root not in candidate.parents or not candidate.is_file():
        return None
    return candidate


def s3_download_redirect(key: str) -> str:
    if not _KEY_PATTERN.match(key):
        raise AvatarStorageError("Invalid avatar key")
    client = _s3_client()
    return str(
        client.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": settings.avatar_s3_bucket,
                "Key": _s3_key(key),
            },
            ExpiresIn=300,
        )
    )


__all__ = [
    "AvatarStorageError",
    "AvatarValidationError",
    "delete_avatar_key",
    "local_avatar_path",
    "process_avatar_image",
    "resolve_avatar_url",
    "s3_download_redirect",
    "save_avatar_image",
    "signed_avatar_url",
    "verify_signed_avatar",
]
