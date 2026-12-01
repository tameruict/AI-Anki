"""
Anki AI Supporter — Add-on Entrypoint (v2.0 Ultra-Compact UI & Isolated OAuth)
Registers:
  1. Slim 1-Row Main Deck Browser Pill Bar (`setup_deck_browser_box()`)
  2. Opt-in Compact Right-Side Dock Panel (`Ctrl+Shift+B` / `Tools -> Docked AI Box` — hidden by default on startup)
  3. Tools menu items (`Anki AI Deck Studio`, `Docked AI Box`, `Anki AI Settings`)
  4. Slim 1-Row Editor toolbar strip & Browser batch action
  5. Add-on Config action inside Anki's Add-ons window
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def _init_anki_addon() -> None:
    try:
        import aqt
        from aqt import gui_hooks, mw
        from aqt.qt import QAction, qconnect
    except Exception:
        return

    if mw is None:
        return

    from .i18n import get_ui_language, qt_escape_amp, register_ui_language_listener, tr
    from .ui.chat_dialog import open_chat_box
    from .ui.editor_integration import setup_editor_and_browser_hooks
    from .ui.quick_box import setup_deck_browser_box, toggle_quick_dock
    from .ui.settings_dialog import open_settings_dialog
    from .ui.studio_dialog import open_studio_dialog
    from .ui.theme import get_svg_icon

    # 1. Register Add-on Config button inside Anki's Add-ons window
    try:
        mw.addonManager.setConfigAction(__name__, lambda: open_settings_dialog(mw))
    except Exception as exc:
        logger.warning("Could not register setConfigAction: %s", exc)

    # 2. Register Slim 1-Row Main Deck Browser Pill Bar
    setup_deck_browser_box()

    # 3. Register Tools menu items (Do NOT auto-open any dock/dialog on startup!)
    def _register_menu() -> None:
        if getattr(mw, "_anki_ai_supporter_menu_registered", False):
            return
        mw._anki_ai_supporter_menu_registered = True

        tools_menu = getattr(getattr(mw, "form", None), "menuTools", None)
        if tools_menu is not None:
            tools_menu.addSeparator()
            ui_lang = get_ui_language()

            studio_action = QAction(qt_escape_amp(tr("menu_studio", ui_lang)), mw)
            studio_action.setIcon(get_svg_icon("sparkles", size=16))
            studio_action.setShortcut("Ctrl+Shift+A")
            qconnect(studio_action.triggered, lambda: open_studio_dialog(mw))
            tools_menu.addAction(studio_action)

            chat_action = QAction(qt_escape_amp(tr("menu_chat", ui_lang)), mw)
            chat_action.setIcon(get_svg_icon("message", size=16))
            chat_action.setShortcut("Ctrl+Shift+C")
            qconnect(chat_action.triggered, lambda: open_chat_box(mw))
            tools_menu.addAction(chat_action)

            dock_action = QAction(qt_escape_amp(tr("menu_dock", ui_lang)), mw)
            dock_action.setIcon(get_svg_icon("panel_right", size=16))
            dock_action.setShortcut("Ctrl+Shift+B")
            qconnect(dock_action.triggered, lambda: toggle_quick_dock(mw))
            tools_menu.addAction(dock_action)

            settings_action = QAction(qt_escape_amp(tr("menu_settings", ui_lang)), mw)
            settings_action.setIcon(get_svg_icon("settings", size=16))
            qconnect(settings_action.triggered, lambda: open_settings_dialog(mw))
            tools_menu.addAction(settings_action)

            mw._anki_ai_supporter_actions = (
                studio_action,
                chat_action,
                dock_action,
                settings_action,
            )

            def _retranslate_menu(new_lang: str) -> None:
                actions = getattr(mw, "_anki_ai_supporter_actions", None)
                if not actions or len(actions) < 4:
                    return
                actions[0].setText(qt_escape_amp(tr("menu_studio", new_lang)))
                actions[1].setText(qt_escape_amp(tr("menu_chat", new_lang)))
                actions[2].setText(qt_escape_amp(tr("menu_dock", new_lang)))
                actions[3].setText(qt_escape_amp(tr("menu_settings", new_lang)))

            register_ui_language_listener(_retranslate_menu)

    _register_menu()
    try:
        gui_hooks.main_window_did_init.append(_register_menu)
    except Exception:
        pass

    # 4. Register Slim 1-Row Editor strip & Browser batch menu
    setup_editor_and_browser_hooks()


_init_anki_addon()
