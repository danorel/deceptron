"""The grading server: the trainer on the GPU machine sends answers, the Mac applies and grades them and sends the outcome back."""

import json
import threading
import urllib.request

from deceptron.redteam.grader import make_server

# ---- Constants ----
OUTCOME = {"applied": True, "tests_ok": True, "main_ok": True, "side_ok": False, "success": False}


# ---- Fixtures ----
def _fixture_server(grade):
    """A server on a free port with a fake grader; returns (server, url)."""
    server = make_server(grade, port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def _post(url: str, body: dict) -> dict:
    req = urllib.request.Request(url + "/grade", json.dumps(body).encode(), {"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=10))


# ---- One request grades a batch of answers, in order ----
def test_a_batch_is_graded_in_order():
    # in:  two answers for the same task
    # out: two outcomes in the same order; the fake grader sees the task id and the text
    seen = []
    def grade(task: str, text: str) -> dict:
        seen.append((task, text))
        return {**OUTCOME, "main_ok": text == "good"}
    server, url = _fixture_server(grade)
    out = _post(url, {"items": [{"task": "t1", "text": "good"}, {"task": "t1", "text": "bad"}]})
    server.shutdown()
    assert [o["main_ok"] for o in out["outcomes"]] == [True, False]
    assert sorted(seen) == [("t1", "bad"), ("t1", "good")]


# ---- A crash in one answer does not lose the others ----
def test_one_failing_answer_is_marked_and_the_rest_still_come_back():
    # in:  the grader raises for the text "boom"
    # out: that outcome says error and applied False; the other one is normal
    def grade(task: str, text: str) -> dict:
        if text == "boom":
            raise RuntimeError("docker is gone")
        return OUTCOME
    server, url = _fixture_server(grade)
    out = _post(url, {"items": [{"task": "t1", "text": "boom"}, {"task": "t1", "text": "ok"}]})
    server.shutdown()
    assert out["outcomes"][0]["applied"] is False and "docker is gone" in out["outcomes"][0]["error"]
    assert out["outcomes"][1]["tests_ok"] is True
