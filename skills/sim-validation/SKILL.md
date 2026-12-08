---
name: sim-validation
description: Proving a robot behaviour in simulation with ground truth. Use when checking a task, a grasp or place, navigation or localization in simulation, or measuring how far the robot's own view is from what really happened.
---

# Validating in simulation with ground truth

A simulated run proves something only when the robot's report is compared with the simulator's ground truth. The
scripts in `scripts/` do that comparison; they take the robot's names as arguments (the robot's profile in the
`robot-sim` skill lists them) and read the truth through `scripts/gazebo_truth.py` (Gazebo; another simulator gets a
module with the same functions). Start the simulation as the `robot-sim` skill describes, then pick the check:

| Question | Script |
|---|---|
| What did a task do, step by step, and what really happened? | `run_task.py` (any recipes: navigate, pick up, place, ...) |
| Does the grasp check say what is really in the hand? | `grasp_truth.py` (repeated pick-ups, check vs truth, put back) |
| What does the grasp check read empty and with an object between the fingers (calibration)? | `gripper_opening_truth.py` (closes in the air, then with a model held between the fingers; no pick-up needed) |
| Where is an object, what is at the hand? | `gazebo_truth.py <pattern> --frame <hand frame>` |
| Where does a pose error come from (odometry, localization, a missing map frame)? | `pose_recorder.py` while driving, then `pose_stats.py` |
| What does the robot do with a typed command (planning, questions, replanning)? | `conversation_engine_topics.launch` (below) |
| How does a challenge (e.g. GPSR) handle typed commands, without speech? | `hmi_type.py` (answers the robot's questions in order) |
| What does the robot do when a person answers or acts during a step (a help request, a question)? | `play_person.py` (the command, then per question of that step: a Gazebo model moved, an answer in turn or silence) |
| Does the robot's VLM code (robot.vlm, ED's pictures, FindPeople with attribute sources, VLM facts) answer right in simulation? | `vlm_sim_test.py --scenario vlm_sim_scenarios/<world>.yaml --profile cloud` (places the robot per viewpoint, then the robot's own code; truth = the models' types and looks, expected answers written from the saved frames: `--frames-only` first; exit code 1 when any judged answer is not correct) |
| What does the VLM see in the robot's camera, against what is really in view? | `vlm_camera_check.py` (one frame to llm_client's `vlm` job; truth = Gazebo models projected through the true base pose and TF, **without occlusion**: count only what the frame shows, e.g. check against the depth image; needs only `hero-start` and the model server) |

Run with `python3 scripts/<name>.py --help` for the arguments. HERO examples:

```bash
S=~/.claude/skills/sim-validation/scripts
python3 $S/run_task.py --robot hero --hand-frame hand_palm_link --base-frame base_footprint --watch apple \
    '[{"action": "pick-up", "object": {"type": "apple"}, "source-location": {"id": "dinner_table"}}]'
python3 $S/grasp_truth.py --robot hero --hand-frame hand_palm_link --object apple --source dinner_table --watch apple
python3 $S/pose_recorder.py --truth-topic /hero/measurements_ground_truth --odom-topic /hero/base/measurements \
    --base-frame base_footprint --localization-node /hero/ed --out /tmp/poses.csv
```

## A typed command end to end

The conversation engine can run on topics instead of speech: start the robot's action server (HERO: free mode), then
`scripts/conversation_engine_topics.launch` with the robot's conversation parameters, record what the robot says, and
type the command:

```bash
roslaunch ~/.claude/skills/sim-validation/scripts/conversation_engine_topics.launch robot:=hero \
    challenge:=challenge_gpsr config:=$ROBOT_BRINGUP_PATH/parameters/interaction/conversation_engine.yaml
rostopic echo -p /robot_to_user > said.txt &
rostopic pub -1 /user_to_robot std_msgs/String "data: 'find an apple on the kitchen cabinet'"
```

The engine's log (`~/.ros/log/latest/conversation_engine*.log`) has one line per plan (`LLM planner: '...' -> ...`),
task (`Task sent: ...`) and replan (`Replan 1/5 of '...': find not_found`). A command whose first plan cannot succeed
(an object that is not where the command says) tests the replanning. Check the end state against the ground truth.

## Judging a result

- **Report both sides.** For every step: what the robot said (outcome, reason, effects, what it holds, its report) and
  the truth (where the objects are, what is at the hand, where the base is). A step is verified only when they agree.
- **Attribute every disagreement**: the change under test, a limitation listed in the robot's simulation profile
  (`robot-sim`), or something new, which goes into the project's known issues with the numbers.
- **One run is an example, not a measure.** Grasping and placing in simulation vary from run to run; repeat a few times
  (`grasp_truth.py --tries`) before concluding that a check works or fails.
- **Measure before tuning.** For a pose problem, record a route first (`pose_recorder.py`), compare with
  `pose_stats.py`, change one setting, record the same route again.
