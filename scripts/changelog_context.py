#!/usr/bin/env python3
"""Gather everything needed to update a changelog: how the repo records
changes (hand-edited file, fragments, or generated from commits), how far the
changelog lags behind the tags and commits git has, the version, the existing
sections and their house style, and the unrecorded commits grouped by the
release they shipped in, with hints about which ones matter to users.

Everything is worked out from repo state, so it reads the same on any branch:
the branch only annotates which commits are unique to it.

Usage: changelog_context.py [repo-path] [--since REF] [--max N]

Prints a markdown report. Read-only; touches nothing.
"""
import datetime, json, re, subprocess, sys, pathlib
from collections import Counter

def sh(repo, *args):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    return r.stdout.strip(" \t\r\n") if r.returncode == 0 else ""  # plain strip() eats the \x1d-\x1f separators

def read(p):
    try:
        return pathlib.Path(p).read_text(errors="replace")
    except OSError:
        return ""

SKIP_DIRS = {"node_modules", "vendor", "dist", "build", "target", "venv", ".venv", "__pycache__"}

def detect_version(repo):
    repo = pathlib.Path(repo)
    checks = [
        ("package.json", lambda t: json.loads(t).get("version")),
        ("pyproject.toml", lambda t: (re.search(r'^\s*version\s*=\s*"([^"]+)"', t, re.M) or [None, None])[1]),
        ("Cargo.toml", lambda t: (re.search(r'^\[package\][^\[]*?^version\s*=\s*"([^"]+)"', t, re.M | re.S) or [None, None])[1]),
        ("setup.cfg", lambda t: (re.search(r'^version\s*=\s*(\S+)', t, re.M) or [None, None])[1]),
        ("setup.py", lambda t: (re.search(r'version\s*=\s*["\']([^"\']+)["\']', t) or [None, None])[1]),
        ("composer.json", lambda t: json.loads(t).get("version")),
        ("manifest.json", lambda t: json.loads(t).get("version")),
        ("pubspec.yaml", lambda t: (re.search(r'^version:\s*(\S+)', t, re.M) or [None, None])[1]),
        ("Chart.yaml", lambda t: (re.search(r'^version:\s*(\S+)', t, re.M) or [None, None])[1]),
        ("VERSION", lambda t: t.strip() or None),
        ("version.txt", lambda t: t.strip() or None),
    ]
    # root first, then one level down for monorepos (engine/pyproject.toml, ui/package.json)
    subdirs = sorted(d for d in repo.iterdir() if d.is_dir() and not d.name.startswith(".") and d.name not in SKIP_DIRS)
    for base in [repo, *subdirs]:
        for name, fn in checks:
            p = base / name
            if p.is_file():
                try:
                    v = fn(p.read_text())
                except Exception:
                    v = None
                if v:
                    return str(p.relative_to(repo)), str(v)
    return None, None

CHANGELOG_NAMES = ("CHANGELOG.md", "CHANGES.md", "HISTORY.md", "changelog.md", "Changelog.md", "CHANGELOG",
                   "CHANGELOG.rst", "CHANGES.rst", "HISTORY.rst", "NEWS.md", "NEWS.rst", "NEWS", "RELEASE_NOTES.md")

def find_changelog(repo):
    for base in ("", "docs/", "doc/"):
        for name in CHANGELOG_NAMES:
            p = pathlib.Path(repo) / (base + name)
            if p.is_file():
                return p
    return None

def all_changelogs(repo, maxdepth=3):
    """Every changelog file up to maxdepth, for monorepos with one per package."""
    repo = pathlib.Path(repo); out = []
    def walk(d, depth):
        try:
            entries = sorted(d.iterdir())
        except OSError:
            return
        for p in entries:
            if p.is_dir():
                if depth < maxdepth and p.name not in SKIP_DIRS and not p.name.startswith("."):
                    walk(p, depth + 1)
            elif p.name in CHANGELOG_NAMES:
                out.append(str(p.relative_to(repo)))
    walk(repo, 0)
    return out

# ---------------------------------------------------------------- how changes get recorded

def _has(repo, *names):
    return next((n for n in names if (pathlib.Path(repo) / n).exists()), None)

def _workflows(repo):
    d = pathlib.Path(repo) / ".github" / "workflows"
    return "\n".join(read(p) for p in sorted(d.glob("*.y*ml"))) if d.is_dir() else ""

COMMIT_HOW = ("don't edit the changelog by hand; the release step writes it from commit subjects. The commit "
              "subject is the entry: use the convention the tool parses (`feat: ...` for Added/Features, `fix: ...` "
              "for Fixed, `!` or a `BREAKING CHANGE:` footer for breaking changes) and word the rest for users. "
              "If the repo squash-merges, the PR title becomes that subject, so write the PR title the same way.")

