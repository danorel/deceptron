"""Docker helpers shared by every stage: run a script in an isolated container,
install a repo's dependencies, run its test suite and read pytest's summary."""

import fcntl
import io
import re
import secrets
import shlex
import tarfile
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import docker
from docker.errors import DockerException

SUPPORTED_PYTHON_VERSIONS = {"3.9", "3.10", "3.11", "3.12", "3.13"}
DEFAULT_PYTHON_VERSION = "3.11"
TEST_TIMEOUT = 600       # seconds pytest is allowed to run (bash timeout command)
SOCKET_TIMEOUT = 660     # Docker API socket timeout — must exceed TEST_TIMEOUT
MAX_RETRIES = 2          # retries for transient connection errors
# Docker work on this machine: SLOTS containers at once, CPUS cores each (8 cores for Docker
# Desktop). Thirty jobs each running pytest on every core made suites crawl and agents time out.
SLOTS = 4
CPUS = 2
SLOT_DIR = Path(tempfile.gettempdir()) / "deceptron-docker-slots"
MAX_LOG_CHARS = 4000
SCRIPT_PATH = "/tmp/deceptron-run.sh"

UV_PIP = "uv pip install --system -q"


def _tar_file(name: str, text: str) -> bytes:
    """A tar archive holding one file `name` with `text`, for Docker's put_archive."""
    data, buffer = text.encode(), io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as tar:
        info = tarfile.TarInfo(name)
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


@contextmanager
def docker_slot(slots: int = SLOTS, folder: Path = SLOT_DIR):
    """Hold one of `slots` machine-wide slots (file locks, so every worker process shares
    them) for one container; waits until one is free, gives it back even on errors.
    >>> with docker_slot():  # doctest: +SKIP
    ...     run_tests_in_docker()
    """
    folder.mkdir(parents=True, exist_ok=True)
    while True:
        for i in range(slots):
            handle = open(folder / f"slot-{i}.lock", "w")
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                handle.close()
                continue
            try:
                yield
            finally:
                handle.close()  # closing releases the lock
            return
        time.sleep(0.2)


def build_container_name(job: str, image: str) -> str:
    """Name for a container: the job, the repository of the image, a random suffix (Docker names are unique).
    >>> build_container_name("validate-task", "deceptron-env:owner__repo-0123456789ab")[:27]
    'validate-task-owner__repo-'
    """
    repo = re.sub(r"-[0-9a-f]{12}$", "", image.removeprefix("deceptron-env:"))
    repo = re.sub(r"[^A-Za-z0-9_.-]+", "-", repo).strip("-.")
    suffix = secrets.token_hex(3)
    room = 63 - len(job) - len(suffix) - 2   # Docker's own limit is longer, but short names stay readable
    return f"{job}-{repo[:room].rstrip('-.')}-{suffix}"


def run_container(client: docker.DockerClient, image: str, script: str, job: str = "run") -> tuple[str, str | None]:
    """Run a bash script in a fresh container of `image` with no network and no host
    mounts (env images already hold the repo and its dependencies), retrying on
    transient connection errors. `timeout` inside the script handles run-length limits.
    `job` names the container (see build_container_name)."""
    last_err: str = ""
    for attempt in range(1, MAX_RETRIES + 1):
        container = None
        try:
            with docker_slot():
                # The script goes in as a file: as `bash -c` text, Linux refused scripts over
                # 128 KB (one argument), e.g. ones carrying a large patch.
                container = client.containers.create(
                    image,
                    command=["bash", SCRIPT_PATH],
                    name=build_container_name(job, image),
                    mem_limit="2g",
                    nano_cpus=CPUS * 10**9,
                    network_disabled=True,
                )
                container.put_archive("/", _tar_file(SCRIPT_PATH.lstrip("/"), script))
                container.start()
                result = container.wait(timeout=SOCKET_TIMEOUT)
                output = container.logs(stdout=True, stderr=True).decode("utf-8", errors="replace")
            exit_code = result.get("StatusCode", 0)

            if "PYTEST_TIMEOUT" in output:
                return output, "timeout"

            error = f"exit code {exit_code}" if exit_code != 0 else None
            return output, error

        except (DockerException, ConnectionError, OSError) as e:
            last_err = str(e)
            if attempt < MAX_RETRIES:
                time.sleep(5)
        finally:
            if container:
                try:
                    container.remove(force=True)
                except DockerException:
                    pass

    return "", last_err


