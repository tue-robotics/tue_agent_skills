---
name: tue-ros-dev
description: Developing in the TU/e robotics ROS1 workspace (tue-env). Use for every feature or fix, before writing code: building, testing, changing code robots use (robot_skills, robot_smach_states, action_server, ED, challenges, bringups), checking a change does not break other users or duplicate existing code, or deciding where robot-specific code belongs.
---

# Working in the tue-env ROS1 workspace

The code runs on several robots (HERO, AMIGO, a humanoid with two hands and its own navigation is coming) and in
simulation. Every change is written for **any robot**; what one robot needs lives behind that robot's parts.

## Workspace

- Repositories live in `~/ros/noetic/repos/github.com/tue-robotics/<repo>`; the catkin workspace
  `~/ros/noetic/system/src/<package>` holds symlinks to them. Edit in `repos/`, run from the workspace.
- Build with `tue-make <package> --no-deps` (a shell function: from a script, `bash -ic 'tue-make <pkg> --no-deps'`).
  Python-only changes need no build; message, service and C++ changes do.
- ROS1 Noetic, Python 3.8. Targets stay on their ROS1 branches: a ROS2 `master` of a dependency breaks `tue-make`.

## Before writing code (every feature or fix)

1. **Reuse before writing.** Search the workspace (`grep -rn` over `~/ros/noetic/repos/github.com/tue-robotics`, by
   what the code does, not only by a name) and the ROS libraries (`/opt/ros/noetic`) for a function that already does
   the job. Reuse or extend it; when two copies exist, merge them. Never write a second one. (Found too late in P4: our
   own pinhole projection next to `image_geometry.PinholeCameraModel`, a look-at helper next to `LookAtEntity`.)
2. **Impact list for shared behaviour.** A change to anything other code uses (a message or service, an ED plugin, a
   robot part, a state or function used by several challenges) starts with a list of every user (grep the workspace,
   C++ and Python, challenges included) and what each relies on.
3. **Regression tests first.** For the users that rely on the old behaviour, tests that pin it down, green on the old
   code before the change; then the change; then the same tests (changed only where the behaviour is meant to change,
   and said so). Prefer adding a new function over changing one with many users.
4. **Design rules:** `robotics-design-rules` (standard shapes, swappable models, honest results, general fixes).
5. **Lean code:** the least code that does the job; a docstring per function with a one-line description first and an
   example of a call and its result; names say what a call does.

## New packages

A new package or repository: the `tue-new-package` skill (layout, CMakeLists, CI, tue-env target, branch).

## Tests

- Python tests run with `python3 -m pytest <package>/test -q` from the package, without a roscore. Add
  `-p no:cacheprovider` to keep the repos clean.
- Doctests of robot_skills / robot_smach_states run through their `test_doctest.py` under nose/catkin; under pytest the
  imported base class `_TestDocTests` fails on its own (not a real failure). A module's doctests:
  `python3 -c "import doctest, robot_skills.base as m; print(doctest.testmod(m))"`.
- Tests that need a roscore, external packages or other tests' state fail for that reason, not for the change: compare
  with the result before the change (`git stash push -- <paths>`, run, `git stash pop`) and report only new failures.
  A project may keep its list of such failures (for the LLM/GPSR work: `tue_robocup/challenge_gpsr/doc/KNOWN_ISSUES.md`).
- CI runs only robot-free tests (unit tests, the mock robot `get_robot("mockbot")`). Simulation tests stay manual: see
  the `robot-sim` skill.
- C++ gtests: the workspace builds with `CATKIN_ENABLE_TESTING=OFF`, so build a package's tests in a separate folder
  (scratchpad): `cmake <repo>/<pkg> -DCATKIN_ENABLE_TESTING=ON -DCMAKE_POLICY_VERSION_MINIMUM=3.5
  -DCATKIN_DEVEL_PREFIX=$PWD/devel && make <test>` (the flag: this machine's CMake is too new for the system's googletest
  sources). Run the test with `LD_LIBRARY_PATH=$PWD/devel/lib:$LD_LIBRARY_PATH`: otherwise it loads the package's
  library from the workspace's `devel/lib`, which is the old build until `tue-make` ran (a fixed bug then still
  "fails"). Lint as CI does: `catkin_lint -W2 <pkg>`.
- A new regression test is shown to fail without the fix (stash the fix, run, pop) before it counts.

## Secrets

Never commit a secret (API key, token, password, credentials in a URL). Secrets live in local untracked files (e.g.
llm_client's `.env/llm.env`, gitignored) or the environment; a repo gets an example file with placeholders. Check
the staged diff before every commit.

## Robot-independent code

A robot differs in its parts (arms and hands, grippers, sensors), its navigation stack, its joint/topic/frame names and
its calibration. Keep each of these behind a seam:

- **Hardware behind robot_skills parts.** Generic code asks the robot's part a question (`Arm.sensed_holding()`,
  `Base` navigation states, `get_arm(required_...)`) instead of reading a sensor or a joint itself. A robot with other
  hardware implements the part's method in its own robot class.
- **Robot values in the robot's own parameters** (`hero_description`, `<robot>_bringup`), read through the part
  (`load_param('skills/<arm>/...')`), never as constants in generic code. Simulation values that differ from the real
  robot go in the simulator group of the bringup launch, chosen by `ROBOT_REAL`.
- **Every configurable value in the bringup, as YAML; every LLM/VLM prompt as a .md file next to it**
  (`<robot>_bringup/parameters/llm/`, like `task_planner.md`), never in Python. Code takes the values as arguments and
  fails clearly when the file is missing; evaluation tools read the same files, so what is evaluated is what the robot
  runs. CI tests pass their own values.
- **Reuse the ROS standard before writing your own:** camera projection is `image_geometry.PinholeCameraModel`
  (`project3dToPixel` matches the rectified image), as people_recognizer_3d and the C++ perception use it.
- **Graceful when a part is missing.** A robot without a sensor or a pose gets "unknown", a fallback or a skipped
  movement, never a crash or a wrong failure. Test that branch (the mock robot lacks most sensors).
- **Any number of arms.** Arms are found with `get_arm`, named by the robot; no arm names in generic code.
- **New hardware assumptions are logged.** When a robot-specific dependency cannot be avoided yet, write it in the
  project's robot-independence log (LLM/GPSR work: `LLM_PLANNING_DISCUSSION.md` section 4.3, fixed in item R) and in
  the docstring.
- **Models and algorithms behind task interfaces**, like hardware behind parts (rules: `robotics-design-rules`, Swappable
  models): perception models behind ED / robot_skills perception (`ed.classify`, the detector's label map, a VLM
  service), language models behind `action_server.llm`'s backends, speech behind the hmi. Which model, weights and
  server is the robot's or the deployment's configuration (bringup, `llm.env`); a model running out of process (a model
  server, its own Python) is reached through a standard protocol so ROS Noetic's Python 3.8 does not constrain it.
- **A model-backed part has two layers** (example: `robot.vlm` over `robot_skills.vlm`):
  - the **library** asks the model its questions: prompts and settings from the bringup, the picture, reading the
    answer. ROS-free, so an offline evaluation on recorded data runs exactly the robot's code;
  - the **part** decides where the input comes from (camera, world model) and never raises into a skill: every failure
    is an "unknown" answer with the reason; an unreachable model makes the part not operational until it answers.
  - Test the library in CI with a fake model; measure it with a manual tool in `scripts/` named `*_eval.py` (needs a
    model and data, never CI); prove the part in simulation against ground truth (`sim-validation`).
- **Calibration that differs between robots is risky:** when you add one, write the check to do on the real robot in
  the project's known issues, with the procedure.
