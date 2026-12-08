from qt.core import QImage, QNetworkAccessManager, QNetworkReply, QNetworkRequest, QObject, QUrl, pyqtSignal

from calibre_plugins.keybo.edition_covers import MAX_COVER_BYTES, decode_cover, kobo_cover_url


class KoboCoverRequest(QObject):
    """Fetch one public store thumbnail when the user asks to see it."""

    finished = pyqtSignal(object, QImage)

    def __init__(self, parent):
        super().__init__(parent)
        self.manager = QNetworkAccessManager(self)
        self.reply = None

    def cancel(self):
        reply = self.reply
        if reply is not None:
            self.reply = None
            reply.abort()
            reply.deleteLater()

    def load(self, book):
        self.cancel()
        url = kobo_cover_url(book)
        if not url:
            self.finished.emit(book, QImage())
            return

        request = QNetworkRequest(QUrl(url))
        request.setTransferTimeout(10000)
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.SameOriginRedirectPolicy)
        reply = self.reply = self.manager.get(request)
        reply.setReadBufferSize(MAX_COVER_BYTES + 1)
        data = bytearray()

        def read():
            if self.reply is not reply:
                return
            if reply.bytesAvailable() > MAX_COVER_BYTES - len(data):
                self.cancel()
                self.finished.emit(book, QImage())
                return
            data.extend(reply.readAll().data())

        def done():
            if self.reply is not reply:
                return
            read()
            if self.reply is reply:
                self.reply = None
                image = decode_cover(bytes(data)) if reply.error() == QNetworkReply.NetworkError.NoError else QImage()
                reply.deleteLater()
                self.finished.emit(book, image)

        reply.readyRead.connect(read)
        reply.finished.connect(done)
