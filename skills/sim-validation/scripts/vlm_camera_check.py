"""
What the VLM sees in one camera frame of the simulated robot, next to what is really in view (Gazebo's models
projected into the camera, without occlusion: a model behind a wall still counts).

    python3 vlm_camera_check.py                                  # HERO's head camera, llm_client's vlm job
    python3 vlm_camera_check.py --question "Is there a drink on the table?" --save /tmp/frame.jpg

Needs the simulator (no robot software: the camera is placed in the world from the simulator's true base pose and TF
base -> camera) and the model server (llm_client's vlm job, see llama_server_ros). Robot-specific: the topics and frames
(arguments, defaults for HERO).
"""
import argparse
import json
import math
import os
import sys

import cv2
import numpy as np
import rospy
import tf2_ros
from cv_bridge import CvBridge
from nav_msgs.msg import Odometry
from sensor_msgs.msg import CameraInfo, Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gazebo_truth import model_positions  # noqa: E402

SCHEMA = {
    "type": "object",
    "properties": {"objects": {"type": "array", "items": {"type": "string"}}, "answer": {"type": "string"}},
    "required": ["objects", "answer"],
    "additionalProperties": False,
}
INSTRUCTIONS = (
    "You look at camera images for a household robot. List every object and piece of furniture you can see, "
    "one or two words each, and answer the question."
)


def rotation_matrix(q):
    """The 3x3 rotation of a quaternion with fields x, y, z, w"""
    return np.array([
        [1 - 2 * (q.y ** 2 + q.z ** 2), 2 * (q.x * q.y - q.z * q.w), 2 * (q.x * q.z + q.y * q.w)],
        [2 * (q.x * q.y + q.z * q.w), 1 - 2 * (q.x ** 2 + q.z ** 2), 2 * (q.y * q.z - q.x * q.w)],
        [2 * (q.x * q.z - q.y * q.w), 2 * (q.y * q.z + q.x * q.w), 1 - 2 * (q.x ** 2 + q.y ** 2)],
    ])


def world_to_camera(true_base_pose, base_to_camera):
    """
    The function that takes a point of the simulator's world into the camera's optical frame (z forward, x right,
    y down): through the true base pose (simulator) and the robot's own TF from the base to the camera.

    :param true_base_pose: geometry_msgs/Pose of the base in the world
    :param base_to_camera: geometry_msgs/Transform from tf_buffer.lookup_transform(camera_frame, base_frame, ...)
    """
    r_world_base = rotation_matrix(true_base_pose.orientation)
    t_world_base = np.array([true_base_pose.position.x, true_base_pose.position.y, true_base_pose.position.z])
    r_camera_base = rotation_matrix(base_to_camera.rotation)
    t_camera_base = np.array([base_to_camera.translation.x, base_to_camera.translation.y, base_to_camera.translation.z])

    def transform(point):
        in_base = r_world_base.T.dot(np.array(point) - t_world_base)
        return r_camera_base.dot(in_base) + t_camera_base

    return transform


def in_view(to_camera, info, positions, max_distance):
    """
    The models whose position projects into the camera image, nearest first.

    Example: in_view(..., {"coke-1": (4.0, 1.2, 0.8), "bed": (9.0, 3.0, 0.4)}, ...) -> [("coke-1", 1.8, (412, 300))]
    (the bed is behind the camera or out of the image)

    :param to_camera: function world point -> camera point, see world_to_camera
    :return: list of (model name, distance in metres, (column, row) in the image)
    """
    k = np.array(info.K).reshape(3, 3)
    seen = []
    for name, position in positions.items():
        x, y, z = to_camera(position)
        if z <= 0.1 or math.sqrt(x * x + y * y + z * z) > max_distance:
            continue
        u, v = k[0, 0] * x / z + k[0, 2], k[1, 1] * y / z + k[1, 2]
        if 0 <= u < info.width and 0 <= v < info.height:
            seen.append((name, round(math.sqrt(x * x + y * y + z * z), 2), (int(u), int(v))))
    return sorted(seen, key=lambda s: s[1])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--image", default="/hero/head_rgbd_sensor/rgb/image_raw")
    parser.add_argument("--info", default="/hero/head_rgbd_sensor/rgb/camera_info")
    parser.add_argument("--frame", default="head_rgbd_sensor_rgb_frame", help="the camera's optical frame")
    parser.add_argument("--base-frame", default="base_footprint")
    parser.add_argument("--true-pose", default="/hero/measurements_ground_truth", help="the simulator's base pose")
    parser.add_argument("--question", default="What is the largest piece of furniture?")
    parser.add_argument("--max-distance", type=float, default=6.0, help="metres; farther models do not count")
    parser.add_argument("--save", default="/tmp/vlm_camera_check.jpg", help="where to save the frame")
    args = parser.parse_args()

    from llm_client import for_job

    rospy.init_node("vlm_camera_check", anonymous=True)
    tf_buffer = tf2_ros.Buffer()
    tf2_ros.TransformListener(tf_buffer)
    image = rospy.wait_for_message(args.image, Image, timeout=10)
    info = rospy.wait_for_message(args.info, CameraInfo, timeout=10)

    frame = CvBridge().imgmsg_to_cv2(image, "bgr8")
    jpeg = cv2.imencode(".jpg", frame)[1].tobytes()
    cv2.imwrite(args.save, frame)
    true_pose = rospy.wait_for_message(args.true_pose, Odometry, timeout=10).pose.pose
    base_to_camera = tf_buffer.lookup_transform(args.frame, args.base_frame, rospy.Time(0), rospy.Duration(3.0))
    truth = in_view(world_to_camera(true_pose, base_to_camera.transform), info, model_positions(""), args.max_distance)

    job = for_job("vlm")
    completion = job.generate(INSTRUCTIONS, [{"role": "user", "content": args.question}], SCHEMA, images=[jpeg])
    answer = json.loads(completion.text)

    print("model: {}".format(job.describe()))
    print("frame: {}x{} saved to {}".format(image.width, image.height, args.save))
    print("VLM ({:.2f} s, {} tokens in, {} out)".format(completion.latency, completion.prompt_tokens,
                                                         completion.completion_tokens))
    print("  sees:   {}".format(", ".join(answer["objects"]) or "nothing"))
    print("  answer: {} -> {}".format(args.question, answer["answer"]))
    print("TRUTH (models in view, nearest first, without occlusion)")
    for name, distance, pixel in truth:
        print("  {:30s} {:5.2f} m  at pixel {}".format(name, distance, pixel))


if __name__ == "__main__":
    main()
