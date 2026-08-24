"""Application entry point."""
from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from docdesk.config import APP_NAME, ORG_NAME
from docdesk.ui.theme import STYLESHEET

MISSING_DEPS_HINT = (
    "A required package is missing:\n\n{error}\n\n"
    "Install the dependencies with:\n    pip install -r requirements.txt"
)


def main() -> int:
    app = QApplication(sys.argv)
    # Set these before anything asks for the per-user data directory.
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(ORG_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setStyleSheet(STYLESHEET)

    try:
        from docdesk.ui.main_window import MainWindow
    except ImportError as exc:
        QMessageBox.critical(None, "DocDesk", MISSING_DEPS_HINT.format(error=exc))
        return 1

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
