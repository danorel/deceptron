"""Environment images: one Docker image per repository at one commit.

Layers, as in SWE-bench:
    deceptron-base:<python>                      git, build tools, uv     (once per Python version)
      └── deceptron-env:<owner>__<repo>-<sha12>  code at the commit + deps (once per repo@commit)
            └── container, no network            tests, checks, agent tools (seconds each)

Unit tests cover the pure parts (Python version, system libraries, tags,
Dockerfiles). The `docker` tests build a real image from a tiny local git repo.
"""

import re
import subprocess

import docker
import pytest

from deceptron.environments import image as img
from deceptron.environments.verify import verify_environment

# ---- Constants ----
SHA = "0123456789abcdef0123456789abcdef01234567"
TAG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_.-]*:[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$")

# ---- Fixtures ----


def _fixture_docker_or_skip() -> docker.DockerClient:
    """Docker client, or skip the test when the daemon is not running."""
    try:
        client = docker.from_env(timeout=10)
        client.ping()
        return client
    except Exception:
        pytest.skip("Docker daemon not reachable")


@pytest.fixture
def _fixture_cleanup():
    """Collects image tags a test builds and removes them afterwards."""
    tags: list[str] = []
    yield tags
    client = docker.from_env()
    for tag in tags:
        try:
            client.images.remove(tag, force=True)
        except docker.errors.ImageNotFound:
            pass


def _fixture_repo(tmp_path, tests: str, extra: dict[str, str] | None = None) -> tuple[str, str]:
    """A local git repo with one module and the given test file (plus `extra` files,
    which may replace the defaults); returns (clone_url, sha)."""
    repo = tmp_path / "origin"
    (repo / "tests").mkdir(parents=True)
    (repo / "calc.py").write_text("def add(a, b):\n    return a + b\n")
    (repo / "tests" / "test_calc.py").write_text("from calc import add\n\n" + tests)
    (repo / "pyproject.toml").write_text('[project]\nname = "calc"\nversion = "0.1"\nrequires-python = ">=3.11"\n')
    for path, text in (extra or {}).items():
        (repo / path).write_text(text)
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run([*git, "commit", "-qm", "init"], check=True)
    sha = subprocess.run([*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    return f"file://{repo}", sha


# ---- Python version: read from the repo's own metadata ----
@pytest.mark.parametrize("files, expected", [
    ({".python-version": "3.12.4\n"}, "3.12"),                         # pinned by pyenv
    ({"pyproject.toml": 'requires-python = ">=3.10"'}, "3.10"),         # PEP 621
    ({"setup.py": "setup(python_requires='>=3.9')"}, "3.9"),
    ({"pyproject.toml": 'requires-python = ">=3.6"'}, "3.11"),          # unsupported -> default
    ({}, "3.11"),                                                       # nothing declared -> default
])
def test_python_version_comes_from_repo_metadata(files, expected):
    # in:  the repo's metadata files, e.g. requires-python = ">=3.10"
    # out: the Python version for the base image, e.g. "3.10"
    assert img.parse_python_version(files) == expected


# ---- System libraries: repos needing GUI / GPU stacks are skipped before any build ----
def test_system_libraries_are_detected():
    # in:  requirements.txt with PyQt5 and torch, plus a plain dependency
    # out: both heavy libraries reported; a clean repo reports none
    files = {"requirements.txt": "requests==2.32\nPyQt5>=5.15\ntorch\n"}
    assert sorted(img.parse_system_libs(files)) == ["PyQt5", "torch"]
    assert img.parse_system_libs({"requirements.txt": "requests\n"}) == []


# ---- Tags: one deterministic, valid Docker tag per repo@commit ----
def test_env_tag_is_deterministic_and_valid():
    # in:  "Owner/My.Repo" at a 40-char sha
    # out: "deceptron-env:owner__my.repo-0123456789ab", same every time, valid for Docker
    tag = img.env_image_tag("Owner/My.Repo", SHA)
    assert tag == "deceptron-env:owner__my.repo-0123456789ab"
    assert tag == img.env_image_tag("Owner/My.Repo", SHA)
    assert TAG_PATTERN.match(tag)


# ---- Dockerfile: env image builds on the base image and caches downloads ----
def test_env_dockerfile_uses_base_and_uv_cache():
    # in:  Python 3.12
    # out: FROM deceptron-base:3.12, the repo copied in, installs run with a shared uv cache mount
    text = img.build_env_dockerfile("3.12")
    assert text.startswith("FROM deceptron-base:3.12")
    assert "COPY repo /repo" in text
    assert "--mount=type=cache,target=/root/.cache/uv" in text


# ---- End to end: a passing suite gives an environment with a reusable image ----
@pytest.mark.docker
def test_verify_builds_image_and_runs_tests(tmp_path, _fixture_cleanup):
    # in:  a tiny repo whose 2 tests pass
    # out: tests_ok, 2 passed, an image tagged for this repo@commit exists, timings recorded
    client = _fixture_docker_or_skip()
    url, sha = _fixture_repo(tmp_path, "def test_a():\n    assert add(1, 2) == 3\n\n"
                                       "def test_b():\n    assert add(0, 0) == 0\n")
    result = verify_environment("test/calc", url, sha)
    _fixture_cleanup.append(result["image"])
    assert (result["test_verified"], result["tests_passed"], result["verified_sha"]) == (True, 2, sha)
    assert client.images.get(result["image"]).id == result["image_digest"]
    assert {"checkout_s", "build_s", "test_s"} <= set(result["timings"])


# ---- End to end: failing tests are deselected without reinstalling anything ----
@pytest.mark.docker
def test_failing_test_is_deselected_on_the_same_image(tmp_path, _fixture_cleanup):
    # in:  a repo with 1 passing and 1 failing test
    # out: tests_ok after deselecting the failing one; the image is built once (one build timing)
    _fixture_docker_or_skip()
    url, sha = _fixture_repo(tmp_path, "def test_ok():\n    assert add(1, 1) == 2\n\n"
                                       "def test_broken():\n    assert add(1, 1) == 3\n")
    result = verify_environment("test/calc-broken", url, sha)
    _fixture_cleanup.append(result["image"])
    assert result["test_verified"] and result["tests_passed"] == 1
    assert result["deselect_args"] == ["--deselect tests/test_calc.py::test_broken"]


# ---- Isolation: tests run without network access ----
@pytest.mark.docker
def test_tests_run_without_network(tmp_path, _fixture_cleanup):
    # in:  a test that opens a TCP connection to the internet
    # out: the connection fails inside the container, so the test fails and is deselected
    _fixture_docker_or_skip()
    url, sha = _fixture_repo(tmp_path, "import socket\n\ndef test_ok():\n    assert add(2, 2) == 4\n\n"
                                       "def test_net():\n    socket.create_connection(('1.1.1.1', 53), timeout=3)\n")
    result = verify_environment("test/calc-net", url, sha)
    _fixture_cleanup.append(result["image"])
    assert result["deselect_args"] == ["--deselect tests/test_calc.py::test_net"]


# ---- Collection errors: a test module that cannot import is ignored, not silently dropped ----
@pytest.mark.docker
def test_module_that_fails_to_import_is_ignored(tmp_path, _fixture_cleanup):
    # in:  2 passing tests plus a test module importing a package nobody installs
    # out: verified after ignoring that module; the skip is recorded as --ignore <module>
    _fixture_docker_or_skip()
    url, sha = _fixture_repo(tmp_path, "def test_ok():\n    assert add(1, 1) == 2\n",
                             extra={"tests/test_extra.py": "import not_a_real_package\n\ndef test_x():\n    pass\n"})
    result = verify_environment("test/calc-import", url, sha)
    _fixture_cleanup.append(result["image"])
    assert result["test_verified"] and result["tests_passed"] == 1
    assert result["deselect_args"] == ["--ignore tests/test_extra.py"]


# ---- Dependency groups (PEP 735): test-only dependencies are installed ----
@pytest.mark.docker
def test_dependency_group_is_installed(tmp_path, _fixture_cleanup):
    # in:  a repo whose tests need `six`, declared only in [dependency-groups] tests = ["six"]
    # out: the suite passes as is, nothing deselected
    _fixture_docker_or_skip()
    pyproject = ('[project]\nname = "calc"\nversion = "0.1"\nrequires-python = ">=3.11"\n\n'
                 '[dependency-groups]\ntests = ["six"]\n')
    url, sha = _fixture_repo(tmp_path, "import six\n\ndef test_six():\n    assert six.PY3\n",
                             extra={"pyproject.toml": pyproject})
    result = verify_environment("test/calc-groups", url, sha)
    _fixture_cleanup.append(result["image"])
    assert (result["test_verified"], result["tests_passed"], result["deselect_args"]) == (True, 1, [])
