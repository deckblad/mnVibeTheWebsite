"""Verify passwords migrated from Drupal so members keep their login.

The importer stores each Drupal hash unchanged behind a Django algorithm
prefix. On the first successful login Django re-hashes the password with its
default hasher, so these classes are needed at most once per user.

* ``$2y$...`` (PHP ``password_hash`` bcrypt, Drupal 10)
  -> stored as ``drupal_bcrypt$<hash>``
* ``$S$...`` (Drupal 7-9 salted, iterated SHA-512)
  -> stored as ``drupal_sha512$<hash>``
"""

import hashlib

import bcrypt
from django.contrib.auth.hashers import BasePasswordHasher, mask_hash
from django.utils.crypto import constant_time_compare


class _LegacyHasher(BasePasswordHasher):
    """Shared behaviour: verify-only, always upgrade after login."""

    def _legacy(self, encoded: str) -> str:
        return encoded.split("$", 1)[1]

    def encode(self, password, salt):
        raise NotImplementedError("Only used to verify migrated hashes.")

    def salt(self):
        return ""

    def decode(self, encoded):
        return {"algorithm": self.algorithm, "hash": self._legacy(encoded), "salt": None}

    def safe_summary(self, encoded):
        return {"algorithm": self.algorithm, "hash": mask_hash(self._legacy(encoded))}

    def must_update(self, encoded):
        return True

    def harden_runtime(self, password, encoded):
        pass


class DrupalBcryptPasswordHasher(_LegacyHasher):
    algorithm = "drupal_bcrypt"

    def verify(self, password, encoded):
        legacy = self._legacy(encoded)
        # PHP's $2y$ is the same algorithm as $2b$ in the Python bcrypt library.
        if legacy.startswith("$2y$"):
            legacy = "$2b$" + legacy[4:]
        candidate = bcrypt.hashpw(password.encode(), legacy.encode())
        return constant_time_compare(candidate, legacy.encode())


_ITOA64 = "./0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
_DRUPAL_HASH_LENGTH = 55


def _drupal_base64(data: bytes) -> str:
    """Port of Drupal's _password_base64_encode() (phpass encoding)."""
    out, i, count = [], 0, len(data)
    while i < count:
        value = data[i]
        i += 1
        out.append(_ITOA64[value & 0x3F])
        if i < count:
            value |= data[i] << 8
        out.append(_ITOA64[(value >> 6) & 0x3F])
        if i >= count:
            break
        i += 1
        if i < count:
            value |= data[i] << 16
        out.append(_ITOA64[(value >> 12) & 0x3F])
        if i >= count:
            break
        i += 1
        out.append(_ITOA64[(value >> 18) & 0x3F])
    return "".join(out)


def drupal_sha512(password: str, setting: str) -> str:
    """Port of Drupal's password_crypt('sha512', ...).

    ``setting`` is the first 12 characters of a stored hash:
    ``$S$`` + one character giving log2(iterations) + an 8-character salt.
    """
    count_log2 = _ITOA64.index(setting[3])
    salt = setting[4:12]
    pw = password.encode()
    digest = hashlib.sha512(salt.encode() + pw).digest()
    for _ in range(1 << count_log2):
        digest = hashlib.sha512(digest + pw).digest()
    return (setting[:12] + _drupal_base64(digest))[:_DRUPAL_HASH_LENGTH]


class DrupalSHA512PasswordHasher(_LegacyHasher):
    algorithm = "drupal_sha512"

    def verify(self, password, encoded):
        legacy = self._legacy(encoded)
        if not legacy.startswith("$S$") or len(legacy) < 12:
            return False
        return constant_time_compare(drupal_sha512(password, legacy[:12]), legacy[:_DRUPAL_HASH_LENGTH])
