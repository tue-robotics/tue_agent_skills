---
name: migrating-ros1-to-ros2
description: Use when migrating a ROS1/catkin package to ROS2/ament — converting package.xml or CMakeLists.txt, porting roscpp/ros:: code to rclcpp, migrating .msg/.srv packages, porting nodelets or .launch files, or deciding whether a package should be ported, split, or deprecated instead
---

# Migrating ROS1 packages to ROS2

## Overview

Concrete, evidence-based patterns for porting a catkin/roscpp package to ament_cmake/rclcpp, distilled from tue-robotics' own migrations (`ed`, `ed_msgs`→`ed_interfaces`, `code_profiler`, `rgbd`, `rosconsole_bridge`, `tue_config`, `tue_serialization`, `geolib2`, `tue_filesystem`). Every pattern below was observed in a real merged commit, not invented — cite the source repo when unsure.

**Core principle:** migration is mostly mechanical (package.xml, CMakeLists.txt, `ros::`→`rclcpp::`), but a few decisions are NOT mechanical and must be made deliberately per-package: split vs. keep combined, port vs. deprecate, and how to support multiple ROS2 distros at once. Make those decisions first.

## Decision: port, split, or deprecate?

```dot
digraph decide {
    "Package defines .msg/.srv/.action?" [shape=diamond];
    "Package also has non-message code?" [shape=diamond];
    "Small helper with a stdlib/ROS2-native replacement?" [shape=diamond];
    "Rename pkg -> pkg_interfaces\n(rosidl_generate_interfaces)" [shape=box];
    "Split into pkg + pkg_interfaces" [shape=box];
    "Port in place (ament_cmake + rclcpp)" [shape=box];
    "Deprecate: point downstream at replacement,\nwrite a downstream migration doc" [shape=box];

    "Package defines .msg/.srv/.action?" -> "Package also has non-message code?" [label="yes"];
    "Package also has non-message code?" -> "Split into pkg + pkg_interfaces" [label="yes"];
    "Package also has non-message code?" -> "Rename pkg -> pkg_interfaces\n(rosidl_generate_interfaces)" [label="no"];
    "Package defines .msg/.srv/.action?" -> "Small helper with a stdlib/ROS2-native replacement?" [label="no"];
    "Small helper with a stdlib/ROS2-native replacement?" -> "Deprecate: point downstream at replacement,\nwrite a downstream migration doc" [label="yes, e.g. filesystem helpers -> std::filesystem"];
    "Small helper with a stdlib/ROS2-native replacement?" -> "Port in place (ament_cmake + rclcpp)" [label="no"];
}
```

- **Split**: `ed_msgs`→`ed_interfaces`, `code_profiler`→`code_profiler`+`code_profiler_interfaces`, `tue_serialization`→`tue_serialization`+`tue_serialization_interfaces`, `rgbd_msgs`→`rgbd_interfaces`. The `_msgs`→`_interfaces` rename is universal in this org, even for packages that keep their own name for the library half.
- **Deprecate**: `tue_filesystem` was NOT ported — maintainers pointed consumers at `std::filesystem` (C++17) and shipped a migration doc instead of a ROS2 package. Don't port a package whose entire job is now covered by the standard library or a ROS2-native primitive.
- **Port in place**: everything else, including packages with minimal ROS coupling (`geolib2` needed almost no API changes, only C++ standard/toolchain compatibility fixes).

## Workflow

