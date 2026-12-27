#!/usr/bin/env bash
#
# Run tue-env's CI (the same scripts and image as GitHub) on this machine, on the committed state of local repositories,
# and keep its full output and test results. The container is always removed at the end.
#
#   run_ci_local.sh --package llama_server_ros --branch feature/llm \
#       --repo ~/ros/noetic/repos/github.com/tue-robotics/llama_server_ros \
#       --targets ~/ros/noetic/.env/targets --image ghcr.io/tue-robotics/tue-env-ros-noetic-cu12.8.2-devel
#
# --repo <path>      a local repository used instead of GitHub's (repeatable: the package and any unpushed dependency),
#                    as its working tree is, uncommitted and new files included (a snapshot in a temporary clone; the
#                    repository itself is not touched)
# --committed-only   test the repositories' last commits instead of their working trees
# --targets <path>   a local tue-env targets checkout used as the container's targets repository (for targets not on
#                    master yet: pass --branch with the targets' branch name, e.g. feature/llm)
# --image <name>     the CI image without tag (default ghcr.io/tue-robotics/tue-env-ros-noetic; CUDA:
#                    ghcr.io/tue-robotics/tue-env-ros-noetic-cu12.8.2-devel)
# --gpus             give the container this machine's GPUs (GitHub's runners have none: leave it off to match CI)
# --keep             keep the container afterwards for inspection (remove it with: docker rm -f tue-env)
# --out <dir>        where the log and the test results go (default /tmp/ci_local/<package>-<image tag>)

set -o pipefail

PACKAGE="" BRANCH="" IMAGE="ghcr.io/tue-robotics/tue-env-ros-noetic" TARGETS="" GPUS=false KEEP=false OUT=""
COMMITTED_ONLY=false
REPOS=()   # paths
NAMES=()   # their repository names on GitHub
while [[ $# -gt 0 ]]
do
    case $1 in
        --package) PACKAGE=$2; shift 2 ;;
        --branch) BRANCH=$2; shift 2 ;;
        --repo) REPOS+=("$(realpath "$2")"); NAMES+=("$(basename "$(realpath "$2")")"); shift 2 ;;
        --targets) REPOS+=("$(realpath "$2")"); NAMES+=("tue-env-targets"); shift 2 ;;
        --image) IMAGE=$2; shift 2 ;;
        --gpus) GPUS=true; shift ;;
        --committed-only) COMMITTED_ONLY=true; shift ;;
        --keep) KEEP=true; shift ;;
        --out) OUT=$2; shift 2 ;;
        -h|--help) sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "Unknown argument $1" >&2; exit 2 ;;
    esac
done
[[ -n "$PACKAGE" ]] || { echo "--package is required" >&2; exit 2; }

CI_SCRIPTS="${HOME}/.tue/ci"
TAG="latest-amd64"
OUT=${OUT:-/tmp/ci_local/${PACKAGE}-$(basename "$IMAGE")}
mkdir -p "$OUT"
LOG="$OUT/ci.log"
: > "$LOG"

say() { echo -e "\e[35;1m$*\e[0m" | tee -a "$LOG"; }
run() { "$@" 2>&1 | tee -a "$LOG"; return "${PIPESTATUS[0]}"; }

SNAPSHOTS=$(mktemp -d /tmp/ci_local_snapshots.XXXXXX)
cleanup() {
    rm -rf "$SNAPSHOTS"
    # How much disk the run needed: the image, and what the install and the build added in the container
    docker ps -s --filter name=tue-env --format 'Disk: container {{.Size}} (the second number is the image)' 2>/dev/null \
        | while read -r line; do say "$line"; done
    if $KEEP
    then
        say "Kept the container: docker exec -it tue-env bash; remove it with: docker rm -f tue-env"
    else
        docker rm -f tue-env > /dev/null 2>&1 && say "Removed the container tue-env"
    fi
}
trap cleanup EXIT

# A snapshot of each repository's working tree: a clone of its branch with the uncommitted and untracked (not ignored)
# files committed on top, so CI sees the work as it is now without touching the repository
MOUNTS=()
for i in "${!REPOS[@]}"
do
    repo=${REPOS[$i]}
    name=${NAMES[$i]}
    snapshot="$SNAPSHOTS/$name"
    git clone --quiet --no-hardlinks "$repo" "$snapshot" || exit 1
    # every local branch, so the container can switch between them as tue-get does (master, the feature branch)
    git -C "$snapshot" fetch --quiet --update-head-ok origin '+refs/heads/*:refs/heads/*' || exit 1
    if $COMMITTED_ONLY
    then
        MOUNTS+=("$snapshot")
        continue
    fi
    git -C "$repo" diff HEAD --binary --ignore-submodules=all | git -C "$snapshot" apply --allow-empty --whitespace=nowarn || exit 1
    git -C "$repo" ls-files --others --exclude-standard -z | while IFS= read -r -d '' file
    do
        mkdir -p "$snapshot/$(dirname "$file")" && cp -p "$repo/$file" "$snapshot/$file"
    done
    if [[ -n "$(git -C "$snapshot" status --porcelain)" ]]
    then
        git -C "$snapshot" add -A
        git -C "$snapshot" -c user.name="CI local" -c user.email="ci@localhost" commit --quiet -m "Working tree for local CI"
        say "$name: testing the working tree ($(git -C "$repo" status --porcelain --ignore-submodules=all | wc -l) changed files on top of $(git -C "$repo" log -1 --format=%h))"
    fi
    MOUNTS+=("$snapshot")
