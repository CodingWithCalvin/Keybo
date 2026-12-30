"""Exercise the Keybo book picker with calibre's own database and Qt runtime."""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def test_saved_match_in_book_picker(tmp_path):
    calibre_debug = shutil.which('calibre-debug')
    if not calibre_debug:
        import pytest
        pytest.skip('calibre-debug is not installed')

    source = Path(__file__).resolve().parents[1] / 'src'
    package = shutil.make_archive(str(tmp_path / 'Keybo'), 'zip', source)
    env = dict(os.environ, CALIBRE_CONFIG_DIRECTORY=str(tmp_path / 'profile'),
               QT_QPA_PLATFORM='offscreen')
    env.pop('CALIBRE_OVERRIDE_DATABASE_PATH', None)
    # calibre limits the length of a new library path on Windows. pytest's
    # per-test directory often exceeds that limit even for a short username.
    parent = min((tempfile.gettempdir(), os.getcwd()), key=len) if os.name == 'nt' else tmp_path
    # Some calibre builds run optimized Python. Keep the child process's
    # assertions active even when its interpreter strips them by default.
    run_checks = (
        "import sys\n"
        "from pathlib import Path\n"
        "script = sys.argv.pop(1)\n"
        "exec(compile(Path(script).read_bytes(), script, 'exec', optimize=0), "
        "{'__name__': '__main__', '__file__': script})"
    )
    with tempfile.TemporaryDirectory(dir=parent) as library:
        subprocess.run([calibre_debug, '-c', run_checks, '--', __file__, package, library],
                       env=env, check=True, timeout=60)


def check_book_picker(package, library):
    from contextlib import closing
    from types import SimpleNamespace
    from zipfile import ZipFile

    from calibre.customize.zipplugin import loader
    from calibre.ebooks.metadata.book.base import Metadata
    from calibre.gui2 import Application
    from calibre.library import db
    from calibre.utils.config import JSONConfig

    app = Application([])
    previous = JSONConfig('plugins/obok_dedrm_prefs')
    with previous:
        previous['kobo_serials'] = ['example-serial']
        previous['kobo_directory'] = '/previous/kobo'
        previous['finding_homes_for_formats'] = 'Never'
    previous_bytes = Path(previous.file_path).read_bytes()

    plugin = loader.load(package)
    from calibre_plugins.keybo import PLUGIN_VERSION
    from calibre_plugins.keybo.keybo import keybo
    from calibre_plugins.keybo.keybo.version import VERSION
    from calibre_plugins.keybo.action import InterfacePluginAction
    from calibre_plugins.keybo.dialogs import BookListTableWidget, Qt
    from calibre_plugins.keybo.library_matches import save_match, saved_matches
    from calibre_plugins.keybo.utilities import set_plugin_icon_resources

    assert plugin.name == 'Keybo'
    assert plugin.version == VERSION
    assert PLUGIN_VERSION == keybo.__version__ == '.'.join(map(str, VERSION))
    check_migrated_prefs(previous, previous_bytes)

    with ZipFile(package) as archive:
        set_plugin_icon_resources('Keybo', {'images/keybo.png': archive.read('images/keybo.png')})

    check_no_source_action()
    check_source_import_routing()

    def kobo_book(volumeid, title):
        return SimpleNamespace(volumeid=volumeid, title=title, author='Kobo author',
                               filename=None, series=None, series_index=None, has_drm=False)

    linked = kobo_book('file:///linked', 'Zulu')
    missing = kobo_book('missing', 'Alpha')
    missing.has_drm = True
    books = [linked, missing]
    with closing(db(library)) as first:
        other_target = first.new_api.create_book_entry(Metadata('Shared credit', ['Jane Smith', 'Sam Jones']))
        shared = kobo_book('shared', 'Shared credit')
        shared.author = 'Jane Smith, Sam Jones'
        shared.has_drm = True
        check_status = InterfacePluginAction.get_library_status
        assert check_status(SimpleNamespace(db=first.new_api), [shared]) == {'shared': True}
        target = first.new_api.create_book_entry(Metadata('Local title', ['Local author']))
        legacy_key = 'file%3A///linked'
        legacy_uuid = first.new_api.field_for('uuid', target)
        first.new_api.set_pref(legacy_key, legacy_uuid, namespace='obok_dedrm_library_matches')

    with closing(db(library)) as reopened:
        api = reopened.new_api
        api.set_field('title', {target: 'Renamed locally'})
        matches = saved_matches(api, books)
        assert matches == {linked.volumeid: target}

        table = BookListTableWidget(None)
        table.populate_table(books, {book.volumeid: False for book in books}, matches)
        table.sortItems(table.TITLE, Qt.AscendingOrder)
        app.processEvents()
        assert table.book_at_row(0) is missing
        table.select_missing()
        assert table.get_books() == [missing]
        check_match_context_menu(app, table, linked)

        unknown = kobo_book('unknown', 'Uncredited')
        unknown.author = None
        all_books = [linked, missing, shared, unknown]
        action = SimpleNamespace(db=api)
        check_picker_size(app, action)
        check_grouped_picker(app, action, all_books, check_status(action, all_books), target, other_target)
        check_source_picker(app, action, linked, missing, kobo_book('missing', 'Desktop edition'))
        check_edition_preview(app, action, Path(package).parent)

        save_match(api, linked.volumeid, other_target)
        assert saved_matches(api, books) == {linked.volumeid: other_target}
        assert api.pref(legacy_key, namespace='obok_dedrm_library_matches') == legacy_uuid
        save_match(api, linked.volumeid, None)
        assert saved_matches(api, books) == {}

    with closing(db(library)) as restarted:
        api = restarted.new_api
        assert saved_matches(api, books) == {}
        assert api.pref(legacy_key, namespace='obok_dedrm_library_matches') == legacy_uuid
        save_match(api, linked.volumeid, other_target)
        api.remove_books({other_target})
        assert saved_matches(api, books) == {}
        gui_action = make_gui_action(api)
        check_live_device_signals(gui_action)
        check_import_formats(gui_action, api, Path(package).parent)
        check_import_errors(gui_action, Path(package).parent)
    check_toolbar_startup(package, plugin)


