# vim:fileencoding=UTF-8:ts=4:sw=4:sta:et:sts=4:ai
from __future__ import absolute_import, unicode_literals
from collections import Counter, defaultdict
from functools import partial
from uuid import UUID

from calibre.ebooks.metadata import check_isbn, normalize_isbn, string_to_authors
from calibre.ebooks.metadata.book.base import Metadata

__license__ = 'GPL v3'


MATCH_NAMESPACE = 'keybo_library_matches'
LEGACY_MATCH_NAMESPACE = 'obok_dedrm_library_matches'
_MISSING = object()
VOLUME_IDENTIFIER = 'kobo-volumeid'


def kobo_volume_id(identifiers):
    """Keybo records the store volume ID. A legacy 'kobo' identifier may instead be a store slug."""
    identifiers = identifiers or {}
    value = identifiers.get(VOLUME_IDENTIFIER) or identifiers.get('kobo')
    if value:
        try:
            return str(UUID(value))
        except ValueError:
            return identifiers.get(VOLUME_IDENTIFIER)
    return None


def _catalog_title_matches(book, find_matches):
    authors = string_to_authors(book.author or '')
    if not (book.title or '').strip() or not authors:
        return None
    matches = find_matches(Metadata(book.title, authors))
    if matches or ',' not in book.author:
        return matches
    # Kobo also uses "First Author, Second Author". Keep "Last, First" intact.
    credits = []
    for author in authors:
        parts = [part.strip() for part in author.split(',')]
        credits.extend(parts if all(len(part.split()) > 1 for part in parts) else [author])
    return find_matches(Metadata(book.title, credits)) if credits != authors else matches


def edition_matches(db, books, extracted=None):
    """Return library IDs, an empty set for a missing edition, or None for an uncertain match."""
    identifiers = db.all_field_for('identifiers', db.all_book_ids())
    editions = defaultdict(set)
    isbn_books = defaultdict(set)
    library_isbns = {}
    for book_id, values in identifiers.items():
        volume_id = kobo_volume_id(values)
        if volume_id:
            editions[volume_id].add(book_id)
        isbn = normalize_isbn(check_isbn(values.get('isbn')))
        if isbn:
            isbn_books[isbn].add(book_id)
            library_isbns[book_id] = isbn
    if hasattr(db, 'data_for_find_identical_books'):
        from calibre.db.utils import find_identical_books
        find_titles = partial(find_identical_books, data=db.data_for_find_identical_books())
    else:
        find_titles = db.find_identical_books

    manual = saved_matches(db, books)
    # A title must not claim a record identified as a different store edition.
    claimed = set(manual.values())
    for known in editions.values():
        claimed.update(known)
    matches, by_isbn, by_title = {}, {}, {}
    for book in books:
        volume = book.volumeid
        exact = editions.get(kobo_volume_id({VOLUME_IDENTIFIER: volume}))
        if exact:
            matches[volume] = exact
            continue
        mi = (extracted or {}).get(volume)
        isbn = normalize_isbn(check_isbn(getattr(book, 'isbn', None) or (mi.isbn if mi else None)))
        candidates = isbn_books.get(isbn, set()) - claimed
        if candidates:
            by_isbn[volume] = candidates
            continue
        candidates = _catalog_title_matches(book, find_titles)
        if not candidates and mi is not None:
            candidates = find_titles(mi)
        if candidates is None:
            matches[volume] = None
        else:
            by_title[volume] = {i for i in candidates if not isbn or library_isbns.get(i, isbn) == isbn}

    # ISBN takes precedence over a title collision. Each weaker match needs a
    # unique candidate in both directions, including across the whole picker.
    for tier in (by_isbn, by_title):
        eligible = {volume: ids - claimed for volume, ids in tier.items()}
        counts = Counter(i for ids in eligible.values() for i in ids)
        for volume, ids in eligible.items():
            if not ids or (len(ids) == 1 and counts[next(iter(ids))] == 1):
                matches[volume] = ids
            else:
                matches[volume] = None
        claimed.update(counts)
    return matches


def _match_key(volumeid):
    # calibre forbids colons in namespaced keys. Some Kobo IDs are file URIs.
    return volumeid.replace('%', '%25').replace(':', '%3A')


def saved_matches(db, books):
    """Resolve the recorded Kobo volume IDs to books still in this library."""
    matches = {}
    for book in books:
        key = _match_key(book.volumeid)
        uuid = db.pref(key, default=_MISSING, namespace=MATCH_NAMESPACE)
        # A stored None is a link the user cleared in Keybo.
        if uuid is _MISSING:
            uuid = db.pref(key, namespace=LEGACY_MATCH_NAMESPACE)
        if uuid:
            book_id = db.lookup_by_uuid(uuid)
            if book_id is not None:
                matches[book.volumeid] = book_id
    return matches


def save_match(db, volumeid, book_id):
    """Save or clear one association without changing either book's metadata."""
    uuid = None
    if book_id is not None:
        uuid = db.field_for('uuid', book_id)
        if not uuid:
            raise ValueError('The selected book is no longer in the calibre library.')
    db.set_pref(_match_key(volumeid), uuid, namespace=MATCH_NAMESPACE)
