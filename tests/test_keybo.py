"""Tests for Kobo library discovery and the legacy Obok helper."""
from contextlib import closing
import sqlite3
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

import legacy_obok
import keybo


@pytest.fixture
def fake_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(keybo, "KOBODIR_LINUX_ROOTS", ("~", str(tmp_path / "mnt")))
    return home


def test_find_kobodir_prefers_known_wine_layout_and_skips_caches(fake_home):
    wine = fake_home / ".wine/drive_c/users/u/AppData/Local/Kobo/Kobo Desktop Edition"
    wine.mkdir(parents=True)
    (wine / "Kobo.sqlite").write_bytes(b"")
    decoy = fake_home / ".cache/stuff"
    decoy.mkdir(parents=True)
    (decoy / "Kobo.sqlite").write_bytes(b"")
    assert keybo.find_kobodir_linux() == str(wine)


def test_find_kobodir_falls_back_to_bounded_home_walk(fake_home):
    odd = fake_home / "Downloads/kobo-backup"
    odd.mkdir(parents=True)
    (odd / "Kobo.sqlite").write_bytes(b"")
    assert keybo.find_kobodir_linux() == str(odd)
    # too deep -> not found
    (odd / "Kobo.sqlite").unlink()
    deep = fake_home.joinpath(*["d"] * (keybo.KOBODIR_LINUX_WALK_MAX_DEPTH + 2))
    deep.mkdir(parents=True)
    (deep / "Kobo.sqlite").write_bytes(b"")
    assert keybo.find_kobodir_linux() is None


def test_cached_kobodir_writes_refreshes_and_clears_cache(fake_home):
    cache = fake_home / ".config/calibre/kobo location"
    lib = fake_home / "Kobo/Kobo Desktop Edition"
    lib.mkdir(parents=True)
    (lib / "Kobo.sqlite").write_bytes(b"")
    assert keybo.cached_kobodir_linux() == str(lib)
    assert cache.read_text() == str(lib)
    # stale cache is discarded and nothing is cached when the library is gone
    (lib / "Kobo.sqlite").unlink()
    assert keybo.cached_kobodir_linux() is None
    assert not cache.exists()


def test_kobolibrary_does_not_share_a_mutable_default():
    assert keybo.KoboLibrary.__init__.__defaults__[0] is None


@pytest.fixture
def kobo_sources(tmp_path):
    reader = tmp_path / "reader"
    desktop = tmp_path / "desktop"
    for database, title in ((reader / ".kobo" / "KoboReader.sqlite", "Reader book"),
                            (desktop / "Kobo.sqlite", "Desktop book")):
        books = database.parent / "kepub"
        books.mkdir(parents=True)
        (books / "local-book").touch()
        with closing(sqlite3.connect(database)) as db:
            db.execute("CREATE TABLE content (ContentID TEXT, Title TEXT, Attribution TEXT, Series TEXT)")
            db.execute("CREATE TABLE content_keys (volumeid TEXT)")
            db.execute("INSERT INTO content VALUES ('local-book', ?, 'Author', NULL)", (title,))
            db.commit()
    return reader, desktop


@pytest.mark.parametrize("saved,xml_serial,expected", [
    ([], None, "N12AbC3456789"),
    ([], "XML-serial", "XML-serial"),
    (["saved-serial"], "XML-serial", "saved-serial"),
])
def test_reader_serial_precedence(kobo_sources, saved, xml_serial, expected):
    reader, desktop = kobo_sources
    (reader / ".kobo" / "version").write_bytes(b"\xef\xbb\xbfN12AbC3456789,board,6.0.1234\r\n")
    if xml_serial:
        xml = reader / ".adobe-digital-editions" / "device.xml"
        xml.parent.mkdir()
        xml.write_text(f'<device><deviceSerial>{xml_serial}</deviceSerial></device>')

    with closing(keybo.KoboLibrary(saved, str(reader), str(desktop))) as library:
        assert library._serials == [expected]
        assert [book.title for book in library.books] == ["Reader book"]


@pytest.mark.parametrize("version", [None, b",board,6.0\n", b"not-a-version-record\n"])
def test_unavailable_reader_serial_uses_desktop(kobo_sources, version):
    reader, desktop = kobo_sources
    if version is not None:
        (reader / ".kobo" / "version").write_bytes(version)
    with closing(keybo.KoboLibrary([], str(reader), str(desktop))) as library:
        assert library._serials == []
        assert [book.title for book in library.books] == ["Desktop book"]


