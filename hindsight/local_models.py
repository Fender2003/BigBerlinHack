"""The fine-tuned reviewers you can run locally, and switching between them (one model server on 127.0.0.1:8080).

Both are Qwen3.5 students fine-tuned with distil labs on the principle rubric; the LoRA adapter is applied on top of
the 4-bit MLX base at load time (scripts/peft_to_mlx.py), so nothing is merged.
"""
from __future__ import annotations

import os
import subprocess  # nosec B404 - fixed argv to our own serve script, no shell
import time
from typing import Any, Dict, Optional

import httpx

from . import store
from .store import ROOT

PROFILES: Dict[str, Dict[str, Any]] = {
    "4b": {"label": "Qwen3.5-4B fine-tuned", "adapter": "models/hindsight-4b-adapter", "base": "models/base-mlx-4b",
           "ram": "~3 GB", "speed": "~30 s per day", "note": "best quality (distil judge 71%)"},
    "2b": {"label": "Qwen3.5-2B fine-tuned", "adapter": "models/hindsight-2b-adapter", "base": "models/base-mlx",
           "ram": "~1 GB", "speed": "~17 s per day", "note": "lite: faster, less memory (distil judge 50%)"},
}
URL = "http://127.0.0.1:8080/v1/models"


def installed(size: str) -> bool:
    p = PROFILES[size]
    return (ROOT / p["adapter"]).is_dir() and (ROOT / p["base"]).is_dir()


def running() -> Optional[str]:
    """Which profile the model server on :8080 is serving right now (from its command line), if any."""
    try:
        out = subprocess.run(["/bin/ps", "-axo", "args="], capture_output=True, text=True, timeout=5).stdout  # nosec B603
    except (OSError, subprocess.SubprocessError):
        return None
    for line in out.splitlines():
        if "mlx_lm.server" in line and "--port 8080" in line:
            for size, p in PROFILES.items():
                if p["adapter"] in line:
                    return size
            return "other"
    return None


def _eval_running() -> bool:
    try:
        out = subprocess.run(["/bin/ps", "-axo", "args="], capture_output=True, text=True, timeout=5).stdout  # nosec B603
    except (OSError, subprocess.SubprocessError):
        return False
    return any("hindsight eval" in ln or "cli eval" in ln for ln in out.splitlines())


def status() -> Dict[str, Any]:
    active = running()
    return {"active": active, "chosen": store.load_settings().get("model", "4b"),
            "options": {k: {**v, "installed": installed(k)} for k, v in PROFILES.items()}}


def switch(size: str, wait: float = 120.0) -> Dict[str, Any]:
    """Stop the current model server and start `size` on :8080 (detached). Returns status once it answers."""
    if size not in PROFILES:
        raise ValueError("model must be 2b or 4b")
    if not installed(size):
        raise ValueError(f"{size} is not installed (scripts/install_tuned.sh)")
    if _eval_running():
        raise ValueError("an evaluation is using the model server right now; try again when it finishes")
    p = PROFILES[size]
    subprocess.run(["/usr/bin/pkill", "-f", "mlx_lm.server.*--port 8080"], timeout=10)  # nosec B603
    time.sleep(2)
    env = {**os.environ, "ADAPTER": p["adapter"], "MODEL": p["base"]}
    log = open(ROOT / "logs" / "tuned-server.log", "w")  # noqa: SIM115 - handed to the detached server
    subprocess.Popen([str(ROOT / "scripts" / "serve_local.sh"), "tuned"], cwd=ROOT, env=env,  # nosec B603
                     stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    store.save_settings({"model": size})
    deadline = time.time() + wait
    while time.time() < deadline:
        try:
            if httpx.get(URL, timeout=2).status_code == 200:
                break
        except httpx.HTTPError:
            pass
        time.sleep(2)
    return status()


def ensure_sql_model() -> bool:
    """Start the Ask-your-history SQL model (0.8B, ~1 GB) on :8082 if it is installed and not running."""
    from . import nl2sql
    if nl2sql.available():
        return True
    if not ((ROOT / "models" / "sql-0.8b-adapter").is_dir() and (ROOT / "models" / "base-mlx-0.8b").is_dir()):
        return False
    log = open(ROOT / "logs" / "sql-server.log", "w")  # noqa: SIM115 - handed to the detached server
    subprocess.Popen([str(ROOT / "scripts" / "serve_local.sh"), "sql"], cwd=ROOT,  # nosec B603
                     stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    return True