1. Decide port/split/deprecate (above). For split packages, do the interfaces half first — the library half depends on it.
2. Convert `package.xml` and `CMakeLists.txt`, and move the docs to rosdoc2 — see [package-xml-and-cmake.md](package-xml-and-cmake.md).
3. Port C++ source: `.h` → `.hpp` headers, logging, node handle, publishers/subscribers, services, tf2, pluginlib, parameters, time — see [cpp-rclcpp-api.md](cpp-rclcpp-api.md).
4. If the package has nodelets or `.launch` files, convert to rclcpp_components + Python launch — see [nodelets-and-launch.md](nodelets-and-launch.md).
5. If the package must build across multiple ROS2 distros (e.g. Humble + Jazzy + Rolling), apply the compat patterns in [cross-distro-and-deprecation.md](cross-distro-and-deprecation.md) rather than guessing at `#ifdef ROS_DISTRO`.
6. Wire up lint/test tooling (`ament_cmake_clang_format`, `ament_cmake_clang_tidy`, `ament_cmake_lint_cmake`, `ament_cmake_xmllint`, `ament_add_gtest`) — see the tooling section in [package-xml-and-cmake.md](package-xml-and-cmake.md).
7. Make CI build every ROS 2 distro the package supports, not only the one you tested on: a `ros_distro` matrix (`[jazzy, rolling-u24]` today) over the `tue-env-ros-*` images — see [cross-distro-and-deprecation.md](cross-distro-and-deprecation.md#ci-test-every-supported-distro).
8. Every other repo the migration touches, tue-env-targets included, gets a branch with **the same name** as the package repo's migration branch (`ros2`, or `ros2-<repo>` when tue-env-targets' `ros2` is taken). Push runs pick up the companion changes under that name; pull_request runs try only their base branch, so they stay red until the PRs they need are merged. That red is allowed: it marks PRs that merge together. A **new** target (`ros-<pkg>_interfaces`) lands on targets `master` no later than the package PR. See [cross-distro-and-deprecation.md](cross-distro-and-deprecation.md#one-branch-name-across-repos-tue-env-targets-included).

## Quick reference: universal renames

| ROS1 | ROS2 |
|---|---|
| `<pkg>_msgs` package | `<pkg>_interfaces` package |
| `catkin` buildtool + `message_generation`/`message_runtime` | `ament_cmake` buildtool + `rosidl_default_generators`/`rosidl_default_runtime` |
| `add_message_files`/`add_service_files`/`generate_messages` | `rosidl_generate_interfaces(${PROJECT_NAME} "msg/X.msg" ... DEPENDENCIES ... ADD_LINTER_TESTS)` |
| `catkin_package(...)` | `ament_export_targets(...)` + `ament_export_dependencies(...)` + `ament_package()` |
| `catkin_add_gtest` | `ament_add_gtest` |
| `ament_target_dependencies(tgt deps...)` | `target_link_libraries(tgt PUBLIC dep::dep ...)` — `ament_target_dependencies` does not exist on Rolling |
| `catkin_lint_cmake` test_depend | `ament_cmake_lint_cmake` + `ament_cmake_xmllint` (+ org's `tue_lint_config`/`ament_lint` fork for clang-format/tidy) |
| flat `time`/`duration` msg fields | `builtin_interfaces/Time` / `builtin_interfaces/Duration` |
| `ROS_INFO`/`ROS_*_NAMED`/`ROS_*_STREAM` | `RCLCPP_INFO(node_->get_logger(), ...)` or `RCLCPP_INFO(rclcpp::get_logger("Name"), ...)` |
| `nodelet::Nodelet` + pluginlib + `nodelet_plugins.xml` | `rclcpp::Node` subclass + `rclcpp_components` + `RCLCPP_COMPONENTS_REGISTER_NODE` |
| C++ headers `foo.h`, guard `PKG_FOO_H_` | `foo.hpp`, guard `PKG_FOO_HPP_` |
| `.launch` XML | `.launch.py` (`LaunchDescription`/`Node(...)`) |
| `ros::package::getPath` | `ament_index_cpp::get_package_share_directory` (or `get_package_share_path` on ament_index_cpp ≥1.13) |
| Global parameter server reads (e.g. `/robot_description`) | No ROS2 equivalent — redesign as a node-local declared parameter or a `transient_local` topic |

## Common mistakes

- **Guarding on `ROS_DISTRO` instead of the dependency's own version.** `ament_index_cpp::get_package_share_directory(pkg)` is deprecated in 1.13+ and header-removed in 1.14 — guard with `#if AMENT_INDEX_CPP_VERSION_GTE(1, 13, 0)`, not `#ifdef ROS2_DISTRO_JAZZY`. Distro version and dependency version don't always move together.
- **Getting the C++ standard wrong in either direction.** The standard is set by the oldest distro left in the CI matrix, so the mistake has two shapes. Taking clang-tidy's C++20 "modernize" fixes (`std::ranges::any_of`, `std::cmp_greater_equal`, `set::contains`) while an older distro is still a target breaks that build — revert and `// NOLINT(modernize-...)`. But leaving those suppressions in place *after* the old distro is dropped strands the package on an older dialect: raise `CMAKE_CXX_STANDARD` (with `CMAKE_CXX_STANDARD_REQUIRED ON`) and take the findings. See [cross-distro-and-deprecation.md](cross-distro-and-deprecation.md).
- **Giving the companion branch a different name from the package branch.** With the package on `ros2`, a tue-env-targets branch called `image_recognition-ros2` (or `<pkg>-migration`, `add-<pkg>-interfaces`) is invisible to the package's CI, which then builds against targets `master` and fails on the missing `ros-<pkg>_interfaces` target. Use the package repo's branch name in every repo. Renaming the branch afterwards closes its PR, so get the name right before you push.
- **Treating a red pull_request job as a broken PR.** A pull_request run only tries the PR's base branch, so it fails while the PR needs a companion target or another PR, or adds `<pkg>_interfaces` in a new subdirectory. That failure is allowed: it marks PRs that must merge together. Judge the PR by its push jobs, and don't rerun or work around the pull_request ones.
- **Writing `noetic: source: null` next to a top-level `source:`.** The top-level key wins, so noetic still installs the ROS 2 code. Use `default: source:` plus `noetic: source: null`, and check the result with `parse_install_yaml.py` per distro.
- **Pointing CI at a single distro.** Switching the CI image to `tue-env-ros-jazzy` and calling it done hides every Rolling-only break (`ament_target_dependencies`, `rosidl::Buffer`, removed headers). Use the `ros_distro` matrix from [cross-distro-and-deprecation.md](cross-distro-and-deprecation.md#ci-test-every-supported-distro).
- **Using `ament_target_dependencies` at all.** It does not exist on Rolling (`Unknown CMake command "ament_target_dependencies"`), while Humble and Jazzy still have it — so the package builds on the distro you tested and breaks on the one you didn't. Link every ROS 2 dependency with `target_link_libraries(tgt PUBLIC dep::dep)`, which also forces you to get PUBLIC/PRIVATE visibility right; see the mapping table in [package-xml-and-cmake.md](package-xml-and-cmake.md#never-use-ament_target_dependencies).
- **Keeping the `.h` headers.** Rename every header the package owns to `.hpp`, with its guard, includes and CMake references, and include the tue-robotics libraries as `.hpp` (`<geolib/Shape.hpp>`) — see [cpp-rclcpp-api.md](cpp-rclcpp-api.md#headers-h--hpp).
- **Registering a component with `rclcpp_components_register_nodes` (plural).** It ignores `PLUGIN`/`EXECUTABLE`, so no executable is generated and the launch file can't start the node. Use `rclcpp_components_register_node` (singular), then check that the executable exists and run it once — see [nodelets-and-launch.md](nodelets-and-launch.md#nodelet--component).
- **Giving required parameters defaults.** A parameter the ROS 1 node required stays required: declare it typed, without a default. Defaults copied from the example config or a robot's yaml configure every robot like that one. Only defaults that were in the ROS 1 code survive — see [cpp-rclcpp-api.md](cpp-rclcpp-api.md#required-stays-required-no-robot-values-in-the-package).
- **Keeping `rosdoc.yaml` and the `docs/` submodule, or only deleting them.** rosdoc2 uses neither. Move the package to rosdoc2: a `rosdoc2.yaml` from `rosdoc2 default_config` with the keys for its kind, a `<rosdoc2>rosdoc2.yaml</rosdoc2>` export, a `rosdoc2 build` with the pinned rosdoc2 that shows the API pages; then remove the `tue_documentation_python` submodule, `rosdoc.yaml`, the `<rosdoc>` export and the Sphinx `doc_depend`s. Packages with ruff keep a `"./docs"` exclude for leftover checkouts — see [package-xml-and-cmake.md](package-xml-and-cmake.md#docs-move-to-rosdoc2).
- **Literally translating every `.launch` idiom.** Conditional launch-prefix args (`gdb`), etc. don't always need round-tripping into `launch.conditions.IfCondition` — sometimes dropping unused ROS1 flexibility is the right call.
- **Blocking `client.call(...)` translated to `rclcpp::spin_until_future_complete(node_, future)`.** If called from inside a plugin/library that doesn't own the node's main executor, this deadlocks. Give the caller its own callback group + private executor and call `spin_until_future_complete` on that.
