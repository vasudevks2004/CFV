from PySide6.QtCore import QRectF, QTimer, Signal
from PySide6.QtGui import QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QWidget
from local_foundry.events import State
from local_foundry.theme import ASSETS


class Pet(QWidget):
    clicked = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(140, 110)
        self.setToolTip("Moss · placeholder sprite · click to chat using the selected model")
        self.renderer = QSvgRenderer(str(ASSETS / "pet-placeholder.svg"))
        self.state = State.IDLE
        self.frame = 0
        self.timer = QTimer(self)
        self.timer.setInterval(450)
        self.timer.timeout.connect(self.tick)
        self.timer.start()

    def task_event(self, event: dict) -> None:
        if event["kind"] == "state":
            self.state = State(event["state"])
            self.frame = 0
            self.update()

    def tick(self) -> None:
        self.frame = 1 - self.frame
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        states = list(State)
        index = states.index(self.state) * 2 + self.frame
        painter.save()
        painter.setClipRect(self.rect())
        # A single local SVG sprite sheet: twelve 100x100 frames.
        self.renderer.render(painter, QRectF(-index * 100 + 20, 0, 1200, 100))
        painter.restore()

    def mousePressEvent(self, event):
        self.clicked.emit()
