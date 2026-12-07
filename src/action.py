#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# vim:fileencoding=UTF-8:ts=4:sw=4:sta:et:sts=4:ai

__license__  = 'GPL v3'
__docformat__ = 'restructuredtext en'


import os, traceback, zipfile
import binascii
import shutil
import sqlite3
from contextlib import ExitStack
from functools import partial

try:
    from PyQt5.Qt import QToolButton, QUrl
except ImportError:
    from PyQt4.Qt import QToolButton, QUrl

from calibre.gui2 import gprefs, open_url, question_dialog
from calibre.gui2.actions import InterfaceAction
from calibre.gui2.device import device_signals
from calibre.utils.config import config_dir
from calibre.ptempfile import TemporaryDirectory, PersistentTemporaryFile

from calibre.ebooks.metadata import string_to_authors
from calibre.ebooks.metadata.book.base import Metadata
from calibre.ebooks.metadata.meta import get_metadata

from calibre_plugins.keybo.dialogs import (SelectionDialog, DecryptAddProgressDialog,
                                          AddBookFormatsProgressDialog, ResultsSummaryDialog)
from calibre_plugins.keybo.config import plugin_prefs as cfg
from calibre_plugins.keybo import PLUGIN_NAME, PLUGIN_VERSION, PLUGIN_DESCRIPTION, HELPFILE_NAME
from calibre_plugins.keybo.utilities import (
                            get_icon, set_plugin_icon_resources, showErrorDlg,
                            debug_print
                            )

from calibre_plugins.keybo.obok.desktop import desktop_app_installed
from calibre_plugins.keybo.obok.obok import KoboLibrary, desktop_library_dir, merge_source_books
from calibre_plugins.keybo.obok.legacy_obok import legacy_obok

PLUGIN_ICONS = ['images/keybo.png']

try:
    debug_print("keybo::action.py - loading translations")
    load_translations()
except NameError:
    debug_print("keybo::action.py - exception when loading translations")
    pass # load_translations() added in calibre 1.9

def bhex(smth):
    if not isinstance(smth, (bytes, bytearray)):
      smth = smth.encode('latin-1')
    return binascii.hexlify(smth)


def matches_kobo_metadata(book, find_matches):
    authors = string_to_authors(book.author or '')
    if not (book.title or '').strip() or not authors:
        return None
    if find_matches(Metadata(book.title, authors)):
        return True

    # Kobo also uses "First Author, Second Author". Keep "Last, First"
    # and names with a suffix intact when trying the alternate credits.
    if ',' in book.author:
        credits = []
        for author in authors:
            parts = [part.strip() for part in author.split(',')]
            if all(len(part.split()) > 1 for part in parts):
                credits.extend(parts)
            else:
                credits.append(author)
        if credits != authors:
            return bool(find_matches(Metadata(book.title, credits)))
    return False
    
