# Keybo changelog

## Unreleased

- Choose EPUB or KEPUB when importing. Keybo remembers the last confirmed format and can add it alongside another format in an existing calibre entry.
- Choose Connected Device, Kobo Desktop, or Both in the book picker. Unavailable sources are grayed out, and Keybo shows setup instructions if neither source is ready.
- Read the eReader serial number from `.kobo/version` when the Adobe device description is missing.
- Publish an installable `Keybo.zip` and changelog notes when a `release/vMAJOR.MINOR.PATCH` tag is pushed. The tag sets the plugin version in the ZIP.
- Require calibre 7.6.0 or later.
- Include the GPL v3 license in the repository and inside `Keybo.zip`.
- Document Kobo Desktop 4.38.23483 as a known-working Windows release.

## [Keybo 1.0.0](https://github.com/CodingWithCalvin/Keybo/releases/tag/v1.0.0) (2026-12-07)

- Introduce Keybo as a separately installable fork of Obok. Existing Kobo settings and saved library matches carry over.
- Build `Keybo.zip` for installation in calibre. The release workflow checks the Git tag against the plugin version before publishing the ZIP.
- The book picker shows unmatched books first and keeps matched books in a collapsed section. Select missing books for import or right-click a Kobo book to save a link to an existing calibre entry.
- Match books by title and author, including Kobo credits that list multiple full names separated by commas.
- Fixed Kobo Desktop library detection on Windows with Python 3 and bounded the Linux search for the library.
- Apply serial number edits when the user saves the plugin configuration. Restored legacy cookie key retrieval.
- Fixed imports when some ebooks have yet to download. Thanks to precondition.
- Fixed imports in the calibre Flatpak when the `ip` command is unavailable. Thanks to jcotton42.

## Upstream v10.0.9 release candidate (2023-08-02)

- Fixed Obok compatibility issues with calibre 6 and with Python 2 in calibre 4.
- Added the **Add new entry** option for duplicate books. Fixed a bug that reset the duplicate-book preference after changing the calibre interface language.

## Upstream v10.0.3 (2022-07-13)

- Fixed handling of invalid UTF-8 characters. Thanks to baby-bell.

## Upstream v10.0.0 (2021-11-17)

- Fixed Kobo key retrieval on affected machines. [Upstream pull request #1691](https://github.com/apprenticeharper/DeDRM_tools/pull/1691)
