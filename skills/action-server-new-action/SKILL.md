---
name: action-server-new-action
description: Adding or changing an action of the action server end to end (robot skill, planner, prompt, outcomes, tests, docs). Use when a new action is needed, an action gets a new role, reason or effect, or an action is offered to or withdrawn from the language-model planner.
---

# Adding an action to the action server

An action runs on every robot of the action server and can be planned by the language model; it is not done until
each layer knows it and says honestly what came of it. Work the steps in order; a step is done when its check passes.
Rules that apply throughout: `robotics-design-rules` (honest results, general fixes, docstrings with examples) and
`tue-ros-dev` (building, robot-independent code). The worked example is `ask-for-help` (GPSR increment 3g, tue_robocup
`challenge_gpsr/doc/LLM_PLANNING_DISCUSSION.md` decisions 35a-35j).

## 1. Decide what it promises

Write down, in the project's decision log, before any code:

- **Name and roles.** The name is the class name in dashes (`AskForHelp` -> `ask-for-help`). Use the planner's existing
  roles (`object`, `person`, `source`, `destination`, `sentence`, `person_attributes`); a new kind of argument is a
  schema change (item S, the action registry), not a quiet reuse of a role for something else.
- **Outcome.** When it succeeds; each way it fails as a reason from the closed list (`action_server_msgs/StepOutcome`):
  a reason a new plan can work around (`not_found`, `no_answer`, ...) or one that ends the command (`not_possible`).
  A new reason only when none of the list says it.
- **Effects.** The facts that must hold after it (PDDL predicates of `facts.py`), or none when it changes nothing the
  robot can check (`say`, `ask-for-help`: the next step's effects check it).
- **Time limit**, from what it really waits for (speech windows, drives, arm motions).
- **Robot independence.** What it needs from the robot is asked from robot_skills parts (`_required_skills`, e.g.
  `speech`, `hmi`); a robot without a part gets an honest `not_possible`, not a crash.

Done when: the decision log has name, roles, success, every failure with its reason, effects and the time limit.

## 2. Build it in action_server

| What | Where |
|---|---|
| The action: an `Action` subclass with `_configure`, `_start`, `_cancel` (required); `effects()` / `EFFECT_NOT_REACHED_REASON` when it has effects; `held_after_setup` when it grasps or lets go | `action_server/src/action_server/actions/<name>.py` |
| Registration (ActionFactory registers every class imported here) | `actions/__init__.py` |
| Time limit (else the default of 120 s) | `step_limits.py` `STEP_TIME_LIMITS` |
| A new reason (only then) | `action_server_msgs/msg/StepOutcome.msg`, `outcomes.py` `REASONS` and `REASON_SENTENCES` |
| A new predicate (only then): its check, false sentence, correction; one the VLM judges is only its question | `facts.py` `CHECKS`, `FALSE_EFFECT_SENTENCES`, `CORRECTIONS_WHEN_FALSE`; `VLM_QUESTIONS` (e.g. `"open": "is the {0} open?"`) |
| Holding or letting go of objects | `actions/util/carrying.py` (one rule for "already holding") |

Messages are spoken and end up in the report: say what was done and why it failed, in plain words. Lists the action
matches on (phrases, names) live in one place, the action's module.

Done when: the unit tests of step 5 for the action pass.

## 3. Offer it to the planner

| What | Where |
|---|---|
| `ActionSpec(name, roles text, summary, requires, build)` in `ACTIONS`: feeds the schema, the prompt's action list and the step check | `action_server/src/action_server/llm/schema.py` |
| `ACTIONS_THAT_TAKE_ONE_OBJECT`, when its object can be a category or an anchor | same file |
| Where an object ends up (moved, given away) | `llm/anchors.py` `Anchors.update` |
| The engine's "I'm busy ..." text, by class name | conversation_engine `engine.py` `describe_current_subtask` |
| A new reason that a replan can work around | conversation_engine `engine.py` `REPLAN_REASONS` |

The summary and roles text are the model's whole definition of the action: say what it is for and what it is not for.

Done when: `test_every_action_exists_in_the_action_server` and a compile test of the action pass.

## 4. Tell the model when to use it

In the robot's planner instructions (HERO: hero_bringup `parameters/llm/task_planner.md`): when to plan it (and when
not), how a failure of it is handled, a row in the examples table. Watch for rules that contradict each other (3e and
3f each found one): one rule per situation. An example in the instructions uses other objects and places than the test
cases.

Done when: the real-model test set (step 5) gives sensible plans for the new cases, run twice.

## 5. Test

Levels and tools: `action-server-testing` (unit, harness, end to end on the mock robot, the real-model test set).

- The action with its robot parts faked: every outcome and reason (`test_outcomes.py` `TestActionReasons`), effects
  (`test_facts.py`).
- The planner: compile, a missing role rejected (`test_llm_planner.py`).
- Set-up: the chain it configures into, with what set-up adds (`test_recipe_configuration.py`).
- The engine: how its failures are replanned or end the command (conversation_engine `test_llm_parser.py`).
- The real model: cases in `action_server/scripts/llm_replan_eval.py` where it must be planned and where it must not.
- Simulation, checked against the ground truth: `robot-sim` and `sim-validation` (`play_person.py` when a person
  answers or acts during the step).

Done when: every level above has a case for each outcome, and the simulation runs are recorded with what they showed
and what the simulator kept them from showing.

## 6. Document

- GPSR docs (tue_robocup `challenge_gpsr/doc`): the decision log rows, `GLOSSARY.md` (a new term, the action list, the
  reason list), `KNOWN_ISSUES.md` for what testing found.
- The NER parser (bert_ner) and the GPSR grammar only when the grammar path should produce the action too (a new
  label and retraining); a planner-only action needs neither.

Done when: a reader of the decision log can tell what the action promises and how it was tested.

## When the structure changes

This skill describes where an action is defined today. When that moves (the action registry of item S generates the
schema, prompt and checks from one descriptor), update the tables here in the same change.
