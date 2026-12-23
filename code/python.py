# -*- coding: utf-8 -*-
from typing import Any, List
import json
import re
import traceback

from java import jclass
from java.util import ArrayList, Locale
from java.lang import Boolean, Class, Object

from org.telegram.tgnet import TLRPC
from org.telegram.messenger import AndroidUtilities
from org.telegram.ui.ActionBar import Theme
from org.telegram.ui.Components import TextStyleSpan, QuoteSpan

from base_plugin import BasePlugin, MethodHook
from android_utils import run_on_ui_thread, OnClickListener
from client_utils import get_last_fragment
from hook_utils import find_class, get_private_field, set_private_field
from ui.settings import Divider, Header, Selector, Switch, Text
from ui.alert import AlertDialogBuilder
from ui.bulletin import BulletinHelper

__id__ = "fast_answers"
__name__ = "Fast Answers"
__description__ = ("Fast answers for chats: start typing a message and a panel with ready "
                   "answers appears above the keyboard.\n\n"
                   "Быстрые ответы в чате: начните писать сообщение — над клавиатурой "
                   "появится панель с готовыми ответами.")
__author__ = "@itNotMax - @MaxExteraPlugins"
__version__ = "1.1.2"
__icon__ = "MaxExteraPluginsStickers/28"
__min_version__ = "12.10.6"
__app_version__ = ">=12.1.1"
__sdk_version__ = ">=1.4.3.3"

ENTRIES_KEY = "entries"
TEXT_SEARCH_KEY = "search_by_text"
MIN_LEN_KEY = "min_query_len"
SEND_KEY = "send_on_tap"
ID_PREFIX = "fa_answers:"
MAX_QUERY_LEN = 64

STYLE_BOLD = 1
STYLE_ITALIC = 2
STYLE_MONO = 4
STYLE_STRIKE = 8
STYLE_UNDERLINE = 16

SPAN_EXCLUSIVE = 33

_wrapped_containers = set()

try:
    from extera_utils.classes import Base, java_subclass, joverride, jfield
except Exception:
    pass


def _activity():
    try:
        f = get_last_fragment()
        if f is not None:
            return f.getParentActivity()
    except Exception:
        pass
    return None


# ------------------------------------------------------------------
# Material Design 3 (Material You) pure-Python UI helpers
# Supports Android 12+ Dynamic Color with tonal M3 Light/Dark fallback
# ------------------------------------------------------------------

def _m3_i32(val):
    v = int(val) & 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def _m3_with_alpha(color_int, alpha_byte):
    return _m3_i32(((int(alpha_byte) & 0xFF) << 24) | (int(color_int) & 0x00FFFFFF))


def _m3_blend(c1, c2, ratio):
    c1 = int(c1) & 0xFFFFFFFF
    c2 = int(c2) & 0xFFFFFFFF
    inv = 1.0 - float(ratio)
    r1, g1, b1 = (c1 >> 16) & 0xFF, (c1 >> 8) & 0xFF, c1 & 0xFF
    r2, g2, b2 = (c2 >> 16) & 0xFF, (c2 >> 8) & 0xFF, c2 & 0xFF
    r = max(0, min(255, int(r1 * inv + r2 * ratio)))
    g = max(0, min(255, int(g1 * inv + g2 * ratio)))
    b = max(0, min(255, int(b1 * inv + b2 * ratio)))
    return _m3_i32(0xFF000000 | (r << 16) | (g << 8) | b)


class _M3Palette:
    @staticmethod
    def _sys_color(ctx, name, fallback):
        try:
            Build = jclass("android.os.Build")
            if ctx is not None and int(Build.VERSION.SDK_INT) >= 31:
                res_id = int(ctx.getResources().getIdentifier(name, "color", "android"))
                if res_id != 0:
                    return _m3_i32(ctx.getColor(res_id))
        except Exception:
            pass
        return _m3_i32(fallback)

    @classmethod
    def resolve(cls, ctx=None):
        is_dark = False
        try:
            is_dark = bool(Theme.isCurrentThemeDark())
        except Exception:
            pass
        return cls(ctx, is_dark)

    def __init__(self, ctx, is_dark):
        self.dark = bool(is_dark)
        if self.dark:
            n900 = self._sys_color(ctx, "system_neutral1_900", 0xFF191C20)
            n800 = self._sys_color(ctx, "system_neutral1_800", 0xFF2E3135)
            n1000 = self._sys_color(ctx, "system_neutral1_1000", 0xFF0C0E12)
            n100 = self._sys_color(ctx, "system_neutral1_100", 0xFFE2E2E9)
            nv200 = self._sys_color(ctx, "system_neutral2_200", 0xFFC4C6D0)
            nv400 = self._sys_color(ctx, "system_neutral2_400", 0xFF8E9099)
            nv700 = self._sys_color(ctx, "system_neutral2_700", 0xFF44474F)

            self.surface = _m3_blend(n900, n1000, 0.55)
            self.surfaceContainerLow = _m3_blend(n900, n1000, 0.25)
            self.surfaceContainer = n900
            self.surfaceContainerHigh = _m3_blend(n900, n800, 0.45)
            self.surfaceContainerHighest = _m3_blend(n900, n800, 0.85)

            self.primary = self._sys_color(ctx, "system_accent1_200", 0xFFB0C6FF)
            self.onPrimary = self._sys_color(ctx, "system_accent1_800", 0xFF002D6E)
            self.primaryContainer = self._sys_color(ctx, "system_accent1_700", 0xFF28437F)
            self.onPrimaryContainer = self._sys_color(ctx, "system_accent1_100", 0xFFD9E2FF)

            self.secondaryContainer = self._sys_color(ctx, "system_accent2_700", 0xFF3E4759)
            self.onSecondaryContainer = self._sys_color(ctx, "system_accent2_100", 0xFFDAE2F9)

            self.onSurface = n100
            self.onSurfaceVariant = nv200
            self.outline = nv400
            self.outlineVariant = nv700

            self.errorFg = _m3_i32(0xFFFF8982)
            self.errorBg = _m3_i32(0x33EF4444)
        else:
            n10 = self._sys_color(ctx, "system_neutral1_10", 0xFFFBFBFF)
            n50 = self._sys_color(ctx, "system_neutral1_50", 0xFFF0F1F8)
            n100 = self._sys_color(ctx, "system_neutral1_100", 0xFFE3E5EE)
            n900 = self._sys_color(ctx, "system_neutral1_900", 0xFF1A1B20)
            nv700 = self._sys_color(ctx, "system_neutral2_700", 0xFF45464F)
            nv500 = self._sys_color(ctx, "system_neutral2_500", 0xFF757780)
            nv200 = self._sys_color(ctx, "system_neutral2_200", 0xFFC5C6D0)

            self.surface = _m3_blend(n10, n50, 0.25)
            self.surfaceContainerLow = _m3_blend(n10, n50, 0.55)
            self.surfaceContainer = n50
            self.surfaceContainerHigh = _m3_blend(n50, n100, 0.50)
            self.surfaceContainerHighest = n100

            self.primary = self._sys_color(ctx, "system_accent1_600", 0xFF3E5AA9)
            self.onPrimary = _m3_i32(0xFFFFFFFF)
            self.primaryContainer = self._sys_color(ctx, "system_accent1_100", 0xFFD9E2FF)
            self.onPrimaryContainer = self._sys_color(ctx, "system_accent1_900", 0xFF001945)

            self.secondaryContainer = self._sys_color(ctx, "system_accent2_100", 0xFFDAE2F9)
            self.onSecondaryContainer = self._sys_color(ctx, "system_accent2_900", 0xFF131C2B)

            self.onSurface = n900
            self.onSurfaceVariant = nv700
            self.outline = nv500
            self.outlineVariant = nv200

            self.errorFg = _m3_i32(0xFFB3261E)
            self.errorBg = _m3_i32(0x22DC2626)

        self.rippleOnSurface = _m3_with_alpha(self.onSurface, 0x1A)
        self.rippleOnPrimary = _m3_with_alpha(self.onPrimary, 0x26)
        self.rippleOnContainer = _m3_with_alpha(self.onPrimaryContainer, 0x1F)


def _m3_shape(bg_color, top_dp, bot_dp=None, stroke_color=0):
    if bot_dp is None:
        bot_dp = top_dp
    GradientDrawable = jclass("android.graphics.drawable.GradientDrawable")
    t_r = float(AndroidUtilities.dp(float(top_dp)))
    b_r = float(AndroidUtilities.dp(float(bot_dp)))
    gd = GradientDrawable()
    gd.setColor(_m3_i32(bg_color))
    gd.setCornerRadii([t_r, t_r, t_r, t_r, b_r, b_r, b_r, b_r])
    if stroke_color:
        gd.setStroke(AndroidUtilities.dp(1), _m3_i32(stroke_color))
    return gd


def _m3_ripple(bg_color, ripple_color, top_dp, bot_dp=None, stroke_color=0):
    if bot_dp is None:
        bot_dp = top_dp
    try:
        RippleDrawable = jclass("android.graphics.drawable.RippleDrawable")
        ColorStateList = jclass("android.content.res.ColorStateList")
        content = _m3_shape(bg_color, top_dp, bot_dp, stroke_color)
        mask = _m3_shape(0xFFFFFFFF, top_dp, bot_dp, 0)
        return RippleDrawable(ColorStateList.valueOf(_m3_i32(ripple_color)), content, mask)
    except Exception:
        return _m3_shape(bg_color, top_dp, bot_dp, stroke_color)


def _m3_haptic(view):
    try:
        if view is not None:
            HFC = jclass("android.view.HapticFeedbackConstants")
            view.performHapticFeedback(HFC.KEYBOARD_TAP)
    except Exception:
        pass


def _m3_nav_bottom():
    try:
        return int(AndroidUtilities.navigationBarHeight)
    except Exception:
        return 0


def _m3_status_top():
    try:
        return int(AndroidUtilities.statusBarHeight)
    except Exception:
        return 0


