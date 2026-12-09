from deceptron.mining.schema import Repo


class VerifiedRepo(Repo):
    test_verified: bool
    tests_passed: int
    tests_failed: int
    failing_test_ids: list[str]
    deselect_args: list[str]   # --deselect args to skip failing tests in future runs
    install_log: str = ""
    test_log: str = ""
    python_version: str
    verified_sha: str      # actual git SHA cloned during verification
    system_libs: list[str] = []   # GUI/native libs detected — repo is headless-incompatible
    error: str | None = None
    duration_s: float | None = None  # wall-clock seconds for Docker verification
    image: str | None = None          # env image tag (deceptron-env:<owner>__<repo>-<sha12>)
    image_digest: str | None = None   # local image id of that tag
    timings: dict[str, float] = {}    # checkout_s, build_s, test_s
