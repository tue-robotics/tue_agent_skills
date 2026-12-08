"""
The robot's VLM in simulation, through the robot's own code, against the simulator's truth (LLM_PLANNING_DISCUSSION.md
37o, P4d): per viewpoint of a scenario the robot is placed (Gazebo), looks, and then

- objects: ED segments the furniture (SegmentObjects), robot.vlm describes every entity ED made from ED's picture of it;
  truth = the type of the nearest simulator model (only what ED saw is judged: what is hidden is never asked);
- checks: robot.vlm.check of a yes-or-no question about an entity (its projected region) or the whole image, against
  the expected answer the scenario gives (written from the saved camera frame: only what is visible);
- facts: action_server's fact check, e.g. (open fridge), against the expected state (null: reported, not judged);
- people: the people pipeline (ED detect_people, in simulation the dummy recognition with the person's box) and
  robot.vlm.describe of each person from ED's picture, against the person model's look; and FindPeople with the robot's
  attribute sources (skills.yaml, or the find's own `sources`, e.g. {} for the people pipeline only), against the
  person who should be found.

Every answer is judged: correct, wrong, declined (the robot could not tell), failed (no answer: no model, no picture),
missed (the person was not detected) or unchecked (a find whose attributes were not all checked). A find is right only
when every attribute was checked; a find that should fail only when the person was detected and described in that view
(else nobody was there to reject). Not judged: an expected answer of null, and an object ED segmented that is not
clearly one model (unmatched, counted). The exit code is 1 when any judged answer is not correct.

    python3 vlm_sim_test.py --scenario vlm_sim_scenarios/impuls.yaml --profile cloud --output run.json
    python3 vlm_sim_test.py --scenario vlm_sim_scenarios/impuls.yaml --frames-only   # place, look, save the frames

Needs the simulation with the robot's software (robot-sim skill: hero-start, SIM_TRUE_POSE=true hero-free-mode) and a
model for llm_client's vlm job (--profile cloud: Claude through Claude Code; local: the model server). Placing the robot
avoids the navigation, which is not under test (and can box the simulated robot in, see the robot's profile).
"""
import argparse
import json
import math
import os
import sys
import time

import yaml

#: Seconds for the robot to settle after it is placed, and for the head after it looks
SETTLE = 2.0
#: The judgements that make a run fail
NOT_RIGHT = ("wrong", "declined", "failed", "missed", "unchecked")


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--scenario", required=True, help="the scenario YAML (viewpoints, expected answers)")
    parser.add_argument("--profile", choices=["local", "cloud"], help="llm_client profile of the vlm job (LLM_PROFILE)")
    parser.add_argument("--views", nargs="*", help="only the viewpoints with these names")
    parser.add_argument("--frames-only", action="store_true", help="place the robot, look and save the frames only")
    parser.add_argument("--out-dir", default="/tmp/vlm_sim", help="where the camera frames and ED's pictures go")
    parser.add_argument("--output", help="write every answer and its truth to this JSON file")
    return parser.parse_args()


class PlacementError(RuntimeError):
    """The robot is not standing upright where it was placed (a viewpoint inside furniture pushes it over)"""


def place_robot(model, x, y, yaw, tries=4, tolerance=0.25):
    """
    Put the robot's simulator model at (x, y, yaw) in the world, upright, at the height it stands at, without speed,
    and wait until it stands still. The simulated base slides on for a few seconds after it is placed (0.05 to 0.4 m
    seen, more after a long jump), so it is placed again while it ends further than `tolerance` away; the head looks
    at a world point, so a viewpoint a few centimetres off sees the same. A viewpoint inside or against furniture
    makes the physics push the robot, which can tip it over: then nothing of the run is valid.

    :return: the (x, y) where the robot stands
    :raises PlacementError: when the robot tilts more than 5 degrees, or does not stay within tolerance
    """
    import rospy
    from gazebo_msgs.msg import ModelState
    from gazebo_msgs.srv import GetModelState, SetModelState

    get_state = rospy.ServiceProxy("/gazebo/get_model_state", GetModelState)
    set_state = rospy.ServiceProxy("/gazebo/set_model_state", SetModelState)
    for _ in range(tries):
        state = ModelState(model_name=model, reference_frame="world")
        state.pose.position.x, state.pose.position.y = x, y
        state.pose.position.z = max(0.0, get_state(model, "").pose.position.z)
        state.pose.orientation.z, state.pose.orientation.w = math.sin(yaw / 2.0), math.cos(yaw / 2.0)
        set_state(state)
        pose = _wait_until_still(get_state, model)
        q = pose.orientation
        tilt = math.degrees(2 * math.asin(min(1.0, math.hypot(q.x, q.y))))  # the angle away from upright
        if tilt > 5.0:
            raise PlacementError("The robot tilted {:.0f} degrees at ({}, {}): is the viewpoint inside or against "
                                 "furniture? Restart the simulation.".format(tilt, x, y))
        if math.hypot(pose.position.x - x, pose.position.y - y) <= tolerance:
            return pose.position.x, pose.position.y
    raise PlacementError("The robot does not stay at ({}, {}): it ends at ({:.2f}, {:.2f})".format(
        x, y, pose.position.x, pose.position.y))  # fmt: skip


