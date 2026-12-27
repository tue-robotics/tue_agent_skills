"""
Ground truth from Gazebo, for checking what a robot reports against what really happened in the simulation.

Simulator-specific: another simulator gets its own module with the same functions (model_positions, frame_position,
near). Run as a script it prints the models matching a pattern and their distance to a robot frame:

    python3 gazebo_truth.py apple --frame hand_palm_link
"""
import argparse
import math

import rospy
import tf2_ros
from gazebo_msgs.srv import GetModelState, GetWorldProperties


def model_positions(pattern):
    """
    Where the simulator's models whose name contains `pattern` are, in the world frame.

    Example: model_positions("apple") -> {"apple-1": (4.0, 1.2, 0.78), "apple-2": (4.2, 1.3, 0.78)}
    """
    names = rospy.ServiceProxy("/gazebo/get_world_properties", GetWorldProperties)().model_names
    state = rospy.ServiceProxy("/gazebo/get_model_state", GetModelState)
    positions = {}
    for name in names:
        if pattern in name:
            p = state(name, "").pose.position
            positions[name] = (p.x, p.y, p.z)
    return positions


def frame_position(tf_buffer, frame, reference="map"):
    """Where a TF frame of the robot is in the reference frame (the world frame in simulation), as (x, y, z)"""
    t = tf_buffer.lookup_transform(reference, frame, rospy.Time(0), rospy.Duration(2.0)).transform.translation
    return t.x, t.y, t.z


def near(positions, point, within):
    """
    The models of `positions` within `within` metres of `point`, with their distance.

    Example: near({"apple-1": (3.9, 1.74, 0.62)}, (3.92, 1.70, 0.66), 0.15) -> {"apple-1": 0.06}
    """
    return {name: round(math.dist(p, point), 3) for name, p in positions.items() if math.dist(p, point) < within}


def describe(tf_buffer, pattern, frame, within=0.15):
    """
    One line of ground truth: which models matching `pattern` are at `frame` (in the hand), and where all of them are.

    Example: "at hand_palm_link: {'apple-1': 0.06} | apple-1 (3.9, 1.74, 0.62) d=0.06, apple-2 (4.2, 1.3, 0.78) d=0.51"
    """
    positions = model_positions(pattern)
    point = frame_position(tf_buffer, frame)
    listed = ", ".join("{} ({:.2f}, {:.2f}, {:.2f}) d={:.2f}".format(n, *p, math.dist(p, point))
                       for n, p in sorted(positions.items()))
    return "at {}: {} | {}".format(frame, near(positions, point, within) or "nothing", listed or "no " + pattern)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("pattern", help="part of the model names, e.g. apple")
    parser.add_argument("--frame", required=True, help="robot frame to measure from, e.g. the hand frame")
    args = parser.parse_args(rospy.myargv()[1:])
    rospy.init_node("gazebo_truth", anonymous=True)
    buffer = tf2_ros.Buffer()
    tf2_ros.TransformListener(buffer)
    rospy.sleep(1.0)
    print(describe(buffer, args.pattern, args.frame))
