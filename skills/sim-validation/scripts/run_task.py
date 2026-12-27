"""
Send tasks to a robot's action server and print, per task, what the robot reports next to the ground truth.

Robot-independent: the robot name, its frames and the objects to watch are arguments. Each task is a recipe: a JSON
list of actions as the action server takes them.

    python3 run_task.py --robot hero --hand-frame hand_palm_link --base-frame base_footprint --watch apple \\
        '[{"action": "pick-up", "object": {"type": "apple"}, "source-location": {"id": "dinner_table"}}]' \\
        '[{"action": "place", "object": {"type": "apple"}, "target-location": {"id": "dinner_table"}}]'

Prints for each task: result code and time, how far the base moved, every step (action, succeeded, reason), the
checked effects, what the robot says it holds, its report, and the ground truth of the watched objects (which are at
the hand). Needs the robot's action_server package (Client) and a simulator truth module (gazebo_truth.py).
"""
import argparse
import json
import math
import os
import sys
import time

import rospy
import tf2_ros

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gazebo_truth  # noqa: E402  (simulator-specific; another simulator provides the same functions)

STATES = {0: "unknown", 1: "true", 2: "false"}


def run(client, recipe):
    """Send one recipe (list of actions) and wait for the task's TaskOutcome"""
    return client.send_task(json.dumps({"actions": recipe}))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("recipes", nargs="+", help="one JSON list of actions per task")
    parser.add_argument("--robot", required=True, help="robot name of the action server, e.g. hero")
    parser.add_argument("--hand-frame", required=True, help="frame of the hand, to see what is in it")
    parser.add_argument("--base-frame", required=True, help="frame of the base, to see how far it moved")
    parser.add_argument("--watch", default="", help="part of the simulator model names to report, e.g. apple")
    args = parser.parse_args(rospy.myargv()[1:])

    rospy.init_node("run_task", anonymous=True)
    from action_server import Client  # here: it waits for the action server
    buffer = tf2_ros.Buffer()
    tf2_ros.TransformListener(buffer)
    client = Client(args.robot)
    rospy.sleep(1.0)

    for number, text in enumerate(args.recipes, 1):
        before = gazebo_truth.frame_position(buffer, args.base_frame)
        start = time.time()
        outcome = run(client, json.loads(text))
        after = gazebo_truth.frame_position(buffer, args.base_frame)
        print("task {}: result {} in {:.1f} s, base moved {:.2f} m".format(
            number, outcome.result, time.time() - start, math.dist(before[:2], after[:2])))
        print("   steps  ", [(o.action, o.succeeded, o.reason) for o in outcome.outcomes])
        print("   effects", [(e.predicate, " ".join(e.arguments), STATES[e.state])
                             for o in outcome.outcomes for e in o.effects])
        print("   held   ", [(h.arm, h.entity.type) for h in outcome.held], "| report:", repr(outcome.report))
        if args.watch:
            print("   TRUTH  ", gazebo_truth.describe(buffer, args.watch, args.hand_frame), flush=True)


if __name__ == "__main__":
    main()
