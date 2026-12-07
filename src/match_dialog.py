# -*- coding: utf-8 -*-
from __future__ import absolute_import, unicode_literals

__license__ = 'GPL v3'

try:
    from PyQt5.Qt import (QAbstractItemView, QAbstractTableModel, QDialog,
                          QDialogButtonBox, QLabel, QLineEdit, QModelIndex,
                          Qt, QTableView, QVBoxLayout)
except ImportError:
    from PyQt4.Qt import (QAbstractItemView, QAbstractTableModel, QDialog,
                          QDialogButtonBox, QLabel, QLineEdit, QModelIndex,
                          Qt, QTableView, QVBoxLayout)

from calibre.utils.icu import lower

try:
    load_translations()
except NameError:
    pass


class LibraryBookModel(QAbstractTableModel):
    """Read only the fields used by the chooser and render visible rows on demand."""

    def __init__(self, db, parent):
        QAbstractTableModel.__init__(self, parent)
        ids = db.all_book_ids()
        titles = db.all_field_for('title', ids)
        authors = db.all_field_for('authors', ids)
        self.books = []
        for book_id in ids:
            title = titles.get(book_id) or ''
            author = ' & '.join(authors.get(book_id) or ())
            searchable = lower('{} {} #{}'.format(title, author, book_id))
            self.books.append((book_id, title, author, searchable))
        self.books.sort(key=lambda row: (lower(row[1]), lower(row[2]), row[0]))
        self.rows = self.books
        self.headers = (_('ID'), _('Title'), _('Authors'))

    def filter(self, query):
        words = lower(query).split()
        self.beginResetModel()
        self.rows = ([row for row in self.books if all(word in row[3] for word in words)]
                     if words else self.books)
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.headers)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self.headers[section]

    def data(self, index, role=Qt.DisplayRole):
        if index.isValid() and role in (Qt.DisplayRole, Qt.ToolTipRole):
            return self.rows[index.row()][index.column()]


class MatchLibraryDialog(QDialog):
    def __init__(self, parent, db, book, matched_id=None):
        QDialog.__init__(self, parent)
        self.book_id = matched_id
        self.setWindowTitle(_('Match to library'))
        layout = QVBoxLayout(self)
        source = QLabel(self)
        source.setTextFormat(Qt.PlainText)
        source.setWordWrap(True)
        source.setText(' — '.join(x for x in (book.title, book.author) if x) or book.volumeid)
        layout.addWidget(source)

        self.search = QLineEdit(self)
        self.search.setPlaceholderText(_('Search by title, author, or calibre ID'))
        layout.addWidget(self.search)
        self.results = QTableView(self)
        self.model = LibraryBookModel(db, self)
        self.results.setModel(self.model)
        self.results.setSelectionMode(QAbstractItemView.SingleSelection)
        self.results.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.results.verticalHeader().hide()
        self.results.setColumnWidth(0, 64)
        self.results.setColumnWidth(1, 300)
        self.results.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.results)
        self.no_matches = QLabel(_('No matching books. Try part of a title or an author name.'), self)
        layout.addWidget(self.no_matches)

        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        self.save_button = self.buttons.button(QDialogButtonBox.Ok)
        self.save_button.setText(_('Save match'))
        if matched_id is not None:
            self.remove_button = self.buttons.addButton(_('Remove saved match'), QDialogButtonBox.ActionRole)
            self.remove_button.clicked.connect(self.remove_match)
        layout.addWidget(self.buttons)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.results.doubleClicked.connect(self.accept)
        self.results.selectionModel().selectionChanged.connect(self.update_selection)
        self.search.textChanged.connect(self.search_changed)

        title = db.field_for('title', matched_id) if matched_id is not None else book.title
        self.search.setText((title or '').partition(':')[0].strip())
        if not self.model.rows and book.author:
            self.search.setText(book.author)
        self.no_matches.setVisible(not self.model.rows)
        if matched_id is not None:
            for index, row in enumerate(self.model.rows):
                if row[0] == matched_id:
                    self.results.selectRow(index)
                    break
        self.update_selection()
        self.search.selectAll()
        self.search.setFocus()
        self.resize(680, 420)

    def search_changed(self, text):
        self.model.filter(text)
        self.no_matches.setVisible(not self.model.rows)
        self.update_selection()

    def update_selection(self):
        self.save_button.setEnabled(bool(self.results.selectionModel().selectedRows()))

    def accept(self):
        selection = self.results.selectionModel().selectedRows()
        if selection:
            self.book_id = self.model.rows[selection[0].row()][0]
            QDialog.accept(self)

    def remove_match(self):
        self.book_id = None
        QDialog.accept(self)
