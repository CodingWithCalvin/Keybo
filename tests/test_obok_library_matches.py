"""Exercise the Obok book picker with calibre's own database and Qt runtime."""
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

    source = Path(__file__).resolve().parents[1] / 'Obok_plugin'
    package = shutil.make_archive(str(tmp_path / 'obok'), 'zip', source)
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

    app = Application([])
    loader.load(package)
    from calibre_plugins.obok_dedrm.action import InterfacePluginAction
    from calibre_plugins.obok_dedrm.dialogs import BookListTableWidget, Qt
    from calibre_plugins.obok_dedrm.library_matches import save_match, saved_matches
    from calibre_plugins.obok_dedrm.utilities import set_plugin_icon_resources

    with ZipFile(package) as archive:
        set_plugin_icon_resources('Obok DeDRM', {'images/obok.png': archive.read('images/obok.png')})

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
        save_match(first.new_api, linked.volumeid, target)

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
        check_grouped_picker(app, action, all_books, check_status(action, all_books), target, other_target)

        api.remove_books({target})
        assert saved_matches(api, books) == {}


def check_grouped_picker(app, action, books, status, target, other_target):
    from unittest.mock import patch

    from calibre_plugins.obok_dedrm.dialogs import MatchLibraryDialog, Qt, SelectionDialog
    from calibre_plugins.obok_dedrm.library_matches import saved_matches

    dialog = SelectionDialog(None, action, books, status)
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