def wait_for_localization(robot, x, y, timeout=15.0, within=0.1):
    """
    Wait until the robot's own map pose (with SIM_TRUE_POSE published from the simulator's) is where it was placed:
    before that, everything the robot computes in the map (where to look, where a person is) uses the old place.

    :raises PlacementError: when it does not catch up within timeout seconds
    """
    end = time.time() + timeout
    while time.time() < end:
        p = robot.base.get_location().frame.p
        if math.hypot(p.x() - x, p.y() - y) < within:
            return
        time.sleep(0.5)
    raise PlacementError("The robot's map pose does not follow it to ({:.2f}, {:.2f}): is SIM_TRUE_POSE set?".format(
        x, y))  # fmt: skip


def _wait_until_still(get_state, model, timeout=15.0, still=0.005):
    """The model's pose once it moved less than `still` metres in half a second (or after timeout seconds)"""
    previous = get_state(model, "").pose
    end = time.time() + timeout
    while time.time() < end:
        time.sleep(0.5)
        pose = get_state(model, "").pose
        if math.hypot(pose.position.x - previous.position.x, pose.position.y - previous.position.y) < still:
            return pose
        previous = pose
    return previous


def look_at(robot, point):
    import PyKDL as kdl
    import rospy
    from pykdl_ros import VectorStamped

    robot.head.look_at_point(VectorStamped(kdl.Vector(*point), rospy.Time(0), "map"), timeout=5.0)
    robot.head.wait_for_motion_done(timeout=5.0)
    time.sleep(SETTLE)


def save_frame(robot, path):
    import cv2
    from cv_bridge import CvBridge

    rgb, _, _ = robot.perception.get_rgb_depth_caminfo()
    if rgb is not None:
        cv2.imwrite(path, CvBridge().imgmsg_to_cv2(rgb, "bgr8"))
    return rgb is not None


def model_types(objects_file, renames):
    """Simulator model name -> type of the object list, from the world's objects file (e.g. coke_can -> coke)"""
    with open(os.path.expanduser(objects_file)) as f:
        models = yaml.safe_load(f) or []
    return {m["id"]: renames.get(m["type"], m["type"]) for m in models if "id" in m and "type" in m}