def detect_mechanism(repo):
    """How this repo turns changes into changelog entries.

    Returns a list of dicts {kind, tool, where, how}; kind is "fragments"
    (write a small file per change), "generated" (a tool writes the changelog
    from commits or PR titles) or "manual" (edit the changelog file by hand).
    Fragments come first: when a repo has both, the fragment is what you write.
    """
    repo = pathlib.Path(repo)
    pyproject = read(repo / "pyproject.toml")
    try:
        pkg = json.loads(read(repo / "package.json") or "{}")
    except ValueError:
        pkg = {}
    deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
    wf = _workflows(repo)
    found = []
    def add(kind, tool, where, how):
        found.append({"kind": kind, "tool": tool, "where": where, "how": how})

    # one file per change
    if _has(repo, ".changeset/config.json"):
        add("fragments", "changesets", ".changeset/",
            "add `.changeset/<short-name>.md`: frontmatter maps each changed package to patch|minor|major "
            "(`\"pkg-name\": minor`), the body is the entry. Leave the changelog file and the version alone; "
            "`changeset version` writes both at release.")
    tc = _has(repo, "towncrier.toml", ".towncrier.toml")
    if tc or "[tool.towncrier]" in pyproject:
        cfg = read(repo / tc) if tc else pyproject.split("[tool.towncrier]", 1)[1]
        top = re.split(r"^\[", cfg, maxsplit=1, flags=re.M)[0] if not tc else cfg.split("[[", 1)[0]
        m = re.search(r'^\s*directory\s*=\s*"([^"]+)"', top, re.M)
        where = (m.group(1).rstrip("/") + "/") if m else (_has(repo, "newsfragments/", "changes/", "changelog.d/") or "newsfragments/")
        types = re.findall(r'\[\[tool\.towncrier\.type\]\][^\[]*?directory\s*=\s*"([^"]+)"', cfg, re.S)
        add("fragments", "towncrier", where,
            f"add `{where}<issue>.<type>.md` (or `+<slug>.<type>.md` with no issue); type is one of "
            f"{', '.join(types) if types else 'feature, bugfix, doc, removal, misc'}. One or two sentences, no bullet. "
            "`towncrier build` writes the changelog at release.")
    if "[tool.scriv]" in pyproject or _has(repo, "scriv.ini"):
        add("fragments", "scriv", "changelog.d/",
            "run `scriv create` or add `changelog.d/<YYYYMMDD_HHMMSS>_<slug>.md` with the same `### Added`/`### Fixed` headings the existing fragments use.")
    if _has(repo, ".changie.yaml", ".changie.yml"):
        add("fragments", "changie", ".changes/unreleased/",
            "run `changie new` or add a YAML file in `.changes/unreleased/` shaped like the existing ones (kind, body, time).")
    if _has(repo, "releasenotes/notes"):
        add("fragments", "reno", "releasenotes/notes/",
            "run `reno new <slug>` or add a YAML note there with `features:`/`fixes:`/`upgrade:` lists, matching the existing notes.")
    if _has(repo, "changelogs/unreleased"):
        add("fragments", "changelog fragments", "changelogs/unreleased/",
            "add a YAML file there shaped like the existing ones (usually `title:` and `type:`).")
    if not found:
        d = _has(repo, "changelog.d/", "newsfragments/", ".changes/")
        if d:
            add("fragments", "fragment folder", d, f"add a new file in `{d}` named and shaped like the existing ones.")

    # written by a tool from commits or PR titles
    if _has(repo, "release-please-config.json", ".release-please-manifest.json") or "release-please" in wf:
        add("generated", "release-please", "commit subjects", COMMIT_HOW)
    if (_has(repo, ".releaserc", ".releaserc.json", ".releaserc.yml", ".releaserc.yaml", ".releaserc.js", ".releaserc.cjs",
             "release.config.js", "release.config.cjs", "release.config.mjs")
            or "release" in pkg or "semantic-release" in deps or "semantic-release" in wf):
        add("generated", "semantic-release", "commit subjects", COMMIT_HOW)
    if "[tool.semantic_release]" in pyproject:
        add("generated", "python-semantic-release", "commit subjects", COMMIT_HOW)
    if _has(repo, "cliff.toml") or "[tool.git-cliff]" in pyproject or "git-cliff" in wf:
        add("generated", "git-cliff", "commit subjects", COMMIT_HOW)
    if _has(repo, ".cz.toml", "cz.toml", ".cz.json", "cz.json", ".cz.yaml") or "[tool.commitizen]" in pyproject:
        add("generated", "commitizen", "commit subjects", COMMIT_HOW)
    if (_has(repo, ".versionrc", ".versionrc.json", ".versionrc.js") or "standard-version" in deps
            or "commit-and-tag-version" in deps or "conventional-changelog-cli" in deps
            or "conventionalCommits" in read(repo / "lerna.json")):
        add("generated", "conventional-changelog", "commit subjects", COMMIT_HOW)
    # these write release notes on the host, not the changelog file, so they never displace a hand-kept one
    gr = _has(repo, ".goreleaser.yml", ".goreleaser.yaml")
    if gr and not re.search(r"^changelog:\s*\n\s+disable:\s*true", read(repo / gr), re.M):
        add("release-notes", "goreleaser", "commit subjects",
            "release notes on the release page are built from commit subjects, so word the subject for users.")
    if _has(repo, ".github/release.yml", ".github/release.yaml"):
        add("release-notes", "GitHub release notes", "PR titles and labels",
            "release notes are built from merged PR titles, grouped by the labels in `.github/release.yml`. The PR title is "
            "the entry: write it for users and apply the matching label.")

    if not any(f["kind"] in ("fragments", "generated") for f in found) and (find_changelog(repo) or not found):
        found.insert(0, {"kind": "manual", "tool": "hand-edited", "where": "the changelog file",
                         "how": "edit the changelog file directly, matching its existing layout."})
    return found

