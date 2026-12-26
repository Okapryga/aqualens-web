"""
Komponen keamanan OOP untuk AquaLens AI:
- PasswordHasher: hashing kata sandi berbasis scrypt + salt acak (kompatibel mundur dengan hash SHA-256 lama)
- RateLimiter: pembatas laju permintaan (anti brute-force & anti DoS)
- ImageValidator: validasi & sanitasi file gambar upload menggunakan Pillow
"""

from __future__ import annotations

import hashlib
import hmac
import io
import secrets
import threading
import time
from collections import defaultdict, deque

from PIL import Image, UnidentifiedImageError


class PasswordHasher:
    """Hashing kata sandi modern menggunakan scrypt dengan salt unik per akun."""

    SCHEME = "scrypt"
    LEGACY_SALT = "aqualens_salt_2026"
    N = 2**14
    R = 8
    P = 1
    DKLEN = 32

    @classmethod
    def hash(cls, raw_password: str) -> str:
        salt = secrets.token_bytes(16)
        derived = hashlib.scrypt(
            raw_password.encode("utf-8"),
            salt=salt,
            n=cls.N,
            r=cls.R,
            p=cls.P,
            dklen=cls.DKLEN,
        )
        return f"{cls.SCHEME}${salt.hex()}${derived.hex()}"

    @classmethod
    def _legacy_hash(cls, raw_password: str) -> str:
        return hashlib.sha256(f"{cls.LEGACY_SALT}:{raw_password}".encode("utf-8")).hexdigest()

    @classmethod
    def verify(cls, raw_password: str, stored_hash: str) -> tuple[bool, bool]:
        """
        Verifikasi kata sandi.
        Mengembalikan (is_valid, needs_rehash).
        Hash SHA-256 lama tetap diterima lalu ditandai needs_rehash=True agar otomatis di-upgrade.
        """
        if not stored_hash:
            return False, False

        if stored_hash.startswith(f"{cls.SCHEME}$"):
            parts = stored_hash.split("$")
            if len(parts) != 3:
                return False, False
            try:
                salt = bytes.fromhex(parts[1])
                expected = bytes.fromhex(parts[2])
            except ValueError:
                return False, False
            derived = hashlib.scrypt(
                raw_password.encode("utf-8"),
                salt=salt,
                n=cls.N,
                r=cls.R,
                p=cls.P,
                dklen=cls.DKLEN,
            )
            return hmac.compare_digest(derived, expected), False

        # Kompatibilitas mundur dengan hash SHA-256 lama di DB
        legacy = cls._legacy_hash(raw_password)
        if hmac.compare_digest(legacy, stored_hash):
            return True, True
        return False, False


class RateLimiter:
    """Sliding-window rate limiter berbasis memori (thread-safe)."""

    def __init__(self) -> None:
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, max_requests: int, window_seconds: int) -> bool:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            if len(self._buckets) > 512:
                stale = [k for k, dq in self._buckets.items() if not dq or dq[-1] < cutoff]
                for k in stale:
                    del self._buckets[k]
            q = self._buckets[key]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= max_requests:
                return False
            q.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


class ImageValidator:
    """Validasi isi biner gambar (bukan hanya Content-Type) dan sanitasi avatar."""

    ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP", "BMP"}

    @classmethod
    def validate_image_bytes(cls, raw_bytes: bytes, max_bytes: int) -> str:
        """Memastikan bytes benar-benar gambar valid dan mengembalikan formatnya."""
        if not raw_bytes:
            raise ValueError("File gambar kosong.")
        if len(raw_bytes) > max_bytes:
            mb = max_bytes // (1024 * 1024)
            raise ValueError(f"Ukuran gambar melebihi batas {mb} MB.")
        try:
            with Image.open(io.BytesIO(raw_bytes)) as img:
                fmt = (img.format or "").upper()
                img.verify()
        except (UnidentifiedImageError, OSError, ValueError, ModuleNotFoundError) as exc:
            raise ValueError("File yang diunggah bukan gambar yang valid.") from exc

        if fmt not in cls.ALLOWED_FORMATS:
            raise ValueError("Format gambar tidak didukung. Gunakan JPG, PNG, WEBP, atau BMP.")
        return fmt

    @classmethod
    def sanitize_avatar(cls, raw_bytes: bytes, max_bytes: int = 5 * 1024 * 1024, max_dim: int = 512) -> bytes:
        """
        Validasi gambar avatar, hapus metadata EXIF/payload tersembunyi dengan re-encode JPEG/PNG,
        dan perkecil dimensi maksimal 512x512.
        """
        cls.validate_image_bytes(raw_bytes, max_bytes=max_bytes)
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img = img.convert("RGB")
            img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
            out = io.BytesIO()
            img.save(out, format="JPEG", quality=88, optimize=True)
            return out.getvalue()
