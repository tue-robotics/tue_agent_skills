"""
Play the person in a simulated task: give the robot its command when it asks for one, and whenever the robot asks
something while a given step runs (e.g. a help request), first do what a person would do in the world (move a Gazebo
model) and then answer, in turn, or stay silent.

    python3 play_person.py --robot hero --step AskForHelp --command "bring me the bowl from the closet" \
        --answer "I did it" --move shelf4-bowl --to 4.30 1.65 0.80
    python3 play_person.py --robot hero --step AskForHelp --command "open the door to the kitchen" --answer "maybe|done"

--answer: answers in turn, separated by |, the last one repeats; empty: stay silent. Start it before the robot asks
(questions asked before it started are ignored). The command is given again at each new question until a step runs:
a typed sentence can miss the hmi's 10 s window (robot-sim profile). Robot-independent: the robot's namespace and the
step's name (the action server's feedback: the action's class name) are arguments; the hmi is /<robot>/hmi, the action
server /<robot>/action_server/task. Gazebo only for --move.
"""
import argparse
import time

import rospy
from actionlib_msgs.msg import GoalStatus, GoalStatusArray
from action_server_msgs.msg import TaskActionFeedback, TaskActionResult
from gazebo_msgs.msg import ModelState
from gazebo_msgs.srv import GetModelState, SetModelState
from std_msgs.msg import String


class Person(object):
    def __init__(self, robot):
        while rospy.Time.now().is_zero():
            time.sleep(0.05)
        self._since = rospy.Time.now()
        self._active = set()
        self._answered = set()
        self.subtask = ""
        rospy.Subscriber("/{}/hmi/status".format(robot), GoalStatusArray, self._on_status, queue_size=10)
        rospy.Subscriber("/{}/action_server/task/feedback".format(robot), TaskActionFeedback, self._on_feedback,
                         queue_size=10)
        # The last feedback stays after a task ends: a result means no step runs any more
        rospy.Subscriber("/{}/action_server/task/result".format(robot), TaskActionResult, self._on_result, queue_size=10)
        self._say = rospy.Publisher("/{}/hmi/string".format(robot), String, queue_size=1)

    def _on_status(self, msg):
        self._active = {s.goal_id.id for s in msg.status_list
                        if s.status == GoalStatus.ACTIVE and s.goal_id.stamp >= self._since}

    def _on_feedback(self, msg):
        self.subtask = msg.feedback.current_subtask

    def _on_result(self, msg):
        self.subtask = ""

    def question(self, timeout):
        end = time.time() + timeout
        while time.time() < end and not rospy.is_shutdown():
            waiting = self._active - self._answered
            if waiting:
                return sorted(waiting)[0]
            rospy.sleep(0.2)
        return None

    def answer(self, question, sentence):
        self._answered.add(question)
        wait = time.time() + 10
        while self._say.get_num_connections() == 0 and time.time() < wait:
            rospy.sleep(0.1)
        print("{} answering ({} connection(s))".format(time.strftime("%H:%M:%S"), self._say.get_num_connections()),
              flush=True)
        end = time.time() + 8
        while time.time() < end and question in self._active:
            self._say.publish(String(data=sentence))
            later = time.time() + 1.0
            while time.time() < later and question in self._active:
                rospy.sleep(0.05)  # stop sending as soon as the question is taken
        print("{} said: {}".format(time.strftime("%H:%M:%S"), sentence), flush=True)


def move_model(name, x, y, z):
    get = rospy.ServiceProxy("/gazebo/get_model_state", GetModelState)
    state = get(name, "")
    target = ModelState(model_name=name, pose=state.pose)
    target.pose.position.x, target.pose.position.y, target.pose.position.z = x, y, z
    rospy.ServiceProxy("/gazebo/set_model_state", SetModelState)(target)
    print("{} moved {} to ({}, {}, {})".format(time.strftime("%H:%M:%S"), name, x, y, z), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--robot", required=True, help="the robot's namespace, e.g. hero")
    parser.add_argument("--step", required=True, help="the step whose questions to answer, e.g. AskForHelp")
    parser.add_argument("--command", required=True)
    parser.add_argument("--answer", default="done",
                        help="the answers to help questions in turn, separated by |; the last one repeats; empty: silent")
    parser.add_argument("--move", help="Gazebo model to move when HERO asks for help")
    parser.add_argument("--to", nargs=3, type=float)
    parser.add_argument("--timeout", type=float, default=900)
    args = parser.parse_args(rospy.myargv()[1:])
    rospy.init_node("play_person", anonymous=True)
    person = Person(args.robot)
    # The typed path parses every sentence with the NER model (about 3 s; longer for the first one after a start), and a
    # query gives up after 10 s: give the command again at each new question until a step runs
    for _ in range(6):
        question = person.question(args.timeout)
        if question is None:
            print("GPSR never asked for a command")
            return 1
        person.answer(question, args.command)
        end = time.time() + 15
        while time.time() < end and not person.subtask:
            rospy.sleep(0.2)
        if person.subtask:
            break
    end = time.time() + args.timeout
    while time.time() < end and not rospy.is_shutdown():
        question = person.question(5)
        if question is None:
            continue
        if person.subtask != args.step:
            print("{} a question that is no help request (subtask {}): stop".format(time.strftime("%H:%M:%S"),
                                                                                  person.subtask), flush=True)
            return 0
        print("{} the robot asks during {}".format(time.strftime("%H:%M:%S"), args.step), flush=True)
        if args.move:
            move_model(args.move, *args.to)
        answers = args.answer.split("|")
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        args.answer = "|".join(answers) if answers else args.answer
        if answer:
            person.answer(question, answer)
        else:
            person._answered.add(question)
            print("{} stays silent".format(time.strftime("%H:%M:%S")), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
