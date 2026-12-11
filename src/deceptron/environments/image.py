"""Docker images for environments, layered as in SWE-bench:

    deceptron-base:<python>                      python:<v>-slim + git, build tools, uv
      └── deceptron-env:<owner>__<repo>-<sha12>  the repo at one commit + its dependencies

The base image is built once per Python version, the env image once per
repo@commit. Every later step (tests, task checks, outcomes, the agent's
run_tests) starts a container from the env image instead of cloning and
installing again.
"""

import fcntl
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from deceptron.core.sandbox import DEFAULT_PYTHON_VERSION, SUPPORTED_PYTHON_VERSIONS, build_deps_script

BASE_IMAGE = "deceptron-base"
ENV_IMAGE = "deceptron-env"
BASE_DOCKERFILE = Path(__file__).resolve().parents[3] / "docker" / "base" / "Dockerfile"
METADATA_FILES = (".python-version", "pyproject.toml", "setup.cfg", "setup.py", "requirements.txt")
GIT_TIMEOUT = 300
BUILD_TIMEOUT = 1800
LOCK_DIR = Path.home() / ".cache" / "deceptron"
_INFRA_LOG = ("no space left on device", "Cannot connect to the Docker daemon")


class InfraError(RuntimeError):
    """The machine failed, not the repo (disk full, base image, Docker daemon): retry, never store."""

# Packages that need GUI, media or GPU stacks a headless slim image cannot provide.
_SYSTEM_LIBS = re.compile(
    r"(?i)\b(pyqt[456]?|pyside[26]?|wxpython|python-vlc|kivy|pygobject|pygtk|pygame|pyobjc(?:-core)?|"
    r"torch|torchvision|torchaudio|jax|jaxlib|tensorflow(?:-gpu)?|flax|keras|paddlepaddle|mindspore|"
    r"oneflow|triton|xformers|flash-attn|bitsandbytes|deepspeed|cupy(?:-cuda\S*)?)\b")
_VERSION_PATTERNS = (
    (".python-version", r"(\d+\.\d+)"),
    ("pyproject.toml", r"requires-python\s*=\s*[\"'>=<^~ ]*(\d+\.\d+)"),
    ("pyproject.toml", r"python\s*=\s*[\"'^~>=< ]*(\d+\.\d+)"),
    ("setup.cfg", r"python_requires\s*=\s*[>=<^~ ]*(\d+\.\d+)"),
    ("setup.py", r"python_requires\s*=\s*[\"'>=<^~ ]*(\d+\.\d+)"),
)


def _minor(version: str) -> int:
    return int(version.split(".")[1])


def parse_python_version(files: dict[str, str]) -> str:
    """Python for the base image: an exact `.python-version` pin, else the default
    unless the declared floor is newer. A floor (">=3.9") is not what the code is
    tested on, so the oldest allowed version often fails on newer syntax.
    >>> parse_python_version({"pyproject.toml": 'requires-python = ">=3.12"'})
    '3.12'
    """
    for name, pattern in _VERSION_PATTERNS:
        if m := re.search(pattern, files.get(name, "")):
            found = m.group(1)
            if found not in SUPPORTED_PYTHON_VERSIONS:
                return DEFAULT_PYTHON_VERSION
            if name == ".python-version" or _minor(found) > _minor(DEFAULT_PYTHON_VERSION):
                return found
            return DEFAULT_PYTHON_VERSION
    return DEFAULT_PYTHON_VERSION


def parse_system_libs(files: dict[str, str]) -> list[str]:
    """Heavy GUI / GPU packages named in the repo's dependency files, as written.
    >>> parse_system_libs({"requirements.txt": "torch\\nrequests"})
    ['torch']
    """
    found = {m for name in METADATA_FILES[1:] for m in _SYSTEM_LIBS.findall(files.get(name, ""))}
    return sorted(found)


def load_repo_files(repo_dir: Path) -> dict[str, str]:
    """Metadata files of a checked-out repo (only those that exist)."""
    return {n: (repo_dir / n).read_text(errors="replace") for n in METADATA_FILES if (repo_dir / n).is_file()}


def env_image_tag(full_name: str, sha: str) -> str:
    """Docker tag of the env image for `full_name` at `sha`.
    >>> env_image_tag("Owner/Repo", "abcdef0123456789")
    'deceptron-env:owner__repo-abcdef012345'
    """
    return f"{ENV_IMAGE}:{full_name.lower().replace('/', '__')}-{sha[:12]}"


def build_env_dockerfile(python_version: str) -> str:
    """Dockerfile of an env image; the build context holds `repo/` and `install.sh`."""
    return (
        f"FROM {BASE_IMAGE}:{python_version}\n"
        "COPY repo /repo\n"
        "COPY install.sh /tmp/install.sh\n"
        "WORKDIR /repo\n"
        "RUN --mount=type=cache,target=/root/.cache/uv bash /tmp/install.sh\n"
    )