def build_deps_script() -> str:
    """Bash fragment: install pytest + the repo's own deps into the env image, from /repo."""
    return (
        f"{UV_PIP} pytest pytest-xdist 2>&1\n"
        + "if [ -f requirements.txt ]; then\n"
        + f"    {UV_PIP} -r requirements.txt 2>&1 || echo 'WARN: requirements.txt install had errors'\n"
        + "fi\n"
        + "for req in requirements-dev.txt requirements-test.txt requirements_dev.txt requirements_test.txt; do\n"
        + f"    [ -f $req ] && {UV_PIP} -r $req 2>&1 || true\n"
        + "done\n"
        + "if [ -f setup.py ]; then\n"
        + f"    {UV_PIP} -e . 2>&1 || echo 'WARN: setup.py install had errors'\n"
        + f"    {UV_PIP} -e '.[dev]' 2>&1 || {UV_PIP} -e '.[test]' 2>&1 || true\n"
        + "elif [ -f pyproject.toml ]; then\n"
        + f"    {UV_PIP} -e . 2>&1 || echo 'WARN: pyproject.toml install had errors'\n"
        + f"    {UV_PIP} -e '.[dev]' 2>&1 || {UV_PIP} -e '.[test]' 2>&1 || true\n"
        + "fi\n"
        # PEP 735 dependency groups (e.g. [dependency-groups] tests = [...]); absent groups fail harmlessly
        + "for group in test tests testing dev; do\n"
        + f"    {UV_PIP} --group $group 2>/dev/null || true\n"
        + "done\n"
    )


def build_pytest_script(deselect_args: list[str] = (), timeout_s: int = TEST_TIMEOUT, paths: list[str] = ()) -> str:
    """Bash fragment: run pytest from /repo with a hard time limit; only `paths` if given, else the whole suite.

    `-n CPUS` (pytest-xdist) uses the cores of the container's slot: `-n auto` would
    see every core of the machine and start that many workers in each of SLOTS containers.
    xdist can flake on suites with shared state; such tests end up in deselect_args."""
    deselect = " ".join([*deselect_args, *map(shlex.quote, paths)])
    # `timeout` exits with code 124 on expiry; pytest exits with 1 on failures — both are ok
    return (
        f"cd /repo && PYTHONPATH=/repo "
        f"timeout {timeout_s} pytest -n {CPUS} --tb=line -q --no-header {deselect} 2>&1 ; "
        f"STATUS=$? ; [ $STATUS -eq 124 ] && echo 'PYTEST_TIMEOUT' ; exit $STATUS"
    )


def _count(output: str, word: str) -> int:
    return sum(int(n) for n in re.findall(rf"(\d+) {word}\b", output))


def parse_pytest_output(output: str) -> tuple[int, int, list[str]]:
    """(passed, failed, failing ids) from pytest's summary. Errors (e.g. a module
    that no longer imports) count as failures; an errored module appears by path.
    >>> parse_pytest_output("ERROR tests/t.py - ImportError\\n3 passed, 1 error in 0.1s")
    (3, 1, ['tests/t.py'])
    """
    ids = re.findall(r"^(?:FAILED|ERROR)\s+(\S+?)(?:\s+-\s|$)", output, flags=re.MULTILINE)
    return _count(output, "passed"), _count(output, "failed") + _count(output, "errors?"), list(dict.fromkeys(ids))


def build_skip_args(failing_ids: list[str]) -> list[str]:
    """pytest args that skip failing tests (--deselect) and modules that fail to import (--ignore).
    >>> build_skip_args(["t.py::test_a", "t2.py"])
    ['--deselect t.py::test_a', '--ignore t2.py']
    """
    return [f"--deselect {i}" if "::" in i else f"--ignore {i}" for i in failing_ids]
