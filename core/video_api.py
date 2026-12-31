"""The local /v1/videos adapter. Each job owns its metadata and output directory."""
from email import policy
from email.parser import BytesParser
import json
import os
import pathlib
import re
import threading
import time
import urllib.parse
import uuid

from . import activity, live, platform as platform_mod, video


class RequestError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def fields(content_type, body):
    mime = content_type.split(";")[0].strip().lower()
    try:
        if mime == "application/json":
            data = json.loads(body)
            if not isinstance(data, dict):
                raise ValueError
            return data
        if mime == "application/x-www-form-urlencoded":
            parts = urllib.parse.parse_qsl(body.decode(), strict_parsing=True)
        elif mime == "multipart/form-data":
            msg = BytesParser(policy=policy.default).parsebytes(
                b"Content-Type: " + content_type.encode("ascii") + b"\r\n\r\n" + body)
            if not msg.is_multipart():
                raise ValueError
            parts = []
            for part in msg.iter_parts():
                name = part.get_param("name", header="content-disposition")
                if not name or part.get_filename() is not None or part.is_multipart():
                    raise ValueError
                parts.append((name, part.get_payload(decode=True).decode()))
        else:
            raise RequestError(415, "send JSON or a form containing a text prompt")
        if len(dict(parts)) != len(parts):
            raise ValueError
        return dict(parts)
    except (UnicodeError, ValueError):
        raise RequestError(400, "invalid video request fields") from None


def _write(directory, job):
    temp = directory / "job.tmp"
    temp.write_text(json.dumps(job))
    temp.replace(directory / "job.json")


class Jobs:
    def __init__(self, directory=None, *, platform=None):
        state = pathlib.Path(os.environ.get("XDG_STATE_HOME", pathlib.Path.home() / ".local/state"))
        self.directory = pathlib.Path(directory) if directory else state / "raytone-models/video-jobs"
        self.lock = threading.Lock()
        self.active = None
        self.platform = platform if platform is not None else platform_mod.detect()

    def create(self, data, instances):
        name, prompt = data.get("model"), data.get("prompt")
        if not isinstance(name, str) or name not in instances:
            raise RequestError(404, "the requested local video model is not running")
        if not isinstance(prompt, str) or not prompt.strip():
            raise RequestError(400, "provide a text prompt")
        if set(data) - {"model", "prompt", "seconds", "size"}:
            raise RequestError(400, "supported video fields: model, prompt, seconds, size")
        seconds = str(data.get("seconds", 5))
        if seconds not in {str(i) for i in range(1, 16)}:
            raise RequestError(400, "seconds must be an integer from 1 to 15")
        sizes = {f"{w}x{h}": size for size, (w, h) in video.SIZES.items()
                 if size in live.video_sizes(platform=self.platform)}
        size = data.get("size", "864x480")
        if not isinstance(size, str) or size not in sizes:
            raise RequestError(400, "supported size: " + ", ".join(sizes))
        base = f"http://127.0.0.1:{instances[name]}"
        with self.lock:
            if self.active:
                raise RequestError(429, "a local video is already generating")
            try:
                modes = video.accelerated_steps(base)
                if not modes:
                    raise video.VideoError("no acceleration weights available")
                mode = modes[0]
                wf = video.workflow(prompt, size=sizes[size], seconds=int(seconds), seed=uuid.uuid4().int % (2**32),
                                    steps=mode if mode != 8 else None, turbo=True if mode == 8 else None)
            except video.VideoError as exc:
                raise RequestError(503, str(exc)) from exc
            job_id = "video_" + uuid.uuid4().hex
            path = self.directory / job_id
            job = dict(id=job_id, object="video", model=name, status="queued", progress=0,
                       created_at=int(time.time()), size=size, seconds=seconds)
            lease = activity.acquire()
            self.active = job_id
            try:
                path.mkdir(mode=0o700, parents=True)
                _write(path, job)
                threading.Thread(target=self._run, args=(path, job.copy(), base, wf, lease), daemon=True).start()
            except (RuntimeError, OSError):
                lease.close()
                self.active = None
                raise
            return job

    def _run(self, path, job, base, wf, lease):
        try:
            job.update(status="in_progress")
            _write(path, job)
            result = video.generate(base, wf, out_dir=path, emit=lambda event: None)
            result.replace(path / "content.mp4")
            job.update(status="completed", completed_at=int(time.time()), progress=100)
        except Exception as exc:
            job.update(status="failed", error={"code": "generation_failed", "message": str(exc)})
        finally:
            with self.lock:
                try:
                    _write(path, job)
                finally:
                    self.active = None
                    lease.close()

    def get(self, job_id):
        if not re.fullmatch(r"video_[0-9a-f]{32}", job_id):
            raise RequestError(404, "video not found")
        path = self.directory / job_id
        with self.lock:
            try:
                job = json.loads((path / "job.json").read_text())
            except FileNotFoundError:
                raise RequestError(404, "video not found") from None
            if job["status"] in ("queued", "in_progress") and self.active != job_id:
                job.update(status="failed", error={"code": "interrupted", "message": "video service restarted"})
        return job, path / "content.mp4"
