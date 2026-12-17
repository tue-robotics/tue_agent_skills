"""
Answer a robot's speech questions by typing: wait until the robot's hmi asks something (a query goal is active), then
send the next sentence on the hmi's string topic, as if it was heard. For running a challenge (e.g. GPSR) in
simulation without speech; stop the simulator's random answerer first, or it answers before you.

    python3 hmi_type.py --hmi /hero/hmi "bring me an apple from the dinner table" "put it back"

Each sentence is sent at the next question; between sentences the script waits until the robot asks again (up to
--timeout seconds each). Only questions asked after the script started are answered (a client that was killed leaves
its question in the hmi's status list): start it before the robot asks. Prints when it sent what. Robot-independent: the hmi namespace is an
argument.
"""
import argparse
import time

import rospy
from actionlib_msgs.msg import GoalStatus, GoalStatusArray
from std_msgs.msg import String


class Hmi(object):
    def __init__(self, namespace):
        self._active = set()
        self._answered = set()
        #: Only questions asked after this tool started are answered: a client that was killed leaves its question in
        #: the hmi's status list, where it looks like a new one
        while not rospy.is_shutdown() and rospy.Time.now().is_zero():
            time.sleep(0.05)  # simulated time is 0 until the first clock message
        self._since = rospy.Time.now()
        rospy.Subscriber(namespace + "/status", GoalStatusArray, self._on_status, queue_size=10)
        self._say = rospy.Publisher(namespace + "/string", String, queue_size=1, latch=False)

    def _on_status(self, msg):
        self._active = {s.goal_id.id for s in msg.status_list
                        if s.status == GoalStatus.ACTIVE and s.goal_id.stamp >= self._since}

    def wait_for_question(self, timeout):
        """The id of a question (query goal) that is active and not answered yet; None after the timeout"""
        end = time.time() + timeout
        while not rospy.is_shutdown() and time.time() < end:
            waiting = self._active - self._answered
            if waiting:
                return sorted(waiting)[0]
            rospy.sleep(0.2)
        return None

    def answer(self, question, sentence, seconds=8.0):
        """
        Send the sentence for this question, again every second while the question stays open: an answer that
        arrives before the answering server starts on the question is dropped by it. Returns whether the question
        was taken within `seconds` (an hmi question times out after 10 s).
        """
        self._answered.add(question)
        connected = time.time() + 10.0
        while self._say.get_num_connections() == 0 and time.time() < connected:
            rospy.sleep(0.1)  # what a publisher sends before its connection exists is lost
        end = time.time() + seconds
        while time.time() < end:
            self._say.publish(String(data=sentence))
            next_send = time.time() + 1.0
            while time.time() < next_send and question in self._active:
                rospy.sleep(0.05)
            if question not in self._active:
                return True
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("sentences", nargs="+", help="what to answer, in order")
    parser.add_argument("--hmi", default="/hero/hmi", help="namespace of the robot's hmi")
    parser.add_argument("--timeout", type=float, default=900.0, help="seconds to wait for each question")
    args = parser.parse_args(rospy.myargv()[1:])
    rospy.init_node("hmi_type", anonymous=True)
    hmi = Hmi(args.hmi)
    for sentence in args.sentences:
        question = hmi.wait_for_question(args.timeout)
        if question is None:
            print("no question within {} s; not sent: {}".format(args.timeout, sentence), flush=True)
            return 1
        taken = hmi.answer(question, sentence)
        print("{} sent: {}{}".format(time.strftime("%H:%M:%S"), sentence, "" if taken else " (question still open)"),
              flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