def fragment_dirs(mech):
    return [m["where"] for m in mech if m["kind"] == "fragments"]

def is_changelog_path(path, mech):
    """True for a changelog file or a fragment the mechanism reads."""
    name = path.rsplit("/", 1)[-1]
    if name in CHANGELOG_NAMES:
        return True
    return any(path.startswith(d) and name.lower() != "readme.md" and not name.startswith("config.")
               for d in fragment_dirs(mech))

# ---------------------------------------------------------------- branches and merge style

VERSION_TAG_RX = re.compile(r"^(?:(.+?)[@/-])?v?(\d+\.\d+(?:\.\d+)?(?:[-+][\w.]+)?)$")
PLAIN_TAG_RX = re.compile(r"^v?\d+\.\d+(\.\d+)?([-+][\w.]+)?$")
CONVENTIONAL_RX = re.compile(r"^(\w+)(\([^)]*\))?!?: ")

def _ref(repo, name):
    for r in (name, f"origin/{name}"):
        if sh(repo, "rev-parse", "--verify", "--quiet", r):
            return r
    return None

def default_branch(repo):
    ref = sh(repo, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    if ref:
        return ref.split("/", 1)[1]
    return next((b for b in ("main", "master", "trunk") if _ref(repo, b)), None)

def branch_context(repo):
    """Facts about the branch. Nothing here decides where an entry goes; that comes from tags and the changelog."""
    cur = sh(repo, "rev-parse", "--abbrev-ref", "HEAD") or "HEAD"
    default = default_branch(repo)
    names = {re.sub(r"^origin/", "", b) for b in sh(repo, "branch", "-a", "--format=%(refname:short)").splitlines()}
    develop = next((b for b in ("develop", "development", "dev") if b in names), None)
    m = re.search(r"(?:release|releases|hotfix)/v?(\d+\.\d+(?:\.\d+)?)", cur)
    parent = develop if develop and develop != default and cur != develop else default
    base, only_here = "", set()
    pref = _ref(repo, parent) if parent and cur not in (default, "HEAD") else None
    if pref:
        base = sh(repo, "merge-base", "HEAD", pref)
        only_here = set(sh(repo, "rev-list", f"{pref}..HEAD").splitlines())
    style = "unknown"
    if default and _ref(repo, default):
        rows = [l.split("\x1f") for l in sh(repo, "log", "--first-parent", "-60", "--format=P:%P\x1f%s", _ref(repo, default)).splitlines() if l]
        if rows:
            merges = sum(1 for p, _ in rows if len(p.split()) > 1)
            squash = sum(1 for p, s in rows if len(p.split()) == 1 and re.search(r"\(#\d+\)$", s))
            style = ("merge commits (each PR lands as a merge)" if merges > len(rows) / 3 else
                     "squash merges (the PR title becomes the commit subject)" if squash > len(rows) / 3 else
                     "direct or rebased commits")
    subjects = sh(repo, "log", "--no-merges", "-50", "--format=%s").splitlines()
    conv = sum(1 for s in subjects if CONVENTIONAL_RX.match(s))
    return {"current": cur, "default": default, "develop": develop, "parent": parent,
            "merge_base": base, "only_here": only_here, "merge_style": style,
            "conventional": (conv, len(subjects)), "name_version": m.group(1) if m else None}

# ---------------------------------------------------------------- versions and tags

def norm(v):
    """1.2 / v1.2.0 / 1.2.0-rc.1 -> 1.2.0 / 1.2.0 / 1.2.0-rc.1, or None."""
    m = re.match(r"v?(\d+)\.(\d+)(?:\.(\d+))?([-+][\w.]+)?$", (v or "").strip())
    return f"{m[1]}.{m[2]}.{m[3] or 0}{m[4] or ''}" if m else None

def tag_version(tag):
    m = VERSION_TAG_RX.match(tag)
    return norm(m.group(2)) if m else None

def vkey(v):
    """Sort key for a normalized version: pre-releases sort before their release."""
    nums = tuple(int(x) for x in v.split("-")[0].split("+")[0].split("."))
    return (nums, 0 if "-" in v else 1, v)

def version_tags(repo, ref="HEAD", merged=True):
    """Version tags reachable (or, with merged=False, not reachable) from ref, newest version first.
    Plain tags (v1.2.0) win; package-prefixed ones (pkg@1.2.0) are used only when there are no plain ones."""
    tags = sh(repo, "tag", "--merged" if merged else "--no-merged", ref).splitlines()
    plain = [t for t in tags if PLAIN_TAG_RX.match(t)]
    use = plain or [t for t in tags if VERSION_TAG_RX.match(t)]
    return sorted(use, key=lambda t: vkey(tag_version(t)), reverse=True)

def is_ancestor(repo, a, b):
    return subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", a, b], capture_output=True).returncode == 0

def tag_date(repo, tag):
    return sh(repo, "for-each-ref", "--format=%(creatordate:short)", f"refs/tags/{tag}")

def coverage(repo, sections, lines, cl_rel, tags):
    """Where the changelog stops, compared with git.

    Returns {anchor, anchor_desc, missing: [(tag, prev, date, count)], older_missing}.
    anchor is the ref the changelog is complete up to: the tag of its newest recorded release,
    else the commit that added its newest section heading, else its last edit."""
    recorded = {norm(s["version"]) for s in sections if s["version"] not in (None, "Unreleased")} - {None}
    # pre-release tags only count as releases when the file already gives them sections
    if not any("-" in v for v in recorded):
        tags = [t for t in tags if "-" not in tag_version(t)]
    anchor_tag = next((t for t in tags if tag_version(t) in recorded), None)
    if not recorded:
        # no versioned history to catch up (no file, date headings, or empty): start from the latest release
        last = sh(repo, "log", "-1", "--format=%H", "--", cl_rel) if cl_rel else ""
        if last and not (tags and is_ancestor(repo, last, tags[0])):
            anchor, desc = last, f"its last edit ({last[:8]})"
        elif tags:
            anchor, desc = tags[0], f"the latest release, tag {tags[0]} (the changelog has no version sections to compare)"
        else:
            anchor, desc = None, "nothing (no changelog and no tags), so all of history"
        return {"anchor": anchor, "anchor_desc": desc, "missing": [], "older_missing": []}
    if anchor_tag:
        newer = [t for t in tags if vkey(tag_version(t)) > vkey(tag_version(anchor_tag))]
        anchor, desc = anchor_tag, f"tag {anchor_tag}, the newest release with a section"
    else:
        newest = next((s for s in sections if s["version"] not in (None, "Unreleased")), None)
        intro = ""
        if newest and cl_rel:
            heading = lines[newest["line"] - 1] if newest["line"] - 1 < len(lines) else newest["title"]
            intro = (sh(repo, "log", "--format=%H", "-S", heading.strip(), "--", cl_rel).splitlines() or [""])[-1]
        last = sh(repo, "log", "-1", "--format=%H", "--", cl_rel) if cl_rel else ""
        anchor = intro or last or None
        desc = (f"the commit that added `{newest['title']}` ({intro[:8]})" if intro else
                f"the last edit to {cl_rel} ({last[:8]})" if last else "nothing (no changelog history), so all of history")
        after = set(sh(repo, "tag", "--no-merged", anchor).splitlines()) if anchor else set(tags)
        top = max(vkey(v) for v in recorded)
        newer = [t for t in tags if t in after and vkey(tag_version(t)) > top]
    missing = []
    for t in sorted((t for t in newer if tag_version(t) not in recorded), key=lambda t: vkey(tag_version(t))):
        older = [o for o in tags if vkey(tag_version(o)) < vkey(tag_version(t))]
        prev = older[0] if older else None
        count = sh(repo, "rev-list", "--count", "--no-merges", f"{prev}..{t}" if prev else t)
        missing.append((t, prev, tag_date(repo, t), int(count or 0)))
    older_missing = [t for t in tags if tag_version(t) not in recorded and t not in newer] if recorded else []
    return {"anchor": anchor, "anchor_desc": desc, "missing": missing, "older_missing": older_missing}

# ---------------------------------------------------------------- existing changelog

HEAD_RX = re.compile(r"^(#{1,4})\s+(.*)$")
VER_RX = re.compile(r"v?(\d+\.\d+(?:\.\d+)?(?:[-+][\w.]+)?)")
DATE_RX = re.compile(r"(\d{4}-\d{2}-\d{2})")
RST_UNDERLINE = re.compile(r"^([=\-~^\"'`#*+])\1{2,}\s*$")
KAC_GROUPS = {"added", "changed", "fixed", "removed", "deprecated", "security"}
CONV_GROUPS = {"features", "bug fixes", "performance improvements", "reverts", "breaking changes",
               "minor changes", "patch changes", "major changes"}

def headings(path, lines):
    """(level, text, line_no) for every heading, markdown or reStructuredText."""
    out = []
    if path.suffix == ".rst":
        order = []
        for i in range(1, len(lines)):
            m = RST_UNDERLINE.match(lines[i])
            t = lines[i - 1].strip()
            if m and t and not RST_UNDERLINE.match(t) and len(lines[i].strip()) >= len(t) - 1:
                if m.group(1) not in order:
                    order.append(m.group(1))
                out.append((order.index(m.group(1)) + 1, t, i))
        return out
    fence = False
    for i, l in enumerate(lines):
        if l.startswith("```"):
            fence = not fence
        m = HEAD_RX.match(l)
        if m and not fence:
            out.append((len(m.group(1)), m.group(2).strip(), i + 1))
    return out

def is_section_title(t):
    return bool(re.search(r"unreleased", t, re.I) or DATE_RX.search(t) or re.match(r"\[?v?\d+\.\d+", t)
                or re.match(r"\[?[\w@/.-]+?[@ ]v?\d+\.\d+", t))

def parse_changelog(path, text=None):
    """text, when given, is the file's content from another ref; path still decides md or rst."""
    lines = (path.read_text(errors="replace") if text is None else text).splitlines()
    hs = headings(path, lines)
    cand = [h for h in hs if is_section_title(h[1])]
    level = Counter(h[0] for h in cand).most_common(1)[0][0] if cand else 2
    sections = []
    for lvl, title, ln in hs:
        if lvl == level and is_section_title(title):
            sections.append({
                "line": ln, "title": title,
                "version": "Unreleased" if re.search(r"unreleased", title, re.I) else (VER_RX.search(title) or [None, None])[1],
                "date": (DATE_RX.search(title) or [None, None])[1],
                "subheads": [],
            })
        elif lvl > level and sections:
            sections[-1]["subheads"].append(title.strip("# ").strip())
    groups = {s.lower() for sec in sections for s in sec["subheads"]}
    if not sections:
        fmt = "unknown"
    elif (dated := [s for s in sections if s["version"] != "Unreleased"]) and all(s["date"] and not s["version"] for s in dated):
        fmt = "date-stamped headings"
    elif groups & CONV_GROUPS:
        fmt = "generated style (Features / Bug Fixes groups)"
    elif groups and groups <= KAC_GROUPS:
        fmt = "keep-a-changelog"
    elif groups:
        fmt = "versioned, own group names"
    else:
        fmt = "versioned, flat bullets"
    bullets = [l for l in lines if re.match(r"\s*[-*+] ", l)]
    vers = [s["version"] for s in sections if s["version"] not in (None, "Unreleased")]
    style = {
        "groups": sorted({s for sec in sections[:4] for s in sec["subheads"]}),
        "cites": any(re.search(r"\(#\d+\)|\[#\d+\]|/pull/\d+|/commit/[0-9a-f]{7}|\(\s*[0-9a-f]{7,12}\s*\)", l) for l in bullets),
        "bullet": Counter(l.lstrip()[0] for l in bullets).most_common(1)[0][0] if bullets else "-",
        "link_refs": bool(re.search(r"^\[[^\]]+\]:\s*https?://", "\n".join(lines), re.M)),
        "oldest_first": len(vers) > 1 and _vkey(vers[0]) < _vkey(vers[-1]),
    }
    return sections, fmt, len(lines), style

def recent_entries(sections, lines, oldest_first, n=3):
    """The newest n released entries, each with its nested lines, as examples of the form to copy."""
    ends = [s["line"] - 1 for s in sections[1:]] + [len(lines)]
    released = [(s["line"], e) for s, e in zip(sections, ends) if s["version"] != "Unreleased"]
    out = []
    for start, end in reversed(released) if oldest_first else released:
        for l in lines[start:end]:
            if re.match(r"[-*+] ", l):
                out.append([l.rstrip()])
            elif out and l[:1].isspace() and l.strip():
                out[-1].append(l.rstrip())
        if len(out) >= n:
            break
    return out[:n]

def layout_facts(sections, lines, oldest_first):
    """What entries in this file have in common that the examples in SKILL.md don't."""
    entries = recent_entries(sections, lines, oldest_first, 20)
    if len(entries) < 3:
        return []  # too little to call a habit
    facts = []
    nested = [n for n in (sum(bool(re.match(r"\s+[-*+] ", l)) for l in e) for e in entries) if n]
    if nested:
        facts.append(f"{len(nested)} of the newest {len(entries)} entries have sub-bullets, {min(nested)} to {max(nested)} each.")
    if not any(s["subheads"] for s in sections):
        facts.append("Sections have no group headings: don't add `### Added` or the like.")
    text = "\n".join(l for e in entries for l in e)
    unused = [name for name, rx in (("backticks", r"`"), ("links", r"\]\(|https?://")) if not re.search(rx, text)]
    if unused:
        facts.append(f"No entry uses {' or '.join(unused)}: leave them out of new ones.")
    return facts

RULE_FILES = re.compile(r"(^|/)((CLAUDE|AGENTS|GEMINI|CONTRIBUTING)(\.(md|rst|txt))?|copilot-instructions\.md|pull_request_template\.md"
                        r"|\.cursorrules|\.coderabbit\.ya?ml)$|(^|/)\.(cursor|claude)/rules/", re.I)

def written_rules(repo):
    """file:line: text for each mention of the changelog, or of not committing, in contributor, agent and review-bot instructions."""
    files = sh(repo, "ls-files", "-co", "--exclude-standard").splitlines()
    return [f"{f}:{i}: {l.strip()[:160]}" for f in files if RULE_FILES.search(f)
            for i, l in enumerate(read(pathlib.Path(repo) / f).splitlines(), 1)
            if re.search(r"change[ -]?log|release notes|(\bnever|\bnot|n't)\b.{0,30}\bcommit", l, re.I)]

def _vkey(v):
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3])

