# Changelog

## 2025-10-14

### Fixed
- Hidden files, such as `.DS_Store`, stay where they are instead of being moved into a date folder.

## 2025-10-02

### Added
- `--dry-run` lists where each photo would go without moving anything.

### Changed
- Photos with no date in their metadata go into an `undated` folder instead of the folder for the day they were copied.

## 2025-09-20

### Added
- `sortphotos FOLDER` moves each photo into a folder named after the day it was taken, such as `2025-09-18`.
