# release-please

Nobody edits the changelog file here. The commit subject is the entry, so it is written for users after the `feat:` or `fix:` prefix.

Commit subjects on the release branch:

```
feat(cli): count each file separately with --each
fix: words joined by an apostrophe, like don't, count as one word
refactor: move counting into its own module
test: cover empty files
```

`CHANGELOG.md` after release-please opens and merges its release PR:

```md
# Changelog

## [1.5.0](https://github.com/example/wordtally/compare/v1.4.0...v1.5.0) (2025-10-14)


### Features

* **cli:** count each file separately with --each ([b7d21c4](https://github.com/example/wordtally/commit/b7d21c4))


### Bug Fixes

* words joined by an apostrophe, like don't, count as one word ([e0a93f1](https://github.com/example/wordtally/commit/e0a93f1))

## [1.4.0](https://github.com/example/wordtally/compare/v1.3.0...v1.4.0) (2025-09-30)


### Features

* read from standard input when no file is given ([5f8c2d6](https://github.com/example/wordtally/commit/5f8c2d6))
```

The refactor and test commits don't appear, because release-please leaves `refactor`, `test`, `docs` and `chore` commits out of the changelog by default.
