---
name: llm-model-server
description: Running the robot's local LLM / VLM model server (llama_server_ros) and reaching it through llm_client. Use when building, starting or checking the model server, choosing or adding a model, switching a job between local and cloud, measuring latency or GPU memory, or when a planner or VLM request fails or is slow.
---

# The model server and its clients

Three layers (decisions in `tue_robocup/challenge_gpsr/doc/LLM_PLANNING_DISCUSSION.md` 5e): `llama_server_ros`
(llama.cpp's `llama-server` with the machine's models), `llm_client` (how a job reaches a model, local or cloud), and
the tasks that ask (action_server's planner, the VLM tools of P4). The READMEs of both packages are the reference;
this skill is the procedure.

## Where things are

| What | Where |
|---|---|
| The model catalogue (name -> Hugging Face revision + SHA256) | `llama_server_ros/cmake/models.cmake` |
| Which models a machine downloads | `LLAMA_SERVER_ROS_MODELS` (HERO2: `targets/hero2/setup`); default `qwen3.5-0.8b` |
| Downloaded models | `$TUE_ENV_WS_DIR/build/llama_server_ros/resources/<name>/model.gguf`, `mmproj.gguf` |
| The server's settings (model, port, context, parallel, reasoning, RAM cache) | `<robot>_bringup/parameters/llm/llm_model_server.yaml` |
| The VLM tools (describe, check, views) | `robot_skills/src/robot_skills/vlm/` (no ROS; the job and the config are passed in) |
| The VLM's prompts and picture settings (robot and photo evaluation read the same) | `<robot>_bringup/parameters/llm/vlm_describe.md`, `vlm_check.md`, `vlm_views.md`, `vlm.yaml` (`robot_skills.vlm.load_vlm_config`; checked when it loads them) |
| The VLM test set on photos (private, not in git) | `~/data/vlm_eval/` with `expected_vlm_answers.yaml`; `action_server/scripts/vlm_photo_eval.py` |
| Which backend serves which job, per profile; `max_tokens`, timeouts | `<robot>_bringup/parameters/llm/llm_client.yaml` |
| API keys (never in git) | `llm_client/.env/llm.env` |
| Launch | `robot_launch_files/launch/llm/llm_model_server.launch` (HERO: started on hero2 by the bringup when real), port 9931 (8080 is ED's) |

## Steps

1. **Build** `bash -ic 'tue-make llama_server_ros --no-deps'`: the first build compiles llama.cpp with CUDA (about
   10 min) and downloads the listed models once. After changing the model list: `tue-make --force-cmake
   llama_server_ros`. A CMake warning "no CUDA compiler" means `nvcc` is not on the `PATH`: the build is CPU-only.
2. **Start**: `roslaunch robot_launch_files llm_model_server.launch`; on a machine without the configured model,
   `LLAMA_SERVER_ROS_MODEL=<downloaded name>` in front (the 0.8B one on a 4 GB development GPU). Without roscore:
   `rosrun llama_server_ros start_llama_server --config <yaml>` (`--dry-run` prints the command).
3. **Check**: `rosrun llama_server_ros check_model_server --wait 120` until "ready: models local, ... vision yes".
4. **Use it**: `LLM_PROFILE=local` switches every job that has a local profile; `rosrun action_server
   llm_smoke_eval.py --ping`, then a command; the VLM: the sim-validation skill's `vlm_camera_check.py`.
5. **Score the VLM on photos**: `LLM_PROFILE=local rosrun action_server vlm_photo_eval.py --label <model> --output
   <model>.json` (all views; `--boxes expected detector` also as the robot's detectors see; `--report a.json b.json`
   side by side). The robot's detector boxes and the existing networks' answers: `vlm_compare_networks.py --detect`
   (ultralytics with `YOLO_AUTOINSTALL=false`, see below), then `--vlm <model>.json`. Record a new model's rows in
   tue_robocup `challenge_gpsr/doc/vlm-evaluation.md`, the one place for these results. Mind the `--report` columns:
   it prints describe and check as separate tables, one view per column. Pictures for a paper:
   `tdp2027/make_vlm_strip.py` (cloud runs with Claude are fast for that; the caption names the model).
6. **Measure**: `LLM_PROFILE=local ROBOT_ENV=<env> rosrun action_server llm_measure.py --image <frame.jpg> --rounds 10
   --output <machine>-<model>.json`, with perception running to see the whole GPU budget. Record the numbers in
   `vlm-or-llm.md` 6.2.
7. **Stop** by PID found by process name (`ps -eo pid,comm | awk '$2=="llama-server"'`), never `pkill -f`.

## When something is wrong

- **"Model '<name>' is not downloaded"**: the launcher's message names the downloaded models and the command to get
  this one.
- **A request ends with "cut off at N tokens (max_tokens)"**: the model repeated itself; `max_tokens` in
  `llm_client.yaml` stopped it. Frequent cut-offs mean the model is too weak for the job (the 0.8B stand-in does it
  in 4 of 20 planner requests).
- **Slow first request, fast later ones**: the server caches the identical instructions; keep the system prompt
  byte-identical and the varying parts last. Generation dominates (plans of 300 to 500 tokens).
- **The cloud fails**: a job on `cloud` with a `local` profile falls back to the local server and logs why; a wrong key
  or a rejected request does not fall back.
- **The server is killed (exit 137, `Out of memory: Killed process ... (llama-server)` in `journalctl -k`)**: its RAM
  prompt cache grew; `cache_ram` (MiB) in `llm_model_server.yaml` bounds it (1024; llama-server's own default 8192
  took 8 GB of a 14 GB machine with a new image per request, 2026-12-03).
- **A 4 GB development GPU and a 4B or larger model**: a copy of the robot's settings with `gpu_layers: auto` and
  `context: 16384` (llama.cpp puts on the GPU what fits; slower, same answers).
- **ultralytics installs packages by itself** (into tue-env's venv: it replaced onnxruntime-gpu's files with the CPU
  onnxruntime and moved protobuf to 5.x, 2026-12-03): set `YOLO_AUTOINSTALL=false` before importing it in any script.
- **Adding a model**: the steps are at the top of `cmake/models.cmake` (revision and SHA256 from the Hugging Face API;
  Q4_K_M weights, F16 projector), plus its name in the test of the catalogue.
