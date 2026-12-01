from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout

from ..config import resource_path
from ..identity import identity_problem, load_identity, save_identity
from . import theme


class IdentityDialog(QDialog):
    """Asks for the name + email the SEC requires. Returns Accepted once saved."""

    def __init__(self, parent=None, allow_skip: bool = True):
        super().__init__(parent)
        self.setWindowTitle("Who is using Pressure Point Scanner?")
        self.setWindowIcon(QIcon(str(resource_path("assets/app.ico"))))
        self.setModal(True)
        self.setMinimumWidth(470)
        v = QVBoxLayout(self)
        v.setContentsMargins(26, 22, 26, 20)
        v.setSpacing(10)

        top = QHBoxLayout()
        logo = QLabel()
        pm = QPixmap(str(resource_path("assets/app.png")))
        if not pm.isNull():
            logo.setPixmap(pm.scaled(56, 56, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        top.addWidget(logo)
        title = QLabel("Welcome to Pressure Point Scanner")
        title.setObjectName("h1")
        top.addWidget(title, 1)
        v.addLayout(top)

        info = QLabel("The SEC asks every app that downloads insider (Form 4) filings to identify the person using it. "
                      "Enter your own name and email. They are sent only to sec.gov and saved only on this computer.")
        info.setWordWrap(True)
        info.setObjectName("muted")
        v.addWidget(info)

        name, email = load_identity()
        v.addWidget(QLabel("Full name"))
        self.name = QLineEdit(name)
        self.name.setPlaceholderText("First and last name")
        v.addWidget(self.name)
        v.addWidget(QLabel("Email"))
        self.email = QLineEdit(email)
        self.email.setPlaceholderText("you@gmail.com")
        v.addWidget(self.email)

        self.err = QLabel("")
        self.err.setStyleSheet(f"color:{theme.RED}")
        v.addWidget(self.err)

        btns = QHBoxLayout()
        if allow_skip:
            skip = QPushButton("Skip for now")
            skip.setToolTip("Everything works except the insider-buying part of Deep Check. You'll be asked again then.")
            skip.clicked.connect(self.reject)
            btns.addWidget(skip)
        btns.addStretch(1)
        ok = QPushButton("Continue")
        ok.setObjectName("primary")
        ok.setDefault(True)
        ok.clicked.connect(self._save)
        btns.addWidget(ok)
        v.addLayout(btns)
        (self.email if name else self.name).setFocus()

    def _save(self):
        problem = identity_problem(self.name.text(), self.email.text())
        if problem:
            self.err.setText(problem)
            return
        save_identity(self.name.text(), self.email.text())
        self.accept()
