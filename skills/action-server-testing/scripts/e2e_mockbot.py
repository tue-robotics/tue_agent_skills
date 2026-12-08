"""
Run the real action server on the mock robot behind a private roscore, send it tasks through the real client, and print
what comes back. Tests the parts unit tests cannot: messages crossing ROS, actionlib, the client and its report. No
simulator, no robot; the roscore on its own port leaves a running simulation alone.

    python3 e2e_mockbot.py '[{"action": "say", "sentence": "hello"}]' '[{"action": "fly"}]'

Each argument is one task: a JSON list of actions as the action server takes them. Prints per task: the result code,
every step (action, number of its recipe action, succeeded, reason), what the robot holds and its report. Stops every process it started.
"""
import argparse
import json
import os
import signal
import subprocess
import sys
import time

PORT = 11399  # a roscore of its own, apart from the usual 11311


def wait_for(condition, seconds, what):
    """Wait until condition() is true, at most `seconds`; raise when it never is"""
    end = time.time() + seconds
    while time.time() < end:
        if condition():
            return
        time.sleep(0.5)
    raise RuntimeError("{} did not come up within {} s".format(what, seconds))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("recipes", nargs="+", help="one JSON list of actions per task")
    parser.add_argument("--robot", default="mockbot", help="robot of robot_skills to run the action server with")
    parser.add_argument("--robot-env", default=os.environ.get("ROBOT_ENV", "impuls"))
    args = parser.parse_args()

    env = dict(os.environ, ROS_MASTER_URI="http://localhost:{}".format(PORT), ROBOT_ENV=args.robot_env)
    started = []
    try:
        started.append(subprocess.Popen(["roscore", "-p", str(PORT)], env=env, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL, start_new_session=True))
        wait_for(lambda: subprocess.run(["rostopic", "list"], env=env, capture_output=True).returncode == 0, 30,
                 "the roscore")
        started.append(subprocess.Popen(["rosrun", "action_server", "main.py", "_robot_name:=" + args.robot],
                                        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                        start_new_session=True))
        task_topic = "/{}/action_server/task/status".format(args.robot)
        wait_for(lambda: task_topic in subprocess.run(["rostopic", "list"], env=env, capture_output=True,
                                                      text=True).stdout, 60, "the action server")
        client_code = """
import json, sys, rospy
from action_server import Client
rospy.init_node("e2e_mockbot_client", anonymous=True)
client = Client(sys.argv[1])
for number, recipe in enumerate(sys.argv[2:], 1):
    outcome = client.send_task(json.dumps({"actions": json.loads(recipe)}))
    print("task {}: result {}, steps {}, held {}, report {!r}".format(
        number, outcome.result, [(o.action, o.step, o.succeeded, o.reason) for o in outcome.outcomes],
        [(h.arm, h.entity.type) for h in outcome.held], outcome.report), flush=True)
"""
        done = subprocess.run([sys.executable, "-c", client_code, args.robot] + args.recipes, env=env,
                              capture_output=True, text=True, timeout=300)
        print("\n".join(line for line in done.stdout.splitlines() if line.startswith("task ")) or done.stderr[-2000:])
    finally:
        for process in reversed(started):
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGINT)
        time.sleep(2)
        for process in started:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)


if __name__ == "__main__":
    main()
