"""
Measure what a robot's grasp check reads with an empty gripper and with an object between its fingers, in simulation:
close the empty gripper several times, then several times with a simulator model put between the open fingers, and
print the finger opening, the check's verdict and whether the object really is at the hand. For calibrating a check
that judges a grasp by the finger opening (robot_skills Arm.sensed_holding), apart from whether a pick-up succeeds.

    python3 gripper_opening_truth.py --robot hero --arm arm_center --hand-frame hand_palm_link \\
        --model apple-2 --offset 0 0 0.06 --pose carrying_pose --tries 5

--offset: where between the fingers the model goes, in the hand frame (metres). The world frame of the simulator is
taken as the map frame (as with SIM_TRUE_POSE). Prints a summary: the highest empty opening and the lowest held one.
Robot-independent: robot, arm, frames and model are arguments; the truth comes from gazebo_truth.py.
"""
import argparse
import os
import sys
import threading

import rospy
import tf2_ros
from gazebo_msgs.msg import ModelState
from gazebo_msgs.srv import SetModelState
from geometry_msgs.msg import PointStamped
from tf2_geometry_msgs import do_transform_point  # noqa: F401 (registers PointStamped with tf2)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gazebo_truth  # noqa: E402

VERDICT = {-1: "empty", 0: "unknown", 1: "holding"}  # robot_skills GripperMeasurement EMPTY, UNKNOWN, HOLDING


def opening_and_verdict(arm):
    """The finger opening the position sensor reads and what the arm's check makes of it"""
    detector = arm._arm.parts.get("gripper_position_detector")
    opening = detector.detect() if detector is not None else None
    return opening, VERDICT.get(arm.sensed_holding(), "unknown")


def hold_between_fingers(buffer, hand_frame, model, offset, stop):
    """
    Keep a simulator model at `offset` in the hand frame until `stop` is set, as a hand holding it there while the
    gripper closes (placed once, it falls before the fingers reach it)
    """
    rate = rospy.Rate(50)
    while not stop.is_set() and not rospy.is_shutdown():
        put_between_fingers(buffer, hand_frame, model, offset)
        rate.sleep()


def put_between_fingers(buffer, hand_frame, model, offset):
    """Place a simulator model at `offset` in the hand frame, at rest"""
    point = PointStamped()
    point.header.frame_id = hand_frame
    point.point.x, point.point.y, point.point.z = offset
    in_map = buffer.transform(point, "map", rospy.Duration(2.0))
    state = ModelState(model_name=model, reference_frame="world")
    state.pose.position = in_map.point
    state.pose.orientation.w = 1.0
    rospy.ServiceProxy("/gazebo/set_model_state", SetModelState)(state)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--robot", required=True)
    parser.add_argument("--arm", required=True, help="the arm's name in robot_skills, e.g. arm_center")
    parser.add_argument("--hand-frame", required=True)
    parser.add_argument("--model", required=True, help="the simulator model to put between the fingers")
    parser.add_argument("--offset", nargs=3, type=float, default=[0.0, 0.0, 0.06])
    parser.add_argument("--tries", type=int, default=5)
    parser.add_argument("--pose", help="a joint goal of the arm to measure in, with the hand free (HERO: carrying_pose)")
    args = parser.parse_args(rospy.myargv()[1:])

    rospy.init_node("gripper_opening_truth", anonymous=True)
    from robot_skills import get_robot
    from robot_skills.arm.arms import GripperTypes
    robot = get_robot(args.robot)
    # robot_skills grants only what is asked for: the gripper, and the pose to measure in
    arm = robot.get_arm(required_arm_name=args.arm, required_gripper_types=[GripperTypes.GRASPING],
                        required_goals=[args.pose] if args.pose else None)
    buffer = tf2_ros.Buffer()
    tf2_ros.TransformListener(buffer)
    rospy.sleep(1.0)
    if args.pose:
        arm.send_joint_goal(args.pose)
        arm.wait_for_motion_done()

    empty, held = [], []
    for attempt in range(1, args.tries + 1):
        arm.gripper.send_goal("open", timeout=5.0)
        arm.gripper.send_goal("close", timeout=5.0)
        rospy.sleep(1.0)
        opening, verdict = opening_and_verdict(arm)
        empty.append(opening)
        print("empty {}: opening {}, check {}, truth {}".format(
            attempt, opening, verdict, gazebo_truth.describe(buffer, args.model, args.hand_frame)), flush=True)
    for attempt in range(1, args.tries + 1):
        arm.gripper.send_goal("open", timeout=5.0)
        stop = threading.Event()
        holder = threading.Thread(target=hold_between_fingers,
                                  args=(buffer, args.hand_frame, args.model, args.offset, stop))
        holder.start()
        rospy.sleep(0.5)
        arm.gripper.send_goal("close", timeout=5.0)
        stop.set()  # let go: what the gripper holds stays, the rest falls
        holder.join()
        rospy.sleep(1.0)
        opening, verdict = opening_and_verdict(arm)
        held.append(opening)
        print("held {}: opening {}, check {}, truth {}".format(
            attempt, opening, verdict, gazebo_truth.describe(buffer, args.model, args.hand_frame)), flush=True)
    arm.gripper.send_goal("open", timeout=5.0)

    empty_values = [o for o in empty if o is not None]
    held_values = [o for o in held if o is not None]
    print("summary: empty max {}, held min {} (the check's line must lie between them)".format(
        max(empty_values) if empty_values else None, min(held_values) if held_values else None), flush=True)


if __name__ == "__main__":
    main()
