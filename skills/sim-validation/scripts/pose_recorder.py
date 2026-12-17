"""
Record a robot's pose three ways while it drives, to see where a pose error comes from: the simulator's true pose, the
wheel odometry, and the map pose (TF map -> base). Also the age of the newest map transform (a map frame that stops
being published) and whether the node publishing it is alive.

    python3 pose_recorder.py --truth-topic /hero/measurements_ground_truth --odom-topic /hero/base/measurements \\
        --base-frame base_footprint --localization-node /hero/ed --out poses.csv
    # drive the robot (run_task.py with navigate-to tasks), stop with Ctrl-C, then: python3 pose_stats.py poses.csv

Writes one CSV line every 0.5 s (simulated time): t, tx, ty, tyaw, ox, oy, oyaw, mx, my, myaw, map_tf_age, node_alive.
"""
import argparse
import subprocess

import rospy
import tf2_ros
from nav_msgs.msg import Odometry
from tf.transformations import euler_from_quaternion

NAN3 = (float("nan"),) * 3


def pose_of(msg):
    """(x, y, yaw) of a nav_msgs/Odometry"""
    p, q = msg.pose.pose.position, msg.pose.pose.orientation
    return p.x, p.y, euler_from_quaternion([q.x, q.y, q.z, q.w])[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--truth-topic", required=True)
    parser.add_argument("--odom-topic", required=True)
    parser.add_argument("--base-frame", required=True)
    parser.add_argument("--map-frame", default="map")
    parser.add_argument("--localization-node", default="", help="node publishing the map frame, to see if it lives")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(rospy.myargv()[1:])

    rospy.init_node("pose_recorder", anonymous=True)
    buffer = tf2_ros.Buffer(rospy.Duration(30))
    tf2_ros.TransformListener(buffer)
    latest = {}
    rospy.Subscriber(args.truth_topic, Odometry, lambda m: latest.__setitem__("truth", pose_of(m)))
    rospy.Subscriber(args.odom_topic, Odometry, lambda m: latest.__setitem__("odom", pose_of(m)))
    out = open(args.out, "w")
    out.write("t,tx,ty,tyaw,ox,oy,oyaw,mx,my,myaw,map_tf_age,node_alive\n")
    rate = rospy.Rate(2)
    last_check, alive = -10.0, 1
    while not rospy.is_shutdown():
        now = rospy.get_time()
        try:
            t = buffer.lookup_transform(args.map_frame, args.base_frame, rospy.Time(0))
            q = t.transform.rotation
            pose = (t.transform.translation.x, t.transform.translation.y,
                    euler_from_quaternion([q.x, q.y, q.z, q.w])[2])
            age = now - t.header.stamp.to_sec()
        except tf2_ros.TransformException:
            pose, age = NAN3, float("nan")
        if args.localization_node and now - last_check > 5:
            nodes = subprocess.run(["rosnode", "list"], capture_output=True, text=True).stdout.split()
            alive, last_check = int(args.localization_node in nodes), now
        values = (now,) + latest.get("truth", NAN3) + latest.get("odom", NAN3) + pose + (age,)
        out.write(",".join("{:.3f}".format(v) for v in values) + ",{}\n".format(alive))
        out.flush()
        rate.sleep()


if __name__ == "__main__":
    main()
