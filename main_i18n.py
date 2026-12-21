#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
================================================================================
 桌面时钟 · 国际化版   TimeClock i18n
 ================================================================================
 特性
   · Canvas 双表盘，点击城市选时区，⇄ 交换两地，菜单中可开始专注。
   · 可拖拽、置顶或沉底，默认全局快捷键 Ctrl+Shift+T。
   · 五种主副语言、可选秒针、当地夜间和跨日提示。
   · 按各城市的当地日期标记节假日与中国调休补班。

 ------------------------------------------------------------------------------
 依赖
 ------------------------------------------------------------------------------
     pip install holidays chinesecalendar tzdata Pillow

   · holidays         各国家与地区的节假日数据
   · chinesecalendar  中国调休与补班数据
   · tzdata           Windows 没有 IANA 时区库，zoneinfo 需要它
   · Pillow           可选。4 倍超采样表盘，缺少时用原生 Canvas 绘制

 ------------------------------------------------------------------------------
 打包（PyInstaller --onedir）
 ------------------------------------------------------------------------------
     python -m PyInstaller --noconfirm --clean --noconsole --onedir ^
       --name TimeClock ^
       --collect-data tzdata ^
       --collect-all holidays ^
       --collect-all chinese_calendar ^
       main_i18n.py
================================================================================
"""

from __future__ import annotations   # 让 str | None 这类注解在 3.9 也能用

import json
import math
import os
import sys
import time
import tkinter as tk
import tkinter.font as tkfont
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from importlib import resources
from pathlib import Path
from tkinter import ttk
from zoneinfo import TZPATH, ZoneInfo, available_timezones, ZoneInfoNotFoundError

try:
    from PIL import Image, ImageDraw, ImageTk
except ImportError:
    Image = ImageDraw = ImageTk = None
# ===========================================================================
#  1. 可选依赖（缺了也不崩，只是对应功能静默降级）
# ===========================================================================
try:
    import holidays as holidays_lib
    HAS_HOLIDAYS = True
except Exception:                                # noqa: BLE001
    holidays_lib = None
    HAS_HOLIDAYS = False

try:
    import chinese_calendar as cn_cal
    HAS_CN_CAL = True
except Exception:                                # noqa: BLE001
    cn_cal = None
    HAS_CN_CAL = False

try:
    if sys.platform == "win32":
        import winsound
        HAS_WINSOUND = True
    else:
        winsound = None
        HAS_WINSOUND = False
except Exception:                                # noqa: BLE001
    winsound = None
    HAS_WINSOUND = False


# ===========================================================================
#  2. 外观与行为配置
# ===========================================================================
APP_TITLE = "TimeClock i18n"

BG_COLOR = "#181d26"
BG_TOP = "#252c37"
FG_SILVER = "#f1f0ed"
FG_DIM = "#bebfc5"
FG_MENU_IDLE = "#414855"
COLOR_WEEKEND = "#a5d6ad"
COLOR_HOLIDAY = "#efb479"
COLOR_ACCENT = "#d9b991"
COLOR_MOON = "#f5c469"
COLOR_MAKEUP = "#bed2e6"

FONT_FAMILY_CANDIDATES = ["Microsoft YaHei UI", "微软雅黑", "Segoe UI",
                          "DejaVu Sans", "Arial"]
LATIN_FONTS = ("Segoe UI", "Aptos", "Inter", "Helvetica Neue", "DejaVu Sans", "Arial")
DIAL_SIZE = 133
DIAL_HANDS = ((4.4, "#e6c687"), (2.6, FG_SILVER), (1.15, COLOR_ACCENT))
DIAL_PIVOT = ((2.8, "#efebe4"), (1.05, "#dba754"))
FACE_WIDTH = 150
CAPTION_WIDTH = 164
DEFAULT_WINDOW_MARGIN = 20
POMO_WORK_MIN = 45
DEFAULT_HOTKEY = "ctrl+shift+t"
HOTKEY_POLL_MS = 80
CLOCK_TICK_MS = 250
REST_START_HOUR = 19
REST_END_HOUR = 6
MIN_OPACITY = 45
DEFAULT_OPACITY = 75
MAX_OPACITY = 100
GLASS_SURFACE = "#000000"

DEFAULT_TZ = "Asia/Shanghai"
DEFAULT_TZ2 = "America/Los_Angeles"      # 第二时区（可设为不显示）


# ===========================================================================
#  2.5 配置持久化
# ===========================================================================
# 存的位置（Windows 用 %APPDATA%，Linux 用 ~/.config），
# 这样无论直接跑 py 还是跑打包后的 exe，都能找到同一份配置。
CONFIG_DIR_NAME = "TimeClockI18n"
CONFIG_FILE_NAME = "config.json"
CONFIG_VERSION = 1


def config_path():
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, CONFIG_DIR_NAME, CONFIG_FILE_NAME)


def load_config():
    """
    读配置。返回 dict（可能为空）。

    ★ 任何异常都吞掉：配置损坏/不存在时用默认值启动，
      绝不能因为一个 json 文件坏了就开不了时钟。
    """
    path = config_path()
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        print(f"[config] 读取失败，使用默认配置：{exc}")
        return {}
    if not isinstance(data, dict):
        return {}
    return data


def save_config(cfg):
    """
    写配置（原子写入：先写 .tmp 再替换，避免断电/崩溃留下半个文件）。
    """
    path = config_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)          # 原子替换
        return True
    except OSError as exc:
        print(f"[config] 保存失败：{exc}")
        return False


def _valid_tz(name):
    if not name or not isinstance(name, str):
        return False
    try:
        ZoneInfo(name)
        return True
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        return False


def _valid_lang(code):
    return isinstance(code, str) and code in LANGUAGES


def normalize_hotkey(spec):
    """
    把快捷键规整成 "ctrl+shift+t" 小写形式。

      返回 "" 表示不启用；返回 None 表示格式非法。
    只支持 字母/数字 作主键（和 parse_hotkey 保持一致）。
    """
    if spec is None:
        return ""
    s = str(spec).strip().lower().replace(" ", "")
    if not s:
        return ""
    alias = {"control": "ctrl", "super": "win", "meta": "win", "option": "alt"}
    mods, key = [], None
    for p in s.split("+"):
        if not p:
            continue
        p = alias.get(p, p)
        if p in ("ctrl", "shift", "alt", "win"):
            if p not in mods:
                mods.append(p)
        elif len(p) == 1 and p.isalnum():
            key = p
        else:
            return None
    if key is None:
        return None
    order = ("ctrl", "shift", "alt", "win")
    return "+".join([m for m in order if m in mods] + [key])


def state_from_config(cfg):
    """
    用配置构造 ClockState，逐项校验：
      时区不存在 → 回默认；语言不认识 → 回默认；数值越界 → 夹到范围内。
    """
    st = ClockState()
    if _valid_tz(cfg.get("tz")):
        st.tz = cfg["tz"]
    tz2 = cfg.get("tz2", DEFAULT_TZ2)
    if tz2 is None or tz2 == "":
        st.tz2 = None
    elif _valid_tz(tz2):
        st.tz2 = tz2
    if _valid_lang(cfg.get("primary")):
        st.primary = cfg["primary"]
    if cfg.get("secondary", "en") is None:
        st.secondary = None
    elif _valid_lang(cfg.get("secondary")):
        st.secondary = cfg["secondary"]
    if isinstance(cfg.get("hour24"), bool):
        st.hour24 = cfg["hour24"]
    if isinstance(cfg.get("show_seconds"), bool):
        st.show_seconds = cfg["show_seconds"]
    opacity = cfg.get("window_opacity")
    if type(opacity) is int:
        st.window_opacity = max(MIN_OPACITY, min(MAX_OPACITY, opacity))
    wm = cfg.get("work_minutes")
    if isinstance(wm, int) and 1 <= wm <= 180:
        st.work_minutes = wm
    # 快捷键：格式非法就退回默认，缺省也用默认
    hk = normalize_hotkey(cfg.get("hotkey", DEFAULT_HOTKEY))
    st.hotkey = DEFAULT_HOTKEY if hk is None else hk
    return st


def config_from_state(st, window=None):
    cfg = {
        "version": CONFIG_VERSION,
        "tz": st.tz,
        "tz2": st.tz2,
        "primary": st.primary,
        "secondary": st.secondary,
        "hour24": st.hour24,
        "show_seconds": st.show_seconds,
        "window_opacity": st.window_opacity,
        "work_minutes": st.work_minutes,
        "hotkey": st.hotkey,
    }
    if window:
        cfg["window"] = {"x": int(window[0]), "y": int(window[1])}
    return cfg


# ===========================================================================
#  3. 语言字典
# ===========================================================================
LANGUAGES = ["zh", "en", "fr", "ru", "es"]

LANGUAGE_DICT = {
    "zh": {
        "name": "中文",
        "weekdays_long": ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"],
        "weekdays_short": ["周一", "周二", "周三", "周四", "周五", "周六", "周日"],
        "date_fmt": "{m}月{d}日",
        "settings": "设置", "language": "语言", "primary": "主语言",
        "secondary": "副语言", "none": "（不显示）", "timezone": "时区",
        "timezone2": "第二时区", "search_tz": "搜索时区…", "hour24": "24 小时制",
        "pomodoro": "番茄钟", "work_minutes": "专注时长（分钟）",
        "start": "开始", "pause": "暂停", "reset": "重置",
        "holiday": "节假日", "makeup": "调休上班",
        "close": "关闭", "apply": "应用",
        "pomo_idle": "就绪", "pomo_running": "专注中", "pomo_done": "时间到",
        "tomorrow_is": "明天是",
        "am": "上午", "pm": "下午",
    },
    "en": {
        "name": "English",
        "weekdays_long": ["Monday", "Tuesday", "Wednesday", "Thursday",
                          "Friday", "Saturday", "Sunday"],
        "weekdays_short": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
        "months_short": "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(),
        "date_fmt": "{month} {d}",
        "settings": "Settings", "language": "Language", "primary": "Primary",
        "secondary": "Secondary", "none": "(none)", "timezone": "Time zone",
        "timezone2": "Second zone", "search_tz": "Search time zone…",
        "hour24": "24-hour clock",
        "pomodoro": "Pomodoro", "work_minutes": "Focus minutes",
        "start": "Start", "pause": "Pause", "reset": "Reset",
        "holiday": "Holiday", "makeup": "Work day (makeup)",
        "close": "Close", "apply": "Apply",
        "pomo_idle": "Ready", "pomo_running": "Focusing", "pomo_done": "Time's up",
        "tomorrow_is": "Tomorrow is",
        "am": "AM", "pm": "PM",
    },
    "fr": {
        "name": "Français",
        "weekdays_long": ["lundi", "mardi", "mercredi", "jeudi",
                          "vendredi", "samedi", "dimanche"],
        "weekdays_short": ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."],
        "months_short": "janv. févr. mars avr. mai juin juil. août sept. oct. nov. déc.".split(),
        "date_fmt": "{d} {month}",
        "settings": "Paramètres", "language": "Langue", "primary": "Principale",
        "secondary": "Secondaire", "none": "(aucune)", "timezone": "Fuseau horaire",
        "timezone2": "Second fuseau", "search_tz": "Rechercher un fuseau…",
        "hour24": "Format 24 h",
        "pomodoro": "Pomodoro", "work_minutes": "Minutes de focus",
        "start": "Démarrer", "pause": "Pause", "reset": "Réinitialiser",
        "holiday": "Jour férié", "makeup": "Jour travaillé",
        "close": "Fermer", "apply": "Appliquer",
        "pomo_idle": "Prêt", "pomo_running": "Concentration", "pomo_done": "Terminé",
        "tomorrow_is": "Demain :",
        "am": "AM", "pm": "PM",     # CLDR 里法语的 am/pm 就是这两个
    },
    "ru": {
        "name": "Русский",
        "weekdays_long": ["понедельник", "вторник", "среда", "четверг",
                          "пятница", "суббота", "воскресенье"],
        "weekdays_short": ["пн", "вт", "ср", "чт", "пт", "сб", "вс"],
        "months_short": "янв. февр. мар. апр. мая июн. июл. авг. сент. окт. нояб. дек.".split(),
        "date_fmt": "{d} {month}",
        "settings": "Настройки", "language": "Язык", "primary": "Основной",
        "secondary": "Дополнительный", "none": "(нет)", "timezone": "Часовой пояс",
        "timezone2": "Второй пояс", "search_tz": "Поиск часового пояса…",
        "hour24": "24-часовой формат",
        "pomodoro": "Помодоро", "work_minutes": "Минут фокуса",
        "start": "Старт", "pause": "Пауза", "reset": "Сброс",
        "holiday": "Праздник", "makeup": "Рабочий день",
        "close": "Закрыть", "apply": "Применить",
        "pomo_idle": "Готов", "pomo_running": "Фокус", "pomo_done": "Время вышло",
        "tomorrow_is": "Завтра",
        "am": "AM", "pm": "PM",     # CLDR 里俄语的 am/pm 也是这两个
    },
    "es": {
        "name": "Español",
        "weekdays_long": ["lunes", "martes", "miércoles", "jueves",
                          "viernes", "sábado", "domingo"],
        "weekdays_short": ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"],
        "months_short": "ene feb mar abr may jun jul ago sep oct nov dic".split(),
        "date_fmt": "{d} {month}",
        "settings": "Ajustes", "language": "Idioma", "primary": "Principal",
        "secondary": "Secundario", "none": "(ninguno)", "timezone": "Zona horaria",
        "timezone2": "Segunda zona", "search_tz": "Buscar zona horaria…",
        "hour24": "Formato de 24 h",
        "pomodoro": "Pomodoro", "work_minutes": "Minutos de enfoque",
        "start": "Iniciar", "pause": "Pausar", "reset": "Reiniciar",
        "holiday": "Día festivo", "makeup": "Día laborable",
        "close": "Cerrar", "apply": "Aplicar",
        "pomo_idle": "Listo", "pomo_running": "Enfoque", "pomo_done": "Tiempo agotado",
        "tomorrow_is": "Mañana es",
        "am": "a. m.", "pm": "p. m.",
    },
}


# 快捷键相关的补充文案（单独一张表，方便以后加语言时不碰主字典）
_EXTRA_I18N = {
    "zh": {"hotkey": "全局快捷键", "press_keys": "按下组合键…",
           "hotkey_off": "（未启用）", "need_modifier": "需带 Ctrl/Alt/Shift",
           "rest_mine": "我方可能在休息", "rest_theirs": "对方可能在休息",
           "menu_refresh": "立即刷新", "menu_sink": "沉底",
           "menu_raise": "置顶", "menu_settings": "设置…",
           "menu_quit": "退出"},
    "en": {"hotkey": "Global hotkey", "press_keys": "Press keys…",
           "hotkey_off": "(disabled)", "need_modifier": "Need Ctrl/Alt/Shift",
           "rest_mine": "You may be resting", "rest_theirs": "They may be resting",
           "menu_refresh": "Refresh now", "menu_sink": "Sink to bottom",
           "menu_raise": "Always on top", "menu_settings": "Settings…",
           "menu_quit": "Quit"},
    "fr": {"hotkey": "Raccourci global", "press_keys": "Appuyez…",
           "hotkey_off": "(désactivé)", "need_modifier": "Avec Ctrl/Alt/Shift",
           "rest_mine": "Vous vous reposez peut-être",
           "rest_theirs": "L'autre se repose peut-être",
           "menu_refresh": "Actualiser", "menu_sink": "Envoyer au fond",
           "menu_raise": "Toujours au-dessus", "menu_settings": "Paramètres…",
           "menu_quit": "Quitter"},
    "ru": {"hotkey": "Глобальная горячая клавиша", "press_keys": "Нажмите…",
           "hotkey_off": "(отключено)", "need_modifier": "Нужен Ctrl/Alt/Shift",
           "rest_mine": "Возможно, вы отдыхаете",
           "rest_theirs": "Возможно, они отдыхают",
           "menu_refresh": "Обновить", "menu_sink": "В самый низ",
           "menu_raise": "Поверх всех", "menu_settings": "Настройки…",
           "menu_quit": "Выход"},
    "es": {"hotkey": "Atajo global", "press_keys": "Pulsa teclas…",
           "hotkey_off": "(desactivado)", "need_modifier": "Con Ctrl/Alt/Shift",
           "rest_mine": "Quizás estés descansando",
           "rest_theirs": "Quizás esté descansando",
           "menu_refresh": "Actualizar", "menu_sink": "Enviar al fondo",
           "menu_raise": "Siempre visible", "menu_settings": "Ajustes…",
           "menu_quit": "Salir"},
}
for _k, _v in _EXTRA_I18N.items():
    LANGUAGE_DICT.setdefault(_k, {}).update(_v)


_FACE_TEXT = {
    "window_opacity": ("窗口透明度", "Window opacity", "Opacité de la fenêtre", "Непрозрачность окна", "Opacidad de la ventana"),
    "show_seconds": ("显示秒数 / 秒针", "Show seconds / second hand", "Afficher les secondes / la trotteuse", "Показывать секунды и секундную стрелку", "Mostrar segundos y segundero"),
    "yesterday": ("昨天", "Yesterday", "Hier", "Вчера", "Ayer"),
    "tomorrow": ("明天", "Tomorrow", "Demain", "Завтра", "Mañana"),
    "day_offset": ("{days} 天", "{days} days", "{days} jours", "{days} дн.", "{days} días"),
    "work_badge": ("补班", "Make-up workday", "Jour travaillé", "Рабочий день", "Día laborable"),
    "no_calendar": ("节假日数据不可用", "Holiday data unavailable", "Calendrier indisponible", "Нет данных о праздниках", "Sin datos de festivos"),
    "no_zone": ("时区数据不可用", "Time zone unavailable", "Fuseau indisponible", "Нет данных о поясе", "Zona no disponible"),
    "focus_start": ("开始专注", "Start focus", "Commencer la session", "Начать фокусировку", "Iniciar concentración"),
    "paused": ("已暂停", "Paused", "En pause", "На паузе", "En pausa"),
}
for _key, _translations in _FACE_TEXT.items():
    for _lang, _text in zip(LANGUAGES, _translations):
        LANGUAGE_DICT[_lang][_key] = _text

_CITY_NAMES = {
    "Shanghai": ("上海", "Shanghai", "Shanghai", "Шанхай", "Shanghái"),
    "Los_Angeles": ("洛杉矶", "Los Angeles", "Los Angeles", "Лос-Анджелес", "Los Ángeles"),
    "Montevideo": ("蒙得维的亚", "Montevideo", "Montevideo", "Монтевидео", "Montevideo"),
    "New_York": ("纽约", "New York", "New York", "Нью-Йорк", "Nueva York"),
    "London": ("伦敦", "London", "Londres", "Лондон", "Londres"),
    "Paris": ("巴黎", "Paris", "Paris", "Париж", "París"),
    "Tokyo": ("东京", "Tokyo", "Tokyo", "Токио", "Tokio"),
}

def city_name(zone, lang):
    city = zone.rsplit("/", 1)[-1]
    names = _CITY_NAMES.get(city)
    return names[LANGUAGES.index(lang)] if names else city.replace("_", " ")


def t(key, lang, **kw):
    """
    取文案：当前语言 → 中文 → key 本身，永不 KeyError。
    """
    s = (LANGUAGE_DICT.get(lang) or {}).get(key)
    if s is None:
        s = (LANGUAGE_DICT.get("zh") or {}).get(key, key)
    if kw and isinstance(s, str):
        try:
            return s.format(**kw)
        except (KeyError, IndexError):
            return s
    return s


def weekday_name(d, lang, short=False):
    """0=周一 … 6=周日"""
    key = "weekdays_short" if short else "weekdays_long"
    arr = (LANGUAGE_DICT.get(lang) or {}).get(key) \
        or LANGUAGE_DICT["zh"][key]
    return arr[d.weekday()]


def compact_date(d, lang):
    months = LANGUAGE_DICT[lang].get("months_short")
    month = months[d.month - 1] if months else ""
    text = t("date_fmt", lang, m=d.month, d=d.day, month=month)
    return f"{text} · {weekday_name(d, lang, short=True)}"


def is_resting(dt):
    """当地 19:00（含）至次日 06:00（不含）。"""
    return dt is not None and (dt.hour >= REST_START_HOUR or dt.hour < REST_END_HOUR)


# ===========================================================================
#  4. 节日翻译表
# ===========================================================================
# key = holidays 返回的英文原名（先用 normalize_name 归一化）
HOLIDAY_I18N = {
    "New Year's Day": {"zh": "元旦", "en": "New Year's Day",
                       "fr": "Jour de l'an", "ru": "Новый год", "es": "Año Nuevo"},
    "New Year Holidays": {"zh": "元旦假期", "en": "New Year Holidays",
                          "fr": "Vacances du Nouvel An", "ru": "Новогодние каникулы",
                          "es": "Vacaciones de Año Nuevo"},
    "Martin Luther King Jr. Day": {"zh": "马丁·路德·金纪念日",
                                   "en": "Martin Luther King Jr. Day",
                                   "fr": "Journée Martin Luther King",
                                   "ru": "День Мартина Лютера Кинга",
                                   "es": "Día de Martin Luther King"},
    "Washington's Birthday": {"zh": "总统日", "en": "Washington's Birthday",
                              "fr": "Anniversaire de Washington",
                              "ru": "День рождения Вашингтона",
                              "es": "Cumpleaños de Washington"},
    "Memorial Day": {"zh": "阵亡将士纪念日", "en": "Memorial Day",
                     "fr": "Memorial Day", "ru": "День памяти",
                     "es": "Día de los Caídos"},
    "Juneteenth National Independence Day": {
        "zh": "六月节", "en": "Juneteenth", "fr": "Juneteenth",
        "ru": "День освобождения", "es": "Juneteenth"},
    "Independence Day": {"zh": "独立日", "en": "Independence Day",
                         "fr": "Jour de l'indépendance",
                         "ru": "День независимости",
                         "es": "Día de la Independencia"},
    "Labor Day": {"zh": "劳动节", "en": "Labor Day", "fr": "Fête du Travail",
                  "ru": "День труда", "es": "Día del Trabajo"},
    "Columbus Day": {"zh": "哥伦布日", "en": "Columbus Day",
                     "fr": "Jour de Christophe Colomb",
                     "ru": "День Колумба", "es": "Día de la Raza"},
    "Veterans Day": {"zh": "退伍军人节", "en": "Veterans Day",
                     "fr": "Jour des anciens combattants",
                     "ru": "День ветеранов", "es": "Día de los Veteranos"},
    "Thanksgiving Day": {"zh": "感恩节", "en": "Thanksgiving Day",
                         "fr": "Thanksgiving", "ru": "День благодарения",
                         "es": "Día de Acción de Gracias"},
    "Christmas Day": {"zh": "圣诞节", "en": "Christmas Day", "fr": "Noël",
                      "ru": "Рождество", "es": "Navidad"},
    "Mother's Day": {"zh": "母亲节", "en": "Mother's Day", "fr": "Fête des mères",
                     "ru": "День матери", "es": "Día de la Madre"},
    "Father's Day": {"zh": "父亲节", "en": "Father's Day", "fr": "Fête des pères",
                     "ru": "День отца", "es": "Día del Padre"},
    # ---- 法国 ----
    "Easter Monday": {"zh": "复活节星期一", "en": "Easter Monday",
                      "fr": "Lundi de Pâques", "ru": "Пасхальный понедельник",
                      "es": "Lunes de Pascua"},
    "Ascension": {"zh": "耶稣升天节", "en": "Ascension Day", "fr": "Ascension",
                  "ru": "Вознесение", "es": "Ascensión"},
    "Whit Monday": {"zh": "圣灵降临节星期一", "en": "Whit Monday",
                    "fr": "Lundi de Pentecôte", "ru": "Духов день",
                    "es": "Lunes de Pentecostés"},
    "Fête du Travail": {"zh": "劳动节", "en": "Labour Day", "fr": "Fête du Travail",
                        "ru": "День труда", "es": "Fiesta del Trabajo"},
    "Fête de la Victoire": {"zh": "胜利日", "en": "Victory Day",
                            "fr": "Fête de la Victoire", "ru": "День Победы",
                            "es": "Día de la Victoria"},
    "Bastille Day": {"zh": "巴士底日", "en": "Bastille Day",
                     "fr": "Fête nationale", "ru": "День взятия Бастилии",
                     "es": "Fiesta Nacional de Francia"},
    "Assumption of Mary to Heaven": {"zh": "圣母升天节", "en": "Assumption Day",
                                     "fr": "Assomption", "ru": "Успение",
                                     "es": "Asunción"},
    "All Saints' Day": {"zh": "万圣节", "en": "All Saints' Day",
                        "fr": "Toussaint", "ru": "День всех святых",
                        "es": "Todos los Santos"},
    "Armistice Day": {"zh": "停战纪念日", "en": "Armistice Day",
                      "fr": "Armistice", "ru": "День перемирия",
                      "es": "Día del Armisticio"},
    # ---- 俄罗斯 ----
    "Defender of the Fatherland Day": {"zh": "祖国保卫者日",
                                       "en": "Defender of the Fatherland Day",
                                       "fr": "Fête du défenseur de la patrie",
                                       "ru": "День защитника Отечества",
                                       "es": "Día del Defensor de la Patria"},
    "International Women's Day": {"zh": "国际妇女节", "en": "International Women's Day",
                                  "fr": "Journée internationale des femmes",
                                  "ru": "Международный женский день",
                                  "es": "Día Internacional de la Mujer"},
    "Spring and Labour Day": {"zh": "春天与劳动节", "en": "Spring and Labour Day",
                              "fr": "Fête du printemps et du travail",
                              "ru": "Праздник Весны и Труда",
                              "es": "Fiesta de la Primavera y el Trabajo"},
    "Victory Day": {"zh": "胜利日", "en": "Victory Day", "fr": "Jour de la Victoire",
                    "ru": "День Победы", "es": "Día de la Victoria"},
    "Russia Day": {"zh": "俄罗斯日", "en": "Russia Day", "fr": "Fête de la Russie",
                   "ru": "День России", "es": "Día de Rusia"},
    "Unity Day": {"zh": "民族团结日", "en": "Unity Day",
                  "fr": "Jour de l'unité", "ru": "День народного единства",
                  "es": "Día de la Unidad"},
    # ---- 西班牙 ----
    "Epiphany": {"zh": "主显节", "en": "Epiphany", "fr": "Épiphanie",
                 "ru": "Богоявление", "es": "Epifanía"},
    "Good Friday": {"zh": "耶稣受难日", "en": "Good Friday", "fr": "Vendredi saint",
                    "ru": "Страстная пятница", "es": "Viernes Santo"},
    "Fiesta del Trabajo": {"zh": "劳动节", "en": "Labour Day",
                           "fr": "Fête du Travail", "ru": "День труда",
                           "es": "Fiesta del Trabajo"},
    "Día de la Constitución": {"zh": "宪法日", "en": "Constitution Day",
                               "fr": "Jour de la Constitution",
                               "ru": "День Конституции",
                               "es": "Día de la Constitución"},
    "Inmaculada Concepción": {"zh": "圣母无染原罪节", "en": "Immaculate Conception",
                              "fr": "Immaculée Conception",
                              "ru": "Непорочное зачатие",
                              "es": "Inmaculada Concepción"},
    # ---- 通用 ----
    "National Day": {"zh": "国庆节", "en": "National Day", "fr": "Fête nationale",
                     "ru": "Национальный день", "es": "Fiesta Nacional"},
    "Labour Day": {"zh": "劳动节", "en": "Labour Day", "fr": "Fête du Travail",
                   "ru": "День труда", "es": "Día del Trabajo"},
    # ---- 中国（holidays.CN 直接返回中文名，所以 key 也用中文）----
    "元旦": {"zh": "元旦", "en": "New Year's Day", "fr": "Jour de l'an",
             "ru": "Новый год", "es": "Año Nuevo"},
    "春节": {"zh": "春节", "en": "Spring Festival", "fr": "Nouvel An chinois",
             "ru": "Китайский Новый год", "es": "Año Nuevo Chino"},
    "农历除夕": {"zh": "除夕", "en": "Chinese New Year's Eve",
                 "fr": "Réveillon du Nouvel An chinois",
                 "ru": "Канун Нового года", "es": "Nochevieja china"},
    "清明节": {"zh": "清明节", "en": "Qingming Festival", "fr": "Fête de Qingming",
               "ru": "Праздник Цинмин", "es": "Festival Qingming"},
    "劳动节": {"zh": "劳动节", "en": "Labour Day", "fr": "Fête du Travail",
               "ru": "День труда", "es": "Día del Trabajo"},
    "端午节": {"zh": "端午节", "en": "Dragon Boat Festival",
               "fr": "Fête des bateaux-dragons", "ru": "Праздник Дуаньу",
               "es": "Festival del Barco Dragón"},
    "中秋节": {"zh": "中秋节", "en": "Mid-Autumn Festival",
               "fr": "Fête de la mi-automne", "ru": "Праздник середины осени",
               "es": "Festival del Medio Otoño"},
    "国庆节": {"zh": "国庆节", "en": "National Day", "fr": "Fête nationale",
               "ru": "Национальный день", "es": "Fiesta Nacional"},
    # ★ 别名校验：chinese_calendar 返回的是【英文】节日名，holidays.CN 返回【中文】。
    #   两个库名字不一致，必须都有 key，否则补班日会显示成英文原文。
    "休息日": {"zh": "调休放假", "en": "Compensatory day off",
               "fr": "Jour de repos compensateur", "ru": "Отгул",
               "es": "Día libre compensatorio"},
    "Spring Festival": {"zh": "春节", "en": "Spring Festival",
                        "fr": "Nouvel An chinois", "ru": "Китайский Новый год",
                        "es": "Año Nuevo Chino"},
    "Tomb-sweeping Day": {"zh": "清明节", "en": "Qingming Festival",
                          "fr": "Fête de Qingming", "ru": "Праздник Цинмин",
                          "es": "Festival Qingming"},
    "Dragon Boat Festival": {"zh": "端午节", "en": "Dragon Boat Festival",
                             "fr": "Fête des bateaux-dragons",
                             "ru": "Праздник Дуаньу",
                             "es": "Festival del Barco Dragón"},
    "Mid-autumn Festival": {"zh": "中秋节", "en": "Mid-Autumn Festival",
                            "fr": "Fête de la mi-automne",
                            "ru": "Праздник середины осени",
                            "es": "Festival del Medio Otoño"},
    "Mid-Autumn Festival": {"zh": "中秋节", "en": "Mid-Autumn Festival",
                            "fr": "Fête de la mi-automne",
                            "ru": "Праздник середины осени",
                            "es": "Festival del Medio Otoño"},
}


# ===========================================================================
#  5. 时区 → 国家
# ===========================================================================
# 精选表：这些时区能明确对应到国家
TZ_TO_COUNTRY = {
    # 中国
    "Asia/Shanghai": "CN", "Asia/Chongqing": "CN", "Asia/Urumqi": "CN",
    "Asia/Harbin": "CN", "PRC": "CN",
    "Asia/Hong_Kong": "HK", "Asia/Macau": "MO", "Asia/Taipei": "TW",
    # 欧洲
    "Europe/Paris": "FR", "Europe/Monaco": "MC",
    "Europe/Madrid": "ES", "Atlantic/Canary": "ES", "Africa/Ceuta": "ES",
    "Europe/Moscow": "RU", "Europe/Kaliningrad": "RU", "Europe/Samara": "RU",
    "Asia/Yekaterinburg": "RU", "Asia/Novosibirsk": "RU", "Asia/Krasnoyarsk": "RU",
    "Asia/Irkutsk": "RU", "Asia/Yakutsk": "RU", "Asia/Vladivostok": "RU",
    "Europe/London": "GB", "Europe/Berlin": "DE", "Europe/Rome": "IT",
    "Europe/Amsterdam": "NL", "Europe/Brussels": "BE", "Europe/Vienna": "AT",
    "Europe/Warsaw": "PL", "Europe/Stockholm": "SE", "Europe/Oslo": "NO",
    "Europe/Copenhagen": "DK", "Europe/Helsinki": "FI", "Europe/Zurich": "CH",
    "Europe/Lisbon": "PT", "Europe/Athens": "GR", "Europe/Dublin": "IE",
    # 亚太
    "Asia/Tokyo": "JP", "Asia/Seoul": "KR", "Asia/Singapore": "SG",
    "Asia/Bangkok": "TH", "Asia/Kuala_Lumpur": "MY", "Asia/Jakarta": "ID",
    "Asia/Manila": "PH", "Asia/Ho_Chi_Minh": "VN", "Asia/Kolkata": "IN",
    "Asia/Karachi": "PK", "Asia/Dubai": "AE", "Asia/Jerusalem": "IL",
    # 美洲
    "America/New_York": "US", "America/Chicago": "US", "America/Denver": "US",
    "America/Phoenix": "US", "America/Los_Angeles": "US",
    "America/Anchorage": "US", "Pacific/Honolulu": "US",
    "America/Toronto": "CA", "America/Vancouver": "CA", "America/Edmonton": "CA",
    "America/Winnipeg": "CA", "America/Halifax": "CA", "America/Ottawa": "CA",
    "America/Sao_Paulo": "BR", "America/Argentina/Buenos_Aires": "AR",
    "America/Mexico_City": "MX", "America/Bogota": "CO", "America/Lima": "PE",
    "America/Santiago": "CL", "America/Caracas": "VE",
    "US/Eastern": "US", "US/Central": "US", "US/Mountain": "US", "US/Pacific": "US",
    "US/Alaska": "US", "US/Hawaii": "US", "US/Arizona": "US",
    "Canada/Eastern": "CA", "Canada/Central": "CA", "Canada/Mountain": "CA",
    "Canada/Pacific": "CA", "Canada/Atlantic": "CA", "Canada/Newfoundland": "CA",
    "America/Montevideo": "UY", "America/Havana": "CU", "America/La_Paz": "BO",
    "America/Panama": "PA", "America/Costa_Rica": "CR", "America/Asuncion": "PY",
    # 大洋洲
    "Australia/Sydney": "AU", "Australia/Melbourne": "AU",
    "Australia/Brisbane": "AU", "Australia/Perth": "AU", "Australia/Adelaide": "AU",
    "Pacific/Auckland": "NZ",
}

@lru_cache(maxsize=1)
def zone_countries():
    """zone.tab records the territory of each geographical zone, including Monaco."""
    files = [Path(root) / "zone.tab" for root in TZPATH]
    try:
        files.append(resources.files("tzdata.zoneinfo").joinpath("zone.tab"))
    except (ImportError, FileNotFoundError):
        pass
    countries = dict(TZ_TO_COUNTRY)
    for source in files:
        try:
            data = source.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        for line in data.splitlines():
            fields = line.split("\t")
            if not line.startswith("#") and len(fields) >= 3:
                countries[fields[2]] = fields[0]
        break
    return countries


def tz_to_country(tz_name):
    return zone_countries().get(tz_name)


# ===========================================================================
#  6. 节假日引擎
# ===========================================================================
_HOLIDAY_CACHE = {}          # {(country, year): HolidayBase|None}
_SUPPORTED_COUNTRIES = None


def _supported_countries():
    global _SUPPORTED_COUNTRIES
    if _SUPPORTED_COUNTRIES is None:
        try:
            _SUPPORTED_COUNTRIES = set(holidays_lib.list_supported_countries())
        except Exception:                        # noqa: BLE001
            _SUPPORTED_COUNTRIES = set()
    return _SUPPORTED_COUNTRIES


def _holidays_for(country, year):
    """按 国家+年份 缓存；任何异常都当成"没有节日"，绝不抛给 UI"""
    if not HAS_HOLIDAYS or not country:
        return None
    key = (country, year)
    if key not in _HOLIDAY_CACHE:
        try:
            if country in _supported_countries():
                _HOLIDAY_CACHE[key] = holidays_lib.country_holidays(
                    country, years=year)
            else:
                _HOLIDAY_CACHE[key] = None
        except Exception:                        # noqa: BLE001
            _HOLIDAY_CACHE[key] = None
    return _HOLIDAY_CACHE[key]


def normalize_name(name):
    """
    去掉节假日名里的括号备注，方便查翻译表。
    holidays 会返回 "Independence Day (observed)"、
    "休息日（由 2026-01-04 调休）" 这类变体。
    """
    if not name:
        return ""
    s = str(name)
    s = s.replace("（", "(").replace("）", ")")
    # 去掉末尾一层括号内容（可能有多层，最多去两次）
    for _ in range(2):
        new = s.rsplit("(", 1)[0].strip() if "(" in s else s
        if new == s:
            break
        s = new
    return s.strip()


def translate_holiday(name, lang):
    """节日名翻译：查表 → 原名；永不返回空"""
    if not name:
        return ""
    key = normalize_name(name)
    entry = HOLIDAY_I18N.get(key)
    if entry and entry.get(lang):
        return entry[lang]
    # 再试原始名（有些名字本身就带括号，是正式名的一部分）
    entry = HOLIDAY_I18N.get(str(name).strip())
    if entry and entry.get(lang):
        return entry[lang]
    return str(name).strip()


@lru_cache(maxsize=2048)
def holiday_info(d, tz_name):
    """Classify one local date. Unknown territory or coverage has its own state."""
    country = tz_to_country(tz_name)
    detail = None
    if country == "CN" and HAS_CN_CAL:
        try:
            detail = cn_cal.get_holiday_detail(d)
        except (ValueError, NotImplementedError):
            pass
        if detail and not detail[0] and detail[1]:
            return "makeup", str(detail[1])

    calendar = _holidays_for(country, d.year)
    name = calendar.get(d) if calendar else None
    if name:
        return "holiday", str(name).split(";")[0].strip()
    if detail and detail[0] and detail[1]:
        return "holiday", str(detail[1])
    if detail is None and (not calendar or country == "CN" and d.weekday() >= 5):
        return "unavailable", None
    return None, None


def holiday_line(d, tz_name, primary, secondary):
    """
    拼出要显示的节假日文本；没有节日返回 None。
      放假  →  [主语言名]  [副语言名]
      调休  →  调休上班 [节日主语言名]
    """
    kind, raw = holiday_info(d, tz_name)
    if kind in (None, "unavailable"):
        return None

    if kind == "makeup":
        label = t("work_badge", primary)
        # ★ 实测：chinese_calendar.get_holiday_detail() 返回的节日名是【英文】
        #   （"New Year's Day" / "Spring Festival"），不是中文。
        #   所以这里要走翻译表，否则会拼出「调休上班 New Year's Day」这种中英混排。
        name = translate_holiday(raw, primary)
        parts = [f"{label} · {name}"]
        if secondary and secondary != primary:
            parts.append(t("work_badge", secondary) + " · " + translate_holiday(raw, secondary))
        return "\n".join(parts)

    parts = [translate_holiday(raw, primary)]
    if secondary:
        sec = translate_holiday(raw, secondary)
        if sec and sec not in parts:
            parts.append(sec)
    return "  ".join(parts)


def eve_line(d, tz_name, primary, secondary):
    """
    节日提前一天提醒：返回「明天是 XXX」，没有则返回 None。

    ★ 关键细节：如果今天已经是同一个节日（比如春节连放 7 天），就不提醒。
      否则整个假期每天都会显示"明天是春节"，纯属噪音。
    """
    tomorrow = d + timedelta(days=1)
    kind2, raw2 = holiday_info(tomorrow, tz_name)
    if kind2 in (None, "unavailable"):
        return None

    # 与今天同一个节日 → 不重复提醒
    kind1, raw1 = holiday_info(d, tz_name)
    if kind1 == kind2 and normalize_name(raw1 or "") == normalize_name(raw2 or ""):
        return None

    prefix = t("tomorrow_is", primary)

    if kind2 == "makeup":
        return f"{prefix} {t('makeup', primary)}"

    parts = [translate_holiday(raw2, primary)]
    if secondary:
        sec = translate_holiday(raw2, secondary)
        if sec and sec not in parts:
            parts.append(sec)
    return f"{prefix} " + "  ".join(parts)


# ===========================================================================
#  7. 长文本防崩：按单词边界折行
# ===========================================================================
def safe_wraplength(text, font, base_px, pad=10):
    """
    保证 wraplength 不小于【最长单词】的宽度 + 余量。

    ★ 实测 tkinter 的行为：
        "Thanksgiving Day"  @ 81px  → 在空格处折行 ✓
        "Международный"     @ 88px  → 被字符级切断 ✗（变成 Междунаро / дный）
      所以只要把 wraplength 抬到最长单词宽度以上，就绝不会切断单词。
    """
    longest = 0
    for word in str(text or "").split():
        try:
            longest = max(longest, font.measure(word))
        except Exception:                        # noqa: BLE001
            continue
    return max(int(base_px), int(longest) + pad)


# ===========================================================================
#  8. Win32：沉底 / 置顶 / 全局热键（沿用原版已验证的实现）
# ===========================================================================
import ctypes

IS_WINDOWS = sys.platform == "win32"

_HWND_TOP = 0
_HWND_BOTTOM = 1
_HWND_TOPMOST = -1
_SWP_NOSIZE = 0x0001
_SWP_NOMOVE = 0x0002
_SWP_NOACTIVATE = 0x0010
_SWP_SHOWWINDOW = 0x0040
_GWL_EXSTYLE = -20
_WS_EX_TOPMOST = 0x00000008
_MOD_CONTROL = 0x0002
_MOD_SHIFT = 0x0004
_MOD_NOREPEAT = 0x4000
_WM_HOTKEY = 0x0312
_WM_QUIT = 0x0012
_HOTKEY_ID = 0x5A11

if IS_WINDOWS:
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _user32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                     ctypes.c_int, ctypes.c_int,
                                     ctypes.c_int, ctypes.c_int, ctypes.c_uint]
    _user32.SetWindowPos.restype = ctypes.c_int
    _user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    _user32.GetAsyncKeyState.restype = ctypes.c_short
    try:
        _user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
        _user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        _get_style = _user32.GetWindowLongPtrW
    except AttributeError:
        _user32.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
        _user32.GetWindowLongW.restype = ctypes.c_long
        _get_style = _user32.GetWindowLongW
else:
    _user32 = None
    _get_style = None


def _hwnd_value(signed):
    """HWND_TOPMOST(-1) 必须按指针宽度转成无符号，否则 API 会当成无效值"""
    bits = 8 * ctypes.sizeof(ctypes.c_void_p)
    return signed & ((1 << bits) - 1)


def get_hwnd(root):
    root.update_idletasks()
    try:
        return int(root.wm_frame(), 16)
    except Exception:                            # noqa: BLE001
        return root.winfo_id()


def win_set_pos(hwnd, insert_after, flags):
    if not IS_WINDOWS:
        return False
    return bool(_user32.SetWindowPos(hwnd, _hwnd_value(insert_after),
                                     0, 0, 0, 0, flags))


def win_is_topmost(hwnd):
    if not IS_WINDOWS:
        return False
    return bool(_get_style(hwnd, _GWL_EXSTYLE) & _WS_EX_TOPMOST)


def key_state(vk):
    if not IS_WINDOWS:
        return 0
    return _user32.GetAsyncKeyState(vk)


def parse_hotkey(spec):
    mods = {"ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B}
    vks = []
    for part in str(spec).lower().replace(" ", "").split("+"):
        if not part:
            continue
        if part in mods:
            vks.append(mods[part])
        elif len(part) == 1 and part.isdigit():
            vks.append(0x30 + int(part))
        elif len(part) == 1 and "a" <= part <= "z":
            vks.append(ord(part.upper()))
        else:
            raise ValueError(f"快捷键格式不对：{part!r}")
    return vks


def parse_hotkey_win(spec):
    mask, vk = 0, None
    table = {"ctrl": _MOD_CONTROL, "shift": _MOD_SHIFT,
             "alt": 0x0001, "win": 0x0008}
    for part in str(spec).lower().replace(" ", "").split("+"):
        if not part:
            continue
        if part in table:
            mask |= table[part]
        elif len(part) == 1 and part.isdigit():
            vk = 0x30 + int(part)
        elif len(part) == 1 and "a" <= part <= "z":
            vk = ord(part.upper())
        else:
            raise ValueError(f"快捷键格式不对：{part!r}")
    if vk is None:
        raise ValueError("快捷键必须包含一个字母或数字主键")
    return mask, vk


if IS_WINDOWS:
    from ctypes import wintypes
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.GetCurrentThreadId.restype = ctypes.c_ulong
    _user32.RegisterHotKey.argtypes = [ctypes.c_void_p, ctypes.c_int,
                                       ctypes.c_uint, ctypes.c_uint]
    _user32.RegisterHotKey.restype = ctypes.c_int
    _user32.UnregisterHotKey.argtypes = [ctypes.c_void_p, ctypes.c_int]
    _user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), ctypes.c_void_p,
                                    ctypes.c_uint, ctypes.c_uint]
    _user32.GetMessageW.restype = ctypes.c_int
    _user32.PostThreadMessageW.argtypes = [ctypes.c_ulong, ctypes.c_uint,
                                           ctypes.c_void_p, ctypes.c_void_p]


class _AccentPolicy(ctypes.Structure):
    _fields_ = [("state", ctypes.c_int), ("flags", ctypes.c_int),
                ("color", ctypes.c_uint32), ("animation", ctypes.c_int)]


class _CompositionData(ctypes.Structure):
    _fields_ = [("attribute", ctypes.c_int), ("data", ctypes.c_void_p),
                ("size", ctypes.c_size_t)]


class WindowGlass:
    """Keep Tk's content opaque; DWM composites black client pixels as the backdrop."""

    def __init__(self, root):
        self.root = root
        self.hwnd = get_hwnd(root) if IS_WINDOWS else None
        self._set_dwm = None
        self.native = False
        self.mode = None
        if self.hwnd is None:
            return
        try:
            dwm = ctypes.WinDLL("dwmapi")
            attr = dwm.DwmSetWindowAttribute
            attr.argtypes = (wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)
            attr.restype = ctypes.c_long
            corner = ctypes.c_int(2)  # DWMWCP_ROUND
            attr(self.hwnd, 33, ctypes.byref(corner), ctypes.sizeof(corner))
            self._set_dwm = attr
            root.bind("<Map>", self._on_map, add="+")
            if not self._transparency_enabled():
                return
            self.compose = _user32.SetWindowCompositionAttribute
            self.compose.argtypes = (wintypes.HWND, ctypes.POINTER(_CompositionData))
            self.compose.restype = wintypes.BOOL
            self.native = True
        except (AttributeError, OSError):
            pass

    def _on_map(self, event):
        if event.widget is self.root:
            self._remove_border()

    def _remove_border(self):
        if self._set_dwm is not None:
            border = wintypes.COLORREF(0xFFFFFFFE)  # DWMWA_COLOR_NONE
            self._set_dwm(self.hwnd, 34, ctypes.byref(border), ctypes.sizeof(border))

    @staticmethod
    def _transparency_enabled():
        import winreg

        try:
            path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
                return bool(winreg.QueryValueEx(key, "EnableTransparency")[0])
        except OSError:
            return True

    def apply(self, percent):
        fraction = (percent - MIN_OPACITY) / (MAX_OPACITY - MIN_OPACITY)
        if self.native:
            # ACCENT_ENABLE_ACRYLICBLURBEHIND uses AABBGGRR. At 100% use an
            # opaque Tk surface so the desktop is fully hidden.
            glass = percent < MAX_OPACITY
            shade = round(38 - 20 * fraction)
            tint = ((shade + 12) << 16) | ((shade + 4) << 8) | shade
            policy = _AccentPolicy(4 if glass else 0, 2 if glass else 0,
                                   (round(255 * percent / 100) << 24) | tint, 0)
            data = _CompositionData(19, ctypes.addressof(policy), ctypes.sizeof(policy))
            if self.compose(self.hwnd, ctypes.byref(data)):
                self.mode = "acrylic" if glass else "solid"
                self._remove_border()
                return GLASS_SURFACE if glass else BG_COLOR
            self.native = False

        # Whole-window alpha blends text as well. Compress the range so the
        # foreground remains legible even on a bright background.
        try:
            self.root.attributes("-alpha", 0.80 + 0.20 * fraction)
            self.mode = "alpha" if percent < MAX_OPACITY else "solid"
        except tk.TclError:
            self.mode = "solid"
        self._remove_border()
        return BG_COLOR