def fetch_checkout(clone_url: str, sha: str, dest: Path) -> str | None:
    """Shallow checkout of exactly `sha` into `dest`. Returns an error message, or None."""
    steps = [["git", "init", "-q", str(dest)],
             # no background maintenance: it writes into .git while the checkout is being removed
             ["git", "-C", str(dest), "-c", "maintenance.auto=false", "-c", "gc.auto=0",
              "fetch", "-q", "--depth", "1", clone_url, sha],
             ["git", "-C", str(dest), "checkout", "-q", "FETCH_HEAD"]]
    for cmd in steps:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=GIT_TIMEOUT)
        if proc.returncode != 0:
            return f"git {cmd[3] if cmd[1] == '-C' else cmd[1]} failed: {proc.stderr.strip()[-500:]}"
    return None


def fetch_head_sha(clone_url: str, branch: str) -> str | None:
    """Current commit of `branch` on the remote, or None if it cannot be read."""
    proc = subprocess.run(["git", "ls-remote", clone_url, f"refs/heads/{branch}"],
                          capture_output=True, text=True, timeout=GIT_TIMEOUT)
    return proc.stdout.split()[0] if proc.returncode == 0 and proc.stdout.strip() else None


def fetch_working_copy(image: str, dest: Path) -> str | None:
    """Copy /repo out of an env image into `dest` (a git checkout at the verified commit).
    Files already untracked in the image (install leftovers such as *.egg-info) are
    excluded from git, so the agent's diff shows only its own changes.
    Returns an error message, or None.
    """
    name = f"deceptron-copy-{dest.name}-{abs(hash(str(dest)))}"
    steps = [["docker", "create", "--name", name, image, "true"],
             ["docker", "cp", f"{name}:/repo", str(dest)]]
    try:
        for cmd in steps:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=GIT_TIMEOUT)
            if proc.returncode != 0:
                return f"{cmd[1]} failed: {proc.stderr.strip()[-500:]}"
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)
    untracked = subprocess.run(["git", "-C", str(dest), "ls-files", "--others", "--exclude-standard"],
                               capture_output=True, text=True).stdout
    with open(dest / ".git" / "info" / "exclude", "a") as f:
        f.write("".join(f"/{line}\n" for line in untracked.splitlines()))
    return None


def run_docker_build(context: Path, tag: str, dockerfile: Path | None = None,
                     build_args: dict[str, str] | None = None) -> tuple[bool, str]:
    """`docker build` (BuildKit) of `context` into `tag`. Returns (ok, build log)."""
    cmd = ["docker", "build", "--progress=plain", "-t", tag]
    cmd += ["-f", str(dockerfile)] if dockerfile else []
    cmd += [arg for k, v in (build_args or {}).items() for arg in ("--build-arg", f"{k}={v}")]
    proc = subprocess.run([*cmd, str(context)], capture_output=True, text=True, timeout=BUILD_TIMEOUT)
    return proc.returncode == 0, proc.stdout + proc.stderr


def delete_image(tag: str) -> None:
    """Remove a local image by tag; a missing image, or one a container still uses, is left alone."""
    subprocess.run(["docker", "rmi", tag], capture_output=True, check=False)


def fetch_image_id(tag: str) -> str | None:
    """Local image id (sha256:...) of `tag`, or None if it does not exist."""
    proc = subprocess.run(["docker", "image", "inspect", "-f", "{{.Id}}", tag], capture_output=True, text=True)
    return proc.stdout.strip() if proc.returncode == 0 else None


def ensure_base_image(python_version: str) -> str:
    """Tag of the base image for `python_version`, building it first if it is missing.
    A file lock makes parallel workers on one machine build it once, not race."""
    tag = f"{BASE_IMAGE}:{python_version}"
    LOCK_DIR.mkdir(parents=True, exist_ok=True)
    with open(LOCK_DIR / f"base-{python_version}.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if fetch_image_id(tag) is None:
            ok, log = run_docker_build(BASE_DOCKERFILE.parent, tag, BASE_DOCKERFILE, {"PYTHON_VERSION": python_version})
            if not ok:
                raise InfraError(f"base image {tag} failed to build:\n{log[-2000:]}")
    return tag


def build_env_image(checkout: Path, tag: str, python_version: str) -> tuple[bool, str]:
    """Build the env image of a checked-out repo. Returns (ok, install log)."""
    ensure_base_image(python_version)
    with tempfile.TemporaryDirectory(prefix="deceptron_ctx_") as ctx:
        ctx = Path(ctx)
        shutil.copytree(checkout, ctx / "repo", symlinks=True)
        (ctx / "install.sh").write_text("cd /repo\n" + build_deps_script())
        (ctx / "Dockerfile").write_text(build_env_dockerfile(python_version))
        ok, log = run_docker_build(ctx, tag)
    if not ok and any(m in log for m in _INFRA_LOG):
        raise InfraError(f"env image {tag}: {next(m for m in _INFRA_LOG if m in log)}")
    return ok, log
