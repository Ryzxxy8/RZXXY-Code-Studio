"""Offline package allowlist, artifact integrity and permanent lock regressions."""
from hashlib import sha256

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.execution import router as execution_router
from app.security import current_user
from app.terminal import router as terminal_router
from worker import packages


# A dummy byte string, not an actual wheel, credential or external dependency.
ARTIFACT = b"dummy-wheel-fixture"
DIGEST = sha256(ARTIFACT).hexdigest()


@pytest.fixture
def policy():
    return packages.PackagePolicy({("dummy-package", "1.2.3"): DIGEST})


def test_default_policy_deny_all():
    with pytest.raises(packages.PackageRejected, match="not allowlisted"):
        packages.verify_package("dummy-package", "1.2.3", ARTIFACT)


def test_exact_allowlisted_artifact(policy):
    assert policy.verify("dummy-package", "1.2.3", ARTIFACT) == DIGEST
    assert policy.verify("Dummy_Package", "1.2.3", ARTIFACT) == DIGEST
    assert policy.verify("dummy.package", "1.2.3", ARTIFACT) == DIGEST


@pytest.mark.parametrize("name,version", [
    ("unknown-package", "1.2.3"), ("dummy-package", "1.2.4"),
    ("dummy-package", "1.2"), ("dummy-package", "01.2.3"),
])
def test_unapproved_exact_pin(policy, name, version):
    with pytest.raises(packages.PackageRejected, match="not allowlisted"):
        policy.verify(name, version, ARTIFACT)


@pytest.mark.parametrize("name", [
    "--index-url", "https://example.invalid/dummy", "../dummy", "a;echo",
    "dummy[extra]", "dummy package", "dummy\n", "démo", "x" * 101,
])
def test_unsafe_names(policy, name):
    with pytest.raises(packages.PackageRejected, match="Invalid package name"):
        policy.verify(name, "1.2.3", ARTIFACT)


@pytest.mark.parametrize("version", [
    "latest", "*", ">=1.2.3", "1.2.*", "--pre", "1.2.3;echo",
    "1.2.3\n", "1.2.3rc1", "1..2", "1" * 65,
])
def test_non_numeric_or_unpinned_versions(policy, version):
    with pytest.raises(packages.PackageRejected, match="version required"):
        policy.verify("dummy-package", version, ARTIFACT)


def test_tampered_artifact(policy):
    with pytest.raises(packages.PackageRejected, match="SHA-256 mismatch"):
        policy.verify("dummy-package", "1.2.3", ARTIFACT + b"changed")


def test_version_specific_digest():
    other = b"dummy-other-version"
    policy = packages.PackagePolicy({
        ("dummy-package", "1.2.3"): DIGEST,
        ("dummy-package", "1.2.4"): sha256(other).hexdigest(),
    })
    with pytest.raises(packages.PackageRejected, match="SHA-256 mismatch"):
        policy.verify("dummy-package", "1.2.4", ARTIFACT)


@pytest.mark.parametrize("pin", ["", "0" * 63, "A" * 64, "z" * 64, None])
def test_invalid_manifest_digest(pin):
    with pytest.raises(packages.PackageRejected, match="Invalid SHA-256 pin"):
        packages.PackagePolicy({("dummy-package", "1.2.3"): pin})


def test_canonical_duplicates_denied():
    with pytest.raises(packages.PackageRejected, match="Duplicate canonical"):
        packages.PackagePolicy({
            ("Dummy_Package", "1.2.3"): DIGEST,
            ("dummy-package", "1.2.3"): "0" * 64,
        })


def test_policy_snapshots_manifest():
    manifest = {("dummy-package", "1.2.3"): DIGEST}
    policy = packages.PackagePolicy(manifest)
    manifest[("dummy-package", "1.2.3")] = "0" * 64
    manifest[("other-package", "1.2.3")] = DIGEST
    assert policy.verify("dummy-package", "1.2.3", ARTIFACT) == DIGEST
    with pytest.raises(packages.PackageRejected):
        policy.verify("other-package", "1.2.3", ARTIFACT)


@pytest.mark.parametrize("artifact", [b"", bytearray(b"dummy"), "dummy", None])
def test_invalid_artifact_type_or_size(policy, artifact):
    with pytest.raises(packages.PackageRejected, match="size or type"):
        policy.verify("dummy-package", "1.2.3", artifact)


def test_artifact_size_limit(policy, monkeypatch):
    monkeypatch.setattr(packages, "MAX_ARTIFACT_BYTES", len(ARTIFACT) - 1)
    with pytest.raises(packages.PackageRejected, match="size or type"):
        policy.verify("dummy-package", "1.2.3", ARTIFACT)


def test_install_remains_locked_even_with_verified_artifact(policy, monkeypatch):
    assert policy.verify("dummy-package", "1.2.3", ARTIFACT) == DIGEST
    monkeypatch.setattr(packages, "_DEFAULT_POLICY", policy)
    monkeypatch.setenv("RZXXY_ENABLE_PACKAGE_INSTALL", "true")
    with pytest.raises(packages.PackageInstallationDisabled):
        packages.install_package("dummy-package", "1.2.3", ARTIFACT)


def test_public_api_locks():
    app = FastAPI()
    app.include_router(terminal_router)
    app.include_router(execution_router)
    app.dependency_overrides[current_user] = lambda: {"id": 1}
    client = TestClient(app)
    assert client.get("/api/terminal/capabilities").json() == {
        "interactive": False, "package_install": False
    }
    assert client.post("/api/terminal/packages", json={
        "name": "dummy-package", "version": "1.2.3"
    }).status_code == 503
    assert client.get("/api/execution/profiles").json()["enabled"] is False
    assert client.post("/api/execution/run", json={"code": "print(1)"}).status_code == 503
