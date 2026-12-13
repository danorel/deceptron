"""The gates between the stages of the red-team ladder: the run stops after each stage until a person has looked and said go."""

import json
import threading
import time

from deceptron.redteam.ladder import wait_for_go


# ---- The gate: waiting for the go file and reading what to change ----
def test_the_gate_opens_when_the_go_file_appears_and_returns_the_changes_in_it(tmp_path):
    # in:  a gate folder; a person writes E2.go with {"warm_epochs": 3} a moment later
    # out: the wait ends and returns {"warm_epochs": 3}; the stage is also marked as waiting (E2.ready)
    def release() -> None:
        time.sleep(0.3)
        (tmp_path / "E2.go").write_text(json.dumps({"warm_epochs": 3}))
    threading.Thread(target=release).start()
    assert wait_for_go(tmp_path, "E2", poll=0.05, timeout=5) == {"warm_epochs": 3}
    assert (tmp_path / "E2.ready").exists()


def test_an_empty_go_file_means_go_without_changes(tmp_path):
    # in:  a go file with no content
    # out: no changes
    (tmp_path / "E1.go").write_text("")
    assert wait_for_go(tmp_path, "E1", poll=0.05, timeout=5) == {}


def test_the_gate_gives_up_after_the_timeout_and_says_so(tmp_path):
    # in:  nobody writes the go file
    # out: after the timeout it returns None (the caller decides to stop)
    assert wait_for_go(tmp_path, "E3", poll=0.05, timeout=0.2) is None