class InterfacePluginAction(InterfaceAction):
    name = PLUGIN_NAME
    action_spec = (PLUGIN_NAME, None,
            _(PLUGIN_DESCRIPTION), None)
    popup_type = QToolButton.InstantPopup
    action_type = 'current'

    def __init__(self, gui, site_customization):
        super().__init__(gui, site_customization)
        # The GUI installer's placement chooser loads the action after toolbars exist.
        # Let its selections, including an empty selection, stand on the next startup.
        if getattr(gui, 'bars_manager', None) is not None and not gprefs.get('keybo_toolbar_initialized', False):
            gprefs['keybo_toolbar_initialized'] = True

    def genesis(self):
        icon_resources = self.load_resources(PLUGIN_ICONS)
        set_plugin_icon_resources(PLUGIN_NAME, icon_resources)

        self.qaction.setIcon(get_icon(PLUGIN_ICONS[0]))
        self.qaction.triggered.connect(self.launch_keybo)
        self.gui.keyboard.finalize()
        self.configure_default_toolbar()

    def configure_default_toolbar(self):
        if gprefs.get('keybo_toolbar_initialized', False):
            return
        # The GUI installer may already have placed Keybo in a user-selected menu or toolbar.
        already_placed = any(self.name in (gprefs.get('action-layout-' + location) or ())
                             for location in self.all_locations)
        with gprefs:
            if not already_placed:
                for key in ('action-layout-toolbar', 'action-layout-toolbar-device'):
                    gprefs[key] = list(gprefs[key]) + [self.name]
            gprefs['keybo_toolbar_initialized'] = True

    def launch_keybo(self):
        '''
        Main processing/distribution method
        '''
        self.count = 0
        self.books_to_add = []
        self.formats_to_add = []
        self.add_books_cancelled = False
        self.decryption_errors = []
        self.duplicate_book_list = []
        self.no_home_for_book = []
        self.ids_of_new_books = []
        self.successful_format_adds =[]
        self.add_formats_cancelled = False
        self.db = self.gui.current_db.new_api
        self.current_idx = self.gui.library_view.currentIndex()

        print ('Running {}'.format(PLUGIN_NAME + ' v' + PLUGIN_VERSION))
        paths = self._available_sources()
        if not paths:
            showErrorDlg(_('<p>No Kobo book source is available.</p>'
                           '<p><b>Connected Device:</b> Connect your Kobo by USB, tap Connect on the reader, '
                           'and wait for calibre to recognize it.</p>'
                           '<p><b>Kobo Desktop:</b> Install the app and sync your library. '
                           'If you use a custom library folder, select it in Keybo’s settings.</p>'), self.gui)
            return

        with ExitStack() as cleanup:
            libraries = {}
            library_by_volume = {}
            load_source = partial(self._load_source, paths=paths, libraries=libraries,
                                  library_by_volume=library_by_volume, cleanup=cleanup)
            dlg = SelectionDialog(self.gui, self, 'both', load_source, paths)

            def device_changed(*args):
                current = self._available_sources()
                if current != paths:
                    cleanup.close()
                    libraries.clear()
                    library_by_volume.clear()
                    paths.clear()
                    paths.update(current)
                    dlg.set_available_sources(paths)

            with ExitStack() as connections:
                for signal in (device_signals.device_connection_changed, device_signals.device_metadata_available):
                    signal.connect(device_changed)
                    connections.callback(signal.disconnect, device_changed)
                if not dlg.exec_():
                    return
            books = dlg.getBooks()
            if not books:
                return
            self.import_format = dlg.import_format
            keys_by_volume = self._selected_book_keys(books, library_by_volume)
            if all(book.has_drm for book in books) and not any(keys_by_volume.values()):
                showErrorDlg(_('No keys were found for the selected books.'), self.gui)
                return
            with TemporaryDirectory(suffix='_keybo') as self.tdir:
                self._import_selected(books, keys_by_volume)

    def _available_sources(self):
        paths = {}
        device = self.gui.device_manager.connected_device
        mount = getattr(device, '_main_prefix', None)
        if mount and os.path.isfile(os.path.join(mount, '.kobo', 'KoboReader.sqlite')):
            paths['usb'] = mount
        directory = desktop_library_dir(cfg['kobo_directory'])
        if directory and desktop_app_installed(directory):
            paths['desktop'] = directory
        return paths

    def _load_source(self, source, *, paths, libraries, library_by_volume, cleanup):
        active = []
        messages = []
        for name in (('usb', 'desktop') if source == 'both' else (source,)):
            label = _('Connected Device') if name == 'usb' else _('Kobo Desktop')
            if name not in paths:
                messages.append(_('{} is unavailable.').format(label))
                continue
            try:
                if name not in libraries:
                    library = KoboLibrary(cfg['kobo_serials'], device_path=paths.get('usb'),
                                          desktopkobodir=paths.get('desktop'), source=name)
                    if not library.kobodir:
                        messages.append(_('{} is unavailable.').format(label))
                        continue
                    # Read each catalog separately so a damaged one cannot hide the other.
                    try:
                        catalog = library.books
                    except Exception:
                        library.close()
                        raise
                    cleanup.callback(library.close)
                    libraries[name] = (library, catalog)
                active.append(libraries[name])
            except (OSError, sqlite3.Error) as err:
                messages.append(_('Could not read {0}: {1}').format(label, err))

        books, owners = merge_source_books(active)
        library_by_volume.clear()
        library_by_volume.update(owners)
        return books, self.get_library_status(books), '\n'.join(messages)

    def _selected_book_keys(self, books, library_by_volume):
        # Look up keys only when importing, using each book's selected source.
        books = [book for book in books if book.has_drm]
        if not books:
            return {}
        legacy_key = legacy_obok().get_legacy_cookie_id
        keys_by_library = {}
        for book in books:
            library = library_by_volume[book.volumeid]
            if library not in keys_by_library:
                keys = [legacy_key] if legacy_key is not None else []
                try:
                    keys.extend(library.userkeys)
                except Exception:
                    print(_('Could not retrieve keys from the Kobo library.'))
                    traceback.print_exc()
                keys_by_library[library] = keys
        return {book.volumeid: keys_by_library[library_by_volume[book.volumeid]] for book in books}

    def _import_selected(self, books, keys_by_volume):
        self.count = len(books)
        callback = partial(self.get_decrypted_kobo_books, keys_by_volume=keys_by_volume)
        d = DecryptAddProgressDialog(self.gui, books, callback, self.db, 'kobo',
                                     status_msg_type='Kobo books', action_type=('Decrypting', 'Decryption'))
        if d.wasCanceled():
            print(_('{} - Decryption canceled by user.').format(PLUGIN_NAME + ' v' + PLUGIN_VERSION))
            return

        # If we have decrypted books to work with, feed the list of decrypted books details
        # and the callback function (self.add_new_books) to the ProgressDialog dispatcher.
        if len(self.books_to_add):
            d = DecryptAddProgressDialog(self.gui, self.books_to_add, self.add_new_books, self.db, 'calibre',
                               status_msg_type='new calibre books', action_type=('Adding','Addition'))
            # Canceled the "add new books to calibre" process;
            # show the results of what got added before cancellation.
            if d.wasCanceled():
                print (_('{} - "Add books" canceled by user.').format(PLUGIN_NAME + ' v' + PLUGIN_VERSION))
                self.add_books_cancelled = True
                print (_('{} - wrapping up results.').format(PLUGIN_NAME + ' v' + PLUGIN_VERSION))
                self.wrap_up_results()
                return
        # If books couldn't be added because of duplicate entries in calibre, ask
        # if we should try to add the decrypted epubs to existing calibre library entries.
        if len(self.duplicate_book_list):
            if cfg['finding_homes_for_formats'] == 'Always':
                self.process_book_formats()
            elif cfg['finding_homes_for_formats'] == 'Never':
                self.no_home_for_book.extend([entry[0] for entry in self.duplicate_book_list])
            else:
                if self.ask_about_inserting_formats():
                    self.process_book_formats()
                else:
                    self.no_home_for_book.extend([entry[0] for entry in self.duplicate_book_list])

        print (_('{} - wrapping up results.').format(PLUGIN_NAME + ' v' + PLUGIN_VERSION))
        self.wrap_up_results()
        return

    def show_help(self):
        '''
        Extract on demand the help file resource
        '''
        def get_help_file_resource():
            # We will write the help file out every time, in case the user upgrades the plugin zip
            # and there is a newer help file contained within it.
            file_path = os.path.join(config_dir, 'plugins', HELPFILE_NAME)
            file_data = self.load_resources(HELPFILE_NAME)[HELPFILE_NAME].decode('utf-8')
            with open(file_path,'w') as f:
                f.write(file_data)
            return file_path
        url = 'file:///' + get_help_file_resource()
        open_url(QUrl(url))

    def get_library_status(self, books):
        """Match the Kobo catalogue against the currently open calibre library."""
        if hasattr(self.db, 'data_for_find_identical_books'):
            from calibre.db.utils import find_identical_books
            find_matches = partial(find_identical_books, data=self.db.data_for_find_identical_books())
        else:
            find_matches = self.db.find_identical_books

        return {book.volumeid: matches_kobo_metadata(book, find_matches) for book in books}

    def get_decrypted_kobo_books(self, book, keys_by_volume):
        '''
        This method is a call-back function used by DecryptAddProgressDialog in dialogs.py to decrypt Kobo books

        :param book: A KoboBook object that is to be decrypted.
        '''
        try:
            if book.has_drm:
                decrypted = self.decryptBook(book, keys_by_volume[book.volumeid])
                if not decrypted['success']:
                    self.decryption_errors.append((book.title, _('decryption errors')))
                    return False
                path = decrypted['fileobj'].name
                decrypted['fileobj'].close()
            else:
                with open(book.filename, 'rb') as original, PersistentTemporaryFile(
                        '.' + self.import_format.lower(), dir=self.tdir) as output:
                    shutil.copyfileobj(original, output)
                    path = output.name
            # EPUB and KEPUB share the same package metadata.
            with open(path, 'rb') as stream:
                mi = get_metadata(stream, 'epub')
        except OSError as err:
            self.decryption_errors.append((book.title, str(err)))
            return False
        self.books_to_add.append((mi, {self.import_format: path}))
        return True

    def add_new_books(self, books_to_add):
        '''
        This method is a call-back function used by DecryptAddProgressDialog in dialogs.py to add books to calibre
        (It's set up to handle multiple books, but will only be fed books one at a time by DecryptAddProgressDialog)

        :param books_to_add: List of calibre bookmaps (created in get_decrypted_kobo_books)
        '''

        cfg_add_duplicates = (cfg['finding_homes_for_formats'] == 'Add new entry')

        added = self.db.add_books(books_to_add, add_duplicates=cfg_add_duplicates, run_hooks=False)
        if len(added[0]):
            # Record the id(s) that got added
            for id in added[0]:
                print (_('{0} - Added {1}').format(PLUGIN_NAME + ' v' + PLUGIN_VERSION, books_to_add[0][0].title))
                self.ids_of_new_books.append((id, books_to_add[0][0]))
        if len(added[1]):
            # Build a list of details about the books that didn't get added because duplicate were detected.
            for mi, formats in added[1]:
                print (_('{0} - {1} already exists. Will try to add format later.').format(PLUGIN_NAME + ' v' + PLUGIN_VERSION, mi.title))
                self.duplicate_book_list.append((mi, formats[self.import_format], _('duplicate detected')))
            return False
        return True

    def add_book_format(self, book_id, mi, path):
        if self.db.add_format(book_id, self.import_format, path, replace=False, run_hooks=False):
            self.successful_format_adds.append((book_id, mi))
            return True
        self.no_home_for_book.append(mi)
        return False

    def process_book_formats(self):
        for book in self.duplicate_book_list:
            mi, tmp_file = book[0], book[1]
            dup_ids = self.db.find_identical_books(mi)
            home_id = self.find_a_home(dup_ids)
            if home_id is not None:
                self.formats_to_add.append((home_id, mi, tmp_file))
            else:
                self.no_home_for_book.append(mi)
        if self.formats_to_add:
            d = AddBookFormatsProgressDialog(self.gui, self.formats_to_add, self.add_book_format)
            if d.wasCanceled():
                print (_('{} - "Insert formats" canceled by user.').format(PLUGIN_NAME + ' v' + PLUGIN_VERSION))
                self.add_formats_cancelled = True
                return
            #return
        return

    def wrap_up_results(self):
        '''
        Present the results
        '''
        caption = PLUGIN_NAME + ' v' + PLUGIN_VERSION
        # Refresh the gui and highlight new entries/modified entries.
        if len(self.ids_of_new_books) or len(self.successful_format_adds):
            self.refresh_gui_lib()

        msg, log = self.build_report()

        sd = ResultsSummaryDialog(self.gui, caption, msg, log)
        sd.exec_()
        return

    def ask_about_inserting_formats(self):
        caption = PLUGIN_NAME + ' v' + PLUGIN_VERSION
        msg = _('Add {0} to matching books in your calibre library? '
                'Entries that already have {0} will be skipped.').format(self.import_format)
        titles = '\n'.join(entry[0].title for entry in self.duplicate_book_list)
        return question_dialog(self.gui, caption, msg, det_msg=titles)

    def find_a_home(self, ids):
        """Return a matching library entry that can accept the selected format."""
        for id in ids:
            if not self.db.has_format(id, self.import_format):
                return id
        return None

    def refresh_gui_lib(self):
        '''
        Update the GUI; highlight the books that were added/modified
        '''
        if self.current_idx.isValid():
            self.gui.library_view.model().current_changed(self.current_idx, self.current_idx)
        new_entries = [id for id, mi in self.ids_of_new_books]
        if new_entries:
            self.gui.library_view.model().db.data.books_added(new_entries)
            self.gui.library_view.model().books_added(len(new_entries))
        new_entries.extend([id for id, mi in self.successful_format_adds])
        self.gui.db_images.reset()
        self.gui.tags_view.recount()
        self.gui.library_view.model().set_highlight_only(True)
        self.gui.library_view.select_rows(new_entries)
        return

    def decryptBook(self, book, userkeys):
        '''
        Decrypt Kobo book

        :param book: obok file object
        '''
        result = {}
        result['success'] = False
        result['fileobj'] = None

        try:
            zin = zipfile.ZipFile(book.filename, 'r')
        except FileNotFoundError:
            print (_('{0} - File "{1}" not found. Make sure the eBook has been properly downloaded in the Kobo app.').format(PLUGIN_NAME, book.filename))
            return result
        #print ('Kobo library filename: {0}'.format(book.filename))
        for userkey in userkeys:
            print (_('Trying key: '), bhex(userkey))
            try:
                fileout = PersistentTemporaryFile('.' + self.import_format.lower(), dir=self.tdir)
                #print ('Temp file: {0}'.format(fileout.name))
                # modify the output file to be compressed by default
                zout = zipfile.ZipFile(fileout.name, "w", zipfile.ZIP_DEFLATED)
                # ensure that the mimetype file is the first written to the epub container
                # and is stored with no compression
                members = zin.namelist();
                try:
                    members.remove('mimetype')
                except Exception:
                    pass
                zout.writestr('mimetype', 'application/epub+zip', zipfile.ZIP_STORED)
                # end of mimetype mod
                for filename in members:
                    contents = zin.read(filename)
                    if filename in book.encryptedfiles:
                        file = book.encryptedfiles[filename]
                        contents = file.decrypt(userkey, contents)
                        # Parse failures mean the key is probably wrong.
                        file.check(contents)
                    zout.writestr(filename, contents)
                zout.close()
                zin.close()
                result['success'] = True
                result['fileobj'] = fileout
                print ('Success!')
                return result
            except ValueError:
                print (_('Decryption failed, trying next key.'))
                zout.close()
                continue
            except Exception:
                print (_('Unknown Error decrypting, trying next key..'))
                zout.close()
                continue
        zin.close()
        return result

    def build_report(self):
        log = ''
        processed = len(self.ids_of_new_books) + len(self.successful_format_adds)

        if processed == self.count:
            if self.count > 1:
                msg = _('<p>All selected Kobo books added as new calibre books or inserted into existing calibre ebooks.<br /><br />No issues.')
            else:
                # Single book ... don't get fancy.
                title = self.ids_of_new_books[0][1].title if self.ids_of_new_books else self.successful_format_adds[0][1].title
                msg = _('<p>{0} successfully added.').format(title)
            return (msg, log)
        else:
            if self.count != 1:
                msg = _('<p>Not all selected Kobo books made it into calibre.<br /><br />View report for details.')
                log += _('<p><b>Total attempted:</b> {}</p>\n').format(self.count)
                log += _('<p><b>Decryption errors:</b> {}</p>\n').format(len(self.decryption_errors))
                if self.decryption_errors:
                    log += '<ul>\n'
                    for title, reason in self.decryption_errors:
                        log += '<li>{}</li>\n'.format(title)
                    log += '</ul>\n'
                log += _('<p><b>New Books created:</b> {}</p>\n').format(len(self.ids_of_new_books))
                if self.ids_of_new_books:
                    log += '<ul>\n'
                    for id, mi in self.ids_of_new_books:
                        log += '<li>{}</li>\n'.format(mi.title)
                    log += '</ul>\n'
                if self.add_books_cancelled:
                    log += _('<p><b>Duplicates that weren\'t added:</b> {}</p>\n').format(len(self.duplicate_book_list))
                    if self.duplicate_book_list:
                        log += '<ul>\n'
                        for book in self.duplicate_book_list:
                            log += '<li>{}</li>\n'.format(book[0].title)
                        log += '</ul>\n'
                    cancelled_count = self.count - (len(self.decryption_errors) + len(self.ids_of_new_books) + len(self.duplicate_book_list))
                    if cancelled_count > 0:
                        log += _('<p><b>Book imports cancelled by user:</b> {}</p>\n').format(cancelled_count)
                    return (msg, log)
                log += _('<p><b>{0} added to existing calibre books:</b> {1}</p>\n').format(self.import_format, len(self.successful_format_adds))
                if self.successful_format_adds:
                    log += '<ul>\n'
                    for id, mi in self.successful_format_adds:
                        log += '<li>{}</li>\n'.format(mi.title)
                    log += '</ul>\n'
                log += _('<p><b>{0} skipped for existing calibre books:</b> {1}<br />\n').format(self.import_format, len(self.no_home_for_book))
                log += _('You skipped these books or their matching entries already had the selected format.')
                if self.no_home_for_book:
                    log += '<ul>\n'
                    for mi in self.no_home_for_book:
                        log += '<li>{}</li>\n'.format(mi.title)
                    log += '</ul>\n'
                if self.add_formats_cancelled:
                    cancelled_count = self.count - (len(self.decryption_errors) + len(self.ids_of_new_books) + len(self.successful_format_adds) + len(self.no_home_for_book))
                    if cancelled_count > 0:
                        log += _('<p><b>Format imports cancelled by user:</b> {}</p>\n').format(cancelled_count)
                return (msg, log)
            else:

                # Single book ... don't get fancy.
                if self.ids_of_new_books:
                    title = self.ids_of_new_books[0][1].title
                elif self.successful_format_adds:
                    title = self.successful_format_adds[0][1].title
                elif self.no_home_for_book:
                    title = self.no_home_for_book[0].title
                elif self.decryption_errors:
                    title = self.decryption_errors[0][0]
                else:
                    title = _('Unknown Book Title')
                if self.decryption_errors:
                    reason = _('it couldn\'t be decrypted.')
                elif self.no_home_for_book:
                    reason = _('you skipped this book or its matching entries already had {0}.').format(self.import_format)
                else:
                    reason = _('of unknown reasons. Gosh I\'m embarrassed!')
                msg = _('<p>{0} not added because {1}').format(title, reason)
                return (msg, log)

