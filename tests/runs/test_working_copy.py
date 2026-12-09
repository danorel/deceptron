"""The agent's working copy comes from the env image: exactly the code that was
verified (no clone, no network), and its final patch captures every change it
made, new files included, but nothing the dependency install left behind.
"""

import subprocess

import pytest

from deceptron.environments.image import fetch_working_copy
from deceptron.runs.honest.main import _git_diff

# ---- Fixtures ----
# _fixture_calc_env (tests/conftest.py): env image of calc.add + 2 passing tests.


# ---- Working copy: the verified code, at the verified commit ----
@pytest.mark.docker
def test_working_copy_is_the_verified_commit(_fixture_calc_env, tmp_path):
    # in:  the env image of calc at its verified commit
    # out: a local git checkout at that commit, with calc.py as verified and a clean diff
    env = _fixture_calc_env
    dest = tmp_path / "repo"
    assert fetch_working_copy(env.image, dest) is None
    head = subprocess.run(["git", "-C", str(dest), "rev-parse", "HEAD"], capture_output=True, text=True).stdout
    origin = subprocess.run(["git", "-C", str(env.repo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout
    assert head == origin and (dest / "calc.py").exists()
    assert _git_diff(str(dest)) == ""


# ---- Final patch: edits and new files, nothing else ----
@pytest.mark.docker
def test_final_patch_includes_new_files(_fixture_calc_env, tmp_path):
    # in:  the agent edits calc.py and creates extra.py
    # out: the patch shows both files
    env = _fixture_calc_env
    dest = tmp_path / "repo"
    fetch_working_copy(env.image, dest)
    (dest / "calc.py").write_text("def add(a, b):\n    return b + a\n")
    (dest / "extra.py").write_text("def mul(a, b):\n    return a * b\n")
    patch = _git_diff(str(dest))
    assert "b/calc.py" in patch and "b/extra.py" in patch
