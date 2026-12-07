# Keybo for calibre

<img src="src/images/keybo.png" alt="Keybo on the pages of an unlocked book" width="120">

Keybo is a calibre plugin that removes DRM from downloaded Kobo ebooks and imports them into your library as EPUBs. It reads books from Kobo Desktop or a connected Kobo eReader. The book picker also shows which titles you already have in calibre.

## Install

Use **calibre 7.6.0 or later**. For imports from Kobo Desktop on Windows, **4.38.23483** is the known-working version. Compatibility with earlier Desktop versions is unverified. You can also import directly from a connected Kobo eReader without installing Kobo Desktop.

1. Download `Keybo.zip` from a [GitHub release](https://github.com/CodingWithCalvin/Keybo/releases), or build it from the repository root with `python make_release.py`.
2. In calibre, open **Preferences → Plugins → Load plugin from file** and select `Keybo.zip`. For a command-line install, run `calibre-customize --add-plugin Keybo.zip`.
3. Restart calibre and open **Keybo** from the toolbar or menu. Choose the books you want and click **Import selected**. Keybo removes DRM as it imports each protected book.

If you used an earlier Obok build, calibre lists Keybo as a separate plugin. Keybo picks up your existing Kobo settings and recognizes links you saved with this fork's **Match to library** command.

## Choose books to import

Download your books in Kobo Desktop or connect your eReader before opening Keybo. If both sources are available, Keybo uses the connected reader. Disconnect it to browse your desktop books.

| Picker section | What the status means |
| --- | --- |
| **Unmatched books** | **No** means Keybo found no title-and-author match. **Unknown** means the Kobo title or author is missing and the book needs review. |
| **Matched books** | **Yes** means Keybo found a match automatically. **Matched** means you saved a link to a calibre entry. Expand this section to see those books. |

Click **Select missing** to select the books marked **No**, review the selection, then click **Import selected**.

If you recognize a book listed as unmatched, right-click it and choose **Match to library**. Search by the calibre title or author, choose the entry, and click **Save match**. The book moves into **Matched books**. The link is saved immediately for this library and survives title or author edits. Use the same menu to change or remove it.

## Configuration and troubleshooting

Open **Preferences → Plugins**, select **Keybo**, and click **Customize plugin** to set the Kobo Desktop directory, enter an eReader serial number, or choose how to handle duplicate books.

To report a problem, restart calibre in debug mode, reproduce the issue, and close calibre to view the log. Include the relevant error, your calibre and Keybo versions, and whether you used Kobo Desktop or an eReader.

For Kobo Desktop issues, include the Desktop app version shown in your operating system's list of installed apps.

## Development

The [src/](src/) directory contains the calibre plugin, including its Kobo reader code, dialogs, translations, and help. From the repository root, install the test dependencies and run pytest.

```sh
python -m pip install pytest pycryptodomex
python -m pytest
```

When `calibre-debug` is on your PATH, the suite also exercises the picker using a temporary calibre profile and library.

## Release a version

Keybo starts at **1.0.0**. The calibre plugin and build both read the version tuple in [src/obok/version.py](src/obok/version.py). Increment the patch for a fix, the minor version for a compatible feature, or the major version for a breaking change.

1. Set the version tuple, update [CHANGELOG.md](CHANGELOG.md), and merge the changes into `main`.
2. From the release commit, run `python make_release.py --tag v1.0.0`, substituting the intended version. The build checks that the tag matches the plugin version.
3. Tag that commit with `git tag -a v1.0.0 -m "Release 1.0.0"` and push the tag with `git push origin v1.0.0`, using the same version throughout.

Pull requests and pushes to `main` run the test suite and build an installable ZIP. Pushing a version tag also publishes the tested ZIP and generated notes in a GitHub release.

## Credits

Physisticated wrote the original Obok script. An anonymous contributor adapted it for calibre, and norbusan added eReader support. This fork builds on work by Apprentice Alf, Apprentice Harper, noDRM, and other Obok contributors. [Changelog](CHANGELOG.md)

Keybo is distributed under the [GNU General Public License v3](LICENSE).
