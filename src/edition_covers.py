"""Look up a Kobo edition's cover without opening it for import."""

from functools import lru_cache
from pathlib import Path
import posixpath
import re
from zlib import error as ZlibError
from urllib.parse import unquote, urlsplit
from uuid import UUID
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

from calibre.devices.kobo.driver import qhash
from qt.core import QByteArray, QBuffer, QImage, QImageReader, QIODevice, QSize, Qt


MAX_COVER_BYTES = 8 * 1024 * 1024
_MAX_XML_BYTES = 1024 * 1024
_MAX_HEADER_BYTES = 64 * 1024
_SIZE = QSize(256, 344)
_CACHE_URL = re.compile(rb'https://cdn\.kobo\.com/book-images/([0-9a-fA-F-]{36})/')
_CACHE_HEADER = b'\x00\x00\x00\xe8\x00\x00\x00\x07'


def kobo_cover_url(book):
    """Return a Kobo CDN URL only for a catalog-supplied, valid image UUID."""
    try:
        image_id = UUID(str(getattr(book, 'image_id', None)))
    except ValueError:
        return None
    return f'https://cdn.kobo.com/book-images/{image_id}/0/344/85/False/image.jpg'


def decode_cover(data):
    if not data or len(data) > MAX_COVER_BYTES:
        return QImage()
    buffer = QBuffer()
    buffer.setData(QByteArray(data))
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer)
    if bytes(reader.format()).lower() not in (b'jpeg', b'png', b'webp', b'gif', b'bmp'):
        return QImage()
    size = reader.size()
    if size.isEmpty() or size.width() * size.height() > 40_000_000:
        return QImage()
    if size.width() > _SIZE.width() or size.height() > _SIZE.height():
        reader.setScaledSize(size.scaled(_SIZE, Qt.AspectRatioMode.KeepAspectRatio))
    reader.setAutoTransform(True)
    return reader.read()


def _device_cover(catalog, image_id):
    hashed = qhash(image_id)
    tree = catalog.parent / '.kobo-images' / str(hashed & 255) / str((hashed >> 8) & 255)
    for folder in (tree, catalog / 'images'):
        if not folder.is_dir():
            continue
        for ending in ('N3_LIBRARY_FULL', 'N3_LIBRARY_GRID', 'N3_FULL', 'N3_LIBRARY_LIST'):
            path = folder / f'{image_id} - {ending}.parsed'
            try:
                with path.open('rb') as source:
                    image = decode_cover(source.read(MAX_COVER_BYTES + 1))
            except OSError:
                continue
            if not image.isNull():
                return image
    return QImage()


def _cache_url_id(header):
    # Qt Desktop stores the URL as a length-prefixed byte array in data7 files.
    if header.startswith(_CACHE_HEADER):
        length = int.from_bytes(header[8:12], 'big')
        match = _CACHE_URL.match(header[12:12 + length])
        if match:
            return match[1].decode('ascii').lower()
    return None


@lru_cache(maxsize=64)
def _desktop_cache_bucket(directory, mtime_ns):
    # The modification time in this cache key invalidates the index as files
    # are added/removed. Read only the URL prefix, never the payload, to index.
    covers = {}
    for path in directory.glob('*.d'):
        try:
            with path.open('rb') as data:
                image_id = _cache_url_id(data.read(256))
            if image_id:
                covers.setdefault(image_id, []).append(path)
        except OSError:
            continue
    return covers


def _desktop_cover(catalog, image_id):
    best = QImage()
    for cache in sorted(catalog.glob('webcache-*/data7'), reverse=True):
        for bucket in cache.iterdir():
            if not bucket.is_dir():
                continue
            for path in _desktop_cache_bucket(bucket, bucket.stat().st_mtime_ns).get(image_id.lower(), ()):
                try:
                    with path.open('rb') as data:
                        header = data.read(_MAX_HEADER_BYTES)
                        if _cache_url_id(header) != image_id.lower():
                            continue  # File was replaced since indexing.
                        # Qt stores the uncompressed HTTP image after the
                        # serialized header. Use its exact Content-Length.
                        key = b'\x00\x00\x00\x0econtent-length'
                        start = header.lower().find(key)
                        if start < 0:
                            continue
                        start += len(key)
                        width = int.from_bytes(header[start:start + 4], 'big')
                        if not 0 < width <= 8:
                            continue
                        length = int(header[start + 4:start + 4 + width])
                        if not 0 < length <= MAX_COVER_BYTES:
                            continue
                        data.seek(-length, 2)
                        image = decode_cover(data.read(length))
                        if image.height() > best.height():
                            best = image
                            if best.height() >= 164:
                                return best
                except (OSError, ValueError):
                    continue
    return best


def _member(zipfile, name, limit):
    info = zipfile.getinfo(name)
    if info.file_size > limit:
        raise ValueError('ZIP member too large for a cover preview')
    return zipfile.read(info)


def _epub_cover(path):
    with ZipFile(path) as archive:
        container = ElementTree.fromstring(_member(archive, 'META-INF/container.xml', _MAX_XML_BYTES))
        rootfile = container.find('.//{*}rootfile')
        if rootfile is None:
            return QImage()
        opf_name = rootfile.attrib['full-path']
        package = ElementTree.fromstring(_member(archive, opf_name, _MAX_XML_BYTES))
        cover_ids = {m.get('content') for m in package.findall('.//{*}metadata/{*}meta')
                     if m.get('name', '').lower() == 'cover' and m.get('content')}
        items = package.findall('.//{*}manifest/{*}item')
        for item in items:
            if 'cover-image' not in item.get('properties', '').split() and item.get('id') not in cover_ids:
                continue
            ref = urlsplit(item.get('href', ''))
            name = unquote(ref.path)
            if not name or ref.scheme or ref.netloc or name.startswith('/') or '\\' in name:
                continue
            name = posixpath.normpath(posixpath.join(posixpath.dirname(opf_name), name))
            if not name.startswith(('../', '/')):
                return decode_cover(_member(archive, name, MAX_COVER_BYTES))
    return QImage()


def load_cover(book):
    """Return an aspect-preserving local thumbnail or a null QImage."""
    filename = getattr(book, 'filename', None)
    if not filename:
        return QImage()
    path = Path(filename)
    catalog = Path(getattr(book, 'catalog_dir', None) or path.parent.parent)
    image_id = getattr(book, 'image_id', None)
    cached = QImage()
    if isinstance(image_id, str) and re.fullmatch(r'[\w .-]{1,200}', image_id):
        try:
            lookup = _device_cover if catalog.name.lower() == '.kobo' else _desktop_cover
            cached = lookup(catalog, image_id)
            if cached.height() >= 164:
                return cached
        except OSError:
            pass  # Source can disappear between selection and loading.
    try:
        if getattr(book, 'catalog_dir', None) and path.resolve().parent != (catalog / 'kepub').resolve():
            return QImage()
        embedded = _epub_cover(path)
        if embedded.height() > cached.height():
            return embedded
    except (OSError, EOFError, KeyError, ValueError, RuntimeError, BadZipFile, ZlibError, ElementTree.ParseError):
        pass
    return cached
