#!/usr/bin/env python3
"""Stop hook: check that committed, unpushed user-visible work has a changelog
entry and that new entries read cleanly. Quiet otherwise, including while the
work is still uncommitted, since Stop fires after every reply.

Works as a Claude Code `Stop` hook (also loaded by Grok Build, which reads
~/.claude/settings.json) and as a Cursor / Grok Build `stop` hook in
.cursor/hooks.json. It reads the event JSON on stdin and answers in the
format of the host that sent it: {"decision": "block", "reason": ...} for
Claude-style events, {"followup_message": ...} for the camelCase `stop` event.

Only acts in repos that already keep a changelog (a changelog file, a
fragment folder, or a release tool). It raises each gap once, so an agent that
decides "nothing user-visible here" is not asked again.
"""
import hashlib, json, os, pathlib, re, sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from changelog_context import (INTERNAL_PATHS, all_changelogs, coverage, detect_mechanism, find_changelog,  # noqa: E402
                               is_changelog_path, parse_changelog, sh, version_tags)
from check_entries import added_lines, lint, report  # noqa: E402

SKILL = HERE.parent / "SKILL.md"
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
MAX_PENDING = 30  # more unpushed commits than this is not one session's work

def repo_root(event):
    roots = [event.get("cwd"), event.get("workspaceRoot"), *(event.get("workspace_roots") or [])[:1],
             os.environ.get("CLAUDE_PROJECT_DIR"), os.environ.get("GROK_WORKSPACE_ROOT"), os.getcwd()]
    for r in roots:
        if r and os.path.isdir(r):
            top = sh(r, "rev-parse", "--show-toplevel")
            if top:
                return top
    return None

def pending_base(repo):
    """The commit the current work started from: unpushed commits plus the work tree.
    Without a remote, commits since the changelog was last touched."""
    if sh(repo, "remote"):
        revs = sh(repo, "rev-list", "HEAD", "--not", "--remotes").splitlines()
    else:
        cl = all_changelogs(repo)
        last = sh(repo, "log", "-1", "--format=%H", "--", *cl) if cl else ""
        revs = sh(repo, "rev-list", f"{last}..HEAD" if last else "HEAD").splitlines()
    if not revs or len(revs) > MAX_PENDING:
        return "HEAD"
    oldest = revs[-1]
    return sh(repo, "rev-parse", "--verify", "--quiet", f"{oldest}^") or EMPTY_TREE

COMMIT_LIKE_THE_WORK = ("Commit the way the work was, and only when allowed: commit only if the user asked you to commit "
                        "this session or the repo's agent instructions (CLAUDE.md, AGENTS.md) say to. Then commit the entry "
                        "with your work (in the same commit if you haven't made it yet, else a separate one; don't amend), and put catch-up "
                        "sections for past releases in a commit of their own. Otherwise leave the entry and any catch-up "
                        "sections uncommitted, and say in one line that they are written but not committed. "
                        "End with your answer to what the user asked, not only a note about the changelog.")

def missing_releases(repo, mech):
    """Tags newer than the changelog's newest recorded release, for hand-edited changelogs."""
    cl = find_changelog(repo)
    if mech[0]["kind"] != "manual" or not cl:
        return []
    cov = coverage(repo, parse_changelog(cl)[0], cl.read_text(errors="replace").splitlines(),
                   str(cl.relative_to(repo)), version_tags(repo))
    return [t for t, *_ in cov["missing"]]

