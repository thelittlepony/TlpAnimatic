import sys
from PySide6.QtWidgets import QApplication
from animatic import APP_NAME, PROJECT_EXT, MainWindow, apply_dark

def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    apply_dark(app)
    w = MainWindow()
    w.show()
    if len(sys.argv) > 1 and sys.argv[1].endswith(PROJECT_EXT):
        w.open_project(sys.argv[1])
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
