"""Audit one sub-agent transcript (jsonl) for forbidden resource use.

Usage: REPO=<pyside-setup checkout> python audit.py <transcript.jsonl> <run dir>
       <with_skill|without_skill>

Prints the tool-use counts, every WebFetch/WebSearch target and every
violation. Exit code 1 when a violation is found.
"""

import json
import os
import re
import sys
from collections import Counter

REPO = os.environ["REPO"]  # path of the pyside-setup checkout
VENV = f"{REPO}/.venv"
SKILL = f"{REPO}/.claude/skills/shiboken-binding-authoring"
PATH_RE = re.compile(re.escape(REPO) + r"[^\s'\"`;|&)<>]*")


def tool_uses(path):
    with open(path) as f:
        for line in f:
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            content = (entry.get("message") or {}).get("content")
            if not isinstance(content, list):
                continue
            for item in content:
                if isinstance(item, dict) and item.get("type") == "tool_use":
                    yield item.get("name"), item.get("input") or {}


def allowed(p, run_dir, arm):
    if p.startswith(run_dir) or p.startswith(VENV):
        return True
    if arm == "with_skill" and p.startswith(SKILL):
        return True
    # The repo root itself appears in "cd" or prose; only flag deeper paths.
    return p.rstrip("/") == REPO


def main():
    transcript, run_dir, arm = sys.argv[1], sys.argv[2].rstrip("/"), sys.argv[3]
    counts = Counter()
    web = []
    violations = []
    skill_used = False
    for name, inp in tool_uses(transcript):
        counts[name] += 1
        text = json.dumps(inp)
        if name == "Skill":
            skill_used = True
            if arm == "without_skill" or inp.get("skill") != "shiboken-binding-authoring":
                violations.append(f"Skill tool: {inp.get('skill')}")
        if "pyside-typesystem-authoring" in text:
            violations.append(f"{name}: mentions pyside-typesystem-authoring")
        if name in ("WebFetch", "WebSearch"):
            web.append(inp.get("url") or inp.get("query"))
        if name == "Read" and inp.get("file_path", "").startswith(SKILL):
            skill_used = True
        for p in PATH_RE.findall(text):
            p = p.replace("\\n", "").rstrip("\\")
            if not allowed(p, run_dir, arm):
                violations.append(f"{name}: {p}")
    print("tool uses:", dict(counts))
    print("skill used:", skill_used)
    print("web:", *web, sep="\n  ")
    print("violations:", len(violations))
    for v in sorted(set(violations)):
        print("  ", v)
    if arm == "with_skill" and not skill_used:
        print("  VIOLATION: skill arm never used the skill")
        return 1
    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main())
