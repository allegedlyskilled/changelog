#!/usr/bin/env python3
"""Turn on the changelog stop hook, so the changelog is kept current without anyone asking.

Usage: install_hook.py [--cursor] [--remove]

Adds a Stop hook to ~/.claude/settings.json. Claude Code reads it, and so do
Cursor and the Grok Build agents window while their third-party import is on
(the default). --cursor also writes ~/.cursor/hooks.json for setups with the
import turned off. Running it again changes nothing; --remove takes it out.
Other settings and hooks in those files are kept as they are.
"""
import json, pathlib, sys

HOOK = pathlib.Path(__file__).resolve().parent / "changelog_hook.py"
COMMAND = f"python3 {HOOK}"

def load(path):
    if not path.exists():
        return {}
    text = path.read_text()
    try:
        return json.loads(text) if text.strip() else {}
    except ValueError:
        sys.exit(f"{path} is not valid JSON; fix it or add the hook by hand (see SKILL.md). Nothing was changed.")

def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    tmp.replace(path)

def ours(cmd):
    return "changelog_hook.py" in (cmd or "")

def claude(remove):
    path = (pathlib.Path.home() / ".claude" / "settings.json").resolve()  # write through a symlinked settings file
    data = load(path)
    stop = data.setdefault("hooks", {}).setdefault("Stop", [])
    for group in stop:
        group["hooks"] = [h for h in group.get("hooks", []) if not ours(h.get("command"))]
    stop[:] = [g for g in stop if g.get("hooks")]
    if not remove:
        stop.append({"hooks": [{"type": "command", "command": COMMAND, "timeout": 30}]})
    if not stop:
        del data["hooks"]["Stop"]
    save(path, data)
    return path

def cursor(remove):
    path = (pathlib.Path.home() / ".cursor" / "hooks.json").resolve()
    data = load(path)
    data.setdefault("version", 1)
    stop = data.setdefault("hooks", {}).setdefault("stop", [])
    stop[:] = [h for h in stop if not ours(h.get("command"))]
    if not remove:
        stop.append({"command": COMMAND, "loop_limit": 1})
    if not stop:
        del data["hooks"]["stop"]
    save(path, data)
    return path

def main():
    remove = "--remove" in sys.argv
    paths = [claude(remove)] + ([cursor(remove)] if "--cursor" in sys.argv else [])
    print(("removed from " if remove else "installed in ") + ", ".join(map(str, paths)))

if __name__ == "__main__":
    main()
