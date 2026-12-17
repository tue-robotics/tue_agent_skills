---
name: robot-sim
description: Running a robot in simulation for a test. Use when starting, using or stopping a simulated robot, testing a behaviour in simulation, or judging a result seen there.
---

# Testing in simulation

The method here holds for any robot and simulator. What one robot or simulator needs (commands, topics, frames,
limitations) is in its profile; read the profiles for the robot and simulator in use before starting:

- robots: [`robots/hero.md`](robots/hero.md)
- simulators: [`simulators/gazebo.md`](simulators/gazebo.md)

A new robot or simulator gets its own profile with the same headings.

## Steps of a test run

1. **Choose the mode.** A test that is not about localization runs with the robot's true pose (HERO: `SIM_TRUE_POSE`):
   the estimated pose of a simulated base can drift and makes the arm and the planner act on a wrong world. A test of
   navigation or localization runs without it.
2. **Start fresh** for every test that needs a known world: objects knocked over, a drifted pose or a robot stuck next
   to furniture carry over. Start the simulator, then the robot's software, and wait until the nodes the test needs are
   up (poll `rosnode list` / `rostopic list` in a background command, not a foreground sleep).
3. **Check what was launched** when a launch option matters: `roslaunch --nodes <file>` and
   `roslaunch --args <node> <file>` show what a launch would start without starting it; `roslaunch --dump-params` the
   parameters (a real-robot launch may need files that exist only on the robot: test the selection on a copy without
   the hardware block).
4. **Run the behaviour** through the interface the product uses (the action server's client, the GPSR command), with
   the scripts of the `sim-validation` skill.
5. **Validate against the simulator's ground truth**, never on the robot's own report alone: where the objects really
   are, what is in the hand, where the robot really is. Report "robot said / truth" side by side.
6. **Stop** every process you started, by PID (below), and confirm none is left.

The step is done when the result is judged on ground truth, and a failure is attributed: to the change under test, to
a known limitation of the robot's simulation (its profile), or to something new (logged in the project's known issues).

## Processes

- Start long-running launches in the background; one command per launch.
- Stop by PID: list the launch processes by name, which never matches your own shell:
  `ps -eo pid,comm | awk '$2=="roslaunch"||$2=="rosmaster"||$2=="gzserver"||$2=="llama-server"'` (`ps` shows a ROS
  script under its own name, `roslaunch`, not `python3`). Send SIGINT to the `roslaunch` PIDs, wait until none is left,
  then check that no process of the run remains: every node has the run id in its arguments
  (`ps -eo pid,comm,args | grep <run id from ~/.ros/log/latest>`); SIGTERM what remains, `rosmaster` last. Never
  `pkill -f` / `kill $(pgrep -f <pattern>)`: the pattern is also in the command line of the shell that runs it, which
  then kills itself (happened twice, 2026-12-02). A check that only looked for `python3` once reported "nothing left"
  while 65 nodes of a simulation still ran.
- A test script stopped from the client side leaves the robot's task running: cancel it, or restart the robot software.
- The robot software keeps its records in memory: restarting it loses them (what an arm holds), so a test that needs
  such a state starts from a fresh simulation, not from a restarted robot software.

## Limits of simulation

Simulation proves the logic and the flow, not the hardware: sensors, contact and friction are approximations, and a
robot's simulation model has its own defects (its profile lists the known ones). A behaviour that depends on a sensor
reading or a calibration is tested on the real robot too; write that check in the project's known issues.