class HotkeyWatcher:
    """
    独立线程里 RegisterHotKey。沉底后窗口没有焦点，这是唯一能叫回来的方式。
    """

    def __init__(self, spec, out_queue, tk_module=tk):
        self.spec = spec
        self.out_queue = out_queue
        self.tk = tk_module
        self.ok = False
        self.error = None
        self._tid = None
        self._stopping = False
        self._thread = None

    def start(self):
        import threading
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        if not IS_WINDOWS:
            return
        try:
            mask, vk = parse_hotkey_win(self.spec)
        except Exception as exc:                 # noqa: BLE001
            self.error = str(exc)
            return
        self._tid = _kernel32.GetCurrentThreadId()
        if not _user32.RegisterHotKey(None, _HOTKEY_ID, mask | _MOD_NOREPEAT, vk):
            self.error = f"热键 {self.spec} 注册失败（可能被其它程序占用）"
            return
        self.ok = True
        msg = wintypes.MSG()
        try:
            while not self._stopping:
                ret = _user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if ret == 0 or ret == -1:
                    break
                if msg.message == _WM_HOTKEY and msg.wParam == _HOTKEY_ID:
                    self.out_queue.put(True)
        finally:
            _user32.UnregisterHotKey(None, _HOTKEY_ID)

    def stop(self):
        self._stopping = True
        if self._tid and IS_WINDOWS:
            try:
                _user32.PostThreadMessageW(self._tid, _WM_QUIT, 0, 0)
            except Exception:                    # noqa: BLE001
                pass


