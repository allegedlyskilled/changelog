# Examples

What the skill writes in each kind of repo. The projects are made up; most are the same ones the evals build.

| File | The repo | What to look at |
|---|---|---|
| [keep-a-changelog.md](keep-a-changelog.md) | A versioned CLI with a hand-edited `CHANGELOG.md` | Version and date headings, Added / Changed / Fixed, compare links at the bottom |
| [date-stamped.md](date-stamped.md) | A scripts repo with no version number | One heading per day instead of a version |
| [backfilled.md](backfilled.md) | A feature branch whose changelog stopped at 1.0.0 while 1.1.0 and 1.2.0 were tagged | The missing releases filled in with the tags' dates, `--sort` moved out of Unreleased into 1.1.0, the new work under Unreleased. This one is real output from a run of the stale-branch eval |
| [changesets.md](changesets.md) | A package that uses changesets | The entry goes in a `.changeset/` fragment, and the changelog file is left to the release |
| [release-please.md](release-please.md) | A project whose changelog release-please writes from commits | The commit subject is the entry, worded for users after `feat:` or `fix:` |

Every entry says what changed for the person using the project, not which function moved. Refactors, tests and CI changes get no entry.
