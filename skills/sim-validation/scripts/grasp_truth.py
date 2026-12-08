"""
Compare a robot's grasp check with the ground truth: pick up an object several times; after each pick-up print what the
check said (the effect `holding`), the readings it logged, and whether the object is really at the hand. A held object
is put back between tries.

    python3 grasp_truth.py --robot hero --hand-frame hand_palm_link --object apple --source dinner_table \\
        --watch apple --tries 3

The readings are the "Grasp check of ..." lines robot_skills logs (finger opening, weight, verdict), taken from the
newest ROS log files. Robot-independent: names are arguments; the truth comes from the simulator module.
"""
import argparse
import glob
import json
import os
import sys

import rospy
import tf2_ros

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gazebo_truth  # noqa: E402

STATES = {0: "unknown", 1: "true", 2: "false"}


def newest_log_lines(marker, count=1):
    """
    The last `count` log messages starting with `marker` in the newest ROS log files (~/.ros/log/latest), from the
    marker on, each once (a message appears both in the node's log and in rosout.log).

    Example: newest_log_lines("Grasp check of") -> ["Grasp check of arm_center: finger opening 0.058, ..."]
    """
    messages = []
    for path in sorted(glob.glob(os.path.expanduser("~/.ros/log/latest/*.log")), key=os.path.getmtime):
        with open(path, errors="replace") as log:
            for line in log:
                if marker in line:
                    message = line[line.index(marker):].strip()
                    if message not in messages:
                        messages.append(message)
    return messages[-count:]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--robot", required=True)
    parser.add_argument("--hand-frame", required=True)
    parser.add_argument("--object", required=True, help="object type to pick up, e.g. apple")
    parser.add_argument("--source", required=True, help="furniture to pick it from, e.g. dinner_table")
    parser.add_argument("--watch", required=True, help="part of the simulator model names of the object")
    parser.add_argument("--tries", type=int, default=3)
    args = parser.parse_args(rospy.myargv()[1:])

    rospy.init_node("grasp_truth", anonymous=True)
    from action_server import Client
    buffer = tf2_ros.Buffer()
    tf2_ros.TransformListener(buffer)
    client = Client(args.robot)
    rospy.sleep(1.0)
    pick = [{"action": "pick-up", "object": {"type": args.object}, "source-location": {"id": args.source}}]
    put_back = [{"action": "place", "object": {"type": args.object}, "target-location": {"id": args.source}}]

    for attempt in range(1, args.tries + 1):
        outcome = client.send_task(json.dumps({"actions": pick}))
        check = [STATES[e.state] for o in outcome.outcomes for e in o.effects if e.predicate == "holding"]
        print("try {}: steps {}, check holding {}".format(
            attempt, [(o.action, o.succeeded, o.reason) for o in outcome.outcomes], check or "not run"))
        print("   readings", newest_log_lines("Grasp check of") or "none logged")
        print("   TRUTH   ", gazebo_truth.describe(buffer, args.watch, args.hand_frame), flush=True)
        if outcome.held:
            back = client.send_task(json.dumps({"actions": put_back}))
            print("   put back:", [(o.action, o.succeeded, o.reason) for o in back.outcomes], flush=True)


if __name__ == "__main__":
    main()
