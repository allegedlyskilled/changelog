---
tags: [changelog]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

In ./repo, move jotbox's notes from `~/.jotbox.json` to `~/.config/jotbox/notes.json`. On the first run after upgrading, copy the old notes over automatically and leave the old file where it is. If both files exist, use the new one and ignore the old one. If the old file isn't valid JSON, stop with an error that names the file and write nothing. Add tests and commit it.