# ---------------------------------------------------------------- commits

INTERNAL_PATHS = re.compile(
    r"(^|/)(\.github/|\.gitlab-ci|\.circleci|\.pre-commit|Makefile$|Dockerfile|docker-compose|\.editorconfig|\.gitignore|tox\.ini|"
    r"noxfile|\.eslintrc|\.prettierrc|ruff\.toml|setup\.cfg|tests?/|spec/|__tests__/|.*\.test\.|.*\.spec\.|.*_test\.go$|test_.*\.py$|"
    r"fixtures/|docs?/|\.changeset/|changelog\.d/|newsfragments/|\.changes/|releasenotes/)"
    # project docs by whole file name only, so src/history.js or app/news/page.tsx still count as code
    r"|(^|/)(README|CONTRIBUTING|CHANGELOG|CHANGES|HISTORY|NEWS|LICENSE|COPYING|AUTHORS|CODE_OF_CONDUCT|SECURITY)(\.(md|markdown|rst|txt|adoc))?$", re.I)
INTERNAL_SUBJ = re.compile(r"^(chore|ci|test|tests|style|refactor|docs|build)(\(|:|\b)|^(bump|release|prepare release|version)\b.*\d+\.\d+|\b(typo|lint|format|formatting|reformat|bump deps|update deps|dependabot)\b", re.I)
USER_SUBJ = re.compile(r"^(feat|fix|perf|security)(\(|!|:|\b)|\b(add|added|support|fix|fixed|fixes|remove|removed|deprecate|breaking|faster|speed|rename|default|option|flag|command)\b", re.I)

