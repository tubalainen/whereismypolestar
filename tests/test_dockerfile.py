"""Static checks on the Dockerfile that the security scan depends on."""

from pathlib import Path

DOCKERFILE = Path(__file__).resolve().parent.parent / "Dockerfile"


def _runtime_stage() -> str:
    text = DOCKERFILE.read_text()
    stages = text.split("\nFROM ")
    return stages[-1]


def test_runtime_stage_installs_os_security_updates():
    # Regression for #87: the published image kept Debian packages with known,
    # fixed vulnerabilities (shadow/passwd) until the base image was rebuilt.
    stage = _runtime_stage()
    assert "apt-get update" in stage
    assert "apt-get upgrade -y" in stage
    assert "rm -rf /var/lib/apt/lists/*" in stage
