"""raytone-models: the user-facing CLI (and the panel's backend). Every command can answer in JSON.

    raytone-models models [--json]
    raytone-models instances [--json]
    raytone-models start REPO[@REVISION] --engine vllm --name SERVED [--image REPO@sha256:D] [--arg KEY[=VALUE]]... [--json]
    raytone-models stop ID
    raytone-models agents [--json]
    raytone-models agent connect|revert AGENT [--json]
    raytone-models workspace-stop --confirm                stop the local K3s cluster and containers
    raytone-models agent-web codesphere|hermes|openclaw      open that entry's web UI
    raytone-models use SERVED [--json]          the model agents get when they ask for "local"
    raytone-models hub search QUERY [--kind video|image|speech] [--json]
    raytone-models hub files REPO [--revision COMMIT] [--json]
    raytone-models download REPO[@COMMIT] [--variant NAME | --include PATTERN...] [--json]
    raytone-models downloads [--json]      raytone-models download-cancel ID
    raytone-models delete REPO[@COMMIT]    raytone-models hf-token set|clear   (token on stdin)
    raytone-models music [--model NAME] [--test] (request JSON on stdin, WAV on stdout)
    raytone-models stats [--gpu] [--media] [--json]  raytone-models engines [--json]
    raytone-models chat   (request JSON on stdin, JSON lines out)
    raytone-models video --prompt TEXT [--size 480p|768p] [--seconds N] [--seed N] [--steps 2|4|8 | --no-turbo]  (JSON lines out)
    raytone-models recipes [--json]
    raytone-models recipe apply|stop|fetch ID [--json]
    raytone-models scene start|stop ID [--json]
    raytone-models router [--port 8090]

Starting and stopping go through the privileged helper (pkexec), with the spec on stdin; the CLI
checks the spec first, so the helper sees only what it would accept anyway.
"""
import argparse
import dataclasses
import http.client
import json
import os
import pathlib
import re
import signal
import subprocess
import sys
import time
import urllib.request

from . import activity, updates, agents, delivery, downloads, engines, hf, live, media, ollama as ollama_mod, recipes, router, scenes, spec as spec_mod, store, video, workspace

HELPER = "/usr/lib/raytone-models/raytone-models-helper"
ENGINES_FILE = pathlib.Path(__file__).with_name("engines.json")
LOCAL_ENGINES_FILE = pathlib.Path("/etc/raytone-models/engines.json")
CONFIG_DIR = pathlib.Path(os.environ.get("XDG_CONFIG_HOME", pathlib.Path.home() / ".config")) / "raytone-models"
USER_RECIPES = pathlib.Path(os.environ.get("XDG_DATA_HOME", pathlib.Path.home() / ".local/share")) / "raytone-models/recipes"


def _run(argv, env):
    return subprocess.call(argv, env=env)


def elevate_argv(environ):
    """pkexec from the desktop session (polkit lets the local admin in); sudo for work over SSH."""
    how = environ.get("RAYTONE_MODELS_ELEVATE", "pkexec")
    if how == "pkexec":
        return ["pkexec", HELPER]
    if how == "sudo":
        return ["sudo", "-n", HELPER]
    raise SystemExit("RAYTONE_MODELS_ELEVATE is pkexec or sudo")


def _pkexec(args, stdin=None):
    r = subprocess.run([*elevate_argv(os.environ), *args], input=stdin, capture_output=True, text=True)
    if r.returncode:
        if args and args[0] == "stop-workspace" and r.returncode in (126, 127):
            raise SystemExit("K3s shutdown was not authorized.")
        raise SystemExit(r.stderr.strip() or f"helper failed ({r.returncode})")
    return json.loads(r.stdout or "{}")


def _probe(url):
    try:
        with urllib.request.urlopen(url, timeout=1.5) as r:
            return r.status == 200
    except OSError:
        return False


def _page(url):
    """The text of a small page on loopback, or None if nothing answers with 200."""
    try:
        with urllib.request.urlopen(url, timeout=1.5) as r:
            return r.read(65536).decode(errors="replace") if r.status == 200 else None
    except OSError:
        return None


def _engines(files=None):
    """The shipped engine images, with what scripts/build-engine built on this machine over them."""
    out = {}
    for f in files or (ENGINES_FILE, LOCAL_ENGINES_FILE):
        try:
            data = json.loads(pathlib.Path(f).read_text())
        except (OSError, ValueError):
            continue
        for name, e in data.items():
            if isinstance(e, dict):
                out[name] = {**out.get(name, {}), **e}
    return out


