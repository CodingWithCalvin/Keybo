# Obok for calibre

Obok imports downloaded Kobo ebooks from Kobo Desktop or a connected Kobo eReader into your calibre library. The **Obok DeDRM** toolbar action shows which books are already in the current library and lets you choose which ones to import.

## Install

1. From the repository root, run `python make_release.py` to build `Obok_plugin.zip`.
2. In calibre, open **Preferences → Plugins → Load plugin from file** and select `Obok_plugin.zip`. For a command-line install, run `calibre-customize --add-plugin Obok_plugin.zip`.
3. Restart calibre and open **Obok DeDRM** from the toolbar or menu.

## Choose books to import

Download your books in Kobo Desktop or connect your eReader before opening Obok. If both sources are available, Obok uses the connected reader. Disconnect it to browse your desktop books.

| Picker section | What the status means |
| --- | --- |
| **Unmatched books** | **No** means Obok found no title-and-author match. **Unknown** means the Kobo title or author is missing and the book needs review. |
| **Matched books** | **Yes** means Obok found a match automatically. **Matched** means you saved a link to a calibre entry. Expand this section to see those books. |

Click **Select missing** to select the books marked **No**, review the selection, then click **Import selected**.

If you recognize a book listed as unmatched, right-click it and choose **Match to library**. Search by the calibre title or author, choose the entry, and click **Save match**. The book moves into **Matched books**. The link is saved immediately for this library and survives title or author edits. Use the same menu to change or remove it.

## Configuration and troubleshooting

Open **Preferences → Plugins**, select **Obok DeDRM**, and click **Customize plugin** to set the Kobo Desktop directory, enter an eReader serial number, or choose how to handle duplicate books.

To report a problem, restart calibre in debug mode, reproduce the issue, and close calibre to view the log. Include the relevant error, your calibre and Obok versions, and whether you used Kobo Desktop or an eReader.

## Development

The [src/](src/) directory contains the calibre plugin, including its Kobo reader code, dialogs, translations, and help. From the repository root, install the test dependencies and run pytest.

```sh
python -m pip install pytest pycryptodomex
python -m pytest
```

When `calibre-debug` is on your PATH, the suite also exercises the picker using a temporary calibre profile and library.

## Credits

Physisticated wrote the original Obok script. An anonymous contributor adapted it for calibre, and norbusan added eReader support. This fork builds on work by Apprentice Alf, Apprentice Harper, noDRM, and other Obok contributors. [Changelog](CHANGELOG.md)