def _m3_style_input(edit_text, pal):
    try:
        edit_text.setTextColor(pal.onSurface)
        edit_text.setHintTextColor(pal.onSurfaceVariant)
        edit_text.setBackground(_m3_shape(pal.surfaceContainerHigh, 12, 12, pal.outlineVariant))
        edit_text.setPadding(
            AndroidUtilities.dp(14),
            AndroidUtilities.dp(12),
            AndroidUtilities.dp(14),
            AndroidUtilities.dp(12),
        )
    except Exception:
        pass


def _m3_capsule_btn(ctx, label, bg_color, fg_color, ripple_color,
                    stroke_color=0, pad_h=18, pad_v=10, text_size=14.0, bold=True):
    from android.widget import TextView
    from android.view import Gravity
    btn = TextView(ctx)
    btn.setText(label)
    try:
        btn.setAllCaps(False)
    except Exception:
        pass
    btn.setTextSize(float(text_size))
    btn.setTextColor(_m3_i32(fg_color))
    if bold:
        btn.setTypeface(AndroidUtilities.bold())
    btn.setGravity(Gravity.CENTER)
    btn.setPadding(
        AndroidUtilities.dp(pad_h), AndroidUtilities.dp(pad_v),
        AndroidUtilities.dp(pad_h), AndroidUtilities.dp(pad_v),
    )
    btn.setBackground(_m3_ripple(bg_color, ripple_color, 999, 999, stroke_color))
    btn.setClickable(True)
    btn.setFocusable(True)
    return btn


def _m3_build_dialog(activity, card_view):
    from android.app import Dialog
    from android.view import Gravity, Window, WindowManager
    from android.graphics.drawable import ColorDrawable
    from android.widget import FrameLayout

    dlg = Dialog(activity)
    try:
        dlg.requestWindowFeature(Window.FEATURE_NO_TITLE)
    except Exception:
        pass

    wrapper = FrameLayout(activity)
    m = AndroidUtilities.dp(16)
    wrapper.setPadding(m, m, m, m)
    lp_card = FrameLayout.LayoutParams(-1, -2)
    lp_card.gravity = Gravity.CENTER
    wrapper.addView(card_view, lp_card)
    dlg.setContentView(wrapper)

    try:
        w = dlg.getWindow()
        if w is not None:
            w.setBackgroundDrawable(ColorDrawable(0))
            wlp = w.getAttributes()
            wlp.width = WindowManager.LayoutParams.MATCH_PARENT
            wlp.height = WindowManager.LayoutParams.WRAP_CONTENT
            wlp.gravity = Gravity.CENTER
            w.setAttributes(wlp)
            try:
                w.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE)
            except Exception:
                pass
    except Exception:
        pass
    return dlg


def _make_wrapped_click_listener(plugin, container, original):
    from java import dynamic_proxy
    from org.telegram.ui.Components import RecyclerListView
    class _WrappedClickListener(dynamic_proxy(RecyclerListView.OnItemClickListener)):

        def __init__(self, plugin, container, original):
            super().__init__()
            self._plugin = plugin
            self._container = container
            self._original = original

        def onItemClick(self, view, position):
            plugin = self._plugin
            try:
                if not plugin.active:
                    self._call_original(view, position)
                    return
                container = self._container
                adapter = container.getAdapter()
                if adapter is None:
                    self._call_original(view, position)
                    return
                item = adapter.getItem(position)
                if item is None:
                    self._call_original(view, position)
                    return
                from org.telegram.tgnet import TLRPC
                if isinstance(item, TLRPC.TL_botInlineResult):
                    res_id = str(item.id) if item.id is not None else ""
                    if res_id.startswith(ID_PREFIX):
                        payload = plugin.pop_answer(res_id)
                        if payload:
                            answer = payload.get("a") or ""
                            if answer:
                                fragment = get_last_fragment()
                                if fragment is not None:
                                    ev = get_private_field(fragment, "chatActivityEnterView")
                                    if ev is not None:
                                        ev.setFieldText(answer)
                                        plugin.apply_styles_to_input(ev, payload)
                                        plugin.log("fast_answers: wrapped click: intercepted, answer_len=" + str(len(answer)))
                                        try:
                                            from android.view import View
                                            container.setVisibility(View.GONE)
                                        except Exception:
                                            pass
                                        return
                self._call_original(view, position)
            except Exception as e:
                plugin.log("fast_answers: wrapped click error: " + repr(e))
                self._call_original(view, position)

        def _call_original(self, view, position):
            if self._original is not None:
                try:
                    self._original.onItemClick(view, position)
                except Exception:
                    pass
    return _WrappedClickListener(plugin, container, original)


class _SearchHook(MethodHook):

    def __init__(self, plugin):
        MethodHook.__init__(self)
        self._plugin = plugin

    def before_hooked_method(self, param):
        plugin = self._plugin
        try:
            if not plugin.active:
                return
            if not param.args or param.args[0] is None:
                return
            text = str(param.args[0])
            if not text.strip():
                return
            answers = plugin.find_answers(text)
            if not answers:
                return
            plugin.inject_answers(answers, param.thisObject)
            param.setResult(None)
        except Exception as e:
            plugin.log("fast_answers: search hook error: " + repr(e))


class _SendHook(MethodHook):

    def __init__(self, plugin):
        MethodHook.__init__(self)
        self._plugin = plugin

    def before_hooked_method(self, param):
        plugin = self._plugin
        try:
            plugin.log("fast_answers: _SendHook entered, args=" + repr(param.args))
            if not param.args or param.args[0] is None:
                plugin.log("fast_answers: _SendHook: no args or null result")
                return
            result = param.args[0]
            res_id = str(result.id) if result.id is not None else ""
            plugin.log("fast_answers: _SendHook: res_id=" + res_id)
            if not res_id.startswith(ID_PREFIX):
                return
            payload = plugin.pop_answer(res_id)
            if not payload:
                plugin.log("fast_answers: _SendHook: no payload for " + res_id)
                return
            answer = payload.get("a") or ""
            if not answer:
                return
            param.setResult(None)
            plugin.log("fast_answers: _SendHook: setting text, answer_len=" + str(len(answer)))
            chat_activity = param.thisObject
            if chat_activity is None:
                return
            try:
                ev = get_private_field(chat_activity, "chatActivityEnterView")
                plugin.log("fast_answers: _SendHook: chatActivityEnterView is None=" + str(ev is None))
                if ev is not None:
                    ev.setFieldText(answer)
                    plugin.apply_styles_to_input(ev, payload)
                    if plugin.get_setting(SEND_KEY, False):
                        plugin.send_now(chat_activity, ev)
            except Exception as ex:
                plugin.log("fast_answers: _SendHook enterView error: " + repr(ex))
            try:
                from android.view import View
                container = get_private_field(chat_activity, "mentionContainer")
                if container is not None:
                    container.setVisibility(View.GONE)
            except Exception:
                pass
        except Exception as e:
            plugin.log("fast_answers: send hook error: " + repr(e))


class _UpdateVisibilityHook(MethodHook):

    def __init__(self, plugin):
        MethodHook.__init__(self)
        self._plugin = plugin

    def before_hooked_method(self, param):
        plugin = self._plugin
        try:
            if not plugin.active:
                return
            bl = param.args[0] if param.args else False
            if not bl:
                return
            container = param.thisObject
            if container is None:
                return
            from java.lang import System as JSystem
            cid = int(JSystem.identityHashCode(container))
            if cid in _wrapped_containers:
                return
            list_view = get_private_field(container, "listView")
            if list_view is None:
                return
            current_listener = get_private_field(container, "mentionsOnItemClickListener")
            if current_listener is None:
                return
            wrapped = _make_wrapped_click_listener(plugin, container, current_listener)
            list_view.setOnItemClickListener(wrapped)
            _wrapped_containers.add(cid)
            plugin.log("fast_answers: updateVisibility hook: wrapped click listener, container_id=" + str(cid))
        except Exception as e:
            plugin.log("fast_answers: updateVisibility hook error: " + repr(e))