@dataclasses.dataclass
class Env:
    hf_home: pathlib.Path = None
    registry: pathlib.Path = router.DEFAULT_REGISTRY
    state: pathlib.Path = agents.STATE
    home: pathlib.Path = None
    engines: dict = None
    helper: object = _pkexec
    probe: object = _probe
    page: object = _page
    recipe_dirs: list = None
    allowed_signers: pathlib.Path = recipes.ALLOWED_SIGNERS
    run: object = _run
    hf_endpoint: str = None
    spawn: object = downloads._spawn
    downloads_dir: pathlib.Path = downloads.STATE
    config_dir: pathlib.Path = CONFIG_DIR
    counters: object = live.counters
    gpu: object = live.gpu
    meminfo: object = live.memory
    video_sizes: object = live.video_sizes
    ollama: object = None
    execvpe: object = os.execvpe
    videos_dir: pathlib.Path = video.OUT_DIR
    video_poll: float = 1.0
    web_poll: float = 0.5
    current: pathlib.Path = router.CURRENT

    def __post_init__(self):
        self.hf_home = pathlib.Path(self.hf_home or store.home())
        self.home = pathlib.Path(self.home or pathlib.Path.home())
        if self.engines is None:
            self.engines = _engines()
        if self.recipe_dirs is None:
            self.recipe_dirs = recipes.default_dirs(USER_RECIPES)
        if self.ollama is None:
            self.ollama = ollama_mod.Ollama()
        if self.hf_endpoint is None:
            self.hf_endpoint = os.environ.get("HF_ENDPOINT") or hf.DEFAULT_ENDPOINT

    def token(self):
        try:
            return (pathlib.Path(self.config_dir) / "hf-token").read_text().strip() or None
        except OSError:
            return None

    def hub(self):
        return hf.Hub(endpoint=self.hf_endpoint, token=self.token())


def _value(text):
    if text is None:
        return True
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    if re.fullmatch(r"-?\d+\.\d*", text):
        return float(text)
    if text.startswith("{"):
        return json.loads(text)
    return text


def _registered(env):
    out = []
    for f in sorted(pathlib.Path(env.registry).glob("*.json")):
        try:
            out.append(json.loads(f.read_text()))
        except (OSError, ValueError):
            pass
    return out


def _role(d):
    """What a registered instance is for. An entry carrying no role was started by `start` without
    --role, or written before the field existed, and then its engine is all there is to go on:
    comfyui keeps meaning video, because that is the only thing it could have meant before image
    was a role. Every caller asks here, so the CLI and the app cannot drift into two defaults."""
    return d.get("role") or ("video" if d.get("engine") == "comfyui" else "")


def _instances(env):
    out = []
    for d in _registered(env):
        port = d.get("port")
        out.append({"id": d.get("id"), "served_name": d.get("served_name"), "engine": d.get("engine"), "port": port,
                    "snapshot": d.get("model"),
                    "role": _role(d),
                    "chat": engines.serves_chat(d.get("engine"), d.get("role")),
                    "context": next((a[k] for a in [d.get("args") or {}]
                                     for k in ("max-model-len", "context-length", "ctx-size") if k in a), None),
                    "ready": bool(port) and env.probe(f"http://127.0.0.1:{port}{engines.health_path(d.get('engine'))}")})
    names = {o["served_name"] for o in out}          # an instance wins over an Ollama model, as in the router
    out += [o for o in _ollama_instances(env) if o["served_name"] not in names]
    now = router.current_model({o["served_name"] for o in out if o["chat"]}, env.registry, spec_mod.INSTANCE_PORTS, env.current)
    for o in out:
        o["current"] = o["served_name"] == now
        if o["role"] == "video" and o["ready"] and o["engine"] == "comfyui":
            try:
                o["accelerated_steps"] = video.accelerated_steps(f"http://127.0.0.1:{o['port']}")
            except video.VideoError:
                o["accelerated_steps"] = []
    return out


def _set_current(env, name):
    """The model the router's fixed name (local) goes to, until another is started or chosen."""
    agents._atomic_write(env.current, (name + "\n").encode(), 0o644)    # a temporary file of its own


def cmd_use(a, env):
    if a.name not in {i["served_name"] for i in _instances(env) if i["chat"]}:
        raise SystemExit(f"{a.name} is not a running chat model")
    _set_current(env, a.name)
    return {"current": a.name}


def _ollama_instances(env):
    # Ollama is its own service: the models it holds in memory are running instances
    return [{"id": f"ollama:{m['name']}", "served_name": m["name"], "engine": "ollama", "port": ollama_mod.PORT,
             "role": "", "chat": True, "context": m["context"], "ready": True} for m in env.ollama.running()]


def _find_model(env, ref):
    repo, _, rev = ref.partition("@")
    found = [m for m in store.list_models(env.hf_home) if m.repo == repo and (not rev or m.revision.startswith(rev))]
    if not found:
        raise SystemExit(f"{ref} is not in the store")
    if len(found) > 1:
        raise SystemExit(f"{repo} has several revisions here; name one with @REVISION")
    return found[0]