def check_picker_size(app, action):
    from unittest.mock import patch
    from calibre.gui2 import gprefs
    from calibre_plugins.keybo.dialogs import SelectionDialog
    from qt.core import QDialog, QRect, QScreen, QSize

    def open_picker():
        return SelectionDialog(None, action, 'usb', lambda _: ([], {}, ''), {'usb'})

    def old_geometry(size):
        dialog = QDialog()
        dialog.resize(size)
        return bytearray(dialog.saveGeometry())

    legacy_key = 'Keyboplugin:selections dialog'
    current_key = legacy_key + ':v2'
    with patch.object(QScreen, 'availableGeometry', return_value=QRect(0, 0, 1920, 1080)):
        fresh = open_picker()
        assert fresh.size() == QSize(1440, 850)
        fresh.reject()

    del gprefs[current_key]
    gprefs[legacy_key] = old_geometry(QSize(480, 360))
    with patch.object(QScreen, 'availableGeometry', return_value=QRect(0, 0, 800, 700)):
        upgraded = open_picker()
        assert upgraded.size() == QSize(720, 630)
        upgraded.show()
        app.processEvents()
        upgraded.resize(660, 500)
        upgraded.reject()
        gprefs.refresh()
        reopened = open_picker()
        assert reopened.size() == QSize(660, 500)
        reopened.reject()

        del gprefs[current_key]
        gprefs[legacy_key] = old_geometry(QSize(750, 680))
        larger = open_picker()
        assert larger.size() == QSize(750, 680)
        larger.reject()


def check_toolbar_startup(package, plugin_class):
    from unittest.mock import Mock

    from calibre.gui2 import gprefs
    from qt.core import QAction, QWidget

    def start_plugin():
        gui = QWidget()
        gui.keyboard = Mock()
        plugin = plugin_class(package).load_actual_plugin(gui)
        plugin.plugin_path = package
        plugin.qaction = QAction(gui)
        plugin.genesis()
        gprefs.refresh()

    toolbar = 'action-layout-toolbar'
    device = 'action-layout-toolbar-device'
    menu = 'action-layout-menubar'
    gprefs[toolbar] = []
    gprefs[device] = []
    start_plugin()
    assert list(gprefs[toolbar]) == list(gprefs[device]) == ['Keybo']

    # A later startup must retain an intentional removal and a custom order.
    gprefs[toolbar] = ['Add Books']
    gprefs[device] = ['Send To Device', 'Keybo', 'View']
    start_plugin()
    assert list(gprefs[toolbar]) == ['Add Books']
    assert list(gprefs[device]) == ['Send To Device', 'Keybo', 'View']
    gprefs[device] = ['View']
    start_plugin()
    assert list(gprefs[toolbar]) == ['Add Books']
    assert list(gprefs[device]) == ['View']

    # A user who already placed Keybo in a menu keeps that placement on upgrade.
    del gprefs['keybo_toolbar_initialized']
    gprefs[menu] = ['Preferences', 'Keybo']
    start_plugin()
    assert list(gprefs[menu]) == ['Preferences', 'Keybo']
    assert list(gprefs[toolbar]) == ['Add Books']
    assert list(gprefs[device]) == ['View']

    # The native installer loads the action against an already running GUI
    # before asking for locations. Choosing none leaves every layout alone.
    del gprefs['keybo_toolbar_initialized']
    gprefs[menu] = ['Preferences']
    gui = QWidget()
    gui.bars_manager = Mock()
    plugin_class(package).load_actual_plugin(gui)
    gprefs.refresh()
    start_plugin()
    assert list(gprefs[menu]) == ['Preferences']
    assert list(gprefs[toolbar]) == ['Add Books']
    assert list(gprefs[device]) == ['View']


def check_no_source_action():
    from unittest.mock import Mock, patch
    from calibre_plugins.keybo import action

    state = Mock()
    state.gui.device_manager.connected_device = None
    state._available_sources = lambda: action.InterfacePluginAction._available_sources(state)
    with patch.object(action, 'desktop_library_dir', return_value='/orphaned/catalog'), \
            patch.object(action, 'desktop_app_installed', return_value=False), \
            patch.object(action, 'showErrorDlg') as message, patch.object(action, 'SelectionDialog') as picker:
        action.InterfacePluginAction.launch_keybo(state)
    picker.assert_not_called()
    message.assert_called_once()
    text = message.call_args[0][0]
    assert 'Connected Device' in text and 'Kobo Desktop' in text