def describe_objects(robot, view, types, knowledge, colours, out_dir, results):
    """ED segments the furniture; every entity it made is described and judged against the nearest model's type"""
    import cv2
    import numpy as np
    from robot_smach_states.util.designators import EdEntityDesignator, VariableDesignator
    from robot_smach_states.util.entity_descriptions import OBJECT_ATTRIBUTE_MEANINGS, object_attributes_to_describe
    from robot_smach_states.world_model.world_model import SegmentObjects
    from robot_skills.classification_result import ClassificationResult

    from gazebo_truth import model_positions

    segment = view["segment"]
    found_ids = []
    for area in segment.get("areas", ["on_top_of"]):
        found = VariableDesignator(resolve_type=[ClassificationResult])
        SegmentObjects(robot, found.writeable, EdEntityDesignator(robot, uuid=segment["entity"]), area).execute()
        found_ids += [r.uuid for r in found.resolve() or [] if r.uuid not in found_ids]
    truth = {name: p for name, p in model_positions("").items() if name in types}
    vocabulary = object_attributes_to_describe(knowledge, color=True)
    for uuid in found_ids:
        entity = robot.ed.get_entity(uuid=uuid)
        if entity is None:
            continue
        p = entity.pose.frame.p
        ranked = sorted(truth.items(), key=lambda kv: math.dist(kv[1], (p.x(), p.y(), p.z())))
        name, position = ranked[0]
        distance = math.dist(position, (p.x(), p.y(), p.z()))
        second = math.dist(ranked[1][1], (p.x(), p.y(), p.z())) if len(ranked) > 1 else float("inf")
        # The entity is that model when it is near it and clearly nearer to it than to any other (ED's entity centre
        # is the centre of what it segmented, which for a large or partly hidden object lies off the model's origin)
        true_type = types[name] if distance < 0.2 and second > 1.5 * distance else None
        picture = bytes(robot.ed.get_entity_info(entity.uuid).measurement_image_unmasked)
        if picture:
            cv2.imwrite(os.path.join(out_dir, "{}_{}.jpg".format(view["name"].replace(" ", "_"), entity.uuid[:8])),
                        cv2.imdecode(np.frombuffer(picture, np.uint8), cv2.IMREAD_COLOR))  # fmt: skip
        description = robot.vlm.describe(entity, vocabulary, OBJECT_ATTRIBUTE_MEANINGS)
        if true_type is None:
            record = judge("describe object", view, entity.uuid, description, {}, detector=entity.etype,
                           truth="no model clearly nearest: {} at {:.2f} m, the next at {:.2f} m".format(
                               name, distance, second))  # fmt: skip
            record["correct"] = {"model": "unmatched"}
            results.append(record)
            continue
        expected = expected_object_attributes(true_type, knowledge, colours)
        results.append(judge("describe object", view, entity.uuid, description, expected,
                             truth="{} ({:.2f} m)".format(name, distance), detector=entity.etype))  # fmt: skip


def expected_object_attributes(true_type, knowledge, colours):
    """
    What describe should answer for a model of this type: its type and category from the object list, and the colour
    the simulator's model shows (the scenario's model_colours; the object list's colour is the real object's, which
    a simulator model need not have). No colour listed: the colour is not judged.
    """
    expected = {"type": ["other"], "category": ["other"]}  # not in the object list: the model's own words
    for obj in knowledge.objects:
        if obj["name"] == true_type:
            expected = {"type": [true_type], "category": [obj["category"]]}
    if true_type in colours:
        expected["color"] = colours[true_type] if isinstance(colours[true_type], list) else [colours[true_type]]
    return expected


def describe_people(robot, view, out_dir, results):
    """The people pipeline on the current frame (ED keeps each person's picture), then describe every person"""
    import cv2
    import numpy as np
    from robot_smach_states.util.entity_descriptions import PERSON_ATTRIBUTE_MEANINGS, person_attributes_to_describe

    rgb, depth, info = robot.perception.get_rgb_depth_caminfo()
    ok, ids = robot.ed.detect_people(rgb, depth, info)
    for spec in view.get("people", []):
        people = [robot.ed.get_entity(uuid=i) for i in ids]
        near = [e for e in people if e is not None and math.hypot(e.pose.frame.p.x() - spec["near"][0],
                                                                    e.pose.frame.p.y() - spec["near"][1]) < 0.7]
        if not near:
            results.append({"kind": "describe person", "view": view["name"], "subject": "near {}".format(spec["near"]),
                            "near": spec["near"], "correct": {"seen": "missed"}, "said": "not detected",
                            "truth": spec["expected"]})  # fmt: skip
            continue
        person = near[0]
        picture = bytes(robot.ed.get_entity_info(person.uuid).measurement_image_unmasked)
        if picture:
            cv2.imwrite(os.path.join(out_dir, "{}_person.jpg".format(view["name"].replace(" ", "_"))),
                        cv2.imdecode(np.frombuffer(picture, np.uint8), cv2.IMREAD_COLOR))
        description = robot.vlm.describe(person, person_attributes_to_describe(), PERSON_ATTRIBUTE_MEANINGS)
        expected = {name: values if isinstance(values, list) else [values] for name, values in spec["expected"].items()}
        results.append(judge("describe person", view, person.uuid, description, expected, near=spec["near"],
                             truth="picture {} bytes".format(len(picture))))  # fmt: skip


def find_person(robot, view, settings, results):
    """FindPeople with the robot's attribute sources: does it find the person who fits, with every attribute checked"""
    for spec in view["find"]:
        find_one_person(robot, view, spec, settings, results)


