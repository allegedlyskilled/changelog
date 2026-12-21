# <img src=".claude-plugin/icon.svg" alt="" width="48" align="absmiddle"> changelog

A Claude Code skill that keeps a project's changelog current without anyone asking. After a change a user would notice, it writes the entry where the repo records changes: the changelog file itself, a fragment file for changesets, towncrier, scriv, changie or reno, or the commit subject when release-please, semantic-release or git-cliff build the changelog from commits. It follows the repo's written changelog rules and the form of its existing entries, keeps date headings where the file uses them, otherwise picks the heading from the version file and the tags, and writes entries in plain language for the people who use the project.

[examples/](examples/) shows what it writes in each kind of repo.

It doesn't trust the branch name. On a feature branch with an outdated changelog, it compares the changelog with the version tags, fills in the releases it missed using the tags' dates, and moves entries that already shipped out of Unreleased.

## Install

As a plugin, which also turns on the stop hook:

```
/plugin marketplace add allegedlyskilled/marketplace
/plugin install changelog@allegedlyskilled
```

Or as a skill folder:

```
git clone git@github.com:allegedlyskilled/changelog.git ~/.claude/skills/changelog
python3 ~/.claude/skills/changelog/scripts/install_hook.py
```

The second line adds the stop hook to `~/.claude/settings.json` and keeps everything else in it. `--remove` takes it out again.

### For a whole team

Commit this to the repo's `.claude/settings.json`:

```json
{
  "extraKnownMarketplaces": {
    "allegedlyskilled": {
      "source": { "source": "github", "repo": "allegedlyskilled/marketplace" }
    }
  },
  "enabledPlugins": {
    "changelog@allegedlyskilled": true
  }
}
```

That adds the marketplace for everyone who trusts the folder in Claude Code, but it doesn't install the plugin. Each person runs this once per clone and restarts Claude Code:

```
claude plugin install changelog@allegedlyskilled --scope project
```

Keep 5 to 10 lines of changelog policy in `AGENTS.md`, `CLAUDE.md` or `CONTRIBUTING.md`: how an entry is laid out, what never gets one, whether agents commit. People without the plugin need those lines, and the skill reads them too. A changelog reminder hook of your own repeats what the stop hook does, so drop it once everyone has the plugin.

To see what the skill picks up from a repo, run `python3 scripts/changelog_context.py <repo>`. Where it gets something wrong, write the rule down in one of those files.

## The stop hook

The skill updates the changelog once, when a session's work is wrapped up, not after every edit or answer. The hook runs at the end of every reply, so it only looks at commits that haven't been pushed yet and ignores uncommitted work. If those commits changed files a user would notice and have no changelog entry, or the changelog is missing a tagged release, the hook sends the agent back to fix it. It also sends back new entries that read like marketing or AI filler. It raises each gap once and stays quiet in repos that don't keep a changelog.

Neither the skill nor the hook commits on its own say-so. The changelog is committed only when the user asked for a commit in that session or the repo's agent instructions (`CLAUDE.md`, `AGENTS.md`) tell agents to commit. Otherwise the entry is left in the working tree for you to commit. When it does commit, it follows the repo's own subject style, with no attribution lines.

The hook answers in the format of whichever host called it. Claude Code and Cursor, now the Grok Build agents window, both document sending the agent back. Cursor reads the hooks in `~/.claude/settings.json` by default; `install_hook.py --cursor` also writes `~/.cursor/hooks.json` for setups where that import is off. The Grok Build terminal runs stop hooks but doesn't document a way to send a message back.

## Other agents

The skill is a `SKILL.md` plus standard-library Python, so any agent that reads skill folders can use it. Link the folder in as `~/.agents/skills/changelog` for the Grok Build terminal.

## Scripts

- `changelog_context.py`: what the agent reads first. It reports how the repo records changes, any written changelog rules, the newest entries to copy the form of, which tagged releases the changelog is missing, the version to use and the unrecorded commits by release.
- `check_entries.py`: flags hype, AI vocabulary, filler, em dashes and similar tells in new entries. Exits 1 on any hit.
- `test_changelog.py`: the tests. Run with `python3 scripts/test_changelog.py`. They need only Python 3 and git.

## Evals

`evals/` holds test cases in the `claude plugin eval` layout: versioned and date-only projects, a release that reconciles Unreleased, a changesets repo, a release-please repo, a feature branch whose changelog stops two releases back, a date-headed changelog with deploy tags and its own rules for how entries are laid out, and a task with no request to commit, where the entry must be left uncommitted.

## License

GPL-3.0, see LICENSE.