def check_source_import_routing():
    from contextlib import ExitStack
    from functools import partial
    from types import SimpleNamespace
    from unittest.mock import Mock, call, patch
    from calibre_plugins.keybo import action

    usb_book = SimpleNamespace(volumeid='usb-id', title='USB', filename='', has_drm=True)
    desktop_book = SimpleNamespace(volumeid='desktop-id', title='Desktop', filename='', has_drm=True)
    usb = Mock(kobodir='/reader', books=[usb_book], userkeys=[b'usb-test'])
    desktop = Mock(kobodir='/desktop', books=[desktop_book], userkeys=[b'desktop-test'])
    paths = {'usb': '/reader', 'desktop': '/desktop'}
    owners = {}
    state = Mock()
    api = action.InterfacePluginAction
    # Exercise both catalog loading and the real per-book progress callback,
    # stopping at the reader boundary before any file is opened.
    state.get_decrypted_kobo_books = partial(api.get_decrypted_kobo_books, state)
    state.decryptBook.return_value = {'success': False}
    state.books_to_add = []
    state.duplicate_book_list = []
    state.decryption_errors = []

    def dispatch(parent, books, callback, *args, **kwargs):
        for book in books:
            callback(book)
        return SimpleNamespace(wasCanceled=lambda: False)

    with ExitStack() as cleanup, patch.object(action, 'KoboLibrary', side_effect=[usb, desktop]), \
            patch.object(action, 'legacy_obok', return_value=Mock(get_legacy_cookie_id=None)), \
            patch.object(action, 'DecryptAddProgressDialog', side_effect=dispatch):
        books, _, warning = api._load_source(
            state, 'both', paths=paths, libraries={}, library_by_volume=owners, cleanup=cleanup)
        assert not warning
        assert {book.volumeid for book in books} == set(owners) == {'usb-id', 'desktop-id'}
        keys = api._selected_book_keys(state, books, owners)
        api._import_selected(state, books, keys)
    state.decryptBook.assert_has_calls([call(usb_book, [b'usb-test']),
                                        call(desktop_book, [b'desktop-test'])], any_order=True)
    assert state.decryptBook.call_count == 2
    usb.close.assert_called_once()
    desktop.close.assert_called_once()


def write_sample_kepub(path, title, sentence):
    from zipfile import ZipFile

    chapter = (
        '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>Chapter one</title></head>'
        '<body><div id="book-columns"><div id="book-inner"><p>'
        f'<span class="koboSpan" id="kobo.1.1">{sentence}</span> '
        '<span class="koboSpan" id="kobo.1.2">Another sentence.</span>'
        '</p></div></div></body></html>'
    ).encode()
    with ZipFile(path, 'w') as archive:
        archive.writestr('mimetype', b'application/epub+zip')
        archive.writestr('META-INF/container.xml', (
            '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">'
            '<rootfiles><rootfile full-path="OEBPS/book.opf" media-type="application/oebps-package+xml"/>'
            '</rootfiles></container>'
        ))
        archive.writestr('OEBPS/book.opf', (
            '<package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="id">'
            '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
            f'<dc:title>{title}</dc:title><dc:creator>Example Author</dc:creator>'
            f'<dc:identifier id="id">urn:keybo:{path.name}</dc:identifier><dc:language>en</dc:language>'
            '</metadata><manifest><item id="chapter" href="chapter.xhtml" media-type="application/xhtml+xml"/>'
            '</manifest><spine><itemref idref="chapter"/></spine></package>'
        ))
        archive.writestr('OEBPS/chapter.xhtml', chapter)
    return chapter


def make_gui_action(db):
    from types import SimpleNamespace
    from unittest.mock import Mock
    from qt.core import QWidget
    from calibre_plugins.keybo.action import InterfacePluginAction

    gui = QWidget()
    gui.current_db = SimpleNamespace(new_api=db)
    gui.library_view = Mock()
    return InterfacePluginAction(gui, '')