# ===========================================================================
#  9. 状态
# ===========================================================================
@dataclass
class ClockState:
    tz: str = DEFAULT_TZ
    tz2: str | None = DEFAULT_TZ2
    primary: str = "zh"
    secondary: str | None = "en"
    hour24: bool = True
    work_minutes: int = POMO_WORK_MIN
    hotkey: str = DEFAULT_HOTKEY
    pinned: bool = True
    show_seconds: bool = False
    window_opacity: int = DEFAULT_OPACITY

    def zone(self, second=False):
        name = self.tz2 if second else self.tz
        if not name:
            return None
        try:
            return ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError):
            return None


# ===========================================================================
#  10. 主窗口
# ===========================================================================
class ClockFace(tk.Frame):
    """A city, a Canvas dial and its local calendar. Both zones use this view."""

    def __init__(self, parent, app, second=False):
        super().__init__(parent, bg=app.surface)
        self.app = app
        self.second = second
        self.last_display = None
        self.last_calendar = None
        self.city = app.button(parent, "", lambda: app.open_city_picker(second),
                               font=(app.family, 11, "bold"))
        self.city.configure(wraplength=app.px(CAPTION_WIDTH))
        side = app.px(DIAL_SIZE)
        self.side = side
        self.canvas = tk.Canvas(self, width=side, height=side, bg=app.surface,
                                highlightthickness=0, bd=0)
        self.canvas.grid(row=0, column=0, pady=(app.px(4), app.px(3)))
        self.center = side / 2
        self.radius = self.center - app.px(3)
        self._draw_face()
        self.readout = tk.Label(self, bg=app.surface, fg=FG_SILVER,
                                font=(app.number_family, 15), padx=0, pady=0, bd=0)
        self.readout.grid(row=1, column=0)
        details = tk.Frame(self, bg=app.surface)
        details.grid(row=2, column=0, pady=(app.px(3), 0))
        date_row = tk.Frame(details, bg=app.surface)
        date_row.grid(row=0, column=0)
        self.date_label = tk.Label(date_row, bg=app.surface, fg=FG_SILVER, font=app.f_small,
                                   padx=0, pady=0, bd=0)
        self.date_label.grid(row=0, column=1)
        self.night = tk.Label(date_row, text="☾", bg=app.surface, fg=COLOR_MOON,
                              font=(app.family, 10), padx=0, pady=0, bd=0)
        if ImageTk:
            self.moon_image = self._draw_moon(app.px(12))
            self.night.configure(image=self.moon_image)
        gap = app.px(4)
        date_row.columnconfigure((0, 2), minsize=self.night.winfo_reqwidth() + gap)
        date_row.rowconfigure(0, minsize=self.night.winfo_reqheight())
        self.night.grid(row=0, column=2, sticky="w", padx=(gap, 0))
        self.night.grid_remove()
        self.badge, self.eve = [
            tk.Label(details, bg=app.surface, fg=FG_DIM, font=app.f_small,
                     justify="center", padx=0, pady=0,
                     wraplength=app.px(CAPTION_WIDTH)) for _ in range(2)]
        for row, label in enumerate((self.badge, self.eve), start=1):
            label.grid(row=row, column=0, pady=(app.px(2), 0))

    def _point(self, turns, length):
        angle = turns * math.tau
        return (self.center + self.radius * length * math.sin(angle),
                self.center - self.radius * length * math.cos(angle))

    def _circle(self, radius, **style):
        c = self.center
        return self.canvas.create_oval(c-radius, c-radius, c+radius, c+radius, **style)

    def _ticks(self):
        for mark in range(60):
            if mark % 15 == 0:
                inset, width, color = .825, 1.45, "#d4d1ca"
            elif mark % 5 == 0:
                inset, width, color = .86, 1.10, "#a9a9a7"
            else:
                inset, width, color = .911, .68, "#646773"
            turns = mark / 60
            yield self._point(turns, inset), self._point(turns, .945), width, color

    def _draw_face(self):
        c = self.canvas
        c.delete("all")
        glass = self.app.surface == GLASS_SURFACE
        fill = "#05070b" if glass else "#222934"
        ring = "#212632" if glass else "#414958"
        if ImageTk:
            self._draw_dial_image(fill, ring)
        else:
            self._circle(self.radius, fill=fill, outline=ring, width=1)
            for start, end, width, color in self._ticks():
                c.create_line(*start, *end, fill=color, width=max(1, width * self.app.scale),
                              capstyle=tk.ROUND)
        for hour in (12, 3, 6, 9):
            c.create_text(*self._point(hour / 12, .675), text=str(hour),
                          font=(self.app.number_family, 8), fill="#cccbca")
        if ImageTk:
            self.hand_item = c.create_image(0, 0, anchor="nw")
        else:
            center = (self.center, self.center)
            self.vector_hands = [c.create_line(*center, *center, width=self.app.px(width),
                                  fill=color, capstyle=tk.ROUND)
                                 for width, color in DIAL_HANDS]
            for radius, color in DIAL_PIVOT:
                self._circle(radius * self.app.scale, fill=color, outline="")
        self.last_display = None

    def _dial_layer(self):
        # Work in physical pixels at 4× scale, then downsample once per layer.
        return Image.new("RGBA", (self.side * 4, self.side * 4))

    def _photo(self, layer, size=None):
        lanczos = getattr(Image, "Resampling", Image).LANCZOS
        size = self.side if size is None else size
        return ImageTk.PhotoImage(layer.resize((size, size), lanczos), master=self.canvas)

    def _draw_moon(self, side):
        mask = Image.new("L", (side * 4, side * 4))
        draw = ImageDraw.Draw(mask)
        self._disc(draw, side * .48, side * .52, side * .44, fill=255)
        self._disc(draw, side * .68, side * .33, side * .39, fill=0)
        moon = Image.new("RGBA", mask.size, COLOR_MOON)
        moon.putalpha(mask)
        return self._photo(moon, side)

    @staticmethod
    def _disc(draw, x, y, radius, **colors):
        bounds = tuple(4 * v for v in (x - radius, y - radius, x + radius, y + radius))
        draw.ellipse(bounds, **colors)

    @staticmethod
    def _stroke(draw, start, end, width, color):
        draw.line(tuple(4 * v for v in (*start, *end)), fill=color, width=max(1, round(width * 4)))
        for x, y in (start, end):
            ClockFace._disc(draw, x, y, width / 2, fill=color)

    def _draw_dial_image(self, fill, ring):
        layer = self._dial_layer()
        draw = ImageDraw.Draw(layer)
        self._disc(draw, self.center, self.center, self.radius, fill=fill,
                   outline=ring, width=self.app.px(3.2))
        for start, end, width, color in self._ticks():
            self._stroke(draw, start, end, width * self.app.scale, color)
        # Blend the halo into the static dial so the hands stay crisp.
        dial_rgb = tuple(int(fill[i:i + 2], 16) for i in (1, 3, 5))
        for radius, strength in ((6, .07), (4.6, .14), (3.5, .23)):
            glow = tuple(round(base + (light - base) * strength)
                         for base, light in zip(dial_rgb, (255, 198, 126)))
            self._disc(draw, self.center, self.center, radius * self.app.scale, fill=glow)
        self.dial_image = self._photo(layer)
        self.canvas.create_image(0, 0, image=self.dial_image, anchor="nw")

    def _hands(self, now, seconds):
        positions = []
        if now:
            minute = now.minute + (now.second / 60 if seconds else 0)
            positions = [((now.hour + minute / 60) / 12, .48), (minute / 60, .78)]
            if seconds:
                positions.append((now.second / 60, .85))
        if ImageTk:
            layer = self._dial_layer()
            draw = ImageDraw.Draw(layer)
            for (turns, length), (width, color) in zip(positions, DIAL_HANDS):
                self._stroke(draw, self._point(turns, -.10), self._point(turns, length),
                             width * self.app.scale, color)
            if now:
                for radius, color in DIAL_PIVOT:
                    self._disc(draw, self.center, self.center, radius * self.app.scale, fill=color)
            self.hand_image = self._photo(layer)
            self.canvas.itemconfigure(self.hand_item, image=self.hand_image)
        else:
            for i, hand in enumerate(self.vector_hands):
                self.canvas.itemconfigure(hand, state="normal" if i < len(positions) else "hidden")
                if i < len(positions):
                    turns, length = positions[i]
                    self.canvas.coords(hand, *self._point(turns, -.10), *self._point(turns, length))

    def _line(self, label, text, color, font=None):
        if text:
            label.configure(text=text, fg=color, font=font or self.app.f_small,
                            wraplength=safe_wraplength(text, self.app.measure,
                                                       self.app.px(CAPTION_WIDTH)))
            label.grid()
        else:
            label.configure(text="")
            label.grid_remove()

    def render(self, now, zone, offset):
        st = self.app.state
        lang = st.primary
        day = now.date() if now else None
        kind, raw = holiday_info(day, zone) if day else ("unavailable", None)
        night = is_resting(now)
        calendar_key = (zone, offset, day, kind, raw, lang, st.secondary, night)
        if calendar_key != self.last_calendar:
            name = city_name(zone, lang)
            if offset:
                relative = {-1: "yesterday", 1: "tomorrow"}.get(offset)
                suffix = t(relative, lang) if relative else t("day_offset", lang, days=f"{offset:+d}")
                name += " · " + suffix
            self.city.configure(text=name + "\u2009▾")
            if night:
                self.night.grid()
            else:
                self.night.grid_remove()
            if day:
                color = FG_SILVER
                if kind == "holiday":
                    color = COLOR_HOLIDAY
                elif kind is None and day.weekday() >= 5:
                    color = COLOR_WEEKEND
                font = self.app.f_small if lang == "zh" else (self.app.latin_family, 9)
                self.date_label.configure(text=compact_date(day, lang), fg=color, font=font)
                caption = (t("no_calendar", lang) if kind == "unavailable" else
                           holiday_line(day, zone, lang, st.secondary))
                badge_color = {"holiday": COLOR_HOLIDAY, "makeup": COLOR_MAKEUP}.get(kind, FG_DIM)
                self._line(self.badge, caption, badge_color,
                           (self.app.family, 9, "bold") if kind == "makeup" else None)
                self._line(self.eve, eve_line(day, zone, lang, st.secondary), FG_DIM)
            else:
                for label in (self.badge, self.eve):
                    self._line(label, "", FG_DIM)
                self.date_label.configure(text=t("no_zone", lang), fg=FG_DIM)
            self.last_calendar = calendar_key

        display = (now.hour if now else None, now.minute if now else None,
                   now.second if now and st.show_seconds else None,
                   st.hour24, st.show_seconds, lang)
        if display != self.last_display:
            reading = "—"
            if now:
                hour = f"{now.hour:02d}" if st.hour24 else str(now.hour % 12 or 12)
                reading = f"{hour}:{now.minute:02d}"
                if st.show_seconds:
                    reading += f":{now.second:02d}"
                if not st.hour24:
                    reading += " " + t("am" if now.hour < 12 else "pm", lang)
            self.readout.configure(text=reading)
            self._hands(now, st.show_seconds)
            self.last_display = display