def check(repo, lint_only=False):
    """Returns (message, key) when the agent should go back, else (None, None).
    key names what is missing, so the same gap is raised once however the tree changes.
    lint_only: the agent is already continuing because of this hook; only check what it wrote."""
    mech = detect_mechanism(repo)
    if mech[0]["kind"] in ("manual", "release-notes") and not all_changelogs(repo):
        return None, None  # this repo doesn't keep a changelog
    if not sh(repo, "rev-parse", "--verify", "--quiet", "HEAD"):
        return None, None
    base = pending_base(repo)
    changed = set(sh(repo, "diff", "--name-only", base).splitlines())
    changed |= set(sh(repo, "ls-files", "--others", "--exclude-standard").splitlines())
    logs = sorted(f for f in changed if is_changelog_path(f, mech))
    # only committed work asks for an entry: the stop hook runs after every reply, and
    # uncommitted edits are a session still in progress
    committed = sh(repo, "diff", "--name-only", base, "HEAD").splitlines()
    code = sorted(f for f in committed if not is_changelog_path(f, mech) and not INTERNAL_PATHS.search(f))
    parts, key = [], []
    context_cmd = f"`python3 {HERE / 'changelog_context.py'} {repo}`"
    if code and not logs and mech[0]["kind"] != "generated" and not lint_only:
        shown = ", ".join(code[:6]) + (f" and {len(code) - 6} more" if len(code) > 6 else "")
        parts.append(f"The unpushed commits change these files and have no changelog entry yet: {shown}. Update the changelog now, without asking the user: "
                     f"follow {SKILL}, starting with {context_cmd}. How this repo records changes ({mech[0]['tool']}): "
                     f"{mech[0]['how']} {COMMIT_LIKE_THE_WORK} If nothing here is user-visible (refactor, tests, internals), "
                     "say so in one line and finish.")
        key += ["entry"] + code
    stale = missing_releases(repo, mech) if code and not lint_only else []
    if stale:
        parts.append(f"The changelog has no section for released {', '.join(stale)}. Add them now, without asking: {context_cmd} "
                     f"groups each release's commits and gives the tag dates to use (Step 3 of {SKILL})." + ("" if parts else f" {COMMIT_LIKE_THE_WORK}"))
        key += ["stale"] + stale
    lines, labels = added_lines(repo, base, mech) if logs else ([], set())
    if mech[0]["kind"] == "generated" and base != "HEAD":
        # the subject after "type(scope)!: " is the entry the release tool will print
        lines += [("commit", re.sub(r"^\w+(\([^)]*\))?!?:\s*", "", s))
                  for s in sh(repo, "log", "--no-merges", "--format=%s",
                              "HEAD" if base == EMPTY_TREE else f"{base}..HEAD").splitlines()]
    if lines:
        hits = lint(lines, labels)
        if hits:
            parts.append(f"New changelog text needs rewording (see the sentence-level check in {SKILL}):\n{report(hits)}\n"
                         "Fix them now without asking. Keep project names and flags that happen to match; reword the rest. "
                         "A flagged commit subject is the release-notes entry: if you made that commit this session because "
                         "the user or the repo's agent instructions allowed it, and it is the latest one and not pushed, reword it "
                         "with `git commit --amend`; otherwise leave it and mention it in one line.")
            key += ["lint"] + [f"{w}:{t}" for w, t, _ in hits]
    return ("\n\n".join(parts), "\n".join(key)) if parts else (None, None)

def already_said(repo, key):
    """True if this gap was raised before. Remembers the last 50 gaps per repo."""
    digest = hashlib.sha1(key.encode()).hexdigest()
    mark = pathlib.Path(repo) / sh(repo, "rev-parse", "--git-path", "changelog-hook-seen")
    seen = mark.read_text().split() if mark.is_file() else []
    if digest in seen:
        return True
    try:
        mark.write_text("\n".join((seen + [digest])[-50:]) + "\n")
    except OSError:
        pass
    return False

def main():
    try:
        event = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        event = {}
    if event.get("status") in ("aborted", "error"):
        return  # Cursor / Grok Build: the user stopped it or it failed; not the moment
    repo = repo_root(event)
    # Claude Code sets stop_hook_active once a Stop hook has made it continue: then only
    # lint what it just wrote. The seen-list stops the same hits from looping.
    msg, key = check(repo, lint_only=bool(event.get("stop_hook_active"))) if repo else (None, None)
    if not msg or already_said(repo, key):
        return
    if event.get("hook_event_name") == "stop" or "cursor_version" in event:
        print(json.dumps({"followup_message": msg}))
    else:
        print(json.dumps({"decision": "block", "reason": msg}))

if __name__ == "__main__":
    main()