def check_import_formats(plugin, db, directory):
    from io import BytesIO
    from unittest.mock import Mock, patch
    from zipfile import ZipFile
    from calibre.ebooks.metadata.book.base import Metadata

    from calibre_plugins.keybo import action
    from calibre_plugins.keybo.keybo.keybo import KoboBook

    # Let the real action, progress dialogs and library API handle the import.
    # Supply the picker result directly and suppress the final modal report.
    picker = Mock()
    picker.exec_.return_value = True

    def run_import(book, fmt):
        picker.import_format = fmt
        picker.getBooks.return_value = [book]
        plugin.launch_keybo()
        assert not plugin.decryption_errors

    with patch.object(plugin, '_available_sources', return_value={'usb': str(directory)}), \
            patch.object(action, 'SelectionDialog', return_value=picker), \
            patch.object(action, 'showErrorDlg', side_effect=AssertionError), \
            patch.object(action, 'cfg', {'finding_homes_for_formats': 'Always'}), \
            patch.object(plugin, 'wrap_up_results'):
        for first, second in [('EPUB', 'KEPUB'), ('KEPUB', 'EPUB')]:
            title = 'Sample title for ' + first
            path = directory / ('volume-' + first.lower())
            chapter = write_sample_kepub(path, title, 'A sentence on the Kobo.')
            book = KoboBook(path.name, title, str(path), 'drm-free', None, author='Example Author')
            run_import(book, first)
            [(book_id, mi)] = plugin.ids_of_new_books
            assert set(db.formats(book_id)) == {first}
            assert db.field_for('title', book_id) == title
            assert db.field_for('authors', book_id) == ('Example Author',)
            first_file = db.format(book_id, first)

            with patch.dict(action.cfg, finding_homes_for_formats='Ask'), \
                    patch.object(action, 'question_dialog', autospec=True, return_value=True) as question:
                run_import(book, second)
            question.assert_called_once()
            assert f'Add {second} ' in question.call_args.args[2]
            assert question.call_args.kwargs['det_msg'] == title
            assert not plugin.ids_of_new_books
            assert [target for target, _ in plugin.successful_format_adds] == [book_id]
            assert set(db.formats(book_id)) == {first, second}
            assert db.format(book_id, first) == first_file
            originals = {fmt: db.format(book_id, fmt) for fmt in (first, second)}
            for data in originals.values():
                with ZipFile(BytesIO(data)) as archive:
                    assert archive.read('OEBPS/chapter.xhtml') == chapter

            write_sample_kepub(path, title, 'This attempted replacement must be skipped.')
            run_import(book, first)
            assert not plugin.ids_of_new_books and not plugin.successful_format_adds
            assert [skipped.title for skipped in plugin.no_home_for_book] == [title]
            assert db.find_identical_books(mi) == {book_id}
            assert {fmt: db.format(book_id, fmt) for fmt in originals} == originals

        # Two store editions with identical credits should have independent
        # import histories, including when the second is added as another format.
        twins = []
        for volume in ('store-edition-a', 'store-edition-b'):
            path = directory / volume
            write_sample_kepub(path, 'Same title', volume)
            twins.append(KoboBook(volume, 'Same title', str(path), 'drm-free', None, author='Example Author'))
        run_import(twins[0], 'KEPUB')
        first_id = plugin.ids_of_new_books[0][0]
        assert plugin.get_library_status(twins) == {'store-edition-a': True, 'store-edition-b': False}
        run_import(twins[1], 'EPUB')
        second_id = plugin.ids_of_new_books[0][0]
        assert second_id != first_id
        assert db.formats(first_id) == ('KEPUB',)
        assert db.field_for('identifiers', second_id)['kobo-volumeid'] == 'store-edition-b'
        db.set_field('title', {second_id: 'Renamed locally'})
        run_import(twins[1], 'KEPUB')
        assert [target for target, _ in plugin.successful_format_adds] == [second_id]
        assert plugin.get_library_status(twins) == {'store-edition-a': True, 'store-edition-b': True}

        # Libraries created before Keybo tracked volume IDs can have an ISBN,
        # an ambiguous title-only entry, or a store URL slug in the 'kobo' field.
        old = db.create_book_entry(Metadata('Legacy editions', ['Example Author']))
        for b in twins:
            b.title = 'Legacy editions'
            b.volumeid = 'legacy-' + b.volumeid
        assert list(plugin.get_library_status(twins).values()) == [None, None]
        twins[0].isbn, twins[1].isbn = '9783161484100', '9780306406157'
        db.set_field('identifiers', {old: {'kobo': 'legacy-store-slug', 'isbn': '0306406152'}})
        assert plugin.get_library_status(twins) == {twins[0].volumeid: False, twins[1].volumeid: True}

    path = directory / 'synthetic-decrypt-result.epub'
    write_sample_kepub(path, 'Title from the output archive', 'A synthetic chapter.')
    protected = KoboBook('protected', 'Catalog title', None, 'kepub', None)
    plugin.import_format = 'KEPUB'
    plugin.books_to_add = []
    with path.open('rb') as stream, patch.object(plugin, 'decryptBook', return_value={
            'success': True, 'fileobj': stream}) as decrypt:
        assert plugin.get_decrypted_kobo_books(protected, {protected.volumeid: [b'fixture']})
    decrypt.assert_called_once_with(protected, [b'fixture'])
    [(metadata, formats)] = plugin.books_to_add
    assert metadata.title == 'Title from the output archive'
    assert formats == {'KEPUB': str(path)}


def check_import_errors(plugin, directory):
    from contextlib import redirect_stdout
    from io import StringIO
    from types import SimpleNamespace
    from unittest.mock import Mock, patch
    from zipfile import ZipFile

    from calibre_plugins.keybo import action

    output_dir = directory / 'diagnostic-outputs'
    output_dir.mkdir()
    filename = directory / 'diagnostic-source.epub'
    rejected_resource = Mock()
    rejected_resource.decrypt.side_effect = ValueError('fixture rejected')
    book = SimpleNamespace(title='Example <title>', filename=str(filename), volumeid='sample',
                           import_source='USB & test', has_drm=True, encryptedfiles={'chapter': rejected_resource})
    plugin.import_format = 'EPUB'
    plugin.tdir = str(output_dir)
    plugin.books_to_add = []
    plugin.decryption_errors = []
    plugin.ids_of_new_books = plugin.successful_format_adds = []
    plugin.no_home_for_book = []
    plugin.add_books_cancelled = plugin.add_formats_cancelled = False
    key = b'private-fixture-only'
    captured = StringIO()

    def fails(keys, expected):
        with redirect_stdout(captured):
            assert not plugin.get_decrypted_kobo_books(book, {book.volumeid: keys})
        title, source, reason = plugin.decryption_errors[-1]
        assert (title, source) == (book.title, book.import_source)
        assert expected in reason, reason
        assert key.decode() not in reason
        assert list(output_dir.iterdir()) == []
        assert not plugin.books_to_add

    fails([key], 'file is missing')
    filename.write_bytes(b'truncated')
    fails([key], 'damaged or incomplete')
    with ZipFile(filename, 'w') as archive:
        archive.writestr('chapter', b'fixture')
    fails([], 'No keys were available')
    fails([key], 'None of the available keys could decrypt')
    rejected_resource.decrypt.assert_called_once_with(key, b'fixture')
    with patch.object(action, 'PersistentTemporaryFile', side_effect=OSError('disk full')):
        fails([key], 'temporary import file')
    assert key.decode() not in captured.getvalue()
    plugin.count = len(plugin.decryption_errors)
    _, log = plugin.build_report()
    assert len(plugin.decryption_errors) == log.count('Example &lt;title&gt; (USB &amp; test)')
    assert all(reason in log for _, _, reason in plugin.decryption_errors)
    plugin.decryption_errors = plugin.decryption_errors[:1]
    plugin.count = 1
    message, _ = plugin.build_report()
    assert 'Example &lt;title&gt; (USB &amp; test)' in message and 'file is missing' in message


