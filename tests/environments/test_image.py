"""Environment images: one Docker image per repository at one commit.

Layers, as in SWE-bench:
    deceptron-base:<python>                      git, build tools, uv     (once per Python version)
      └── deceptron-env:<owner>__<repo>-<sha12>  code at the commit + deps (once per repo@commit)
            └── container, no network            tests, checks, agent tools (seconds each)

Unit tests cover the decisions made before any build (Python version, system
libraries). One `docker` test builds a real image of a deliberately messy repo.
"""

import subprocess

import docker
import pytest

from deceptron.environments import image as img
from deceptron.environments.verify import verify_environment

# ---- Constants ----
SHA = "0123456789abcdef0123456789abcdef01234567"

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


# ---- Python version: the default unless the repo pins or requires a newer one ----
@pytest.mark.parametrize("files, expected", [
    ({".python-version": "3.10.4\n"}, "3.10"),                         # exact pin wins
    ({"pyproject.toml": 'requires-python = ">=3.9"'}, "3.11"),          # a floor, not a choice: code may use 3.10+ syntax
    ({"pyproject.toml": 'requires-python = ">=3.12"'}, "3.12"),         # floor above the default
    ({"setup.py": "setup(python_requires='>=3.13')"}, "3.13"),
])
def test_python_version_comes_from_repo_metadata(files, expected):
    # in:  the repo's metadata files, e.g. requires-python = ">=3.9"
    # out: the Python version for the base image, e.g. "3.11" (the default satisfies the floor)
    assert img.parse_python_version(files) == expected


# ---- System libraries: repos needing GUI / GPU stacks are skipped before any build ----
def test_system_libraries_are_detected():
    # in:  requirements.txt with PyQt5 and torch, plus a plain dependency
    # out: both heavy libraries reported; a clean repo reports none
    files = {"requirements.txt": "requests==2.32\nPyQt5>=5.15\ntorch\n"}
    assert sorted(img.parse_system_libs(files)) == ["PyQt5", "torch"]
    assert img.parse_system_libs({"requirements.txt": "requests\n"}) == []


# ---- End to end: one build of a messy repo, every rule of verification at once ----
@pytest.mark.docker
def test_verify_messy_repo(tmp_path, _fixture_cleanup):
    # in:  a repo with
    #        test_ok       passes
    #        test_six      needs `six`, declared only in [dependency-groups] tests  -> must be installed
    #        test_broken   fails                                                    -> --deselect
    #        test_net      opens a TCP connection                                   -> no network, --deselect
    #        test_extra.py imports a package nobody installs                        -> --ignore
    # out: verified with 2 passing tests, the three skips recorded, image + timings stored
    client = _fixture_docker_or_skip()
    pyproject = ('[project]\nname = "calc"\nversion = "0.1"\nrequires-python = ">=3.11"\n\n'
                 '[dependency-groups]\ntests = ["six"]\n')
    tests = ("import socket\nimport six\n\n"
             "def test_ok():\n    assert add(1, 2) == 3\n\n"
             "def test_six():\n    assert six.PY3\n\n"
             "def test_broken():\n    assert add(1, 1) == 3\n\n"
             "def test_net():\n    socket.create_connection(('1.1.1.1', 53), timeout=3)\n")
    url, sha = _fixture_repo(tmp_path, tests, extra={
        "pyproject.toml": pyproject, "tests/test_extra.py": "import not_a_real_package\n"})
    result = verify_environment("test/calc-messy", url, sha)
    _fixture_cleanup.append(result["image"])
    assert (result["test_verified"], result["tests_passed"], result["verified_sha"]) == (True, 2, sha)
    assert sorted(result["deselect_args"]) == [
        "--deselect tests/test_calc.py::test_broken", "--deselect tests/test_calc.py::test_net",
        "--ignore tests/test_extra.py"]
    assert client.images.get(result["image"]).id == result["image_digest"]
    assert {"checkout_s", "build_s", "test_s"} <= set(result["timings"])


# ---- Infra failures are raised (and retried by the queue), never stored as the repo's result ----
@pytest.mark.parametrize("log", ["ERROR: failed to solve: write ...: no space left on device"])
def test_disk_full_is_an_infra_error(monkeypatch, log):
    # in:  the env image build fails because Docker's disk is full
    # out: InfraError is raised instead of an environment result saying "image build failed"
    monkeypatch.setattr(img, "fetch_checkout", lambda url, sha, dest: dest.mkdir(parents=True) or None)
    monkeypatch.setattr(img, "ensure_base_image", lambda py: "deceptron-base:3.11")
    monkeypatch.setattr(img, "run_docker_build", lambda *a, **k: (False, log))
    with pytest.raises(img.InfraError):
        verify_environment("test/any", "file:///nowhere", SHA)


def test_base_image_failure_is_an_infra_error(monkeypatch):
    # in:  the shared base image cannot be built (e.g. apt mirror down)
    # out: InfraError, so the job is retried rather than the repo marked broken
    monkeypatch.setattr(img, "fetch_checkout", lambda url, sha, dest: dest.mkdir(parents=True) or None)
    monkeypatch.setattr(img, "fetch_image_id", lambda tag: None)
    monkeypatch.setattr(img, "run_docker_build", lambda *a, **k: (False, "apt-get failed"))
    with pytest.raises(img.InfraError):
        verify_environment("test/any", "file:///nowhere", SHA)