def _free_port(env):
    used = {d.get("port") for d in _registered(env)}
    return next(p for p in spec_mod.INSTANCE_PORTS if p not in used)


def cmd_start(a, env):
    m = _find_model(env, a.model)
    image = a.image or (env.engines.get(a.engine) or {}).get("image")
    if not image:
        raise SystemExit(f"no image configured for {a.engine}")
    args = {}
    for item in a.arg or []:
        k, eq, v = item.partition("=")
        args[k] = _value(v if eq else None)
    data = {"id": re.sub(r"[^a-z0-9-]+", "-", a.name.lower()).strip("-")[:64], "engine": a.engine, "image": image,
            "model": m.snapshot, "served_name": a.name, "port": a.port or _free_port(env), "args": args, "env": {},
            "memory_gib": a.memory_gib, "role": a.role}
    try:
        s = spec_mod.load(data)
    except spec_mod.SpecError as e:
        raise SystemExit(f"refused: {e}") from None
    out = env.helper(["start"], stdin=s.to_json())
    if engines.serves_chat(s.engine, s.role):
        _set_current(env, s.served_name)
    return out


def cmd_agent_exec(a, env):
    """Start an agent that reads its endpoint from the environment, with the variables connect wrote."""
    ad = agents.get(a.agent, home=env.home, state=env.state)
    if not isinstance(ad, agents.EnvAdapter):
        raise SystemExit(f"{a.agent} keeps its settings in its own files: start it as usual")
    variables = ad.env()
    if not variables:
        raise SystemExit(f"{a.agent} is not connected: raytone-models agent connect {a.agent}")
    env.execvpe(ad.command, [ad.command, *a.rest], {**os.environ, **variables})


HERMES_WEB = "http://127.0.0.1:9119/"


def cmd_agent_web(a, env):
    """Start the local services needed by this web entry and hand off to Omarchy."""
    if a.agent == "codesphere":
        if workspace.NODE_UNIT.is_file():
            workspace.ensure_ready(env.helper)
        # Other installations can have an externally managed workspace. Preserve
        # browser handoff there even when our anonymous probe cannot log in.
        elif env.page(workspace.URL) is None:
            print(f"nothing answered on {workspace.URL}; opening it anyway. If the browser shows a "
                  "certificate date error, this machine's clock is wrong (check: timedatectl).",
                  file=sys.stderr, flush=True)
        return env.execvpe("omarchy-launch-webapp", ["omarchy-launch-webapp", workspace.URL], dict(os.environ))
    if a.agent == "openclaw":
        return env.execvpe("omarchy-launch-openclaw", ["omarchy-launch-openclaw"], dict(os.environ))
    if a.agent != "hermes":
        raise SystemExit(f"{a.agent} has no web UI of its own: use Launch")
    def hermes():
        # something else on 9119 is not Hermes's dashboard: never open it as one
        text = env.page(HERMES_WEB)
        if text is not None and "<title>Hermes Agent" not in text:
            raise SystemExit(f"another service answers on {HERMES_WEB}; Hermes's dashboard needs that port")
        return text is not None

    if not hermes():
        env.run(["systemd-run", "--user", "--collect", "--unit=raytone-hermes-dashboard",
                 f"--setenv=PATH={os.environ.get('PATH', '')}", "hermes", "dashboard", "--no-open", "--skip-build",
                 "--host", "127.0.0.1", "--port", "9119"], dict(os.environ))
        for _ in range(60):
            if hermes():
                break
            time.sleep(env.web_poll)
        else:
            raise SystemExit("Hermes's dashboard did not come up: journalctl --user -u raytone-hermes-dashboard")
    return env.execvpe("omarchy-launch-webapp", ["omarchy-launch-webapp", HERMES_WEB], dict(os.environ))


def cmd_agent(a, env):
    ad = agents.get(a.agent, home=env.home, state=env.state)
    if a.action == "revert":
        ad.revert()
        return ad.status()
    # one fixed name: the router sends it to whatever model runs, so nothing here depends on one
    ad.connect()
    return ad.status()


def _recipes(env):
    return recipes.available(env.recipe_dirs, env.allowed_signers)


def _recipe(env, rid):
    good, bad = _recipes(env)
    for r in good:
        if r.id == rid:
            return r
    why = next((b["error"] for b in bad if pathlib.Path(b["file"]).stem == rid), "no such recipe")
    raise SystemExit(f"recipe {rid}: {why}")


def _matching(r, env):
    """The recipe's components that run exactly as the recipe says, and those whose name another
    instance serves: {served_name: instance id}, [served_name]."""
    want = recipes.expected(r, env.hf_home, images=env.engines)
    matching, conflicts = {}, []
    for d in _registered(env):
        name = d.get("served_name")
        if name not in {c.served_name for c in r.components}:
            continue
        if name in want and (d.get("image"), d.get("model"), d.get("args") or {}, d.get("env") or {},
                             d.get("memory_gib")) == want[name]:
            matching[name] = d.get("id")
        else:
            conflicts.append(name)
    return matching, sorted(set(conflicts))