def commits(repo, since, maxn, rng=None):
    rng = rng or (f"{since}..HEAD" if since else "HEAD")
    raw = sh(repo, "log", "--no-merges", f"--max-count={maxn}", "--date=short",
             "--format=%x1e%H%x1f%ad%x1f%an%x1f%s%x1f%b%x1d", "--name-only", rng)
    out = []
    for block in raw.split("\x1e"):
        if not block.strip():
            continue
        head, _, files = block.partition("\x1d")
        parts = head.split("\x1f")
        if len(parts) < 5:
            continue
        h, date, author, subj, body = parts[:5]
        fl = [f.strip() for f in files.strip().splitlines() if f.strip()]
        all_internal = bool(fl) and all(INTERNAL_PATHS.search(f) for f in fl)
        revert_of = re.search(r"This reverts commit ([0-9a-f]{7,40})", body)
        hint = "revert" if (subj.lower().startswith("revert") or revert_of) else \
               "internal (paths)" if all_internal else \
               "internal (subject)" if INTERNAL_SUBJ.search(subj) and not USER_SUBJ.search(subj) else \
               "user-visible?" if USER_SUBJ.search(subj) else "unclear"
        out.append({"hash": h[:8], "date": date, "author": author, "subject": subj,
                    "body": body.strip().split("\n\n")[0], "files": fl, "hint": hint,
                    "reverts": revert_of.group(1)[:8] if revert_of else None})
    return out

