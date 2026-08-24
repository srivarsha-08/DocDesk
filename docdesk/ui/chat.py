"""Scrollable conversation view built from lightweight message bubbles."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

SCROLL_STICKY_PX = 40  # keep following the stream if the user is near the bottom


class MessageBubble(QFrame):
    """A single turn. Assistant bubbles are appended to while streaming."""

    def __init__(self, role: str, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.role = role
        self._text = text
        self.setObjectName("userBubble" if role == "user" else "assistantBubble")
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(6)

        self._who = QLabel("You" if role == "user" else "DocDesk")
        self._who.setObjectName("bubbleRole")
        layout.addWidget(self._who)

        self._body = QLabel(text)
        self._body.setWordWrap(True)
        self._body.setTextFormat(Qt.TextFormat.PlainText)
        self._body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._body.setObjectName("bubbleBody")
        layout.addWidget(self._body)

        self._sources = QLabel()
        self._sources.setWordWrap(True)
        self._sources.setObjectName("bubbleSources")
        self._sources.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self._sources.hide()
        layout.addWidget(self._sources)

    def text(self) -> str:
        return self._text

    def set_text(self, text: str) -> None:
        self._text = text
        self._body.setText(text)

    def append_text(self, fragment: str) -> None:
        self._text += fragment
        self._body.setText(self._text)

    def set_status(self, message: str) -> None:
        """Placeholder text shown until the first token arrives."""
        if not self._text:
            self._body.setText(message)

    def set_sources(self, lines: str) -> None:
        if not lines:
            self._sources.hide()
            return
        self._sources.setText(f"Sources — {lines}")
        self._sources.show()


class ChatView(QScrollArea):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setObjectName("chatView")

        self._container = QWidget()
        self._container.setObjectName("chatContainer")
        self._layout = QVBoxLayout(self._container)
        self._layout.setContentsMargins(16, 16, 16, 16)
        self._layout.setSpacing(12)
        self._layout.addStretch(1)
        self.setWidget(self._container)

    def add_message(self, role: str, text: str = "") -> MessageBubble:
        bubble = MessageBubble(role, text, self._container)
        self._layout.insertWidget(self._layout.count() - 1, bubble)
        QTimer.singleShot(0, self.scroll_to_bottom)
        return bubble

    def add_notice(self, text: str) -> None:
        label = QLabel(text)
        label.setWordWrap(True)
        label.setObjectName("chatNotice")
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._layout.insertWidget(self._layout.count() - 1, label)
        QTimer.singleShot(0, self.scroll_to_bottom)

    def clear(self) -> None:
        while self._layout.count() > 1:
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def at_bottom(self) -> bool:
        bar = self.verticalScrollBar()
        return bar.maximum() - bar.value() <= SCROLL_STICKY_PX

    def scroll_to_bottom(self) -> None:
        bar = self.verticalScrollBar()
        bar.setValue(bar.maximum())

    def append_to(self, bubble: MessageBubble, fragment: str) -> None:
        """Append a streamed fragment, following it only if already at the bottom.

        The check happens before the text grows, and the scroll is deferred so
        Qt has laid the bubble out and the scrollbar range is current.
        """
        was_at_bottom = self.at_bottom()
        bubble.append_text(fragment)
        if was_at_bottom:
            QTimer.singleShot(0, self.scroll_to_bottom)