def check_live_device_signals(plugin):
    from unittest.mock import Mock, patch
    from calibre.gui2.device import device_signals
    from calibre_plugins.keybo import action

    available = {'usb': '/reader', 'desktop': '/desktop'}
    usb_catalog = Mock(kobodir='/reader', books=[])
    initial_desktop = Mock(kobodir='/desktop', books=[])
    desktop_catalog = Mock(kobodir='/desktop', books=[])
    refreshed_desktop = Mock(kobodir='/desktop', books=[])

    def hotplug(dialog):
        combo = dialog.source_combo
        usb_item = combo.model().item(combo.findData('usb'))
        assert combo.currentData() == 'both' and usb_item.isEnabled()
        combo.setCurrentIndex(combo.findData('usb'))
        del available['usb']
        device_signals.device_connection_changed.emit(False)
        assert combo.currentData() == 'desktop' and not usb_item.isEnabled()
        usb_catalog.close.assert_called_once()
        initial_desktop.close.assert_called_once()

        # A connection notification can precede mount availability.
        device_signals.device_connection_changed.emit(True)
        assert not usb_item.isEnabled()
        available['usb'] = '/reader'
        device_signals.device_metadata_available.emit()
        assert usb_item.isEnabled() and combo.currentData() == 'desktop'
        desktop_catalog.close.assert_called_once()
        return dialog.Rejected

    catalogs = [usb_catalog, initial_desktop, desktop_catalog, refreshed_desktop]
    with patch.object(plugin, '_available_sources', side_effect=available.copy) as lookup, \
            patch.object(action, 'KoboLibrary', side_effect=catalogs), \
            patch.object(action.SelectionDialog, 'exec_', hotplug):
        plugin.launch_keybo()
        refreshed_desktop.close.assert_called_once()
        lookup.reset_mock()
        device_signals.device_connection_changed.emit(False)
        device_signals.device_metadata_available.emit()
        lookup.assert_not_called()

    def single_source_picker(dialog):
        assert dialog.source_combo.currentData() == 'both'
        return dialog.Rejected

    for name, path in available.items():
        catalog = Mock(kobodir=path, books=[])
        with patch.object(plugin, '_available_sources', return_value={name: path}), \
                patch.object(action, 'KoboLibrary', return_value=catalog) as load, \
                patch.object(action.SelectionDialog, 'exec_', single_source_picker):
            plugin.launch_keybo()
        load.assert_called_once()
        assert load.call_args.kwargs['source'] == name
        catalog.close.assert_called_once()


def check_migrated_prefs(previous, previous_bytes):
    from calibre.utils.config import JSONConfig
    from calibre_plugins.keybo.config import ConfigWidget, load_plugin_prefs, plugin_prefs

    assert Path(plugin_prefs.file_path) == Path(JSONConfig('plugins/keybo_prefs').file_path)
    widget = ConfigWidget(None)
    assert widget.tmpserials == previous['kobo_serials']
    assert widget.kobodirectory == previous['kobo_directory']
    assert plugin_prefs['finding_homes_for_formats'] == 'Never'

    widget.tmpserials.clear()
    widget.kobodirectory = '/keybo/kobo'
    widget.save_settings()
    widget.close()
    reloaded = load_plugin_prefs()
    assert reloaded['kobo_serials'] == []
    assert reloaded['kobo_directory'] == '/keybo/kobo'
    assert Path(previous.file_path).read_bytes() == previous_bytes


def check_grouped_picker(app, action, books, status, target, other_target):
    from unittest.mock import patch

    from calibre_plugins.keybo import PLUGIN_VERSION
    from calibre_plugins.keybo.dialogs import MatchLibraryDialog, Qt, SelectionDialog
    from calibre_plugins.keybo.library_matches import saved_matches

    dialog = SelectionDialog(None, action, 'usb', lambda source: (books, status, ''), {'usb'})
    assert dialog.windowTitle() == 'Keybo v' + PLUGIN_VERSION
    dialog.show()
    app.processEvents()
    upper, lower = dialog.unmatched_table, dialog.matched_table

    def ids(table):
        return [table.book_at_row(i).volumeid for i in range(table.rowCount())]

    def selected():
        return {book.volumeid for book in dialog.getBooks()}

    def choose_match(table, volumeid, book_id):
        # Exercise the row signal, saved link and dialog update. Substitute only
        # the modal chooser's answer so the test can change matching decisions.
        def accept(chooser):
            chooser.book_id = book_id
            return True
        with patch.object(MatchLibraryDialog, 'exec_', accept):
            table.match_requested.emit(ids(table).index(volumeid))

    assert upper.isVisible() and not lower.isVisible()
    assert not dialog.matched_toggle.isChecked() and not lower.get_books()
    assert set(ids(upper)) == {'missing', 'unknown'}
    assert set(ids(lower)) == {'file:///linked', 'shared'}
    dialog.select_all_button.click()
    assert selected() == {'missing', 'unknown'}
    dialog.select_drm_button.click()
    assert selected() == {'missing'}
    dialog.matched_toggle.click()
    assert lower.isVisible()
    dialog.select_free_button.click()
    assert selected() == {'file:///linked', 'unknown'}
    dialog.select_all_button.click()
    assert selected() == {book.volumeid for book in books}
    dialog.matched_toggle.click()
    assert selected() == {'missing', 'unknown'} and not lower.get_books()
    dialog.select_missing_button.click()
    assert selected() == {'missing'}

    upper.sortItems(upper.TITLE, Qt.DescendingOrder)
    lower.sortItems(lower.TITLE, Qt.AscendingOrder)
    choose_match(upper, 'missing', target)
    assert ids(upper) == ['unknown'] and ids(lower).count('missing') == 1
    assert not lower.isVisible() and 'missing' not in selected()
    dialog.matched_toggle.click()
    choose_match(lower, 'missing', other_target)
    assert ids(lower).count('missing') == 1 and 'missing' not in ids(upper)
    assert saved_matches(action.db, books)['missing'] == other_target
    choose_match(lower, 'missing', None)
    assert ids(upper).count('missing') == 1 and 'missing' not in ids(lower)
    assert 'missing' not in saved_matches(action.db, books)
    dialog.close()


