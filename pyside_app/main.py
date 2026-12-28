"""Точка входа PySide6-версии Majestic Helper.

Запуск из корня проекта:  python pyside_app/main.py
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pyside_app.core.storage import Storage  # noqa: E402
from pyside_app.ui.main_window import MainWindow  # noqa: E402


def _load_fonts(app):
    from PySide6.QtGui import QFont, QFontDatabase

    for path in sorted((ROOT / "fonts").glob("*.ttf")):
        font_id = QFontDatabase.addApplicationFont(str(path))
        if font_id < 0:
            continue
        families = QFontDatabase.applicationFontFamilies(font_id)
        if families:
            app.setFont(QFont(families[0], 10))


def _load_icon(app):
    from PySide6.QtGui import QIcon

    icon = QIcon()
    for name in ("icon.ico", "icon.png"):
        path = ROOT / name
        if path.exists():
            icon.addFile(str(path))
    if not icon.isNull():
        app.setWindowIcon(icon)


def main():
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication, QSystemTrayIcon
    except ImportError:
        print("PySide6 не установлен. Выполните: pip install -r requirements.txt")
        return 1

    app = QApplication(sys.argv)
    app.setApplicationName("Majestic Helper")
    app.setOrganizationName("Majestic Helper")
    _load_fonts(app)
    _load_icon(app)

    from pyside_app.ui.splash import SplashScreen

    splash = SplashScreen()
    splash.start()

    splash.step("Открываем базу данных…", 14)
    try:
        storage = Storage()
        storage.open_last()
    except (sqlite3.Error, OSError) as exc:
        splash.finish()
        print(f"Не получается открыть базу рядом с программой: {exc}")
        return 1

    from pyside_app.core.theme import apply_theme, parse_custom_colors, set_custom_colors

    splash.step("Применяем оформление…", 34)
    theme = str(storage.get_setting("ui_theme", "majestic") or "majestic")
    set_custom_colors(parse_custom_colors(storage.get_setting("ui_custom_colors", "")))
    apply_theme(app, theme)

    splash.step("Готовим интерфейс…", 40)

    def _page_progress(done, total):
        text = f"Загружаем разделы… {done}/{total}" if done < total else "Почти готово…"
        splash.step(text, 40 + 54.0 * done / total)
        splash.pump(0.03)

    try:
        window = MainWindow(storage, on_progress=_page_progress)
    except Exception:
        import traceback
        traceback.print_exc()
        splash.finish()
        try:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.critical(
                None, "Majestic Helper",
                "Не удалось запустить приложение:\n\n" + traceback.format_exc())
        except Exception:
            pass
        return 1
    launch_mode = str(storage.launch_setting("launch_window", "maximized") or "maximized")
    # Скрытый старт — только по явному флагу --tray; ручной запуск всегда показывает окно.
    if "--tray" in sys.argv and launch_mode == "tray" and window.tray is not None:
        splash.finish()
        window.hide()
        window.tray.showMessage(
            "Majestic Helper",
            "Программа запущена в трее. Нажмите на иконку, чтобы открыть окно.",
            QSystemTrayIcon.MessageIcon.Information, 3000)
    else:
        splash.hold(0.6)
        splash.finish()
        window.setWindowState(window.windowState() & ~Qt.WindowState.WindowMinimized)
        window.show()
        if launch_mode == "maximized":
            window.showMaximized()
        window.raise_()
        window.activateWindow()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