def cmd_recipes(env):
    good, bad = _recipes(env)
    out = []
    for r in good:
        st = recipes.status(r, env.hf_home)
        matching, conflicts = _matching(r, env)
        st["running"] = len(matching) == len(r.components)
        st["conflicts"] = conflicts
        st["description"] = r.description
        for part, component in zip(st["components"], r.components):
            part["engine"] = component.engine
        out.append(st)
    return {"recipes": out, "refused": bad, "scenes": scenes.catalog(good, out)}


def cmd_scene(a, env):
    # The same session lock protects requests, scene changes and package replacement.
    with activity.acquire(update=True):
        signed = {r.id: r for r in _recipes(env)[0]}
        ids = scenes.PROFILES[a.id][2]
        if a.action == "stop":
            targets = []
            for rid in ids:
                r = signed.get(rid)
                if not r or len(r.components) != 1:
                    raise SystemExit(f"Unavailable scene recipe: {rid}")
                match, conflicts = _matching(r, env)
                if conflicts or len(match) != 1:
                    raise SystemExit("Scene changed. Check Running.")
                targets.extend(match.values())
            return [env.helper(["stop", iid]) for iid in reversed(targets)]
        if _registered(env):
            raise SystemExit("Stop the running models before starting another scene.")
        specs = scenes.plan(a.id, signed, env)
        scenes.start(specs, env)
        for s in specs:
            if engines.serves_chat(s.engine, s.role):
                _set_current(env, s.served_name)
                break
        return {"ready": [s.id for s in specs]}


def cmd_recipe(a, env):
    r = _recipe(env, a.id)
    if a.action == "apply":
        used = {d.get("port") for d in _registered(env)}
        try:
            specs = recipes.specs(r, env.hf_home, used_ports=used, images=env.engines)
        except recipes.RecipeError as e:
            raise SystemExit(str(e)) from None
        # every component checked before any starts: an id another served name uses is not ours to replace
        by_id = {d.get("id"): d.get("served_name") for d in _registered(env)}
        for s in specs:
            other = by_id.get(s.id)
            if other is not None and other != s.served_name:
                raise SystemExit(f"instance {s.id} serves {other}, not {s.served_name}; stop it first")
        out = [env.helper(["start"], stdin=s.to_json()) for s in specs]
        chat = [s.served_name for s in specs if engines.serves_chat(s.engine, s.role)]
        if chat:
            _set_current(env, chat[0])
        return out
    if a.action == "stop":
        # only the instances that run as this recipe; another instance with the same name stays
        matching, _ = _matching(r, env)
        return [env.helper(["stop", iid]) for iid in matching.values()]
    hf_env = dict(os.environ, HF_HOME=str(env.hf_home), HF_HUB_DISABLE_TELEMETRY="1")
    for cmd in recipes.fetch_commands(r):
        if env.run(cmd, hf_env):
            raise SystemExit(f"download failed: {' '.join(cmd[:3])}")
    return recipes.status(r, env.hf_home)


def cmd_hub(a, env):
    try:
        if a.action == "search":
            return env.hub().search(a.query, kind=a.kind)
        sha, files = env.hub().files(a.query, a.revision)
        return {"repo": a.query, "revision": sha, "files": files, "variants": hf.variants(files)}
    except hf.HubError as e:
        raise SystemExit(str(e)) from None


def cmd_download(a, env):
    repo, _, rev = a.repo.partition("@")
    try:
        sha, files = env.hub().files(repo, rev or None)
    except hf.HubError as e:
        raise SystemExit(str(e)) from None
    include = list(a.include or [])
    if a.variant:
        v = next((v for v in hf.variants(files) if v["name"] == a.variant), None)
        if v is None:
            raise SystemExit(f"{repo} has no variant {a.variant}")
        include = v["include"]
    try:
        return downloads.start(repo, sha, files, include=include, hf_home=env.hf_home, token=env.token(),
                               state_dir=env.downloads_dir, spawn=env.spawn)
    except downloads.DownloadError as e:
        raise SystemExit(str(e)) from None


def cmd_delete(a, env):
    """The whole repo, or with @COMMIT that revision only (what the app confirms)."""
    repo, _, rev = a.repo.partition("@")
    if rev and not re.fullmatch(r"[0-9a-f]{40}", rev):
        raise SystemExit("a revision to delete is a full 40-hex commit")
    root = "models--" + repo.replace("/", "--")
    if rev and not (pathlib.Path(env.hf_home) / "hub" / root / "snapshots" / rev).is_dir():
        # hf cache rm SHA looks the commit up across the whole cache: it must be this repo's
        raise SystemExit(f"{repo} has no revision {rev} in the store")
    users = [d.get("served_name") for d in _registered(env)
             if (str(d.get("model", "")).endswith(f"/snapshots/{rev}") if rev
                 else str(d.get("model", "")).startswith(root + "/"))]
    if users:
        raise SystemExit(f"{a.repo} is in use by {', '.join(users)}; stop it first")
    hf_env = dict(os.environ, HF_HOME=str(env.hf_home))
    if env.run(["hf", "cache", "rm", rev or f"model/{repo}", "-y"], hf_env):
        raise SystemExit(f"could not delete {a.repo}")
    return {"deleted": a.repo}


