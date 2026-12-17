"""
How far the map pose and the odometry were from the true pose, in a CSV of pose_recorder.py.

    python3 pose_stats.py poses.csv

Prints, for the map pose: mean, 95th percentile and maximum of the position and heading error, and how often it was
above 0.2 m / 0.15 rad; for the odometry (placed at the true start pose): the error at the end and the largest, and the
total turning counted against the true turning (a slipping base counts more than it turned); and how often the map
frame was missing.
"""
import csv
import math
import sys


def wrap(angle):
    """An angle in [-pi, pi]"""
    return math.atan2(math.sin(angle), math.cos(angle))


def percentile(values, fraction):
    ordered = sorted(values)
    return ordered[int(fraction * (len(ordered) - 1))] if ordered else float("nan")


def main(path):
    rows = [{k: float(v) for k, v in r.items()} for r in csv.DictReader(open(path))]
    rows = [r for r in rows if not math.isnan(r["tx"]) and not math.isnan(r["ox"])]
    if not rows:
        print("no samples with truth and odometry")
        return
    with_map = [r for r in rows if not math.isnan(r["mx"])]
    position = [math.hypot(r["mx"] - r["tx"], r["my"] - r["ty"]) for r in with_map]
    heading = [abs(wrap(r["myaw"] - r["tyaw"])) for r in with_map]
    print("map pose, {} samples ({} without a map frame):".format(len(rows), len(rows) - len(with_map)))
    print("  position mean {:.3f} p95 {:.3f} max {:.3f} m, above 0.2 m {:.0%}".format(
        sum(position) / len(position), percentile(position, .95), max(position),
        sum(p > 0.2 for p in position) / len(position)))
    print("  heading  mean {:.3f} p95 {:.3f} max {:.3f} rad, above 0.15 rad {:.0%}".format(
        sum(heading) / len(heading), percentile(heading, .95), max(heading),
        sum(h > 0.15 for h in heading) / len(heading)))

    first = rows[0]
    turn = first["tyaw"] - first["oyaw"]
    errors = []
    for r in rows:  # the odometry placed at the true start pose
        dx, dy = r["ox"] - first["ox"], r["oy"] - first["oy"]
        x = first["tx"] + math.cos(turn) * dx - math.sin(turn) * dy
        y = first["ty"] + math.sin(turn) * dx + math.cos(turn) * dy
        errors.append((math.hypot(x - r["tx"], y - r["ty"]), abs(wrap(r["oyaw"] + turn - r["tyaw"]))))
    true_turning = sum(abs(wrap(b["tyaw"] - a["tyaw"])) for a, b in zip(rows, rows[1:]))
    odom_turning = sum(abs(wrap(b["oyaw"] - a["oyaw"])) for a, b in zip(rows, rows[1:]))
    print("odometry: at the end {:.2f} m / {:.2f} rad off, at most {:.2f} m / {:.2f} rad; turning counted {:.1f} rad, "
          "true {:.1f} rad".format(errors[-1][0], errors[-1][1], max(e[0] for e in errors), max(e[1] for e in errors),
                                    odom_turning, true_turning))


if __name__ == "__main__":
    main(sys.argv[1])