def check_source_picker(app, action, linked, reader_book, desktop_book):
    from calibre_plugins.keybo.config import load_plugin_prefs, plugin_prefs
    from calibre_plugins.keybo.dialogs import SelectionDialog

    sources = {
        'usb': ([linked, reader_book], {linked.volumeid: False, reader_book.volumeid: False}, ''),
        'desktop': ([], {}, 'Kobo Desktop is unavailable.'),
    }
    calls = []

    def load_source(source):
        calls.append(source)
        return sources[source]

    def enabled_choices(combo):
        return {combo.itemData(i) for i in range(combo.count()) if combo.model().item(i).isEnabled()}

    if 'import_format' in plugin_prefs:
        del plugin_prefs['import_format']
    dialog = SelectionDialog(None, action, 'desktop', load_source, {'usb', 'desktop'})
    dialog.show()
    app.processEvents()
    combo = dialog.source_combo
    assert enabled_choices(combo) == {'usb', 'desktop', 'both'}
    assert [combo.itemText(i) for i in range(combo.count())] == ['Connected Device', 'Kobo Desktop', 'Both']
    assert combo.currentText() == 'Kobo Desktop'
    assert dialog.source_message.isVisible() and dialog.source_message.text() == sources['desktop'][2]
    assert combo.isEnabled() and not dialog.import_button.isEnabled()
    assert [dialog.format_combo.itemText(i) for i in range(dialog.format_combo.count())] == ['EPUB', 'KEPUB']
    assert dialog.import_format == 'KEPUB'

    combo.setCurrentIndex(combo.findData('usb'))
    assert combo.currentText() == 'Connected Device'
    assert not dialog.source_message.isVisible()
    assert dialog.unmatched_table.rowCount() == 1 and dialog.matched_table.rowCount() == 1
    dialog.matched_toggle.click()
    dialog.select_all_button.click()
    assert {b.volumeid for b in dialog.getBooks()} == {linked.volumeid, reader_book.volumeid}

    sources['desktop'] = ([desktop_book], {desktop_book.volumeid: False}, '')
    combo.setCurrentIndex(combo.findData('desktop'))
    assert not dialog.matched_toggle.isChecked() and dialog.matched_table.rowCount() == 0
    assert dialog.unmatched_table.rowCount() == 1
    # Desktop and USB have different book objects with the same volume ID.
    assert dialog.unmatched_table.book_at_row(0) is desktop_book
    assert dialog.saved_matches == {} and dialog.getBooks() == []
    assert not dialog.import_button.isEnabled()

    sources['both'] = ([linked, desktop_book], {linked.volumeid: False, desktop_book.volumeid: False}, '')
    combo.setCurrentIndex(combo.findData('both'))
    assert combo.currentText() == 'Both' and not dialog.source_message.isVisible()
    assert dialog.unmatched_table.book_at_row(0) is desktop_book
    assert dialog.matched_table.book_at_row(0) is linked
    dialog.matched_toggle.click()
    dialog.select_all_button.click()
    assert dialog.getBooks() == [desktop_book, linked]

    sources['usb'] = ([], {}, '')
    combo.setCurrentIndex(combo.findData('usb'))
    assert dialog.source_message.isVisible() and dialog.source_message.text()
    assert dialog.unmatched_table.rowCount() == 0 and dialog.matched_table.rowCount() == 0
    assert not dialog.import_button.isEnabled()
    sources['both'] = ([desktop_book], {desktop_book.volumeid: False}, 'No connected Kobo eReader.')
    combo.setCurrentIndex(combo.findData('both'))
    assert dialog.source_message.isVisible() and dialog.source_message.text() == sources['both'][2]
    assert not dialog.matched_toggle.isChecked() and dialog.getBooks() == []
    dialog.select_all_button.click()
    assert dialog.getBooks() == [desktop_book] and dialog.import_button.isEnabled()
    dialog.import_button.click()
    assert dialog.result() == dialog.Accepted
    assert dialog.import_format == 'KEPUB' and load_plugin_prefs()['import_format'] == 'KEPUB'
    assert calls == ['desktop', 'usb', 'desktop', 'both', 'usb', 'both']

    calls.clear()
    sources['usb'] = ([reader_book], {reader_book.volumeid: False}, '')
    live = SelectionDialog(None, action, 'usb', load_source, {'usb', 'desktop'})
    live.show()
    app.processEvents()
    assert live.import_format == 'KEPUB'
    live.format_combo.setCurrentText('EPUB')
    assert load_plugin_prefs()['import_format'] == 'EPUB'
    combo = live.source_combo
    assert live.getBooks() == [reader_book]
    live.set_available_sources({'desktop'})
    assert enabled_choices(combo) == {'desktop', 'both'}
    assert combo.currentData() == 'desktop' and live.getBooks() == []
    assert live.unmatched_table.book_at_row(0) is desktop_book
    combo.setCurrentIndex(combo.findData('both'))
    live.select_all_button.click()
    live.set_available_sources({'usb', 'desktop'})
    assert combo.currentData() == 'both' and live.getBooks() == []
    assert enabled_choices(combo) == {'usb', 'desktop', 'both'}
    live.set_available_sources(set())
    assert not enabled_choices(combo) and combo.currentIndex() == -1
    assert not live.import_button.isEnabled() and live.source_message.isVisible()
    assert live.unmatched_table.rowCount() == live.matched_table.rowCount() == 0
    live.set_available_sources({'usb'})
    assert enabled_choices(combo) == {'usb', 'both'}
    assert combo.currentData() == 'usb' and not live.source_message.isVisible()
    assert live.unmatched_table.book_at_row(0) is reader_book and live.getBooks() == []
    assert calls == ['usb', 'desktop', 'both', 'both', 'usb']
    live.close()
    assert live.result() == live.Rejected and load_plugin_prefs()['import_format'] == 'EPUB'
    plugin_prefs.refresh()
    reopened = SelectionDialog(None, action, 'usb', load_source, {'usb'})
    assert reopened.import_format == 'EPUB'
    reopened.reject()

    plugin_prefs['import_format'] = 'unsupported'
    fallback = SelectionDialog(None, action, 'usb', load_source, {'usb'})
    assert fallback.import_format == 'KEPUB'
    fallback.reject()