# ============================================================
# MaxExteraPlugins Shared Author & Channel Subscription Module
# ============================================================
class AuthorChannelHelper:
    CONFIG_URL = "https://raw.githubusercontent.com/MaxExteraPlugins/config/main/links.json"
    GLOBAL_PREFS_NAME = "max_extera_plugins_global"
    HINT_TAG = "mep_sub_hint_cell"

    DEFAULT_LINKS = {
        "channel_username": "MaxExteraPlugins",
        "channel_url": "https://t.me/MaxExteraPlugins",
        "header": {"ru": "MaxExteraPlugins", "en": "MaxExteraPlugins"},
        "buttons": [
            {"title": {"ru": "Канал автора", "en": "Author's Channel"}, "icon": "msg_channel", "url": "https://t.me/MaxExteraPlugins"},
            {"title": {"ru": "Сообщить о баге", "en": "Report a bug"}, "icon": "msg_help", "url": "https://t.me/MaxExteraBot"}
        ]
    }

    _TEXTS = {
        "hint_title": {"ru": "MaxExteraPlugins", "en": "MaxExteraPlugins"},
        "hint_subtitle": {
            "ru": "Вы используете наши плагины — будем рады подписке!",
            "en": "You use our plugins — we'd appreciate your subscription!"
        },
        "settings_channel": {"ru": "Канал автора", "en": "Author's Channel"},
        "settings_bug_report": {"ru": "Сообщить о баге", "en": "Report a bug"}
    }

    @classmethod
    def is_ru(cls) -> bool:
        try:
            from org.telegram.messenger import LocaleController
            lang = str(LocaleController.getInstance().getCurrentLocale().getLanguage() or "").lower()
            return lang in ("ru", "be", "uk", "kk")
        except Exception:
            return True

    @classmethod
    def tr(cls, key: str) -> str:
        entry = cls._TEXTS.get(key, {})
        return entry.get("ru" if cls.is_ru() else "en", entry.get("en", key))

    def __init__(self, plugin, icon_sticker=None):
        self.plugin = plugin
        self.icon_sticker = icon_sticker or getattr(plugin, "__icon__", "MaxExteraPluginsStickers/1")
        self._stopped = False
        self._not_sub_verified = False
        self._recheck_on_resume = False
        self._dialogs_hooks = []

    def _get_global_prefs(self):
        try:
            from org.telegram.messenger import ApplicationLoader
            ctx = ApplicationLoader.applicationContext
            if ctx is not None:
                return ctx.getSharedPreferences(self.GLOBAL_PREFS_NAME, 0)
        except Exception:
            pass
        return None

    def _get_g_bool(self, key: str, default: bool = False) -> bool:
        try:
            prefs = self._get_global_prefs()
            if prefs is not None:
                return bool(prefs.getBoolean(key, default))
        except Exception:
            pass
        return default

    def _set_g_bool(self, key: str, val: bool):
        try:
            prefs = self._get_global_prefs()
            if prefs is not None:
                prefs.edit().putBoolean(key, bool(val)).apply()
        except Exception:
            pass

    def _get_g_long(self, key: str, default: int = 0) -> int:
        try:
            prefs = self._get_global_prefs()
            if prefs is not None:
                return int(prefs.getLong(key, int(default)))
        except Exception:
            pass
        return int(default)

    def _set_g_long(self, key: str, val: int):
        try:
            prefs = self._get_global_prefs()
            if prefs is not None:
                prefs.edit().putLong(key, int(val)).apply()
        except Exception:
            pass

    def _get_g_str(self, key: str, default=None):
        try:
            prefs = self._get_global_prefs()
            if prefs is not None:
                return prefs.getString(key, default)
        except Exception:
            pass
        return default

    def _set_g_str(self, key: str, val: str):
        try:
            prefs = self._get_global_prefs()
            if prefs is not None:
                prefs.edit().putString(key, str(val)).apply()
        except Exception:
            pass

    def _is_globally_dismissed(self) -> bool:
        if self._get_g_bool("sub_card_dismissed", False):
            return True
        try:
            if bool(self.plugin.get_setting("never_show_sub_prompt", False)):
                self._set_g_bool("sub_card_dismissed", True)
                return True
        except Exception:
            pass
        return False

    def _is_globally_subscribed(self) -> bool:
        if self._get_g_bool("sub_was_subscribed", False):
            return True
        try:
            if bool(self.plugin.get_setting("was_subscribed", False)):
                self._set_g_bool("sub_was_subscribed", True)
                return True
        except Exception:
            pass
        return False

    def on_load(self):
        self._stopped = False
        self._not_sub_verified = False
        self._recheck_on_resume = False
        self._load_remote_links_async()
        if not self._is_globally_dismissed() and not self._is_globally_subscribed():
            self._install_dialogs_hooks()
            self._check_initial_subscription_flow()

    def on_event(self, event_type):
        try:
            if self._stopped or not self._recheck_on_resume:
                return
            if self._is_globally_dismissed() or self._is_globally_subscribed():
                self._recheck_on_resume = False
                self._hide_hint_now()
                return
            name = str(event_type).upper()
            if name.endswith("START") or name.endswith("RESUME"):
                self._recheck_on_resume = False
                def _bg_check():
                    try:
                        if self._stopped:
                            return
                        if self.is_subscribed():
                            self._set_g_bool("sub_was_subscribed", True)
                            try:
                                self.plugin.set_setting("was_subscribed", True)
                            except Exception:
                                pass
                            self._not_sub_verified = False
                            self._hide_hint_now()
                    except Exception:
                        pass
                from client_utils import run_on_queue, EXTERNAL_NETWORK_QUEUE
                run_on_queue(_bg_check, EXTERNAL_NETWORK_QUEUE)
        except Exception:
            pass

    def on_unload(self):
        self._stopped = True
        self._unhook_dialogs()

    def is_allowed(self) -> bool:
        return True

    def _get_links(self) -> dict:
        import json
        raw = self._get_g_str("remote_links_cache", None)
        if not raw:
            raw = self.plugin.get_setting("remote_links_cache", None)
        if raw:
            try:
                data = json.loads(str(raw))
                if isinstance(data, dict):
                    return data
            except Exception:
                pass
        return self.DEFAULT_LINKS

    def _load_remote_links_async(self):
        def worker():
            try:
                if self._stopped:
                    return
                import time, urllib.request, json
                now = int(time.time())
                last_ts = self._get_g_long("remote_links_cache_ts", 0)
                if not last_ts:
                    last_ts = int(self.plugin.get_setting("remote_links_cache_ts", 0) or 0)
                cached = self._get_g_str("remote_links_cache", None) or self.plugin.get_setting("remote_links_cache", None)
                if now - last_ts < 21600 and cached:
                    cid = self._get_g_long("resolved_channel_id", 0) or int(self.plugin.get_setting("resolved_channel_id", 0) or 0)
                    if not cid:
                        links = self._get_links()
                        self._resolve_channel_in_telegram(links.get("channel_username", "MaxExteraPlugins"))
                    return
                req = urllib.request.Request(self.CONFIG_URL, headers={"User-Agent": "MaxExteraPlugins"})
                with urllib.request.urlopen(req, timeout=4) as resp:
                    if resp.status == 200 and not self._stopped:
                        data = json.loads(resp.read().decode("utf-8"))
                        if isinstance(data, dict):
                            raw_str = json.dumps(data)
                            self._set_g_str("remote_links_cache", raw_str)
                            self._set_g_long("remote_links_cache_ts", now)
                            try:
                                self.plugin.set_setting("remote_links_cache", raw_str)
                                self.plugin.set_setting("remote_links_cache_ts", now)
                            except Exception:
                                pass
                            self._resolve_channel_in_telegram(data.get("channel_username", "MaxExteraPlugins"))
            except Exception:
                pass
        from client_utils import run_on_queue, EXTERNAL_NETWORK_QUEUE
        run_on_queue(worker, EXTERNAL_NETWORK_QUEUE)

    def _open_url(self, url: str, view=None):
        try:
            from org.telegram.messenger.browser import Browser
            from org.telegram.messenger import ApplicationLoader
            from client_utils import get_last_fragment
            ctx = None
            if view is not None:
                ctx = view.getContext()
            if ctx is None:
                frag = get_last_fragment()
                if frag is not None:
                    ctx = frag.getParentActivity()
            if ctx is None:
                ctx = ApplicationLoader.applicationContext
            Browser.openUrl(ctx, url)
        except Exception:
            pass

    def _resolve_channel_in_telegram(self, username: str):
        try:
            from org.telegram.messenger import UserConfig, MessagesController
            from org.telegram.tgnet import TLRPC, ConnectionsManager
            from client_utils import RequestCallback
            clean_user = str(username or "").lstrip("@")
            if not clean_user:
                return
            acc = int(UserConfig.selectedAccount)
            mc = MessagesController.getInstance(acc)
            if not mc:
                return
            req = TLRPC.TL_contacts_resolveUsername()
            req.username = clean_user
            helper_ref = self
            def _on_resolved(response, error):
                try:
                    if helper_ref._stopped or error is not None or response is None:
                        return
                    chats = getattr(response, "chats", None)
                    if chats is not None and chats.size() > 0:
                        try:
                            MessagesController.getInstance(acc).putChats(chats, False)
                        except Exception:
                            pass
                        c = chats.get(0)
                        cid = int(getattr(c, "id", 0) or 0)
                        if cid > 0:
                            helper_ref._set_g_long("resolved_channel_id", cid)
                            try:
                                helper_ref.plugin.set_setting("resolved_channel_id", cid)
                            except Exception:
                                pass
                except Exception:
                    pass
            ConnectionsManager.getInstance(acc).sendRequest(req, RequestCallback(_on_resolved, acc))
        except Exception:
            pass

    def is_subscribed(self) -> bool:
        try:
            from org.telegram.messenger import UserConfig, MessagesController, MessagesStorage
            from java.lang import Long as JLong
            links = self._get_links()
            target = str(links.get("channel_username", "MaxExteraPlugins") or "MaxExteraPlugins").lower().lstrip("@")
            saved_cid = self._get_g_long("resolved_channel_id", 0) or int(self.plugin.get_setting("resolved_channel_id", 0) or 0)

            for acc in range(UserConfig.MAX_ACCOUNT_COUNT):
                try:
                    uconf = UserConfig.getInstance(acc)
                    if not uconf.isClientActivated():
                        continue

                    mc = MessagesController.getInstance(acc)
                    storage = MessagesStorage.getInstance(acc)

                    # 1. In-memory check by resolved_channel_id
                    if saved_cid and mc is not None:
                        try:
                            c = mc.getChat(JLong(saved_cid))
                            if c is not None:
                                left = bool(getattr(c, "left", True))
                                kicked = bool(getattr(c, "kicked", False))
                                if not left and not kicked:
                                    return True
                        except Exception:
                            pass

                    # 2. In-memory check by username
                    if mc is not None:
                        try:
                            chat = mc.getUserOrChat(target)
                            if chat is not None:
                                cid = int(getattr(chat, "id", 0) or 0)
                                if cid and not saved_cid:
                                    saved_cid = cid
                                    self._set_g_long("resolved_channel_id", cid)
                                    try:
                                        self.plugin.set_setting("resolved_channel_id", cid)
                                    except Exception:
                                        pass
                                left = bool(getattr(chat, "left", True))
                                kicked = bool(getattr(chat, "kicked", False))
                                if not left and not kicked:
                                    return True
                        except Exception:
                            pass

                    # 3. In-memory dialogs check
                    if mc is not None:
                        try:
                            dialog_lists = []
                            d_chan = getattr(mc, "dialogsChannelsOnly", None)
                            if d_chan is not None and d_chan.size() > 0:
                                dialog_lists.append(d_chan)
                            d_all = mc.getAllDialogs() if hasattr(mc, "getAllDialogs") else getattr(mc, "allDialogs", None)
                            if d_all is not None and d_all.size() > 0:
                                dialog_lists.append(d_all)

                            for d_list in dialog_lists:
                                limit = min(d_list.size(), 300)
                                for i in range(limit):
                                    d = d_list.get(i)
                                    did = getattr(d, "id", 0)
                                    if did < 0:
                                        cid = -did
                                        if saved_cid and cid == saved_cid:
                                            c = mc.getChat(JLong(cid))
                                            if c is not None:
                                                left = bool(getattr(c, "left", True))
                                                kicked = bool(getattr(c, "kicked", False))
                                                if not left and not kicked:
                                                    return True
                                        else:
                                            c = mc.getChat(JLong(cid))
                                            if c is not None:
                                                uname = str(getattr(c, "username", "") or "").lower()
                                                if uname == target:
                                                    if not saved_cid:
                                                        saved_cid = cid
                                                        self._set_g_long("resolved_channel_id", cid)
                                                        try:
                                                            self.plugin.set_setting("resolved_channel_id", cid)
                                                        except Exception:
                                                            pass
                                                    left = bool(getattr(c, "left", True))
                                                    kicked = bool(getattr(c, "kicked", False))
                                                    if not left and not kicked:
                                                        return True
                        except Exception:
                            pass

                    # 4. Storage check (SQLite on disk)
                    if storage is not None and saved_cid:
                        try:
                            if storage.containsLocalDialog(JLong(-saved_cid)):
                                c_sync = storage.getChatSync(JLong(saved_cid))
                                if c_sync is not None:
                                    left = bool(getattr(c_sync, "left", True))
                                    kicked = bool(getattr(c_sync, "kicked", False))
                                    if not left and not kicked:
                                        return True
                                else:
                                    return True
                        except Exception:
                            pass

                        try:
                            db = storage.getDatabase()
                            if db is not None:
                                cur = db.queryFinalized("SELECT did FROM dialogs WHERE did = ?", [JLong(-saved_cid)])
                                if cur is not None:
                                    has_row = bool(cur.next())
                                    cur.dispose()
                                    if has_row:
                                        return True
                        except Exception:
                            pass
                except Exception:
                    pass
        except Exception:
            pass
        return False

    def _build_author_items(self):
        from ui.settings import Header, Text
        links = self._get_links()
        buttons_config = links.get("buttons")

        author_items = []
        if isinstance(buttons_config, list):
            for btn in buttons_config:
                if not isinstance(btn, dict):
                    continue
                raw_url = btn.get("url")
                if isinstance(raw_url, dict):
                    keys = [
                        getattr(self.plugin, "id", None),
                        globals().get("__id__", None),
                        globals().get("__name__", None),
                        self.plugin.__class__.__name__
                    ]
                    keys += [k.lower() for k in keys if isinstance(k, str)]
                    resolved_url = ""
                    for k in keys:
                        if k and k in raw_url:
                            resolved_url = str(raw_url[k] or "").strip()
                            if resolved_url:
                                break
                    url = resolved_url
                elif isinstance(raw_url, str):
                    url = raw_url.strip()
                else:
                    url = ""

                if not url:
                    continue

                title_data = btn.get("title")
                if isinstance(title_data, dict):
                    title = title_data.get("ru" if self.is_ru() else "en") or title_data.get("en") or title_data.get("ru") or ""
                elif isinstance(title_data, str) and title_data:
                    title = title_data
                else:
                    title = btn.get("title_ru" if self.is_ru() else "title_en") or btn.get("title_ru") or btn.get("title_en") or ""

                if not title:
                    continue
                icon = str(btn.get("icon") or "msg_channel").strip()

                def make_click(u):
                    return lambda v=None: self._open_url(u, v)

                author_items.append(Text(text=title, icon=icon, on_click=make_click(url)))
        else:
            for k, text_key, icon_name in [
                ("channel_url", "settings_channel", "msg_channel"),
                ("bug_report_url", "settings_bug_report", "msg_help")
            ]:
                u = str(links.get(k) or "").strip()
                if u:
                    author_items.append(Text(text=self.tr(text_key), icon=icon_name, on_click=lambda v=None, target_u=u: self._open_url(target_u, v)))

        hdr = links.get("header") or "MaxExteraPlugins"
        if isinstance(hdr, dict):
            hdr_text = hdr.get("ru" if self.is_ru() else "en") or hdr.get("ru") or hdr.get("en") or "MaxExteraPlugins"
        else:
            hdr_text = str(hdr)
        return hdr_text, author_items

    def append_settings(self, original_items=None) -> list:
        from ui.settings import Header, Divider

        if original_items and any(getattr(x, "text", "") == "MaxExteraPlugins" for x in original_items if type(x).__name__ == "Header"):
            return original_items

        hdr_text, author_items = self._build_author_items()
        res = list(original_items) if original_items else []
        if author_items:
            if res and type(res[-1]).__name__ != "Divider":
                res.append(Divider())
            res.append(Header(text=hdr_text))
            res.extend(author_items)
        return res

    def prepend_settings(self, original_items=None) -> list:
        return self.append_settings(original_items)

    def _is_main_dialogs_screen(self, fragment) -> bool:
        try:
            if fragment is None:
                return False
            if str(fragment.getClass().getName()) != "org.telegram.ui.DialogsActivity":
                return False
            from hook_utils import get_private_field
            try:
                fid = get_private_field(fragment, "folderId")
                if fid is not None and int(fid) != 0:
                    return False
            except Exception:
                pass
            try:
                only_sel = get_private_field(fragment, "onlySelect")
                if bool(only_sel):
                    return False
            except Exception:
                pass
            return True
        except Exception:
            return False

    def _get_current_dialogs_fragment(self):
        try:
            from java import jclass
            LaunchActivity = jclass("org.telegram.ui.LaunchActivity")
            if hasattr(LaunchActivity, "getLastFragmentIncludeMainTabs"):
                f = LaunchActivity.getLastFragmentIncludeMainTabs()
                if f is not None and self._is_main_dialogs_screen(f):
                    return f
        except Exception:
            pass
        try:
            from client_utils import get_last_fragment
            f = get_last_fragment()
            if f is not None and self._is_main_dialogs_screen(f):
                return f
        except Exception:
            pass
        return None

    def _install_dialogs_hooks(self):
        if self._dialogs_hooks:
            return
        try:
            from hook_utils import find_class
            from base_plugin import MethodHook
            hook_all = getattr(self.plugin, "hook_all_methods", None)
            if hook_all is None:
                return
            dialogs_clazz = find_class("org.telegram.ui.DialogsActivity")
            if dialogs_clazz is None:
                return
            helper_ref = self

            class _MepDialogsHook(MethodHook):
                def after_hooked_method(self, param):
                    try:
                        if helper_ref._stopped or not helper_ref._not_sub_verified:
                            return
                        if helper_ref._is_globally_dismissed() or helper_ref._is_globally_subscribed():
                            helper_ref._hide_hint_on_fragment(param.thisObject)
                            return
                        helper_ref._show_hint_on_fragment(param.thisObject)
                    except Exception:
                        pass

            h_cls = _MepDialogsHook()
            for mname in ("onResume", "onBecomeFullyVisible"):
                try:
                    uh = hook_all(dialogs_clazz, mname, h_cls)
                    if uh is not None:
                        if isinstance(uh, (list, tuple, set)):
                            self._dialogs_hooks.extend([h for h in uh if h is not None])
                        else:
                            self._dialogs_hooks.append(uh)
                except Exception:
                    pass
        except Exception:
            pass

    def _unhook_dialogs(self):
        unhook = getattr(self.plugin, "unhook_method", None)
        if unhook is not None:
            for h in self._dialogs_hooks:
                try:
                    unhook(h)
                except Exception:
                    pass
        self._dialogs_hooks = []

    def _dismiss_hint_forever(self, top_panel, cell):
        self._set_g_bool("sub_card_dismissed", True)
        self._not_sub_verified = False
        self._recheck_on_resume = False
        self._unhook_dialogs()
        try:
            from android.view import View
            if top_panel is not None and cell is not None:
                if hasattr(top_panel, "setViewVisible"):
                    top_panel.setViewVisible(cell, False)
                else:
                    cell.setVisibility(View.GONE)
        except Exception:
            pass

    def _hide_hint_on_fragment(self, fragment):
        try:
            if fragment is None:
                return
            from hook_utils import get_private_field
            from android.view import View
            top_panel = get_private_field(fragment, "topPanelLayout")
            if top_panel is None:
                return
            cell = top_panel.findViewWithTag(self.HINT_TAG)
            if cell is not None:
                if hasattr(top_panel, "setViewVisible"):
                    top_panel.setViewVisible(cell, False)
                else:
                    cell.setVisibility(View.GONE)
        except Exception:
            pass

    def _hide_hint_now(self):
        def _ui():
            try:
                self._hide_hint_on_fragment(self._get_current_dialogs_fragment())
            except Exception:
                pass
        try:
            from android_utils import run_on_ui_thread
            run_on_ui_thread(_ui)
        except Exception:
            pass

    def _show_hint_on_fragment(self, fragment):
        try:
            if self._stopped or not self._is_main_dialogs_screen(fragment):
                return
            if self._is_globally_dismissed() or self._is_globally_subscribed():
                self._hide_hint_on_fragment(fragment)
                return
            from hook_utils import get_private_field
            from android.view import View
            top_panel = get_private_field(fragment, "topPanelLayout")
            if top_panel is None:
                return

            cell = None
            try:
                cell = top_panel.findViewWithTag(self.HINT_TAG)
            except Exception:
                cell = None

            if cell is not None:
                try:
                    if cell.getVisibility() == View.VISIBLE:
                        return
                except Exception:
                    pass

            if cell is None:
                from hook_utils import find_class
                from android_utils import OnClickListener
                hint_cls = find_class("org.telegram.ui.Cells.DialogsHintCell")
                if hint_cls is None:
                    return
                ctx = top_panel.getContext()
                if ctx is None:
                    return
                cell = hint_cls(ctx)
                try:
                    cell.setTag(self.HINT_TAG)
                except Exception:
                    pass
                try:
                    from org.telegram.ui.ActionBar import Theme
                    cell.setBackground(Theme.getSelectorDrawable(False))
                except Exception:
                    pass
                top_panel.addView(cell)

            title = self.tr("hint_title")
            sub = self.tr("hint_subtitle")
            try:
                cell.setText(title, sub, False, False)
            except Exception:
                try:
                    cell.setText(title, sub)
                except Exception:
                    pass

            from android_utils import OnClickListener
            links = self._get_links()
            url = str(links.get("channel_url") or "https://t.me/MaxExteraPlugins")

            def _on_click(v):
                self._recheck_on_resume = True
                self._open_url(url, v)

            def _on_close(v):
                self._dismiss_hint_forever(top_panel, cell)

            cell.setOnClickListener(OnClickListener(_on_click))
            try:
                cell.setOnCloseListener(OnClickListener(_on_close))
            except Exception:
                pass
            try:
                cell.updateColors()
            except Exception:
                pass
            try:
                if hasattr(top_panel, "setViewVisible"):
                    top_panel.setViewVisible(cell, True)
                else:
                    cell.setVisibility(View.VISIBLE)
            except Exception:
                pass
        except Exception:
            pass

    def _check_initial_subscription_flow(self):
        def flow():
            try:
                if self._stopped or self._is_globally_dismissed() or self._is_globally_subscribed():
                    return
                if self.is_subscribed():
                    self._set_g_bool("sub_was_subscribed", True)
                    try:
                        self.plugin.set_setting("was_subscribed", True)
                    except Exception:
                        pass
                    self._unhook_dialogs()
                    return
                if self._stopped or self._is_globally_dismissed():
                    return
                self._not_sub_verified = True
                def _ui():
                    try:
                        if self._stopped or self._is_globally_dismissed() or self._is_globally_subscribed():
                            return
                        frag = self._get_current_dialogs_fragment()
                        if frag is not None:
                            self._show_hint_on_fragment(frag)
                    except Exception:
                        pass
                from android_utils import run_on_ui_thread
                run_on_ui_thread(_ui)
            except Exception:
                pass
        from client_utils import run_on_queue, EXTERNAL_NETWORK_QUEUE
        run_on_queue(flow, EXTERNAL_NETWORK_QUEUE, 1500)