def find_one_person(robot, view, spec, settings, results):
    """
    One find, judged: a find that should succeed is right when it gives the expected person with every attribute
    checked (else unchecked); one that should fail is right when it fails and the person was detected and described in
    this view (describe_people before), else failed: nobody was there to reject.

    :param settings: FindPeople's search settings (the scenario's find_settings: look_range, look_steps, search_timeout)
    """
    from ed.entity import Entity
    from robot_smach_states.human_interaction.find_people_in_room import FindPeople
    from robot_smach_states.util.attribute_sources import VlmSource, person_attribute_sources
    from robot_smach_states.util.designators import VariableDesignator

    found = VariableDesignator(resolve_type=[Entity])
    unchecked = VariableDesignator({}, resolve_type=dict)
    configured = robot.perception.person_attribute_sources
    # the robot's sources, or the find's own, e.g. {}: the people pipeline only, to check the model's `person` entry
    robot.perception.person_attribute_sources = spec.get("sources", configured)
    try:
        sources = person_attribute_sources(robot)
    finally:
        robot.perception.person_attribute_sources = configured
    uses_vlm = any(isinstance(sources[name], VlmSource) for name in spec["attributes"])
    outcome = FindPeople(robot, found_people_designator=found.writeable, nearest=True, attributes=spec["attributes"],
                         attribute_sources=sources, unchecked_attributes_designator=unchecked.writeable,
                         **settings).execute()  # fmt: skip
    people = found.resolve() or []
    first = people[0] if people else None
    not_checked = (unchecked.resolve() or {}).get(first.uuid, []) if first else []
    should_find = spec.get("should_find", True)
    if should_find:
        right = first is not None and math.hypot(first.pose.frame.p.x() - spec["expected_near"][0],
                                                 first.pose.frame.p.y() - spec["expected_near"][1]) < 0.7
        judged = "wrong" if outcome != "found" or not right else "unchecked" if not_checked else "correct"
    else:
        seen = [r for r in results if r["kind"] == "describe person" and r["view"] == view["name"]
                and r.get("near") == spec["expected_near"]]  # fmt: skip
        described = seen and "missed" not in seen[0]["correct"].values() and not (
            uses_vlm and "failed" in seen[0]["correct"].values())
        judged = "wrong" if outcome == "found" else "correct" if described else "failed"
    subject = json.dumps(spec["attributes"])
    if "sources" in spec:
        subject += " sources " + json.dumps(spec["sources"])
    results.append({"kind": "find person", "view": view["name"], "subject": subject,
                    "said": "{} {}; unchecked {}".format(outcome, first.uuid if first else "-", not_checked),
                    "truth": "{} near {}".format("found" if should_find else "failed", spec["expected_near"]),
                    "correct": {"outcome": judged}})  # fmt: skip


def check_questions(robot, view, results):
    from robot_skills import vlm

    for spec in view.get("checks", []):
        entity = robot.ed.get_entity(uuid=spec["entity"]) if spec.get("entity") else None
        result = robot.vlm.check(spec["question"], entity)
        expected = spec["expected"]
        if expected is None:
            correct = "not judged"
        elif result.failure:
            correct = "failed"
        elif result.answer == vlm.UNKNOWN:
            correct = "declined"
        else:
            correct = "correct" if (result.answer == vlm.YES) == expected else "wrong"
        results.append({"kind": "check", "view": view["name"], "subject": spec["question"],
                        "said": "{} ({}){}".format(result.answer, result.seen,
                                                   "; failed: {}".format(result.failure) if result.failure else ""),
                        "truth": expected, "correct": {"answer": correct}})  # fmt: skip


def check_facts(robot, view, results):
    from action_server.facts import FALSE, STATE_NAMES, TRUE, UNKNOWN, Fact, check_fact

    for spec in view.get("facts", []):
        fact = Fact(*spec["fact"])
        state = check_fact(fact, robot)
        expected = spec.get("expected")
        if expected is None:
            correct = "not judged"
        elif state == UNKNOWN:  # the robot could not tell (or its check failed: the fact check does not say which)
            correct = "declined"
        else:
            correct = "correct" if state == (TRUE if expected else FALSE) else "wrong"
        results.append({"kind": "fact", "view": view["name"], "subject": str(fact), "said": STATE_NAMES[state],
                        "truth": expected, "correct": {"state": correct}})  # fmt: skip


