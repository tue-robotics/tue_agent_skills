# HERO (Toyota HSR) in simulation

Simulator: Gazebo (see `../simulators/gazebo.md`). Robot name in ROS: `hero`; namespace `/hero`.

## Start and stop

```bash
hero-start                                 # Gazebo with HERO and the world of ROBOT_ENV (e.g. impuls), background
SIM_TRUE_POSE=true hero-free-mode          # navigation, world model (ED), people recognition, action server
hero-rviz                                  # optional
```

- `hero-start` and `hero-free-mode` are shell functions: from a script, `bash -ic 'hero-start'`.
- Ready: `/hero/hmi` in `rosnode list` (simulator), `/state_machine` (the action server of free mode) and the topic
  `/hero/action_server/task/status`.
- `SIM_TRUE_POSE=true` (off by default, ignored when `ROBOT_REAL=true`): the world model runs without its localization
  (`hero_bringup` `world_model_true_pose.yaml`) and `robot_launch_files` `script/sim_true_pose_localization.py`
  publishes map -> odom from the true pose. Without it the map pose was off by more than 0.2 m about a quarter of the
  time (up to 0.5 m and 50 degrees).
- The world's objects come from `hero_bringup/parameters/simulator/worlds/<ROBOT_ENV>/objects_sdf.yaml` (spawned at
  `hero-start`); the people too: a person model's entry with `person: {posture, tags, shirt_colors}` is what the dummy
  people recognition reports in free mode (a world without one gets random people).
- **GPSR with typed commands** (no speech): in simulation the hmi also runs `random_answerer`, which answers every
  query at once with a random grammar sentence (the hmi takes the first answer of any server). Stop it
  (`rosnode kill /hero/hmi/random_answerer`), start `rosrun challenge_gpsr gpsr.py _robot_name:=hero _test_mode:=true
  _skip:=true _parser:=llm`, and type the commands with the sim-validation skill's `hmi_type.py` (started before
  GPSR; it answers each question on `/hero/hmi/string`, which takes free text). Test mode skips the name trigger and
  the "did I hear you correctly" question. GPSR's own stdout is buffered: read its lines in `~/.ros/log/latest/rosout.log`
  (`grep "/gpsr "`). Tried 2026-11-29: works; an hmi question times out after 10 s. The string answerer (hmi branch `feature/bert-gpsr`) parses every typed sentence with the BERT NER model: about 3 s, longer for the first sentence after a start while the model loads, so a typed answer can miss the 10 s window; give it again at the next question (speech on the real robot goes through dragonfly instead).
- The action server's step time limits can be overridden for a test: `rosparam set /state_machine/step_time_limits
  "{navigate-to: 25.0}"` before free mode starts.

## Topics, frames, parts

| What | Name |
|---|---|
| true pose of the base (nav_msgs/Odometry, frame `map`) | `/hero/measurements_ground_truth` |
| wheel odometry | `/hero/base/measurements` (`/hero/base/measurements_wheel`) |
| base frame / odometry frame | `base_footprint` / `odom` |
| hand frame (to compare with objects) | `hand_palm_link` |
| gripper opening (`hand_motor_joint` in `/hero/joint_states`) | 1 open; about -0.82 closed empty on the real robot |
| base laser (`/hero/base_laser/scan`) | frame `base_range_sensor_link`, 0.18 m above the floor: its scan is drawn at that height in rviz, on the furniture sides, not on the floor |
| wrist force sensor | `/hero/wrist_wrench/raw`, frame `wrist_ft_sensor_frame` |
| arm | `arm_center` (one arm, two-finger gripper) |
| action server log | `~/.ros/log/latest/state_machine-*.log` |

## Known limitations of HERO's simulation (not fixable in our code)

- **The simulated base slips while turning back and forth**: the wheel odometry is right for steady motion but ended
  9.9 m / 140 degrees off after a 25 m route; the localization follows it. Use `SIM_TRUE_POSE` unless testing
  localization.
- **After arriving next to furniture the robot can be boxed in**: its own cell is forbidden in the global costmap and
  every next drive gets "No connectivity to specified constraint". Not seen on the real robot. Restart the simulation.
- **Grasping is helped by a Gazebo plugin** (`hsrb_grasp_hack`) and sometimes misses; the simulated gripper closes on
  nothing anywhere between -0.17 and -0.03 (a held apple reads 0.005 to 0.06), and the simulated wrist force varies by
  several newton without load. Grasp checks are only meaningful against the ground truth.
- **Objects get disturbed**: placing can knock a neighbouring object off the table, a placed object can roll off later.
- **Nobody takes an object in a hand-over**: the hand-over detector never fires; HERO lets go after its waits.
- **The dummy people recognition** reports the world's people (the person models of `objects_sdf.yaml`) in the
  camera's field of view, with no occlusion by walls, at the model's pose in Gazebo (a pushed model is followed). It
  gives each person the corners of the box around them (floor to head, their footprint turned by the model's yaw), cut
  to the image, so ED keeps their picture for the VLM. What it reports (tags, posture, shirt colours) is the entry's
  `person`; what the VLM reports is the model's look, so `person` must say what the model shows (impuls kitchen:
  `person_standing`, standing, arms down, white t-shirt; LNotHolding/RNotHolding, white). Ask for this person as "the
  person in a t-shirt / in white / standing", not "the waving person". A test can add people without a model
  (`rosparam set <node>/world_people "[{x: .., y: .., posture: ..}]"`): only the dummy reports them, and they get no
  picture from `~people` (people in the camera frame) either, since the camera does not show them.
- **Placing the robot** (`/gazebo/set_model_state` of `hsrb`, as `vlm_sim_test.py` does to skip driving): a place
  inside or against furniture makes the physics push the robot, which tipped it over (83 degrees roll at 0.5 m into the
  short couch); restart then. On free floor the base slides on for a few seconds after a jump (0.05 to 0.4 m), and the
  map pose (SIM_TRUE_POSE) follows with a delay: wait until the robot stands still and its map pose agrees.