def cmd_token(a, env):
    path = pathlib.Path(env.config_dir) / "hf-token"
    if a.action == "clear":
        path.unlink(missing_ok=True)
        return {"token": False}
    token = sys.stdin.readline().strip()
    if not token:
        raise SystemExit("no token on stdin")
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(token + "\n")
    os.chmod(path, 0o600)
    return {"token": True}


def cmd_video(a, env):
    """JSON lines, like chat: {"state"}..., then {"done": PATH, "seconds"} or {"error"}."""
    def emit(obj):
        print(json.dumps(obj), flush=True)
    # ComfyUI serves video and stills both: with the image role, Z-Image Turbo runs on this same
    # engine, so the engine alone no longer says what an instance is for -- without this, `video`
    # would hand a prompt to a text-to-image model, and with both running would refuse as
    # "several video models" when only one of them is one. An entry carrying no role (started by
    # `start` rather than a recipe, or written before the field existed) still has nothing but its
    # engine to go on, so it keeps counting as a video instance.
    found = [d for d in _registered(env) if d.get("engine") == "comfyui" and isinstance(d.get("port"), int)
             and _role(d) == "video"
             and (a.model is None or d.get("served_name") == a.model)]
    if len(found) != 1:
        emit({"error": "no video model is running; start one on Recipes" if not found
              else "several video models are running; name one with --model"})
        return 1
    if a.size not in env.video_sizes():
        emit({"error": f"{a.size} runs this machine too hot with its current fan curve (raytone-thor-omarchy sets one that allows it)"})
        return 1
    # the app's Stop sends SIGTERM: the job is then taken off ComfyUI as well
    stopped = []
    previous = signal.signal(signal.SIGTERM, lambda *_: stopped.append(True))
    try:
        base = f"http://127.0.0.1:{found[0]['port']}"
        steps = a.steps
        if a.no_turbo:
            turbo = False
        else:
            available = video.accelerated_steps(base)
            if not available:
                raise video.VideoError("No acceleration weights are available for this model.")
            if steps is None:
                steps = available[0]
            if steps not in available:
                raise video.VideoError("The selected mode is no longer available. Choose an available mode and retry.")
            turbo = True if steps == 8 else None
        wf = video.workflow(a.prompt, size=a.size, seconds=a.seconds, seed=a.seed,
                            turbo=turbo, steps=steps if turbo is None else None)
        video.generate(base, wf, env.videos_dir, poll=env.video_poll, emit=emit,
                       stop=lambda: bool(stopped))
    except video.VideoError as e:
        emit({"error": str(e)})
        return 1
    finally:
        signal.signal(signal.SIGTERM, previous)
    return 0


def cmd_music(a, env):
    models = [d for d in _registered(env) if d.get("engine") == "acestep"
               and d.get("port") in spec_mod.INSTANCE_PORTS and (not a.model or d.get("served_name") == a.model)]
    if len(models) != 1:
        raise SystemExit("Select one running ACE-Step instance with --model.")
    if not a.test and sys.stdout.isatty():
        raise SystemExit("Redirect music output to a WAV file.")
    d = models[0]
    try:
        if a.test:
            with activity.acquire(), open(os.devnull, "wb") as sink:
                media.music(d["port"], d["served_name"],
                            {"prompt": "short soft piano chord, instrumental", "duration": 2, "seed": 42}, sink)
            return
        request = live.read_request()
        if not isinstance(request, dict) or not isinstance(request.get("prompt"), str):
            raise ValueError("expected a music request JSON object with a prompt")
        with activity.acquire():
            media.music(d["port"], d["served_name"], request, sys.stdout.buffer)
    except (ValueError, OSError, http.client.HTTPException, activity.BusyError) as exc:
        raise SystemExit(str(exc)) from None


def cmd_stats(env, *, gpu=False, include_media=False):
    out = []
    for d in _registered(env):
        if isinstance(d.get("port"), int):
            counters = None
            if engines.serves_chat(d.get("engine"), d.get("role")):
                counters = env.counters(f"http://127.0.0.1:{d['port']}/metrics")
            row = {"id": d.get("id"), "served_name": d.get("served_name"), "counters": counters}
            if include_media and d.get("engine") == "comfyui":
                row["media"] = media.video_queue(d["port"])
            elif include_media and d.get("engine") == "acestep":
                row["media"] = media.music_status(d["port"], d.get("served_name"))
            out.append(row)
    result = {"time": time.time(), "memory": env.meminfo(), "instances": out, "video_sizes": env.video_sizes()}
    if gpu:
        result["gpu"] = env.gpu()
    return result