def test_explicit_usb_source_can_browse_reader_without_serial(kobo_sources):
    reader, desktop = kobo_sources
    with closing(keybo.KoboLibrary([], str(reader), str(desktop), source="usb")) as library:
        assert library._serials == []
        assert [book.title for book in library.books] == ["Reader book"]


def test_explicit_usb_source_without_reader_ignores_desktop(kobo_sources):
    _, desktop = kobo_sources
    library = keybo.KoboLibrary([], None, str(desktop), source="usb")
    assert library.kobodir == ""


def test_explicit_desktop_source_ignores_connected_reader(kobo_sources):
    reader, desktop = kobo_sources
    (reader / ".kobo" / "version").write_text("N12AbC3456789,board,6.0.1234\n")
    with closing(keybo.KoboLibrary([], str(reader), str(desktop), source="desktop")) as library:
        assert library._serials == []
        assert [book.title for book in library.books] == ["Desktop book"]


def test_catalog_edition_fields_and_older_schema(kobo_sources):
    reader, desktop = kobo_sources
    with closing(sqlite3.connect(desktop / 'Kobo.sqlite')) as db:
        for field in ('Publisher', 'ISBN', 'ImageId'):
            db.execute('ALTER TABLE content ADD COLUMN ' + field + ' TEXT')
        db.execute('UPDATE content SET Publisher=?, ISBN=?, ImageId=?',
                   ('Example Press', '9780306406157', 'specific-cover'))
        db.commit()
    with closing(keybo.KoboLibrary(desktopkobodir=str(desktop), source='desktop')) as library:
        book, = library.books
        assert (book.publisher, book.isbn, book.image_id) == ('Example Press', '9780306406157', 'specific-cover')
    with closing(keybo.KoboLibrary(device_path=str(reader), source='usb')) as library:
        book, = library.books
        assert (book.publisher, book.isbn, book.image_id) == (None, None, None)


def test_desktop_before_first_download(kobo_sources):
    _, desktop = kobo_sources
    (desktop / 'kepub' / 'local-book').unlink()
    (desktop / 'kepub').rmdir()
    with closing(keybo.KoboLibrary(desktopkobodir=str(desktop), source='desktop')) as library:
        assert library.books == []


def test_unreadable_preview_metadata_keeps_the_catalog_available(kobo_sources):
    _, desktop = kobo_sources
    with ZipFile(desktop / "kepub/local-book", "w") as archive:
        archive.writestr("META-INF/container.xml", b'<?xml version="1.0" encoding="unknown-encoding"?><container/>')
    with closing(keybo.KoboLibrary(desktopkobodir=str(desktop), source="desktop")) as library:
        assert [book.title for book in library.books] == ["Desktop book"]


@pytest.mark.parametrize("source", ["usb", "desktop"])
def test_catalog_omits_previews_and_keeps_full_editions(kobo_sources, source):
    reader, desktop = kobo_sources
    db_path = reader / ".kobo/KoboReader.sqlite" if source == "usb" else desktop / "Kobo.sqlite"
    book_dir = db_path.parent / "kepub"
    with closing(sqlite3.connect(db_path)) as db:
        db.execute("ALTER TABLE content ADD Accessibility INTEGER")
        db.execute("ALTER TABLE content ADD PreviewFileSize INTEGER")
        db.execute("ALTER TABLE content ADD ___UserID TEXT")
        db.execute("ALTER TABLE content ADD IsDownloaded INTEGER")
        for volume, accessibility, preview_bytes, account, downloaded in [
            ("catalog-preview", 6, None, "reader", 1),
            ("cached-preview", -1, 20, "", 0),
            ("ordinary-download", -1, 10, "", 1),
            ("full-download", 1, 10, "reader", 1),
            ("pending-full-download", 1, 20, "reader", 0),
        ]:
            db.execute("INSERT INTO content VALUES (?, ?, 'Author', NULL, ?, ?, ?, ?)",
                       (volume, volume, accessibility, preview_bytes, account, downloaded))
            if volume != "pending-full-download":
                (book_dir / volume).write_bytes(b"x" * 20)
        db.executemany("INSERT INTO content_keys VALUES (?)",
                       [("catalog-preview",), ("pending-full-download",)])
        db.commit()

    with closing(keybo.KoboLibrary([], str(reader), str(desktop), source=source)) as library:
        assert {book.volumeid for book in library.books} == {
            "local-book", "ordinary-download", "full-download", "pending-full-download",
        }


