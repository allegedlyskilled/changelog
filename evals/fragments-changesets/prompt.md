---
tags: [changelog]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

In the slugkit repo at ./repo, add a `lowercase` option to slugify (default true) so `slugify('Hello World', { lowercase: false })` returns `Hello-World`, add a test, and commit it. Make sure the change shows up in the next release's changelog.
