from PySide6.QtGui import QColor, QPalette

def apply_dark(app: QApplication):
    app.setStyle("Fusion")  # шрифт остаётся системным
    c = QColor
    pal = QPalette()
    R = QPalette.ColorRole
    G = QPalette.ColorGroup
    for role, col in {
        R.Window: c(37, 37, 40), R.WindowText: c(220, 220, 222),
        R.Base: c(27, 27, 30), R.AlternateBase: c(42, 42, 46),
        R.ToolTipBase: c(50, 50, 54), R.ToolTipText: c(230, 230, 230),
        R.Text: c(225, 225, 227), R.Button: c(52, 52, 57), R.ButtonText: c(225, 225, 227),
        R.BrightText: c(255, 90, 90), R.Link: c(90, 160, 240),
        R.Highlight: c(74, 144, 226), R.HighlightedText: c(255, 255, 255),
        R.PlaceholderText: c(120, 120, 124), R.Light: c(70, 70, 76), R.Dark: c(20, 20, 22),
        R.Mid: c(45, 45, 50), R.Shadow: c(10, 10, 10),
    }.items():
        pal.setColor(role, col)
    for role in (R.WindowText, R.Text, R.ButtonText):
        pal.setColor(G.Disabled, role, c(120, 120, 124))
    app.setPalette(pal)
    app.setStyleSheet("QToolTip { color: #e6e6e6; background: #323236; border: 1px solid #555; }")