done

say "Image ${IMAGE}:${TAG}"
run docker pull "${IMAGE}:${TAG}" > /dev/null || exit 1

# The container as tue-env's install-package.sh starts it (same name, environment and cache mounts), plus the local
# repositories read-only under /mnt/repos
docker rm -f tue-env > /dev/null 2>&1
# As install-package.sh: ask a detached container, since an image can print a header on start-up (NVIDIA's CUDA images)
docker run --detach --tty --name tue-env "${IMAGE}:${TAG}" > /dev/null || exit 1
DOCKER_HOME=$(docker exec tue-env bash -c 'echo "${HOME}"' | tr -d '\r')
docker rm -f tue-env > /dev/null 2>&1
mkdir -p "$HOME"/.ccache "$HOME"/.cache/pip
ARGS=(--detach --interactive --tty -e CI=true -e PACKAGE="$PACKAGE" -e BRANCH="$BRANCH" -e PULL_REQUEST=false
      --name tue-env
      --mount "type=bind,source=${HOME}/.ccache,target=${DOCKER_HOME}/.ccache"
      --mount "type=bind,source=${HOME}/.cache/pip,target=${DOCKER_HOME}/.cache/pip")
for mount in "${MOUNTS[@]}"
do
    ARGS+=(--mount "type=bind,source=${mount},target=/mnt/repos/$(basename "$mount"),readonly")
done
$GPUS && ARGS+=(--gpus all)
run docker run "${ARGS[@]}" "${IMAGE}:${TAG}" > /dev/null || exit 1
docker exec -t tue-env bash -c 'sudo chown "${USER}":"${USER}" -R ~/.ccache ~/.cache/pip' > /dev/null

# git in the container clones the local repositories instead of GitHub's (every URL form tue-env uses)
for name in "${NAMES[@]}"
do
    for url in "https://github.com/tue-robotics/${name}.git" "https://github.com/tue-robotics/${name}" \
               "git@github.com:tue-robotics/${name}.git"
    do
        docker exec tue-env git config --global --add "url.file:///mnt/repos/${name}.insteadOf" "$url"
    done
    docker exec tue-env git config --global --add safe.directory "/mnt/repos/${name}"
done


# Install as install-package.sh does: the package and its test dependencies, on the branch when it exists
say "tue-get install ros-${PACKAGE} --test-depend${BRANCH:+ --try-branch=${BRANCH}}"
docker exec -t tue-env bash -c 'echo "debconf debconf/frontend select Noninteractive" | sudo debconf-set-selections' > /dev/null
run docker exec -t tue-env bash -c "source ~/.bashrc; tue-get install ros-${PACKAGE} --test-depend ${BRANCH:+--try-branch=${BRANCH}}"
status=$?
[[ $status -eq 0 ]] || { say "INSTALL FAILED ($status)"; exit $status; }

export CI=true
say "Build (tue-env ci/build-package.sh)"
run "${CI_SCRIPTS}/build-package.sh" --package="$PACKAGE"
build=$?
test=1
if [[ $build -eq 0 ]]
then
    say "Test (tue-env ci/test-package.sh)"
    run "${CI_SCRIPTS}/test-package.sh" --package="$PACKAGE"
    test=$?
fi

# The full test reports, which GitHub's log does not show in full
docker exec tue-env bash -c 'source ~/.bashrc; ls -d "${TUE_ENV_WS_DIR}"/build/'"${PACKAGE}"'/test_results 2>/dev/null' \
    | tr -d '\r' | while read -r results
do
    rm -rf "$OUT/test_results" && docker cp "tue-env:${results}" "$OUT/test_results" > /dev/null
done
run docker exec tue-env bash -c 'source ~/.bashrc; catkin_test_results --verbose "${TUE_ENV_WS_DIR}"/build/'"${PACKAGE}" > /dev/null
# The package's full build logs (CMake messages, compiler output), which neither CI shows
LOGS_IN=$(docker exec tue-env bash -c 'source ~/.bashrc; echo "${TUE_ENV_WS_DIR}"/logs/'"${PACKAGE}" | tr -d '\r')
rm -rf "$OUT/build_logs" && docker cp "tue-env:${LOGS_IN}" "$OUT/build_logs" > /dev/null 2>&1

say "RESULT ${PACKAGE} on $(basename "$IMAGE"): build $([[ $build -eq 0 ]] && echo PASSED || echo FAILED), tests $([[ $test -eq 0 ]] && echo PASSED || echo FAILED)"
say "Log: ${LOG}; test results: ${OUT}/test_results; build logs: ${OUT}/build_logs"
[[ $build -eq 0 && $test -eq 0 ]]
