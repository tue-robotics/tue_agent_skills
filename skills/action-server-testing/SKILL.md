---
name: action-server-testing
description: Testing the action server and its actions without a robot. Use when changing action_server (actions, task manager, server, client, outcomes, facts), adding a regression case for a recipe, or checking a change end to end before simulation.
---

# Testing the action server without a robot

Three levels, cheapest first. A change to the action server passes all three before it goes to simulation (`robot-sim`).

## 1. Recipe harness: how a task is set up

`action_server/test/test_recipe_configuration.py` configures recipes (what the parsers send) on the mock robot, each in
a child process with a time limit (a set-up that loops forever fails its test instead of hanging the run).

- `configure(recipe, holding=None)` returns `{succeeded, missing_field, message, reason, chain, ...}`; `chain` is the
  list of actions the task manager set up, e.g. `["Find", "PickUp", "NavigateTo", "HandOver"]`.
- `holding={"leftArm": "coke"}` starts the task with objects in the mock robot's arms (it has two grasping arms,
  `leftArm` and `rightArm`), for what the arms hold at set-up.
- Add a case with `assertChain(recipe, chain, holding=...)`, `assertAsks(recipe, missing_field)` or a refusal check on
  `reason`. A known bug is a test of the wanted behaviour marked `unittest.expectedFailure`: when it is fixed the run
  fails on the unexpected success, and the mark comes off.

## 2. Unit tests: how a task runs

The actions and the server are tested with their state machines and the robot replaced:

- **An action:** build it, set the attributes its `_start` reads (a state machine `mock.Mock(execute=Mock(
  return_value="failed"))`, the semantics as `SimpleNamespace`), call `_start()`, check `_execute_result` (succeeded,
  reason, entities) and `effects()`. See `test_outcomes.py` (TestActionReasons) and `test_facts.py`.
- **The server:** patch `action_server.server.actionlib.SimpleActionServer` and `rospy.Service`, give the `Server` a
  fake task manager whose steps are functions returning `ActionResult`s (and a `last_action` with `effects()`), call
  `_add_action_cb(goal)` and read the result passed to `set_succeeded` / `set_aborted` / `set_preempted`. Time limits
  and stops are tested with limits of a fraction of a second (`test_stopping_steps.py`).
- **Robot parts:** fakes as `SimpleNamespace` with only what the code reads (`_arms`, `gripper.occupied_by`,
  `sensed_holding`), plus one test on the mock robot to catch a fake that does not match the real part.

## 3. End to end on the mock robot

`scripts/e2e_mockbot.py` runs the real action server node on the mock robot behind a private roscore (port 11399, so a
running simulation is not touched) and sends tasks through the real client:

```bash
python3 ~/.claude/skills/action-server-testing/scripts/e2e_mockbot.py \
    '[{"action": "say", "sentence": "hello"}]' '[{"action": "fly"}]'
```

It shows what only a running node can: the messages (rebuild them with `tue-make action_server_msgs --no-deps` after
changing them), actionlib, the client's result codes and its report. The mock robot executes little for real, so
behaviour that needs perception or manipulation is tested in simulation.

## 4. A language-model planner with the real model

When the project has a planner that talks to a language model, its answers are tested apart from the robot with scripted
inputs and checks that accept every sensible answer (not one exact plan). action_server has two such scripts in
`action_server/scripts/`: `llm_smoke_eval.py` (commands to plans) and `llm_replan_eval.py` (failed tries to the next
plan; `--show` prints the requests without calling the model, `--repeat N` runs each case N times). A model answers
differently from run to run: run each case at least twice before calling a change better or worse, and treat a failure
first as a possible check that is too strict (read the plan) before blaming the model.
