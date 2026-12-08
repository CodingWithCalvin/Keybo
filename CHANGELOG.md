# Keybo changelog

## [Keybo 1.1.0](https://github.com/CodingWithCalvin/Keybo/releases/tag/release/v1.1.0) (2026-12-07)

- Preview the selected edition’s cover, publisher, ISBN, Kobo volume ID and source. When local artwork is unavailable, you can request the exact edition’s cover from Kobo.
- Track the Kobo volume ID on new imports so distinct store editions can keep separate calibre entries and KEPUB files.
- Include the source and reason when an import fails, including missing downloads, damaged archives and temporary-file errors.

## [Keybo 1.0.0](https://github.com/CodingWithCalvin/Keybo/releases/tag/release/v1.0.0) (2026-12-07)

- Introduce Keybo as a separately installable fork of Obok. Existing Kobo settings and saved library matches carry over.
- Import as KEPUB by default, or choose EPUB. Keybo remembers each format change and can add the selected format alongside another in an existing calibre entry.
- Open the picker on **Both** to browse all available Kobo books, or switch to **Connected Device** or **Kobo Desktop**. Unavailable sources are grayed out, and Keybo shows setup instructions if neither source is ready.
- Exclude Kobo samples from the picker. If one source holds a sample and the other holds the full book, **Both** shows the full book.
- The book picker shows unmatched books first and keeps matched books in a collapsed section. Select missing books for import or right-click a Kobo book to save a link to an existing calibre entry.
- Match books by title and author, including Kobo credits that list multiple full names separated by commas.
- Open the book picker in a larger window that fits the current screen, and remember later size changes.
- Fix the book picker crashing on open in calibre 9.20 when connecting to device notifications.
- Give the Keybo lettering more space and follow the curves of the open pages.
- Show Keybo on calibre’s main toolbar on first enable, with or without a connected reader. Existing menu placements and later toolbar edits are respected.
- Read the eReader serial number from `.kobo/version` when the Adobe device description is missing.
- Publish an installable `Keybo.zip` and changelog notes when a `release/vMAJOR.MINOR.PATCH` tag is pushed. The tag sets the plugin version in the ZIP.
- Require calibre 7.6.0 or later.
- Include the GPL v3 license in the repository and inside `Keybo.zip`.
- Document Kobo Desktop 4.38.23483 as a known-working Windows release.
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