def judge(kind, view, subject, description, expected, **extra):
    """Each expected attribute: correct (an accepted value, or other for other), wrong, declined (unknown) or failed"""
    from robot_skills import vlm

    correct = {}
    for name, accepted in expected.items():
        value = description.value(name) if name in description.answers else None
        if description.failure:
            correct[name] = "failed"
        elif value == vlm.UNKNOWN:
            correct[name] = "declined"
        else:
            correct[name] = "correct" if value in accepted else "wrong"
    said = {name: (a.value if a.value != vlm.OTHER else "other: {}".format(a.words)) for name, a in
            description.answers.items()}  # fmt: skip
    if description.failure:
        said["failure"] = description.failure
    record = {"kind": kind, "view": view["name"], "subject": subject, "said": said, "truth": expected,
              "correct": correct}  # fmt: skip
    record.update(extra)
    return record


def print_results(results):
    """
    Every answer with its truth and judgement, then the totals per kind.

    :return: the number of judged answers that are not correct (NOT_RIGHT)
    """
    totals = {}
    for r in results:
        print("{:16s} {:14s} {:28s}".format(r["kind"], r["view"][:14], str(r["subject"])[:28]))
        print("    said : {}".format(r["said"]))
        print("    truth: {}".format(r["truth"]))
        if r.get("detector") is not None:
            print("    ED type: {!r}".format(r["detector"]))
        print("    judged: {}".format(r["correct"]))
        for outcome in r["correct"].values():
            totals.setdefault(r["kind"], {}).setdefault(outcome, 0)
            totals[r["kind"]][outcome] += 1
    print("\nTotals per kind: {}".format(json.dumps(totals)))
    not_right = sum(n for kind in totals.values() for outcome, n in kind.items() if outcome in NOT_RIGHT)
    print("{} judged answers not correct".format(not_right) if not_right else "Every judged answer is correct")
    return not_right


def main():
    args = parse_args()
    if args.profile:
        os.environ["LLM_PROFILE"] = args.profile
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import rospy
    from robocup_knowledge import knowledge_loader
    from robot_skills import get_robot

    with open(args.scenario) as f:
        scenario = yaml.safe_load(f)
    if os.environ.get("ROBOT_ENV", scenario["environment"]) != scenario["environment"]:
        print("The scenario is for {}, the simulation runs ROBOT_ENV={}".format(scenario["environment"],
                                                                            os.environ["ROBOT_ENV"]))  # fmt: skip
        return 2
    os.environ["ROBOT_ENV"] = scenario["environment"]  # the object list the robot's code and the judging use
    os.makedirs(args.out_dir, exist_ok=True)
    rospy.init_node("vlm_sim_test", anonymous=True)
    robot = get_robot(scenario["robot"])
    knowledge = knowledge_loader.load_knowledge("common")
    types = model_types(scenario["objects_file"], scenario.get("type_renames", {}))
    results = []
    for view in scenario["views"]:
        if args.views and view["name"] not in args.views:
            continue
        x, y, yaw = view["robot_pose"]
        stands = place_robot(scenario["robot_model"], x, y, yaw)
        wait_for_localization(robot, *stands)
        print("{}: the robot stands at ({:.2f}, {:.2f})".format(view["name"], *stands))
        look_at(robot, view["look_at"])
        frame = os.path.join(args.out_dir, "{}.jpg".format(view["name"].replace(" ", "_")))
        print("{}: frame {}".format(view["name"], frame if save_frame(robot, frame) else "missing"))
        if args.frames_only:
            continue
        if "segment" in view:
            describe_objects(robot, view, types, knowledge, scenario.get("model_colours", {}), args.out_dir, results)
            look_at(robot, view["look_at"])
        check_questions(robot, view, results)
        check_facts(robot, view, results)
        if view.get("people"):
            look_at(robot, view["look_at"])
            describe_people(robot, view, args.out_dir, results)
        if view.get("find"):
            find_person(robot, view, scenario["find_settings"], results)
    not_right = print_results(results) if results else 0
    if args.output:
        with open(args.output, "w") as f:
            json.dump({"scenario": args.scenario, "profile": os.environ.get("LLM_PROFILE"), "results": results}, f,
                      indent=1, default=str)
        print("Written to {}".format(args.output))
    return 1 if not_right else 0


if __name__ == "__main__":
    sys.exit(main())
