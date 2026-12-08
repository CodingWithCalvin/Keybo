# vim:fileencoding=UTF-8:ts=4:sw=4:sta:et:sts=4:ai
from __future__ import (unicode_literals, division, absolute_import,
                        print_function)

__license__   = 'GPL v3'
__docformat__ = 'restructuredtext en'

TEXT_DRM_FREE = ' (*: drm - free)'
LAB_DRM_FREE = '* : drm - free'

import os
import time
from html import escape

try:
    from PyQt5.Qt import (Qt, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QApplication,
                          QDialogButtonBox, QTextBrowser, QProgressDialog,
                          QTimer, QSize, QDialog, QIcon, QTableWidget, QTableWidgetItem,
                          QContextMenuEvent, QFrame, QGridLayout, QGroupBox, QMenu, QPixmap, QPushButton,
                          QThreadPool, QToolButton, pyqtSignal)
except ImportError:
    from PyQt4.Qt import (Qt, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QApplication,
                          QDialogButtonBox, QTextBrowser, QProgressDialog,
                          QTimer, QSize, QDialog, QIcon, QTableWidget, QTableWidgetItem,
                          QContextMenuEvent, QFrame, QGridLayout, QGroupBox, QMenu, QPixmap, QPushButton,
                          QThreadPool, QToolButton, pyqtSignal)

try:
    from PyQt5.QtWidgets import QAbstractItemView
except ImportError:
    from PyQt4.QtGui import QAbstractItemView

from calibre.gui2 import gprefs, warning_dialog, error_dialog
from calibre.gui2.dialogs.message_box import MessageBox
from calibre_plugins.keybo.config import DEFAULT_IMPORT_FORMAT, IMPORT_FORMATS, plugin_prefs
from calibre_plugins.keybo.edition_covers import kobo_cover_url, load_cover
from calibre_plugins.keybo.library_matches import saved_matches, save_match
from calibre_plugins.keybo.match_dialog import MatchLibraryDialog
from calibre_plugins.keybo.online_cover import KoboCoverRequest

#from calibre.ptempfile import remove_dir

from calibre_plugins.keybo.utilities import (SizePersistedDialog, ImageTitleLayout,
                                            showErrorDlg, get_icon, convert_qvariant, debug_print)
from calibre_plugins.keybo import PLUGIN_NAME, PLUGIN_VERSION

try:
    debug_print("keybo::dialogs.py - loading translations")
    load_translations()
except NameError:
    debug_print("keybo::dialogs.py - exception when loading translations")
    pass # load_translations() added in calibre 1.9


