"""A single light stylesheet, kept in one place so the window code stays clean."""

STYLESHEET = """
QWidget {
    font-family: "Segoe UI", "SF Pro Text", "Ubuntu", sans-serif;
    font-size: 13px;
    color: #1b2330;
}
QMainWindow, QTabWidget::pane, QScrollArea { background: #f4f6fa; }
QTabWidget::pane { border: none; }
QTabBar::tab {
    background: transparent;
    padding: 8px 16px;
    margin-right: 2px;
    border-bottom: 2px solid transparent;
    color: #5b6676;
}
QTabBar::tab:selected {
    color: #1b2330;
    border-bottom: 2px solid #3b6fd4;
    font-weight: 600;
}

#chatView, #chatContainer { background: #f4f6fa; }
#sidePanel { background: #ffffff; border-right: 1px solid #dfe4ec; }

#userBubble {
    background: #e4edfd;
    border: 1px solid #cfdefb;
    border-radius: 10px;
}
#assistantBubble {
    background: #ffffff;
    border: 1px solid #e1e6ee;
    border-radius: 10px;
}
#bubbleRole {
    color: #6b7688;
    font-size: 11px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.6px;
}
#bubbleBody { font-size: 13.5px; line-height: 150%; }
#bubbleSources {
    color: #4a6da8;
    font-size: 11.5px;
    border-top: 1px solid #e6eaf1;
    padding-top: 6px;
}
#chatNotice { color: #7b8698; font-size: 12px; padding: 6px; }
#emptyHint, #panelSummary, #fieldHint, #privacyNote {
    color: #7b8698;
    font-size: 11.5px;
}
#emptyHint { padding: 24px 8px; }
#privacyNote { border-top: 1px solid #e1e6ee; padding-top: 10px; }

QPushButton {
    background: #ffffff;
    border: 1px solid #cbd3e0;
    border-radius: 6px;
    padding: 6px 14px;
}
QPushButton:hover { background: #f0f3f9; }
QPushButton:disabled { color: #a7b0bf; background: #f2f4f8; }
#primaryButton, #askButton {
    background: #3b6fd4;
    border: 1px solid #3b6fd4;
    color: #ffffff;
    font-weight: 600;
}
#primaryButton:hover, #askButton:hover { background: #3462bd; }
#primaryButton:disabled, #askButton:disabled {
    background: #b9c7e4; border-color: #b9c7e4; color: #f0f3f9;
}

QListWidget#documentList {
    background: #ffffff;
    border: 1px solid #dfe4ec;
    border-radius: 6px;
}
QListWidget#documentList::item { padding: 8px; border-bottom: 1px solid #eef1f6; }
QListWidget#documentList::item:selected { background: #e4edfd; color: #1b2330; }

QGroupBox {
    border: 1px solid #dfe4ec;
    border-radius: 6px;
    background: #ffffff;
    margin-top: 10px;
    padding: 10px 4px 4px 4px;
    font-weight: 600;
}
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; }

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit {
    background: #ffffff;
    border: 1px solid #cbd3e0;
    border-radius: 6px;
    padding: 5px 7px;
    selection-background-color: #3b6fd4;
}
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus { border-color: #3b6fd4; }

#questionInput { font-size: 13.5px; }
#composer { background: #ffffff; border-top: 1px solid #dfe4ec; }

QProgressBar {
    border: 1px solid #cbd3e0;
    border-radius: 6px;
    background: #eef1f6;
    text-align: center;
    height: 16px;
}
QProgressBar::chunk { background: #3b6fd4; border-radius: 5px; }

QStatusBar { background: #ffffff; border-top: 1px solid #dfe4ec; }
QStatusBar::item { border: none; }
#statusOk { color: #1f8a53; font-weight: 600; }
#statusBad { color: #c0392b; font-weight: 600; }
#statusIdle { color: #7b8698; }
"""
