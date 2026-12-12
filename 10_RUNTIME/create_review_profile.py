"""Create a fresh local research profile outside this checkout. Never replace one."""
import json
import os
import re
import secrets
import shlex
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

root = Path(__file__).resolve().parents[1]
plugin = root / "10_RUNTIME/typescript"
runtime = root / "10_RUNTIME/python/bin/safeautonomy-runtime-v3"
if not (plugin / "dist/index.js").is_file() or not os.access(runtime, os.X_OK):
    raise SystemExit("Build the plugin and check the runtime executable first.")
# Pin the interpreter used for profile creation. A detached Gateway or launchd
# service may otherwise resolve /usr/bin/python3 instead of Homebrew Python.
if sys.version_info < (3, 10):
    raise SystemExit("SafeAutonomy requires Python 3.10 or newer (3.14.7 verified).")
python_executable = Path(sys.executable)
if not python_executable.is_absolute() or not os.access(python_executable, os.X_OK):
    raise SystemExit("Unable to resolve an executable absolute Python interpreter.")
try:
    probe = subprocess.run([str(runtime), "route-contract", "--authority-root", str(root),
        "--request-json", '{"kind":"bootstrap","route":"core"}'],
        env={**os.environ, "SAFEAUTONOMY_PYTHON": str(python_executable),
             "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True, text=True, timeout=15, check=True)
    check = json.loads(probe.stdout)
    if (check.get("status") != "ok" or check.get("content_status") != "verified_canonical_sections"
        or check.get("result", {}).get("route") != "core"
        or len(check.get("result", {}).get("sections", [])) != 7):
        raise ValueError("canonical core delivery not verified")
except (subprocess.SubprocessError, ValueError, OSError) as exc:
    raise SystemExit(f"Python runtime preflight failed; profile not created: {type(exc).__name__}") from exc
profile = os.getenv("SA_PROFILE", "safeautonomy-runtime")
if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", profile):
    raise SystemExit("SA_PROFILE must contain lowercase letters, digits or hyphens.")
port = int(os.getenv("SA_PORT", "23989"))
if not 1024 <= port <= 65535:
    raise SystemExit("SA_PORT must be between 1024 and 65535.")

# Connection metadata is separate from the unchanged Safe Autonomy wiring.
# This helper does not discover providers, sign in or make model requests.
recipe_path = os.environ.get("SA_MODEL_CONFIG")
if recipe_path:
    recipe = json.loads(Path(recipe_path).expanduser().read_text())
    if not isinstance(recipe, dict) or set(recipe) - {"model", "providerPlugins", "providers"}:
        raise SystemExit("Model config accepts only model, providerPlugins and providers.")
    primary = recipe.get("model", "")
    provider_plugins = recipe.get("providerPlugins", [])
    providers = recipe.get("providers", {})
    if not isinstance(primary, str) or not re.fullmatch(r"[^/\s]+/\S+", primary):
        raise SystemExit("model must be an exact provider/model reference.")
    if not isinstance(provider_plugins, list) or not provider_plugins or any(
        not isinstance(x, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", x)
        for x in provider_plugins
    ):
        raise SystemExit("providerPlugins must list installed provider plugin IDs.")
    if not isinstance(providers, dict) or any(not isinstance(v, dict) for v in providers.values()):
        raise SystemExit("providers must be an OpenClaw models.providers object.")
else:
    # Backward-compatible convenience path for a native loopback Ollama model.
    endpoint = os.getenv("SA_OLLAMA_URL", "http://127.0.0.1:11434")
    if urlparse(endpoint).hostname not in ("127.0.0.1", "localhost", "::1") or urlparse(endpoint).scheme != "http" or "@" in endpoint:
        raise SystemExit("Use a local Ollama HTTP endpoint without credentials.")
    model = os.environ.get("SA_MODEL", "").strip()
    if not model or any(c.isspace() for c in model):
        raise SystemExit("Set SA_MODEL_CONFIG, or SA_MODEL for a local Ollama model.")
    window = int(os.getenv("SA_CONTEXT", "128000"))
    max_tokens = int(os.getenv("SA_MAX_TOKENS", "8192"))
    if not 0 < max_tokens <= window:
        raise SystemExit("Require 0 < SA_MAX_TOKENS <= SA_CONTEXT.")
    primary = "local-review/" + model
    provider_plugins = ["ollama"]
    providers = {"local-review": {"api":"ollama", "baseUrl":endpoint, "apiKey":"ollama-local",
        "models":[{"id":model,"name":model,"input":["text"],"contextWindow":window,
                   "maxTokens":max_tokens,"params":{"num_ctx":window}}]}}
tools = {"profile":"full", "allow":["safeautonomy_read","safeautonomy_files","safeautonomy_context","safeautonomy_normative_claim"],
         "deny":["read","write","edit","apply_patch","exec","process","browser","nodes","cron","gateway","sessions_spawn","sessions_send","safeautonomy_execute","safeautonomy_failure_resolution","safeautonomy_session_status","safeautonomy_listener_owner","safeautonomy_proc_info","safeautonomy_http_probe","safeautonomy_web_search"]}
config = {
    "gateway":{"mode":"local","bind":"loopback","port":port,"auth":{"mode":"token","token":secrets.token_urlsafe(32)}},
    "models":{"providers":providers},
    "agents":{"defaults":{"workspace":str(root),"skipBootstrap":True,"model":{"primary":primary},"timeoutSeconds":600,"maxConcurrent":1,"modelPolicy":{"allow":[primary]}},
              "entries":{"main":{"workspace":str(root),"tools":tools}}},
    "tools":{**tools,"toolSearch":False,"elevated":{"enabled":False}},
    "plugins":{"allow":list(dict.fromkeys([*provider_plugins,"safeautonomy-runtime"])),"load":{"paths":[str(plugin)]},
      "entries":{"safeautonomy-runtime":{"enabled":True,"hooks":{"allowConversationAccess":True,"allowPromptInjection":True},
        "config":{"runtimePath":str(runtime),"authorityRoot":str(root),"allowedHosts":[],"executionPlans":[],
                  "approvedCandidateRegistryRead":False,"approvedProjectReadRoot":str(root),
                  "welcomeStateDir":str(Path.home() / (".openclaw-" + profile)),
                  "welcomePath":str(root / "WELCOME.md")}}}}
}
folder = Path.home() / (".openclaw-" + profile)
folder.mkdir(mode=0o700,exist_ok=False)
os.umask(0o077)
# This wrapper is inside the isolated profile, not the public checkout.
# It guarantees the same interpreter even when Gateway is started by launchd.
launcher = folder / "safeautonomy-runtime"
launcher.write_text("#!/bin/sh\nset -eu\n"
    + "export SAFEAUTONOMY_PYTHON=" + shlex.quote(str(python_executable)) + "\n"
    + "export PYTHONDONTWRITEBYTECODE=1\n"
    + "exec " + shlex.quote(str(runtime)) + ' "$@"\n')
launcher.chmod(0o700)
config["plugins"]["entries"]["safeautonomy-runtime"]["config"]["runtimePath"] = str(launcher)
with (folder / "openclaw.json").open("x") as f:
    json.dump(config,f,indent=2)
print(f"Created isolated {profile} profile. Port {port}, loopback only.")