class EditionPreview(QGroupBox):
    local_cover_ready = pyqtSignal(object, object)

    def __init__(self, parent):
        super().__init__(_('Edition details'), parent)
        layout = QHBoxLayout(self)
        artwork = QGridLayout()
        layout.addLayout(artwork)
        self.cover = QLabel(self)
        self.cover.setAccessibleName(_('Edition cover'))
        self.cover.setAlignment(Qt.AlignCenter)
        self.cover.setTextFormat(Qt.PlainText)
        self.cover.setWordWrap(True)
        self.cover.setFixedSize(116, 152)
        artwork.addWidget(self.cover, 0, 0, Qt.AlignCenter)
        self.online_button = QPushButton(_('Load cover from Kobo'), self)
        self.online_button.setAutoDefault(False)
        self.online_button.clicked.connect(self._request_online_cover)
        artwork.addWidget(self.online_button, 0, 0, Qt.AlignHCenter | Qt.AlignBottom)
        artwork.setColumnMinimumWidth(0, self.online_button.sizeHint().width())
        self.online_button.hide()
        self.details = QTextBrowser(self)
        self.details.setFrameShape(QFrame.NoFrame)
        self.details.setAccessibleName(_('Selected edition details'))
        self.details.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        self.details.setTabChangesFocus(True)
        self.details.setFixedHeight(self.cover.height())
        layout.addWidget(self.details, 1)
        self.book = None
        self.reading_cover = False
        self.online_images = {}
        self.request = KoboCoverRequest(self)
        self.request.finished.connect(self._online_cover_ready)
        self.local_cover_ready.connect(self._show_local_cover)
        self.details.setPlainText(_('Select a book to see its edition details.'))
        self.cover_timer = QTimer(self)
        self.cover_timer.setSingleShot(True)
        self.cover_timer.timeout.connect(self._load_cover)

    def show_book(self, book):
        if book is self.book:
            return
        self.cover_timer.stop()
        self.request.cancel()
        self.book = book
        self.cover.clear()
        self.online_button.hide()
        self.online_button.setEnabled(True)
        if book is None:
            self.details.setPlainText(_('Select a book to see its edition details.'))
            return
        fields = (
            (_('Publisher'), getattr(book, 'publisher', None)),
            (_('ISBN'), getattr(book, 'isbn', None)),
            (_('Kobo volume ID'), book.volumeid),
            (_('Source'), getattr(book, 'import_source', None)),
        )
        rows = ''.join('<tr><td>{}</td><td>{}</td></tr>'.format(
            escape(label), escape(str(value or _('Not listed')))) for label, value in fields)
        self.details.setHtml('<b>{}</b><br>{}<table cellspacing="2">{}</table>'.format(
            escape(book.title or _('Untitled')), escape(book.author or ''), rows))
        # Arrowing through the list should only read a cover for the row the user stops on.
        self.cover_timer.start(100)

    def _load_cover(self):
        if self.book is None or self.reading_cover:
            return
        self.reading_cover = True
        book = self.book

        def read():
            try:
                image = load_cover(book)
            except Exception:
                image = None
            try:
                self.local_cover_ready.emit(book, image)
            except RuntimeError:
                pass  # The picker was closed while the reader was responding.

        QThreadPool.globalInstance().start(read)

    def _show_local_cover(self, book, image):
        self.reading_cover = False
        if book is not self.book:
            if not self.cover_timer.isActive():
                self._load_cover()
            return
        self.cover_timer.stop()
        if image is None or image.isNull():
            url = kobo_cover_url(book)
            if url in self.online_images:
                self._show_image(self.online_images[url])
                return
            self.cover.setText(_('Cover unavailable'))
            self.online_button.setVisible(bool(url))
        else:
            self._show_image(image)

    def _request_online_cover(self):
        if self.book is not None:
            self.online_button.setEnabled(False)
            self.cover.setText(_('Loading cover…'))
            self.request.load(self.book)

    def _online_cover_ready(self, book, image):
        if book is not self.book:
            return
        self.online_button.setEnabled(True)
        if image is None or image.isNull():
            self.cover.setText(_('Cover unavailable'))
        else:
            url = kobo_cover_url(book)
            if url:
                if len(self.online_images) >= 16 and url not in self.online_images:
                    del self.online_images[next(iter(self.online_images))]
                self.online_images[url] = image
            self._show_image(image)

    def _show_image(self, image):
        self.online_button.hide()
        pixmap = QPixmap.fromImage(image)
        ratio = self.cover.devicePixelRatioF()
        scaled = pixmap.scaled(self.cover.size() * ratio, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        scaled.setDevicePixelRatio(ratio)
        self.cover.setPixmap(scaled)


class SelectionDialog(SizePersistedDialog):
    '''
    Dialog to select the kobo books to decrypt
    '''
    legacy_geometry_key = PLUGIN_NAME + 'plugin:selections dialog'

    def __init__(self, gui, interface_action, source, load_source, available_sources):
        '''
        :param gui: Parent gui
        :param interface_action: InterfaceActionObject (InterfacePluginAction class from action.py)
        :param source: initial catalogue ('usb', 'desktop', or 'both')
        :param load_source: returns the source's books, their library status, and a message
        :param available_sources: individual source IDs found when opening the dialog
        '''
        
        self.gui = gui
        self.interface_action = interface_action
        self.load_source = load_source

        SizePersistedDialog.__init__(self, gui, self.legacy_geometry_key + ':v2')
        self.setWindowTitle(_(PLUGIN_NAME + ' v' + PLUGIN_VERSION))
        self.setMinimumWidth(300)
        self.setMinimumHeight(300)
        layout = QVBoxLayout(self)
        self.setLayout(layout)
        title_layout = ImageTitleLayout(self, 'images/keybo.png', PLUGIN_NAME)
        layout.addLayout(title_layout)

        help_label = QLabel(_('<a href="http://www.foo.com/">Help</a>'), self)
        help_label.setTextInteractionFlags(Qt.LinksAccessibleByMouse | Qt.LinksAccessibleByKeyboard)
        help_label.setAlignment(Qt.AlignRight)
        help_label.linkActivated.connect(self._help_link_activated)
        title_layout.addWidget(help_label)
        title_layout.setAlignment(Qt.AlignTop)

        source_layout = QHBoxLayout()
        source_label = QLabel(_('&Source'), self)
        self.source_combo = QComboBox(self)
        self.source_combo.addItem(_('Connected Device'), 'usb')
        self.source_combo.addItem(_('Kobo Desktop'), 'desktop')
        self.source_combo.addItem(_('Both'), 'both')
        self.source_combo.setCurrentIndex(self.source_combo.findData(source))
        source_label.setBuddy(self.source_combo)
        source_layout.addWidget(source_label)
        source_layout.addWidget(self.source_combo)
        format_label = QLabel(_('Import &as'), self)
        self.format_combo = QComboBox(self)
        self.format_combo.addItems(IMPORT_FORMATS)
        previous_format = plugin_prefs['import_format']
        self.format_combo.setCurrentText(previous_format if previous_format in IMPORT_FORMATS else DEFAULT_IMPORT_FORMAT)
        self.format_combo.currentTextChanged.connect(self._remember_import_format)
        format_label.setBuddy(self.format_combo)
        source_layout.addWidget(format_label)
        source_layout.addWidget(self.format_combo)
        source_layout.addStretch()
        layout.addLayout(source_layout)

        self.source_message = QLabel(self)
        self.source_message.setTextFormat(Qt.PlainText)
        self.source_message.setWordWrap(True)
        layout.addWidget(self.source_message)
        layout.addSpacing(5)
        self.unmatched_label = QLabel(self)
        self.unmatched_table = BookListTableWidget(self)
        layout.addWidget(self.unmatched_label)
        layout.addWidget(self.unmatched_table, 1)

        self.matched_toggle = QToolButton(self)
        self.matched_toggle.setCheckable(True)
        self.matched_toggle.setAutoRaise(True)
        self.matched_toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.matched_table = BookListTableWidget(self)
        layout.addWidget(self.matched_toggle, 0, Qt.AlignLeft)
        layout.addWidget(self.matched_table, 1)
        self.edition_preview = EditionPreview(self)
        self.finished.connect(lambda result: self.edition_preview.show_book(None))
        layout.addWidget(self.edition_preview)
        self.matched_toggle.toggled.connect(self._show_matched)
        self._show_matched(False)

        self.unmatched_table.match_requested.connect(lambda row: self._match_to_library(self.unmatched_table, row))
        self.matched_table.match_requested.connect(lambda row: self._match_to_library(self.matched_table, row))

        layout.addSpacing(10)
        selection_box = QDialogButtonBox()
        self.select_all_button = selection_box.addButton(_("Select all shown"), QDialogButtonBox.ResetRole)
        self.select_all_button.setToolTip(_("Select all books in the expanded sections."))
        self.select_all_button.clicked.connect(self._select_all_clicked)
        self.select_missing_button = selection_box.addButton(_("Select missing"), QDialogButtonBox.ResetRole)
        self.select_missing_button.setToolTip(_("Select books marked as missing from the current calibre library."))
        self.select_missing_button.clicked.connect(self._select_missing_clicked)
        self.select_drm_button = selection_box.addButton(_("All with DRM"), QDialogButtonBox.ResetRole)
        self.select_drm_button.setToolTip(_("Select books with DRM in the expanded sections."))
        self.select_drm_button.clicked.connect(lambda: self._select_drm(True))
        self.select_free_button = selection_box.addButton(_("All DRM free"), QDialogButtonBox.ResetRole)
        self.select_free_button.setToolTip(_("Select DRM-free books in the expanded sections."))
        self.select_free_button.clicked.connect(lambda: self._select_drm(False))
        layout.addWidget(selection_box)

        button_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.import_button = button_box.button(QDialogButtonBox.Ok)
        self.import_button.setText(_("Import selected"))
        button_box.button(QDialogButtonBox.Cancel).setText(_("Close"))
        button_box.accepted.connect(self._ok_clicked)
        button_box.rejected.connect(self.reject)
        layout.addWidget(button_box)

        for table in (self.unmatched_table, self.matched_table):
            table.itemSelectionChanged.connect(self._update_import_button)
            table.itemSelectionChanged.connect(self._update_edition_preview)
            table.currentCellChanged.connect(self._update_edition_preview)
            table.itemClicked.connect(self._update_edition_preview)
            table.focused.connect(self._update_edition_preview)
        self.set_available_sources(available_sources)
        if self.unmatched_table.rowCount():
            self.unmatched_table.selectRow(0)
        self.source_combo.currentIndexChanged.connect(self._source_changed)
        self.resize_dialog()

    def resize_dialog(self):
        if self.geom and self.restoreGeometry(self.geom):
            return

        # Migrate the old compact default once, preserving any larger saved window.
        legacy = gprefs.get(self.legacy_geometry_key)
        restored = bool(legacy and self.restoreGeometry(legacy))
        if restored and (self.isMaximized() or self.isFullScreen()):
            return
        screen = self.gui.screen() if self.gui is not None and not restored else self.screen()
        area = screen.availableGeometry()
        size = QSize(min(1440, area.width() * 9 // 10), min(850, area.height() * 9 // 10))
        if restored:
            size = size.expandedTo(self.size())
            if size == self.size():
                return
        self.resize(size)
        if restored:
            frame = self.frameGeometry()
            frame.moveCenter(area.center())
            self.move(frame.topLeft())

    def set_available_sources(self, available_sources):
        combo = self.source_combo
        enabled = set(available_sources)
        if enabled:
            enabled.add('both')
        selected = combo.currentData()
        if selected not in enabled:
            selected = next((source for source in ('usb', 'desktop') if source in enabled), None)
        # Update the model and selection together, then reload the active catalogue once.
        blocked = combo.blockSignals(True)
        try:
            for index in range(combo.count()):
                combo.model().item(index).setEnabled(combo.itemData(index) in enabled)
            combo.setCurrentIndex(combo.findData(selected) if selected else -1)
        finally:
            combo.blockSignals(blocked)
        self._source_changed(combo.currentIndex())

    def _source_changed(self, index):
        if index < 0:
            books, library_status = [], {}
            message = _('Connect a Kobo eReader or set up Kobo Desktop to show books.')
        else:
            books, library_status, message = self.load_source(self.source_combo.itemData(index))
        self.library_status = library_status
        self.saved_matches = saved_matches(self.interface_action.db, books)
        self.matched_toggle.setChecked(False)
        self.unmatched_table.clearSelection()
        self.matched_table.clearSelection()
        unmatched, matched = [], []
        for book in books:
            if self._is_matched(book):
                matched.append(book)
            else:
                unmatched.append(book)
        self.unmatched_table.populate_table(unmatched, library_status, self.saved_matches)
        self.matched_table.populate_table(matched, library_status, self.saved_matches)
        self._update_section_counts()
        self.source_message.setText(message or ('' if books else _('No books found in this source.')))
        self.source_message.setVisible(bool(self.source_message.text()))
        self._update_import_button()
        self._update_edition_preview()

    def _update_import_button(self):
        self.import_button.setEnabled(any(table.selectionModel().hasSelection() for table in self._visible_tables()))

    def _update_edition_preview(self, *args):
        tables = list(self._visible_tables())
        active = self.sender()
        if active in tables:
            tables.remove(active)
            tables.insert(0, active)
        for table in tables:
            row = table.currentRow()
            title = table.item(row, table.TITLE)
            if title is None or not title.isSelected():
                selected = table.selectionModel().selectedRows(table.TITLE)
                title = table.item(selected[0].row(), table.TITLE) if selected else None
            if title is not None:
                self.edition_preview.show_book(table.book_at_row(title.row()))
                return
        self.edition_preview.show_book(None)

    def _is_matched(self, book):
        return book.volumeid in self.saved_matches or self.library_status[book.volumeid] is True

    def _update_section_counts(self):
        self.unmatched_label.setText(_('Unmatched books ({0})').format(self.unmatched_table.rowCount()))
        self.matched_toggle.setText(_('Matched books ({0})').format(self.matched_table.rowCount()))

    def _show_matched(self, expanded):
        if not expanded:
            self.matched_table.clearSelection()
        self.matched_table.setVisible(expanded)
        self.matched_toggle.setArrowType(Qt.DownArrow if expanded else Qt.RightArrow)
        self._update_edition_preview()

    def _visible_tables(self):
        if self.matched_toggle.isChecked():
            return (self.unmatched_table, self.matched_table)
        return (self.unmatched_table,)

    def _match_to_library(self, table, row):
        book = table.book_at_row(row)
        db = self.interface_action.db
        chooser = MatchLibraryDialog(self, db, book, self.saved_matches.get(book.volumeid))
        if not chooser.exec_():
            return
        book_id = chooser.book_id
        try:
            save_match(db, book.volumeid, book_id)
        except Exception as err:
            error_dialog(self, _("Match to library"), _("Could not save the library match."),
                         det_msg=str(err), show=True)
            return
        if book_id is None:
            self.saved_matches.pop(book.volumeid, None)
        else:
            self.saved_matches[book.volumeid] = book_id
        destination = self.matched_table if self._is_matched(book) else self.unmatched_table
        status = self.library_status[book.volumeid]
        if destination is table:
            table.set_library_status(row, status, book_id)
        else:
            table.move_book(row, destination, status, book_id)
            self._update_section_counts()

    def _select_all_clicked(self):
        for table in self._visible_tables():
            table.selectAll()

    def _select_missing_clicked(self):
        self.matched_table.clearSelection()
        self.unmatched_table.select_missing()

    def _select_drm(self, has_drm):
        for table in self._visible_tables():
            table.select_drm(has_drm)

    def _help_link_activated(self, url):
        '''
        :param url: Dummy url to pass to the show_help method of the InterfacePluginAction class
        '''
        self.interface_action.show_help()

    def _ok_clicked(self):
        '''
        Build an index of the selected titles
        '''
        if any(table.selectionModel().hasSelection() for table in self._visible_tables()):
            self.accept()
        else:
            msg = 'You must make a selection!'
            showErrorDlg(msg, self)

    @property
    def import_format(self):
        return self.format_combo.currentText()

    def _remember_import_format(self, selected_format):
        plugin_prefs['import_format'] = selected_format

    def getBooks(self):
        '''
        Method to return the selected books
        '''
        return [book for table in self._visible_tables() for book in table.get_books()]


class BookListTableWidget(QTableWidget):

    DRM, TITLE, IN_LIBRARY, DOWNLOADED, AUTHOR, PUBLISHER, SERIES = range(7)
    match_requested = pyqtSignal(int)
    focused = pyqtSignal()

    def __init__(self, parent):
        QTableWidget.__init__(self, parent)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.match_menu = QMenu(self)
        self.match_action = self.match_menu.addAction(_('Match to library'))

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.focused.emit()

    def contextMenuEvent(self, event):
        if event.reason() == QContextMenuEvent.Reason.Keyboard:
            item = self.currentItem()
            if item is None:
                return
            pos = self.viewport().mapToGlobal(self.visualItemRect(item).center())
        else:
            item = self.itemAt(event.pos())
            pos = event.globalPos()
        if item is not None and self.match_menu.exec_(pos) == self.match_action:
            self.match_requested.emit(item.row())

    def populate_table(self, books, library_status, saved_matches):
        self.setSortingEnabled(False)
        self.clear()
        self.setAlternatingRowColors(True)
        self.setRowCount(len(books))
        header_labels = ['DRM', _('Title'), _('In calibre'), _('Downloaded'), _('Author'), _('Publisher'), _('Series')]
        self.setColumnCount(len(header_labels))
        self.setHorizontalHeaderLabels(header_labels)
        self.horizontalHeaderItem(self.IN_LIBRARY).setToolTip(_('Shows saved matches and automatic library matches for this edition.'))
        self.horizontalHeaderItem(self.DOWNLOADED).setToolTip(_('Date the book file was downloaded to this computer or device.'))
        self.verticalHeader().setDefaultSectionSize(24)
        self.horizontalHeader().setStretchLastSection(True)

        for row, book in enumerate(books):
            self.populate_table_row(row, book, library_status[book.volumeid], saved_matches.get(book.volumeid))

        self.resizeColumnsToContents()
        self.setMinimumColumnWidth(self.TITLE, 100)
        self.setMinimumColumnWidth(self.AUTHOR, 100)
        self.setMinimumSize(300, 0)
        self.setSortingEnabled(True)

    def setMinimumColumnWidth(self, col, minimum):
        if self.columnWidth(col) < minimum:
            self.setColumnWidth(col, minimum)

    def populate_table_row(self, row, book, in_library, matched_id):
        if book.has_drm:
            icon = get_icon('drm-locked.png')
            val = 1
        else:
            icon = get_icon('drm-unlocked.png')
            val = 0

        status_cell = IconWidgetItem(None, icon, val)
        status_cell.setData(Qt.UserRole, val)
        self.setItem(row, self.DRM, status_cell)
        title_cell = ReadOnlyTableWidgetItem(book.title)
        title_cell.setData(Qt.UserRole, book)
        self.setItem(row, self.TITLE, title_cell)
        self.set_library_status(row, in_library, matched_id)
        self.setItem(row, self.DOWNLOADED, DateTableWidgetItem(self.get_download_time(book)))
        self.setItem(row, self.AUTHOR, AuthorTableWidgetItem(book.author, book.author or ''))
        self.setItem(row, self.PUBLISHER, ReadOnlyTableWidgetItem(getattr(book, 'publisher', None)))
        self.setItem(row, self.SERIES, SeriesTableWidgetItem(book.series, book.series_index))

    def move_book(self, row, destination, in_library, matched_id):
        # Fill the entire destination row before its sort column can move it.
        sorting = destination.isSortingEnabled()
        destination.setSortingEnabled(False)
        new_row = destination.rowCount()
        destination.insertRow(new_row)
        destination.populate_table_row(new_row, self.book_at_row(row), in_library, matched_id)
        self.removeRow(row)
        destination.setSortingEnabled(sorting)

    def set_library_status(self, row, in_library, matched_id):
        if matched_id is not None:
            library_cell = ReadOnlyTableWidgetItem(_('Matched'))
            library_cell.setToolTip(_('Saved match to calibre book #{0}.').format(matched_id))
            library_cell.setData(Qt.UserRole, True)
        elif in_library is None:
            library_cell = ReadOnlyTableWidgetItem(_('Unknown'))
            library_cell.setToolTip(_('Keybo needs more information to identify this edition in your library.'))
        else:
            library_cell = ReadOnlyTableWidgetItem(_('Yes') if in_library else _('No'))
            library_cell.setData(Qt.UserRole, in_library)
        self.setItem(row, self.IN_LIBRARY, library_cell)

    def get_download_time(self, book):
        # The Kobo database does not store a reliable download or purchase date,
        # so use the modification time of the downloaded book file instead.
        # Books that have not been downloaded yet have no file and get no date.
        try:
            return os.path.getmtime(book.filename)
        except (OSError, TypeError):
            return None

    def book_at_row(self, row):
        return convert_qvariant(self.item(row, self.TITLE).data(Qt.UserRole))

    def get_books(self):
        return [self.book_at_row(row) for row in range(self.rowCount())
                if self.item(row, self.DRM).isSelected()]

    def select_drm(self, has_drm):
        self.select_matching(self.DRM, has_drm)

    def select_missing(self):
        self.select_matching(self.IN_LIBRARY, False)

    def select_matching(self, column, value):
        self.clearSelection()
        current_selection_mode = self.selectionMode()
        self.setSelectionMode(QAbstractItemView.MultiSelection)
        for row in range(self.rowCount()):
            if convert_qvariant(self.item(row, column).data(Qt.UserRole)) == value:
                self.selectRow(row)
        self.setSelectionMode(current_selection_mode)


class DecryptAddProgressDialog(QProgressDialog):
    '''
    Use the QTimer singleShot method to dole out books one at
    a time to the indicated callback function from action.py
    '''
    def __init__(self, gui, indices, callback_fn, db, db_type='calibre', status_msg_type='books', action_type=('Decrypting','Decryption')):
        '''
        :param gui: Parent gui
        :param indices: List of Kobo books or list calibre book maps (indicated by param db_type)
        :param callback_fn: the function from action.py that will do the heavy lifting (get_decrypted_kobo_books or add_new_books)
        :param db: kobo database object or calibre database cache (indicated by param db_type)
        :param db_type: string indicating what kind of database param db is
        :param status_msg_type: string to indicate what the ProgressDialog is operating on (cosmetic only)
        :param action_type: 2-Tuple of strings indicating what the ProgressDialog is doing to param status_msg_type (cosmetic only)
        '''

        self.total_count = len(indices)
        QProgressDialog.__init__(self, '', 'Cancel', 0, self.total_count, gui)
        self.setMinimumWidth(500)
        self.indices, self.callback_fn, self.db, self.db_type = indices, callback_fn, db, db_type
        self.action_type, self.status_msg_type = action_type, status_msg_type
        self.gui = gui
        self.setWindowTitle('{0} {1} {2}...'.format(self.action_type[0], self.total_count, self.status_msg_type))
        self.i, self.successes, self.failures = 0, [], []
        QTimer.singleShot(0, self.do_book_action)
        self.exec_()

    def do_book_action(self):
        if self.wasCanceled():
            return self.do_close()
        if self.i >= self.total_count:
            return self.do_close()
        book = self.indices[self.i]
        self.i += 1

        # Get the title and build the caption and label text from the string parameters provided
        if self.db_type == 'calibre':
            dtitle = book[0].title
        elif self.db_type == 'kobo':
            dtitle = book.title
        self.setWindowTitle('{0} {1} {2}  ({3} {4} failures)...'.format(self.action_type[0], self.total_count,
                                                                self.status_msg_type, len(self.failures), self.action_type[1]))
        self.setLabelText('{0}: {1}'.format(self.action_type[0], dtitle))
        # If a calibre db, feed the calibre bookmap to action.py's add_new_books method
        if self.db_type == 'calibre':
            if self.callback_fn([book]):
                self.successes.append(book)
            else:
                self.failures.append(book)
        # If a kobo db, feed the index to the kobo book to action.py's get_decrypted_kobo_books method
        elif self.db_type == 'kobo':
            if self.callback_fn(book):
                debug_print("DecryptAddProgressDialog::do_book_action - decrypted book: '%s'" % dtitle)
                self.successes.append(book)
            else:
                debug_print("DecryptAddProgressDialog::do_book_action - book decryption failed: '%s'" % dtitle)
                self.failures.append(book)
        self.setValue(self.i)

        # Lather, rinse, repeat.
        QTimer.singleShot(0, self.do_book_action)

    def do_close(self):
        self.hide()
        self.gui = None

class AddBookFormatsProgressDialog(QProgressDialog):
    '''
    Add book formats one at a time while keeping the progress dialog responsive.
    '''
    def __init__(self, gui, entries, callback_fn, status_msg_type='formats', action_type=('Adding','Added')):
        '''
        :param gui: Parent gui
        :param entries: List of (calibre book ID, metadata, format file path) tuples
        :param callback_fn: adds the format to the specified calibre book
        :param status_msg_type: string to indicate what the ProgressDialog is operating on (cosmetic only)
        :param action_type: 2-tuple of strings indicating what the ProgressDialog is doing to param status_msg_type (cosmetic only)
        '''

        self.total_count = len(entries)
        QProgressDialog.__init__(self, '', 'Cancel', 0, self.total_count, gui)
        self.setMinimumWidth(500)
        self.entries, self.callback_fn = entries, callback_fn
        self.action_type, self.status_msg_type = action_type, status_msg_type
        self.gui = gui
        self.setWindowTitle('{0} {1} {2}...'.format(self.action_type[0], self.total_count, self.status_msg_type))
        self.i, self.successes, self.failures = 0, [], []
        QTimer.singleShot(0, self.do_book_action)
        self.exec_()

    def do_book_action(self):
        if self.wasCanceled():
            return self.do_close()
        if self.i >= self.total_count:
            return self.do_close()
        book_id, mi, path = self.entries[self.i]
        self.i += 1

        # Get the title and build the caption and label text from the string parameters provided
        dtitle = mi.title
        self.setWindowTitle('{0} {1} {2}  ({3} {4} failures)...'.format(self.action_type[0], self.total_count,
                                                                self.status_msg_type, len(self.failures), self.action_type[1]))
        self.setLabelText('{0}: {1}'.format(self.action_type[0], dtitle))
        if self.callback_fn(book_id, mi, path):
            self.successes.append((book_id, mi, path))
        else:
            self.failures.append((book_id, mi, path))
        self.setValue(self.i)

        # Lather, rinse, repeat
        QTimer.singleShot(0, self.do_book_action)

    def do_close(self):
        self.hide()
        self.gui = None

class ViewLog(QDialog):
    '''
    Show a detailed summary of results as html.
    '''
    def __init__(self, title, html, parent=None):
        '''
        :param title: Caption for window title
        :param html: HTML string log/report
        '''
        QDialog.__init__(self, parent)
        self.l = l = QVBoxLayout()
        self.setLayout(l)

        self.tb = QTextBrowser(self)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        # Rather than formatting the text in <pre> blocks like the calibre
        # ViewLog does, instead just format it inside divs to keep style formatting
        html = html.replace('\t','&nbsp;&nbsp;&nbsp;&nbsp;')#.replace('\n', '<br/>')
        html = html.replace('> ','>&nbsp;')
        self.tb.setHtml('<div>{0}</div>'.format(html))
        QApplication.restoreOverrideCursor()
        l.addWidget(self.tb)

        self.bb = QDialogButtonBox(QDialogButtonBox.Ok)
        self.bb.accepted.connect(self.accept)
        self.bb.rejected.connect(self.reject)
        self.copy_button = self.bb.addButton(_('Copy to clipboard'),
                self.bb.ActionRole)
        self.copy_button.setIcon(QIcon(I('edit-copy.png')))
        self.copy_button.clicked.connect(self.copy_to_clipboard)
        l.addWidget(self.bb)
        self.setModal(False)
        self.resize(QSize(700, 500))
        self.setWindowTitle(title)
        self.setWindowIcon(QIcon(I('dialog_information.png')))
        self.show()

    def copy_to_clipboard(self):
        txt = self.tb.toPlainText()
        QApplication.clipboard().setText(txt)


class ResultsSummaryDialog(MessageBox): 
    def __init__(self, parent, title, msg, log='', det_msg=''):
        '''
        :param log: An HTML log
        :param title: The title for this popup
        :param msg: The msg to display
        :param det_msg: Detailed message
        '''
        MessageBox.__init__(self, MessageBox.INFO, title, msg,
                det_msg=det_msg, show_copy_button=False,
                parent=parent)
        self.log = log
        self.vlb = self.bb.addButton(_('View Report'), self.bb.ActionRole)
        self.vlb.setIcon(QIcon(I('dialog_information.png')))
        self.vlb.clicked.connect(self.show_log)
        self.det_msg_toggle.setVisible(bool(det_msg))
        self.vlb.setVisible(bool(log))

    def show_log(self):
        self.log_viewer = ViewLog(PLUGIN_NAME + ' v' + PLUGIN_VERSION, self.log,
                parent=self)


class ReadOnlyTableWidgetItem(QTableWidgetItem):
    def __init__(self, text):
        if text is None:
            text = ''
        QTableWidgetItem.__init__(self, text, QTableWidgetItem.ItemType.UserType)
        self.setFlags(Qt.ItemIsSelectable|Qt.ItemIsEnabled)

class AuthorTableWidgetItem(ReadOnlyTableWidgetItem):
    def __init__(self, text, sort_key):
        ReadOnlyTableWidgetItem.__init__(self, text)
        self.sort_key = sort_key

    #Qt uses a simple < check for sorting items, override this to use the sortKey
    def __lt__(self, other):
        return self.sort_key < other.sort_key

class DateTableWidgetItem(ReadOnlyTableWidgetItem):
    def __init__(self, timestamp):
        display = ''
        if timestamp:
            display = time.strftime('%Y-%m-%d %H:%M', time.localtime(timestamp))
        ReadOnlyTableWidgetItem.__init__(self, display)
        self.sort_key = timestamp or 0

    #Qt uses a simple < check for sorting items, override this to use the sortKey
    def __lt__(self, other):
        return self.sort_key < other.sort_key

class SeriesTableWidgetItem(ReadOnlyTableWidgetItem):
    def __init__(self, series, series_index=None):
        display = ''
        if series:
            if series_index:
                from calibre.ebooks.metadata import fmt_sidx
                display = '%s [%s]' % (series, fmt_sidx(series_index))
                self.sortKey = '%s%04d' % (series, series_index)
            else:
                display = series
                self.sortKey = series
        ReadOnlyTableWidgetItem.__init__(self, display)

class IconWidgetItem(ReadOnlyTableWidgetItem):
    def __init__(self, text, icon, sort_key):
        ReadOnlyTableWidgetItem.__init__(self, text)
        if icon:
            self.setIcon(icon)
        self.sort_key = sort_key

    #Qt uses a simple < check for sorting items, override this to use the sortKey
    def __lt__(self, other):
        return self.sort_key < other.sort_key