@pytest.mark.parametrize("same_reported_sizes", [False, True], ids=["legacy-schema", "identical-sizes"])
def test_package_preview_does_not_shadow_full_copy_in_combined_catalog(kobo_sources, same_reported_sizes):
    reader, desktop = kobo_sources
    # Kobo can reference a locked page in the reading order without including
    # the page in the ZIP. This distinguishes the sample when sizes cannot.
    for directory, is_preview in [(reader / ".kobo", True), (desktop, False)]:
        last_chapter = "kobo-locked.html" if is_preview else "ending.xhtml"
        with ZipFile(directory / "kepub/local-book", "w") as archive:
            archive.writestr("mimetype", "application/epub+zip")
            archive.writestr("META-INF/container.xml", (
                '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">'
                '<rootfiles><rootfile full-path="EPUB/novel.opf" media-type="application/oebps-package+xml"/>'
                '</rootfiles></container>'
            ))
            archive.writestr("EPUB/novel.opf", (
                '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">'
                '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="id">local-book</dc:identifier>'
                '<dc:title>Test novel</dc:title><dc:language>en</dc:language></metadata>'
                '<manifest><item id="intro" href="intro.xhtml" media-type="application/xhtml+xml"/>'
                f'<item id="end" href="{last_chapter}" media-type="application/xhtml+xml"/></manifest>'
                '<spine><itemref idref="intro"/><itemref idref="end"/></spine></package>'
            ))
            archive.writestr("EPUB/intro.xhtml", '<html xmlns="http://www.w3.org/1999/xhtml"><body>Opening</body></html>')
            if not is_preview:
                archive.writestr("EPUB/ending.xhtml", '<html xmlns="http://www.w3.org/1999/xhtml"><body>Ending</body></html>')

        if same_reported_sizes:
            db_path = directory / ("KoboReader.sqlite" if is_preview else "Kobo.sqlite")
            size = (directory / "kepub/local-book").stat().st_size
            with closing(sqlite3.connect(db_path)) as db:
                db.execute("ALTER TABLE content ADD PreviewFileSize INTEGER")
                db.execute("ALTER TABLE content ADD ___FileSize INTEGER")
                db.execute("UPDATE content SET PreviewFileSize = ?, ___FileSize = ?", (size, size))
                db.commit()

    with closing(keybo.KoboLibrary(device_path=str(reader), source="usb")) as usb, \
            closing(keybo.KoboLibrary(desktopkobodir=str(desktop), source="desktop")) as app:
        assert usb.books == []
        books, owners = keybo.merge_source_books([(usb, usb.books), (app, app.books)])
        assert [book.title for book in books] == ["Desktop book"]
        assert owners == {"local-book": app}


def test_merge_source_books_selects_downloaded_copy_and_routes_to_its_library(tmp_path):
    def make_book(source, volume_id, downloaded):
        filename = tmp_path / (source + "-" + volume_id)
        if downloaded:
            filename.touch()
        return SimpleNamespace(volumeid=volume_id, title=volume_id, filename=str(filename))

    usb = SimpleNamespace(books=[
        make_book("usb", "both-downloaded", True),
        make_book("usb", "neither-downloaded", False),
        make_book("usb", "downloaded-on-usb", True),
        make_book("usb", "downloaded-on-desktop", False),
        make_book("usb", "only-on-usb", False),
    ])
    desktop = SimpleNamespace(books=[
        make_book("desktop", "both-downloaded", True),
        make_book("desktop", "neither-downloaded", False),
        make_book("desktop", "downloaded-on-usb", False),
        make_book("desktop", "downloaded-on-desktop", True),
        make_book("desktop", "only-on-desktop", True),
    ])
    books, library_by_volume = keybo.merge_source_books([(usb, usb.books), (desktop, desktop.books)])
    expected = {
        book.volumeid: (book, usb) for book in usb.books
        if book.volumeid != "downloaded-on-desktop"
    }
    expected.update({
        book.volumeid: (book, desktop) for book in desktop.books
        if book.volumeid in ("downloaded-on-desktop", "only-on-desktop")
    })
    assert sorted(book.volumeid for book in books) == sorted(expected)
    assert library_by_volume.keys() == expected.keys()
    for book in books:
        original, source = expected[book.volumeid]
        assert book is original
        assert library_by_volume[book.volumeid] is source


def test_legacy_cookie_key_derivation(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    cookies = {"Browser.cookies": ["@ByteArray(wsuid=0123456789abcdef)", "pwsdid=fedcba9876543210"]}
    monkeypatch.setattr(legacy_obok.legacy_obok, "plist_to_dictionary", lambda self, filename: cookies)
    monkeypatch.setenv("HOME", "/nonexistent")
    import hashlib, binascii
    expected = binascii.a2b_hex(hashlib.sha256(b"fedcba98765432100123456789abcdef").hexdigest()[32:])
    assert legacy_obok.legacy_obok().get_legacy_cookie_id == expected
