"""Discover benchmarks: exercise the site adapter and real JS matcher offline."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from app import benchmark


class DiscoverBenchmarks(unittest.TestCase):
    def test_measurements_only_when_reported(self):
        record = {"sub": "95B · MXFP4", "task": "llm", "index": {"ttft_html": "360ms"},
                  "config": {"detail_html": "默认采样中文散文 41–49 / 英文散文 53–65 · 并发聚合 C8 200 C16 256 tok/s"}}
        self.assertEqual(benchmark.measurements(record), {
            "quant": "MXFP4", "ttft": "360 ms", "zh": "41–49 tok/s", "en": "53–65 tok/s",
            "concurrency": "16", "throughput": "256 tok/s"})
        self.assertEqual(benchmark.measurements(dict(record, task="video")), {"quant": "MXFP4"})
        self.assertEqual(benchmark.measurements({"sub": "", "task": "llm"}), {})

    def test_no_script_execution(self):
        source = b'window.RZ_DATA.meta = {"schema":1}; doNotRun()'
        with patch.object(subprocess, "run") as run:
            run.return_value.stdout = source
            with self.assertRaises(ValueError):
                benchmark.fetch("meta")
            run.return_value.stdout = b'window.RZ_DATA.meta = {"schema":1};'
            self.assertEqual(benchmark.fetch("meta"), {"schema": 1})

    def test_cached_search_and_bad_refresh(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(benchmark, "CACHE", Path(tmp)/"feed"), \
                patch.object(benchmark, "fetch") as fetch, patch("builtins.print") as output:
            cache = benchmark.CACHE
            cache.write_bytes(benchmark.SNAPSHOT.read_bytes())
            benchmark.main()
            fetch.assert_not_called()
            os.utime(cache, (0, 0))
            fetch.return_value = {}
            benchmark.main()
            self.assertTrue(fetch.called)
            self.assertEqual(cache.read_bytes(), benchmark.SNAPSHOT.read_bytes())
            cache.write_text('[{"id":"bogus"}]')
            benchmark.main()
            self.assertEqual(json.loads(output.call_args.args[0])["rows"], benchmark.load(benchmark.SNAPSHOT))

    @unittest.skipUnless(shutil.which("node"), "requires node")
    def test_hardware_variants_and_derivatives(self):
        source = benchmark.SNAPSHOT.with_suffix(".js").read_text().replace(".pragma library", "")
        subprocess.run(["node", "-e", source + """
const assert = require("node:assert/strict")
const feed = {gpu:"n1x", rows:JSON.parse(require("node:fs").readFileSync(0,"utf8"))}
const top = featured(feed, "Qwen", "all")
assert.equal(top.length, 3)
assert.equal(new Set(top.map(r=>r.name)).size, 3)
assert.equal(top[0].platform, "n1x")
assert.ok(featured(feed, "qwen", "llm").every(r=>r.task==="llm"))
assert.equal(featured(feed, "MiniMax", "video")[0].task, "video")
assert.equal(featured(feed, "a/NemoChonk-Nano-95B-A7B-Preview-GGUF", "all")[0].id,"nemochonk-nano-95b-a7b")
assert.ok(featured(feed, "MiniCPM", "all").every(r=>r.method!=="caution"))
assert.deepEqual(featured(feed, "", "all"), [])
assert.deepEqual(featured(feed, "missing-model", "all"), [])
const reference = match(feed,"unsloth/NemoChonk-Nano-95B-A7B-Preview-GGUF","Q4_K_M")
assert.equal(reference.matched, false)
assert.equal(reference.row.id, "nemochonk-nano-95b-a7b")
assert.equal(match(feed,"mistralai/NemoChonk-Nano-95B-A7B-Preview","all files").matched,true)
assert.equal(match(feed,"a/NemoChonk-Nano-95B-A7B-Heretic-GGUF",""),null)
assert.equal(match(feed,"a/Qwen3.8-27B-LoRA",""),null)
assert.equal(match(feed,"a/Qwen3.8-7B",""),null)
assert.equal(match(feed,"a/Qwen3.8-27B-GGUF","").matched,false)
assert.equal(match(feed,"a/Qwen4-35B-A3B-NVFP4","").hardware,"DGX Spark")
feed.gpu="thor"
assert.equal(match(feed,"a/Qwen4-35B-A3B-NVFP4","").hardware,"Jetson AGX Thor")
feed.gpu="spark"
assert.equal(match(feed,"openbmb/MiniCPM5-2B-GGUF","Q4_K_M").row.id,"minicpm5-2b-q4-k-m")
assert.equal(match(feed,"openbmb/MiniCPM5-2B-GGUF","Q8_0").row.id,"minicpm5-2b-q8-0")
"""], input=benchmark.SNAPSHOT.read_bytes(), check=True)


if __name__ == "__main__":
    unittest.main()