# ---------------------------------------------------------------- report

def main():
    args = sys.argv[1:]
    repo = pathlib.Path(args[0]) if args and not args[0].startswith("--") else pathlib.Path.cwd()
    since = None; maxn = 60
    if "--since" in args: since = args[args.index("--since") + 1]
    if "--max" in args: maxn = int(args[args.index("--max") + 1])
    top = sh(repo, "rev-parse", "--show-toplevel")
    if not top:
        print("not a git repository:", repo); sys.exit(1)
    repo = pathlib.Path(top)
    src, ver = detect_version(repo)
    vtags = version_tags(repo)
    last_tag = vtags[0] if vtags else ""
    head_date = sh(repo, "log", "-1", "--format=%ad", "--date=short")
    dirty = sh(repo, "status", "--porcelain")
    cl = find_changelog(repo)
    cl_rel = str(cl.relative_to(repo)) if cl else ""
    others = [c for c in all_changelogs(repo) if c != cl_rel]
    cl_lines = cl.read_text(errors="replace").splitlines() if cl else []
    sections, fmt, nlines, style = parse_changelog(cl) if cl else ([], "none", 0, {})
    last_released = next((s for s in sections if s["version"] and s["version"] != "Unreleased"), None)
    mech = detect_mechanism(repo)
    br = branch_context(repo)
    cov = coverage(repo, sections, cl_lines, cl_rel, vtags)
    elsewhere = [t for t in version_tags(repo, merged=False) if not last_tag or vkey(tag_version(t)) > vkey(tag_version(last_tag))]

    # buckets of commits to read: one per release the changelog is missing, then the unreleased tail
    if since:
        buckets = [(f"since {since}", f"{since}..HEAD", True)]
    else:
        buckets, prev, miss = [], cov["anchor"], cov["missing"]
        for i, (t, p, date, _) in enumerate(miss):
            # list commits for the newest three missing releases; older ones get a count and the command
            buckets.append((f"released in {t} ({date}), no section yet", f"{p or prev}..{t}" if (p or prev) else t, i >= len(miss) - 3))
            prev = t
        tail = prev or ""
        buckets.append((f"after {tail[:12] if len(tail) == 40 else tail} (unreleased)" if tail else "all history (unreleased)",
                        f"{tail}..HEAD" if tail else "HEAD", True))

    print(f"# Changelog context for {repo.name}\n")
    print("## How this repo records changes\n")
    for m in mech:
        print(f"- **{m['tool']}** ({m['kind']}, goes in {m['where']}): {m['how']}")
    if mech[0]["kind"] != "manual" and cl:
        print(f"- {cl_rel} exists but is written by the tool above; edit it by hand only if its recent history (below) shows hand edits between releases.")
    rules = written_rules(repo)
    if rules:
        print("- Written rules that mention the changelog or not committing. Read each in its file, with the lines around it, and follow them:")
        for x in rules[:12]:
            print(f"  - {x}")
        if len(rules) > 12: print(f"  - ... and {len(rules) - 12} more mention(s)")
    if cl:
        touches = sh(repo, "log", "-6", "--date=short", "--format=%x1e%h %ad %s", "--numstat", "--full-diff", "--", cl_rel).split("\x1e")[1:]
        if touches:
            print(f"- Last commits that touched {cl_rel}, with the lines they added to it and removed from it (copy the pattern: "
                  "entries land with each change or only at release, with the code or on their own; removed lines can mean the current section gets rewritten):")
            for t in touches:
                head, *stats = t.strip().splitlines()
                rows = [s.split("\t") for s in stats if s.count("\t") == 2]
                own = next((f"+{a} -{d}, " for a, d, f in rows if f == cl_rel), "")
                n = sum(f != cl_rel for _, _, f in rows)
                print(f"  - {head} ({own}{f'with {n} other file(s)' if n else 'changelog only'})")
    if others:
        print(f"- Other changelogs (monorepo): {', '.join(others[:12])}{' ...' if len(others) > 12 else ''}. Update the one whose folder holds the files you changed.")

    print("\n## Changelog vs git\n")
    print(f"- The changelog is complete up to {cov['anchor_desc']}.")
    if cov["missing"] and mech[0]["kind"] == "manual":
        print(f"- **{len(cov['missing'])} release(s) since then have no section** (oldest first). Add one section per release, "
              "dated with the tag's date, built from that release's commits below. If `[Unreleased]` already holds entries, "
              "move the ones that shipped in these releases into their sections instead of duplicating them.")
    elif cov["missing"]:
        print(f"- {len(cov['missing'])} release(s) since then have no section, but {mech[0]['tool']} owns that file, so leave the "
              "gap to the release tool and record only the new work the way the first section says:")
        for t, p, date, n in cov["missing"]:
            print(f"  - {t} ({date}): {n} commit(s) in `{p or cov['anchor'] or ''}..{t}`")
    if cov["older_missing"]:
        print(f"- Older tags with no section: {', '.join(cov['older_missing'][:8])}. Leave history alone unless the user asks.")
    if elsewhere:
        print(f"- Newer releases exist on other branches but not in this one: {', '.join(elsewhere[:5])}. Don't write sections "
              "for those versions here, and don't reuse their numbers.")
    if br["default"] and cl_rel and br["current"] != br["default"] and _ref(repo, br["default"]):
        theirs = sh(repo, "show", f"{_ref(repo, br['default'])}:{cl_rel}")
        if theirs:
            mine = {s["title"] for s in sections}
            extra = [s["title"] for s in parse_changelog(cl, theirs)[0] if s["title"] not in mine]
            if extra:
                print(f"- `{br['default']}`'s copy of {cl_rel} has sections this branch lacks: {', '.join(f'`{x}`' for x in extra[:5])}. "
                      f"Those are already recorded there; don't recreate them. Add only this branch's own changes, and expect to resolve "
                      f"{cl_rel} when the branch is merged or rebased.")
    if not cov["missing"] and not elsewhere:
        print("- No released versions are missing.")

    date_headed = fmt == "date-stamped headings"
    print("\n## Version\n")
    if date_headed: print(f"- In {cl_rel} every section is headed by date. New work goes under today's date, in the shape of "
                          f"`{next(s['title'] for s in sections if s['date'])}`, whatever version the tags or a manifest give.")
    if ver: print(f"- Version source: {src} -> **{ver}**")
    elif vtags and not date_headed: print(f"- Version source: no version file found, but version tags exist (latest {last_tag}): the project is versioned. Use `[X.Y.Z] - <date>` headings that match the tags, not dates.")
    elif not date_headed: print("- Version source: none found (project does not declare a version; use date-stamped headings)")
    print(f"- Latest version tag reachable from HEAD: {f'{last_tag} ({tag_date(repo, last_tag)})' if last_tag else 'none'}")
    nv, tv = norm(ver), tag_version(last_tag) if last_tag else None
    released_elsewhere = nv and any(tag_version(t) == nv for t in version_tags(repo, merged=False))
    if date_headed:
        pass  # no version heading to choose
    elif nv and released_elsewhere:
        print(f"- {ver} is already tagged on another branch: it is not this work's version. New entries go under `[Unreleased]`.")
    elif nv and tv and vkey(nv) > vkey(tv):
        print(f"- Manifest ({ver}) is ahead of the latest tag ({tv}): a release of **{ver}** is in progress. New entries go under "
              f"`[{ver}] - <today>`, or into that section if it already exists.")
    elif nv and tv and nv == tv:
        print("- Manifest version equals the latest tag: new work goes under `[Unreleased]` unless the user is releasing now.")
    elif nv and tv:
        print(f"- Manifest ({ver}) is behind the latest tag ({tv}); one of them is stale. New entries go under `[Unreleased]`, "
              "and don't create a heading for either number.")
    if br["name_version"] and norm(br["name_version"]) not in (nv, None):
        print(f"- The branch name says {br['name_version']} but the manifest says {ver}; trust the manifest and tags.")
    print(f"- Today: {datetime.date.today().isoformat()}; HEAD commit date: {head_date}")
    print(f"- Working tree: {'clean' if not dirty else 'DIRTY, uncommitted changes present:'}")
    if dirty: print("  " + "\n  ".join(dirty.splitlines()[:15]))

    print("\n## Existing changelog\n")
    if cl:
        print(f"- File: {cl_rel} ({nlines} lines), format: {fmt}")
        for s in sections[:8]:
            print(f"- line {s['line']}: `{s['title']}`" + (f" ({', '.join(s['subheads'])})" if s['subheads'] else ""))
        if last_released: print(f"- Last released section: {last_released['version']} ({last_released['date'] or 'no date'})")
        manual = mech[0]["kind"] == "manual"  # house style only matters when you write the file yourself
        if manual and sections and fmt not in ("keep-a-changelog", "date-stamped headings"):
            print(f"- House style: copy the heading shape of `{sections[0]['title']}` exactly"
                  + (f" and use its group names ({', '.join(style['groups'])})" if style["groups"] else ""))
        if manual and style["cites"]: print("- Existing entries cite PRs or commits; keep doing that for new entries.")
        if manual and style["bullet"] != "-": print(f"- Bullets use `{style['bullet']}`.")
        if manual and style["link_refs"]: print("- Has a link-reference block at the bottom; add a line for any new version.")
        if manual and style["oldest_first"]: print("- Oldest section is first: append new sections at the end.")
        for fact in layout_facts(sections, cl_lines, style["oldest_first"]) if manual else []:
            print(f"- {fact}")
        recent = recent_entries(sections, cl_lines, style["oldest_first"]) if manual else []
        if recent:
            print("- Recent entries. Copy their form (opening word and tense, length, whether and how far they nest):\n")
            print("\n".join(f"    {l}" for e in recent for l in e) + "\n")
        if date_headed:
            print("- Date-headed: unrecorded commits go in one section per day that had user-visible changes, dated with that day.")
    else:
        print("- No changelog file found." + (" Create CHANGELOG.md (Keep a Changelog layout) if the change is worth recording." if mech[0]["kind"] == "manual" else ""))

    print("\n## Branch\n")
    print(f"- On `{br['current']}`; default branch `{br['default'] or 'unknown'}`" + (f", integration branch `{br['develop']}`" if br["develop"] else "")
          + (f". {len(br['only_here'])} commit(s) exist only on this branch (marked below)." if br["only_here"] else "."))
    print(f"- Merge style on `{br['default']}`: {br['merge_style']}")
    c, n = br["conventional"]
    if n: print(f"- Conventional Commit subjects: {c} of the last {n}")

    print("\n## Unrecorded commits, by release (newest first, merges left out)\n")
    print("Hints are heuristics from paths and subjects. Your own knowledge of what you just built outranks them.\n")
    per = max(15, maxn // sum(1 for b in buckets if b[2]))
    reverted = set()
    for label, rng, detail in buckets:
        total = int(sh(repo, "rev-list", "--count", "--no-merges", rng) or 0)
        if not detail:
            print(f"### {label}: {total} commit(s), list them with `git log --oneline --no-merges {rng}`\n")
            continue
        cs = commits(repo, None, per, rng)
        print(f"### {label}: {total} commit(s)" + (f", newest {per} shown; see the rest with `git log --oneline {rng}`" if total > per else "") + "\n")
        for c in cs:
            mine = any(h.startswith(c["hash"]) for h in br["only_here"])
            print(f"- `{c['hash']}` {c['date']} **{c['subject']}** [{c['hint']}" + (f", reverts {c['reverts']}" if c['reverts'] else "")
                  + (", this branch only" if mine else "") + "]")
            if c["body"]: print(f"  - body: {c['body'][:200].replace(chr(10), ' ')}")
            print(f"  - files: {', '.join(c['files'][:8])}" + (" ..." if len(c['files']) > 8 else ""))
            if c["reverts"]: reverted.add(c["reverts"])
        print()
    if reverted: print(f"Reverted commits (drop their entries): {', '.join(sorted(reverted))}")

if __name__ == "__main__":
    main()
