<p align="center">
  <img src="src/images/keybo.png" alt="Keybo written across the pages of an unlocked book" width="120">
</p>

<h1 align="center">Keybo for calibre</h1>

<p align="center">
  <a href="https://github.com/CodingWithCalvin/Keybo/actions/workflows/main.yml"><img src="https://github.com/CodingWithCalvin/Keybo/actions/workflows/main.yml/badge.svg?branch=main&amp;event=push" alt="Test and package status on main"></a>
  <a href="https://github.com/CodingWithCalvin/Keybo/actions/workflows/release.yml"><img src="https://github.com/CodingWithCalvin/Keybo/actions/workflows/release.yml/badge.svg?event=push" alt="Release workflow status"></a>
  <a href="https://github.com/CodingWithCalvin/Keybo/releases/latest"><img src="https://img.shields.io/github/v/release/CodingWithCalvin/Keybo?label=latest%20release" alt="Latest Keybo release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPLv3-blue" alt="License: GNU GPL v3"></a>
</p>

Keybo removes DRM from downloaded Kobo ebooks and imports them into your calibre library. It works with Kobo eReaders over USB and with Kobo Desktop.

## 📚 Features

- Import Kobo books in batches as **KEPUB** or **EPUB**. Keybo remembers your preferred format.
- Compare editions before importing. Select a row to see its cover, publisher, ISBN, Kobo volume ID, and source.
- See which books are missing from the current calibre library. Books already in calibre appear in a separate, collapsed list.
- Save a match when a Kobo title or author is spelled differently in calibre.

## 🔌 Install and connect

1. Use **calibre 7.6.0 or later**. Download [Keybo.zip from the latest release](https://github.com/CodingWithCalvin/Keybo/releases/latest/download/Keybo.zip).
2. In calibre, open **Preferences → Plugins → Load plugin from file**, select the ZIP, and restart calibre.
3. Connect your eReader by USB, tap **Connect** on its screen, and wait for calibre to recognize it. If you use Kobo Desktop instead, sync the app and download the books you want. Kobo Desktop **4.38.23483** is verified on Windows. Compatibility with earlier versions is unconfirmed.
4. Open **Keybo** from the calibre toolbar or menu.

Coming from Obok? Keybo appears as a separate plugin in calibre and picks up existing Kobo settings and library matches saved with this fork.

## Choose your books

| Picker section | In calibre | What it means |
| --- | --- | --- |
| Unmatched books | **No** | Keybo found no matching edition. |
| Unmatched books | **Unknown** | Metadata is missing or multiple editions could match. Review the book manually. |
| Matched books | **Yes** | Keybo found a matching Kobo volume ID, ISBN, or unambiguous title and author. |
| Matched books | **Matched** | You linked this Kobo book to a calibre entry. |

Click **Select missing** to highlight every book marked **No**, or select individual books. Expand **Matched books** if you want to include any of those titles. Click **Import selected** to start.

When two editions have the same title, select each row in turn. The preview shows artwork from the local Kobo cache or the ebook, along with the edition details Kobo supplied. If local art is missing and the catalog identifies a store cover, click **Load cover from Kobo** to fetch it. The **Kobo volume ID** distinguishes store editions even when their covers and titles look alike.

If you recognize an unmatched book, right-click it and choose **Match to library**. Search by title, author, or calibre ID, choose the entry, and click **Save match**. The book moves to **Matched books**. The link is specific to this calibre library and survives changes to the title or author. Use the same menu to change or remove it.

### Source and format options

On the first startup with Keybo enabled, calibre shows its icon on the main toolbar with or without a reader connected. If you already placed Keybo in a toolbar or menu, it stays there. You can move or remove it under **Preferences → Toolbars & menus**.

- **Source** opens on **Both**, showing each Kobo volume once across the available catalogs. Choose **Connected Device** or **Kobo Desktop** to browse one catalog. Unavailable sources are grayed out. If both sources list the same book, Keybo prefers a downloaded copy and uses the reader's copy when both have the file.
- The picker skips Kobo samples, including previews cached on the reader. If one source has a sample and the other has the full book, **Both** shows the full book.
- **Import as** defaults to **KEPUB**, which keeps the Kobo markup and stores the book as KEPUB in calibre. Choose **EPUB** if you prefer. Keybo remembers your format as soon as you change it. Your duplicate-book setting controls whether Keybo can add the selected format to an existing calibre entry alongside another format.

## ⚙️ How it works

**Finding the books.** Once calibre recognizes a USB reader, Keybo reads a temporary copy of its `.kobo/KoboReader.sqlite` catalog. The catalog supplies titles and authors. Each book’s Kobo volume ID points to its downloaded file in `.kobo/kepub/`. With Kobo Desktop, Keybo uses the app’s local `Kobo.sqlite` catalog and the `kepub/` folder beside it. This is why a title can appear in the list before the book itself finishes downloading.

**Finding the reader’s serial.** If you’ve entered serial numbers in **Customize plugin**, Keybo uses those. Otherwise it reads the `deviceSerial` value in `.adobe-digital-editions/device.xml` on the reader. If that file is missing, unreadable, or has no serial, Keybo reads the first field before the comma in `.kobo/version`. The picker can show the USB catalog even when it can’t find a serial.

**Importing a book.** For a protected USB download, Keybo uses the reader’s serial and the Kobo account information in that catalog to identify the key that opens the book. Desktop downloads use the local Kobo account and computer identifiers, so you can import from Desktop with the reader unplugged. DRM-free downloads can be copied directly. When you click **Import selected**, Keybo adds a copy to calibre. Choosing KEPUB preserves the Kobo reading-location markup in that copy.

## 🔎 Troubleshooting

- **A download is missing.** Check that the book opens on the reader or in Kobo Desktop. If Desktop uses a custom library folder, set **Kobo directory** under **Preferences → Plugins → Keybo → Customize plugin**.
- **The reader's books appear, but protected books fail to import.** Check that the serial saved in **Preferences → Plugins → Keybo → Customize plugin** belongs to this reader, or clear the saved serials to use automatic detection.
- **An import fails.** Restart calibre in debug mode, repeat the import, then close calibre to see the log. Include the error, your calibre and Keybo versions, and the source you used in a [bug report](https://github.com/CodingWithCalvin/Keybo/issues). For Kobo Desktop, include its version from your operating system's installed apps list.

## Credits and license

Physisticated wrote the original Obok script. An anonymous contributor adapted it for calibre, and norbusan added eReader support. Keybo builds on their work and contributions from Apprentice Alf, Apprentice Harper, noDRM, and other Obok contributors. [Changelog](CHANGELOG.md)

Keybo is distributed under the [GNU General Public License v3](LICENSE).
