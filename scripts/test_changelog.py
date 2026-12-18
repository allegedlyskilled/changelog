#!/usr/bin/env python3
"""Tests for the changelog scripts. Run: python3 scripts/test_changelog.py"""
import json, pathlib, shutil, subprocess, sys, tempfile, unittest, weakref

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import changelog_context as cc  # noqa: E402
import check_entries as ce  # noqa: E402

def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)

class Repo:
    def __init__(self):
        self.path = pathlib.Path(tempfile.mkdtemp())
        weakref.finalize(self, shutil.rmtree, self.path, True)
        git(self.path, "init", "-q", "-b", "main")
        git(self.path, "config", "user.name", "T"); git(self.path, "config", "user.email", "t@example.com")
        git(self.path, "config", "commit.gpgsign", "false")
    def write(self, rel, text):
        p = self.path / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text); return self
    def commit(self, msg):
        git(self.path, "add", "-A"); git(self.path, "commit", "-qm", msg); return self
    def hook(self, event):
        r = subprocess.run([sys.executable, str(HERE / "changelog_hook.py")], input=json.dumps({"cwd": str(self.path), **event}),
                           capture_output=True, text=True)
        self.assert_ok = r.returncode == 0
        return json.loads(r.stdout) if r.stdout.strip() else None

KAC = "# Changelog\n\n## [Unreleased]\n\n## [1.0.0] - 2025-01-01\n\n### Added\n- First release.\n"

class Mechanism(unittest.TestCase):
    def tools(self, repo):
        return [m["tool"] for m in cc.detect_mechanism(repo.path)]

    def test_manual(self):
        self.assertEqual(self.tools(Repo().write("CHANGELOG.md", KAC)), ["hand-edited"])

    def test_changesets_first(self):
        r = Repo().write(".changeset/config.json", "{}").write("package.json", '{"devDependencies": {"semantic-release": "1"}}')
        self.assertEqual(self.tools(r), ["changesets", "semantic-release"])

    def test_towncrier_directory_and_types(self):
        r = Repo().write("pyproject.toml", '[tool.towncrier]\ndirectory = "changes"\n\n[[tool.towncrier.type]]\ndirectory = "security"\nname = "Security"\n')
        m = cc.detect_mechanism(r.path)[0]
        self.assertEqual((m["tool"], m["where"]), ("towncrier", "changes/"))
        self.assertIn("security", m["how"])

    def test_generated_tools(self):
        self.assertEqual(self.tools(Repo().write(".release-please-manifest.json", '{".": "1.0.0"}')), ["release-please"])
        self.assertEqual(self.tools(Repo().write("cliff.toml", "")), ["git-cliff"])
        self.assertEqual(self.tools(Repo().write(".github/release.yml", "")), ["GitHub release notes"])

    def test_release_notes_keep_hand_edited_changelog_first(self):
        r = Repo().write(".github/release.yml", "").write("CHANGELOG.md", KAC)
        self.assertEqual(self.tools(r), ["hand-edited", "GitHub release notes"])

    def test_code_paths_not_internal(self):
        for p in ("src/history.js", "app/news/page.tsx", "lib/license_check.py"):
            self.assertIsNone(cc.INTERNAL_PATHS.search(p), p)
        for p in ("README.md", "docs/guide.md", "pkg/CHANGELOG.md", "tests/test_a.py", "LICENSE"):
            self.assertIsNotNone(cc.INTERNAL_PATHS.search(p), p)
        self.assertEqual(self.tools(Repo().write("pyproject.toml", "[tool.commitizen]\n")), ["commitizen"])

    def test_is_changelog_path(self):
        r = Repo().write(".changeset/config.json", "{}")
        mech = cc.detect_mechanism(r.path)
        self.assertTrue(cc.is_changelog_path(".changeset/brave-cats.md", mech))
        self.assertFalse(cc.is_changelog_path(".changeset/README.md", mech))
        self.assertTrue(cc.is_changelog_path("packages/a/CHANGELOG.md", mech))
        self.assertFalse(cc.is_changelog_path("src/app.js", mech))

