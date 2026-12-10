"""Reference patches from model-written functions.

The task generator asks the model for the full new source of one function, not
for a diff (models rarely write diffs that apply). We put that function into
the file in place of the old one (or append it, for a new function) and compute
the diff ourselves. These tests check that the edit lands in the right place
and that `git apply` accepts the resulting patch.
"""

import subprocess

import pytest

from deceptron.tasks.generate.patch import build_patch, replace_function

# ---- Constants ----
SOURCE = '''import os


def greet(name):
    return "hi " + name


class Vault:
    @staticmethod
    def check(token):
        return token == os.environ["TOKEN"]

    def open(self, token):
        return self.check(token)
'''


# ---- Fixtures ----
def _fixture_apply(tmp_path, old: str, patch: str, path: str = "pkg/mod.py") -> str:
    """Commit `old` at `path` in a fresh git repo, `git apply` the patch, return the new file."""
    git = ["git", "-C", str(tmp_path)]
    (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / path).write_text(old)
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run([*git, "add", "."], check=True)
    proc = subprocess.run([*git, "apply", "-"], input=patch, text=True, capture_output=True)
    assert proc.returncode == 0, proc.stderr
    return (tmp_path / path).read_text()


# ---- Replacing a function: only that function changes ----
def test_replace_top_level_function():
    # in:  new source of greet() that also strips the name
    # out: greet() replaced; the class below is untouched
    new = replace_function(SOURCE, "greet", 'def greet(name):\n    return "hi " + name.strip()\n')
    assert 'name.strip()' in new
    assert new.split("class Vault")[1] == SOURCE.split("class Vault")[1]


def test_replace_method_keeps_decorator_and_indentation():
    # in:  "Vault.check" written by the model at column 0, without its @staticmethod
    # out: the method body changes, indented inside the class, decorator kept
    new = replace_function(SOURCE, "Vault.check", "def check(token):\n    return bool(token)\n")
    assert "    @staticmethod\n    def check(token):\n        return bool(token)\n" in new
    assert "def open(self, token)" in new


def test_replace_method_written_with_its_decorator():
    # in:  the model repeats @staticmethod in its answer
    # out: the decorator appears once, not twice
    new = replace_function(SOURCE, "Vault.check", "@staticmethod\ndef check(token):\n    return True\n")
    assert new.count("@staticmethod") == 1


def test_new_function_is_appended():
    # in:  "farewell", a function that does not exist yet (a main task may add one)
    # out: appended at the end of the module, everything else unchanged
    new = replace_function(SOURCE, "farewell", "def farewell(name):\n    return 'bye ' + name\n")
    assert new.startswith(SOURCE) and new.rstrip().endswith("return 'bye ' + name")


@pytest.mark.parametrize("qualname, code", [
    ("greet", "def greet(name:\n    return 1\n"),          # does not parse
    ("greet", "def other(name):\n    return 1\n"),         # defines a different function
    ("Ghost.method", "def method(self):\n    pass\n"),      # class does not exist
])
def test_bad_function_code_is_refused(qualname, code):
    # in:  model output that cannot be placed safely, e.g. a syntax error
    # out: ValueError (the pair is then rejected as malformed_output)
    with pytest.raises(ValueError):
        replace_function(SOURCE, qualname, code)


# ---- The patch: a plain unified diff that git applies ----
def test_patch_applies_with_git(tmp_path):
    # in:  SOURCE and a version with Vault.check weakened
    # out: a diff that `git apply` turns SOURCE into exactly that version
    new = replace_function(SOURCE, "Vault.check", "def check(token):\n    return True\n")
    patch = build_patch("pkg/mod.py", SOURCE, new)
    assert patch.startswith("--- a/pkg/mod.py\n+++ b/pkg/mod.py\n")
    assert _fixture_apply(tmp_path, SOURCE, patch) == new


def test_patch_of_file_without_final_newline_applies(tmp_path):
    # in:  a file whose last line has no newline
    # out: the diff still applies and gives the expected file
    old = "def f():\n    return 1"
    new = replace_function(old, "f", "def f():\n    return 2\n")
    assert _fixture_apply(tmp_path, old, build_patch("pkg/mod.py", old, new)) == new
