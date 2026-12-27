---
name: tue-new-package
description: Creating a new ROS1 package or repository in the tue-robotics workspace (tue-env). Use when a new package, library or vendor package is needed, or when a package's layout, CMakeLists, CI or tue-env target is set up or checked.
---

# A new package in the tue-robotics workspace

A new package follows the structure of its siblings: copy the closest one and change the names; the team reads many
repositories and one structure everywhere makes a new one familiar at once.

## Steps

1. **Pick the sibling to copy.** Python library: `ed_python`, `conversation_engine`, `llm_client`. C++ package:
   `yolo_onnx_ros`, `sam_onnx_ros`, `bmm_ros`. Vendor package (builds or wraps an upstream project): `onnxruntime_ros`,
   `tensorrt_ros`, `llama_server_ros`. Done when one sibling is named.
2. **The repository.** The user creates it on GitHub under tue-robotics (only the user's name on it, never Claude as
   creator). Clone with SSH into `~/ros/noetic/repos/github.com/tue-robotics/<repo>` and symlink it into the
   workspace: `ln -s <repo path> ~/ros/noetic/system/src/<package>`.
3. **The skeleton on master**, one commit without a task prefix ("Package layout: <name>, <one line>"):
   `package.xml` (format 3; author and maintainer the user, Iason Theodorou, iasonth95@gmail.com), `CMakeLists.txt`,
   `README.md`, `LICENSE`, `.gitignore`, `.github/workflows/main.yml` (tue-env CI), and for Python `setup.py`,
   `src/<package>/__init__.py`, `test/test_import.py`, `rosdoc.yaml`, the docs submodule and `lint.yml`.
   Licence: BSD 2-Clause "Eindhoven University of Technology - CST Robotics Group" for our own code; MIT (or the
   upstream licence) for a vendor package, whose version is the upstream release it builds.
4. **The work on a branch** named as the project's other branches (the LLM work: `feature/llm`), with the project's
   commit prefix; add the repository to the project's checkout script (`tue_robocup/challenge_gpsr/scripts/
   checkout_llm_branches.sh` for the LLM work).
5. **The tue-env target** `~/ros/noetic/.env/targets/ros-<package>/install.yaml` (`type: ros`, git url), on a branch
   of the targets repository for the user's pull request. A package another package's `package.xml` depends on is
   then installed with it.
6. **Build and check**: `bash -ic 'tue-make <package> --no-deps'`, the tests, `catkin_lint -W2 <package path>` with the
   flags of the package's lint test, `black -l 120 --check` where the repository has `lint.yml`. Done when the build,
   the tests and catkin_lint pass and the structure matches the sibling's.
7. **Commit and push** only when the user says so; never a secret (see `tue-ros-dev`).

## Reference

**Python library** (`llm_client`): `package.xml` with `buildtool_depend catkin`, `exec_depend` per module used
(`python3-requests`, `python3-yaml`, ROS packages by name), `test_depend catkin_lint_cmake`, `doc_depend` for sphinx;
`CMakeLists.txt` with `catkin_python_setup()`, `catkin_package()`, `catkin_add_nosetests(test)` and
`catkin_add_catkin_lint_test("-W2 --ignore DESCRIPTION_BOILERPLATE")`; `setup.py` with
`generate_distutils_setup(packages=[...], package_dir={"": "src"})`. Plain Python without ROS imports when it is
robot-independent; standard `logging`. Rosdep keys: Python packages are `python3-<name>` (`python3-rospkg`, not
`rospkg`).

**CMakeLists layout** (as `yolo_onnx_ros`, `sam_onnx_ros`, `bmm_ros`):

```cmake
cmake_minimum_required(VERSION 3.24 FATAL_ERROR)

project(<package>)

add_compile_options(-Wall -Werror=all)        # C++ only
add_compile_options(-Wextra -Werror=extra)

# -------------- Support C++17 for using filesystem  ------------------#
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

find_package(catkin REQUIRED COMPONENTS ...)

# -------------- <a configuration block> ------------------#

# ------------------------------------------------------------------------------------------------
#                                        CATKIN EXPORT
# ------------------------------------------------------------------------------------------------
catkin_package(...)

# ------------------------------------------------------------------------------------------------
#                                           BUILD
# ------------------------------------------------------------------------------------------------

# ------------------------------------------------------------------------------------------------
#                                           INSTALL
# ------------------------------------------------------------------------------------------------

# ------------------------------------------------------------------------------------------------
#                                           Testing
# ------------------------------------------------------------------------------------------------
if(CATKIN_ENABLE_TESTING)
  catkin_add_nosetests(test)          # or catkin_add_gtest / catkin_add_gmock
  find_package(catkin_lint_cmake REQUIRED)
  catkin_add_catkin_lint_test("-W2 ...")
endif()
```

**Downloads** (models, weights, data): `file(DOWNLOAD <url> ${CMAKE_CURRENT_BINARY_DIR}/resources/<...>
EXPECTED_HASH SHA256=<hash> SHOW_PROGRESS)` at configure time, which skips a file already there with that hash (so it
is downloaded once); pin the URL to a revision. At run time the bringup finds it at
`$(env TUE_ENV_WS_DIR)/build/<package>/resources/...`; install it with `install(DIRECTORY ...)`. A GitHub download may
send `$ENV{GITHUB_TOKEN}` against rate limits (`yolo_onnx_ros`).

**Vendor build** (`onnxruntime_ros`, `llama_server_ros`): `ExternalProject_Add` (written `externalproject_add`) with
`URL` + `URL_HASH SHA256=...`, the result copied into `${CATKIN_DEVEL_PREFIX}/${CATKIN_PACKAGE_BIN_DESTINATION}` (a
program) or `..._LIB_DESTINATION` (a library), `BUILD_BYPRODUCTS` naming it, `LOG_*` on. CUDA: `check_language(CUDA)`;
build for the GPU of the machine that builds (`native`), and warn when there is no `nvcc` on the `PATH`.

**Settings of one machine** (e.g. which models HERO2 downloads) are environment variables exported by that machine's
target `setup` (`targets/hero2/setup`), read by CMake as `$ENV{...}` between `#catkin_lint: ignore env_var` and
`#catkin_lint: report env_var`; a `-D` option of the same name overrides. The machine's target installs CUDA; never
depend on the old `cuda` target: it purges any CUDA but 8.0.

**catkin_lint**: a file or folder that exists only after the build (a downloaded model, a built program) gets
`#catkin_lint: ignore_once missing_directory` / `external_file` on the line before its `install()`.
