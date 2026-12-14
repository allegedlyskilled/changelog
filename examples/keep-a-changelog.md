# Changelog

All notable changes to this project are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.3.0] - 2025-10-25

### Added
- `--json` prints the URL and the size of the body as one line of JSON, instead of the body itself.

### Changed
- Pages that aren't valid UTF-8 now print with a replacement character where the bad bytes were, instead of stopping with an error.

## [0.2.0] - 2025-09-14

### Added
- `--retries N` tries a failed request up to N more times before giving up. The default is 2.

### Fixed
- `--timeout` now covers reading the response as well as connecting, so a server that stalls halfway no longer hangs fetchly.

## [0.1.0] - 2025-08-30

### Added
- `fetchly URL` prints the body of a web page.
- `--timeout SECONDS` gives up on a server that doesn't answer in time.

[Unreleased]: https://github.com/example/fetchly/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/example/fetchly/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/example/fetchly/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/example/fetchly/releases/tag/v0.1.0