class ClockApp:

    def __init__(self, root: tk.Tk):
        self.root = root
        self.cfg = load_config()                     # ★ 先读配置
        self.state = state_from_config(self.cfg)     # ★ 逐项校验后构造
        self.closing = False
        self._drag = None
        self._fit_job = None
        self._resize_job = None
        self._opacity_save_job = None
        self._placed = False
        self._city_win = None
        self.combo_city = self.combo_tz = self.combo_tz2 = None
        self._tick_job = None
        self._hotkey_job = None
        self._hotkey_prev = False
        self._hotkey_armed_at = 0.0
        self._hotkey_queue = None
        self._hotkey_watcher = None
        self._settings_win = None
        self._capturing = False          # 是否正在捕获快捷键
        self._hotkey_vks = []

        # 番茄钟
        self.pomo_remaining = 0.0
        self.pomo_running = False
        self.pomo_end_at = 0.0
        self.pomo_active = False
        self.pomo_done_until = 0.0
        self._pomo_display = None

        self._pick_fonts()
        self._build_window()
        self._build_ui()
        self.refresh()
        self._place(self.cfg.get("window"))          # ★ 恢复上次的窗口位置
        self._start_hotkey()
        self.tick()
        # ★ 首次运行时自动生成配置文件（含全部可配置项）
        try:
            if not os.path.exists(config_path()):
                self._save_config()
        except Exception:                        # noqa: BLE001
            pass

    # ---------- 字体 ----------
    def _pick_fonts(self):
        fonts = set(tkfont.families(self.root))
        self.family = next((f for f in FONT_FAMILY_CANDIDATES if f in fonts), "Arial")
        sans = [family for family in LATIN_FONTS if family in fonts]
        self.latin_family = sans[0] if sans else self.family
        self.number_family = self.latin_family
        for family in sans:
            probe = tkfont.Font(self.root, family=family, size=15)
            if len({probe.measure(digit) for digit in "0123456789"}) == 1:
                self.number_family = family
                break
        self.f_small = (self.family, 9)
        self.measure = tkfont.Font(self.root, family=self.family, size=9)
        self.scale = self.root.winfo_fpixels("1i") / 96

    def px(self, value):
        return max(1, round(value * self.scale))

    def _build_window(self):
        r = self.root
        r.withdraw()
        r.overrideredirect(True)
        r.attributes("-topmost", True)
        r.title(APP_TITLE)
        self.glass = WindowGlass(r)
        self.surface = self.glass.apply(self.state.window_opacity)
        r.configure(bg=self.surface)
        r.protocol("WM_DELETE_WINDOW", self.close)
        r.bind("<ButtonPress-1>", self._start_drag)
        r.bind("<B1-Motion>", self._on_drag)
        r.bind("<ButtonRelease-1>", self._on_drag_end)
        r.bind("<Button-3>", self._show_menu)
        r.bind("<Escape>", lambda event: self.close())
        self._style_ttk()

    def _style_ttk(self):
        """把下拉框刷成深色，否则白底在深色界面上很突兀"""
        try:
            style = ttk.Style(self.root)
            if "clam" in style.theme_names():
                style.theme_use("clam")
            style.configure("TCombobox",
                            fieldbackground=BG_TOP, background=BG_TOP,
                            foreground=FG_SILVER, arrowcolor=FG_SILVER,
                            selectbackground=BG_TOP, selectforeground=FG_SILVER,
                            borderwidth=0, relief="flat", padding=2)
            style.map("TCombobox",
                      fieldbackground=[("readonly", BG_TOP), ("active", BG_TOP),
                                       ("focus", BG_TOP)],
                      foreground=[("readonly", FG_SILVER), ("active", FG_SILVER),
                                  ("focus", FG_SILVER)],
                      background=[("active", BG_TOP), ("focus", BG_TOP)],
                      arrowcolor=[("active", COLOR_ACCENT)])
            # 下拉列表本身（Listbox）只能用 option 数据库上色
            self.root.option_add("*TCombobox*Listbox.background", BG_TOP)
            self.root.option_add("*TCombobox*Listbox.foreground", FG_SILVER)
            self.root.option_add("*TCombobox*Listbox.selectBackground", COLOR_ACCENT)
            self.root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")
            self.root.option_add("*TCombobox*Listbox.font", self.f_small)
        except Exception:                        # noqa: BLE001
            pass

    def button(self, parent, text, command, font=None):
        bg = self.surface if parent.winfo_toplevel() == self.root else BG_COLOR
        return tk.Button(parent, text=text, command=command, font=font or self.f_small,
                         bg=bg, fg=FG_SILVER, activebackground=bg,
                         activeforeground=COLOR_ACCENT, relief="flat", overrelief="flat",
                         borderwidth=0, highlightthickness=1, highlightbackground=bg,
                         highlightcolor=COLOR_ACCENT, cursor="hand2", padx=4, pady=0)

    def _build_ui(self):
        px = self.px
        self.panel = tk.Frame(self.root, bg=self.surface)
        self.panel.pack(padx=px(8), pady=(px(8), 0))
        self.panel.columnconfigure(0, minsize=px(FACE_WIDTH))
        self.faces = (ClockFace(self.panel, self), ClockFace(self.panel, self, second=True))
        for index, face in enumerate(self.faces):
            face.city.grid(row=0, column=index * 2)
            face.grid(row=1, column=index * 2, sticky="n")
        self.btn_swap = self.button(self.panel, "⇄", self.swap_zones, (self.family, 11))
        self.btn_swap.configure(fg=FG_DIM, padx=px(3))
        self.btn_swap.grid(row=0, column=1)
        self._dual = None

        footer = tk.Frame(self.root, bg=self.surface)
        footer.pack(fill="x", padx=px(7), pady=(0, px(3)))
        self.more = self.button(footer, "⋯", self._open_actions, (self.family, 11))
        self.more.configure(fg=FG_MENU_IDLE, activeforeground=FG_SILVER)
        self.more.bind("<Enter>", lambda event: self.more.configure(fg=FG_SILVER))
        self.more.bind("<Leave>", lambda event: self.more.configure(fg=FG_MENU_IDLE))
        self.more.pack(side="right", anchor="s")
        self.focus_bar = tk.Frame(footer, bg=self.surface)
        self.focus_state = tk.Label(self.focus_bar, bg=self.surface, fg=FG_DIM, font=self.f_small)
        self.focus_state.pack(side="left")
        self.lbl_pomo = tk.Label(self.focus_bar, bg=self.surface, fg=COLOR_ACCENT,
                                 font=(self.number_family, 11))
        self.lbl_pomo.pack(side="left", padx=px(5))
        self.btn_pomo = self.button(self.focus_bar, "", self.pomo_toggle)
        self.btn_pomo.pack(side="left")
        self.btn_reset = self.button(self.focus_bar, "", self.pomo_reset)
        self.btn_reset.pack(side="left")

    def _change_opacity(self, value):
        percent = int(float(value))
        self.opacity_value.configure(text=f"{percent}%")
        if percent == self.state.window_opacity:
            return
        self.state.window_opacity = percent
        surface = self.glass.apply(percent)
        if surface != self.surface:
            old, self.surface = self.surface, surface
            widgets = [self.root]
            while widgets:
                widget = widgets.pop()
                if isinstance(widget, (tk.Toplevel, tk.Menu)):
                    continue
                for option in ("bg", "activebackground", "highlightbackground"):
                    if option in widget.keys() and widget.cget(option) == old:
                        widget.configure(**{option: surface})
                widgets.extend(widget.winfo_children())
            for face in self.faces:
                face._draw_face()
            self.refresh()

        if self._opacity_save_job is not None:
            self.root.after_cancel(self._opacity_save_job)
        self._opacity_save_job = self.root.after(300, self._save_opacity)

    def _save_opacity(self):
        self._opacity_save_job = None
        self._save_config()

    def _place(self, saved=None):
        r = self.root
        r.update_idletasks()
        width, height = r.winfo_reqwidth(), r.winfo_reqheight()
        sw, sh = r.winfo_screenwidth(), r.winfo_screenheight()
        try:
            x, y = int(saved["x"]), int(saved["y"])
        except (TypeError, KeyError, ValueError, OverflowError):
            x = y = DEFAULT_WINDOW_MARGIN
        x, y = max(0, min(x, sw-width)), max(0, min(y, sh-height))
        r.geometry(f"{width}x{height}+{x}+{y}")
        r.deiconify()
        self._placed = True

    def _queue_fit(self):
        if self._placed and not self.closing and self._fit_job is None:
            self._fit_job = self.root.after_idle(self._fit_window)

    def _fit_window(self):
        self._fit_job = None
        r = self.root
        if self._resize_job is not None:
            r.after_cancel(self._resize_job)
        # Grid and pack may each need an idle pass to propagate a child's size.
        r.update_idletasks()
        target = (r.winfo_reqwidth(), r.winfo_reqheight())
        start = (r.winfo_width(), r.winfo_height())
        # A short ease-out runs only when the content changes its natural size.
        def step(frame):
            self._resize_job = None
            fraction = 1 - (1 - frame / 6) ** 2
            w, h = (round(a + (b-a)*fraction) for a, b in zip(start, target))
            x = max(0, min(r.winfo_x(), r.winfo_screenwidth()-w))
            y = max(0, min(r.winfo_y(), r.winfo_screenheight()-h))
            r.geometry(f"{w}x{h}+{x}+{y}")
            if frame < 6:
                self._resize_job = r.after(16, step, frame + 1)

        self._resize_job = None
        if start != target:
            step(1)

    def _start_drag(self, event):
        if event.widget.winfo_class() not in ("Button", "TCombobox"):
            self._drag = (event.x_root - self.root.winfo_x(),
                          event.y_root - self.root.winfo_y())

    def _on_drag(self, event):
        if self._drag is not None:
            x = max(0, event.x_root - self._drag[0])
            y = max(0, event.y_root - self._drag[1])
            self.root.geometry(f"+{x}+{y}")

    def _on_drag_end(self, event):
        if self._drag is not None:
            self._drag = None
            self._save_config()

    def _save_config(self):
        """把当前状态（含窗口位置）写回配置文件"""
        try:
            pos = (self.root.winfo_x(), self.root.winfo_y())
        except Exception:                        # noqa: BLE001
            pos = None
        try:
            self.cfg = config_from_state(self.state, pos)
            save_config(self.cfg)
        except Exception as exc:                 # noqa: BLE001
            print(f"[config] 保存异常：{exc}")

    # ---------- 置顶 / 沉底 ----------
    def toggle_pin(self):
        if self.state.pinned:
            self.sink_to_bottom()
        else:
            self.raise_to_top()

    def sink_to_bottom(self):
        self.state.pinned = False
        try:
            self.root.attributes("-topmost", False)
        except tk.TclError:
            pass
        if IS_WINDOWS:
            win_set_pos(get_hwnd(self.root), _HWND_BOTTOM,
                        _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOACTIVATE)

    def raise_to_top(self):
        self.state.pinned = True
        try:
            self.root.deiconify()
        except Exception:                        # noqa: BLE001
            pass
        try:
            self.root.attributes("-topmost", True)
        except tk.TclError:
            pass
        if IS_WINDOWS:
            win_set_pos(get_hwnd(self.root), _HWND_TOPMOST,
                        _SWP_NOMOVE | _SWP_NOSIZE | _SWP_SHOWWINDOW | _SWP_NOACTIVATE)
        try:
            self.root.lift()
        except Exception:                        # noqa: BLE001
            pass

    # ---------- 热键 ----------
    def _start_hotkey(self):
        """启动热键轮询循环，并按当前配置注册热键"""
        import queue
        self._hotkey_queue = queue.Queue()
        self._apply_hotkey()
        self._hotkey_job = self.root.after(HOTKEY_POLL_MS, self._poll_hotkey)

    def _apply_hotkey(self):
        """
        按 state.hotkey 重新注册全局热键 —— 设置面板改完立刻生效，不用重启。
        空字符串 = 不启用。
        """
        if self._hotkey_watcher is not None:
            try:
                self._hotkey_watcher.stop()
            except Exception:                    # noqa: BLE001
                pass
        self._hotkey_watcher = None
        self._hotkey_vks = []
        self._hotkey_prev = False

        spec = self.state.hotkey
        if spec and IS_WINDOWS:
            if self._hotkey_queue is None:
                import queue
                self._hotkey_queue = queue.Queue()
            self._hotkey_watcher = HotkeyWatcher(spec, self._hotkey_queue)
            self._hotkey_watcher.start()
            try:
                self._hotkey_vks = parse_hotkey(spec)
            except Exception:                    # noqa: BLE001
                self._hotkey_vks = []
        self._hotkey_armed_at = time.monotonic() + 0.4

    def _hotkey_display(self):
        """把 'ctrl+shift+t' 显示成 'Ctrl+Shift+T'"""
        spec = self.state.hotkey
        if not spec:
            return t("hotkey_off", self.state.primary)
        names = {"ctrl": "Ctrl", "shift": "Shift", "alt": "Alt", "win": "Win"}
        return "+".join(names.get(p, p.upper()) for p in spec.split("+"))

    def _begin_hotkey_capture(self, event=None):
        """点击快捷键框 → 进入"等待按键"状态"""
        self._capturing = True
        try:
            self.var_hotkey.set(t("press_keys", self.state.primary))
            self.ent_hotkey.focus_set()
        except Exception:                        # noqa: BLE001
            pass
        return "break"

    def _on_hotkey_key(self, event):
        """捕获按键组合：修饰键 + 字母/数字 → 'ctrl+shift+t'"""
        if not getattr(self, "_capturing", False):
            return "break"
        ks = event.keysym
        # 纯修饰键不构成组合，继续等
        if ks in ("Control_L", "Control_R", "Shift_L", "Shift_R",
                  "Alt_L", "Alt_R", "Win_L", "Win_R", "Super_L", "Super_R",
                  "Caps_Lock", "Num_Lock"):
            return "break"
        # Esc 放弃
        if ks == "Escape":
            self._capturing = False
            self.var_hotkey.set(self._hotkey_display())
            return "break"
        # Backspace/Delete 清空 = 不启用
        if ks in ("BackSpace", "Delete"):
            self._capturing = False
            self.state.hotkey = ""
            self.var_hotkey.set(self._hotkey_display())
            self._apply_hotkey()
            self._save_config()
            return "break"

        st = event.state
        mods = []
        if st & 0x0004:
            mods.append("ctrl")
        if st & 0x0001:
            mods.append("shift")
        if st & 0x0008 or st & 0x20000:
            mods.append("alt")
        key = ks.lower()
        if len(key) != 1 or not key.isalnum():
            return "break"
        if not mods:
            self.var_hotkey.set(t("need_modifier", self.state.primary))
            return "break"

        self.state.hotkey = normalize_hotkey("+".join(mods + [key])) or ""
        self._capturing = False
        self.var_hotkey.set(self._hotkey_display())
        self._apply_hotkey()                     # ★ 立刻生效
        self._save_config()
        return "break"

    def _poll_hotkey(self):
        if self.closing:
            return
        try:
            while True:
                try:
                    self._hotkey_queue.get_nowait()
                except Exception:                # noqa: BLE001  queue.Empty
                    break
                self.toggle_pin()

            w = self._hotkey_watcher
            if (w is not None and not w.ok
                    and time.monotonic() >= self._hotkey_armed_at
                    and self._hotkey_vks):
                held = all(key_state(vk) & 0x8000 for vk in self._hotkey_vks)
                if held and not self._hotkey_prev:
                    self.toggle_pin()
                self._hotkey_prev = held
        except Exception:                        # noqa: BLE001
            pass
        try:
            self._hotkey_job = self.root.after(HOTKEY_POLL_MS, self._poll_hotkey)
        except Exception:                        # noqa: BLE001
            pass

    # ======================================================================
    #  11. 刷新链路（单一定时器，切时区不重启循环）
    # ======================================================================
    def tick(self):
        if self.closing:
            return
        try:
            self.refresh()
        except Exception as exc:                 # noqa: BLE001
            # 任何渲染异常都不能让时钟停摆
            print("[refresh error]", exc)
        self._tick_job = self.root.after(CLOCK_TICK_MS, self.tick)

    def refresh(self):
        st = self.state
        instant = datetime.now(timezone.utc)
        zone = st.zone()
        primary = instant.astimezone(zone) if zone else None
        self.faces[0].render(primary, st.tz, 0)
        dual = bool(st.tz2)
        if dual != self._dual:
            for widget in (self.faces[1], self.faces[1].city, self.btn_swap):
                if dual:
                    widget.grid()
                else:
                    widget.grid_remove()
            self.panel.columnconfigure(2, minsize=self.px(FACE_WIDTH) if dual else 0)
            self._dual = dual
        if dual:
            zone2 = st.zone(second=True)
            second = instant.astimezone(zone2) if zone2 else None
            offset = (second.date() - primary.date()).days if primary and second else 0
            self.faces[1].render(second, st.tz2, offset)
        self._refresh_pomo()
        # Let Tk finish calculating geometry before reading requested sizes.
        layout = (dual, self.faces[0].last_calendar,
                  self.faces[1].last_calendar if dual else None,
                  st.hour24, st.show_seconds, self.pomo_active, bool(self.pomo_done_until))
        if layout != getattr(self, "_last_layout", None):
            self._last_layout = layout
            self._queue_fit()

    def _refresh_pomo(self):
        now = time.monotonic()
        if self.pomo_running:
            self.pomo_remaining = max(0, self.pomo_end_at - now)
            if self.pomo_remaining == 0:
                self.pomo_running = self.pomo_active = False
                self.pomo_remaining = self.state.work_minutes * 60
                self.pomo_done_until = now + 4
                if HAS_WINSOUND:
                    try:
                        winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
                    except RuntimeError:
                        self.root.bell()
                else:
                    self.root.bell()
        if self.pomo_done_until and now >= self.pomo_done_until:
            self.pomo_done_until = 0
        total = math.ceil(self.pomo_remaining)
        display = (self.pomo_active, self.pomo_running, bool(self.pomo_done_until),
                   total, self.state.primary)
        if display == self._pomo_display:
            return
        self._pomo_display = display
        lang = self.state.primary
        if self.pomo_active or self.pomo_done_until:
            self.focus_bar.pack(side="left", padx=self.px(3), pady=self.px(6))
            key = "pomo_done" if self.pomo_done_until else (
                  "pomo_running" if self.pomo_running else "paused")
            self.focus_state.configure(text=t(key, lang))
            mm, ss = divmod(total, 60)
            self.lbl_pomo.configure(text="" if self.pomo_done_until else f"{mm:02d}:{ss:02d}")
            self.btn_pomo.configure(text=t("pause" if self.pomo_running else "start", lang))
            self.btn_reset.configure(text=t("reset", lang))
        else:
            self.focus_bar.pack_forget()

    def pomo_toggle(self):
        now = time.monotonic()
        if self.pomo_running:
            self.pomo_remaining = max(0, self.pomo_end_at - now)
        else:
            if not self.pomo_active or self.pomo_remaining <= 0:
                self.pomo_remaining = self.state.work_minutes * 60
            self.pomo_end_at = now + self.pomo_remaining
        self.pomo_running = not self.pomo_running
        self.pomo_active = True
        self.pomo_done_until = 0
        self.refresh()
        self._queue_fit()

    def pomo_reset(self):
        self.pomo_running = self.pomo_active = False
        self.pomo_done_until = 0
        self.pomo_remaining = self.state.work_minutes * 60
        self.refresh()

    def open_settings(self):
        if self._settings_win is not None:
            self._settings_win.lift()
            return
        win = self._settings_win = tk.Toplevel(self.root)
        win.configure(bg=BG_COLOR)
        win.attributes("-topmost", True)
        win.resizable(False, False)
        win.protocol("WM_DELETE_WINDOW", self._close_settings)
        win.bind("<Escape>", lambda event: self._close_settings())
        self.setting_text = {}
        pad = dict(padx=self.px(10), pady=self.px(4))
        st = self.state

        def field(key, widget, row):
            caption = tk.Label(win, font=self.f_small, fg=FG_SILVER, bg=BG_COLOR)
            caption.grid(row=row, column=0, sticky="w", **pad)
            self.setting_text[key] = caption
            widget.grid(row=row, column=1, sticky="ew", **pad)

        languages = [LANGUAGE_DICT[lang]["name"] for lang in LANGUAGES]
        self.combo_primary = ttk.Combobox(win, state="readonly", values=languages, font=self.f_small)
        self.combo_secondary = ttk.Combobox(win, state="readonly", font=self.f_small)
        field("primary", self.combo_primary, 0)
        field("secondary", self.combo_secondary, 1)
        self.combo_primary.bind("<<ComboboxSelected>>", lambda event:
                                self._set_lang(primary=LANGUAGES[self.combo_primary.current()]))
        self.combo_secondary.bind("<<ComboboxSelected>>", lambda event:
                                  self._set_lang(secondary=([None] + LANGUAGES)[self.combo_secondary.current()]))
        self.combo_tz = self._make_tz_picker(win)
        self.combo_tz2 = self._make_tz_picker(win, second=True)
        field("timezone", self.combo_tz, 2)
        field("timezone2", self.combo_tz2, 3)

        self.var_h24 = tk.BooleanVar(win, value=st.hour24)
        self.var_seconds = tk.BooleanVar(win, value=st.show_seconds)
        for row, (key, variable) in enumerate((("hour24", self.var_h24),
                                               ("show_seconds", self.var_seconds)), 4):
            check = tk.Checkbutton(win, variable=variable, command=self._change_clock_format,
                                   bg=BG_COLOR, fg=FG_SILVER, selectcolor=BG_TOP,
                                   activebackground=BG_COLOR, activeforeground=FG_SILVER,
                                   font=self.f_small)
            check.grid(row=row, column=0, columnspan=2, sticky="w", **pad)
            self.setting_text[key] = check

        opacity_box = tk.Frame(win, bg=BG_COLOR)
        self.opacity_value = tk.Label(opacity_box, width=5, anchor="e", bg=BG_COLOR,
                                      fg=FG_SILVER, font=(self.number_family, 9),
                                      text=f"{st.window_opacity}%")
        self.opacity_value.pack(side="right")
        self.var_opacity = tk.IntVar(win, value=st.window_opacity)
        self.opacity_scale = tk.Scale(opacity_box, from_=MIN_OPACITY, to=MAX_OPACITY,
                                      variable=self.var_opacity, orient="horizontal", showvalue=False,
                                      command=self._change_opacity, bg=BG_COLOR, fg=FG_SILVER,
                                      activebackground=COLOR_ACCENT, troughcolor=BG_TOP,
                                      highlightbackground=BG_COLOR, highlightcolor=COLOR_ACCENT,
                                      borderwidth=1, sliderrelief="flat", length=self.px(112))
        self.opacity_scale.pack(side="left", fill="x", expand=True)
        field("window_opacity", opacity_box, 6)

        self.var_work = tk.StringVar(win, value=str(st.work_minutes))
        spin = tk.Spinbox(win, from_=1, to=180, textvariable=self.var_work, width=6,
                          font=self.f_small,
                          command=self._on_work_minutes, bg=BG_TOP, fg=FG_SILVER,
                          insertbackground=FG_SILVER, relief="flat")
        field("work_minutes", spin, 7)
        spin.bind("<FocusOut>", lambda event: self._on_work_minutes())
        spin.bind("<Return>", lambda event: self._on_work_minutes())

        self.var_hotkey = tk.StringVar(win)
        self.ent_hotkey = tk.Entry(win, textvariable=self.var_hotkey, state="readonly",
                                   font=self.f_small,
                                   relief="flat", readonlybackground=BG_TOP,
                                   fg=FG_SILVER, justify="center", cursor="hand2")
        field("hotkey", self.ent_hotkey, 8)
        self.ent_hotkey.bind("<Button-1>", self._begin_hotkey_capture)
        self.ent_hotkey.bind("<KeyPress>", self._on_hotkey_key)
        close = self.button(win, "", self._close_settings)
        close.grid(row=9, column=0, columnspan=2, pady=self.px(7))
        self.setting_text["close"] = close
        self._sync_settings_text()
        self._sync_tz_widgets()
        win.update_idletasks()
        x = self.root.winfo_x() - win.winfo_reqwidth() - self.px(8)
        if x < 0:
            x = self.root.winfo_x() + self.root.winfo_width() + self.px(8)
        self._position_popup(win, x, self.root.winfo_y())

    def _sync_settings_text(self):
        if self._settings_win is None:
            return
        lang = self.state.primary
        self._settings_win.title(t("settings", lang))
        for key, widget in self.setting_text.items():
            widget.configure(text=t(key, lang))
        self.combo_primary.current(LANGUAGES.index(lang))
        self.combo_secondary.configure(values=[t("none", lang)] +
                                       [LANGUAGE_DICT[code]["name"] for code in LANGUAGES])
        secondary = self.state.secondary
        self.combo_secondary.current(1 + LANGUAGES.index(secondary) if secondary else 0)
        self.var_hotkey.set(t("press_keys", lang) if self._capturing else self._hotkey_display())

    def _close_settings(self):
        if self._settings_win is not None:
            self._on_work_minutes()
            self._settings_win.destroy()
        self._settings_win = None
        self.combo_tz = self.combo_tz2 = None
        self._capturing = False

    def _set_lang(self, primary=None, secondary="__unset__"):
        if primary:
            self.state.primary = primary
        if secondary != "__unset__":
            self.state.secondary = secondary
        self._sync_settings_text()
        self._sync_tz_widgets()
        self.refresh()
        self._save_config()

    def _change_clock_format(self):
        self.state.hour24 = self.var_h24.get()
        self.state.show_seconds = self.var_seconds.get()
        self.refresh()
        self._save_config()

    def _on_work_minutes(self):
        try:
            v = int(self.var_work.get())
        except ValueError:
            self.var_work.set(str(self.state.work_minutes))
            return
        v = max(1, min(180, v))
        self.var_work.set(str(v))
        if v == self.state.work_minutes:
            return
        self.state.work_minutes = v
        if not self.pomo_active:
            self.pomo_reset()
        self._save_config()

    # ---- 可搜索时区下拉框 ----
    def _make_tz_picker(self, parent, second=False, popup=False):
        combo = ttk.Combobox(parent, width=28, font=self.f_small)
        zones = self.zones
        def current():
            return self.state.tz2 if second else self.state.tz

        def options():
            typed = combo.get().strip().casefold()
            none = t("none", self.state.primary)
            if typed in ("", (current() or "").casefold(), none.casefold()):
                matches = zones
            else:
                matches = [z for z in zones if typed in z.replace("_", " ").casefold()
                           or typed in z.casefold() or typed in city_name(z, self.state.primary).casefold()]
            return ([none] if second else []) + list(matches)

        def update_options(event=None):
            combo.configure(values=options())

        def commit(event=None):
            value = combo.get().strip()
            none = t("none", self.state.primary)
            if second and value == none:
                value = None
            elif value not in zones:
                matches = [z for z in options() if z != none]
                if not value or not matches:
                    return "break"
                value = matches[0]
            if second:
                self.state.tz2 = value
            else:
                self.state.tz = value
            self._sync_tz_widgets()
            self.refresh()
            self._save_config()
            if popup:
                self.root.after_idle(self._close_city_picker)
            return "break"

        def escape(event):
            if popup:
                self._close_city_picker()
            else:
                combo.set(current() or t("none", self.state.primary))
                update_options()
            return "break"

        combo.set(current() or t("none", self.state.primary))
        update_options()
        combo.configure(postcommand=update_options)
        combo.bind("<FocusIn>", lambda event: combo.selection_range(0, "end"))
        combo.bind("<KeyRelease>", update_options)
        combo.bind("<<ComboboxSelected>>", commit)
        combo.bind("<Return>", commit)
        combo.bind("<KP_Enter>", commit)
        combo.bind("<Escape>", escape)
        return combo

    @property
    def zones(self):
        if not hasattr(self, "_zones"):
            self._zones = tuple(sorted(available_timezones()))
        return self._zones

    def _position_popup(self, win, x, y):
        win.update_idletasks()
        x = max(0, min(x, win.winfo_screenwidth() - win.winfo_reqwidth()))
        y = max(0, min(y, win.winfo_screenheight() - win.winfo_reqheight() - self.px(30)))
        win.geometry(f"+{x}+{y}")

    def open_city_picker(self, second=False):
        self._close_city_picker()
        win = self._city_win = tk.Toplevel(self.root)
        self._city_second = second
        win.configure(bg=BG_COLOR)
        win.resizable(False, False)
        win.attributes("-topmost", True)
        win.protocol("WM_DELETE_WINDOW", self._close_city_picker)
        win.bind("<Escape>", lambda event: self._close_city_picker())
        self.combo_city = self._make_tz_picker(win, second=second, popup=True)
        self.combo_city.pack(padx=self.px(8), pady=self.px(8))
        self._sync_tz_widgets()
        city = self.faces[int(second)].city
        self._position_popup(win, city.winfo_rootx(), city.winfo_rooty() + city.winfo_height())
        self.combo_city.focus_force()
        self.combo_city.selection_range(0, "end")

    def _close_city_picker(self):
        if self._city_win is not None:
            self._city_win.destroy()
        self._city_win = self.combo_city = None

    # ---------- 右键菜单 ----------
    def _make_menu(self):
        """
        每次都重新构建：这样语言 / 快捷键 / 置顶状态改了，菜单立刻同步。
        返回 tk.Menu（供 _show_menu 和测试使用）。
        """
        p = self.state.primary
        m = tk.Menu(self.root, tearoff=0, bg=BG_TOP, fg=FG_SILVER, font=self.f_small,
                    activebackground="#394353", activeforeground=FG_SILVER)
        focus_action = "focus_start"
        if self.pomo_active:
            focus_action = "pause" if self.pomo_running else "start"
        m.add_command(label=t(focus_action, p), command=self.pomo_toggle)
        m.add_separator()
        m.add_command(label=t("menu_refresh", p),
                      command=self.refresh)
        m.add_command(label=t("menu_settings", p),
                      command=self.open_settings)
        m.add_separator()
        # 置顶/沉底二选一，并在括号里显示当前快捷键
        hk = self._hotkey_display()
        if self.state.pinned:
            label = "%s (%s)" % (t("menu_sink", p), hk)
            m.add_command(label=label, command=self.sink_to_bottom)
        else:
            label = "%s (%s)" % (t("menu_raise", p), hk)
            m.add_command(label=label, command=self.raise_to_top)
        m.add_separator()
        m.add_command(label=t("menu_quit", p), command=self.close)
        return m

    def _open_actions(self):
        self._popup_menu(self.more.winfo_rootx(), self.more.winfo_rooty() + self.more.winfo_height())

    def _show_menu(self, event):
        self._popup_menu(event.x_root, event.y_root)

    def _popup_menu(self, x, y):
        previous = getattr(self, "_action_menu", None)
        if previous is not None:
            previous.destroy()
        menu = self._action_menu = self._make_menu()
        try:
            menu.tk_popup(x, y)
        finally:
            if not self.closing:
                menu.grab_release()

    def swap_zones(self):
        """一键交换两地，立即同步编辑器并保存。"""
        st = self.state
        if not st.tz2:
            return                               # 没有第二时区，点了没意义
        st.tz, st.tz2 = st.tz2, st.tz
        self._sync_tz_widgets()
        self.refresh()
        self._save_config()

    def _sync_tz_widgets(self):
        hidden = t("none", self.state.primary)
        pickers = [(self.combo_tz, self.state.tz), (self.combo_tz2, self.state.tz2)]
        if self._city_win is not None:
            self._city_win.title(t("search_tz", self.state.primary))
            pickers.append((self.combo_city, self.state.tz2 if self._city_second else self.state.tz))
        for combo, value in pickers:
            if combo is not None:
                combo.set(value or hidden)
                combo.tk.call(combo.cget("postcommand"))

    # ======================================================================
    #  14. 退出
    # ======================================================================
    def close(self):
        if self.closing:
            return
        self.closing = True
        self._save_config()              # ★ 退出前保存最后一次状态
        for job in (self._tick_job, self._hotkey_job, self._fit_job, self._resize_job,
                    self._opacity_save_job):
            if job:
                try:
                    self.root.after_cancel(job)
                except Exception:                # noqa: BLE001
                    pass
        self._tick_job = self._hotkey_job = None
        try:
            if self._hotkey_watcher:
                self._hotkey_watcher.stop()
        except Exception:                        # noqa: BLE001
            pass
        self._close_city_picker()
        self._close_settings()
        try:
            self.root.destroy()
        except Exception:                        # noqa: BLE001
            pass


# ===========================================================================
#  15. 入口
# ===========================================================================
def enable_dpi_awareness():
    """Set native-pixel drawing before Tk creates its first window."""
    if IS_WINDOWS:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            ctypes.windll.user32.SetProcessDPIAware()


def main():
    enable_dpi_awareness()
    root = tk.Tk()
    ClockApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        pass
