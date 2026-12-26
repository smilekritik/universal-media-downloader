"""Оформление по дизайн-системе семейства.

Обе темы порождаются из одного шаблона, чтобы не расходились при правках.
Бирюза #4ecdc4 — акцент, коралловый #ff6b6b — опасные действия, отступы
4/8/12/16/24/32.

QSS — не CSS: нет переменных, вложенности, calc(), transition и box-shadow,
размеры только в пикселях.
"""
from PyQt6.QtCore import QSettings
from PyQt6.QtWidgets import QApplication

DARK = {
    'bg': '#141519',
    'surface': '#1b1d21',
    'surface_alt': '#1c1e23',
    'raised': '#24272e',
    'raised_alt': '#2b2f37',
    'hover': '#2d313a',
    'border': '#3a3f49',
    'border_strong': '#4c525d',
    'text': '#e9ebee',
    'text_secondary': '#aab0ba',
    'text_muted': '#868c96',
    'accent': '#4ecdc4',
    'accent_deep': '#0d7c72',
    'accent_mid': '#0f8378',
    'accent_bg': '#12302c',
    'danger': '#ff6b6b',
    'success': '#40c463',
    'disabled_text': '#565b63',
}

LIGHT = {
    'bg': '#f4f5f7',
    'surface': '#ffffff',
    'surface_alt': '#fafbfc',
    'raised': '#ffffff',
    'raised_alt': '#eef0f3',
    'hover': '#e6e9ed',
    'border': '#d5d9e0',
    'border_strong': '#b6bcc6',
    'text': '#1b1d21',
    'text_secondary': '#4c525d',
    'text_muted': '#7c828b',
    'accent': '#0f8378',
    'accent_deep': '#0d7c72',
    'accent_mid': '#4ecdc4',
    'accent_bg': '#e2f5f2',
    'danger': '#d64545',
    'success': '#2f9e51',
    'disabled_text': '#aab0ba',
}

def _arrow_url(theme, name='down'):
    """Путь к стрелке для QSS: только прямые слэши, иначе правило не
    применится."""
    from . import paths
    return paths.icon_path(name, theme).replace('\\', '/')