class Branches(unittest.TestCase):
    def test_branch_facts(self):
        r = Repo().write("a.txt", "1").commit("one")
        base = subprocess.run(["git", "-C", str(r.path), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        git(r.path, "checkout", "-qb", "feat/x"); r.write("a.txt", "2").commit("two")
        b = cc.branch_context(r.path)
        self.assertEqual((b["default"], b["merge_base"], len(b["only_here"])), ("main", base, 1))

    def test_gitflow_parent_is_develop(self):
        r = Repo().write("a.txt", "1").commit("one")
        git(r.path, "checkout", "-qb", "develop"); r.write("a.txt", "2").commit("two")
        git(r.path, "checkout", "-qb", "feature/y")
        self.assertEqual(cc.branch_context(r.path)["parent"], "develop")

    def test_release_branch_name_is_only_a_hint(self):
        r = Repo().write("pyproject.toml", '[project]\nversion = "2.4.0"\n').commit("one")
        git(r.path, "checkout", "-qb", "release/2.3.0")
        self.assertIn("trust the manifest", report(r))

def stale(default_moves_on=False):
    """main: changelog stops at 1.0.0 while v1.1.0 and v1.2.0 were tagged; feat/json branches off after v1.2.0."""
    r = Repo().write("pyproject.toml", '[project]\nversion = "1.0.0"\n').write("CHANGELOG.md", KAC).write("app.py", "0").commit("Release 1.0.0")
    git(r.path, "tag", "v1.0.0")
    r.write("CHANGELOG.md", KAC.replace("## [Unreleased]\n", "## [Unreleased]\n\n### Added\n- Export to CSV.\n"))
    r.write("app.py", "1").commit("Add CSV export")
    r.write("pyproject.toml", '[project]\nversion = "1.1.0"\n').commit("Bump to 1.1.0"); git(r.path, "tag", "v1.1.0")
    r.write("app.py", "2").commit("Fix crash on empty file")
    r.write("pyproject.toml", '[project]\nversion = "1.2.0"\n').commit("Bump to 1.2.0"); git(r.path, "tag", "v1.2.0")
    git(r.path, "checkout", "-qb", "feat/json"); r.write("app.py", "3").commit("Add --json output")
    if default_moves_on:
        git(r.path, "checkout", "-q", "main")
        r.write("CHANGELOG.md", "# Changelog\n\n## [1.3.0] - 2025-06-01\n\n### Added\n- Dark mode.\n\n" + KAC.split("\n", 2)[2])
        r.write("app.py", "9").commit("Release 1.3.0"); git(r.path, "tag", "v1.3.0")
        git(r.path, "checkout", "-q", "feat/json")
    return r

def report(r):
    return subprocess.run([sys.executable, str(HERE / "changelog_context.py"), str(r.path)], capture_output=True, text=True).stdout

class Coverage(unittest.TestCase):
    def test_stale_changelog_on_feature_branch(self):
        r = stale(); out = report(r)
        self.assertIn("complete up to tag v1.0.0", out)
        self.assertIn("2 release(s) since then have no section", out)
        self.assertLess(out.index("released in v1.1.0"), out.index("released in v1.2.0"))
        self.assertIn("Add CSV export", out.split("released in v1.1.0")[1].split("###")[0])
        self.assertIn("Fix crash on empty file", out.split("released in v1.2.0")[1].split("###")[0])
        tail = out.split("after v1.2.0 (unreleased)")[1]
        self.assertIn("Add --json output** [user-visible?, this branch only]", tail)
        self.assertIn("Manifest version equals the latest tag", out)

    def test_newer_release_on_default_branch(self):
        out = report(stale(default_moves_on=True))
        self.assertIn("Newer releases exist on other branches but not in this one: v1.3.0", out)
        self.assertIn("has sections this branch lacks: `[1.3.0] - 2025-06-01`", out)
        self.assertIn("2 release(s) since then have no section", out)

    def test_no_default_branch_same_answer(self):
        r = stale(); git(r.path, "branch", "-m", "main", "trunk-old")
        out = report(r)
        self.assertIn("2 release(s) since then have no section", out)
        self.assertIn("after v1.2.0 (unreleased)", out)

    def test_up_to_date(self):
        r = Repo().write("CHANGELOG.md", KAC).write("a", "1").commit("one"); git(r.path, "tag", "v1.0.0")
        r.write("a", "2").commit("Add thing")
        out = report(r)
        self.assertIn("No released versions are missing", out)
        self.assertIn("after v1.0.0 (unreleased): 1 commit(s)", out)

    def test_untagged_versions_anchor_on_heading_commit(self):
        r = Repo().write("a", "1").commit("one")
        r.write("CHANGELOG.md", "# Changelog\n\n## [0.9.0] - 2025-01-01\n\n- First.\n").commit("Add changelog for 0.9.0")
        r.write("a", "2").commit("Add thing")
        out = report(r)
        self.assertIn("the commit that added `[0.9.0] - 2025-01-01`", out)
        self.assertIn("1 commit(s)", out)

    def test_no_changelog_with_tags_does_not_backfill(self):
        r = Repo().write("a", "1").commit("one"); git(r.path, "tag", "v1.0.0")
        r.write("a", "2").commit("two"); git(r.path, "tag", "v1.1.0"); r.write("a", "3").commit("Add thing")
        out = report(r)
        self.assertNotIn("have no section", out)
        self.assertIn("the latest release, tag v1.1.0", out)
        self.assertIn("after v1.1.0 (unreleased): 1 commit(s)", out)

    def test_date_headed_with_tags_does_not_backfill(self):
        r = Repo().write("CHANGELOG.md", "# Changelog\n\n## 2025-01-01\n\n- First.\n").write("a", "1").commit("one")
        git(r.path, "tag", "v1.0.0"); r.write("a", "2").commit("two"); git(r.path, "tag", "v1.1.0")
        r.write("a", "3").commit("Add thing")
        out = report(r)
        self.assertNotIn("have no section", out)
        self.assertIn("after v1.1.0 (unreleased): 1 commit(s)", out)
        self.assertIn("every section is headed by date", out); self.assertNotIn("X.Y.Z", out)

    def test_date_headings_win_over_a_manifest_version(self):
        r = Repo().write("CHANGELOG.md", "# Changelog\n\n## [Unreleased]\n\n## 2025-01-01\n\n- First.\n").write("VERSION", "1.0.0\n").commit("one")
        git(r.path, "tag", "v1.0.0"); r.write("VERSION", "1.1.0\n").commit("two")
        out = report(r)
        self.assertIn("every section is headed by date", out)
        self.assertNotIn("New entries go under", out); self.assertNotIn("goes under `[Unreleased]`", out)

    def test_prerelease_tags_do_not_split_a_release(self):
        r = Repo().write("CHANGELOG.md", KAC).write("a", "1").commit("one"); git(r.path, "tag", "v1.0.0")
        r.write("a", "2").commit("Add x"); git(r.path, "tag", "v1.1.0-rc.1")
        r.write("a", "3").commit("Fix y"); git(r.path, "tag", "v1.1.0")
        out = report(r)
        self.assertIn("1 release(s) since then have no section", out)
        self.assertIn("v1.1.0 (", out); self.assertNotIn("released in v1.1.0-rc.1", out)
        self.assertIn("released in v1.1.0", out); self.assertIn("no section yet: 2 commit(s)", out)

    def test_tool_owned_changelog_is_not_backfilled(self):
        r = Repo().write("cliff.toml", "").write("CHANGELOG.md", KAC).write("a", "1").commit("one"); git(r.path, "tag", "v1.0.0")
        r.write("a", "2").commit("feat: x"); git(r.path, "tag", "v1.1.0")
        out = report(r)
        self.assertIn("git-cliff owns that file", out); self.assertNotIn("Add one section per release", out)

    def test_long_gaps_list_only_recent_releases(self):
        r = Repo().write("CHANGELOG.md", KAC).write("a", "0").commit("one"); git(r.path, "tag", "v1.0.0")
        for i in range(1, 6):
            r.write("a", str(i)).commit(f"Change {i}"); git(r.path, "tag", f"v1.{i}.0")
        out = report(r)
        self.assertIn("released in v1.1.0 (", out)
        self.assertIn("list them with `git log --oneline --no-merges v1.0.0..v1.1.0`", out)
        self.assertIn("Change 5", out); self.assertNotIn("Change 1**", out)

    def test_prerelease_sorts_before_release(self):
        self.assertLess(cc.vkey("1.2.0-rc.1"), cc.vkey("1.2.0"))
        self.assertEqual(cc.norm("v1.2"), "1.2.0")

    def test_squash_style(self):
        r = Repo()
        for i in range(4):
            r.write("a.txt", str(i)).commit(f"Change {i} (#{i + 10})")
        self.assertIn("squash", cc.branch_context(r.path)["merge_style"])

class Parsing(unittest.TestCase):
    def test_h1_generated_headings(self):
        r = Repo().write("CHANGELOG.md", "# [2.0.0](https://x/compare/v1.0.0...v2.0.0) (2025-02-01)\n\n### Features\n\n* thing ([abc1234](https://x/commit/abc1234))\n\n# [1.0.0](https://x) (2025-01-01)\n\n### Bug Fixes\n\n* other\n")
        secs, fmt, _, style = cc.parse_changelog(r.path / "CHANGELOG.md")
        self.assertEqual([s["version"] for s in secs], ["2.0.0", "1.0.0"])
        self.assertIn("generated style", fmt)
        self.assertTrue(style["cites"]); self.assertEqual(style["bullet"], "*")

    def test_changesets_layout(self):
        r = Repo().write("CHANGELOG.md", "# slugkit\n\n## 1.2.0\n\n### Minor Changes\n\n- abc1234: Add `sep` option.\n\n## 1.1.0\n\n### Patch Changes\n\n- Fix x.\n")
        secs, fmt, _, _ = cc.parse_changelog(r.path / "CHANGELOG.md")
        self.assertEqual([s["version"] for s in secs], ["1.2.0", "1.1.0"])

    def test_rst(self):
        r = Repo().write("CHANGES.rst", "Changes\n=======\n\n1.1.0 (2025-03-01)\n------------------\n\n- Fixed it.\n\n1.0.0 (2025-01-01)\n------------------\n\n- First.\n")
        secs, fmt, _, _ = cc.parse_changelog(r.path / "CHANGES.rst")
        self.assertEqual([(s["version"], s["date"]) for s in secs], [("1.1.0", "2025-03-01"), ("1.0.0", "2025-01-01")])

    def test_keep_a_changelog(self):
        r = Repo().write("CHANGELOG.md", KAC)
        secs, fmt, _, _ = cc.parse_changelog(r.path / "CHANGELOG.md")
        self.assertEqual(fmt, "keep-a-changelog")

    def test_version_tags_skip_other_tags(self):
        r = Repo().write("a", "1").commit("one")
        git(r.path, "tag", "v1.0.0"); r.write("a", "2").commit("two"); git(r.path, "tag", "deploy-prod")
        self.assertEqual(cc.version_tags(r.path), ["v1.0.0"])

class HouseRules(unittest.TestCase):
    def test_recent_entries_shown_whole_from_released_sections(self):
        r = Repo().write("CHANGELOG.md", "# Changelog\n\n## [Unreleased]\n\n### Added\n- Draft.\n\n## [1.1.0] - 2025-02-01\n\n### Changed\n"
                         "- Moved settings to one file.\n  - Old files are read once.\n\n  - Nothing is deleted.\n\n"
                         "## [1.0.0] - 2025-01-01\n\n### Added\n- Added search.\n- Added tags.\n- Added sync.\n").commit("one")
        shown = report(r).split("Recent entries")[1].split("## Branch")[0]
        self.assertIn("    - Moved settings to one file.\n      - Old files are read once.\n      - Nothing is deleted.\n    - Added search.\n    - Added tags.\n", shown)
        self.assertNotIn("Draft", shown); self.assertNotIn("Added sync", shown)

    def test_recent_entries_oldest_first(self):
        r = Repo().write("CHANGELOG.md", "# Changelog\n\n## 1.0.0\n\n- A.\n- B.\n- C.\n\n## 1.1.0\n\n- Newest.\n").commit("one")
        self.assertIn("    - Newest.\n    - A.\n    - B.\n", report(r))

    def test_layout_facts(self):
        r = Repo().write("CHANGELOG.md", "# Changelog\n\n## 2025-01-03\n\n- Added a.\n  - x\n  - y\n\n## 2025-01-02\n\n- Fixed b.\n  - x\n\n## 2025-01-01\n\n- Added c.\n").commit("one")
        out = report(r)
        self.assertIn("2 of the newest 3 entries have sub-bullets, 1 to 2 each", out)
        self.assertIn("no group headings", out)
        self.assertIn("No entry uses backticks or links", out)

    def test_layout_facts_quiet_when_the_file_has_them(self):
        r = Repo().write("CHANGELOG.md", "# Changelog\n\n## 2025-01-01\n\n### Added\n- `a`.\n- [b](https://x).\n- c.\n").commit("one")
        out = report(r)
        self.assertNotIn("no group headings", out); self.assertNotIn("No entry uses", out); self.assertNotIn("sub-bullets,", out)

    def test_changelog_commits_show_rewrites_and_company(self):
        r = Repo().write("CHANGELOG.md", "# Changelog\n\n## 2025-01-01\n\n- Added a.\n").commit("one")
        r.write("CHANGELOG.md", "# Changelog\n\n## 2025-01-01\n\n- Added a and b.\n").write("b.py", "1").commit("Add b")
        out = report(r)
        self.assertIn("Add b (+1 -1, with 1 other file(s))", out)
        self.assertIn("one (+5 -0, changelog only)", out)

    def test_never_commit_rule_is_listed(self):
        r = Repo().write("CHANGELOG.md", KAC).write("AGENTS.md", "Agents never run git commit.\nBe kind.\n").commit("one")
        out = report(r)
        self.assertIn("AGENTS.md:1: Agents never run git commit.", out); self.assertNotIn("Be kind", out)

    def test_written_rules_are_listed(self):
        r = Repo().write("CHANGELOG.md", KAC).write("CONTRIBUTING.md", "# Contributing\n\nBe kind.\n\n## Changelog\n\nUse short entries.\n")
        r.write(".coderabbit.yaml", "reviews:\n  path_instructions:\n    - path: CHANGELOG.md\n").commit("one")
        out = report(r)
        self.assertIn("CONTRIBUTING.md:5: ## Changelog", out)
        self.assertIn(".coderabbit.yaml:3: - path: CHANGELOG.md", out)
        self.assertNotIn("Be kind", out)

    def test_no_written_rules_no_section(self):
        self.assertNotIn("Written rules", report(Repo().write("CHANGELOG.md", KAC).commit("one")))

class Commits(unittest.TestCase):
    def test_oldest_and_empty_commits_kept(self):
        r = Repo().write("a", "1").commit("one")
        git(r.path, "commit", "-q", "--allow-empty", "-m", "empty")
        r.write("a", "2").commit("Fix the thing")
        self.assertEqual([c["subject"] for c in cc.commits(r.path, None, 10)], ["Fix the thing", "empty", "one"])

class Lint(unittest.TestCase):
    def hits(self, text, labels=()):
        return [h for _, _, hs in ce.lint([("x", text)], labels) for h in hs]

    def test_clean_entry(self):
        self.assertEqual(self.hits("- `--dry-run` prints the URL, timeout and retries instead of fetching."), [])
        self.assertEqual(self.hits("- The cursor no longer jumps to the end of the line."), [])
        self.assertEqual(self.hits("- Cursor position is kept after undo."), [])
        self.assertEqual(self.hits("- Install the plugin from the Claude Code marketplace."), [])
        self.assertEqual(self.hits("- **Breaking**: `--out` is now required."), [])

    def test_tells(self):
        h = " ".join(self.hits("- Added a robust, seamless export — ensuring users can leverage it!"))
        for want in ("hype", "AI vocabulary", "em or en dash", "exclamation mark"):
            self.assertIn(want, h)
        self.assertTrue(self.hits("- Faster sync, ensuring nothing is lost."))
        self.assertTrue(self.hits("- It's not just faster, it's better."))
        self.assertTrue(self.hits("- Written with Claude."))
        self.assertTrue(self.hits("- **Performance:** faster."))

    def test_code_spans_and_house_labels_ignored(self):
        self.assertEqual(self.hits("- New `--robust` flag."), [])
        self.assertEqual(self.hits("- **cli:** add `--json`", labels={"cli:"}), [])

class Hook(unittest.TestCase):
    def test_quiet_without_changelog(self):
        r = Repo().write("a.py", "1").commit("one").write("a.py", "2")
        self.assertIsNone(r.hook({"hook_event_name": "Stop"}))

    def test_uncommitted_work_is_quiet_until_committed(self):
        r = Repo().write("CHANGELOG.md", KAC).write("app.py", "1").commit("one").write("app.py", "2").write("cli.py", "1")
        self.assertIsNone(r.hook({"hook_event_name": "Stop"}))  # mid-session: every reply ends in Stop
        r.commit("two")
        self.assertIn("cli.py", r.hook({"hook_event_name": "Stop"})["reason"])

    def test_uncommitted_entry_counts_as_done(self):
        day = "# Changelog\n\n## 2025-01-01\n\n- Added a.\n"
        r = Repo().write("CHANGELOG.md", day).write("app.py", "1").commit("one").write("app.py", "2").commit("two")
        r.write("CHANGELOG.md", day.replace("Added a.", "Added a and b."))  # the day's section rewritten, left for the developer
        self.assertIsNone(r.hook({"hook_event_name": "Stop"}))

    def test_missing_entry_claude_then_quiet(self):
        r = Repo().write("CHANGELOG.md", KAC).write("app.py", "1").commit("one").write("app.py", "2").commit("two")
        out = r.hook({"hook_event_name": "Stop", "stop_hook_active": False})
        self.assertEqual(out["decision"], "block"); self.assertIn("app.py", out["reason"])
        self.assertIsNone(r.hook({"hook_event_name": "Stop"}))  # said once for this state
        self.assertIsNone(r.hook({"hook_event_name": "Stop", "stop_hook_active": True}))

    def test_entry_written_after_the_hook_is_still_linted(self):
        r = Repo().write("CHANGELOG.md", KAC).write("app.py", "1").commit("one").write("app.py", "2").commit("two")
        self.assertIn("no changelog entry", r.hook({"hook_event_name": "Stop"})["reason"])
        # the agent continues, writes a hypey entry, and stops again with stop_hook_active set
        r.write("CHANGELOG.md", KAC.replace("## [Unreleased]\n", "## [Unreleased]\n\n### Fixed\n- Robust saving — seamless.\n"))
        again = {"hook_event_name": "Stop", "stop_hook_active": True}
        self.assertIn("rewording", r.hook(again)["reason"])
        self.assertIsNone(r.hook(again))  # same hits: not again
        r.write("CHANGELOG.md", KAC).write("cli.py", "1")  # entry dropped, new file: no gap nagging while active
        self.assertIsNone(r.hook(again))

    def test_works_in_a_worktree(self):
        r = Repo().write("CHANGELOG.md", KAC).write("app.py", "1").commit("one")
        wt = Repo()  # only for a temp dir that gets cleaned up
        git(r.path, "worktree", "add", "-q", str(wt.path / "wt"))
        (wt.path / "wt" / "app.py").write_text("2")
        git(wt.path / "wt", "commit", "-qam", "two")
        ev = {"hook_event_name": "Stop", "cwd": str(wt.path / "wt")}
        run = lambda: subprocess.run([sys.executable, str(HERE / "changelog_hook.py")], input=json.dumps(ev),
                                     capture_output=True, text=True)
        first, second = run(), run()
        self.assertEqual(first.returncode, 0, first.stderr); self.assertIn("app.py", first.stdout)
        self.assertEqual(second.stdout, "")

    def test_cursor_format(self):
        r = Repo().write("CHANGELOG.md", KAC).write("app.py", "1").commit("one").write("app.py", "2").commit("two")
        out = r.hook({"hook_event_name": "stop", "status": "completed", "loop_count": 0, "workspace_roots": [str(r.path)]})
        self.assertIn("followup_message", out)
        self.assertIsNone(r.hook({"hook_event_name": "stop", "status": "aborted"}))

    def test_internal_only_is_quiet(self):
        r = Repo().write("CHANGELOG.md", KAC).write("tests/test_a.py", "1").commit("one").write("tests/test_a.py", "2")
        self.assertIsNone(r.hook({"hook_event_name": "Stop"}))

    def test_clean_entry_is_quiet_and_tells_are_flagged(self):
        r = Repo().write("CHANGELOG.md", KAC).write("app.py", "1").commit("one").write("app.py", "2")
        r.write("CHANGELOG.md", KAC.replace("## [Unreleased]\n", "## [Unreleased]\n\n### Fixed\n- Saving no longer drops the last line.\n"))
        self.assertIsNone(r.hook({"hook_event_name": "Stop"}))
        r.write("CHANGELOG.md", KAC.replace("## [Unreleased]\n", "## [Unreleased]\n\n### Fixed\n- Robust saving — seamless.\n"))
        out = r.hook({"hook_event_name": "Stop"})
        self.assertIn("rewording", out["reason"]); self.assertNotIn("no changelog entry", out["reason"])

    def test_committed_work_counts_and_fragments(self):
        r = Repo().write(".changeset/config.json", "{}").write("src/a.js", "1").commit("one")
        r.write("src/a.js", "2").commit("feat: two")  # no remote: everything since the changelog was touched
        out = r.hook({"hook_event_name": "Stop"})
        self.assertIn("changesets", out["reason"])
        r.write(".changeset/brave-cats.md", '---\n"pkg": minor\n---\n\nSlugs keep their case with `lowercase: false`.\n')
        self.assertIsNone(r.hook({"hook_event_name": "Stop"}))

    def test_same_gap_raised_once_even_after_more_edits(self):
        r = Repo().write("CHANGELOG.md", KAC).write("app.py", "1").commit("one").write("app.py", "2").commit("two")
        self.assertIsNotNone(r.hook({"hook_event_name": "Stop"}))
        r.write("app.py", "3").commit("three")  # agent decided it's internal, kept editing the same file
        self.assertIsNone(r.hook({"hook_event_name": "Stop"}))
        r.write("cli.py", "1").commit("four")  # a new file is a new gap
        self.assertIn("cli.py", r.hook({"hook_event_name": "Stop"})["reason"])

    def test_stale_changelog_flagged_even_with_an_entry(self):
        r = Repo().write("CHANGELOG.md", KAC).write("app.py", "0").commit("one"); git(r.path, "tag", "v1.0.0")
        r.write("app.py", "1").commit("Add x"); git(r.path, "tag", "v1.1.0")
        r.write("app.py", "2").write("CHANGELOG.md", KAC.replace("## [Unreleased]\n", "## [Unreleased]\n\n### Fixed\n- Saving works.\n"))
        out = r.hook({"hook_event_name": "Stop"})
        self.assertIn("no section for released v1.1.0", out["reason"]); self.assertNotIn("no changelog entry", out["reason"])
        r.write("CHANGELOG.md", KAC)  # entry gone too: both messages, commit advice once
        (r.path / ".git" / "changelog-hook-seen").unlink()
        reason = r.hook({"hook_event_name": "Stop"})["reason"]
        self.assertEqual(reason.count("Commit the way"), 1)
        self.assertIn("commit only if the user asked you to commit this session", reason)

    def test_generated_repos_not_nagged(self):
        r = Repo().write("cliff.toml", "").write("CHANGELOG.md", KAC).write("src/a.rs", "1").commit("one").write("src/a.rs", "2")
        self.assertIsNone(r.hook({"hook_event_name": "Stop"}))

    def test_generated_repos_subjects_checked(self):
        r = Repo().write("cliff.toml", "").write("CHANGELOG.md", KAC).write("src/a.rs", "1").commit("chore: init")
        r.write("src/a.rs", "2").commit("feat(cli): add --json output")
        self.assertIsNone(r.hook({"hook_event_name": "Stop"}))
        r.write("src/a.rs", "3").commit("feat: seamless export, ensuring robust output")
        out = r.hook({"hook_event_name": "Stop"})
        self.assertIn("commit:", out["reason"]); self.assertNotIn("no changelog entry", out["reason"])

class Install(unittest.TestCase):
    def run_install(self, home, *args):
        env = {**__import__("os").environ, "HOME": str(home)}
        return subprocess.run([sys.executable, str(HERE / "install_hook.py"), *args], env=env, capture_output=True, text=True)

    def test_install_is_idempotent_and_keeps_other_settings(self):
        keep = Repo(); home = keep.path
        (home / ".claude").mkdir()
        (home / ".claude" / "settings.json").write_text(json.dumps(
            {"model": "x", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "other.sh"}]}],
                                     "PreToolUse": [{"matcher": "Bash", "hooks": []}]}}))
        for _ in range(2):
            self.assertEqual(self.run_install(home, "--cursor").returncode, 0)
        s = json.loads((home / ".claude" / "settings.json").read_text())
        cmds = [h["command"] for g in s["hooks"]["Stop"] for h in g["hooks"]]
        self.assertEqual(sum("changelog_hook.py" in c for c in cmds), 1)
        self.assertIn("other.sh", cmds); self.assertEqual(s["model"], "x"); self.assertIn("PreToolUse", s["hooks"])
        c = json.loads((home / ".cursor" / "hooks.json").read_text())
        self.assertEqual((c["version"], len(c["hooks"]["stop"])), (1, 1))
        self.run_install(home, "--cursor", "--remove")
        s = json.loads((home / ".claude" / "settings.json").read_text())
        self.assertEqual([h["command"] for g in s["hooks"]["Stop"] for h in g["hooks"]], ["other.sh"])
        self.assertNotIn("stop", json.loads((home / ".cursor" / "hooks.json").read_text())["hooks"])

    def test_bad_json_left_alone(self):
        keep = Repo(); home = keep.path
        (home / ".claude").mkdir(); (home / ".claude" / "settings.json").write_text("{nope")
        self.assertNotEqual(self.run_install(home).returncode, 0)
        self.assertEqual((home / ".claude" / "settings.json").read_text(), "{nope")

if __name__ == "__main__":
    unittest.main(verbosity=1)
