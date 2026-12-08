---
name: robotics-design-rules
description: Design rules for robotics code and designs in this workspace. Use when designing a feature, choosing a vocabulary or message shape (states, reasons, facts, actions), writing functions, or fixing a failure seen in a test or simulation.
---

# Design rules

## Standard shapes

A closed list or structure (failure reasons, states, facts, action vocabularies, message fields) follows what robotics
standardised or the state of the art uses, and names it in the docstring or message comment. Examples in use:

- step outcomes: actionlib's terminal status plus a code from a fixed list (as move_base_flex / MoveIt result codes);
- facts: PDDL predicates, written as in PDDL `(holding arm_center apple-3)`, message shaped like ROSPlan's
  `KnowledgeItem`, with true / false / unknown;
- grasp state: robot_skills' `GripperMeasurement` (HOLDING / EMPTY / UNKNOWN).

Where no standard exists, say so and stay mappable to the nearest one.

## Swappable models and algorithms

Learned models and fast-moving algorithms (detectors, segmenters, classifiers, VLMs, LLMs, speech recognition, pose
estimators) are replaced every few months. Treat each one like hardware: callers depend on **the task**, never on the
model.

- **An interface per task, in the project's words**: what goes in and what comes out (`describe(crop, attributes) ->
  values or unknown`, `check(crop, question) -> yes / no / unknown`, `plan(command) -> Plan`, `detect(image) ->
  labelled boxes`), with the project's closed lists and an explicit unknown. No model-specific labels, prompt formats,
  token or tensor layouts, or library types cross it.
- **The model is configuration**: which model, weights, server or runtime is a parameter of the robot or deployment
  (bringup, settings file), never a constant in the caller. Swapping a model is a configuration change plus an
  evaluation, not a code change in its users.
- **One adapter per backend or runtime** (an OpenAI-compatible server, an ONNX/TensorRT runtime in-process, a cloud
  API): the adapter translates the interface to that backend and back. Prefer a standard protocol where one exists
  (OpenAI chat completions for language and vision-language models, ONNX for networks) so a new model often needs no
  new adapter.
- **Measured before swapped**: each interface has an evaluation set and a few numbers (accuracy, how often "unknown" is
  right, latency, memory on the target hardware); a new model replaces the old one only after it is measured on that set.
- **Honest outputs**: a model's confidence maps to the interface's answers (low confidence -> unknown), and a model is
  never the only judge where the design says so.

Examples in use: the planner's backends (`action_server.llm` `OpenAIBackend`, `ClaudeBackend`, `ClaudeCodeBackend`,
chosen in `llm.env`); the detector's label map (detector labels -> the object list, configurable per model).

## General fixes

A failure is fixed at its cause, so the result holds on the real robot, in every arena, for every object. A test or
simulation run is made to pass only by fixing the behaviour it exercises. When only a narrow fix is possible, say so and
ask. A simulator limitation is reported as one (see the `robot-sim` skill), and handled with a simulation-only option
that the real robot ignores, never with a special case in the code.

## Reuse before writing

Never write a function the code base or a ROS standard library already has: duplication is the worst kind of debt.
Before creating a function, search the workspace (`~/ros/noetic/repos/github.com/tue-robotics`) by what it does
(the verbs and nouns of its job, not only the name you would give it) and the ROS libraries (`/opt/ros/noetic`); reuse
or extend what exists, and when two copies are found, merge them into one. Examples found too late: our own pinhole
projection next to `image_geometry.PinholeCameraModel`; a look-at helper next to `LookAtEntity`; an entity-naming
helper next to the actions' own. A design note says what was searched and found; a review asks for duplicates.

A change to shared behaviour (a message, an ED plugin, a state many challenges use) starts with an impact list of
every user (grep the workspace) and regression tests for the users that rely on the old behaviour, green on the old
code before the change.

## Readable code

- Every function and class gets a short docstring whose first line says what it does, before the `:param` lines;
  parsing functions and functions returning a structure get an example of input and output:
  `" I found a apple " -> "I found a apple."`.
- Names say what they hold or do in the project's words (`person_took_it`, `unconfigured_action`, `force_before_grasp`),
  so a reader follows without the design session: what a call does for the caller (`generate`, `attach_images`,
  `detect_image_type`), not a protocol's word (`complete`) or a vague helper word (`with_images`, `mime_type`).
- Classes that are swapped for one another implement one abstract base class (`abc.ABC`) that documents the contract
  once; shared steps become functions of that module.

## Honest results

What a step reports must match what happened: judge success by evidence (sensors, the world model), report what could
not be checked as unknown, and let what was sensed correct what was recorded. Behaviour that only looks successful
(a stopped drive "arrived", a grasp on nothing "succeeded") is a bug to fix, also in shared skills.
