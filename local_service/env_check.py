#!/usr/bin/env python3
"""Print the DLP service's env-var status and predict which AI backend wins.

Usage:
    python3 env_check.py            # read process env
    set -a && source .env && set +a && python3 env_check.py

Exit code is 0 if the service can boot (regex layer is always on), 1 if
DLP_AI_BACKEND pins a backend whose required inputs are missing.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from typing import Callable, List, Optional


GREEN = "\033[32m"
YELLOW = "\033[33m"
RED = "\033[31m"
DIM = "\033[2m"
BOLD = "\033[1m"
RESET = "\033[0m"


@dataclass
class Var:
    name: str
    required: bool
    default: Optional[str]
    group: str
    note: str = ""

    def status(self) -> str:
        value = os.environ.get(self.name)
        if value:
            shown = _mask(self.name, value)
            return f"{GREEN}set{RESET}    {shown}"
        if self.required:
            return f"{RED}MISSING{RESET}"
        if self.default:
            return f"{DIM}default{RESET} {self.default}"
        return f"{DIM}unset{RESET}"


def _mask(name: str, value: str) -> str:
    if "KEY" in name or "TOKEN" in name:
        if len(value) <= 8:
            return "***"
        return f"{value[:4]}…{value[-4:]}"
    return value


VARS: List[Var] = [
    Var("DLP_EXTENSION_TOKEN", required=False, default="dev-local-token",
        group="auth", note="must match the extension popup"),
    Var("DLP_AI_BACKEND", required=False, default="auto",
        group="ai", note="auto|openrouter|ollama|spacy|none"),
    Var("DLP_LLM_TIMEOUT", required=False, default="30",
        group="ai", note="seconds"),
    Var("OPENROUTER_API_KEY", required=False, default=None,
        group="openrouter", note="required to activate OpenRouter adapter"),
    Var("DLP_OPENROUTER_MODEL", required=False,
        default="meta-llama/llama-3.3-70b-instruct:free", group="openrouter"),
    Var("DLP_OPENROUTER_BASE_URL", required=False,
        default="https://openrouter.ai/api/v1", group="openrouter"),
    Var("DLP_OPENROUTER_REFERER", required=False, default=None,
        group="openrouter", note="optional attribution header"),
    Var("DLP_OPENROUTER_TITLE", required=False, default=None,
        group="openrouter", note="optional attribution header"),
    Var("DLP_LLM_MODEL", required=False, default="llama3.2:3b",
        group="ollama"),
    Var("DLP_LLM_BASE_URL", required=False, default="http://127.0.0.1:11434",
        group="ollama"),
    Var("DLP_AUDIT_PATH", required=False, default="audit.log.jsonl",
        group="audit"),
]

GROUP_TITLES = {
    "auth": "Auth (ARCH-MST-011)",
    "ai": "AI backend selection (ARCH-MST-017/018)",
    "openrouter": "OpenRouter — cloud LLM (primary under ARCH-MST-018)",
    "ollama": "Ollama — local LLM (secondary)",
    "audit": "Audit (ARCH-MST-007)",
}


def _ollama_reachable() -> bool:
    try:
        import httpx

        base = (
            os.environ.get("DLP_LLM_BASE_URL") or "http://127.0.0.1:11434"
        ).rstrip("/")
        r = httpx.get(f"{base}/api/tags", timeout=1.5)
        if r.status_code != 200:
            return False
        model = os.environ.get("DLP_LLM_MODEL") or "llama3.2:3b"
        installed = {m.get("name", "") for m in r.json().get("models", [])}
        base_name = model.split(":")[0]
        return any(m == model or m.startswith(base_name) for m in installed)
    except Exception:
        return False


def _spacy_available() -> bool:
    try:
        import spacy  # type: ignore

        spacy.load("en_core_web_sm")
        return True
    except Exception:
        return False


def _predict_backend() -> tuple[str, str, int]:
    """Return (chosen_backend, human_reason, exit_code)."""
    pref = (os.environ.get("DLP_AI_BACKEND") or "auto").lower()

    checks: list[tuple[str, Callable[[], bool], str]] = [
        ("openrouter", lambda: bool(os.environ.get("OPENROUTER_API_KEY")),
         "OPENROUTER_API_KEY set"),
        ("ollama", _ollama_reachable,
         "daemon reachable + model pulled"),
        ("spacy", _spacy_available,
         "spacy + en_core_web_sm importable"),
    ]

    if pref == "none":
        return ("NullAIAdapter", "DLP_AI_BACKEND=none → AI disabled", 0)

    if pref in {"openrouter", "ollama", "spacy"}:
        for name, probe, reason in checks:
            if name == pref:
                if probe():
                    return (f"{name} (forced)", reason, 0)
                return (
                    f"{name} FORCED but unavailable",
                    f"DLP_AI_BACKEND={pref} pinned but requirement not met: {reason}",
                    1,
                )

    # auto
    for name, probe, reason in checks:
        if probe():
            return (name, reason, 0)
    return ("NullAIAdapter", "no backend available → service will DEGRADE", 0)


def main() -> int:
    print(f"{BOLD}DLP Advisor — environment status{RESET}")
    print(f"{DIM}Values are read from the current process env.{RESET}\n")

    for group in ("auth", "ai", "openrouter", "ollama", "audit"):
        print(f"  {BOLD}{GROUP_TITLES[group]}{RESET}")
        width = max(len(v.name) for v in VARS if v.group == group)
        for v in VARS:
            if v.group != group:
                continue
            note = f"  {DIM}# {v.note}{RESET}" if v.note else ""
            print(f"    {v.name.ljust(width)}  {v.status()}{note}")
        print()

    backend, reason, exit_code = _predict_backend()
    colour = GREEN if exit_code == 0 else RED
    print(f"  {BOLD}Predicted AI backend:{RESET} {colour}{backend}{RESET}")
    print(f"    {DIM}{reason}{RESET}")

    if exit_code != 0:
        print(
            f"\n  {RED}{BOLD}!{RESET} fix the missing inputs above or change "
            f"DLP_AI_BACKEND, otherwise the service will boot DEGRADED."
        )

    print(
        f"\n  {DIM}Tip — load a .env file into the current shell:{RESET}\n"
        f"    set -a && source .env && set +a && python3 env_check.py"
    )
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
