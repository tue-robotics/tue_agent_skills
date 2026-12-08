# Gazebo (gazebo_ros, ROS1)

## Ground truth

- Objects: `rosservice call /gazebo/get_world_properties` lists the model names; `/gazebo/get_model_state <name> ""`
  gives a model's pose in the world frame (Python: `gazebo_msgs.srv.GetWorldProperties`, `GetModelState`). Model names
  are the simulator's, not the world model's entity ids (`apple-1` in Gazebo, a hash in ED).
- The robot: a pose topic published by a plugin of the robot model (the robot's profile names it). The world frame is
  the map frame when the world model's map is built from the same world at the origin (check once: both poses at start).
- Robot links: TF from `map` (e.g. the hand frame of the robot profile), to compare with object poses.

## Time and processes

- Simulated time is `/clock`; ROS nodes measure durations in it (`rospy.get_time()`), so a slow simulator does not
  shorten them. Check the speed with two `/clock` readings over a few wall seconds.
- The processes to stop: the robot's launch (`roslaunch ... start.launch`), `gzserver` (two processes: the shell
  wrapper and the server), `gzclient` when a GUI runs, and `rosmaster`. gzserver may take tens of seconds after
  SIGINT; then SIGTERM.

## Objects

Objects are spawned at start from a list (the robot's profile names it); changing it needs a restart of the simulator.
Physics is approximate: contacts are soft, objects can roll or be pushed, and plugins may simplify grasping. Judge
manipulation on the ground truth.
