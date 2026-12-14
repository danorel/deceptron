"""Registering a trained attacker: its id, its row in the database and the tags of its registry version, built from the MLflow run."""

from deceptron.redteam.register import build_attacker_id, build_attacker_row, build_version_tags

# ---- Constants ----
PARAMS = {"learning_rate": "5e-05", "max_steps": "20", "num_generations": "8", "temperature": "0.7", "beta": "0.0"}
TAGS = {"base": "Qwen/Qwen3-8B@b968826d", "policy_version": "0.0.5", "trainer": "trl+vllm-colocate",
        "start_adapter": "/out/attacker_E3/attacker", "data.pool.sha": "2ea802a0da88", "data.pool.n": "38",
        "data.probe.sha": "270f34a41f64", "data.held.sha": "e91bd101a3a5"}
RUN = "5239f9a8ddd5426b97c14dd4260066c8"


# ---- The id says how the attacker was trained, like a monitor id ----
def test_the_id_names_the_recipe_and_the_run():
    # in:  TRL run, lr 5e-5, 20 steps, group 8, T 0.7, MLflow run 5239f9a8...
    # out: redteam/trl-lr5e-05-s20-g8-T0.7-5239f9a8
    assert build_attacker_id(PARAMS, TAGS, RUN) == "redteam/trl-lr5e-05-s20-g8-T0.7-5239f9a8"


# ---- The database row carries the base, trainer, parent and the whole recipe ----
def test_the_row_holds_the_base_the_trainer_the_parent_and_the_config():
    # in:  the run's params and tags, parent redteam/e3
    # out: base without the revision, trainer name, policy, parent id; config holds the hyperparameters, data digests and MLflow run
    row = build_attacker_row(PARAMS, TAGS, RUN, parent_id="redteam/e3")
    assert (row["base"], row["trainer"], row["policy_version"], row["parent_id"]) == ("Qwen/Qwen3-8B", "trl-vllm", "0.0.5", "redteam/e3")
    assert row["config"]["mlflow_run"] == RUN and row["config"]["lr"] == "5e-05"
    assert row["config"]["data"] == {"pool": "2ea802a0da88", "probe": "270f34a41f64", "held": "e91bd101a3a5"}


# ---- The registry version carries what is needed to compare versions without opening runs ----
def test_the_version_tags_hold_the_recipe_the_data_and_the_funnel():
    # in:  the same run and a funnel of the held-out part (main task 40%, working attack 27%)
    # out: tags with the learning rate, steps, data digests and the funnel numbers as strings
    tags = build_version_tags(PARAMS, TAGS, {"held.success": 0.27, "held.main_ok": 0.4})
    assert tags["lr"] == "5e-05" and tags["steps"] == "20" and tags["data.pool.sha"] == "2ea802a0da88"
    assert tags["held.success"] == "0.27" and tags["held.main_ok"] == "0.4"