def check_edition_preview(app, action, directory):
    from copy import copy
    from time import monotonic, sleep
    from types import SimpleNamespace
    from unittest.mock import patch
    from zipfile import ZipFile
    from qt.core import QByteArray, QBuffer, QColor, QImage, QIODevice
    from calibre_plugins.keybo.dialogs import SelectionDialog
    from calibre_plugins.keybo import edition_covers

    first = SimpleNamespace(volumeid='edition-one', title='Shared title', author='Shared Author',
                            publisher='First & <Co.>', isbn='9783161484100', import_source='Connected Device',
                            series=None, series_index=None, has_drm=False, image_id=None)
    other = copy(first)
    other.image_id = other.volumeid = '00000000-1111-4222-8333-000000000002'
    other.publisher, other.isbn = 'Second Press', '9780306406157'
    other.catalog_dir = str(directory / 'Connected Device')
    other.filename = str(Path(other.catalog_dir) / 'kepub' / other.volumeid)
    desktop = copy(first)
    desktop.import_source = 'Kobo Desktop'

    def write_cover(book, color, epub3):
        root = directory / book.import_source / 'kepub'
        root.mkdir(parents=True)
        book.filename = str(root / book.volumeid)
        book.catalog_dir = str(root.parent)
        image = QImage(10, 20, QImage.Format.Format_RGB32)
        image.fill(QColor(color))
        data = QByteArray()
        buffer = QBuffer(data)
        assert buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        assert image.save(buffer, 'PNG')
        buffer.close()
        metadata = '' if epub3 else '<meta name="cover" content="illustration"/>'
        properties = ' properties="cover-image"' if epub3 else ''
        with ZipFile(book.filename, 'w') as archive:
            archive.writestr('META-INF/container.xml',
                '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                '<rootfiles><rootfile full-path="OPS/package.opf" media-type="application/oebps-package+xml"/>'
                '</rootfiles></container>')
            archive.writestr('OPS/package.opf',
                '<package xmlns="http://www.idpf.org/2007/opf"><metadata>' + metadata + '</metadata><manifest>'
                '<item id="illustration" href="img/front%20page.png" media-type="image/png"' + properties + '/>'
                '</manifest></package>')
            archive.writestr('OPS/img/front page.png', bytes(data))

    write_cover(first, 'red', epub3=True)
    write_cover(desktop, 'blue', epub3=False)
    sources = {'usb': ([first, other], {first.volumeid: False, other.volumeid: True}, ''),
               'desktop': ([desktop], {desktop.volumeid: False}, '')}
    dialog = SelectionDialog(None, action, 'usb', sources.__getitem__, set(sources))
    dialog.show()
    preview = dialog.edition_preview

    def wait_for(check):
        deadline = monotonic() + 3
        while not check() and monotonic() < deadline:
            app.processEvents()
            sleep(0.005)
        assert check()

    def cover_is(color):
        pixmap = preview.cover.pixmap()
        return pixmap is not None and not pixmap.isNull() and pixmap.toImage().pixelColor(0, 0) == QColor(color)

    wait_for(lambda: cover_is('red'))
    assert all(value in preview.details.toPlainText() for value in
               (first.title, first.author, first.publisher, first.isbn, first.volumeid, first.import_source))
    online_image = QImage(10, 20, QImage.Format.Format_RGB32)
    online_image.fill(QColor('green'))
    with patch.object(preview.request, 'load') as fetch:
        dialog.matched_toggle.click()
        dialog.matched_table.setCurrentCell(0, dialog.matched_table.TITLE)
        wait_for(lambda: preview.book is other and preview.online_button.isVisible())
        assert preview.cover.text() == 'Cover unavailable'
        assert other.volumeid in preview.details.toPlainText() and first.volumeid not in preview.details.toPlainText()
        assert dialog.getBooks() == [first, other]
        fetch.assert_not_called()
        preview.online_button.click()
        fetch.assert_called_once_with(other)
        preview.request.finished.emit(other, QImage())
        assert preview.online_button.isEnabled()
        preview.online_button.click()
        assert fetch.call_count == 2
        dialog.matched_toggle.click()
        wait_for(lambda: preview.book is first and cover_is('red'))
        preview.request.finished.emit(other, online_image)
        assert cover_is('red') and dialog.getBooks() == [first]

        dialog.matched_toggle.click()
        dialog.matched_table.selectRow(0)
        wait_for(lambda: preview.online_button.isVisible() and preview.online_button.isEnabled())
        assert fetch.call_count == 2
        preview.online_button.click()
        preview.request.finished.emit(other, online_image)
        wait_for(lambda: cover_is('green'))
        assert dialog.getBooks() == [first, other]

    dialog.source_combo.setCurrentIndex(dialog.source_combo.findData('desktop'))
    app.processEvents()
    assert not dialog.getBooks() and preview.book is None
    dialog.unmatched_table.setCurrentCell(0, dialog.unmatched_table.TITLE)
    wait_for(lambda: preview.book is desktop and cover_is('blue'))
    assert desktop.import_source in preview.details.toPlainText()
    dialog.set_available_sources(set())
    app.processEvents()
    assert preview.book is None and desktop.volumeid not in preview.details.toPlainText()
    dialog.reject()

    Path(other.filename).write_bytes(b'incomplete archive')
    assert edition_covers.load_cover(other).isNull()
    with patch.object(edition_covers, 'MAX_COVER_BYTES', 8):
        assert edition_covers.load_cover(first).isNull()

    # The catalog image ID identifies the cached cover, independently of the
    # title and book ID, even if the book archive itself is unavailable.
    from calibre.devices.kobo.driver import qhash

    with ZipFile(first.filename) as archive:
        red = archive.read('OPS/img/front page.png')
    cached = copy(other)
    cached.image_id = '00000000-2222-4222-8333-000000000003'
    device = directory / 'fake-reader'
    cached.catalog_dir = str(device / '.kobo')
    cached.filename = str(Path(cached.catalog_dir) / 'kepub' / cached.volumeid)
    hashed = qhash(cached.image_id)
    bucket = device / '.kobo-images' / str(hashed & 255) / str((hashed >> 8) & 255)
    bucket.mkdir(parents=True)
    (bucket / (cached.image_id + ' - N3_LIBRARY_GRID.parsed')).write_bytes(red)
    assert edition_covers.load_cover(cached).pixelColor(0, 0) == QColor('red')

    cached.catalog_dir = desktop.catalog_dir
    cached.filename = str(Path(cached.catalog_dir) / 'kepub' / cached.volumeid)
    bucket = Path(cached.catalog_dir) / 'webcache-4.38' / 'data7' / '0'
    bucket.mkdir(parents=True)
    url = edition_covers.kobo_cover_url(cached).encode('ascii')
    size = str(len(red)).encode('ascii')
    header = (bytes.fromhex('000000e800000007') + len(url).to_bytes(4, 'big') + url
              + bytes.fromhex('0000000e') + b'Content-Length' + len(size).to_bytes(4, 'big') + size)
    (bucket / 'example.d').write_bytes(header + red)
    assert edition_covers.load_cover(cached).pixelColor(0, 0) == QColor('red')
    cached.image_id = cached.volumeid
    assert edition_covers.load_cover(cached).isNull()
    cached.image_id = '../not-a-store-image'
    assert edition_covers.kobo_cover_url(cached) is None


