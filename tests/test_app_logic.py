"""The app's pure logic (app/logic.js): formatting, memory fit, recommended variant, recipe action,
tokens per second. Run under node when it is installed."""
import json
import pathlib
import shutil
import subprocess
import unittest

JS = pathlib.Path(__file__).resolve().parents[1] / "app" / "logic.js"
TRANSLATIONS = JS.with_name("translations.js")
GIB = 1 << 30
TOTAL = 122 * GIB


def call(fn, *args, source=JS):
    # logic.js is UTF-8 and has an em dash in it; read_text() and text=True without
    # this use the console locale codec, so on a non-UTF-8 console every test in
    # this file errors before it runs anything
    src = source.read_text(encoding="utf-8").replace(".pragma library", "")
    prog = src + f"\nprocess.stdout.write(JSON.stringify({fn}(...{json.dumps(list(args))})));"
    return json.loads(subprocess.run(["node", "-e", prog], capture_output=True, encoding="utf-8", check=True).stdout)


@unittest.skipUnless(shutil.which("node"), "node not installed")
class AppLogicTests(unittest.TestCase):
    def test_quick_start_and_console_labels(self):
        for source, english, chinese in [
            ("Quick start", "Quick start", "快速启动"),
            ("Benchmark", "Benchmark", "性能评测"),
            ("Stopping", "Stopping", "关闭中"),
            ("Recipes", "Recipes", "配方"),
            ("All-round", "General", "通用模式"),
            ("Daily driver", "Daily Works", "日常工作"),
            ("Raytone Console", "Raytone Console", "睿动控制台"),
        ]:
            with self.subTest(source=source):
                self.assertEqual(call("translate", "en", source, source=TRANSLATIONS), english)
                self.assertEqual(call("translate", "zh-CN", source, source=TRANSLATIONS), chinese)

    def test_local_start_uses_one_ready_recipe_for_the_exact_snapshot(self):
        row = {"id": "qwen4", "state": "ready", "components": [{"snapshot": "main", "draft_snapshot": "draft"}]}
        stack = dict(row, components=[{"snapshot": "main"}, {"snapshot": "video"}])
        self.assertEqual(call("modelRecipe", [stack, row], "main"), row)
        self.assertIsNone(call("modelRecipe", [row], "draft"))
        self.assertIsNone(call("modelRecipe", [stack], "main"))
        self.assertIsNone(call("modelRecipe", [row, dict(row, id="other")], "main"))
        self.assertIsNone(call("modelRecipe", [dict(row, state="missing")], "main"))

    def test_offline_cpu_recipes_take_precedence_over_format_guesses(self):
        for path in (JS.parents[1] / "engines/scene-cpu/recipes").glob("*.json"):
            recipe = json.loads(path.read_text())
            part, = recipe["components"]
            repo = part["model"]["repo"]
            snapshot = part["model"]["revision"]
            model = dict(repo=repo, snapshot=snapshot, complete=True,
                         format="safetensors" if part["role"] == "rerank" else "unknown")
            row = dict(id=recipe["id"], state="ready", components=[dict(repo=repo, snapshot=snapshot)])
            with self.subTest(recipe=recipe["id"]):
                plan = call("localPlan", model, [row], [])
                self.assertEqual(call("localStart", plan, [], [], None),
                                 ["recipe", "apply", recipe["id"], "--json"])

    def test_fp8_needs_its_own_image_and_never_uses_a_different_snapshot(self):
        model = {"repo": "Qwen/Qwen3.6-35B-A3B-FP8", "snapshot": "fp8", "format": "safetensors", "complete": True}
        other = {"id": "nvfp4", "state": "ready", "components": [{"snapshot": "nvfp4"}]}
        args = ["start", "fp8", "--engine", "vllm", "--name", "fp8", "--json"]
        self.assertIn("reason", call("localPlan", model, [other], []))
        plan = call("localPlan", dict(model, local_vllm_image="exact"), [other], [])
        self.assertEqual(call("localStart", plan, args, [], "exact"), args + ["--image", "exact"])
        self.assertIsNone(call("localStart", plan, args, [{"id": "fp8"}], "exact"))

    def test_model_switch_respects_multi_model_groups_and_conflicts(self):
        model = {"repo": "repo", "snapshot": "main"}
        c = {"snapshot": "main", "served_name": "chat"}
        stack = {"running": True, "components": [c, {"snapshot": "video"}]}
        self.assertIn("reason", call("localPlan", model, [stack], [c]))
        self.assertIn("reason", call("localPlan", model, [], [c, c]))
        row = {"id": "one", "components": [c], "state": "ready"}
        self.assertIn("reason", call("localPlan", model, [dict(row, conflicts=["chat"])], []))
        plan = call("localPlan", model, [row], [])
        self.assertEqual(call("localStart", plan, [], [], None), ["recipe", "apply", "one", "--json"])

    def test_video_step_choices_match_the_loaded_lora(self):
        for available, choices in [([], []), ([2], [2]), ([2, 4], [2, 4]), ([8], [8, 20])]:
            self.assertEqual(call("videoSteps", available), choices)

    def test_response_metrics(self):
        summary = {"first_token_seconds": 0.25, "seconds": 2.25,
                   "usage": {"prompt_tokens": 100, "completion_tokens": 40}}
        self.assertEqual(call("responseMetrics", summary, "4096"),
                         {"first": 0.25, "speed": 20, "tokens": 140, "capacity": 4096})
        self.assertEqual(call("responseMetrics", {"usage": {"total_tokens": 90}}, None),
                         {"first": None, "speed": None, "tokens": 90, "capacity": None})
        self.assertEqual(call("responseMetrics", {"usage": None}, 0),
                         {"first": None, "speed": None, "tokens": None, "capacity": None})

    def test_gib(self):
        self.assertEqual(call("gib", 23770000000), "22.14 GiB")
        self.assertEqual(call("gib", 0), "0 GiB")
        self.assertEqual(call("gib", None), "—")

    def test_fit_against_the_unified_pool(self):
        self.assertEqual(call("fit", 20 * GIB, TOTAL), "fits")
        self.assertEqual(call("fit", 95 * GIB, TOTAL), "tight")
        self.assertEqual(call("fit", 110 * GIB, TOTAL), "too large")
        self.assertEqual(call("fit", 20 * GIB, 0), "unknown")

    def test_recommended_variant(self):
        v = [{"name": "BF16", "size": 53 * GIB}, {"name": "Q4_K_M", "size": 17 * GIB},
             {"name": "Q8_0", "size": 29 * GIB}, {"name": "UD-IQ1_S", "size": 7 * GIB}]
        self.assertEqual(call("recommended", v, TOTAL), "Q4_K_M")
        self.assertEqual(call("recommended", [x for x in v if x["name"] != "Q4_K_M"], TOTAL), "Q8_0")
        self.assertEqual(call("recommended", [{"name": "all files", "size": 200 * GIB}], TOTAL), "")

    def test_recipe_action(self):
        self.assertEqual(call("recipeAction", {"state": "missing", "running": False, "conflicts": []}), "download")
        self.assertEqual(call("recipeAction", {"state": "ready", "running": False, "conflicts": []}), "apply")
        self.assertEqual(call("recipeAction", {"state": "ready", "running": True, "conflicts": []}), "stop")
        self.assertEqual(call("recipeAction", {"state": "ready", "running": False, "conflicts": ["q"]}), "conflict")

    def test_tokens_per_second_from_two_samples(self):
        a = {"time": 100.0, "instances": [{"id": "q", "counters": {"generation_tokens": 1000}}]}
        b = {"time": 102.0, "instances": [{"id": "q", "counters": {"generation_tokens": 1050}}]}
        self.assertEqual(call("tokensPerSecond", a, b, "q"), 25)
        self.assertIsNone(call("tokensPerSecond", None, b, "q"))
        c = {"time": 104.0, "instances": [{"id": "q", "counters": None}]}
        self.assertIsNone(call("tokensPerSecond", b, c, "q"))

    def test_monitor_overview_orders_models_and_uses_available_memory(self):
        models = [{"engine": name} for name in ("acestep", "comfyui", "vllm", "other")]
        self.assertEqual(call("((ms) => ms.sort((a,b) => monitorOrder(a)-monitorOrder(b)))", models),
                         [models[2], models[1], models[0], models[3]])
        self.assertAlmostEqual(call("memoryPercent", {"total": 100, "available": 32}), 68)
        self.assertEqual(call("memoryPercent", {"total": 120, "available": 120}), 0)
        for invalid in (None, {}, {"total": 0}, {"total": 10, "available": 12}):
            self.assertIsNone(call("memoryPercent", invalid))

    def test_monitor_activity_is_per_model_and_skips_system_gpu(self):
        models = [{"id": key} for key in ("chat", "video", "music", "idle")]
        a = {"time": 10, "instances": [{"id": "chat", "counters": {"generation_tokens": 3}},
                                      {"id": "music", "media": {"ready": True}}]}
        b = {"time": 11, "gpu": {"busy": 99}, "instances": [
            {"id": "chat", "counters": {"generation_tokens": 6}},
            {"id": "video", "media": {"waiting": 1}},
            {"id": "music", "media": {"state": "running"}}]}
        self.assertEqual(call("monitorActivity", models, a, b)["active"], ["chat", "video", "music"])
        b["instances"] = [{"id": "music", "media": {"ready": True, "state": "completed", "task": 14}}]
        self.assertEqual(call("monitorActivity", models, a, b), {"active": [], "finished": "music"})
        self.assertEqual(call("monitorActivity", models, b, b), {"active": [], "finished": ""})

    def test_monitor_rotation_hold_and_idle(self):
        state = {"id": "", "active": [], "since": 0}

        def tick(now, active, expected, paused=False):
            nonlocal state
            state = call("followMonitor", state, {"active": active}, now, paused)
            self.assertEqual(state["id"], expected)

        tick(1, ["a"], "a")
        tick(2, ["a", "b"], "a", True)
        tick(3, ["a", "b"], "b")
        tick(7, ["a", "b"], "b")
        tick(8, ["a", "b"], "a")
        tick(9, ["b"], "a")
        tick(11, ["b"], "a")
        tick(12, ["b"], "b")
        tick(13, [], "b")
        tick(16, [], "")

    def test_monitor_snaps_and_scales_with_the_desktop(self):
        self.assertEqual(call("snapFraction", 12, 400), 0)
        self.assertEqual(call("snapFraction", 100, 400), 0.25)
        self.assertEqual(call("snapFraction", 385, 400), 1)
        self.assertEqual(call("snapFraction", 40, 0), 0)

    def test_sampling_belongs_to_the_current_job_and_sampler(self):
        video = {"job": "a", "running": 1, "samplers": ["11"]}
        sample = {"time": 12, "instances": [{"id": "video", "media": video}]}
        event = {"job": "a", "node": "11", "step": 3, "steps": 8, "start": 10000}
        merge = "((s,e) => {attachProgress(s, 'video', e); return mediaStatus(s, 'video')})"
        self.assertEqual(call(merge, sample, event), dict(video, step=3, steps=8, seconds=2))
        self.assertEqual(call(merge, sample, dict(event, job="b")), video)
        self.assertEqual(call(merge, sample, dict(event, node="12")), dict(video, seconds=2))
        self.assertEqual(call(merge, sample, None), video)

    def test_monitor_separates_instances_and_handles_resets(self):
        def sample(t, total):
            return {"time": t, "instances": [{"id": "video", "counters": None},
                                             {"id": "q", "counters": {"generation_tokens": total,
                                                "ttft_sum": 1.25, "ttft_count": 5}}]}
        history = [sample(0, 100), sample(2, 181), sample(3, 181), sample(4, 12), sample(20, 100)]
        series = call("monitorSeries", history, "q", 60)
        self.assertEqual([p["rate"] for p in series["points"]], [None, 40.5, 0, None, None])
        self.assertEqual(series["peak"], 40.5)
        self.assertEqual(series["mean"], 27)
        self.assertEqual(series["points"][1]["ttft"], 250)
        self.assertEqual(series["activity"][0]["output"], 81)
        self.assertIsNone(call("monitorSeries", history, "video", 60)["peak"])
        self.assertIsNone(call("monitorSeries", history, "q", 10)["mean"])
        self.assertEqual(call("metric", None, 1, " W"), "—")
        self.assertEqual(call("metric", 0, 1, " W"), "0.0 W")

    def test_short_revision_and_repo_parts(self):
        self.assertEqual(call("shortRev", "009632fef96dd349150baa780c984e62e70e91fe"), "009632fe")
        self.assertEqual(call("repoName", "RadixArk/Qwen3.8-27B-NVFP4-BF16-LMHead"), "Qwen3.8-27B-NVFP4-BF16-LMHead")
        self.assertEqual(call("repoOrg", "RadixArk/Qwen3.8-27B-NVFP4-BF16-LMHead"), "RadixArk")

    def test_model_state(self):
        self.assertEqual(call("modelState", {"complete": True, "incomplete": 0, "missing": []}), {"kind": "ready"})
        self.assertEqual(call("modelState", {"complete": False, "progress": 0.362, "incomplete": 0, "missing": ["a"]}),
                         {"kind": "incomplete", "percent": 36})
        self.assertEqual(call("modelState", {"complete": None, "incomplete": 0, "missing": []}), {"kind": "unverified"})
        # partial blobs left by an interrupted earlier attempt do not make a complete model unready
        self.assertEqual(call("modelState", {"complete": True, "incomplete": 8, "missing": []}), {"kind": "ready"})
        # the variant that was downloaded is what counts, not the whole repo
        self.assertEqual(call("modelState", {"complete": False, "progress": 0.03, "incomplete": 0, "missing": ["x"],
                                             "download": {"state": "done"}}), {"kind": "ready"})
        self.assertEqual(call("modelState", {"complete": False, "progress": 0.03, "incomplete": 1, "missing": ["x"],
                                             "download": {"state": "running", "progress": 0.4}}),
                         {"kind": "downloading", "percent": 40})
        # From Codex's review: a recipe's files verified here are ready, whatever partial blobs of
        # other variants lie in the repo
        self.assertEqual(call("modelState", {"complete": False, "progress": 0.19, "incomplete": 1, "missing": ["x"],
                                             "download": {"state": "done", "recipe": "raytone-studio"}}), {"kind": "ready"})

    def test_language_preference_and_system_fallback(self):
        self.assertFalse(call("supports", "ar", source=TRANSLATIONS))
        self.assertEqual(call("languageFor", "", "zh_CN", source=TRANSLATIONS), "zh-CN")
        self.assertEqual(call("languageFor", "", "ar_SA", source=TRANSLATIONS), "en")
        self.assertEqual(call("languageFor", "ar", "zh_CN", source=TRANSLATIONS), "zh-CN")
        self.assertEqual(call("languageFor", "ar", "ar_SA", source=TRANSLATIONS), "en")
        self.assertEqual(call("languageFor", "en", "ar_SA", source=TRANSLATIONS), "en")
        self.assertEqual(call("languageFor", "en", "zh_CN", source=TRANSLATIONS), "en")
        self.assertEqual(call("languageFor", "zh-CN", "en_US", source=TRANSLATIONS), "zh-CN")
        self.assertEqual(call("languageFor", "unsupported", "fr_FR", source=TRANSLATIONS), "en")

    def test_monitor_relative_times(self):
        for age, paused, axis, english, chinese in [
            (0, False, True, "Now", "现在"),
            (0, False, False, "Just now", "刚刚"),
            (0, True, True, "At pause", "暂停时"),
            (0, True, False, "At pause", "暂停时"),
            (0.98, False, False, "1s ago", "1 秒前"),
            (45, False, True, "45s ago", "45 秒前"),
            (59.9, False, False, "1m ago", "1 分钟前"),
            (75, True, False, "1m 15s ago", "1 分 15 秒前"),
            (300, True, True, "5m ago", "5 分钟前"),
            (None, False, False, "", ""),
        ]:
            for language, expected in [("en", english), ("zh-CN", chinese)]:
                with self.subTest(age=age, paused=paused, axis=axis, language=language):
                    self.assertEqual(call("monitorTime", language, age, paused, axis, source=TRANSLATIONS), expected)

    def test_translation_does_not_change_unknown_source_text(self):
        self.assertEqual(call("translate", "zh-CN", "Local models", source=TRANSLATIONS), "本地模型")
        self.assertEqual(call("translate", "en", "Local models", source=TRANSLATIONS), "Local models")
        self.assertEqual(call("translate", "ar", "Local models", source=TRANSLATIONS), "النماذج المحلية")
        for text in ("org/model-123", "constructor"):
            self.assertEqual(call("translate", "zh-CN", text, source=TRANSLATIONS), text)
            self.assertEqual(call("translate", "ar", text, source=TRANSLATIONS), text)

    def test_arabic_cardinal_categories(self):
        for count, expected in ((0, "zero"), (1, "one"), (2, "two"), (3, "few"), (10, "few"),
                                (11, "many"), (99, "many"), (100, "other"), (102, "other"),
                                (103, "few"), (111, "many"), (1.5, "other")):
            with self.subTest(count=count):
                self.assertEqual(call("arabicCardinal", count, source=TRANSLATIONS), expected)
        self.assertEqual(call("plural", "ar", 2, "%1 model", "%1 models", source=TRANSLATIONS), "نموذجان")
        self.assertEqual(call("plural", "en", 2, "%1 model", "%1 models", source=TRANSLATIONS), "%1 models")

    def test_interpolation_preserves_embedded_placeholders_and_bidi_values(self):
        values = ["repo/model%2", "http://127.0.0.1:8090/v1"]
        self.assertEqual(call("interpolate", "%1 · %2", values, False, source=TRANSLATIONS),
                         "repo/model%2 · http://127.0.0.1:8090/v1")
        self.assertEqual(call("interpolate", "%1 · %2", values, True, source=TRANSLATIONS),
                         "\u2068repo/model%2\u2069 · \u2068http://127.0.0.1:8090/v1\u2069")

    def test_raytone_ai_keeps_its_product_name_in_all_languages(self):
        for language, label in (("en", "Raytone AI"), ("zh-CN", "睿动 AI"), ("ar", "رايتون للذكاء الاصطناعي")):
            with self.subTest(language=language):
                self.assertEqual(call("translate", language, "Raytone AI", source=TRANSLATIONS), label)

    def test_chat_models_leave_out_video_engines(self):
        inst = [{"served_name": "q", "ready": True, "chat": True}, {"served_name": "h3", "ready": True, "chat": False},
                {"served_name": "m", "ready": False, "chat": True}]
        self.assertEqual([i["served_name"] for i in call("chatModels", inst)], ["q"])

    def test_include_patterns_match_like_fnmatch(self):
        import fnmatch
        cases = [("x-Q8_0.gguf", "x-Q[8]_0.gguf"), ("x-Q8_0.gguf", "x-Q[!4]_0.gguf"), ("x-Q4_0.gguf", "x-Q[!4]_0.gguf"),
                 ("dir/x.gguf", "*.gguf"), ("x-Q8_0.gguf", "x-Q?_0.gguf"), ("a[b.gguf", "a[b.gguf"), ("x+y.gguf", "x+y.gguf"),
                 ("x-Q8_0.gguf", "x-Q[0-9]_0.gguf"), ("x].gguf", "x[]].gguf"), ("xa.gguf", "x[!]].gguf"),
                 # From Codex's review: reversed ranges are dropped, as Python does, not an error
                 ("x-Q8_0.gguf", "x-Q[!9-0]_0.gguf"), ("x-Q8_0.gguf", "x-Q[9-0]_0.gguf"), ("x-Q8_0.gguf", "x-Q[a-z8]_0.gguf"),
                 ("x-.gguf", "x[-].gguf"), ("x-.gguf", "x[a-].gguf"), ("x^.gguf", "x[^].gguf"), ("x&.gguf", "x[&&].gguf")]
        for path, pattern in cases:
            self.assertEqual(call("includeMatch", path, pattern), fnmatch.fnmatchcase(path, pattern), (path, pattern))

    def test_include_patterns_agree_with_fnmatch_on_random_patterns(self):
        import random
        from core import downloads
        rng = random.Random(7)
        alphabet = "ab9-]![*?^\\/."
        cases = [("".join(rng.choice("ab9-]^/.") for _ in range(rng.randint(0, 4))),
                  "".join(rng.choice(alphabet) for _ in range(rng.randint(1, 6)))) for _ in range(400)]
        src = JS.read_text(encoding="utf-8").replace(".pragma library", "")
        prog = src + f"\nprocess.stdout.write(JSON.stringify({json.dumps(cases)}.map(function (c) {{" \
                     "try { return includeMatch(c[0], c[1]) } catch (e) { return 'error: ' + e.message } })));"
        got = json.loads(subprocess.run(["node", "-e", prog], capture_output=True, encoding="utf-8", check=True).stdout)
        for (path, pattern), g in zip(cases, got):
            # the reference is the downloader's own rule (fnmatch, with "dir/" meaning all below)
            self.assertEqual(g, downloads._matches(path, [pattern]), (path, pattern))

    def test_gguf_files_to_run(self):
        m = {"files": ["README.md", "Qwen3-0.6B-Q4_K_M.gguf", "mmproj-F16.gguf"]}
        self.assertEqual(call("ggufFiles", m), {"model": "Qwen3-0.6B-Q4_K_M.gguf", "mmproj": "mmproj-F16.gguf"})
        # a split model starts at its first part
        m = {"files": ["Q8_0/x-Q8_0-00002-of-00002.gguf", "Q8_0/x-Q8_0-00001-of-00002.gguf"]}
        self.assertEqual(call("ggufFiles", m), {"model": "Q8_0/x-Q8_0-00001-of-00002.gguf", "mmproj": None})
        # the variant that was downloaded wins over others in the same snapshot
        m = {"files": ["x-Q8_0.gguf", "x-Q4_K_M.gguf"], "download": {"state": "done", "include": ["x-Q8_0.gguf"]}}
        self.assertEqual(call("ggufFiles", m)["model"], "x-Q8_0.gguf")
        # otherwise the usual 4-bit one
        self.assertEqual(call("ggufFiles", {"files": ["x-Q8_0.gguf", "x-Q4_K_M.gguf"]})["model"], "x-Q4_K_M.gguf")
        self.assertIsNone(call("ggufFiles", {"files": ["model.safetensors"]}))
        # From Codex's review of PR #7: include patterns match like the downloader's (* crosses
        # directories), and the projector is chosen on its own
        m = {"files": ["x-Q4_K_M.gguf", "x-Q8_0.gguf", "mmproj-F16.gguf"],
             "download": {"state": "done", "include": ["*Q8_0*", "mmproj-F16.gguf"]}}
        self.assertEqual(call("ggufFiles", m), {"model": "x-Q8_0.gguf", "mmproj": "mmproj-F16.gguf"})
        m = {"files": ["x-Q8_0.gguf", "mmproj-F16.gguf"], "download": {"state": "done", "include": ["x-Q8_0.gguf"]}}
        self.assertEqual(call("ggufFiles", m), {"model": "x-Q8_0.gguf", "mmproj": "mmproj-F16.gguf"})
        m = {"files": ["Q8_0/a-Q8_0-00001-of-00002.gguf", "Q8_0/a-Q8_0-00002-of-00002.gguf", "a-Q4_K_M.gguf"],
             "download": {"state": "done", "include": ["Q8_0/"]}}
        self.assertEqual(call("ggufFiles", m)["model"], "Q8_0/a-Q8_0-00001-of-00002.gguf")

    def test_clock(self):
        self.assertEqual(call("clock", 0), "0:00")
        self.assertEqual(call("clock", 83.6), "1:23")
        self.assertEqual(call("clock", 3725), "62:05")

    def test_launch_arguments(self):
        self.assertEqual(call("launchArgs", "opencode"), ["opencode"])
        self.assertEqual(call("launchArgs", "copilot"),
                         ["--app-id=org.omarchy.copilot", "raytone-models", "agent-exec", "copilot"])
        self.assertIsNone(call("launchArgs", "gemini"))
        # OpenClaw's terminal UI attaches to its gateway, which Omarchy's launcher starts if needed
        self.assertEqual(call("launchArgs", "openclaw"), ["omarchy-launch-openclaw", "--tui"])
        # From Codex's review: Pi and Oh My Pi keep a saved default model, which may be a cloud one
        for agent in ("pi", "omp"):
            self.assertEqual(call("launchArgs", agent), [agent, "--model", "raytone/local"])

    def test_a_web_only_entry_has_no_command_to_launch(self):
        # Raytone Codesphere is opened in a browser; a null command is what keeps Launch off its card
        self.assertIsNone(call("launchArgs", "codesphere"))
        self.assertIsNone(call("agentCommand", "codesphere"))

    def test_local_name_tracks_the_selected_model_when_running(self):
        model = {"repo": "RapidAI/RapidOCR", "snapshot": "pp6"}
        recipe = {"state": "ready", "running": True, "title": "PP-OCRv6",
                  "components": [{"engine": "ppocr", "snapshot": "pp6"}]}
        self.assertEqual(call("localModelName", model, [recipe]), "PP-OCRv6")
        self.assertEqual(call("localModelName", dict(model, snapshot="other"), [recipe]), "RapidOCR")
        self.assertEqual(call("localModelName", {"name": "gemma:latest"}, []), "gemma:latest")

    def test_local_color_marks_are_bundled(self):
        expected = {
            "RadixArk/Qwen4-35B-A3B": "qwen-color.svg",
            "iic/SenseVoiceSmall": "qwenaudio.png",
            "SenseVoice-Small": "qwenaudio.png",
            "mistralai/NemoChonk-Nano": "mistral-color.svg",
            "MiniMax-H3": "minimax-color.svg",
            "google/embeddinggemma-2": "gemma-color.svg",
            "Muse-Glimmer": "muse-color.svg",
            "ACE-Step1.5": "acemusic.png",
            "custom/unknown": "",
        }
        for name, asset in expected.items():
            brand = call("modelBrand", name)
            self.assertEqual(call("modelColorAsset", name, brand), asset, name)
            if asset:
                self.assertTrue((JS.parent / "brand" / asset).is_file())

    def test_model_marks_use_the_model_family_or_specific_recipe_title(self):
        families = {
            "zimage": ["Comfy-Org/Z-Image-Turbo", "z_image_turbo", "z-image-turbo"],
            "paddle": ["PP-OCRv6", "pp-ocrv6", "PP_OCRv6_det_small"],
            "hexgrad": ["hexgrad/Kokoro-82M-v1.1-zh", "Kokoro-82M"],
            "qwen": ["iic/SenseVoiceSmall", "SenseVoice-Small", "RadixArk/Qwen4-35B-A3B-NVFP4"],
            "mistral": ["mistralai/NemoChonk-Nano-95B-A7B-Preview", "mixtral:8x7b"],
            "gemma": ["google/embeddinggemma-2"],
            "": ["RapidAI/RapidOCR", "custom/unknown", "custom/kokorobot", ""],
        }
        for brand, names in families.items():
            if brand:
                self.assertTrue((JS.parent / "brand" / (brand + ".svg")).is_file())
            for name in names:
                self.assertEqual(call("modelBrand", name), brand, name)

    def test_a_name_is_shown_as_its_publisher_wrote_it(self):
        """A repo id is not a display name. Casing it by rule invents names: gpt-oss is styled
        lowercase on purpose and bge-m3 is written BGE-M3, so "no capital" says nothing about
        whether a publisher styled the name. Anything not explicitly listed is left alone."""
        for repo in ("Comfy-Org/MiniMax-H3", "RadixArk/Qwen3.8-27B-NVFP4-BF16-LMHead",
                     "RedHatAI/Muse-Glimmer-30B-NVFP4", "lightx2v/Minimax-h3-Turbo-SLA",
                     "inclusionAI/Ling-3.0-flash-int4", "unsloth/Qwen3-0.6B-GGUF",
                     "openai/gpt-oss-20b", "BAAI/bge-m3",
                     "stabilityai/stable-diffusion-xl-base-1.0",
                     "microsoft/Phi-3-mini-4k-instruct"):
            self.assertEqual(call("modelName", repo), repo.split("/")[1], repo)

    def test_the_one_name_that_is_listed(self):
        """Comfy-Org publishes this as z_image_turbo, and it was the only row on Local models
        reading like a filename instead of a model."""
        self.assertEqual(call("modelName", "Comfy-Org/z_image_turbo"), "Z-Image-Turbo")

    def test_a_basename_off_objects_prototype_is_not_a_name(self):
        # a bare lookup would find Object.prototype.constructor and show a function as the name
        for repo in ("org/constructor", "org/toString", "org/hasOwnProperty"):
            self.assertEqual(call("modelName", repo), repo.split("/")[1], repo)

    def test_the_served_name_is_the_same_whoever_starts_it(self):
        """The Studio trio serves this model as z-image-turbo. Run has to arrive at the same name,
        or the one model answers under two depending on how it was started."""
        self.assertEqual(call("servedName", "Comfy-Org/z_image_turbo"), "z-image-turbo")
        self.assertEqual(call("servedName", "Comfy-Org/MiniMax-H3"), "minimax-h3")
        self.assertEqual(call("servedName", "RedHatAI/Muse-Glimmer-30B-NVFP4"), "muse-glimmer-30b-nvfp4")

    def test_a_served_name_spec_py_would_refuse(self):
        """NAME_RE in spec.py is ^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$ -- it wants a letter or digit
        first, so a run of separators must collapse and the edges must be trimmed rather than
        becoming dashes that make start fail."""
        self.assertEqual(call("servedName", "org/a__b"), "a-b")
        self.assertEqual(call("servedName", "org/_a_"), "a")
        self.assertEqual(call("servedName", "org/--a--b--"), "a-b")
        self.assertEqual(call("servedName", "org/Qwen3-0.6B-GGUF"), "qwen3-0.6b-gguf")

    def test_agent_command(self):
        self.assertEqual(call("agentCommand", "claude"), "claude")
        self.assertEqual(call("agentCommand", "opencode"), "opencode")
        self.assertEqual(call("agentCommand", "codex"), "codex")
        self.assertEqual(call("agentCommand", "hermes"), "hermes")
        self.assertEqual(call("agentCommand", "omp"), "omp")
        self.assertEqual(call("agentCommand", "copilot"), "copilot")
        self.assertIsNone(call("agentCommand", "gemini"))


if __name__ == "__main__":
    unittest.main()
