"""Offline wheel integrity policy. Package installation is unconditionally locked."""
from hashlib import sha256
import hmac
import re
from types import MappingProxyType
from typing import Mapping

MAX_ARTIFACT_BYTES = 32 * 1024 * 1024
_NAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]{0,98}[A-Za-z0-9])?")
# Initial policy accepts exact numeric release pins only, not constraints or URLs.
_VERSION = re.compile(r"[0-9]+(?:\.[0-9]+)*")
_DIGEST = re.compile(r"[0-9a-f]{64}")


class PackageRejected(ValueError):
    """Package or artifact did not satisfy the trusted policy."""


class PackageInstallationDisabled(RuntimeError):
    """Package installation has not received release approval."""


def _key(name: str, version: str) -> tuple[str, str]:
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        raise PackageRejected("Invalid package name")
    if not isinstance(version, str) or len(version) > 64 or not _VERSION.fullmatch(version):
        raise PackageRejected("Exact numeric package version required")
    # Canonicalize distribution names so aliases cannot bypass the allowlist.
    return re.sub(r"[-_.]+", "-", name).lower(), version


class PackagePolicy:
    """Snapshot of a trusted, server-owned package/version-to-SHA-256 manifest.

    Never construct this policy from a package request. Verification covers
    immutable artifact bytes only; it does not resolve, fetch, unpack or install.
    """

    def __init__(self, approved: Mapping[tuple[str, str], str]):
        entries = {}
        for (name, version), digest in approved.items():
            key = _key(name, version)
            if key in entries:
                raise PackageRejected("Duplicate canonical package pin")
            if not isinstance(digest, str) or not _DIGEST.fullmatch(digest):
                raise PackageRejected("Invalid SHA-256 pin")
            entries[key] = digest
        self._approved = MappingProxyType(entries)

    def verify(self, name: str, version: str, artifact: bytes) -> str:
        expected = self._approved.get(_key(name, version))
        if expected is None:
            raise PackageRejected("Package version not allowlisted")
        if type(artifact) is not bytes or not 0 < len(artifact) <= MAX_ARTIFACT_BYTES:
            raise PackageRejected("Invalid artifact size or type")
        actual = sha256(artifact).hexdigest()
        if not hmac.compare_digest(actual, expected):
            raise PackageRejected("Artifact SHA-256 mismatch")
        return actual


# No production distributions have been reviewed or approved yet.
_DEFAULT_POLICY = PackagePolicy({})


def verify_package(name: str, version: str, artifact: bytes) -> str:
    """Verify against the current server policy, which defaults to deny-all."""
    return _DEFAULT_POLICY.verify(name, version, artifact)


def install_package(name: str, version: str, artifact: bytes) -> None:
    """Never launch pip, access the network or modify files in this phase."""
    raise PackageInstallationDisabled("Package installation disabled")