def cmd_ollama(a, env):
    try:
        if a.action == "models":
            _print(env.ollama.models(), a.json)
        elif a.action == "pull":
            env.ollama.pull(a.name, emit=lambda o: print(json.dumps(o), flush=True))
        else:
            {"run": env.ollama.load, "stop": env.ollama.unload, "delete": env.ollama.delete}[a.action](a.name)
            if a.action == "run":
                # Ollama serves a name without a tag as NAME:latest, and the router matches exactly
                _set_current(env, a.name if ":" in a.name else a.name + ":latest")
            _print({a.action: a.name}, a.json)
    except ollama_mod.OllamaError as e:
        print(json.dumps({"error": str(e)}), flush=True)
        return 1
    return 0


def cmd_engines(env):
    if env.recipe_dirs == [delivery.DIRECTORY]:
        # The same runtime can have several builds (vLLM), or serve four roles (scene-cpu).
        signed, _ = _recipes(env)
        names = {c.image.removesuffix("@local").removeprefix("raytone/")
                 for r in signed for c in r.components}
        rows = []
        for name in sorted(names):
            entry = env.engines.get(name, {})
            image = entry.get("image")
            rows.append({"engine": name, "image": image, "tag": entry.get("tag"),
                         "checked": entry.get("checked"), "configured": bool(image)})
        return rows
    names = sorted(set(spec_mod.ENGINES) | {"sglang", "llamacpp", "ollama", "comfyui"})
    rows = []
    for name in names:
        if name == "ollama":
            version = env.ollama.version()
            rows.append({"engine": "ollama", "image": "system service (ollama.service)" if version else None,
                         "tag": version, "checked": None, "configured": version is not None})
            continue
        e = env.engines.get(name) or {}
        rows.append({"engine": name, "image": e.get("image"), "tag": e.get("tag"), "checked": e.get("checked"),
                     "configured": bool(e.get("image")) and name in spec_mod.ENGINES})
    return rows