class FastAnswers(BasePlugin):

    def on_app_event(self, event_type):
        if hasattr(self, "_author_helper"):
            self._author_helper.on_event(event_type)

    def on_plugin_load(self):
        self._author_helper = AuthorChannelHelper(self, icon_sticker=globals().get("__icon__", "MaxExteraPluginsStickers/1"))
        self._author_helper.on_load()
        self.active = True
        self._hook_refs = []
        self._answer_by_id = {}
        self._seq = 0
        self._lang = self._detect_lang()
        self._entries = self._get_entries()
        self._install_hooks()

    def _detect_lang(self):
        lang = "en"
        try:
            code = str(Locale.getDefault().getLanguage()).lower()
            if code == "ru":
                lang = "ru"
        except Exception:
            pass
        return lang

    def _tr(self, ru_text, en_text):
        if getattr(self, "_lang", "ru") == "en":
            return en_text
        return ru_text

    def _min_len(self):
        try:
            v = int(self.get_setting(MIN_LEN_KEY, 2))
        except Exception:
            v = 2
        return max(0, min(5, v))

    def _default_entries(self):
        return []

    def on_plugin_unload(self):
        if hasattr(self, "_author_helper"):
            self._author_helper.on_unload()
        self.active = False
        for ref in list(getattr(self, "_hook_refs", [])):
            try:
                self.unhook_method(ref)
            except Exception:
                pass
        self._hook_refs = []
        self._answer_by_id = {}

    # ------------------------------------------------------------
    # hooks
    # ------------------------------------------------------------

    def _install_hooks(self):
        targets = (
            ("org.telegram.ui.Adapters.MentionsAdapter", "searchUsernameOrHashtag", _SearchHook(self)),
            ("org.telegram.ui.ChatActivity", "sendBotInlineResult", _SendHook(self)),
            ("org.telegram.ui.Components.MentionsContainerView", "updateVisibility", _UpdateVisibilityHook(self)),
        )
        for class_name, method_name, hook in targets:
            try:
                cls = find_class(class_name)
                if cls is None:
                    self.log("fast_answers: class not found: " + class_name)
                    continue
                for m in list(cls.getClass().getDeclaredMethods()):
                    if str(m.getName()) == method_name:
                        try:
                            m.setAccessible(True)
                        except Exception:
                            pass
                        ref = self.hook_method(m, hook)
                        if ref is not None:
                            self._hook_refs.append(ref)
                        break
            except Exception as e:
                self.log("fast_answers: hook error %s.%s: %s" % (class_name, method_name, repr(e)))

    # ------------------------------------------------------------
    # settings
    # ------------------------------------------------------------

    def _get_entries(self):
        raw = self.get_setting(ENTRIES_KEY, None)
        if raw is None:
            return self._default_entries()
        try:
            entries = json.loads(raw)
            if not isinstance(entries, list):
                return self._default_entries()
            out = []
            for item in entries:
                if not isinstance(item, dict):
                    continue
                answer = str(item.get("a") or "").strip()
                kws = []
                for kw in (item.get("k") or []):
                    kw = str(kw).strip().lower()
                    if kw:
                        kws.append(kw)
                if answer:
                    entry = {"a": answer}
                    if kws:
                        entry["k"] = kws
                    if isinstance(item.get("f"), list):
                        entry["f"] = item["f"]
                    if isinstance(item.get("q"), list):
                        entry["q"] = item["q"]
                    out.append(entry)
            return out
        except Exception:
            return self._default_entries()

    def _save_entries(self, reload=True):
        self.set_setting(ENTRIES_KEY, json.dumps(self._entries, ensure_ascii=False), reload_settings=reload)

    def create_settings(self):
        try:
            items = self._inner_create_settings()
        except Exception:
            items = []
        if hasattr(self, '_author_helper'):
            return self._author_helper.append_settings(items)
        return items

    def _inner_create_settings(self):
        me = self
        if not hasattr(self, "_entries"):
            self._entries = self._get_entries()

        def open_guarded(index):
            try:
                me._open_entry_dialog(index)
            except Exception as e:
                me.log("fast_answers: dialog open error: " + repr(e))
                try:
                    me.log(traceback.format_exc())
                except Exception:
                    pass

        items = [
            Header(text=self._tr("Быстрые ответы", "Fast answers")),
            Switch(
                key=TEXT_SEARCH_KEY,
                text=self._tr("Поиск по тексту ответа", "Search answer text"),
                default=False,
                subtext=self._tr("Показывать ответы, если введённое сообщение встречается в тексте "
                                 "ответа, а не только в ключевых словах.",
                                 "Show answers when the typed message appears in the answer text, "
                                 "not only in keywords."),
            ),
            Selector(
                key=MIN_LEN_KEY,
                text=self._tr("Минимум символов для поиска", "Minimum characters to search"),
                default=2,
                items=["0", "1", "2", "3", "4", "5"],
            ),
            Switch(
                key=SEND_KEY,
                text=self._tr("Отправлять сразу при нажатии", "Send instantly on tap"),
                default=False,
                subtext=self._tr("Тап по ответу сразу отправит его в чат, а не вставит в поле ввода.",
                                 "Tapping an answer sends it right away instead of inserting it "
                                 "into the input field."),
            ),
            Divider(),
            Text(
                text=self._tr("Добавить быстрый ответ", "Add a quick answer"),
                icon="msg_arrow_forward",
                on_click=lambda v: run_on_ui_thread(lambda: open_guarded(None)),
            ),
        ]
        entries = self._entries
        if entries:
            items.append(Divider())
            items.append(Header(text=self._tr("Ответы (%d)", "Answers (%d)") % len(entries)))

            def make_click(idx):
                return lambda v: run_on_ui_thread(lambda: open_guarded(idx))

            def short_text(s, limit):
                s = str(s).replace("\n", " ").strip()
                if len(s) <= limit:
                    return s
                return s[:limit] + "…"

            for i, entry in enumerate(entries):
                kws = entry.get("k") or []
                sub = short_text(", ".join(kws), 60) if kws else " "
                items.append(Text(
                    text=short_text(entry["a"], 60),
                    subtext=sub,
                    on_click=make_click(i),
                ))
        else:
            items.append(Text(
                text=self._tr("Пока нет ответов. Добавьте первый!",
                              "No answers yet. Add the first one!"),
                icon="msg_info"))
        items.extend([
            Divider(),
            Text(
                text=self._tr("Как работает", "How it works"),
                icon="msg_help",
                subtext=self._tr("Подробная инструкция", "Detailed instructions"),
                on_click=lambda v: run_on_ui_thread(lambda: self._open_how_works()),
            ),
        ])
        return items

    def _open_how_works(self):
        try:
            activity = _activity()
            if activity is None:
                BulletinHelper.show_error(self._tr("Не удалось получить активность.",
                                                   "Could not get the activity."))
                return
            from android.widget import LinearLayout, ScrollView, TextView
            from android.view import Gravity

            pal = _M3Palette.resolve(activity)
            dp = AndroidUtilities.dp

            card = LinearLayout(activity)
            card.setOrientation(LinearLayout.VERTICAL)
            card.setBackground(_m3_shape(pal.surfaceContainer, 28, 28, pal.outlineVariant))
            card.setPadding(dp(22), dp(22), dp(22), dp(18))

            title = TextView(activity)
            title.setText(self._tr("Как работает", "How it works"))
            title.setTextSize(20.0)
            title.setTypeface(AndroidUtilities.bold())
            title.setTextColor(pal.onSurface)
            lp_title = LinearLayout.LayoutParams(-1, -2)
            lp_title.bottomMargin = dp(14)
            card.addView(title, lp_title)

            scr = ScrollView(activity)
            body = LinearLayout(activity)
            body.setOrientation(LinearLayout.VERTICAL)
            scr.addView(body)

            paragraphs = [
                self._tr(
                    "Начните писать сообщение в чате — как только введён минимум символов "
                    "(указывается в настройках, по умолчанию: 2), над клавиатурой появится "
                    "панель с быстрыми ответами, если по введённому тексту был найден быстрый "
                    "ответ.",
                    "Start typing a message in a chat — once the minimum number of characters "
                    "is entered (set in the settings, 2 by default), a panel with quick answers "
                    "appears above the keyboard if a quick answer was found for the typed text.",
                ),
                self._tr(
                    "По умолчанию ищется совпадение с ключевыми словами. Если включить "
                    "«Поиск по тексту ответа», ответы будут находиться и по любому фрагменту "
                    "их текста, а не только по ключевым словам.",
                    "By default, matches are searched against keywords. If «Search answer text» "
                    "is enabled, answers are also found by any fragment of their text, not just "
                    "keywords.",
                ),
                self._tr(
                    "Ключевые слова можно не заполнять — такой ответ можно будет найти по "
                    "тексту, если включён «Поиск по тексту ответа». Ключи без ограничений по "
                    "длине, но короче установленного минимума никогда не сработают — плагин "
                    "предупредит об этом при сохранении.",
                    "Keywords are optional — such an answer can be found by text if «Search "
                    "answer text» is enabled. Keywords have no length limit, but those shorter "
                    "than the configured minimum will never match — the plugin warns about them "
                    "on save.",
                ),
                self._tr(
                    "Тап по ответу вставит его в поле ввода со всеми стилями: жирный, курсив, "
                    "моноширинный, зачёркнутый, подчёркнутый, спойлер и цитата. Кнопка "
                    "«Изменить в редакторе» открывает редактор, в котором можно оформить текст "
                    "перед сохранением.",
                    "Tap an answer to insert it into the input field with all its styles: bold, "
                    "italic, monospace, strikethrough, underline, spoiler and quote. The «Edit "
                    "in editor» button opens an editor where you can style the text before saving.",
                ),
            ]

            for idx, para in enumerate(paragraphs):
                tv = TextView(activity)
                tv.setText(para)
                tv.setTextSize(14.5)
                tv.setTextColor(pal.onSurface)
                tv.setLineSpacing(float(dp(3)), 1.0)
                tv.setTextIsSelectable(True)
                tv.setBackground(_m3_shape(pal.surfaceContainerLow, 20, 20))
                tv.setPadding(dp(14), dp(12), dp(14), dp(12))
                lp_p = LinearLayout.LayoutParams(-1, -2)
                if idx < len(paragraphs) - 1:
                    lp_p.bottomMargin = dp(10)
                body.addView(tv, lp_p)

            lp_scr = LinearLayout.LayoutParams(-1, 0, 1.0)
            card.addView(scr, lp_scr)

            btn_row = LinearLayout(activity)
            btn_row.setOrientation(LinearLayout.HORIZONTAL)
            btn_row.setGravity(Gravity.END | Gravity.CENTER_VERTICAL)
            lp_row = LinearLayout.LayoutParams(-1, -2)
            lp_row.topMargin = dp(16)
            card.addView(btn_row, lp_row)

            dlg = _m3_build_dialog(activity, card)
            ok_btn = _m3_capsule_btn(
                activity,
                self._tr("Понятно", "Got it"),
                pal.primary,
                pal.onPrimary,
                pal.rippleOnPrimary,
                pad_h=22,
                pad_v=11,
                text_size=14.0,
                bold=True,
            )
            ok_btn.setOnClickListener(OnClickListener(lambda v: (_m3_haptic(v), dlg.dismiss())))
            btn_row.addView(ok_btn)
            dlg.show()
        except Exception as e:
            self.log("fast_answers: how works error: " + repr(e))
            try:
                self.log(traceback.format_exc())
            except Exception:
                pass

    # ------------------------------------------------------------
    # entry dialog
    # ------------------------------------------------------------

    def _open_entry_dialog(self, index):
        me = self
        try:
            activity = _activity()
            if activity is None:
                me.log("fast_answers: no activity")
                BulletinHelper.show_error(self._tr("Не удалось получить активность.",
                                                   "Could not get the activity."))
                return
            entry = None
            if index is not None and 0 <= index < len(self._entries):
                entry = self._entries[index]

            from android.widget import EditText, LinearLayout, ScrollView, TextView
            from android.view import Gravity, View

            pal = _M3Palette.resolve(activity)
            dp = AndroidUtilities.dp

            card = LinearLayout(activity)
            card.setOrientation(LinearLayout.VERTICAL)
            card.setBackground(_m3_shape(pal.surfaceContainer, 28, 28, pal.outlineVariant))
            card.setPadding(dp(22), dp(22), dp(22), dp(18))

            title = TextView(activity)
            title.setText(self._tr("Добавить ответ", "Add answer") if entry is None
                          else self._tr("Изменить ответ", "Edit answer"))
            title.setTextSize(20.0)
            title.setTypeface(AndroidUtilities.bold())
            title.setTextColor(pal.onSurface)
            lp_title = LinearLayout.LayoutParams(-1, -2)
            lp_title.bottomMargin = dp(14)
            card.addView(title, lp_title)

            scr = ScrollView(activity)
            lay = LinearLayout(activity)
            lay.setOrientation(LinearLayout.VERTICAL)
            scr.addView(lay)
            card.addView(scr, LinearLayout.LayoutParams(-1, 0, 1.0))

            def add_label(text):
                lbl = TextView(activity)
                lbl.setText(text)
                lbl.setTextColor(pal.primary)
                lbl.setTextSize(12.0)
                lbl.setTypeface(AndroidUtilities.bold())
                lbl.setPadding(dp(2), dp(6), 0, dp(6))
                lay.addView(lbl)

            def add_input(hint, text, multiline):
                field = EditText(activity)
                field.setHint(hint)
                field.setSingleLine(not multiline)
                if multiline:
                    field.setMaxLines(6)
                if text:
                    field.setText(text)
                field.setTextSize(15.0)
                _m3_style_input(field, pal)
                lay.addView(field, LinearLayout.LayoutParams(-1, -2))
                return field

            add_label(self._tr("ТЕКСТ ОТВЕТА", "ANSWER TEXT"))
            answer_field = add_input(self._tr("Например: 1.1 - оффтоп", "E.g.: 1.1 - off-topic"), entry["a"] if entry else "", True)

            format_row = LinearLayout(activity)
            format_row.setOrientation(LinearLayout.HORIZONTAL)
            format_row.setGravity(Gravity.START | Gravity.CENTER_VERTICAL)
            lp_frow = LinearLayout.LayoutParams(-1, -2)
            lp_frow.topMargin = dp(10)
            lp_frow.bottomMargin = dp(12)
            lay.addView(format_row, lp_frow)

            fmt_btn = _m3_capsule_btn(
                activity,
                self._tr("Изменить в редакторе", "Edit in editor"),
                pal.secondaryContainer,
                pal.onSecondaryContainer,
                pal.rippleOnContainer,
                pad_h=16,
                pad_v=9,
                text_size=13.5,
                bold=True,
            )
            format_row.addView(fmt_btn)
            try:
                fmt_btn.setOnClickListener(OnClickListener(
                    lambda v: (_m3_haptic(v), me._open_format_editor(activity, answer_field))))
            except Exception as e:
                me.log("fast_answers: format button error: " + repr(e))

            if entry is not None and (entry.get("f") or entry.get("q")):
                try:
                    self._apply_runs(answer_field.getText(), entry.get("f"), entry.get("q"))
                except Exception as e:
                    me.log("fast_answers: preview runs error: " + repr(e))

            add_label(self._tr("КЛЮЧЕВЫЕ СЛОВА", "KEYWORDS"))
            kw_text = ", ".join(entry.get("k") or []) if entry else ""
            kw_field = add_input(self._tr("через запятую, можно оставить пустым",
                                          "comma-separated, can be left empty"),
                                 kw_text, False)

            btn_row = LinearLayout(activity)
            btn_row.setOrientation(LinearLayout.HORIZONTAL)
            btn_row.setGravity(Gravity.CENTER_VERTICAL)
            lp_brow = LinearLayout.LayoutParams(-1, -2)
            lp_brow.topMargin = dp(18)
            card.addView(btn_row, lp_brow)

            dlg = _m3_build_dialog(activity, card)

            if entry is not None:
                del_btn = _m3_capsule_btn(
                    activity,
                    self._tr("Удалить", "Delete"),
                    pal.errorBg,
                    pal.errorFg,
                    _m3_with_alpha(pal.errorFg, 0x26),
                    pad_h=14,
                    pad_v=10,
                    text_size=14.0,
                    bold=True,
                )
                del_btn.setOnClickListener(OnClickListener(
                    lambda v: (_m3_haptic(v), me._delete_entry(index, dlg))))
                btn_row.addView(del_btn)

            spacer = View(activity)
            btn_row.addView(spacer, LinearLayout.LayoutParams(0, 1, 1.0))

            cancel_btn = _m3_capsule_btn(
                activity,
                self._tr("Отмена", "Cancel"),
                pal.surfaceContainerHigh,
                pal.onSurfaceVariant,
                pal.rippleOnSurface,
                pad_h=16,
                pad_v=10,
                text_size=14.0,
                bold=True,
            )
            lp_cancel = LinearLayout.LayoutParams(-2, -2)
            lp_cancel.rightMargin = dp(8)
            cancel_btn.setOnClickListener(OnClickListener(
                lambda v: (_m3_haptic(v), dlg.dismiss())))
            btn_row.addView(cancel_btn, lp_cancel)

            save_btn = _m3_capsule_btn(
                activity,
                self._tr("Сохранить", "Save"),
                pal.primary,
                pal.onPrimary,
                pal.rippleOnPrimary,
                pad_h=20,
                pad_v=10,
                text_size=14.0,
                bold=True,
            )
            save_btn.setOnClickListener(OnClickListener(
                lambda v: (_m3_haptic(v), me._apply_entry(index, answer_field, kw_field, dlg))))
            btn_row.addView(save_btn)

            dlg.show()
        except Exception as e:
            me.log("fast_answers: dialog build error: " + repr(e))
            try:
                me.log(traceback.format_exc())
            except Exception:
                pass

    def _parse_keywords(self, kw_text):
        kws = []
        for part in re.split(r"[,\s]+", kw_text):
            part = part.strip().lower()
            if part:
                kws.append(part)
        return kws

    def _apply_entry(self, index, answer_field, kw_field, bld):
        try:
            editable = answer_field.getText()
            raw_str = str(editable)
            lead = len(raw_str) - len(raw_str.lstrip())
            answer = raw_str.strip()
            alen = len(answer)
            raw_runs, raw_quotes = self._collect_runs(editable)
            runs = []
            for r in raw_runs:
                if isinstance(r, (list, tuple)) and len(r) >= 3:
                    ns = max(0, min(alen, int(r[0]) - lead))
                    ne = max(0, min(alen, int(r[1]) - lead))
                    if ne > ns:
                        runs.append([ns, ne, r[2]])
            quotes = []
            for q in raw_quotes:
                if isinstance(q, (list, tuple)) and len(q) >= 2:
                    ns = max(0, min(alen, int(q[0]) - lead))
                    ne = max(0, min(alen, int(q[1]) - lead))
                    if ne > ns:
                        quotes.append([ns, ne])
            kws = self._parse_keywords(str(kw_field.getText()))
        except Exception as e:
            self.log("fast_answers: save entry read error: " + repr(e))
            answer = ""
            runs = []
            quotes = []
            kws = []
        if not answer:
            bld.dismiss()
            BulletinHelper.show_error(self._tr("Заполните текст ответа.",
                                               "Fill in the answer text."))
            return
        entry = {"a": answer}
        if kws:
            entry["k"] = kws
        if runs:
            entry["f"] = runs
        if quotes:
            entry["q"] = quotes
        if index is not None and 0 <= index < len(self._entries):
            self._entries[index] = entry
        else:
            self._entries.append(entry)
        self._save_entries()
        bld.dismiss()
        limit = self._min_len()
        short_kws = [kw for kw in kws if len(kw) < limit]
        if short_kws and limit > 0:
            try:
                BulletinHelper.show_info(self._tr(
                    "Ключевые слова короче %d символов не смогут сработать: %s",
                    "Keywords shorter than %d characters will never match: %s")
                    % (limit, ", ".join(short_kws)))
            except Exception:
                pass

    def _delete_entry(self, index, bld):
        if index is not None and 0 <= index < len(self._entries):
            del self._entries[index]
            self._save_entries()
        bld.dismiss()

    # ------------------------------------------------------------
    # text formatting
    # ------------------------------------------------------------

    def _accent_color(self):
        try:
            return Theme.getColor(Theme.key_dialogTextBlue2)
        except Exception:
            try:
                return Theme.getColor(Theme.key_featuredStickers_addButton)
            except Exception:
                return 0x40FFFFFF

    def _fmt_state(self, field):
        flags = 0
        quote = False
        try:
            editable = field.getText()
            total = editable.length()
            s = field.getSelectionStart()
            e = field.getSelectionEnd()
            if s is None:
                s = 0
            if e is None:
                e = total
            if s > e:
                s, e = e, s
            s = max(0, min(s, total))
            e = max(0, min(e, total))
            if e <= s:
                s, e = 0, total
            for sp in editable.getSpans(s, e, TextStyleSpan):
                flags = flags | sp.getStyleFlags()
            quote = bool(editable.getSpans(s, e, QuoteSpan))
        except Exception:
            pass
        return flags, quote

    def _clear_format(self, field):
        try:
            editable = field.getText()
            for sp in list(editable.getSpans(0, editable.length(), TextStyleSpan)):
                editable.removeSpan(sp)
            for sp in list(editable.getSpans(0, editable.length(), QuoteSpan)):
                editable.removeSpan(sp)
        except Exception as e:
            self.log("fast_answers: clear format error: " + repr(e))

    def _clear_selection_format(self, field):
        try:
            editable = field.getText()
            total = editable.length()
            s = field.getSelectionStart()
            e = field.getSelectionEnd()
            if s is None:
                s = 0
            if e is None:
                e = total
            if s > e:
                s, e = e, s
            s = max(0, min(s, total))
            e = max(0, min(e, total))
            if e <= s:
                s, e = 0, total
            for sp in list(editable.getSpans(s, e, TextStyleSpan)):
                editable.removeSpan(sp)
            for sp in list(editable.getSpans(s, e, QuoteSpan)):
                editable.removeSpan(sp)
        except Exception as ex:
            self.log("fast_answers: clear selection format error: " + repr(ex))

    def _open_format_editor(self, activity, answer_field):
        me = self
        try:
            from android.app import Dialog
            from android.view import Gravity, Window, WindowManager
            from android.graphics.drawable import ColorDrawable
            from android.widget import EditText, LinearLayout, TextView

            pal = _M3Palette.resolve(activity)
            dp = AndroidUtilities.dp

            src_editable = answer_field.getText()
            src_text = str(src_editable)
            src_runs, src_quotes = self._collect_runs(src_editable)

            root = LinearLayout(activity)
            root.setOrientation(LinearLayout.VERTICAL)
            root.setBackgroundColor(pal.surface)
            top_pad = max(dp(16), _m3_status_top() + dp(10))
            bot_pad = max(dp(14), _m3_nav_bottom() + dp(10))
            root.setPadding(dp(18), top_pad, dp(18), bot_pad)

            header = LinearLayout(activity)
            header.setOrientation(LinearLayout.HORIZONTAL)
            header.setGravity(Gravity.CENTER_VERTICAL)
            lp_hdr = LinearLayout.LayoutParams(-1, -2)
            lp_hdr.bottomMargin = dp(14)
            root.addView(header, lp_hdr)

            title = TextView(activity)
            title.setText(self._tr("Редактор ответа", "Answer editor"))
            title.setTextSize(22.0)
            title.setTextColor(pal.onSurface)
            title.setTypeface(AndroidUtilities.bold())
            header.addView(title, LinearLayout.LayoutParams(0, -2, 1.0))

            fmt_col = LinearLayout(activity)
            fmt_col.setOrientation(LinearLayout.VERTICAL)
            fmt_col.setBackground(_m3_shape(pal.surfaceContainerLow, 20, 20, pal.outlineVariant))
            fmt_col.setPadding(dp(10), dp(10), dp(10), dp(10))
            fmt_lp = LinearLayout.LayoutParams(-1, -2)
            fmt_lp.bottomMargin = dp(12)
            root.addView(fmt_col, fmt_lp)

            buttons = []

            def refresh():
                flags_state, quote_state = self._fmt_state(editor_field)
                for flag, btn in buttons:
                    if flag == "quote":
                        on = quote_state
                    elif flag == "regular":
                        on = (flags_state == 0 and not quote_state)
                    else:
                        on = bool(flags_state & flag)
                    if flag == "regular":
                        if on:
                            btn.setBackground(_m3_ripple(pal.secondaryContainer, pal.rippleOnContainer, 999, 999))
                            btn.setTextColor(pal.onSecondaryContainer)
                            btn.setTypeface(AndroidUtilities.bold())
                        else:
                            btn.setBackground(_m3_ripple(pal.surfaceContainerHigh, pal.rippleOnSurface, 999, 999, pal.outlineVariant))
                            btn.setTextColor(pal.onSurfaceVariant)
                            btn.setTypeface(None)
                    elif on:
                        btn.setBackground(_m3_ripple(pal.primaryContainer, pal.rippleOnContainer, 999, 999, pal.primary))
                        btn.setTextColor(pal.onPrimaryContainer)
                        btn.setTypeface(AndroidUtilities.bold())
                    else:
                        btn.setBackground(_m3_ripple(pal.surfaceContainerHigh, pal.rippleOnSurface, 999, 999, pal.outlineVariant))
                        btn.setTextColor(pal.onSurfaceVariant)
                        btn.setTypeface(None)

            def make_fmt_btn(label, flag):
                btn = _m3_capsule_btn(
                    activity,
                    label,
                    pal.surfaceContainerHigh,
                    pal.onSurfaceVariant,
                    pal.rippleOnSurface,
                    stroke_color=pal.outlineVariant,
                    pad_h=12,
                    pad_v=8,
                    text_size=13.5,
                    bold=False,
                )
                btn.setOnClickListener(OnClickListener(
                    lambda v, fl=flag: (
                        _m3_haptic(v),
                        me._clear_selection_format(editor_field) if fl == "regular"
                        else me._toggle_format(editor_field, fl),
                        refresh(),
                    )))
                buttons.append((flag, btn))
                return btn

            fmt_items = [
                (self._tr("Жирный", "Bold"), STYLE_BOLD),
                (self._tr("Курсив", "Italic"), STYLE_ITALIC),
                (self._tr("Моно", "Mono"), STYLE_MONO),
                (self._tr("Зачёрк.", "Strike"), STYLE_STRIKE),
                (self._tr("Подчёрк.", "Underline"), STYLE_UNDERLINE),
                (self._tr("Спойлер", "Spoiler"), 256),
                (self._tr("Цитата", "Quote"), "quote"),
                (self._tr("Сброс", "Reset"), "regular"),
            ]
            for i in range(0, len(fmt_items), 2):
                row = LinearLayout(activity)
                row.setOrientation(LinearLayout.HORIZONTAL)
                row.setGravity(Gravity.CENTER_VERTICAL)
                lp_r = LinearLayout.LayoutParams(-1, -2)
                if i + 2 < len(fmt_items):
                    lp_r.bottomMargin = dp(6)
                fmt_col.addView(row, lp_r)
                btn1 = make_fmt_btn(fmt_items[i][0], fmt_items[i][1])
                lp1 = LinearLayout.LayoutParams(0, dp(38), 1.0)
                if i + 1 < len(fmt_items):
                    lp1.rightMargin = dp(6)
                row.addView(btn1, lp1)
                if i + 1 < len(fmt_items):
                    btn2 = make_fmt_btn(fmt_items[i + 1][0], fmt_items[i + 1][1])
                    row.addView(btn2, LinearLayout.LayoutParams(0, dp(38), 1.0))

            editor_field = EditText(activity)
            editor_field.setSingleLine(False)
            editor_field.setMaxLines(14)
            editor_field.setGravity(51)
            editor_field.setTextSize(16.0)
            editor_field.setHint(self._tr("Текст ответа…", "Answer text…"))
            _m3_style_input(editor_field, pal)
            editor_field.setText(src_text)
            if src_runs or src_quotes:
                self._apply_runs(editor_field.getText(), src_runs, src_quotes)
            root.addView(editor_field, LinearLayout.LayoutParams(-1, 0, 1.0))

            btn_row = LinearLayout(activity)
            btn_row.setOrientation(LinearLayout.HORIZONTAL)
            btn_row.setGravity(Gravity.END | Gravity.CENTER_VERTICAL)
            btn_row.setPadding(0, dp(14), 0, 0)
            root.addView(btn_row)

            editor_sheet = [None]

            def on_done():
                try:
                    ed = editor_field.getText()
                    new_text = str(ed)
                    runs, quotes = self._collect_runs(ed)
                    answer_field.setText(new_text)
                    self._apply_runs(answer_field.getText(), runs, quotes)
                except Exception as e:
                    self.log("fast_answers: editor save error: " + repr(e))
                try:
                    editor_sheet[0].dismiss()
                except Exception:
                    pass

            def on_cancel():
                try:
                    editor_sheet[0].dismiss()
                except Exception:
                    pass

            cancel_btn = _m3_capsule_btn(
                activity,
                self._tr("Отмена", "Cancel"),
                pal.surfaceContainerHigh,
                pal.onSurfaceVariant,
                pal.rippleOnSurface,
                pad_h=18,
                pad_v=11,
                text_size=14.0,
                bold=True,
            )
            lp_cancel = LinearLayout.LayoutParams(-2, -2)
            lp_cancel.rightMargin = dp(10)
            cancel_btn.setOnClickListener(OnClickListener(lambda v: (_m3_haptic(v), on_cancel())))
            btn_row.addView(cancel_btn, lp_cancel)

            save_btn = _m3_capsule_btn(
                activity,
                self._tr("Сохранить", "Save"),
                pal.primary,
                pal.onPrimary,
                pal.rippleOnPrimary,
                pad_h=22,
                pad_v=11,
                text_size=14.0,
                bold=True,
            )
            save_btn.setOnClickListener(OnClickListener(lambda v: (_m3_haptic(v), on_done())))
            btn_row.addView(save_btn)

            refresh()

            sheet = Dialog(activity)
            try:
                sheet.requestWindowFeature(Window.FEATURE_NO_TITLE)
            except Exception:
                pass
            editor_sheet[0] = sheet
            sheet.setContentView(root)
            try:
                w = sheet.getWindow()
                wlp = w.getAttributes()
                wlp.gravity = Gravity.TOP | Gravity.START
                wlp.width = WindowManager.LayoutParams.MATCH_PARENT
                wlp.height = WindowManager.LayoutParams.MATCH_PARENT
                w.setAttributes(wlp)
                try:
                    w.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE)
                except Exception:
                    pass
                try:
                    w.setStatusBarColor(pal.surface)
                    w.setNavigationBarColor(pal.surface)
                except Exception:
                    pass
            except Exception:
                pass
            try:
                sheet.getWindow().setBackgroundDrawable(ColorDrawable(pal.surface))
            except Exception:
                pass
            sheet.show()
        except Exception as e:
            me.log("fast_answers: format editor error: " + repr(e))
            try:
                me.log(traceback.format_exc())
            except Exception:
                pass

    def _union_range(self, editable, start, end, span_cls):
        low = start
        high = end
        for sp in editable.getSpans(start, end, span_cls):
            ss = editable.getSpanStart(sp)
            se = editable.getSpanEnd(sp)
            if se is None or ss is None:
                continue
            ss = max(0, ss)
            se = min(editable.length(), se)
            if se > ss:
                low = min(low, ss)
                high = max(high, se)
        return low, high

    def _toggle_format(self, field, flag):
        try:
            editable = field.getText()
            total = editable.length()
            s = field.getSelectionStart()
            e = field.getSelectionEnd()
            if s is None:
                s = 0
            if e is None:
                e = total
            if s > e:
                s, e = e, s
            s = max(0, min(s, total))
            e = max(0, min(e, total))
            if e <= s:
                s, e = 0, total
            if flag == "quote":
                low, high = self._union_range(editable, s, e, QuoteSpan)
                spans = editable.getSpans(s, e, QuoteSpan)
                if spans:
                    for sp in list(spans):
                        editable.removeSpan(sp)
                else:
                    editable.setSpan(QuoteSpan(False, False, None), low, high, SPAN_EXCLUSIVE)
                return
            spans = editable.getSpans(s, e, TextStyleSpan)
            runs = []
            for sp in list(spans):
                ss = editable.getSpanStart(sp)
                se = editable.getSpanEnd(sp)
                if se is None or ss is None:
                    continue
                runs.append((max(0, ss), min(total, se), sp.getStyleFlags()))
                editable.removeSpan(sp)
            has_flag = False
            for _ss, _se, _fl in runs:
                if _fl & flag:
                    has_flag = True
                    break
            low = s
            high = e
            for _ss, _se, _fl in runs:
                low = min(low, _ss)
                high = max(high, _se)
            low = max(0, low)
            high = min(total, high)
            flags = 0
            for _ss, _se, _fl in runs:
                flags |= _fl
            if has_flag:
                flags = flags & ~flag
            else:
                flags = flags | flag
            if flags:
                try:
                    run = TextStyleSpan.TextStyleRun()
                    run.flags = flags
                    editable.setSpan(TextStyleSpan(run), low, high, SPAN_EXCLUSIVE)
                except Exception:
                    pass
        except Exception as e:
            self.log("fast_answers: toggle_format error: " + repr(e))

    def _collect_runs(self, editable):
        runs = []
        quotes = []
        try:
            total = editable.length()
            for sp in editable.getSpans(0, total, TextStyleSpan):
                s = editable.getSpanStart(sp)
                e = editable.getSpanEnd(sp)
                fl = sp.getStyleFlags()
                if s is not None and e is not None and e > s and fl:
                    runs.append([max(0, s), min(total, e), fl])
            for sp in editable.getSpans(0, total, QuoteSpan):
                s = editable.getSpanStart(sp)
                e = editable.getSpanEnd(sp)
                if s is not None and e is not None and e > s:
                    quotes.append([max(0, s), min(total, e)])
        except Exception:
            pass
        return runs, quotes

    def _apply_runs(self, editable, runs, quotes):
        try:
            total = editable.length()
            for item in (runs or []):
                try:
                    s = int(item[0])
                    e = int(item[1])
                    fl = int(item[2])
                    s = max(0, min(s, total))
                    e = max(0, min(e, total))
                    if e <= s:
                        continue
                    run = TextStyleSpan.TextStyleRun()
                    run.flags = fl
                    editable.setSpan(TextStyleSpan(run), s, e, SPAN_EXCLUSIVE)
                except Exception:
                    pass
            for item in (quotes or []):
                try:
                    s = int(item[0])
                    e = int(item[1])
                    s = max(0, min(s, total))
                    e = max(0, min(e, total))
                    if e <= s:
                        continue
                    editable.setSpan(QuoteSpan(False, False, None), s, e, SPAN_EXCLUSIVE)
                except Exception:
                    pass
        except Exception as e:
            self.log("fast_answers: apply_runs error: " + repr(e))

    def apply_styles_to_input(self, enter_view, payload):
        try:
            field = get_private_field(enter_view, "messageEditText")
            if field is None:
                return
            editable = field.getText()
            self._apply_runs(editable, payload.get("f"), payload.get("q"))
        except Exception as e:
            self.log("fast_answers: apply_styles_to_input error: " + repr(e))

    def send_now(self, chat_activity, enter_view):
        try:
            m = enter_view.getClass().getDeclaredMethod("sendMessage")
            m.setAccessible(True)
            m.invoke(enter_view)
            return
        except Exception:
            pass
        try:
            sb = enter_view.getSendButton()
            if sb is not None:
                sb.performClick()
        except Exception as e:
            self.log("fast_answers: send_now error: " + repr(e))

    # ------------------------------------------------------------
    # matching & panel injection
    # ------------------------------------------------------------

    def find_answers(self, query: str):
        q = (query or "").strip().lower()
        limit = self._min_len()
        if not q or len(q) < limit or len(q) > MAX_QUERY_LEN:
            return []
        if q[0] in "@#/:":
            return []
        search_text = bool(self.get_setting(TEXT_SEARCH_KEY, False))
        out = []
        seen = set()
        for entry in self._entries:
            answer = entry["a"]
            if answer in seen:
                continue
            matched = False
            for kw in (entry.get("k") or []):
                if kw.startswith(q):
                    matched = True
                    break
            if not matched and search_text:
                matched = q in answer.lower()
            if matched:
                seen.add(answer)
                payload = {"a": answer}
                if entry.get("f"):
                    payload["f"] = entry["f"]
                if entry.get("q"):
                    payload["q"] = entry["q"]
                out.append((answer, ", ".join(entry.get("k") or []), payload))
        return out

    def inject_answers(self, answers, adapter):
        fake_bot = TLRPC.TL_user()
        fake_bot.id = 987654321
        fake_bot.username = "fast_answers"
        fake_bot.first_name = "Fast Answers"
        fake_bot.bot = True

        results = ArrayList()
        self._answer_by_id.clear()
        for answer, keywords, payload in answers:
            self._seq += 1
            res_id = ID_PREFIX + str(self._seq)
            self._answer_by_id[res_id] = payload
            res = TLRPC.TL_botInlineResult()
            res.id = res_id
            res.type = "article"
            res.title = answer
            res.description = keywords
            res.send_message = TLRPC.TL_botInlineMessageText()
            res.send_message.message = answer
            res.send_message.no_webpage = True
            results.add(res)

        try:
            set_private_field(adapter, "foundContextBot", fake_bot)
            set_private_field(adapter, "searchResultBotContext", results)
        except Exception:
            return
        for field in ("searchResultBotContextSwitch", "searchResultBotWebViewSwitch",
                      "hintHashtag", "lastText"):
            try:
                set_private_field(adapter, field, None)
            except Exception:
                pass
        try:
            adapter.notifyDataSetChanged()
        except Exception:
            pass
        try:
            delegate = get_private_field(adapter, "delegate")
            if delegate is not None:
                try:
                    method = delegate.getClass().getDeclaredMethod("needChangePanelVisibility", Boolean.TYPE)
                except Exception:
                    method = delegate.getClass().getMethod("needChangePanelVisibility", Boolean.TYPE)
                method.setAccessible(True)
                method.invoke(delegate, Boolean(True))
        except Exception:
            pass

    def pop_answer(self, res_id: str):
        return self._answer_by_id.pop(res_id, None)

# __DEX_BEGIN__
# PLACEHOLDER
# __DEX_END__
