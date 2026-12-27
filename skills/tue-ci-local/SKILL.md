---
name: tue-ci-local
description: Running a tue-robotics package's GitHub CI (tue-env, CPU and CUDA images) locally in Docker, with the full log and test results. Use when asked whether a package's CI passes, before pushing a change that may break CI, or when GitHub's CI log is not enough to see why it failed.
---

# Running tue-env's CI locally

GitHub runs `tue-robotics/tue-env/ci/main` per image of the repository's `.github/workflows/main.yml`; it prints only
part of the output. `scripts/run_ci_local.sh` runs the same scripts (`~/.tue/ci/build-package.sh`,
`test-package.sh`) with the same image, container name (`tue-env`), environment (`CI=true`) and cache mounts, so a
local result is GitHub's result, with everything kept.

What differs from GitHub, on purpose:

- **The code comes from local repositories** (`--repo`, repeatable), as their working trees are: uncommitted and new
  files are included through a temporary snapshot clone; the repositories are not touched. `--committed-only` tests the
  last commits. Dependencies not listed with `--repo` come from GitHub, as in CI.
- **Targets not on master yet** (a new `ros-<package>`) come from a local targets checkout (`--targets`).
- **No GPU**, like GitHub's runners; `--gpus` gives the container this machine's GPUs (then it no longer matches CI).

## Steps

1. **Which images**: the `matrix` of the package's `.github/workflows/main.yml` (e.g. `noetic` and
   `noetic-cu12.8.2-devel`); each is `ghcr.io/tue-robotics/tue-env-ros-<name>`, tag `latest-amd64`.
2. **Disk**: check `df -h /` and `docker system df` against the sizes below (the image, plus what the run adds in
   the container); ask the user before removing images or build cache that are not this task's. Measured 2026-12-02
   (16-core machine, the run's `Disk:` line in the log):

   | Image | Download | On disk | A run adds | Time (llama_server_ros) |
   |---|---|---|---|---|
   | `tue-env-ros-noetic` | 0.3 GB | 1.0 GB | 0.6 GB | 2 min (ccache warm) |
   | `tue-env-ros-noetic-cu12.8.2-devel` | 5.3 GB | 9.8 GB | 1.2 GB | 12 min (CUDA for 8.6 and 8.9) |

   A new image tag leaves the previous one untagged (`<none>`, same size): remove it only when the user agrees.
3. **Run once per image**, in the background (a CUDA build takes long):

   ```bash
   S=~/.claude/skills/tue-ci-local/scripts
   $S/run_ci_local.sh --package <package> --branch <branch> --repo <path of the package's repository> \
       [--repo <path of an unpushed dependency> ...] [--targets ~/ros/noetic/.env/targets] \
       [--image ghcr.io/tue-robotics/tue-env-ros-noetic-cu12.8.2-devel] --out <scratch dir>/ci_<package>_<image>
   ```

4. **Read the result**: the `RESULT` line at the end of `<out>/ci.log` says build and tests PASSED or FAILED;
   `catkin_test_results --verbose` is in the log, the JUnit files in `<out>/test_results`, and the package's full build
   logs (CMake messages, compiler output; CI shows neither) in `<out>/build_logs`. A failure: search them for `error`,
   `FAILED`, `CMake Error`. Check which code path a build took in `build_logs`, not from its duration.
5. **Clean up**: the script removes the container `tue-env` on every exit (also on failure or Ctrl-C). Check with
   `docker ps -a --filter name=tue-env`; a run with `--keep` leaves it for inspection (`docker exec -it tue-env bash`)
   until `docker rm -f tue-env`. Pulled CI images stay for the next run; remove them only when asked
   (`docker rmi ghcr.io/tue-robotics/tue-env-ros-<name>:latest-amd64`).

Done when every image of the matrix has a PASSED/FAILED result from its log, each failure is explained, and no
`tue-env` container is left.

## Other workflows

Run every file in `.github/workflows`, not only `main.yml`:

- **`lint.yml` (black)**: GitHub's `psf/black@stable` is the latest black release; the Python 3.8 black of this
  machine stops at 24.8 and may format differently. Run the latest release in its image, with the workflow's options,
  read-only, removed afterwards:
  `docker run --rm -v "$PWD":/src:ro -w /src pyfound/black:latest_release black --check --diff -l 120 --exclude docs .`
- **Multi-package repositories** (`action_server`, with a `matrix` job of modified packages): GitHub runs CI for each
  package the pushed commits changed; run each of those packages.
- A repository without `.github/workflows` (e.g. `tue_robocup`) has no CI: say so, nothing runs on a push.
- **A workflow with `ssh-key: ${{ secrets... }}`** (`hero_bringup`, `hero_bridge`, `ed_tmc_collision`: Toyota's private
  HSR packages) cannot be run locally: GitHub gives it a read-only deploy key, and forwarding the user's own key into
  a container that installs third-party packages would let any of them act as the user (decided 2026-12-02: skip,
  rely on GitHub's run). Say so in the report.

## Notes

- **A failure before the build** (`INSTALL FAILED`, `no installation candidate`, `dial tcp: lookup ... i/o timeout`) is
  usually the network: check `getent hosts ghcr.io archive.ubuntu.com` and run again before suspecting the package.
- **Images that print a header on start-up** (NVIDIA's CUDA images) must be asked through `docker exec` on a detached
  container, never `docker run ... echo`, or the header ends up in what was read (the script does it as tue-env does).
- One run at a time: CI's container name `tue-env` is fixed.
- The ccache (`~/.ccache`) and pip cache are this machine's, as GitHub restores its caches; a second run is faster.
- A package's CMake can tell CI by `$ENV{CI}` = `true` (e.g. `llama_server_ros` downloads no model then).