def parse(argv):
    p = argparse.ArgumentParser(prog="raytone-models")
    sub = p.add_subparsers(dest="command", required=True)
    for name in ("models", "instances", "agents"):
        sub.add_parser(name).add_argument("--json", action="store_true")
    update = sub.add_parser("update").add_subparsers(dest="action", required=True)
    update.add_parser("current", help="read the installed package version").add_argument("--json", action="store_true")
    for action in ("check", "install"):
        command = update.add_parser(action)
        command.add_argument("--automatic", action="store_true", help="exclude alpha releases")
        if action == "install":
            command.add_argument("version")
            command.add_argument("--desktop", action="store_true", help="authorize in a desktop terminal")
        command.add_argument("--json", action="store_true")
    s = sub.add_parser("start")
    s.add_argument("model")
    s.add_argument("--engine", required=True, choices=sorted(spec_mod.ENGINES))
    s.add_argument("--name", required=True)
    s.add_argument("--port", type=int)
    s.add_argument("--image", help="another image of the engine, pinned by digest (default: the configured one)")
    s.add_argument("--memory-gib", type=int, help="a hard memory limit for the container")
    # Without this, nothing started by hand could say what it was for, and an engine that serves
    # more than one kind of thing -- comfyui serves video and stills -- would be picked for the
    # wrong one. A recipe says it per component; this is the same field, said by hand.
    s.add_argument("--role", default="", choices=sorted(recipes.ROLES),
                   help="what this instance is for (default: inferred from the engine)")
    s.add_argument("--arg", action="append")
    s.add_argument("--json", action="store_true")
    st = sub.add_parser("stop")
    st.add_argument("id")
    st.add_argument("--json", action="store_true")
    ag = sub.add_parser("agent")
    ag.add_argument("action", choices=["connect", "revert"])
    ag.add_argument("agent")
    ag.add_argument("--json", action="store_true")
    u = sub.add_parser("use")
    u.add_argument("name")
    u.add_argument("--json", action="store_true")
    # its own command: everything after the agent's name is the agent's
    sub.add_parser("workspace-stop").add_argument("--confirm", action="store_true", required=True)
    aw = sub.add_parser("agent-web")
    aw.add_argument("agent")
    ax = sub.add_parser("agent-exec")
    ax.add_argument("agent")
    ax.add_argument("rest", nargs=argparse.REMAINDER)
    hb = sub.add_parser("hub")
    hb.add_argument("action", choices=["search", "files"])
    hb.add_argument("query")
    hb.add_argument("--kind", choices=sorted(hf.KINDS))
    hb.add_argument("--revision")
    hb.add_argument("--json", action="store_true")
    dl = sub.add_parser("download")
    dl.add_argument("repo")
    dl.add_argument("--variant")
    dl.add_argument("--include", action="append")
    dl.add_argument("--json", action="store_true")
    sub.add_parser("downloads").add_argument("--json", action="store_true")
    dc = sub.add_parser("download-cancel")
    dc.add_argument("id")
    dc.add_argument("--json", action="store_true")
    de = sub.add_parser("delete")
    de.add_argument("repo")
    de.add_argument("--json", action="store_true")
    tk = sub.add_parser("hf-token")
    tk.add_argument("action", choices=["set", "clear"])
    tk.add_argument("--json", action="store_true")
    music = sub.add_parser("music")
    music.add_argument("--model")
    music.add_argument("--test", action="store_true", help="time a two-second piano sample and discard the audio")
    stats = sub.add_parser("stats")
    stats.add_argument("--media", action="store_true", help="include ComfyUI queue and ACE-Step status")
    stats.add_argument("--json", action="store_true")
    stats.add_argument("--gpu", action="store_true", help="include GPU 0 utilization, temperature and power")
    sub.add_parser("engines").add_argument("--json", action="store_true")
    sub.add_parser("chat")
    ol = sub.add_parser("ollama")
    ol.add_argument("action", choices=["models", "run", "stop", "pull", "delete"])
    ol.add_argument("name", nargs="?")
    ol.add_argument("--json", action="store_true")
    v = sub.add_parser("video")
    v.add_argument("--prompt", required=True)
    v.add_argument("--model", help="the served name of a ComfyUI instance (the only one when omitted)")
    v.add_argument("--size", default="480p", choices=sorted(video.SIZES))
    v.add_argument("--seconds", type=float, default=5)
    v.add_argument("--seed", type=int, default=0)
    mode = v.add_mutually_exclusive_group()
    mode.add_argument("--steps", type=int, choices=(2, 4, 8), help="accelerated steps (default: fastest supported)")
    mode.add_argument("--no-turbo", action="store_true", help="use the legacy 20-step workflow")
    sub.add_parser("recipes").add_argument("--json", action="store_true")
    sc = sub.add_parser("scene")
    sc.add_argument("action", choices=["start", "stop"])
    sc.add_argument("id", choices=scenes.PROFILES)
    sc.add_argument("--json", action="store_true")
    rc = sub.add_parser("recipe")
    rc.add_argument("action", choices=["apply", "stop", "fetch"])
    rc.add_argument("id")
    rc.add_argument("--json", action="store_true")
    r = sub.add_parser("router")
    r.add_argument("--port", type=int, default=router.DEFAULT_PORT)
    return p.parse_args(argv)


def _print(obj, as_json):
    if as_json:
        print(json.dumps(obj, indent=None, default=str))
    elif isinstance(obj, list):
        for row in obj:
            print("  ".join(f"{v}" for v in row.values()))
    else:
        print(obj)


def _models(env):
    """Local models; each carries the download that brought it in, if any. A variant download is
    complete for what was asked even while the revision's full manifest is not, and so is a recipe
    that takes only some of a repo's files (MiniMax H3: 88 of about 500 GB)."""
    rank = {"running": 0, "done": 1}
    rows = downloads.listing(hf_home=env.hf_home, state_dir=env.downloads_dir)
    out, pending = [], []
    for m in store.list_models(env.hf_home):
        d = m.to_dict()
        # The offline FP8 revision has no signed recipe. Its device image must
        # not be inferred from the similarly named NVFP4 recipe.
        if (m.repo, m.revision) == ("Qwen/Qwen3.6-35B-A3B-FP8", "302f9ec5dc799cce67f322444e5ffab964b5a45a"):
            d["local_vllm_image"] = env.engines.get("vllm-inkling2", {}).get("image")
        mine = [r for r in rows if r["repo"] == m.repo and r["revision"] == m.revision]
        mine.sort(key=lambda r: rank.get(r["state"], 2))
        if mine:
            d["download"] = mine[0]
        if not m.complete and d.get("download", {}).get("state") not in ("running", "done"):
            pending.append((m, d))      # a failed or cancelled download does not hide a recipe's files
        out.append(d)
    if pending:                          # recipes are read (and verified) only when needed
        try:
            wanted = [(r.id, c) for r in _recipes(env)[0] for c in r.components if c.include]
        except OSError:
            wanted = []
        for m, d in pending:
            for rid, c in wanted:
                if c.repo == m.repo and c.revision == m.revision and recipes._complete(m, c.include):
                    d["download"] = {"state": "done", "include": list(c.include), "recipe": rid}
                    break
    return out

