# vim:fileencoding=UTF-8:ts=4:sw=4:sta:et:sts=4:ai
from __future__ import absolute_import, unicode_literals

__license__ = 'GPL v3'


MATCH_NAMESPACE = 'keybo_library_matches'
LEGACY_MATCH_NAMESPACE = 'obok_dedrm_library_matches'
_MISSING = object()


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