_TEMPLATE = """
QWidget {{
    background-color: {bg};
    color: {text};
    font-family: "Segoe UI", "Microsoft YaHei UI", "PingFang SC", "Noto Sans CJK SC", system-ui, sans-serif;
    font-size: 13px;
}}
QWidget:disabled {{
    color: {disabled_text};
}}
QLabel {{
    background: transparent;
    color: {text};
}}
#MainWindow {{
    background-color: {bg};
}}

/* --- каркас окна --- */
#TopBar, #BottomBar {{
    background-color: {surface};
    border: none;
}}
#TopBar {{
    border-bottom: 1px solid {border};
}}
#BottomBar {{
    border-top: 1px solid {border};
}}
#NavBar {{
    background-color: {surface};
    border-right: 1px solid {border};
}}
#NavButton {{
    background: transparent;
    color: {text_secondary};
    border: none;
    border-radius: 6px;
    padding: 9px 14px;
    text-align: left;
    font-weight: 500;
}}
#NavButton:hover {{
    background-color: {hover};
    color: {text};
}}
#NavButton:checked {{
    background-color: {accent_bg};
    color: {accent};
    font-weight: 600;
}}
#SubtitleButton {{ padding: 7px 23px 7px 10px; }}
#SubtitleButton::menu-indicator {{ image: url({arrow}); width: 12px; right: 7px; }}
#MediaMode {{
    background: {surface_alt};
    color: {text_secondary};
    border: 1px solid {border};
    border-radius: 0;
    padding: 5px 12px;
}}
#MediaMode[mode="video"] {{ border-top-left-radius: 6px; border-bottom-left-radius: 6px; }}
#MediaMode[mode="thumbnail"] {{ border-top-right-radius: 6px; border-bottom-right-radius: 6px; }}
#MediaMode:hover {{ background: {hover}; color: {text}; }}
#MediaMode:checked {{ background: {accent_bg}; color: {accent}; border-color: {accent_mid}; font-weight: 600; }}
#PasteButton, #MoreButton {{
    background: {raised};
    color: {text};
    border: 1px solid {border};
    padding: 6px 10px;
    border-radius: 6px;
}}
#MoreButton {{ padding: 0px; }}
#MoreButton::menu-indicator {{ image: none; width: 0; height: 0; }}
#PasteButton:hover, #MoreButton:hover {{ background: {hover}; border-color: {border_strong}; }}
#RecentLink {{ text-align: left; padding: 9px 14px; }}
#NavFolder {{ text-align: left; padding: 8px; }}
#FormatButton {{ color: {accent}; padding: 6px 10px; background: transparent; }}
#FormatButton:hover {{ background: {accent_bg}; border-color: {accent_mid}; }}
#ModeButton {{
    color: {text_secondary};
    background: {surface_alt};
    border: 1px solid {border};
    padding: 8px 10px;
    border-radius: 6px;
    font-weight: 600;
}}
#ModeButton:hover {{ border-color: {accent}; }}
#ModeButton:checked {{
    color: {accent};
    background: {accent_bg};
    border-color: {accent};
}}


/* --- заголовки и подписи --- */
#TitleLabel {{
    font-size: 16px;
    font-weight: 600;
    color: {text};
}}
#SectionTitle {{
    font-size: 22px;
    font-weight: 600;
    color: {text};
}}
/* Кнопки на карточке: заметные, но легче основных. */
#CardButton {{
    background: transparent;
    color: {text_secondary};
    border: 1px solid {border};
    border-radius: 6px;
    padding: 3px 10px;
    font-size: 12px;
}}
#CardButton:hover {{
    background-color: {hover};
    color: {text};
    border-color: {border_strong};
}}
#ErrorLabel {{
    color: #ff6b6b;
}}
#UrlLabel, #StatusLabelItem, #PlaceholderLabel, #HintLabel {{
    color: {text_secondary};
    background: transparent;
}}
#StatusLabel {{
    color: {text_secondary};
    background: transparent;
}}

/* --- ввод ссылки --- */
#UrlInput {{
    background-color: {surface_alt};
    color: {text};
    border: 1px solid {border};
    border-radius: 6px;
    padding: 9px 12px;
    selection-background-color: {accent_deep};
    selection-color: #ffffff;
}}
#UrlInput:hover {{
    border-color: {border_strong};
}}
#UrlInput:focus {{
    border-color: {accent};
}}

/* --- кнопки --- */
QPushButton {{
    background-color: {raised};
    color: {text};
    border: 1px solid {border};
    border-radius: 6px;
    padding: 7px 14px;
}}
QPushButton:hover {{
    background-color: {hover};
    border-color: {border_strong};
}}
QPushButton:pressed {{
    background-color: {raised_alt};
}}
#ActionButton {{
    background-color: {accent_deep};
    border: 1px solid {accent_mid};
    color: #ffffff;
    border-radius: 6px;
    padding: 8px 12px;
    font-weight: 600;
}}
#ActionButton:hover {{
    background-color: #096c64;
}}
#ActionButton:disabled {{
    background-color: {surface_alt};
    border-color: {border};
    color: {disabled_text};
}}
#SecondaryButton {{
    background-color: {raised};
    color: {text};
    border: 1px solid {border};
    border-radius: 6px;
    padding: 8px 12px;
}}
/* Кнопки только с иконкой, размер 35x35: общий отступ 8px 16px оставил бы
   внутри один пиксель ширины. */
#AddUrlButton, #LoadFileButton {{
    background-color: {raised};
    color: {text};
    border: 1px solid {border};
    border-radius: 6px;
    padding: 0px;
}}
#AddUrlButton:hover, #LoadFileButton:hover, #SecondaryButton:hover {{
    background-color: {hover};
    border-color: {border_strong};
}}
#RemoveButton {{
    background: transparent;
    border: none;
    border-radius: 6px;
    padding: 3px;
    color: {text_secondary};
}}
#RemoveButton:hover {{
    background-color: {danger};
    color: #ffffff;
}}

/* --- список загрузок --- */
#DownloadsList {{
    background-color: {bg};
    border: none;
    outline: none;
}}
#DownloadsList::item {{ border-bottom: 1px solid {border}; }}
#DownloadItem {{
    background-color: {surface};
    border: none;
    border-bottom: 1px solid {border};
}}
#DownloadsList::item:selected, #DownloadItem[selected="true"] {{
    background-color: {accent_bg};
}}
#EmptyTitle {{
    font-size: 22px;
    font-weight: 600;
    color: {text};
}}
#Thumbnail {{
    background-color: {raised};
    border: 1px solid {border};
    border-radius: 6px;
}}
#StatsFrame {{
    background: transparent;
    border: none;
}}
#CardStart {{
    padding: 5px 14px;
    border-radius: 6px;
    border: 1px solid {accent_deep};
    color: {accent};
    background: {accent_bg};
    font-weight: 600;
}}
#CardStart:hover {{ background: {accent_deep}; color: white; }}
QPushButton:focus, QToolButton:focus, #ModeButton:focus, #CardButton:focus,
#SecondaryButton:focus, #ActionButton:focus, #NavButton:focus {{
    border: 1px solid {accent};
}}

/* --- прогресс --- */
#ItemProgressBar, QProgressBar {{
    background-color: {surface_alt};
    border: 1px solid {border};
    border-radius: 6px;
    height: 12px;
    text-align: center;
    color: {text_secondary};
    font-size: 11px;
}}
#ItemProgressBar::chunk, QProgressBar::chunk {{
    background-color: {accent_deep};
    border-radius: 5px;
}}

/* --- поля и списки --- */
QLineEdit, QComboBox, QSpinBox {{
    background-color: {surface_alt};
    color: {text};
    border: 1px solid {border};
    border-radius: 6px;
    padding: 6px 10px;
    selection-background-color: {accent_deep};
    selection-color: #ffffff;
}}
QComboBox {{
    /* Место под стрелку. */
    padding-right: 26px;
}}
QComboBox:hover, QSpinBox:hover, QLineEdit:hover {{
    border-color: {border_strong};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{
    border-color: {accent};
}}
/* Без стрелки список неотличим от поля ввода. */
QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: center right;
    border: none;
    width: 24px;
}}
QComboBox::down-arrow {{
    image: url({arrow});
    width: 14px;
    height: 14px;
}}
QComboBox::down-arrow:disabled {{
    image: none;
}}
QComboBox QAbstractItemView {{
    background-color: {raised};
    color: {text};
    border: 1px solid {border};
    border-radius: 6px;
    selection-background-color: {accent_bg};
    selection-color: {text};
    outline: none;
}}
/* Без стрелок кнопки счётчика выглядят серой полоской. */
QSpinBox::up-button, QSpinBox::down-button {{
    background-color: {raised};
    border: none;
    width: 18px;
    border-radius: 3px;
    margin: 1px;
}}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
    background-color: {hover};
}}
QSpinBox::up-arrow {{
    image: url({arrow_up});
    width: 10px;
    height: 10px;
}}
QSpinBox::down-arrow {{
    image: url({arrow});
    width: 10px;
    height: 10px;
}}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled,
QPushButton:disabled, QCheckBox:disabled, QRadioButton:disabled {{
    color: {disabled_text};
    background-color: {surface};
    border-color: {border};
}}

QCheckBox, QRadioButton {{
    background: transparent;
    spacing: 8px;
}}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 16px;
    height: 16px;
    border: 1px solid {border_strong};
    background-color: {surface_alt};
}}
QCheckBox::indicator {{
    border-radius: 4px;
}}
QRadioButton::indicator {{
    border-radius: 6px;
}}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{
    border-color: {accent};
}}
QCheckBox::indicator:checked, QRadioButton::indicator:checked {{
    background-color: {accent_deep};
    border-color: {accent};
}}

/* --- настройки --- */
QGroupBox#SettingsGroup {{
    border: none;
    border-top: 1px solid {border};
    margin-top: 12px;
    padding: 20px 0 6px;
    font-weight: 600;
    font-size: 16px;
}}
QGroupBox#SettingsGroup::title {{
    subcontrol-origin: margin;
    left: 0;
    padding: 0 10px 0 0;
    background-color: {bg};
    color: {text};
}}
QGroupBox#SettingsGroup QLabel {{ background: transparent; }}

#FormatModes::tab {{
    color: {text_secondary};
    padding: 8px 18px;
    margin-right: 7px;
    background: {surface_alt};
    border: 1px solid {border};
    border-radius: 6px;
    font-weight: 600;
}}
#FormatModes::tab:hover {{ border-color: {accent}; }}
#FormatModes::tab:selected {{ color: {accent}; border-color: {accent}; background: {accent_bg}; }}
#FormatList {{ border: 1px solid {border}; background: {surface}; }}
#FormatList::item {{ padding: 4px 10px; border-bottom: 1px solid {border}; }}
#FormatList::item:hover {{ background: {hover}; }}
#FormatList::item:selected {{ background: {accent_bg}; color: {text}; }}
/* --- история --- */
#HistoryGrid {{ border: none; outline: none; background: {bg}; }}
#HistoryGrid::item {{ background: {surface}; padding: 5px; margin: 3px; border-radius: 6px; }}
#HistoryGrid::item:selected {{ background: {accent_bg}; color: {text}; border: 1px solid {accent}; }}
#HistoryGrid::item:hover {{ background: {hover}; }}
QTableWidget {{
    background-color: {surface};
    alternate-background-color: {surface_alt};
    color: {text};
    border: 1px solid {border};
    border-radius: 6px;
    gridline-color: {border};
    outline: none;
}}
QTableWidget::item {{
    padding: 7px 8px;
    border: none;
}}
QTableWidget::item:selected {{
    background-color: {accent_bg};
    color: {text};
}}
QHeaderView::section {{
    background-color: {raised};
    color: {text_secondary};
    border: none;
    border-bottom: 1px solid {border};
    padding: 8px;
    font-weight: 600;
}}
QHeaderView::section:hover {{
    background-color: {hover};
    color: {text};
}}

/* --- о программе --- */
#AboutTitleLabel {{
    font-size: 20px;
    font-weight: 600;
    color: {text};
}}
#AboutVersionLabel {{
    color: {accent};
    font-weight: 600;
}}
#AboutDescriptionLabel {{
    color: {text_secondary};
}}
#AboutAuthorLabel {{
    color: {text_secondary};
}}

/* --- прокрутка, меню, подсказки --- */
QScrollBar:vertical {{
    background: transparent;
    width: 11px;
    margin: 0;
}}
QScrollBar::handle:vertical {{
    background-color: {border};
    border-radius: 5px;
    min-height: 28px;
}}
QScrollBar::handle:vertical:hover {{
    background-color: {border_strong};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
QScrollBar::add-page, QScrollBar::sub-page {{
    background: transparent;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 11px;
}}
QScrollBar::handle:horizontal {{
    background-color: {border};
    border-radius: 5px;
    min-width: 28px;
}}
QMenu {{
    background-color: {raised};
    color: {text};
    border: 1px solid {border};
    border-radius: 6px;
    padding: 4px;
}}
QMenu::item {{
    padding: 7px 18px;
    border-radius: 6px;
}}
QMenu::item:selected {{
    background-color: {accent_bg};
}}
QToolTip {{
    background-color: {raised};
    color: {text};
    border: 1px solid {border_strong};
    border-radius: 6px;
    padding: 6px 8px;
}}
"""


class ThemeManager:
    def __init__(self, settings: QSettings):
        self.settings = settings

    def apply_theme(self):
        app = QApplication.instance()
        if app is None:
            return
        theme = self.settings.value('theme', 'dark')
        stylesheet = self.get_dark_theme() if theme == 'dark' else self.get_light_theme()
        app.setStyleSheet(stylesheet)

    def get_dark_theme(self):
        return _TEMPLATE.format(**DARK, arrow=_arrow_url('dark'),
                                arrow_up=_arrow_url('dark', 'up'))

    def get_light_theme(self):
        return _TEMPLATE.format(**LIGHT, arrow=_arrow_url('light'),
                                 arrow_up=_arrow_url('light', 'up'))