def main(argv=None, env=None):
    a = parse(sys.argv[1:] if argv is None else argv)
    env = env or Env()
    try:
        if a.command == "update":
            try:
                if a.action == "current":
                    result = {"current": updates.installed()}
                elif a.action == "check":
                    result = updates.check(a.automatic)
                else:
                    result = updates.apply(a.version, a.desktop, a.automatic)
            except activity.BusyError as exc:
                _print({"status": "busy", "error": str(exc)}, a.json)
                return 1
            except updates.ERRORS as exc:
                _print({"status": "error", "error": str(exc)}, a.json)
                return 1
            _print(result, a.json)
        elif a.command == "models":
            _print(_models(env), a.json)
        elif a.command == "instances":
            _print(_instances(env), a.json)
        elif a.command == "agents":
            rows = agents.catalog()
            for r in rows:
                # Older apps also need a boolean connected field on web-only entries.
                if r["id"] == "codesphere" and workspace.NODE_UNIT.is_file():
                    r["workspace_state"] = workspace.status()
                r["connected"] = (agents.get(r["id"], home=env.home, state=env.state).status()["connected"]
                                  if r["connectable"] else False)
            _print(rows, a.json)
        elif a.command == "start":
            _print(cmd_start(a, env), a.json)
        elif a.command == "stop" and a.id.startswith("ollama:"):
            try:
                env.ollama.unload(a.id[len("ollama:"):])
            except ollama_mod.OllamaError as e:
                print(json.dumps({"error": str(e)}), flush=True)
                return 1
            _print({"stopped": a.id}, a.json)
        elif a.command == "stop":
            _print(env.helper(["stop", a.id]), a.json)
        elif a.command == "ollama":
            return cmd_ollama(a, env)
        elif a.command == "use":
            _print(cmd_use(a, env), a.json)
        elif a.command == "agent-exec":
            return cmd_agent_exec(a, env)
        elif a.command == "workspace-stop":
            if not workspace.NODE_UNIT.is_file():
                raise SystemExit("RaytoneOS workspace is not installed")
            try:
                env.helper(["stop-workspace", "--confirm"])
            except OSError as exc:
                raise SystemExit(f"Cannot run the workspace helper: {exc}") from None
            except SystemExit as exc:
                # pkexec returns the helper's JSON on stderr. Keep the reason
                # on one line so that the desktop can translate the exact failure.
                detail = str(exc).strip()
                try:
                    payload = json.loads(detail.splitlines()[-1])
                except (ValueError, IndexError):
                    payload = None
                if isinstance(payload, dict) and payload.get("error"):
                    detail = str(payload["error"])
                reason = " ".join(detail.splitlines())[:512]
                raise SystemExit(reason or "Could not stop k3s.service. Check the helper log.") from None
        elif a.command == "agent-web":
            cmd_agent_web(a, env)
        elif a.command == "agent":
            _print(cmd_agent(a, env), a.json)
        elif a.command == "hub":
            _print(cmd_hub(a, env), a.json)
        elif a.command == "download":
            _print(cmd_download(a, env), a.json)
        elif a.command == "downloads":
            _print(downloads.listing(hf_home=env.hf_home, state_dir=env.downloads_dir), a.json)
        elif a.command == "download-cancel":
            try:
                downloads.cancel(a.id, hf_home=env.hf_home, state_dir=env.downloads_dir)
            except downloads.DownloadError as e:
                raise SystemExit(str(e)) from None
            _print({"cancelled": a.id}, a.json)
        elif a.command == "delete":
            _print(cmd_delete(a, env), a.json)
        elif a.command == "hf-token":
            _print(cmd_token(a, env), a.json)
        elif a.command == "music":
            cmd_music(a, env)
        elif a.command == "stats":
            _print(cmd_stats(env, gpu=a.gpu, include_media=a.media), a.json)
        elif a.command == "engines":
            _print(cmd_engines(env), a.json)
        elif a.command == "chat":
            return live.chat(f"http://127.0.0.1:{router.DEFAULT_PORT}", live.read_request())
        elif a.command == "video":
            try:
                with activity.acquire():
                    return cmd_video(a, env)
            except activity.BusyError as exc:
                _print({"error": str(exc)}, True)
                return 1
        elif a.command == "recipes":
            _print(cmd_recipes(env), a.json)
        elif a.command == "scene":
            try:
                _print(cmd_scene(a, env), a.json)
            except (activity.BusyError, OSError, recipes.RecipeError, spec_mod.SpecError) as exc:
                raise SystemExit(str(exc)) from None
        elif a.command == "recipe":
            _print(cmd_recipe(a, env), a.json)
        elif a.command == "router":
            srv = router.make_server("127.0.0.1", a.port)
            srv.serve_forever()
    except agents.AgentError as e:
        print(f"raytone-models: {e}", file=sys.stderr)
        return 1
    except SystemExit as e:
        if isinstance(e.code, str):
            print(f"raytone-models: {e.code}", file=sys.stderr)
            return 1
        raise
    return 0