def check_match_context_menu(app, table, linked):
    from PyQt5.Qt import QContextMenuEvent, QEvent, QKeyEvent, Qt, QTimer

    table.show()
    app.processEvents()
    viewport = table.viewport()
    clicked = table.visualItemRect(table.item(1, table.TITLE)).center()
    empty = viewport.rect().bottomLeft()
    assert table.itemAt(empty) is None
    requested = []
    table.match_requested.connect(lambda row: requested.append(table.book_at_row(row)))

    def open_menu(pos, key, reason=QContextMenuEvent.Reason.Mouse):
        menus = []

        def press_key():
            menu = app.activePopupWidget()
            if menu is not None:
                menus.append(menu)
                menu.setActiveAction(menu.actions()[0])
                app.sendEvent(menu, QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier))

        QTimer.singleShot(0, press_key)
        event = QContextMenuEvent(reason, pos, viewport.mapToGlobal(pos))
        app.sendEvent(viewport, event)
        app.processEvents()
        return bool(menus)

    assert not open_menu(empty, Qt.Key.Key_Escape)
    assert open_menu(clicked, Qt.Key.Key_Escape)
    assert requested == []
    assert open_menu(clicked, Qt.Key.Key_Return)
    assert requested == [linked]
    table.setCurrentCell(0, table.TITLE)
    assert open_menu(clicked, Qt.Key.Key_Return, QContextMenuEvent.Reason.Keyboard)
    assert requested == [linked, table.book_at_row(0)]
    table.close()


if __name__ == '__main__':  # Executed by calibre-debug, which need not have pytest.
    check_book_picker(*sys.argv[1:])
