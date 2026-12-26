from flask import Flask, render_template_string, request, redirect, url_for, session, jsonify, send_file, send_from_directory
from datetime import datetime, timedelta, timezone
from html import escape as html_escape
import os
import re
import time
import json
import logging
import random
import threading
import uuid
import urllib.request
from functools import wraps
from werkzeug.utils import secure_filename
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired

app = Flask(__name__)
# 限制整个请求体大小（略大于单个文件上限，给 multipart 头留空间）
app.config['MAX_CONTENT_LENGTH'] = 2 * 1024 * 1024

# ====================== 客户端版本信息（打开客户端时检测更新用） ======================
CLIENT_WINDOWS_VERSION = '2.2.1'
CLIENT_ANDROID_VERSION = '1.1.0'
CLIENT_WINDOWS_NOTES = '· 新增：托盘右键菜单新增「重启」选项，可一键重启客户端\n· 优化：修复已知问题，提升使用体验'

# ====================== 全局 UI 增强 ======================
# 统一注入：View Transitions、按钮 95% 按压回弹、输入框错误抖动、图片拉幕动画。
# 放在 after_request 里，避免逐个修改 49 个模板。
_GLOBAL_UI_STYLE = '''
<style id="dsh-global-ui">
.no-zoom, img.no-zoom { cursor: default !important; -webkit-touch-callout: none; }
@view-transition { navigation: auto; }
::view-transition-old(root) { animation: dsh-vt-out .18s ease both; }
::view-transition-new(root) { animation: dsh-vt-in .22s ease both; }
@keyframes dsh-vt-out { to { opacity: 0; transform: translateY(-6px) scale(.995); } }
@keyframes dsh-vt-in { from { opacity: 0; transform: translateY(6px) scale(.995); } }

.form-error { display: none; color: #e74c3c; font-size: 14px; font-weight: 700; text-align: center; margin: -10px 0 12px; }
@keyframes dsh-shake {
    0%, 100% { transform: translateX(0); }
    15% { transform: translateX(-8px); }
    30% { transform: translateX(8px); }
    45% { transform: translateX(-6px); }
    60% { transform: translateX(6px); }
    75% { transform: translateX(-3px); }
    90% { transform: translateX(3px); }
}
.shake { animation: dsh-shake .45s ease-in-out; }

button, .btn, .btn-custom, .btn-submit, .btn-logout, .menu-btn, .admin-btn,
.game-btn, .news-btn, .xian-btn, .operate-btn, .btn-download, .btn-confirm,
.btn-back, .btn-view, .btn-view-all, .btn-link-custom, .sidebar-item, .back-arrow,
input[type="submit"], input[type="button"] {
    transition: transform .2s cubic-bezier(.34, 1.56, .64, 1),
                background-color .2s ease, color .2s ease,
                box-shadow .2s ease, opacity .2s ease;
}
button:active, .btn:active, .btn-custom:active, .btn-submit:active,
.btn-logout:active, .menu-btn:active, .admin-btn:active, .game-btn:active,
.news-btn:active, .xian-btn:active, .operate-btn:active, .btn-download:active,
.btn-confirm:active, .btn-back:active, .btn-view:active, .btn-view-all:active,
.btn-link-custom:active, .sidebar-item:active, .back-arrow:active,
input[type="submit"]:active, input[type="button"]:active {
    transform: scale(.95) !important;
    transition-duration: .08s !important;
}

/* 新闻图片：像拉开幕布一样从左侧露出 */
.img-box img { animation: dsh-curtain .6s cubic-bezier(.22, .61, .36, 1) both; }
@keyframes dsh-curtain {
    from { clip-path: inset(0 100% 0 0); opacity: 0; transform: translateX(-10px); }
    to { clip-path: inset(-24px); opacity: 1; transform: translateX(0); }
}
.img-box img:nth-child(2) { animation-delay: .08s; }
.img-box img:nth-child(3) { animation-delay: .16s; }
.img-box img:nth-child(4) { animation-delay: .24s; }
.img-box img:nth-child(5) { animation-delay: .32s; }
.img-box img:nth-child(6) { animation-delay: .4s; }

.issue-note { margin-top: 6px; font-size: 12px; color: #bbb; text-align: center; }

/* 全局返回箭头统一为橙色（覆盖各页内联的蓝色） */
.back-arrow, .side-back, .back, a[aria-label="返回"], .topbar a:first-child { color: #e67e22 !important; }

/* 全局返回箭头固定在视口左上角，不随页面上下滚动而移动
   （客户端下载页的返回箭头在 sticky 顶栏内，已随顶栏固定） */
.back-arrow {
    position: fixed !important;
    top: 12px !important;
    left: 12px !important;
    z-index: 9999 !important;
    text-decoration: none !important;
}
/* 个人中心页原右上角的重复返回箭头隐藏，统一使用左上角固定箭头 */
.side-back { display: none !important; }

/* 全局 Toast：替代页面里的成功/错误横幅与原生 alert */
.mzxw-toast-wrap {
    position: fixed;
    top: 22px;
    left: 50%;
    transform: translateX(-50%);
    z-index: 2147483000;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 8px;
    width: max-content;
    max-width: 90vw;
    pointer-events: none;
}
.mzxw-toast {
    background: rgba(30, 30, 40, 0.92);
    color: #fff;
    padding: 11px 22px;
    border-radius: 12px;
    font-size: 14px;
    line-height: 1.6;
    text-align: center;
    max-width: 90vw;
    word-break: break-word;
    box-shadow: 0 8px 26px rgba(0,0,0,0.22);
    opacity: 0;
    transform: translateY(-12px) scale(.98);
    transition: opacity .22s ease, transform .22s ease;
    font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
}
.mzxw-toast.show { opacity: 1; transform: translateY(0) scale(1); }
.mzxw-toast.ok { background: rgba(26, 122, 62, 0.95); }
.mzxw-toast.err { background: rgba(192, 57, 43, 0.96); }

/* 全局网页内确认弹窗：替代浏览器原生 confirm */
.mzxw-confirm-mask {
    position: fixed;
    inset: 0;
    background: rgba(15, 23, 42, 0.5);
    display: none;
    align-items: center;
    justify-content: center;
    padding: 20px;
    z-index: 2147483001;
}
.mzxw-confirm-mask.show { display: flex; }
.mzxw-confirm-card {
    background: #fff;
    color: #222;
    border-radius: 16px;
    width: 100%;
    max-width: 400px;
    padding: 22px 20px 18px;
    box-shadow: 0 18px 50px rgba(0,0,0,0.28);
    box-sizing: border-box;
    font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    animation: mzxw-confirm-in .18s ease both;
}
@keyframes mzxw-confirm-in {
    from { opacity: 0; transform: translateY(8px) scale(.97); }
    to { opacity: 1; transform: translateY(0) scale(1); }
}
.mzxw-confirm-title { font-size: 17px; font-weight: 700; color: #1a3b8c; margin: 0 0 8px; }
.mzxw-confirm-msg { font-size: 14.5px; color: #333; line-height: 1.7; white-space: pre-wrap; word-break: break-word; margin: 0 0 18px; }
.mzxw-confirm-btns { display: flex; gap: 10px; justify-content: flex-end; }
.mzxw-confirm-btn {
    border: none;
    border-radius: 9px;
    padding: 9px 18px;
    font-size: 14px;
    font-weight: 600;
    cursor: pointer;
    touch-action: manipulation;
    transition: transform .15s ease, background-color .15s ease;
}
.mzxw-confirm-btn.cancel { background: #eef2ff; color: #1a3b8c; }
.mzxw-confirm-btn.ok { background: #1a3b8c; color: #fff; }
.mzxw-confirm-btn.ok.danger { background: #e74c3c; }
.mzxw-confirm-btn:active { transform: scale(.96); }

@media (prefers-reduced-motion: reduce) {
    ::view-transition-old(root), ::view-transition-new(root),
    .img-box img, .shake { animation: none; }
}
</style>
'''

_GLOBAL_UI_SCRIPT = '''
<script id="dsh-global-ui-js">
(function () {
    var ua = navigator.userAgent || '';
    var isIE = ua.indexOf('MSIE ') !== -1 || ua.indexOf('Trident/') !== -1;
    if (isIE && !document.getElementById('dsh-ie-tip')) {
        var tip = document.createElement('div');
        tip.id = 'dsh-ie-tip';
        tip.style.cssText = 'position:fixed;left:0;top:0;width:100%;height:100%;background:rgba(0,0,0,0.45);z-index:2147483647;';
        var card = document.createElement('div');
        card.style.cssText = 'width:90%;max-width:430px;margin:12vh auto 0;background:#fff;border-radius:14px;padding:24px;box-sizing:border-box;font-family:"Microsoft YaHei",Arial,sans-serif;box-shadow:0 12px 40px rgba(0,0,0,0.3);';
        card.innerHTML =
            '<h3 style="margin:0 0 12px;font-size:18px;color:#1a3b8c;">浏览器版本过低</h3>' +
            '<p style="margin:0 0 18px;font-size:14px;line-height:1.8;color:#333;">检测到您正在使用 Internet Explorer 浏览器。IE 已停止更新，本网站的图片、动画等功能可能无法正常显示。建议使用 Microsoft Edge 浏览器访问。</p>' +
            '<a href="https://www.microsoft.com/zh-cn/edge" target="_blank" rel="noopener" style="display:block;text-align:center;background:#1a3b8c;color:#ffffff;text-decoration:none;padding:11px 0;border-radius:8px;font-size:15px;">下载 Microsoft Edge</a>' +
            '<button type="button" id="dsh-ie-close" style="display:block;width:100%;margin-top:10px;padding:11px 0;border:1px solid #cccccc;background:#f5f5f5;color:#333333;border-radius:8px;font-size:15px;cursor:pointer;">继续访问</button>';
        tip.appendChild(card);
        document.body.appendChild(tip);
        var closeBtn = document.getElementById('dsh-ie-close');
        closeBtn.onclick = function () {
            if (tip.parentNode) { tip.parentNode.removeChild(tip); }
        };
        tip.onclick = function (ev) {
            if (ev.target === tip && tip.parentNode) { tip.parentNode.removeChild(tip); }
        };
    }

    var err = null;
    try {
        err = new URLSearchParams(window.location.search).get('error');
    } catch (e) {
        err = null;
    }
    if (!err) return;
    var box = document.getElementById('formError');
    if (!box) return;
    var messages = {
        bad: '考号、密码或姓名错误，请重新输入。',
        teacher_bad: '老师姓名、课目或密码错误，请重新输入。',
        emptypwd: '密码不能为空。',
        mismatch: '考号与姓名不匹配，或该账号不可注册。',
        pwdmismatch: '两次输入的密码不一致。',
        notfound: '老师信息不存在，请确认姓名和所教课目。'
    };
    box.textContent = messages[err] || '输入有误，请重新输入。';
    box.style.display = 'block';
    var inputs = document.querySelectorAll('form input');
    for (var i = 0; i < inputs.length; i++) {
        (function (el) {
            el.classList.remove('shake');
            void el.offsetWidth;
            el.classList.add('shake');
        })(inputs[i]);
    }
    var keepNext = null;
    try { keepNext = new URLSearchParams(window.location.search).get('next'); } catch (e) { keepNext = null; }
    if (window.history && history.replaceState) {
        if (keepNext) {
            history.replaceState({}, '', window.location.pathname + '?next=' + encodeURIComponent(keepNext));
        } else {
            history.replaceState({}, '', window.location.pathname);
        }
    }
})();
/* 全局返回箭头：按页面层级返回上一级页面（不使用浏览历史） */
(function () {
    /* 通过主页侧边栏进入的页面：标记只消费一次；同时参考来源页面，返回箭头统一回到 /home */
    var CAME_FROM_HOME = (function () {
        var flagged = false;
        try {
            if (sessionStorage.getItem('mzxwFromHome') === '1') { flagged = true; }
            sessionStorage.removeItem('mzxwFromHome');
        } catch (e) {}
        if (flagged) { return true; }
        try {
            var ref = document.referrer || '';
            if (ref) {
                var u = new URL(ref, window.location.href);
                if (u.origin === window.location.origin) {
                    var rp = u.pathname || '/';
                    while (rp.length > 1 && rp.charAt(rp.length - 1) === '/') { rp = rp.slice(0, -1); }
                    if (rp === '/home' || rp === '/') { return true; }
                }
            }
        } catch (e2) {}
        return false;
    })();
    var PARENTS = {
        '/login_page': '/',
        '/login_page_teacher': '/',
        '/ban': '/login_page',
        '/mzxw_download': '/more',
        '/card': '/home',
        '/news': '/home',
        '/news_formal': '/news',
        '/news_rule': '/news',
        '/xian': '/more',
        '/change_pwd': '/user',
        '/user': '/home',
        '/update_log': '/home',
        '/upload': '/more',
        '/settings': '/user',
        '/txzp': '/more',
        '/txsp': '/more',
        '/more': '/home',
        '/history_admin': '/more',
        '/admin': '/home',
        '/admin/ip': '/admin',
        '/noalladmin': '/home',
        '/admin/op': '/admin',
        '/admin/ban': '/admin',
        '/admin/password': '/admin',
        '/admin/popup': '/admin'
    };
    function parentOf(el) {
        var path = window.location.pathname || '/';
        while (path.length > 1 && path.charAt(path.length - 1) === '/') { path = path.slice(0, -1); }
        if (CAME_FROM_HOME && path !== '/home' && path !== '/') return '/home';
        if (PARENTS[path]) return PARENTS[path];
        var href = '';
        try { href = (el && el.getAttribute) ? (el.getAttribute('href') || '') : ''; } catch (e) {}
        if (href && href.indexOf('javascript:') !== 0 && href.indexOf('#') !== 0) return href;
        return '/home';
    }
    function goBack(ev) {
        if (ev) { ev.preventDefault(); ev.stopPropagation(); }
        window.location.href = parentOf(this);
    }
    var sels = ['.back-arrow', '.side-back', '.back', 'a[aria-label="返回"]'];
    var seen = [];
    sels.forEach(function (sel) {
        var els = document.querySelectorAll(sel);
        for (var i = 0; i < els.length; i++) {
            var el = els[i];
            if ((el.textContent || '').trim().indexOf('←') === -1) continue;
            if (seen.indexOf(el) !== -1) continue;
            seen.push(el);
            el.setAttribute('href', parentOf(el));
            /* 用 onclick 覆盖原有内联事件，直接跳到上一级页面 */
            el.onclick = goBack;
        }
    });
    /* topbar 里的“← 返回主页 / ← 返回XXX”文字链接也一并处理 */
    var tops = document.querySelectorAll('.topbar a');
    for (var j = 0; j < tops.length; j++) {
        var t = tops[j];
        if ((t.textContent || '').trim().indexOf('←') === 0 && seen.indexOf(t) === -1) {
            seen.push(t);
            t.setAttribute('href', parentOf(t));
            t.onclick = goBack;
        }
    }
})();
/* 全局 Toast 与网页内确认弹窗：替代原生 alert / confirm，以及页面顶部的结果横幅 */
(function () {
    var toastWrap = null;
    var toastQueue = [];
    var toastShowing = false;

    function ensureToastWrap() {
        if (!toastWrap) {
            toastWrap = document.createElement('div');
            toastWrap.className = 'mzxw-toast-wrap';
            toastWrap.id = 'mzxwToastWrap';
            document.body.appendChild(toastWrap);
        }
        return toastWrap;
    }
    function runToastQueue() {
        if (toastShowing || !toastQueue.length) return;
        toastShowing = true;
        var item = toastQueue.shift();
        var el = document.createElement('div');
        el.className = 'mzxw-toast' + (item.type ? ' ' + item.type : '');
        el.textContent = item.msg;
        ensureToastWrap().appendChild(el);
        requestAnimationFrame(function () { el.classList.add('show'); });
        setTimeout(function () {
            el.classList.remove('show');
            setTimeout(function () {
                if (el.parentNode) el.parentNode.removeChild(el);
                toastShowing = false;
                runToastQueue();
            }, 240);
        }, item.duration || 2400);
    }
    window.mzxwToast = function (msg, type) {
        msg = String(msg == null ? '' : msg).trim();
        if (!msg) return;
        if (type !== 'ok' && type !== 'err') type = '';
        toastQueue.push({ msg: msg, type: type });
        runToastQueue();
    };
    function flushDataToasts() {
        var els = document.querySelectorAll('[data-ui-toast]');
        for (var i = 0; i < els.length; i++) {
            var el = els[i];
            var type = el.getAttribute('data-ui-toast') || '';
            var msg = (el.textContent || '').trim();
            if (el.parentNode) el.parentNode.removeChild(el);
            if (msg) window.mzxwToast(msg, type === 'err' ? 'err' : 'ok');
        }
    }

    var confirmMask = null, confirmMsgEl = null, confirmOkBtn = null, confirmOnOk = null;
    function ensureConfirm() {
        if (confirmMask) return;
        confirmMask = document.createElement('div');
        confirmMask.className = 'mzxw-confirm-mask';
        confirmMask.id = 'mzxwConfirmMask';
        confirmMask.innerHTML =
            '<div class="mzxw-confirm-card" role="alertdialog" aria-modal="true">' +
                '<div class="mzxw-confirm-title">请确认</div>' +
                '<div class="mzxw-confirm-msg"></div>' +
                '<div class="mzxw-confirm-btns">' +
                    '<button type="button" class="mzxw-confirm-btn cancel">取消</button>' +
                    '<button type="button" class="mzxw-confirm-btn ok danger">确定</button>' +
                '</div>' +
            '</div>';
        document.body.appendChild(confirmMask);
        confirmMsgEl = confirmMask.querySelector('.mzxw-confirm-msg');
        confirmOkBtn = confirmMask.querySelector('.mzxw-confirm-btn.ok');
        var cancelBtn = confirmMask.querySelector('.mzxw-confirm-btn.cancel');
        cancelBtn.onclick = function () { closeConfirm(false); };
        confirmOkBtn.onclick = function () { closeConfirm(true); };
        confirmMask.onclick = function (ev) { if (ev.target === confirmMask) closeConfirm(false); };
        document.addEventListener('keydown', function (ev) {
            if ((ev.key === 'Escape' || ev.keyCode === 27) && confirmMask.classList.contains('show')) {
                ev.preventDefault();
                closeConfirm(false);
            }
        });
    }
    function closeConfirm(ok) {
        if (!confirmMask) return;
        confirmMask.classList.remove('show');
        var cb = confirmOnOk;
        confirmOnOk = null;
        if (ok && cb) { try { cb(); } catch (e) {} }
    }
    window.mzxwConfirm = function (message, onOk, options) {
        ensureConfirm();
        options = options || {};
        confirmMsgEl.textContent = String(message || '确定执行此操作吗？');
        confirmOkBtn.textContent = options.okText || '确定';
        confirmOkBtn.className = 'mzxw-confirm-btn ok' + (options.danger === false ? '' : ' danger');
        confirmOnOk = onOk || null;
        confirmMask.classList.add('show');
        setTimeout(function () { try { confirmOkBtn.focus(); } catch (e) {} }, 30);
    };

    function findConfirmTarget(node) {
        var t = node;
        while (t && t !== document && t.nodeType === 1) {
            if (t.hasAttribute && t.hasAttribute('data-confirm')) return t;
            t = t.parentNode;
        }
        return null;
    }
    function onDocClick(ev) {
        var t = findConfirmTarget(ev.target);
        if (!t) return;
        /* 带 data-confirm 的表单：点击其提交按钮时不要在这里拦截（否则只会点到 form 本身，表单不会提交），
           放行后由下面的 submit 事件统一弹确认框 */
        if (t.tagName === 'FORM') return;
        if (t.getAttribute('data-confirm-bypass') === '1') {
            t.removeAttribute('data-confirm-bypass');
            return;
        }
        ev.preventDefault();
        ev.stopPropagation();
        if (ev.stopImmediatePropagation) ev.stopImmediatePropagation();
        var message = t.getAttribute('data-confirm') || '确定执行此操作吗？';
        window.mzxwConfirm(message, function () {
            t.setAttribute('data-confirm-bypass', '1');
            try {
                t.click();
            } catch (e) {
                t.removeAttribute('data-confirm-bypass');
                if (t.tagName === 'A' && t.href) window.location.href = t.href;
            }
        });
    }
    function onDocSubmit(ev) {
        var f = ev.target;
        if (!f || f.tagName !== 'FORM' || !f.hasAttribute || !f.hasAttribute('data-confirm')) return;
        if (f.getAttribute('data-confirm-bypass') === '1') {
            f.removeAttribute('data-confirm-bypass');
            return;
        }
        ev.preventDefault();
        ev.stopPropagation();
        var message = f.getAttribute('data-confirm') || '确定执行此操作吗？';
        window.mzxwConfirm(message, function () {
            f.setAttribute('data-confirm-bypass', '1');
            try {
                if (typeof f.requestSubmit === 'function') { f.requestSubmit(); }
                else { f.submit(); }
            } catch (e) {
                f.removeAttribute('data-confirm-bypass');
                f.submit();
            }
        });
    }
    document.addEventListener('click', onDocClick, true);
    document.addEventListener('submit', onDocSubmit, true);

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', flushDataToasts);
    } else {
        flushDataToasts();
    }
})();
</script>
'''

_REMEMBER_SCRIPT = """
<script id="mzxw-remember">
(function () {
    if (!window.fetch || !window.Promise) { return; }
    var KEY = 'mzxw_remember_identity';
    var auth = window.__MZXW_AUTH__ || {};

    function clearToken() {
        try { localStorage.removeItem(KEY); } catch (e) {}
    }
    function readToken() {
        try { return localStorage.getItem(KEY) || ''; } catch (e) { return ''; }
    }

    // 打开退出登录页时先删除本地身份，避免退出后又被自动恢复
    if (auth.path === '/logout') { clearToken(); }

    // 已登录：把服务端签发的身份令牌保存到 localStorage
    if (auth.logged_in && auth.token) {
        try { localStorage.setItem(KEY, auth.token); } catch (e) {}
    }

    window.mzxwLogout = function () {
        clearToken();
        location.href = auth.logout_url || '/logout';
    };

    if (auth.logged_in) { return; }

    // 未登录：只有停留在登录/注册页时才尝试恢复，避免影响公开页面
    var token = readToken();
    if (!token || !auth.restore_url) { return; }

    var path = auth.path || location.pathname;
    var pages = auth.login_paths || [];
    var onLoginPage = false;
    for (var i = 0; i < pages.length; i++) {
        if (path === pages[i]) { onLoginPage = true; break; }
    }
    if (!onLoginPage) { return; }

    fetch(auth.restore_url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token: token }),
        credentials: 'same-origin'
    }).then(function (r) {
        if (!r.ok) { return { ok: false }; }
        return r.json().catch(function () { return { ok: false }; });
    }).then(function (data) {
        if (data && data.ok) {
            location.replace(auth.next_url || auth.home_url || '/home');
        } else {
            clearToken();
        }
    }).catch(function () {});
})();
</script>
"""

# ====================== 安卓客户端网页内更新提示 ======================
# 老版本安卓 App 本身没有内置更新检测：这里按 UA（WeeklyNewsApp/x.y）识别，
# 版本低于 CLIENT_ANDROID_VERSION 时在页面底部弹更新卡片，点「立即更新」下载新版 APK。
def _client_ver_tuple(text):
    parts = []
    for piece in str(text or '').strip().lstrip('vV').split('.'):
        digits = ''
        for ch in piece:
            if ch.isdigit():
                digits += ch
            else:
                break
        parts.append(int(digits or 0))
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def _build_android_update_html(current_ver):
    latest = CLIENT_ANDROID_VERSION
    apk_url = '/static/mzxw_app.apk?v=' + latest
    title = '发现新版本 v%s' % latest
    sub = '当前版本 v%s · 每周新闻' % current_ver
    desc = '新版安装包下载完成后，请先卸载旧版，再安装新版。账号和网站数据都在服务器上，不受影响。'
    js = (
        '(function(){var box=document.getElementById("mzxw-android-update");if(!box)return;'
        'try{if(sessionStorage.getItem("mzxw_android_update_later")==="' + latest + '"){box.parentNode&&box.parentNode.removeChild(box);return;}}catch(e){}'
        'var later=document.getElementById("mzxw-android-update-later");'
        'var go=document.getElementById("mzxw-android-update-go");'
        'if(later)later.onclick=function(){try{sessionStorage.setItem("mzxw_android_update_later","' + latest + '");}catch(e){}'
        'box.parentNode&&box.parentNode.removeChild(box);};'
        'if(go)go.onclick=function(){try{var btns=document.getElementById("mzxw-android-update-btns");'
        'if(btns)btns.innerHTML="<div style=\\"flex:1;text-align:center;font-size:13px;color:#1a3b8c;padding:10px 0;\\">正在下载新版安装包…下载完成后请先卸载旧版再安装</div>";'
        '}catch(e){}try{location.href="' + apk_url + '";}catch(e){}};})();'
    )
    return (
        '<div id="mzxw-android-update" style="position:fixed;left:12px;right:12px;bottom:16px;z-index:2147483000;'
        'max-width:560px;margin:0 auto;background:#fff;border-radius:16px;padding:16px 16px 14px;'
        'box-shadow:0 10px 34px rgba(15,35,70,.28);font-family:\'Microsoft YaHei\',system-ui,-apple-system,sans-serif;color:#1f2937;">'
        '<div style="font-size:17px;font-weight:700;margin-bottom:4px;">' + title + '</div>'
        '<div style="font-size:12px;color:#6b7280;margin-bottom:8px;">' + sub + '</div>'
        '<div style="font-size:13px;line-height:1.65;color:#374151;margin-bottom:12px;">' + desc + '</div>'
        '<div id="mzxw-android-update-btns" style="display:flex;gap:10px;">'
        '<button id="mzxw-android-update-later" type="button" style="flex:1;height:42px;border:0;border-radius:10px;'
        'background:#f1f3f7;color:#4b5563;font-size:14px;cursor:pointer;">稍后再说</button>'
        '<button id="mzxw-android-update-go" type="button" style="flex:1.4;height:42px;border:0;border-radius:10px;'
        'background:#1a3b8c;color:#fff;font-size:14px;font-weight:600;cursor:pointer;">立即更新</button>'
        '</div>'
        '<script>' + js + '</script>'
        '</div>'
    )


# ====================== 全站新版 / 旧版视觉切换 ======================
# 个人中心可选择「新版」或「旧版」：新版注入下面这套统一皮肤；旧版保持原有页面样式。
_NEW_UI_STYLE = '''
<style id="mzxw-new-ui">
[data-ui="new"] body {
    background: linear-gradient(135deg, #eef4ff 0%, #e6efff 48%, #f4f7ff 100%) !important;
    background-size: auto !important;
    animation: none !important;
}
[data-ui="new"][data-theme="dark"] body {
    background: linear-gradient(135deg, #0f172a 0%, #16213c 55%, #1a2746 100%) !important;
}
[data-ui="new"] .navbar-custom, [data-ui="new"] .footer-custom {
    background: rgba(255,255,255,0.76) !important;
    color: #64748b !important;
    border-color: rgba(26,59,140,0.08) !important;
    backdrop-filter: blur(12px);
    -webkit-backdrop-filter: blur(12px);
}
[data-ui="new"] .navbar-custom a { color: #46577d !important; background: rgba(255,255,255,.8) !important; border-radius: 11px !important; }
[data-ui="new"] .navbar-custom a:hover { background: #eaf0ff !important; color: #1a3b8c !important; }
[data-ui="new"] .footer-custom a { color: #64748b !important; }
[data-ui="new"] .back-arrow {
    color: #46577d !important;
    background: rgba(255,255,255,.86) !important;
    border: 1px solid rgba(26,59,140,.10) !important;
    border-radius: 999px !important;
    padding: 7px 14px !important;
    box-shadow: 0 4px 14px rgba(26,59,140,.07) !important;
    font-size: 15px !important;
}
[data-ui="new"] .back-arrow:active { background: #eaf0ff !important; }

/* 卡片统一圆角与柔和阴影 */
[data-ui="new"] .main-card, [data-ui="new"] .login-card, [data-ui="new"] .reg-card,
[data-ui="new"] .pwd-card, [data-ui="new"] .settings-card, [data-ui="new"] .feedback-card,
[data-ui="new"] .container-box, [data-ui="new"] .admin-card, [data-ui="new"] .filter-section,
[data-ui="new"] .card-item, [data-ui="new"] .pc-card, [data-ui="new"] .cl-card,
[data-ui="new"] .pm-card, [data-ui="new"] .upload-card, [data-ui="new"] .ban-card,
[data-ui="new"] .info-card, [data-ui="new"] .card-box, [data-ui="new"] .panel {
    background: rgba(255,255,255,0.96) !important;
    border: 1px solid rgba(26,59,140,0.08) !important;
    border-radius: 20px !important;
    box-shadow: 0 12px 36px rgba(26,59,140,0.08) !important;
}
[data-ui="new"][data-theme="dark"] .main-card, [data-ui="new"][data-theme="dark"] .login-card,
[data-ui="new"][data-theme="dark"] .reg-card, [data-ui="new"][data-theme="dark"] .pwd-card,
[data-ui="new"][data-theme="dark"] .settings-card, [data-ui="new"][data-theme="dark"] .feedback-card,
[data-ui="new"][data-theme="dark"] .container-box, [data-ui="new"][data-theme="dark"] .admin-card,
[data-ui="new"][data-theme="dark"] .filter-section, [data-ui="new"][data-theme="dark"] .card-item,
[data-ui="new"][data-theme="dark"] .pc-card, [data-ui="new"][data-theme="dark"] .cl-card,
[data-ui="new"][data-theme="dark"] .pm-card, [data-ui="new"][data-theme="dark"] .upload-card,
[data-ui="new"][data-theme="dark"] .ban-card, [data-ui="new"][data-theme="dark"] .info-card,
[data-ui="new"][data-theme="dark"] .card-box, [data-ui="new"][data-theme="dark"] .panel {
    background: rgba(27,36,58,0.96) !important;
    border-color: rgba(255,255,255,0.08) !important;
    box-shadow: 0 18px 50px rgba(0,0,0,0.42) !important;
    color: #e2e8f0 !important;
}
[data-ui="new"][data-theme="dark"] .navbar-custom, [data-ui="new"][data-theme="dark"] .footer-custom {
    background: rgba(27,36,58,0.86) !important;
    color: #94a3b8 !important;
}
[data-ui="new"][data-theme="dark"] .navbar-custom a {
    color: #cbd5e1 !important;
    background: rgba(255,255,255,0.06) !important;
}
[data-ui="new"][data-theme="dark"] .back-arrow {
    background: rgba(35,46,72,0.9) !important;
    color: #cbd5e1 !important;
    border-color: rgba(255,255,255,0.08) !important;
}

/* 标题 */
[data-ui="new"] .main-card .main-title, [data-ui="new"] .login-card > .login-title,
[data-ui="new"] .reg-title, [data-ui="new"] .pwd-title, [data-ui="new"] .settings-title,
[data-ui="new"] .feedback-title, [data-ui="new"] .page-title, [data-ui="new"] .admin-title,
[data-ui="new"] .news-title, [data-ui="new"] .section-title, [data-ui="new"] .pc-title,
[data-ui="new"] .cl-title, [data-ui="new"] .pm-title, [data-ui="new"] .user-name {
    color: #172f66 !important;
    font-weight: 800 !important;
    letter-spacing: .3px !important;
}
[data-ui="new"] .more-hero .page-title { color: #fff !important; }
[data-ui="new"][data-theme="dark"] .main-card .main-title,
[data-ui="new"][data-theme="dark"] .login-card > .login-title,
[data-ui="new"][data-theme="dark"] .reg-title, [data-ui="new"][data-theme="dark"] .pwd-title,
[data-ui="new"][data-theme="dark"] .settings-title, [data-ui="new"][data-theme="dark"] .feedback-title,
[data-ui="new"][data-theme="dark"] .page-title, [data-ui="new"][data-theme="dark"] .admin-title,
[data-ui="new"][data-theme="dark"] .news-title, [data-ui="new"][data-theme="dark"] .section-title,
[data-ui="new"][data-theme="dark"] .pc-title, [data-ui="new"][data-theme="dark"] .cl-title,
[data-ui="new"][data-theme="dark"] .pm-title, [data-ui="new"][data-theme="dark"] .user-name {
    color: #eef2ff !important;
}

/* 表单控件 */
[data-ui="new"] .form-control, [data-ui="new"] .pwd-input, [data-ui="new"] .captcha-input,
[data-ui="new"] input[type="text"], [data-ui="new"] input[type="password"],
[data-ui="new"] input[type="number"], [data-ui="new"] select, [data-ui="new"] textarea {
    border-radius: 12px !important;
    background: #f8faff !important;
    border: 1px solid #dce5f5 !important;
    color: #1e293b !important;
    padding: 10px 14px;
    box-shadow: none !important;
    outline: none;
    transition: border-color .18s, box-shadow .18s;
}
[data-ui="new"] .form-control:focus, [data-ui="new"] input:focus,
[data-ui="new"] select:focus, [data-ui="new"] textarea:focus {
    border-color: #3b82f6 !important;
    box-shadow: 0 0 0 3px rgba(59,130,246,0.14) !important;
    background: #fff !important;
}
[data-ui="new"][data-theme="dark"] .form-control,
[data-ui="new"][data-theme="dark"] .pwd-input,
[data-ui="new"][data-theme="dark"] .captcha-input,
[data-ui="new"][data-theme="dark"] input[type="text"],
[data-ui="new"][data-theme="dark"] input[type="password"],
[data-ui="new"][data-theme="dark"] input[type="number"],
[data-ui="new"][data-theme="dark"] select,
[data-ui="new"][data-theme="dark"] textarea {
    background: rgba(255,255,255,0.06) !important;
    border-color: rgba(255,255,255,0.13) !important;
    color: #e8ecf6 !important;
}
[data-ui="new"][data-theme="dark"] .form-control:focus,
[data-ui="new"][data-theme="dark"] input:focus,
[data-ui="new"][data-theme="dark"] select:focus,
[data-ui="new"][data-theme="dark"] textarea:focus {
    background: rgba(255,255,255,0.09) !important;
    border-color: #60a5fa !important;
}

/* 主按钮 */
[data-ui="new"] .btn, [data-ui="new"] .btn-primary, [data-ui="new"] .btn-custom,
[data-ui="new"] .btn-submit, [data-ui="new"] .admin-btn,
[data-ui="new"] .game-btn, [data-ui="new"] .news-btn, [data-ui="new"] .xian-btn,
[data-ui="new"] .operate-btn, [data-ui="new"] .btn-download, [data-ui="new"] .btn-confirm,
[data-ui="new"] .pm-btn, [data-ui="new"] .cl-btn, [data-ui="new"] input[type="submit"] {
    background: linear-gradient(125deg, #1e3a8a, #2455c4 55%, #3b82f6) !important;
    color: #fff !important;
    border: none !important;
    border-radius: 13px !important;
    box-shadow: 0 8px 20px rgba(37,99,235,0.22) !important;
    font-weight: 700 !important;
    cursor: pointer;
}
[data-ui="new"] .btn:hover, [data-ui="new"] .btn-primary:hover,
[data-ui="new"] .btn-custom:hover, [data-ui="new"] .btn-submit:hover,
[data-ui="new"] .admin-btn:hover,
[data-ui="new"] .pm-btn:hover, [data-ui="new"] .cl-btn:hover {
    box-shadow: 0 12px 28px rgba(37,99,235,0.32) !important;
    transform: translateY(-1px);
}
[data-ui="new"] .btn-danger, [data-ui="new"] .btn-outline-danger, [data-ui="new"] .btn-logout {
    background: #fff2f2 !important;
    color: #c2414b !important;
    border: 1px solid rgba(231,76,60,0.22) !important;
    box-shadow: none !important;
}
[data-ui="new"] .btn-secondary, [data-ui="new"] .btn-outline-secondary, [data-ui="new"] .btn-light,
[data-ui="new"] .btn-warning {
    background: #eef2fa !important;
    color: #64748b !important;
    border: 1px solid rgba(26,59,140,0.08) !important;
    box-shadow: none !important;
}
[data-ui="new"][data-theme="dark"] .btn-danger,
[data-ui="new"][data-theme="dark"] .btn-outline-danger,
[data-ui="new"][data-theme="dark"] .btn-logout,
[data-ui="new"][data-theme="dark"] .btn-secondary,
[data-ui="new"][data-theme="dark"] .btn-outline-secondary,
[data-ui="new"][data-theme="dark"] .btn-light,
[data-ui="new"][data-theme="dark"] .btn-warning {
    background: rgba(255,255,255,0.08) !important;
    color: #cbd5e1 !important;
    border-color: rgba(255,255,255,0.1) !important;
}

/* 细节 */
[data-ui="new"] .card-item { transition: transform .18s, box-shadow .18s; }
[data-ui="new"] .card-item:hover { transform: translateY(-2px); box-shadow: 0 16px 40px rgba(26,59,140,0.13) !important; }
[data-ui="new"] .badge, [data-ui="new"] .pc-tag, [data-ui="new"] .perm-badge {
    border-radius: 999px !important;
    font-weight: 600 !important;
}
[data-ui="new"] hr { border-color: rgba(26,59,140,0.09) !important; }
[data-ui="new"] table { border-color: rgba(26,59,140,0.09) !important; }
[data-ui="new"] .table th { background: #eef4ff !important; color: #46577d !important; border-color: rgba(26,59,140,0.09) !important; }
[data-ui="new"][data-theme="dark"] .table th { background: rgba(255,255,255,0.06) !important; color: #cbd5e1 !important; }
[data-ui="new"] .table td, [data-ui="new"] .table th { border-color: rgba(26,59,140,0.08) !important; }
[data-ui="new"][data-theme="dark"] .table td { color: #cbd5e1 !important; border-color: rgba(255,255,255,0.07) !important; }
</style>
'''

# 旧版模式下，让已重做的几个页面恢复接近旧版的观感
_OLD_UI_COMPAT = '''
<style id="mzxw-old-compat">
[data-ui="old"] body {
    background: linear-gradient(-45deg, #f0f4f8, #e6f0ff, #d4e4ff, #f0f4f8) !important;
    background-size: 400% 400% !important;
    animation: gradientBG 10s ease infinite !important;
}
[data-ui="old"][data-theme="dark"] body {
    background: linear-gradient(-45deg, #1a1a2e, #16213e, #0f3460, #1a1a2e) !important;
}
[data-ui="old"] .home-topbar, [data-ui="old"] .home-footer {
    background: #333 !important;
    color: #aaa !important;
    border-color: #444 !important;
    backdrop-filter: none !important;
    padding: 12px 20px !important;
}
[data-ui="old"] .home-footer { font-size: 14px !important; padding: 15px 20px !important; }
/* 侧边栏折叠时给左上角悬浮按钮留出空间，避免压住品牌图标 */
html[data-ui="old"].sidebar-collapsed .home-topbar { padding-left: 68px !important; }
[data-ui="old"] .home-topbar .home-brand {
    padding: 0 !important;
    font-weight: 600 !important;
    font-size: 16px !important;
}
[data-ui="old"] .home-topbar .home-brand img { width: 28px !important; height: 28px !important; }
[data-ui="old"] .home-topbar a {
    color: #fff !important;
    background: transparent !important;
    border: none !important;
    box-shadow: none !important;
    font-size: 15px !important;
    font-weight: 400 !important;
    padding: 8px 16px !important;
}
[data-ui="old"] .home-footer a {
    color: #aaa !important;
    background: transparent !important;
    border: none !important;
    box-shadow: none !important;
    font-size: 14px !important;
    font-weight: 400 !important;
    padding: 0 !important;
}
[data-ui="old"] .home-footer a:hover { color: #fff !important; }
[data-ui="old"] .home-hero {
    background: transparent !important;
    box-shadow: none !important;
    padding: 0 !important;
    border-radius: 0 !important;
}
[data-ui="old"] .home-hero::before, [data-ui="old"] .home-hero::after { display: none !important; }
[data-ui="old"] .home-hero-eyebrow, [data-ui="old"] .home-hero-sub { display: none !important; }
[data-ui="old"] .welcome-text {
    color: #1a3b8c !important;
    text-align: center !important;
    font-size: 30px !important;
}
[data-ui="old"] .home-grid { display: flex !important; flex-direction: column !important; align-items: center !important; gap: 16px !important; }
[data-ui="old"] .home-tile {
    max-width: 320px !important;
    min-height: 56px !important;
    flex-direction: row !important;
    align-items: center !important;
    justify-content: center !important;
    padding: 12px 20px !important;
    border-radius: 16px !important;
    background: #1a3b8c !important;
    border: none !important;
    box-shadow: 0 4px 12px rgba(0,0,0,.1) !important;
}
[data-ui="old"] .home-tile-icon, [data-ui="old"] .home-tile-desc, [data-ui="old"] .home-tile-arrow { display: none !important; }
[data-ui="old"] .home-tile-title { color: #fff !important; font-size: 18px !important; font-weight: 400 !important; text-align: center !important; }
[data-ui="old"] .home-tile.locked { background: #8a9bb8 !important; }
[data-ui="old"] .home-actions {
    justify-content: center !important;
    margin-top: 5px !important;
}
[data-ui="old"] .btn-logout {
    width: 100% !important;
    max-width: 320px !important;
    padding: 12px 30px !important;
    font-size: 16px !important;
    font-weight: 400 !important;
    background: #e74c3c !important;
    color: #fff !important;
    border: none !important;
    border-radius: 10px !important;
}
[data-ui="old"] .entry-hero { background: #fff !important; padding: 30px 20px 0 !important; }
[data-ui="old"] .entry-hero::before, [data-ui="old"] .entry-hero::after { display: none !important; }
[data-ui="old"] .entry-eyebrow, [data-ui="old"] .main-subtitle { display: none !important; }
[data-ui="old"] .entry-logo-wrap { background: transparent !important; border: none !important; box-shadow: none !important; width: 70px !important; height: 70px !important; margin-bottom: 0 !important; }
[data-ui="old"] .avatar-img { width: 70px !important; height: 70px !important; }
[data-ui="old"] .main-title { color: #1a3b8c !important; font-size: 32px !important; }
[data-ui="old"] .btn-custom { background: #1a3b8c !important; box-shadow: none !important; border-radius: 30px !important; }
[data-ui="old"] .btn-custom .btn-arrow, [data-ui="old"] .entry-foot { display: none !important; }
[data-ui="old"] .lp-hero { background: #fff !important; padding: 0 0 10px !important; }
[data-ui="old"] .lp-hero::before, [data-ui="old"] .lp-brand, [data-ui="old"] .lp-hero-sub { display: none !important; }
[data-ui="old"] .login-title { color: #1a3b8c !important; text-align: center !important; font-size: 34px !important; margin-bottom: 20px !important; }
[data-ui="old"] .lp-field label { display: none !important; }
[data-ui="old"] .lp-field { margin-bottom: 14px !important; }
[data-ui="old"] .lp-back { font-size: 24px !important; padding: 4px 10px !important; border-radius: 8px !important; background: transparent !important; border: none !important; box-shadow: none !important; color: #e67e22 !important; font-weight: 400 !important; }
[data-ui="old"] .warning-text { background: transparent !important; border: none !important; padding: 0 !important; color: #e74c3c !important; text-align: center !important; font-weight: 400 !important; }
[data-ui="old"] .lp-tip { background: transparent !important; border: none !important; padding: 0 !important; color: #e67e22 !important; text-align: center !important; font-weight: 400 !important; }
[data-ui="old"] .teacher-link { background: transparent !important; border: none !important; color: #e67e22 !important; text-decoration: underline !important; font-size: 14px !important; font-weight: 400 !important; }
[data-ui="old"] .btn-submit { background: #1a3b8c !important; box-shadow: none !important; border-radius: 10px !important; }
[data-ui="old"] .more-topbar, [data-ui="old"] .more-eyebrow,
[data-ui="old"] .menu-btn-icon, [data-ui="old"] .menu-btn-desc,
[data-ui="old"] .menu-btn-arrow { display: none !important; }
[data-ui="old"] .more-hero { background: transparent !important; box-shadow: none !important; padding: 0 !important; margin-bottom: 14px !important; text-align: center !important; }
[data-ui="old"] .page-title { color: #1a3b8c !important; }
[data-ui="old"] .perm-badge { background: #eef2ff !important; color: #1a3b8c !important; border: none !important; }
[data-ui="old"] .more-grid { display: flex !important; flex-direction: column !important; align-items: center !important; gap: 14px !important; }
[data-ui="old"] .menu-btn {
    max-width: 320px !important; min-height: 56px !important;
    flex-direction: row !important; align-items: center !important; justify-content: center !important;
    padding: 12px 20px !important; border-radius: 16px !important;
    background: #1a3b8c !important; color: #fff !important; border: none !important;
    box-shadow: 0 4px 12px rgba(0,0,0,.1) !important;
}
[data-ui="old"] .menu-btn-title { color: #fff !important; font-size: 18px !important; font-weight: 400 !important; }
[data-ui="old"] .menu-btn.locked { background: #8a9bb8 !important; }
/* 旧版师生档案：还原经典卡片与检索栏 */
[data-ui="old"] .ar-wrap { max-width: none !important; padding: 15px 10px 30px !important; }
[data-ui="old"] .back-arrow {
    position: absolute !important; top: 20px !important; left: 20px !important;
    font-size: 28px !important; font-weight: 400 !important; color: #1a3b8c !important;
    padding: 6px 12px !important; border: none !important; border-radius: 8px !important;
    background: transparent !important; box-shadow: none !important;
}
[data-ui="old"] .ar-header-left { display: block !important; text-align: center !important; }
[data-ui="old"] .ar-header {
    background: transparent !important; box-shadow: none !important;
    display: block !important; padding: 0 0 8px !important; margin-bottom: 0 !important;
    overflow: visible !important;
}
[data-ui="old"] .ar-header::before, [data-ui="old"] .ar-header::after,
[data-ui="old"] .ar-brand, [data-ui="old"] .ar-header-sub { display: none !important; }
[data-ui="old"] .ar-title {
    font-size: 30px !important; font-weight: bold !important; color: #1a3b8c !important;
    text-align: center !important; margin: 0 0 18px !important;
}
[data-ui="old"] .ar-header-right { display: flex !important; justify-content: center !important; margin: -4px 0 18px !important; }
[data-ui="old"] .ar-video-btn {
    background: #1a3b8c !important; border: none !important; border-radius: 999px !important;
    color: #fff !important; font-size: 15px !important; font-weight: 700 !important;
    padding: 9px 28px !important; box-shadow: 0 4px 12px rgba(26,59,140,.25) !important;
}
[data-ui="old"] .ar-filter {
    flex-direction: column !important; align-items: stretch !important;
    padding: 15px !important; margin-bottom: 20px !important;
    background: #fff !important; border: none !important; border-radius: 12px !important;
    box-shadow: 0 2px 10px rgba(0,0,0,.06) !important;
}
[data-ui="old"] .ar-search {
    flex: 1 !important; min-width: 150px !important; background: transparent !important;
    border: none !important; padding: 0 !important; box-shadow: none !important;
}
[data-ui="old"] .ar-search svg { display: none !important; }
[data-ui="old"] .ar-search input {
    height: 38px !important; padding: 0 12px !important;
    border: 1px solid #ddd !important; border-radius: 8px !important;
    background: #fff !important; font-size: 15px !important; color: #333 !important;
}
[data-ui="old"] .ar-tabs, [data-ui="old"] .ar-result-bar { display: none !important; }
[data-ui="old"] .ar-select-old { display: flex !important; align-items: center !important; gap: 10px !important; flex-wrap: wrap !important; }
[data-ui="old"] .ar-select-old label { font-size: 15px !important; font-weight: bold !important; color: #333 !important; margin: 0 !important; }
[data-ui="old"] .ar-select-old select {
    height: 38px !important; padding: 0 12px !important; border-radius: 8px !important;
    border: 1px solid #ddd !important; font-size: 15px !important; background: #fff !important;
    color: #333 !important; flex: 1 !important; min-width: 120px !important;
    -webkit-appearance: none !important; appearance: none !important; cursor: pointer !important;
}
[data-ui="old"] .ar-section { margin-bottom: 0 !important; }
[data-ui="old"] .ar-section-head {
    display: block !important; margin: 25px 0 15px !important; padding: 0 0 8px !important;
    border: none !important; border-bottom: 2px solid #1a3b8c !important;
}
[data-ui="old"] .ar-section-head.ar-teacher-head { border-bottom-color: #e67e22 !important; }
[data-ui="old"] .ar-section-icon, [data-ui="old"] .ar-count { display: none !important; }
[data-ui="old"] .ar-section-title, [data-ui="old"] .ar-teacher-head .ar-section-title {
    font-size: 24px !important; font-weight: bold !important; color: #1a3b8c !important; margin: 0 !important;
}
[data-ui="old"] .ar-teacher-head .ar-section-title { color: #e67e22 !important; }
[data-ui="old"] .card-grid { grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)) !important; gap: 15px !important; }
[data-ui="old"] .card-item.ar-card {
    padding: 15px 16px !important; border: none !important; border-left: 4px solid #1a3b8c !important;
    border-radius: 12px !important; background: #fff !important;
    box-shadow: 0 2px 12px rgba(0,0,0,.08) !important;
}
[data-ui="old"] .card-item.ar-card:hover { transform: none !important; box-shadow: 0 2px 12px rgba(0,0,0,.08) !important; }
[data-ui="old"] .card-item.ar-card.ar-student {
    background: rgba(255,255,255,.42) !important;
    backdrop-filter: blur(20px); -webkit-backdrop-filter: blur(20px);
    border: 1px solid rgba(255,255,255,.75) !important; border-left: 4px solid #1a3b8c !important;
    box-shadow: 0 8px 32px rgba(31,38,135,.12) !important;
}
[data-ui="old"] .card-item.ar-card.ar-teacher {
    background: #fef9e7 !important; border-left: 4px solid #e67e22 !important;
    box-shadow: 0 2px 12px rgba(0,0,0,.08) !important;
}
[data-ui="old"] .ar-card-head { display: block !important; padding: 0 !important; border: none !important; margin: 0 0 6px !important; }
[data-ui="old"] .ar-avatar, [data-ui="old"] .ar-chip, [data-ui="old"] .ar-head-sub, [data-ui="old"] .ar-scores { display: none !important; }
[data-ui="old"] .ar-card .name { font-size: 18px !important; font-weight: bold !important; color: #1a3b8c !important; margin-bottom: 6px !important; }
[data-ui="old"] .ar-teacher .name { color: #e67e22 !important; }
[data-ui="old"] .ar-info { margin-top: 0 !important; }
[data-ui="old"] .card-item.ar-card .info-row, [data-ui="old"] .card-item.ar-card .info-row.ar-quote-row {
    display: flex !important; justify-content: space-between !important; align-items: flex-start !important;
    padding: 2px 0 !important; margin: 0 !important; font-size: 13px !important; color: #555 !important;
    border: none !important; border-bottom: 1px solid #f0f0f0 !important;
    border-radius: 0 !important; background: transparent !important;
}
[data-ui="old"] .card-item.ar-card .info-row:last-child { border-bottom: none !important; }
[data-ui="old"] .card-item.ar-card .label, [data-ui="old"] .card-item.ar-card .info-row.ar-quote-row .label {
    font-weight: 600 !important; color: #333 !important;
}
[data-ui="old"] .card-item.ar-card .info-row span:last-child,
[data-ui="old"] .card-item.ar-card .info-row.ar-quote-row span:last-child {
    display: inline !important; text-align: right !important; color: #555 !important;
}
[data-ui="old"] .ar-score-row { display: flex !important; }
@media (min-width: 768px) {
    [data-ui="old"] .ar-filter { flex-direction: row !important; justify-content: space-between !important; align-items: center !important; }
    [data-ui="old"] .ar-search input { width: 250px !important; }
}
@media (max-width: 480px) {
    [data-ui="old"] .ar-title { font-size: 24px !important; }
    [data-ui="old"] .card-grid { grid-template-columns: 1fr !important; }
    [data-ui="old"] .card-item.ar-card { padding: 12px 14px !important; }
    [data-ui="old"] .ar-card .name { font-size: 16px !important; }
    [data-ui="old"] .card-item.ar-card .info-row { font-size: 12px !important; }
    [data-ui="old"] .ar-filter { padding: 12px !important; }
    [data-ui="old"] .ar-search input, [data-ui="old"] .ar-select-old select { font-size: 14px !important; height: 36px !important; }
    [data-ui="old"] .ar-section-title { font-size: 20px !important; }
    [data-ui="old"] .back-arrow { font-size: 24px !important; top: 12px !important; left: 12px !important; padding: 4px 10px !important; }
}
@media (max-width: 899px) {
    [data-ui="old"] .home-topbar { padding: 10px 12px 10px 64px !important; }
    html[data-ui="old"].sidebar-collapsed .home-topbar { padding-left: 64px !important; }
    [data-ui="old"] .home-topbar .home-brand { font-size: 14px !important; gap: 6px !important; }
    [data-ui="old"] .home-nav { gap: 2px !important; flex-wrap: nowrap !important; }
    [data-ui="old"] .home-nav a { font-size: 13px !important; padding: 6px 8px !important; }
}
</style>
'''


def _android_update_snippet():
    ua = request.headers.get('User-Agent', '') or ''
    m = re.search(r'WeeklyNewsApp/(\d+(?:\.\d+)*)', ua)
    if not m:
        return ''
    try:
        if _client_ver_tuple(m.group(1)) >= _client_ver_tuple(CLIENT_ANDROID_VERSION):
            return ''
    except Exception:
        return ''
    return _build_android_update_html(m.group(1))


@app.after_request
def add_global_ui(response):
    if request.method == 'HEAD' or response.status_code != 200:
        return response
    if response.mimetype != 'text/html' or response.direct_passthrough:
        return response
    html = response.get_data(as_text=True)
    changed = False
    if 'id="mzxw-new-ui"' not in html and 'id="mzxw-old-compat"' not in html and '</head>' in html:
        _kh = session.get('login_kaohao', '')
        _ui_ver = get_user_ui_version(_kh)
        _is_dark = bool(_kh and get_user_dark_mode(_kh))
        if '<html' in html:
            html = html.replace('<html', '<html data-ui="%s" data-theme="%s"' % (_ui_ver, 'dark' if _is_dark else 'light'), 1)
        html = html.replace('</head>', (_NEW_UI_STYLE if _ui_ver == 'new' else _OLD_UI_COMPAT) + '</head>', 1)
        changed = True
    if 'id="dsh-global-ui"' not in html:
        if '</head>' in html:
            html = html.replace('</head>', _GLOBAL_UI_STYLE + '</head>', 1)
            changed = True
        if '</body>' in html:
            html = html.replace('</body>',
                                _build_auth_script() + _REMEMBER_SCRIPT + _GLOBAL_UI_SCRIPT + '</body>', 1)
            changed = True
    if 'id="mzxw-android-update"' not in html and '</body>' in html:
        snippet = _android_update_snippet()
        if snippet:
            html = html.replace('</body>', snippet + '</body>', 1)
            changed = True
    if changed:
        response.set_data(html)
    return response
# ====================== 全局 UI 增强结束 ======================

# ====================== ProxyFix 中间件 ======================
from werkzeug.middleware.proxy_fix import ProxyFix
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1, x_for=1)
# ====================== ProxyFix 中间件结束 ======================

app.secret_key = os.environ.get("SECRET_KEY", "dev-only-secret-change-me")

# ====================== 记住登录（localStorage 身份恢复） ======================
# 登录成功后由服务端签发一个用 secret_key 签名的身份令牌，前端存 localStorage；
# 下次打开登录页时把令牌交回 /restore_login 换取新的会话。令牌不能伪造，除非
# secret_key 泄露，因此请不要公开 secret_key（GitHub 版已改用环境变量）。
REMEMBER_MAX_AGE = 60 * 60 * 24 * 365 * 10   # 10 年，实际只会在退出登录时删除
_remember_serializer = URLSafeTimedSerializer(app.secret_key, salt='mzxw-remember-login')


def issue_remember_token():
    """给当前已登录会话签发一个可长期使用的身份令牌；公共账号不记住。"""
    if not session.get('logged_in') or session.get('public_account'):
        return ''
    if session.get('is_teacher'):
        payload = {
            'v': 1,
            'role': 'teacher',
            'name': session.get('login_name', ''),
            'subject': session.get('teacher_subject', ''),
        }
    else:
        payload = {
            'v': 1,
            'role': 'student',
            'name': session.get('login_name', ''),
            'kaohao': session.get('login_kaohao', ''),
        }
    return _remember_serializer.dumps(payload)


def _build_auth_script():
    """把当前登录身份和恢复接口地址注入页面，供前端 localStorage 逻辑使用。"""
    payload = {
        'logged_in': bool(session.get('logged_in')),
        'token': issue_remember_token(),
        'restore_url': url_for('restore_login'),
        'home_url': url_for('home'),
        'logout_url': url_for('logout'),
        'path': request.path,
        'next_url': _safe_next_url(request.args.get('next')),
        'login_paths': ['/', '/login_page', '/login_page_teacher',
                        '/register', '/register_page_teacher'],
    }
    raw = json.dumps(payload, ensure_ascii=False).replace('</', '<\\/')
    return '<script id="mzxw-auth-data">window.__MZXW_AUTH__ = ' + raw + ';</script>'
# ====================== 记住登录结束 ======================

# ====================== 自定义日志中间件 ======================
# 显式使用 UTF-8，避免服务器 locale 是 GBK/GB18030 时 access.log 写成非 UTF-8，
# 导致面板/编辑器打开时报“文件编码不被兼容”。
_access_log_handler = logging.FileHandler('access.log', encoding='utf-8')
_access_log_handler.setFormatter(logging.Formatter(
    '%(asctime)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S',
))
logging.basicConfig(level=logging.INFO, handlers=[_access_log_handler])
# Werkzeug/Flask 自带的英文日志转到 server.log（stderr），不混进中文 access.log
_werkzeug_logger = logging.getLogger('werkzeug')
_werkzeug_logger.propagate = False
if not _werkzeug_logger.handlers:
    _werkzeug_logger.addHandler(logging.StreamHandler())

# 访问日志中文映射：路径 → 中文页面/操作名
_ACCESS_LOG_ROUTE_NAMES = {
    '/': '网站入口',
    '/login_page': '学生登录页',
    '/login_page_teacher': '老师登录页',
    '/register_page_teacher': '老师注册页',
    '/do_register_teacher': '老师注册',
    '/do_login_teacher': '老师登录',
    '/do_login': '学生登录',
    '/restore_login': '恢复登录',
    '/ban': '封禁提示页',
    '/lao_6618': '公共账号登录',
    '/mzxw': '《每周新闻》观看须知',
    '/mzxw_download/windows.exe': '下载 Windows 客户端',
    '/mzxw_download': '软件下载',
    '/card': '师生档案',
    '/news': '《每周新闻》',
    '/news_formal': '《每周新闻》正式刊',
    '/news_rule': '《每周新闻》条例',
    '/xian': '闲得慌',
    '/change_pwd': '修改密码',
    '/do_modify_pwd': '提交修改密码',
    '/user': '个人中心',
    '/update_log': '更新日志',
    '/update_log/action': '更新日志·管理操作',
    '/upload': '文件与反馈',
    '/do_upload': '上传文件',
    '/do_feedback': '提交意见反馈',
    '/feedback': '意见反馈',
    '/settings': '设置',
    '/do_settings': '保存设置',
    '/logout': '退出登录',
    '/register': '学生注册页',
    '/do_register': '学生注册',
    '/txzp': '照片',
    '/txsp': '视频',
    '/more': '更多功能',
    '/home': '首页',
    '/history_admin': '历史背诵·数据管理',
    '/history_admin/add': '历史背诵·新增记录',
    '/history_admin/update': '历史背诵·修改记录',
    '/history_admin/delete': '历史背诵·删除记录',
    '/history_admin/clear': '历史背诵·清空记录',
    '/history_admin/export.csv': '历史背诵·导出数据',
    '/admin': '管理员控制台',
    '/noalladmin': '管理员控制台',
    '/admin/ip': 'IP管理',
    '/admin/add_ip': 'IP管理·添加封禁',
    '/admin/op': '权限管理',
    '/do_set_perm': '权限管理·保存权限',
    '/admin/ban': '封禁管理',
    '/admin/password': '密码管理',
    '/admin/popup': '弹窗管理',
    '/admin/popup/action': '弹窗管理·保存操作',
    '/admin/access_log': '访问日志',
    '/admin/access_log/action': '访问日志·管理操作',
    '/admin/primary_students': '小学同学名单',
    '/admin/primary_students/action': '小学同学名单·管理操作',
    '/admin/op_pass': '操作口令管理',
    '/api/popup_seen': '弹窗·已读上报',
    '/api/popup_block': '弹窗·屏蔽设置',
    '/user/popup_unblock': '个人中心·启用弹窗',
    '/user/ui_version': '个人中心·切换界面版本',
    '/get_all_user_passwords': '密码管理·获取全部密码',
    '/get_user_password': '密码管理·获取单个密码',
    '/do_ban': '封禁管理·封禁账号',
    '/do_unban': '封禁管理·解除封禁',
    '/do_reset_pwd': '密码管理·重置密码',
    '/refresh_captcha': '刷新验证码',
    '/api/client_version': '客户端版本检测',
    '/verify_captcha': '验证验证码',
}
_ACCESS_LOG_METHOD_NAMES = {
    'GET': '访问', 'POST': '提交', 'PUT': '修改', 'PATCH': '修改', 'DELETE': '删除',
}

def _access_log_desc(method, path):
    action = _ACCESS_LOG_METHOD_NAMES.get(method, '请求')
    page = _ACCESS_LOG_ROUTE_NAMES.get(path)
    if page:
        return f"{action} {page}"
    if path.startswith('/static/'):
        return '访问 静态资源'
    if path.startswith('/del_feed/'):
        return '删除意见反馈'
    if path.startswith('/admin/unban_ip/'):
        return 'IP管理·解除封禁'
    return f"{action} 未知页面（{path}）"

_ACCESS_LOG_LINE_RE = re.compile(r'^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) - \[([^\]]+)\] (.*?) - (.+)$')

def parse_access_log_line(line):
    """解析 access.log 的一行记录，返回 time/ip/who/name/kaohao/desc；非记录行返回 None。"""
    m = _ACCESS_LOG_LINE_RE.match((line or '').strip())
    if not m:
        return None
    who = m.group(3).strip()
    who_m = re.match(r'^(.*)\(([^()]+)\)$', who)
    return {
        'time': m.group(1),
        'ip': m.group(2).strip(),
        'who': who,
        'name': who_m.group(1).strip() if who_m else who,
        'kaohao': who_m.group(2).strip() if who_m else '',
        'desc': m.group(4).strip(),
    }

@app.before_request
def log_request():
    method = request.method
    path = request.path
    ip = request.remote_addr
    username = session.get('login_name', '未登录')
    kaohao = session.get('login_kaohao', '')
    who = f"{username}({kaohao})" if kaohao else username
    log_msg = f"[{ip}] {who} - {_access_log_desc(method, path)}"
    logging.info(log_msg)
# ====================== 日志中间件结束 ======================

# ====================== 安全与限流模块 ======================

ip_ban_list = []
access_log_hidden_ips = []     # 访问日志中不显示这些 IP 的记录（不影响封禁与登录）
ip_request_records = {}
ip_admin_warn_count = {}
ip_captcha_fail_count = {}
user_request_records = {}

# ===== 登录失败限制（按 IP + 角色 + 账号，不再永久封 IP） =====
LOGIN_MAX_ATTEMPTS = 5          # 窗口内允许的失败次数
LOGIN_WINDOW_SECONDS = 600      # 统计窗口：10 分钟
LOGIN_LOCK_SECONDS = 300        # 触发后临时锁定：5 分钟
login_failures = {}             # key -> [失败时间戳, ...]
login_locks = {}                # key -> 解锁时间戳
_last_login_cleanup = 0.0

def get_client_ip():
    return request.remote_addr

def _login_key(ip, role, account):
    """登录失败计数的 key：同一 IP 的不同账号/角色互不影响。"""
    return f"{ip or ''}|{role}|{account or ''}"

def _prune_login_failures(key, now=None):
    now = now or time.time()
    records = login_failures.get(key)
    if not records:
        return []
    records = [t for t in records if now - t < LOGIN_WINDOW_SECONDS]
    if records:
        login_failures[key] = records
    else:
        login_failures.pop(key, None)
    return records

def _cleanup_login_records():
    """定期清理过期记录，避免字典无限增长。"""
    global _last_login_cleanup
    now = time.time()
    if now - _last_login_cleanup < 60:
        return
    _last_login_cleanup = now
    for key in list(login_failures.keys()):
        _prune_login_failures(key, now)
    for key, until in list(login_locks.items()):
        if until <= now:
            login_locks.pop(key, None)

def get_login_lock_remaining(key):
    """返回剩余锁定秒数；0 表示未锁定。"""
    until = login_locks.get(key)
    if not until:
        return 0
    remain = until - time.time()
    if remain <= 0:
        login_locks.pop(key, None)
        return 0
    return int(remain) + 1

def register_login_failure(key):
    """记录一次失败；达到阈值则临时锁定该账号。"""
    now = time.time()
    records = _prune_login_failures(key, now)
    records.append(now)
    login_failures[key] = records
    if len(records) >= LOGIN_MAX_ATTEMPTS:
        login_locks[key] = now + LOGIN_LOCK_SECONDS
        login_failures.pop(key, None)
        return True
    return False

def clear_login_failures(key):
    login_failures.pop(key, None)
    login_locks.pop(key, None)

def is_ip_banned(ip):
    return ip in ip_ban_list

def is_ip_in_china(ip):
    if not ip:
        return True
    if ip.startswith('127.') or ip.startswith('192.168.') or ip.startswith('10.') or ip.startswith('172.'):
        return True
    try:
        import urllib.request
        url = f'http://ip-api.com/json/{ip}?lang=zh-CN&fields=status,country,countryCode'
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=5) as response:
            import json
            data = json.loads(response.read().decode('utf-8'))
            if data.get('status') == 'success':
                country_code = data.get('countryCode', '')
                return country_code == 'CN'
    except Exception:
        return True
    return True

def ban_ip(ip):
    if ip and ip not in ip_ban_list:
        ip_ban_list.append(ip)
        save_ip_ban_list()
        logging.info(f"[安全] IP {ip} 已被封禁")

def unban_ip(ip):
    if ip in ip_ban_list:
        ip_ban_list.remove(ip)
        save_ip_ban_list()
        logging.info(f"[安全] IP {ip} 已被解封")

def ban_ips(ips):
    for ip in ips:
        if ip and ip not in ip_ban_list:
            ip_ban_list.append(ip)
            logging.info(f"[安全] IP {ip} 已被封禁")
    save_ip_ban_list()

def save_ip_ban_list():
    try:
        ban_file_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ban.txt')
        with open(ban_file_path, 'w', encoding='utf-8') as f:
            for ip in ip_ban_list:
                f.write(ip + '\n')
    except Exception as e:
        logging.error(f"[安全] 保存IP封禁列表失败: {e}")

def load_ip_ban_list():
    try:
        ban_file_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ban.txt')
        if os.path.exists(ban_file_path):
            with open(ban_file_path, 'r', encoding='utf-8') as f:
                for line in f:
                    ip = line.strip()
                    if ip and ip not in ip_ban_list:
                        ip_ban_list.append(ip)
            logging.info(f"[安全] 已从ban.txt加载 {len(ip_ban_list)} 个封禁IP")
    except Exception as e:
        logging.error(f"[安全] 加载IP封禁列表失败: {e}")

load_ip_ban_list()

def check_ip_rate_limit(ip):
    now = time.time()
    if ip not in ip_request_records:
        ip_request_records[ip] = []
    ip_request_records[ip] = [t for t in ip_request_records[ip] if now - t < 1]
    ip_request_records[ip].append(now)
    count = len(ip_request_records[ip])
    if count >= 8:
        ban_ip(ip)
        if ip in ip_request_records:
            del ip_request_records[ip]
        return "banned"
    return "ok"

def generate_captcha_code():
    import random
    import string
    chars = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
    return ''.join(random.choices(chars, k=6))

captcha_codes = {}
captcha_start_time = {}

@app.route('/refresh_captcha', methods=['POST'])
def refresh_captcha():
    return jsonify({'success': True, 'code': 'BYPASS'})

@app.route('/verify_captcha', methods=['POST'])
def verify_captcha():
    ip = get_client_ip()
    session['captcha_passed'] = True
    ip_captcha_fail_count[ip] = 0
    return jsonify({'success': True, 'redirect': request.referrer or '/'})

def check_admin_access(f):
    """四权限及以上可访问原管理员控制台；权限不足弹窗提示。"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get('logged_in'):
            return redirect(url_for('login_page'))
        if not can_access_admin():
            ip = get_client_ip()
            ip_admin_warn_count[ip] = ip_admin_warn_count.get(ip, 0) + 1
            logging.warning(f"[安全] {ip}（{session.get('login_kaohao', '')}）尝试访问管理页面，累计 {ip_admin_warn_count[ip]} 次")
            return render_no_perm()
        return f(*args, **kwargs)
    return decorated_function


def render_ip_banned_page(status=200):
    """IP 被封禁时的提示页。"""
    return render_template_string("""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="UTF-8">
            <title>每周新闻</title>
            <style>
                body { font-family: "微软雅黑", sans-serif; min-height: 100vh; display: flex; align-items: center; justify-content: center; background: #f5f5f5; text-align: center; padding: 20px; }
                .ban-text { font-size: 32px; color: #ff3333; font-weight: bold; }
                .ban-sub { font-size: 18px; color: #666; margin-top: 12px; }
            </style>
        </head>
        <body>
            <div>
                <div class="ban-text">您的IP已被封禁！</div>
                <div class="ban-sub">请联系管理员处理</div>
            </div>
        </body>
        </html>
        """), status


# ====================== 管理后台访问防护 ======================
# /admin 及其内部页面（含旧版管理入口与管理员操作接口）：
#   · 已登录但无管理权限的用户访问 → 一律跳转 /home
#   · 未登录访问 → 直接封禁该 IP
_ADMIN_GUARD_PATHS = (
    '/noalladmin',
    '/do_set_perm', '/get_all_user_passwords', '/get_user_password',
    '/do_ban', '/do_unban', '/do_reset_pwd',
)


def _is_admin_area_path(path):
    if path == '/admin' or path.startswith('/admin/'):
        return True
    return path in _ADMIN_GUARD_PATHS


# 这些 /admin 内部页面只允许超级管理员（六权限 / 旧版管理员名单）访问
_ADMIN_SUPER_ONLY_PATHS = ('/admin/ip', '/admin/op', '/admin/add_ip', '/do_set_perm')


def _is_admin_super_only_path(path):
    return path in _ADMIN_SUPER_ONLY_PATHS or path.startswith('/admin/unban_ip/')


@app.before_request
def guard_admin_area():
    path = request.path or '/'
    if not _is_admin_area_path(path):
        return None
    if not session.get('logged_in'):
        ip = get_client_ip()
        logging.warning(f"[安全] 未登录访问管理页面 {path}（IP {ip}），已自动封禁该 IP")
        ban_ip(ip)
        return render_ip_banned_page(403)
    if not can_access_admin() or (_is_admin_super_only_path(path) and not is_super_admin()):
        logging.warning(f"[安全] {session.get('login_kaohao', '')} 无权限访问 {path}，已跳转首页")
        return redirect(url_for('home'))
    return None

# ====================== 安全与限流模块结束 ======================

# 用户数据
user_data = [
    # 示例数据：姓名、考号、生日、学校等均为虚构；管理员演示密码 123456，部署后请立即修改。
    {"kaohao": "10000000001", "password": "", "name": "同学01", "gender": "男生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000002", "password": "", "name": "同学02", "gender": "男生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000003", "password": "123456", "name": "同学03", "gender": "男生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000004", "password": "", "name": "同学04", "gender": "男生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000005", "password": "", "name": "同学05", "gender": "男生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000006", "password": "", "name": "同学06", "gender": "男生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000007", "password": "", "name": "同学07", "gender": "男生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000008", "password": "", "name": "同学08", "gender": "男生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000009", "password": "", "name": "同学09", "gender": "男生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000010", "password": "", "name": "同学10", "gender": "男生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000011", "password": "", "name": "同学11", "gender": "男生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000012", "password": "", "name": "同学12", "gender": "男生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000013", "password": "", "name": "同学13", "gender": "男生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000014", "password": "", "name": "同学14", "gender": "男生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000015", "password": "", "name": "同学15", "gender": "男生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000016", "password": "", "name": "同学16", "gender": "男生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000017", "password": "", "name": "同学17", "gender": "男生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000018", "password": "", "name": "同学18", "gender": "男生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000019", "password": "", "name": "同学19", "gender": "男生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000020", "password": "", "name": "同学20", "gender": "男生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000021", "password": "", "name": "同学21", "gender": "男生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000022", "password": "", "name": "同学22", "gender": "男生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000023", "password": "", "name": "同学23", "gender": "男生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000024", "password": "", "name": "同学24", "gender": "男生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000025", "password": "", "name": "同学25", "gender": "男生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000026", "password": "", "name": "同学26", "gender": "男生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000027", "password": "", "name": "同学27", "gender": "男生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000028", "password": "", "name": "同学28", "gender": "女生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000029", "password": "", "name": "同学29", "gender": "女生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000030", "password": "", "name": "同学30", "gender": "女生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000031", "password": "", "name": "同学31", "gender": "女生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000032", "password": "", "name": "同学32", "gender": "女生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000033", "password": "", "name": "同学33", "gender": "女生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000034", "password": "", "name": "同学34", "gender": "女生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000035", "password": "", "name": "同学35", "gender": "女生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000036", "password": "", "name": "同学36", "gender": "女生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000037", "password": "", "name": "同学37", "gender": "女生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000038", "password": "", "name": "同学38", "gender": "女生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000039", "password": "", "name": "同学39", "gender": "女生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000040", "password": "", "name": "同学40", "gender": "女生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000041", "password": "", "name": "同学41", "gender": "女生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000042", "password": "", "name": "同学42", "gender": "女生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000043", "password": "", "name": "同学43", "gender": "女生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000044", "password": "", "name": "同学44", "gender": "女生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000045", "password": "", "name": "同学45", "gender": "女生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000046", "password": "", "name": "同学46", "gender": "女生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000047", "password": "", "name": "同学47", "gender": "女生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000048", "password": "", "name": "同学48", "gender": "女生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000049", "password": "", "name": "同学49", "gender": "女生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000050", "password": "", "name": "同学50", "gender": "女生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000051", "password": "", "name": "同学51", "gender": "女生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000052", "password": "", "name": "同学52", "gender": "男生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000053", "password": "", "name": "公共账号", "gender": "无", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
    {"kaohao": "10000000054", "password": "", "name": "同学54", "gender": "男生", "position": "无", "status": "无", "nickname": "无", "primary_school": "无", "birthday": "无", "achievement": "无", "contact": "无"},
]

hidden_users = ["10000000052", "10000000053", "10000000054"]
# 小学同学名单：每项含 name / middle_kaohao / primary_kaohao / password 等储存信息。
# 名单中的学生（按 middle_kaohao 匹配）一律不显示在师生档案的同学列表中，类似 hidden_users。
# 小学考号格式 280000XX（XX 为两位座号），由超级管理员在「小学同学」管理页维护。
primary_school_students = [
    {"id": 1, "name": "小学同学甲", "middle_kaohao": "10000000001", "primary_kaohao": "10000001", "password": ""},
    {"id": 2, "name": "小学同学乙", "middle_kaohao": "10000000002", "primary_kaohao": "10000002", "password": ""},
]
next_primary_student_id = 3


def primary_hidden_kaohao():
    """返回小学同学名单里对应的中学考号集合，用于同学列表过滤。"""
    out = set()
    for item in primary_school_students:
        kh = str(item.get('middle_kaohao') or '').strip()
        if kh:
            out.add(kh)
    return out

privacy_settings = {}

teacher_data = [
    {"name": "教师01", "subject": "语文", "nickname": "", "position": "", "age": "", "content": "5", "fun": "5", "discipline": "1", "progress": "8", "like": "7", "achievement": "", "quote": ""},
    {"name": "教师02", "subject": "数学", "nickname": "", "position": "", "age": "", "content": "7", "fun": "8", "discipline": "6", "progress": "8", "like": "9", "achievement": "", "quote": ""},
    {"name": "教师03", "subject": "英语", "nickname": "", "position": "", "age": "", "content": "8", "fun": "3", "discipline": "9", "progress": "-11451410086", "like": "7", "achievement": "", "quote": ""},
    {"name": "教师04", "subject": "物理", "nickname": "", "position": "", "age": "", "content": "6", "fun": "6", "discipline": "8", "progress": "9", "like": "7", "achievement": "", "quote": ""},
    {"name": "教师05", "subject": "化学", "nickname": "", "position": "", "age": "", "content": "", "fun": "", "discipline": "", "progress": "", "like": "", "achievement": "", "quote": ""},
    {"name": "教师06", "subject": "历史", "nickname": "", "position": "", "age": "", "content": "9", "fun": "10", "discipline": "2", "progress": "9", "like": "11451410086", "achievement": "", "quote": ""},
    {"name": "教师07", "subject": "道法", "nickname": "", "position": "", "age": "", "content": "7", "fun": "3", "discipline": "10", "progress": "7", "like": "-11451410086", "achievement": "", "quote": ""},
    {"name": "教师08", "subject": "生物", "nickname": "", "position": "", "age": "", "content": "7", "fun": "6", "discipline": "7", "progress": "6", "like": "6", "achievement": "", "quote": ""},
    {"name": "教师09", "subject": "地理", "nickname": "", "position": "", "age": "", "content": "7", "fun": "5", "discipline": "8", "progress": "7", "like": "5", "achievement": "", "quote": ""},
    {"name": "教师10", "subject": "体育", "nickname": "", "position": "", "age": "", "content": "略", "fun": "10", "discipline": "-11451410086", "progress": "略", "like": "略", "achievement": "", "quote": ""},
    {"name": "教师11", "subject": "信息", "nickname": "", "position": "", "age": "", "content": "7", "fun": "3", "discipline": "1", "progress": "略", "like": "略", "achievement": "", "quote": ""},
    {"name": "教师12", "subject": "音乐", "nickname": "", "position": "", "age": "", "content": "3", "fun": "7", "discipline": "3", "progress": "7", "like": "略", "achievement": "", "quote": ""},
    {"name": "教师13", "subject": "美术", "nickname": "", "position": "", "age": "", "content": "3", "fun": "2", "discipline": "2", "progress": "7", "like": "略", "achievement": "", "quote": ""},
    {"name": "教师14", "subject": "劳动", "nickname": "", "position": "", "age": "", "content": "略", "fun": "8", "discipline": "4", "progress": "略", "like": "略", "achievement": "", "quote": ""},
    {"name": "教师15", "subject": "心理", "nickname": "", "position": "", "age": "", "content": "略", "fun": "7", "discipline": "3", "progress": "略", "like": "略", "achievement": "", "quote": ""},
    {"name": "教师16", "subject": "语文", "nickname": "", "position": "", "age": "", "content": "", "fun": "", "discipline": "", "progress": "", "like": "", "achievement": "", "quote": ""},
    {"name": "教师17", "subject": "英语", "nickname": "", "position": "", "age": "", "content": "", "fun": "", "discipline": "", "progress": "", "like": "", "achievement": "", "quote": ""},
    {"name": "教师18", "subject": "物理", "nickname": "", "position": "", "age": "", "content": "", "fun": "", "discipline": "", "progress": "", "like": "", "achievement": "", "quote": ""},
    {"name": "教师19", "subject": "历史", "nickname": "", "position": "", "age": "", "content": "", "fun": "", "discipline": "", "progress": "", "like": "", "achievement": "", "quote": ""},
]

teacher_passwords = {}
op_list = ["10000000003"]  # 旧的普通管理员列表，仅用于权限迁移兼容

# ====================== 姓名首字母检索 ======================
_NAME_PY_GROUPS = {
    'b': '冰博波班碧', 'c': '常成承晟晨曹灿程辰陈', 'd': '丹段董邓', 'e': '蒽',
    'f': '冯烽风', 'g': '郭钢', 'h': '侯好宏寒惠慧洪浩海涵皓红翰胡豪辉颢黄',
    'j': '佳健嘉婧家建晶杰洁珈竞继靖', 'k': '凯可柯',
    'l': '刘力岚廖朗李林琳罗赖龙', 'm': '敏梅梦珉美铭', 'n': '霓', 'p': '品',
    'q': '淇祺谦邱钦', 'r': '仁睿若茹', 's': '思石莎', 't': '婷彤田腾',
    'w': '吴威巫文武汪温王',
    'x': '小幸徐曦欣瑄笑翔萧萱行许贤轩鑫香馨',
    'y': '严佑余依友叶咏姚宇尹怡悦昱晏榆煜耀艳袁语钰雅雨颖',
    'z': '中周子张振朱梓紫芷赵郑',
}
_NAME_PY_MAP = {ch: letter for letter, chars in _NAME_PY_GROUPS.items() for ch in chars}
_NAME_PY_EXTRA = {'行': 'xh', '晟': 'cs'}
_NAME_PY_BOUNDS = (
    ('a', 0xB0A1), ('b', 0xB0C5), ('c', 0xB2C1), ('d', 0xB4EE), ('e', 0xB6EA),
    ('f', 0xB7A2), ('g', 0xB8C1), ('h', 0xB9FE), ('j', 0xBBF7), ('k', 0xBFA6),
    ('l', 0xC0AC), ('m', 0xC2E8), ('n', 0xC4C3), ('o', 0xC5B6), ('p', 0xC5BE),
    ('q', 0xC6DA), ('r', 0xC8BB), ('s', 0xC8F6), ('t', 0xCBFA), ('w', 0xCDDA),
    ('x', 0xCEF4), ('y', 0xD1B9), ('z', 0xD4D1),
)


def _char_initial_options(ch):
    if ch in _NAME_PY_EXTRA:
        return _NAME_PY_EXTRA[ch]
    if ch in _NAME_PY_MAP:
        return _NAME_PY_MAP[ch]
    if all(ord(c) < 128 for c in ch):
        return ch.lower() if ch.isalpha() else ''
    try:
        raw = ch.encode('gbk')
    except Exception:
        return ''
    if len(raw) != 2:
        return ''
    code = raw[0] * 256 + raw[1]
    if not (0xB0A1 <= code <= 0xD7F9):
        return ''
    letter = ''
    for mark, start in _NAME_PY_BOUNDS:
        if code >= start:
            letter = mark
    return letter


def name_initials(name):
    if not name:
        return ''
    variants = ['']
    for ch in name:
        options = _char_initial_options(ch)
        if not options:
            continue
        variants = [v + o for v in variants for o in options][:32]
    return ' '.join(variants)

# ====================== 权限系统 ======================
# 0 = 未登录；1~6 = 登录后的权限等级，等级越高包含越低等级的全部权限。
PERM_LEVEL_NAMES = {
    0: '未登录',
    1: '一权限',
    2: '二权限',
    3: '三权限',
    4: '四权限',
    5: '五权限',
    6: '六权限',
}
PERM_LEVEL_DESCS = {
    1: '首页、更多功能、设置、个人中心',
    2: '每周新闻下载、闲得慌',
    3: '文件与反馈、照片、视频、师生档案',
    4: '原普通管理权限（密码管理、封禁管理、弹窗管理）',
    5: '历史网站管理',
    6: '最高权限：全部功能 + 权限管理 + 显示备案号',
}
# 首页侧边栏：按权限等级分类展示各功能入口（label, endpoint）
PERM_SIDEBAR_GROUPS = [
    (1, [
        ('首页', 'home'),
        ('更多功能', 'more'),
        ('《每周新闻》', 'news'),
        ('个人中心', 'user'),
        ('设置', 'settings'),
        ('修改密码', 'change_pwd'),
        ('更新日志', 'changelog'),
    ]),
    (2, [
        ('软件下载', 'mzxw_download'),
        ('闲得慌', 'xian'),
    ]),
    (3, [
        ('师生档案', 'card'),
        ('照片', 'txzp'),
        ('视频', 'txsp'),
        ('文件与反馈', 'upload_page'),
    ]),
    (4, [
        ('管理控制台', 'admin'),
        ('密码管理', 'admin_password'),
        ('封禁管理', 'admin_ban'),
        ('弹窗管理', 'admin_popup'),
    ]),
    (5, [
        ('历史背诵 · 数据管理', 'history_admin'),
    ]),
    (6, [
        ('权限管理', 'admin_op'),
        ('IP管理', 'admin_ip'),
    ]),
]
# 3号同学固定为六权限，任何人不可以更改他的权限
FIXED_SUPER_KEY = '10000000003'
FIXED_SUPER_NAME = '3号同学'
# key 为学生考号或 'teacher_姓名'；未记录者默认一权限
user_permissions = {FIXED_SUPER_KEY: 6}


def get_permission(key):
    """查询某个账号（学生考号 / teacher_姓名）的权限等级。"""
    if not key:
        return 0
    if key == FIXED_SUPER_KEY:
        return 6
    if key in user_permissions:
        try:
            lvl = int(user_permissions[key])
        except (TypeError, ValueError):
            lvl = 1
        return max(1, min(6, lvl))
    if key in op_list:
        return 4
    return 1


def current_permission():
    """当前登录会话的权限等级；未登录为 0。"""
    if not session.get('logged_in'):
        return 0
    return get_permission(session.get('login_kaohao', ''))


def render_no_perm(back_url=None):
    """权限不足时的统一弹窗。"""
    return render_modal('无权限', '无权限，请联系管理员获取权限', color='#e74c3c',
                        back_url=back_url or url_for('home'), back_text='返回首页')


def require_perm(min_level):
    """权限不足时弹窗提示；未登录交给 login_required / before_request 处理。"""
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            # 权限系统生效前（北京时间 2027-01-01 00:00 之前）按旧规则放行
            if not perm_system_active():
                return f(*args, **kwargs)
            if current_permission() < min_level:
                return render_no_perm()
            return f(*args, **kwargs)
        return decorated_function
    return decorator


# ====================== 权限系统生效时间 ======================
# 权限系统于北京时间 2027-01-01 00:00:00 起生效；此前网站按旧版权限规则运行。
BEIJING_TZ = timezone(timedelta(hours=8))
PERM_SYSTEM_EFFECTIVE = datetime(2027, 1, 1, 0, 0, 0, tzinfo=BEIJING_TZ)


def perm_system_active():
    """权限系统是否已生效（按北京时间判断）。"""
    return datetime.now(BEIJING_TZ) >= PERM_SYSTEM_EFFECTIVE


def legacy_admin():
    """旧规则：登录账号在旧管理员名单 op_list 内。"""
    return bool(session.get('logged_in')) and session.get('login_kaohao', '') in op_list


def legacy_history_admin():
    """旧规则：3 号同学（历史课代表）或历史老师可管理历史背诵数据。"""
    kh = session.get('login_kaohao', '')
    if kh == FIXED_SUPER_KEY:
        return True
    return bool(session.get('logged_in') and session.get('is_teacher') and session.get('teacher_subject') == '历史')


def can_access_admin():
    """是否有管理控制台权限（四权限及以上；生效前按旧管理员名单）。"""
    if perm_system_active():
        return current_permission() >= 4
    return legacy_admin()


def can_history_admin():
    """是否能管理历史背诵数据（五权限及以上；生效前按旧规则）。"""
    if perm_system_active():
        return current_permission() >= 5
    return legacy_history_admin()


def is_super_admin():
    """是否有最高权限（六权限；生效前仅固定 3 号）。"""
    if perm_system_active():
        return current_permission() >= 6
    return bool(session.get('logged_in')) and session.get('login_kaohao', '') == FIXED_SUPER_KEY


def admin_key(key):
    """某个考号是否属于管理员（生效前按旧管理员名单）。"""
    if not key:
        return False
    if perm_system_active():
        return get_permission(key) >= 4
    return key in op_list or key == FIXED_SUPER_KEY


def can_see_icp():
    """备案号仅六权限可见；权限系统生效前按旧规则所有人可见。"""
    if not perm_system_active():
        return True
    return current_permission() >= 6


# ====================== 权限系统结束 ======================
ban_list = []
feedback_list = []
next_feedback_id = 1
bg_color = "#e6f4ff"
dark_mode_preferences = {}
ui_version_pref = {}        # {考号: 'new' | 'old'}，默认新版

bootstrap_css = "https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css"
bootstrap_js = "https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/js/bootstrap.bundle.min.js"

# ====================== 通用提示页 ======================
def render_modal(title, message, color='#1a3b8c', back_url='/', back_text='返回首页'):
    """统一的提示弹窗，避免每个分支复制一大段 HTML。message 支持换行（\n）。"""
    return render_template_string('''
<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>折桂叁班每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        body {
            background: rgba(0,0,0,0.04);
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 20px;
        }
        .modal-content { border-radius: 12px; border: none; box-shadow: 0 10px 40px rgba(0,0,0,0.15); }
        .modal-header { border-bottom: none; padding: 20px 24px 8px 24px; }
        .modal-header .modal-title { font-size: 18px; font-weight: 600; color: {{ color }}; }
        .modal-body { padding: 8px 24px 20px 24px; }
        .modal-body p { font-size: 15px; color: #333; margin-bottom: 0; white-space: pre-line; }
        .modal-footer { border-top: none; padding: 0 24px 20px 24px; justify-content: center; }
        .modal-footer .btn { background: {{ color }}; color: white; border: none; border-radius: 8px; padding: 8px 40px; font-size: 14px; cursor: pointer; }
        .modal-footer .btn:hover { opacity: 0.9; }
    </style>
</head>
<body>
    <div class="modal show d-block" tabindex="-1">
        <div class="modal-dialog modal-dialog-centered" style="max-width: 380px;">
            <div class="modal-content">
                <div class="modal-header">
                    <h5 class="modal-title">{{ title }}</h5>
                </div>
                <div class="modal-body">
                    <p>{{ message }}</p>
                </div>
                <div class="modal-footer">
                    <button class="btn" onclick="location.href='{{ back_url }}'">{{ back_text }}</button>
                </div>
            </div>
        </div>
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css, title=title, message=message, color=color, back_url=back_url, back_text=back_text)

# ====================== 状态持久化（log.txt） ======================
# 说明：log.txt 使用 JSON Lines，一行一个状态变更事件；启动时按顺序回放。
# 注意：文件中包含明文密码，请不要把项目目录直接暴露为 Web 根目录。
STATE_LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'log.txt')
_state_log_lock = threading.Lock()

def append_state_event(event_type, **fields):
    """追加一条状态事件到 log.txt。"""
    event = {'ts': datetime.now().isoformat(timespec='seconds'), 'type': event_type}
    event.update(fields)
    try:
        line = json.dumps(event, ensure_ascii=False)
        with _state_log_lock:
            with open(STATE_LOG_PATH, 'a', encoding='utf-8') as f:
                f.write(line + '\n')
                f.flush()
    except Exception as e:
        logging.error(f"[状态] 写入 log.txt 失败: {e}")

def _parse_iso_datetime(s):
    """兼容旧版 Python（3.6 无 datetime.fromisoformat）解析 ISO 时间。"""
    if not s:
        return datetime.now()
    try:
        return datetime.fromisoformat(s)
    except AttributeError:
        for fmt in ('%Y-%m-%dT%H:%M:%S.%f', '%Y-%m-%dT%H:%M:%S'):
            try:
                return datetime.strptime(s, fmt)
            except ValueError:
                pass
    except ValueError:
        pass
    return datetime.now()


def load_state_log():
    """启动时回放 log.txt：恢复密码、OP、封禁、隐私、深色模式、反馈、更新日志。"""
    global next_feedback_id, next_update_log_id, update_github_enabled, next_admin_popup_id, notice_2027_image
    global admin_pass_enabled, admin_pass_value, ui_version_pref
    global access_log_hidden_ips, primary_school_students, next_primary_student_id
    if not os.path.exists(STATE_LOG_PATH):
        return
    applied = 0
    try:
        with open(STATE_LOG_PATH, 'r', encoding='utf-8', errors='replace') as f:
            for lineno, line in enumerate(f, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except Exception:
                    logging.warning(f"[状态] log.txt 第 {lineno} 行不是合法 JSON，已跳过")
                    continue
                if not isinstance(event, dict):
                    continue
                etype = event.get('type')
                try:
                    if etype == 'user_pwd':
                        for user in user_data:
                            if user['kaohao'] == event.get('kaohao'):
                                user['password'] = event.get('password', '')
                                break
                    elif etype == 'teacher_pwd':
                        teacher_passwords[event.get('name', '')] = event.get('password', '')
                    elif etype == 'op':
                        kh = event.get('kaohao')
                        if kh:
                            if event.get('value') and kh not in op_list:
                                op_list.append(kh)
                            elif not event.get('value') and kh in op_list:
                                op_list.remove(kh)
                    elif etype == 'perm':
                        pk = event.get('key') or event.get('kaohao')
                        try:
                            lvl = int(event.get('value'))
                        except (TypeError, ValueError):
                            lvl = None
                        if pk and lvl is not None and 1 <= lvl <= 6 and pk != FIXED_SUPER_KEY:
                            user_permissions[pk] = lvl
                    elif etype == 'ban':
                        kh = event.get('kaohao')
                        if kh:
                            if event.get('value') and kh not in ban_list:
                                ban_list.append(kh)
                            elif not event.get('value') and kh in ban_list:
                                ban_list.remove(kh)
                    elif etype == 'privacy':
                        kh = event.get('kaohao')
                        if kh:
                            privacy_settings[kh] = bool(event.get('value'))
                    elif etype == 'dark':
                        kh = event.get('kaohao')
                        if kh:
                            dark_mode_preferences[kh] = bool(event.get('value'))
                    elif etype == 'feedback_add':
                        fid = int(event.get('id', 0))
                        if fid > 0:
                            feedback_list.append({
                                'id': fid,
                                'name': event.get('name', ''),
                                'content': event.get('content', ''),
                                'time': _parse_iso_datetime(event.get('time')),
                            })
                            next_feedback_id = max(next_feedback_id, fid + 1)
                    elif etype == 'feedback_del':
                        fid = int(event.get('id', 0))
                        feedback_list[:] = [x for x in feedback_list if x.get('id') != fid]
                    elif etype == 'update_add':
                        uid = int(event.get('id', 0))
                        if uid > 0:
                            update_logs.append({
                                'id': uid,
                                'version': event.get('version', ''),
                                'title': event.get('title', ''),
                                'content': event.get('content', ''),
                                'image': clamp_popup_image(event.get('image', '')),
                                'time': event.get('time', ''),
                                'author': event.get('author', ''),
                            })
                            next_update_log_id = max(next_update_log_id, uid + 1)
                    elif etype == 'update_edit':
                        uid = int(event.get('id', 0))
                        for item in update_logs:
                            if item.get('id') == uid:
                                for fld in ('version', 'title', 'content', 'time', 'author'):
                                    if fld in event:
                                        item[fld] = event.get(fld) or ''
                                if 'image' in event:
                                    item['image'] = clamp_popup_image(event.get('image'))
                                break
                    elif etype == 'update_del':
                        uid = int(event.get('id', 0))
                        update_logs[:] = [x for x in update_logs if x.get('id') != uid]
                    elif etype == 'update_clear':
                        update_logs[:] = []
                    elif etype == 'update_cfg':
                        if 'github_enabled' in event:
                            update_github_enabled = bool(event.get('github_enabled'))
                    elif etype == 'update_seen':
                        kh = event.get('kaohao')
                        if kh:
                            update_seen[kh] = event.get('version_key', '')
                    elif etype == 'popup_add':
                        pid = int(event.get('id', 0))
                        if pid > 0:
                            _ptimes = parse_admin_popup_times(event.get('times', 1), default=1)
                            if _ptimes is None:
                                _ptimes = 1
                            admin_popups.append({
                                'id': pid,
                                'title': clamp_popup_title(event.get('title', '')),
                                'content': clamp_popup_content(event.get('content', '')),
                                'image': clamp_popup_image(event.get('image', '')),
                                'times': _ptimes,
                                'targets': parse_popup_targets(event.get('targets', [])),
                                'time': event.get('time', ''),
                                'author': event.get('author', ''),
                            })
                            next_admin_popup_id = max(next_admin_popup_id, pid + 1)
                    elif etype == 'popup_edit':
                        pid = int(event.get('id', 0))
                        for item in admin_popups:
                            if item.get('id') == pid:
                                for fld in ('title', 'content', 'time', 'author', 'image'):
                                    if fld in event:
                                        if fld == 'title':
                                            item[fld] = clamp_popup_title(event.get(fld))
                                        elif fld == 'content':
                                            item[fld] = clamp_popup_content(event.get(fld))
                                        elif fld == 'image':
                                            item[fld] = clamp_popup_image(event.get(fld))
                                        else:
                                            item[fld] = event.get(fld) or ''
                                if 'times' in event:
                                    _ptimes = parse_admin_popup_times(event.get('times'), default=item.get('times', 1))
                                    if _ptimes is not None:
                                        item['times'] = _ptimes
                                if 'targets' in event:
                                    item['targets'] = parse_popup_targets(event.get('targets'))
                                break
                    elif etype == 'popup_del':
                        pid = int(event.get('id', 0))
                        admin_popups[:] = [x for x in admin_popups if x.get('id') != pid]
                    elif etype == 'popup_move':
                        pid = int(event.get('id', 0))
                        direction = event.get('dir', '')
                        idx = next((i for i, x in enumerate(admin_popups) if x.get('id') == pid), -1)
                        if idx >= 0:
                            j = idx - 1 if direction == 'up' else idx + 1
                            if 0 <= j < len(admin_popups):
                                admin_popups[idx], admin_popups[j] = admin_popups[j], admin_popups[idx]
                    elif etype == 'popup_seen':
                        kh = event.get('kaohao')
                        pkey = event.get('key', '')
                        if kh and pkey:
                            seen_map = admin_popup_seen.get(kh)
                            if not isinstance(seen_map, dict):
                                seen_map = {}
                                admin_popup_seen[kh] = seen_map
                            if 'count' in event:
                                try:
                                    seen_map[pkey] = max(1, int(event.get('count') or 1))
                                except (TypeError, ValueError):
                                    seen_map[pkey] = int(seen_map.get(pkey, 0)) + 1
                            else:
                                # 兼容旧日志：旧版每次只记录一次已弹 key
                                seen_map[pkey] = int(seen_map.get(pkey, 0)) + 1
                    elif etype == 'popup_unseen':
                        kh = event.get('kaohao')
                        pkey = event.get('key', '')
                        seen_map = admin_popup_seen.get(kh)
                        if isinstance(seen_map, dict):
                            seen_map.pop(pkey, None)
                    elif etype == 'popup_block':
                        kh = event.get('kaohao')
                        bkey = str(event.get('key') or '')
                        if kh and bkey:
                            bm = admin_popup_blocked.get(kh)
                            if not isinstance(bm, dict):
                                bm = {}
                                admin_popup_blocked[kh] = bm
                            if event.get('value', True):
                                bm[bkey] = event.get('title') or '弹窗'
                            else:
                                bm.pop(bkey, None)
                    elif etype == 'notice_2027_seen':
                        kh = event.get('kaohao')
                        if kh:
                            if event.get('value', True):
                                notice_2027_seen[kh] = True
                            else:
                                notice_2027_seen.pop(kh, None)
                    elif etype == 'admin_pass_cfg':
                        if 'enabled' in event:
                            admin_pass_enabled = bool(event.get('enabled'))
                        if event.get('value'):
                            admin_pass_value = str(event.get('value'))
                    elif etype == 'notice_2027_cfg':
                        notice_2027_image = clamp_popup_image(event.get('image', ''))
                    elif etype == 'ui_version':
                        _vkh = str(event.get('kaohao') or '')
                        if _vkh:
                            ui_version_pref[_vkh] = 'old' if event.get('version') == 'old' else 'new'
                    elif etype == 'access_log_ip_cfg':
                        _ip = str(event.get('ip') or '').strip()
                        if _ip:
                            if event.get('value', True):
                                if _ip not in access_log_hidden_ips:
                                    access_log_hidden_ips.append(_ip)
                            elif _ip in access_log_hidden_ips:
                                access_log_hidden_ips.remove(_ip)
                    elif etype == 'primary_student_add':
                        try:
                            _sid = int(event.get('id', 0))
                        except (TypeError, ValueError):
                            _sid = 0
                        if _sid > 0 and not any(x.get('id') == _sid for x in primary_school_students):
                            primary_school_students.append({
                                'id': _sid,
                                'name': str(event.get('name') or ''),
                                'middle_kaohao': str(event.get('middle_kaohao') or ''),
                                'primary_kaohao': str(event.get('primary_kaohao') or ''),
                                'password': str(event.get('password') or ''),
                            })
                            next_primary_student_id = max(next_primary_student_id, _sid + 1)
                    elif etype == 'primary_student_edit':
                        try:
                            _sid = int(event.get('id', 0))
                        except (TypeError, ValueError):
                            _sid = 0
                        for _item in primary_school_students:
                            if _item.get('id') == _sid:
                                for _fld in ('name', 'middle_kaohao', 'primary_kaohao', 'password'):
                                    if _fld in event:
                                        _item[_fld] = str(event.get(_fld) or '')
                                break
                    elif etype == 'primary_student_del':
                        try:
                            _sid = int(event.get('id', 0))
                        except (TypeError, ValueError):
                            _sid = 0
                        primary_school_students[:] = [x for x in primary_school_students if x.get('id') != _sid]
                    else:
                        continue
                    applied += 1
                except Exception as e:
                    logging.warning(f"[状态] log.txt 第 {lineno} 行应用失败: {e}")
        logging.info(f"[状态] 已从 log.txt 回放 {applied} 条状态事件")
    except Exception as e:
        logging.error(f"[状态] 读取 log.txt 失败: {e}")

def write_state_snapshot():
    """首次运行（log.txt 不存在）时，把当前内存状态写成初始快照。"""
    if os.path.exists(STATE_LOG_PATH):
        return
    for user in user_data:
        append_state_event('user_pwd', kaohao=user['kaohao'], password=user['password'])
    for name, pwd in teacher_passwords.items():
        append_state_event('teacher_pwd', name=name, password=pwd)
    for kh in op_list:
        append_state_event('op', kaohao=kh, value=True)
    for kh in ban_list:
        append_state_event('ban', kaohao=kh, value=True)
    for kh, value in privacy_settings.items():
        append_state_event('privacy', kaohao=kh, value=value)
    for kh, value in dark_mode_preferences.items():
        append_state_event('dark', kaohao=kh, value=value)
    for pk, lvl in user_permissions.items():
        append_state_event('perm', key=pk, value=lvl)
    for _ps in primary_school_students:
        append_state_event('primary_student_add', **_ps)

# ====================== 更新日志（V2.5.4-beta.2） ======================
GITHUB_RELEASES_REPO = 'lao6618/mzxw'
GITHUB_LATEST_RELEASE_API = 'https://api.github.com/repos/lao6618/mzxw/releases/latest'
GITHUB_TAGS_API = 'https://api.github.com/repos/lao6618/mzxw/tags?per_page=1'
update_logs = []            # 五、六权限手动写入的更新日志
next_update_log_id = 1
update_github_enabled = True   # 没有手动日志时，是否自动读取 GitHub 最新 Release
update_seen = {}            # {考号: 已看过弹窗的版本 key}
_gh_update_cache = {'ts': 0.0, 'fail_ts': 0.0, 'data': None, 'error': ''}
_UPDATE_CACHE_SECONDS = 30 * 60

# ====================== 自定义弹窗（/admin/popup 弹窗管理） ======================
# 列表顺序即弹出顺序；在首页“更新提示”等弹窗全部关闭后依次弹出。
# 每条弹窗可设置显示次数 times：-1 表示无限次，1~100 表示该账号最多看到几次（0 不允许）。
# key = id + 最后修改时间；修改标题/内容/次数后 time 更新、key 变化，会重新弹出。
# 所有弹窗内容最长 10000 字，超出部分截断丢弃。
admin_popups = []
next_admin_popup_id = 1
admin_popup_seen = {}       # {考号: {弹窗 key: 已弹出次数}}
ADMIN_POPUP_MAX_CHARS = 10000
ADMIN_POPUP_MAX_TIMES = 100
ADMIN_POPUP_TITLE_MAX_CHARS = 60


def admin_popup_key(item):
    """弹窗的版本 key（id + 最后修改时间）。"""
    return '%s:%s' % (item.get('id', ''), item.get('time', ''))


def parse_admin_popup_times(raw, default=1):
    """解析弹窗显示次数：-1（无限次）或 1~100 的整数；不合法返回 None（不包含 0）。"""
    if raw is None or str(raw).strip() == '':
        return default
    try:
        val = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    if val == -1:
        return -1
    if 1 <= val <= ADMIN_POPUP_MAX_TIMES:
        return val
    return None


def parse_popup_targets(raw):
    """解析弹窗定向用户：支持逗号/中文逗号/分号/换行/空格分隔，空表示所有用户。"""
    if raw is None or raw == '':
        return []
    if isinstance(raw, (list, tuple, set)):
        parts = []
        for item in raw:
            parts.extend(re.split(r'[,，;；\s]+', str(item or '')))
    else:
        parts = re.split(r'[,，;；\s]+', str(raw))
    out = []
    seen = set()
    for p in parts:
        p = str(p or '').strip()[:64]
        if p and p not in seen:
            seen.add(p)
            out.append(p)
            if len(out) >= 200:
                break
    return out


def clamp_popup_content(text):
    """弹窗内容最多 10000 字，多出的部分直接截掉。"""
    return str(text or '')[:ADMIN_POPUP_MAX_CHARS]


def clamp_popup_title(text):
    return str(text or '').strip()[:ADMIN_POPUP_TITLE_MAX_CHARS]


def clamp_popup_image(url):
    """弹窗图片地址：仅允许 http(s)、站内绝对路径或 data:image；空串表示没有图片。"""
    url = str(url or '').strip()[:2000]
    if not url:
        return ''
    if re.match(r'^(https?://|/|data:image/)', url, re.I):
        return url
    return ''


# 弹窗 / 更新日志 / 2027 提示图片：本地上传到 static/benditupian，单张不超过 1MB
BENDITUPIAN_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'benditupian')
BENDITUPIAN_URL_PREFIX = '/static/benditupian/'
MAX_BENDITUPIAN_IMAGE_BYTES = 1024 * 1024
_BENDITUPIAN_EXTS = ('jpg', 'jpeg', 'png', 'gif', 'webp', 'bmp')


def _benditupian_kind_ok(ext, data):
    """按文件头简单校验图片类型，避免改扩展名上传任意文件。"""
    if ext in ('jpg', 'jpeg'):
        return data[:3] == b'\xff\xd8\xff'
    if ext == 'png':
        return data[:8] == b'\x89PNG\r\n\x1a\n'
    if ext == 'gif':
        return data[:6] in (b'GIF87a', b'GIF89a')
    if ext == 'webp':
        return len(data) >= 12 and data[:4] == b'RIFF' and data[8:12] == b'WEBP'
    if ext == 'bmp':
        return data[:2] == b'BM'
    return False


def save_benditupian_image(file_storage):
    """把上传的图片保存到 static/benditupian，返回 (url, err_code)。"""
    if not file_storage or not getattr(file_storage, 'filename', ''):
        return '', ''
    ext = os.path.splitext(file_storage.filename or '')[1].lower().lstrip('.')
    if ext not in _BENDITUPIAN_EXTS:
        return '', 'image_invalid'
    try:
        data = file_storage.read(MAX_BENDITUPIAN_IMAGE_BYTES + 1)
    except Exception:
        return '', 'image_invalid'
    if not data:
        return '', 'image_invalid'
    if len(data) > MAX_BENDITUPIAN_IMAGE_BYTES:
        return '', 'image_too_big'
    if not _benditupian_kind_ok(ext, data):
        return '', 'image_invalid'
    name = '%s_%s.%s' % (datetime.now().strftime('%Y%m%d%H%M%S'), uuid.uuid4().hex[:10], ext)
    try:
        os.makedirs(BENDITUPIAN_DIR, exist_ok=True)
        with open(os.path.join(BENDITUPIAN_DIR, name), 'wb') as fp:
            fp.write(data)
    except Exception as e:
        logging.error('[弹窗图片] 保存失败: %s' % e)
        return '', 'image_save_fail'
    return BENDITUPIAN_URL_PREFIX + name, ''


def remove_benditupian_image(url):
    """删除本站 static/benditupian 下由本地上传的图片（外部链接/旧数据不处理）。"""
    url = str(url or '').strip()
    if not url.startswith(BENDITUPIAN_URL_PREFIX):
        return
    name = url[len(BENDITUPIAN_URL_PREFIX):].split('?', 1)[0]
    if not name or '/' in name or '\\' in name or name.startswith('.'):
        return
    base = os.path.abspath(BENDITUPIAN_DIR)
    path = os.path.abspath(os.path.join(base, name))
    try:
        if os.path.commonpath([base, path]) == base and os.path.isfile(path):
            os.remove(path)
    except Exception:
        pass


# ====================== 弹窗屏蔽 / 2027 提示 / 管理员操作口令 ======================
admin_popup_blocked = {}    # {考号: {弹窗标识: 标题}}
notice_2027_seen = {}       # {考号: True}，2027 提示是否已点过“我知道了”
notice_2027_image = ''      # 2027 提示弹窗插图（本地上传到 static/benditupian，上传后覆盖默认图）
NOTICE_2027_DEFAULT_IMAGE = '/static/benditupian/notice_2027.png'  # 2027 提示默认插图（红色手绘图案）
NOTICE_2027_BLOCK_KEY = 'notice_2027'
NOTICE_2027_SEEN_KEY = 'notice:2027-01-01'
NOTICE_2027_TITLE = '网站开放范围提示'
NOTICE_2027_TEXT = '因个人因素和为遵守相关法律法规，《每周新闻》网站暂不对外完整开放，包括‘闲得慌’和‘照片’，非常抱歉qwq……'
ADMIN_PASS_OWNER_IPS = ('192.0.2.1',)
ADMIN_PASS_DEFAULT = '123456'
admin_pass_enabled = True
admin_pass_value = ADMIN_PASS_DEFAULT
_ADMIN_PASS_SUPER_PATHS = ('/do_set_perm', '/admin/add_ip', '/admin/op_pass', '/admin/op_pass/action')
_ADMIN_PASS_JSON_PATHS = ('/get_all_user_passwords', '/get_user_password')


def notice_2027_active():
    """2027-01-01 00:00（北京时间）后显示网站开放范围提示。"""
    return datetime.now(BEIJING_TZ) >= PERM_SYSTEM_EFFECTIVE


def is_admin_pass_owner():
    return get_client_ip() in ADMIN_PASS_OWNER_IPS


def admin_pass_required():
    return bool(admin_pass_enabled) and not is_admin_pass_owner()


def _blocked_popup_map(kaohao):
    bm = admin_popup_blocked.get(kaohao)
    if not isinstance(bm, dict):
        bm = {}
        admin_popup_blocked[kaohao] = bm
    return bm


def blocked_popup_title(key, stored=''):
    if key == NOTICE_2027_BLOCK_KEY:
        return NOTICE_2027_TITLE
    if str(key).startswith('update:'):
        return '更新提示'
    for item in admin_popups:
        if str(item.get('id')) == str(key):
            return item.get('title') or '提示'
    return stored or '弹窗'


def _admin_pass_hidden_fields():
    if request.method == 'POST':
        pairs = [(k, v) for k, vals in request.form.lists() if k != 'admin_pass' for v in vals]
    else:
        pairs = [(k, v) for k, vals in request.args.lists() if k != 'admin_pass' for v in vals]
    return ''.join(
        '<input type="hidden" name="%s" value="%s">' % (html_escape(k, quote=True), html_escape(v, quote=True))
        for k, v in pairs
    )


def render_admin_pass_dialog(error=False):
    fields = _admin_pass_hidden_fields()
    method = 'post' if request.method == 'POST' else 'get'
    err_html = '<div class="ap-err">口令错误，请重新输入</div>' if error else ''
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
<title>管理员操作验证</title>
<link href="{{ bootstrap_css }}" rel="stylesheet">
<style>
body { min-height:100vh; display:flex; align-items:center; justify-content:center; padding:20px; margin:0;
  font-family:"微软雅黑",-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;
  background:linear-gradient(-45deg,#f0f4f8,#e6f0ff,#d4e4ff,#f0f4f8); background-size:400% 400%; animation:bg 10s ease infinite; }
@keyframes bg { 0%{background-position:0% 50%} 50%{background-position:100% 50%} 100%{background-position:0% 50%} }
.ap-mask { position:fixed; inset:0; background:rgba(15,23,42,.35); display:flex; align-items:center; justify-content:center; padding:16px; }
.ap-card { background:#fff; width:100%; max-width:380px; border-radius:16px; padding:24px 22px 20px; box-shadow:0 18px 50px rgba(0,0,0,.25); }
.ap-title { font-size:19px; font-weight:700; color:#1a3b8c; text-align:center; margin:0 0 6px; }
.ap-sub { font-size:13px; color:#7a869a; text-align:center; line-height:1.6; margin-bottom:16px; }
.ap-input { width:100%; box-sizing:border-box; height:44px; border:1px solid #cfd8e8; border-radius:10px; padding:0 12px; font-size:16px; outline:none; }
.ap-input:focus { border-color:#1a3b8c; box-shadow:0 0 0 2px rgba(26,59,140,.12); }
.ap-err { color:#e74c3c; font-size:13px; margin-top:8px; text-align:center; }
.ap-btns { display:flex; gap:10px; margin-top:16px; }
.ap-btn { flex:1; height:42px; border-radius:10px; border:none; font-size:15px; font-weight:600; cursor:pointer; text-decoration:none; display:flex; align-items:center; justify-content:center; }
.ap-btn.primary { background:#1a3b8c; color:#fff; }
.ap-btn.ghost { background:#eef2ff; color:#1a3b8c; }
</style>
</head>
<body>
<div class="ap-mask">
  <form class="ap-card" method="{{ method }}" action="{{ action }}">
    {{ fields|safe }}
    <h2 class="ap-title">🔒 管理员操作验证</h2>
    <div class="ap-sub">当前 IP 执行管理员操作需要输入操作口令</div>
    <input class="ap-input" type="password" name="admin_pass" placeholder="请输入操作口令" autocomplete="off" autofocus required>
    {{ err_html|safe }}
    <div class="ap-btns">
      <a class="ap-btn ghost" href="{{ url_for('admin') }}">取消</a>
      <button class="ap-btn primary" type="submit">确认</button>
    </div>
  </form>
</div>
</body>
</html>
''', bootstrap_css=bootstrap_css, method=method, action=request.path, fields=fields, err_html=err_html)


def require_admin_pass(f):
    """非站长 IP 执行管理员操作时，每次都要输入操作口令。"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if request.path in _ADMIN_PASS_SUPER_PATHS or request.path.startswith('/admin/unban_ip/'):
            if not is_super_admin():
                return f(*args, **kwargs)
        if not can_access_admin() or not admin_pass_required():
            return f(*args, **kwargs)
        supplied = (request.values.get('admin_pass') or '').strip()
        if supplied == admin_pass_value:
            return f(*args, **kwargs)
        if request.path in _ADMIN_PASS_JSON_PATHS:
            return jsonify({'success': False, 'need_admin_pass': True, 'message': '请输入管理员操作口令'})
        return render_admin_pass_dialog(error=bool(supplied))
    return decorated_function
_UPDATE_FAIL_CACHE_SECONDS = 60


def clean_update_content(text):
    """把 GitHub Release 的 Markdown 文本转成适合直接阅读的纯文本。"""
    if not text:
        return ''
    out = []
    for raw_line in str(text).replace('\r\n', '\n').replace('\r', '\n').split('\n'):
        line = raw_line.strip()
        if not line:
            if out and out[-1] != '':
                out.append('')
            continue
        line = re.sub(r'^#{1,6}\s*', '', line)
        line = re.sub(r'^[-*]\s+', '· ', line)
        line = line.replace('**', '').replace('__', '')
        line = re.sub(r'`([^`]*)`', r'\1', line)
        out.append(line.rstrip())
    while out and out[-1] == '':
        out.pop()
    return '\n'.join(out)


def fetch_github_latest_release(force=False):
    """读取 GitHub 仓库最新 Release（没有 Release 时退回最新 tag），带内存缓存。
    返回 (info, error)：info 可能来自过期缓存；error 为空表示本次刷新成功。
    """
    now = time.time()
    cache = _gh_update_cache
    if not force:
        if cache['data'] is not None and now - cache['ts'] < _UPDATE_CACHE_SECONDS:
            return cache['data'], ''
        if cache['error'] and now - cache['fail_ts'] < _UPDATE_FAIL_CACHE_SECONDS:
            return cache['data'], cache['error']
    headers = {'User-Agent': 'MZXW-Website', 'Accept': 'application/vnd.github+json'}
    info = None
    err = ''
    try:
        req = urllib.request.Request(GITHUB_LATEST_RELEASE_API, headers=headers)
        with urllib.request.urlopen(req, timeout=6) as resp:
            raw_body = resp.read().decode('utf-8', 'replace')
        data = json.loads(raw_body)
        tag = str(data.get('tag_name') or '').strip()
        if tag:
            info = {
                'version': tag,
                'title': str(data.get('name') or tag).strip(),
                'content': str(data.get('body') or '').strip(),
                'time': str(data.get('published_at') or '')[:10],
                'url': str(data.get('html_url') or ('https://github.com/%s/releases' % GITHUB_RELEASES_REPO)),
            }
    except Exception as e:
        err = str(e)
        logging.warning('[更新日志] 读取 GitHub 最新 Release 失败: %s' % e)
    if info is None:
        try:
            req = urllib.request.Request(GITHUB_TAGS_API, headers=headers)
            with urllib.request.urlopen(req, timeout=6) as resp:
                raw_body = resp.read().decode('utf-8', 'replace')
            tags = json.loads(raw_body)
            if isinstance(tags, list) and tags:
                tag = str(tags[0].get('name') or '').strip()
                if tag:
                    info = {
                        'version': tag,
                        'title': tag,
                        'content': '',
                        'time': '',
                        'url': 'https://github.com/%s/releases' % GITHUB_RELEASES_REPO,
                    }
        except Exception as e:
            err = err or str(e)
            logging.warning('[更新日志] 读取 GitHub tags 失败: %s' % e)
    if info is not None:
        cache['data'] = info
        cache['ts'] = time.time()
        cache['error'] = ''
        return info, ''
    cache['error'] = err or 'fetch failed'
    cache['fail_ts'] = time.time()
    logging.warning('[更新日志] GitHub 读取失败，沿用缓存: %s' % (err or 'fetch failed'))
    return cache['data'], cache['error']


def get_effective_update_log(force_github=False):
    """当前生效的更新日志：有手动写入就取最新一条，否则按需读取 GitHub 最新发布。"""
    if update_logs:
        item = max(update_logs, key=lambda x: x.get('id', 0))
        d = dict(item)
        d['image'] = clamp_popup_image(item.get('image', ''))
        d['source'] = 'manual'
        d['key'] = 'manual:%s:%s' % (item.get('id'), item.get('version', ''))
        return d
    if not update_github_enabled:
        return None
    gh, _err = fetch_github_latest_release(force=force_github)
    if not gh:
        return None
    version = str(gh.get('version') or '').strip()
    d = {
        'version': version,
        'title': str(gh.get('title') or version).strip(),
        'content': clean_update_content(gh.get('content') or '') or '暂无详细更新说明',
        'image': '',
        'time': str(gh.get('time') or '').strip(),
        'url': str(gh.get('url') or '').strip(),
        'source': 'github',
    }
    d['key'] = 'github:%s' % version
    return d


def _safe_next_url(target):
    """只允许站内相对路径，防止登录后跳转被利用做外站跳转；登录/登出页本身不允许回跳。"""
    raw = (target or '').strip()
    if not raw or not raw.startswith('/') or raw.startswith('//'):
        return ''
    if '\\' in raw or '\r' in raw or '\n' in raw:
        return ''
    path_only = raw.split('?', 1)[0]
    blocked = ('/login_page', '/login_page_teacher', '/do_login', '/do_login_teacher',
               '/logout', '/restore_login', '/register', '/do_register',
               '/register_page_teacher', '/do_register_teacher')
    for b in blocked:
        if path_only == b or path_only.startswith(b + '/'):
            return ''
    return raw


load_state_log()
write_state_snapshot()

# 上传目录
UPLOAD_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'wenjian')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
# 文件大小限制：单个文件最大 1MB（上传格式不限、支持一次选择多个文件）
MAX_UPLOAD_SIZE = 1024 * 1024


def _clean_upload_filename(original):
    """保留原始文件名（支持中文与任意扩展名），去掉路径与非法字符，防止路径穿越。"""
    name = (original or '').replace('\\', '/').rsplit('/', 1)[-1].strip()
    name = re.sub(r'[\x00-\x1f\x7f/\\:*?"<>|]', '_', name)
    name = name.strip(' .')
    if not name:
        return 'upload_' + uuid.uuid4().hex[:12]
    stem, ext = os.path.splitext(name)
    if not stem:
        stem, ext = name, ''
    return stem[:120] + ext[:20]

def get_user_dark_mode(kaohao):
    if kaohao and kaohao in dark_mode_preferences:
        return dark_mode_preferences[kaohao]
    return False

def get_user_ui_version(kaohao):
    """个人中心界面版本：'new'（默认新版）或 'old'（旧版）。"""
    if kaohao and ui_version_pref.get(kaohao) == 'old':
        return 'old'
    return 'new'

def get_dark_mode_css(dark_mode):
    if not dark_mode:
        return ""
    return """
    <style id="dark-mode-style">
        body {
            background: linear-gradient(-45deg, #1a1a2e, #16213e, #0f3460, #1a1a2e) !important;
            background-size: 400% 400% !important;
            animation: gradientBG 10s ease infinite !important;
        }
        .main-card, .login-card, .reg-card, .pwd-card, .settings-card,
        .feedback-card, .container-box, .filter-section, .card-item,
        .admin-card {
            background: #2d2d44 !important;
            color: #e0e0e0 !important;
            box-shadow: 0 10px 40px rgba(0,0,0,0.5) !important;
        }
        .card-item.teacher-card {
            background: #3d2e1a !important;
        }
        .card-item.student-card {
            background: rgba(45, 45, 68, 0.55) !important;
            backdrop-filter: blur(20px) !important;
            -webkit-backdrop-filter: blur(20px) !important;
            border: 1px solid rgba(255, 255, 255, 0.08) !important;
            border-left: 4px solid #1a3b8c !important;
        }
        .card-item .name, .main-title, .login-title, .reg-title, .pwd-title,
        .settings-title, .feedback-title, .page-title, .admin-title,
        .welcome-text, .news-title, .section-title, .user-name,
        .title, .sidebar-title {
            color: #e0e0e0 !important;
        }
        .section-title.teacher-title {
            color: #e67e22 !important;
            border-bottom-color: #e67e22 !important;
        }
        .card-item .info-row {
            color: #b0b0b0 !important;
            border-bottom-color: #444 !important;
        }
        .card-item .label {
            color: #d0d0d0 !important;
        }
        .form-control, .pwd-input, .captcha-input {
            background: #1a1a2e !important;
            color: #e0e0e0 !important;
            border-color: #555 !important;
        }
        .form-control::placeholder, .pwd-input::placeholder, .captcha-input::placeholder {
            color: #888 !important;
        }
        .form-control:focus, .pwd-input:focus, .captcha-input:focus {
            background: #1a1a2e !important;
            color: #e0e0e0 !important;
            border-color: #e0e0e0 !important;
            box-shadow: 0 0 0 0.2rem rgba(255,255,255,0.15) !important;
        }
        .settings-item {
            border-bottom-color: #444 !important;
        }
        .settings-item .label {
            color: #e0e0e0 !important;
        }
        .settings-item .desc {
            color: #aaa !important;
        }
        .slider {
            background-color: #555 !important;
        }
        .switch input:checked + .slider {
            background-color: #e0e0e0 !important;
        }
        .sidebar {
            background: #1a1a2e !important;
        }
        .navbar-custom {
            background: #1a1a2e !important;
        }
        .footer-custom {
            background: #1a1a2e !important;
            color: #888 !important;
        }
        .feed-list .card {
            background: #2d2d44 !important;
            color: #e0e0e0 !important;
        }
        .card-body {
            color: #e0e0e0 !important;
        }
        .text-muted {
            color: #888 !important;
        }
        hr {
            border-color: #444 !important;
        }
        .settings-card, .privacy-card {
            background: #2d2d44 !important;
            color: #e0e0e0 !important;
        }
        .privacy-status.hidden {
            background: #4a1a1a !important;
            color: #ff8888 !important;
            border-color: #662222 !important;
        }
        .privacy-status.visible {
            background: #1a4a1a !important;
            color: #88ff88 !important;
            border-color: #226622 !important;
        }
        .status-text.hidden {
            background: #4a1a1a !important;
            color: #ff8888 !important;
            border-color: #662222 !important;
        }
        .status-text.visible {
            background: #1a4a1a !important;
            color: #88ff88 !important;
            border-color: #226622 !important;
        }
        .ip-list {
            background: #1a1a2e !important;
            color: #e0e0e0 !important;
        }
        .ip-list p {
            border-bottom-color: #444 !important;
            color: #e0e0e0 !important;
        }
        .sidebar h3, .sidebar p {
            color: #e0e0e0 !important;
        }
        .check-item {
            color: #e0e0e0 !important;
        }
        h5 {
            color: #e0e0e0 !important;
        }
        h4 {
            color: #e0e0e0 !important;
        }
        .modal-content {
            background: #2d2d44 !important;
            color: #e0e0e0 !important;
        }
        .modal-body p, .modal-header .modal-title {
            color: #e0e0e0 !important;
        }
        .countdown {
            color: #e0e0e0 !important;
        }
        .search-group input, .filter-group select {
            background: #1a1a2e !important;
            color: #e0e0e0 !important;
            border-color: #555 !important;
        }
        .search-group input::placeholder {
            color: #888 !important;
        }
        .search-group label, .filter-group label {
            color: #e0e0e0 !important;
        }
        .pwd-result.success {
            background: #1a4a1a !important;
            color: #88ff88 !important;
            border-color: #226622 !important;
        }
        .pwd-result.error {
            background: #4a1a1a !important;
            color: #ff8888 !important;
            border-color: #662222 !important;
        }
        .pwd-result.info {
            background: #1a3a4a !important;
            color: #88ddff !important;
            border-color: #225566 !important;
        }
        /* 个人中心 */
        .pc-card {
            background: #2d2d44 !important;
            color: #e0e0e0 !important;
            box-shadow: 0 10px 40px rgba(0,0,0,0.5) !important;
        }
        .pc-card .pc-name, .pc-card .pc-title, .pc-card .pc-row-label,
        .pc-card .pc-stat-value, .pc-card .pc-tile-label,
        .pc-card .pc-update-ver, .pc-card .pc-feed-content {
            color: #e0e0e0 !important;
        }
        .pc-card .pc-sub, .pc-card .pc-row-desc, .pc-card .pc-stat-label,
        .pc-card .pc-tile-desc, .pc-card .pc-feed-time,
        .pc-card .pc-empty, .pc-card .pc-update-content, .pc-card .pc-update-time {
            color: #aaa !important;
        }
        .pc-card .pc-title::before { background: #e0e0e0 !important; }
        .pc-card .pc-stat, .pc-card .pc-tile, .pc-card .pc-feed-item {
            background: #1a1a2e !important;
            border-color: #444 !important;
            color: #e0e0e0 !important;
        }
        .pc-card .pc-row { border-bottom-color: #444 !important; }
        .pc-card .pc-tag-perm { background: #3b6fd4 !important; color: #fff !important; }
        .pc-card .pc-link-btn { background: #3b6fd4 !important; color: #fff !important; }
    </style>
    """

@app.before_request
def check_ban():
    allowed_routes_no_login = [
        '/',
        '/login_page', '/register', '/register_page_teacher',
        '/do_login', '/do_register', '/do_register_teacher',
        '/login_page_teacher', '/do_login_teacher',
        '/static', '/refresh_captcha', '/verify_captcha',
        '/lao_6618', '/mzxw', '/ban', '/favicon.ico', '/logout', '/restore_login',
        '/api/client_version'
    ]
    if not perm_system_active():
        # 权限系统生效前：与旧版一致，未登录也可以访问下载页
        allowed_routes_no_login.append('/mzxw_download')
    path = request.path
    is_allowed = False
    for route in allowed_routes_no_login:
        if path == route or path.startswith(route + '/'):
            is_allowed = True
            break
    if 'logged_in' not in session and not is_allowed:
        target = request.path + (('?' + request.query_string.decode('utf-8', 'ignore')) if request.query_string else '')
        return redirect(url_for('login_page', next=target))
    ip = get_client_ip()
    if is_ip_banned(ip):
        return render_ip_banned_page()
    if 'logged_in' in session and session.get('login_kaohao', '') in ban_list:
        # 放行封禁页、退出登录、登录页和静态资源，否则会形成无限重定向
        if (path not in ('/ban', '/logout', '/login_page', '/do_login',
                         '/login_page_teacher', '/do_login_teacher')
                and not path.startswith('/static/')):
            return redirect(url_for('ban_page'))

@app.route('/')
def index():
    ip = get_client_ip()
    check_ip_rate_limit(ip)
    dark_mode = False
    if 'logged_in' in session:
        dark_mode = get_user_dark_mode(session.get('login_kaohao', ''))
    dark_mode_css = get_dark_mode_css(dark_mode)
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>折桂叁班《每周新闻》</title>
    <meta name="msvalidate.01" content="908B1A180DD6B98A02175DBD0402F33D" />
    <meta name="description" content="折桂叁班《每周新闻》">
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
            -webkit-tap-highlight-color: transparent;
        }
        body {
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            padding: 24px 18px;
            position: relative;
            overflow: hidden;
            background: linear-gradient(135deg, #eef4ff 0%, #e6efff 48%, #f4f7ff 100%);
        }
        body::before, body::after {
            content: "";
            position: fixed;
            border-radius: 50%;
            pointer-events: none;
        }
        body::before {
            width: 420px; height: 420px;
            top: -180px; right: -130px;
            background: radial-gradient(circle, rgba(59,130,246,0.20), rgba(59,130,246,0) 70%);
        }
        body::after {
            width: 360px; height: 360px;
            bottom: -170px; left: -120px;
            background: radial-gradient(circle, rgba(99,102,241,0.14), rgba(99,102,241,0) 70%);
        }
        .entry-card {
            position: relative;
            width: 100%;
            max-width: 430px;
            background: rgba(255,255,255,0.95);
            border: 1px solid rgba(26,59,140,0.08);
            border-radius: 26px;
            overflow: hidden;
            box-shadow: 0 22px 60px rgba(26,59,140,0.14);
        }
        .entry-hero {
            position: relative;
            overflow: hidden;
            padding: 38px 28px 34px;
            text-align: center;
            color: #fff;
            background: linear-gradient(125deg, #1e3a8a 0%, #2455c4 52%, #3b82f6 100%);
        }
        .entry-hero::before, .entry-hero::after {
            content: "";
            position: absolute;
            border-radius: 50%;
            pointer-events: none;
        }
        .entry-hero::before {
            width: 240px; height: 240px;
            right: -80px; top: -110px;
            background: radial-gradient(circle, rgba(255,255,255,0.20), rgba(255,255,255,0) 70%);
        }
        .entry-hero::after {
            width: 180px; height: 180px;
            left: -70px; bottom: -100px;
            background: radial-gradient(circle, rgba(147,197,253,0.22), rgba(147,197,253,0) 70%);
        }
        .entry-logo-wrap {
            position: relative;
            width: 82px; height: 82px;
            margin: 0 auto 18px;
            border-radius: 22px;
            background: rgba(255,255,255,0.18);
            border: 1px solid rgba(255,255,255,0.28);
            display: flex; align-items: center; justify-content: center;
            box-shadow: 0 8px 22px rgba(0,0,0,0.12);
        }
        .avatar-img {
            width: 64px; height: 64px;
            border-radius: 15px;
            object-fit: cover;
            cursor: default;
            pointer-events: none;
            user-select: none;
        }
        .entry-eyebrow {
            position: relative;
            font-size: 11px;
            font-weight: 700;
            letter-spacing: 3px;
            color: rgba(255,255,255,0.72);
        }
        .main-title {
            position: relative;
            font-size: 33px;
            font-weight: 800;
            letter-spacing: 2px;
            color: #fff;
            white-space: nowrap;
            margin: 8px 0 8px;
        }
        .main-subtitle {
            position: relative;
            font-size: 13.5px;
            color: rgba(255,255,255,0.84);
        }
        .entry-body {
            padding: 26px 28px 28px;
        }
        .agreement-text {
            font-size: 12px;
            color: #7c8aa5;
            line-height: 1.8;
            background: #f5f8ff;
            border: 1px solid rgba(26,59,140,0.07);
            border-radius: 14px;
            padding: 12px 14px;
        }
        .agreement-text a {
            color: #2455c4;
            text-decoration: none;
            font-weight: 600;
        }
        .agreement-text a:hover { text-decoration: underline; }
        .btn-group-custom { margin-top: 22px; }
        .btn-custom {
            width: 100%;
            height: 52px;
            border: none;
            border-radius: 14px;
            font-size: 17px;
            font-weight: 700;
            color: #fff;
            background: linear-gradient(125deg, #1e3a8a, #2455c4 55%, #3b82f6);
            box-shadow: 0 10px 24px rgba(37,99,235,0.26);
            cursor: pointer;
            display: flex; align-items: center; justify-content: center; gap: 10px;
            font-family: inherit;
            transition: transform 0.18s, box-shadow 0.18s;
            touch-action: manipulation;
        }
        .btn-custom:hover { transform: translateY(-2px); box-shadow: 0 14px 30px rgba(37,99,235,0.34); }
        .btn-custom:active { transform: scale(0.98); }
        .btn-custom .btn-arrow { font-size: 20px; font-weight: 400; transition: transform 0.18s; }
        .btn-custom:hover .btn-arrow { transform: translateX(3px); }
        .entry-foot {
            margin-top: 16px;
            text-align: center;
            font-size: 12px;
            color: #9aa7bf;
        }
        {% if dark_mode %}
        body { background: linear-gradient(135deg, #0f172a 0%, #16213c 55%, #1a2746 100%); }
        .entry-card { background: rgba(27,36,58,0.96); border-color: rgba(255,255,255,0.08); box-shadow: 0 22px 60px rgba(0,0,0,0.45); }
        .entry-body { color: #d5d9e6; }
        .agreement-text { background: rgba(255,255,255,0.05); border-color: rgba(255,255,255,0.08); color: #9aa3b8; }
        .agreement-text a { color: #7aa7ff; }
        .entry-foot { color: #707a94; }
        {% endif %}
        @media (max-width: 480px) {
            body { padding: 16px 14px; }
            .entry-hero { padding: 30px 20px 28px; }
            .main-title { font-size: 27px; }
            .entry-body { padding: 22px 18px 24px; }
            .agreement-text { font-size: 11px; }
            .btn-custom { height: 48px; font-size: 16px; }
        }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
    <div class="entry-card">
        <div class="entry-hero">
            <div class="entry-logo-wrap">
                <img src="/static/mzxw_1.png" class="avatar-img no-zoom" alt="图标" onerror="this.style.display='none'">
            </div>
            <div class="entry-eyebrow">WEEKLY NEWS</div>
            <h1 class="main-title">《每周新闻》</h1>
            <div class="main-subtitle">登录即开启本周内容</div>
        </div>
        <div class="entry-body">
            <div class="agreement-text">登录即代表您同意<a href="/mzxw" target="_blank">《每周新闻 观看须知》《每周新闻 互动系统同意事项》《每周新闻 网络内容同意事项》</a></div>
            <div class="btn-group-custom">
                <button class="btn-custom" onclick="location.href='{{ url_for('login_page') }}'">登陆<span class="btn-arrow">→</span></button>
            </div>
            <div class="entry-foot">每周新闻 · 欢迎回来</div>
        </div>
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css, dark_mode=dark_mode, dark_mode_css=dark_mode_css)

# ====================== 登录和注册页面 ======================
@app.route('/login_page')
def login_page():
    ip = get_client_ip()
    if is_ip_banned(ip):
        return render_template_string("""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="UTF-8">
            <title>每周新闻</title>
            <style>
                body { font-family: "微软雅黑", sans-serif; min-height: 100vh; display: flex; align-items: center; justify-content: center; background: #f5f5f5; text-align: center; padding: 20px; }
                .ban-text { font-size: 32px; color: #ff3333; font-weight: bold; }
                .ban-sub { font-size: 18px; color: #666; margin-top: 12px; }
            </style>
        </head>
        <body>
            <div>
                <div class="ban-text">您的IP已被封禁！</div>
                <div class="ban-sub">请联系管理员处理</div>
            </div>
        </body>
        </html>
        """)
    show_warning = True
    dark_mode = False
    if 'logged_in' in session:
        dark_mode = get_user_dark_mode(session.get('login_kaohao', ''))
    dark_mode_css = get_dark_mode_css(dark_mode)
    next_url = _safe_next_url(request.args.get('next'))
    teacher_login_href = url_for('login_page_teacher', next=next_url) if next_url else url_for('login_page_teacher')
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        * {
            -webkit-tap-highlight-color: transparent;
        }
        body {
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            padding: 24px 18px;
            position: relative;
            background: linear-gradient(135deg, #eef4ff 0%, #e6efff 48%, #f4f7ff 100%);
        }
        body::before, body::after {
            content: "";
            position: fixed;
            border-radius: 50%;
            pointer-events: none;
        }
        body::before {
            width: 420px; height: 420px;
            top: -180px; right: -130px;
            background: radial-gradient(circle, rgba(59,130,246,0.20), rgba(59,130,246,0) 70%);
        }
        body::after {
            width: 360px; height: 360px;
            bottom: -170px; left: -120px;
            background: radial-gradient(circle, rgba(99,102,241,0.14), rgba(99,102,241,0) 70%);
        }
        .lp-back {
            position: absolute;
            top: 20px; left: 20px;
            display: inline-flex; align-items: center; gap: 6px;
            padding: 8px 15px;
            border-radius: 999px;
            background: rgba(255,255,255,0.82);
            border: 1px solid rgba(26,59,140,0.10);
            color: #46577d;
            font-size: 13.5px; font-weight: 600;
            text-decoration: none !important;
            box-shadow: 0 4px 14px rgba(26,59,140,0.06);
            transition: background 0.18s, color 0.18s, transform 0.18s;
            touch-action: manipulation;
        }
        .lp-back:hover { background: #eaf0ff; color: #1a3b8c; transform: translateY(-1px); }
        .lp-back:active { transform: scale(0.97); }
        .login-card {
            position: relative;
            width: 100%;
            max-width: 430px;
            background: rgba(255,255,255,0.96);
            border: 1px solid rgba(26,59,140,0.08);
            border-radius: 26px;
            overflow: hidden;
            box-shadow: 0 22px 60px rgba(26,59,140,0.14);
            margin-top: 10px;
        }
        .lp-hero {
            position: relative;
            overflow: hidden;
            padding: 26px 28px 24px;
            color: #fff;
            background: linear-gradient(125deg, #1e3a8a 0%, #2455c4 52%, #3b82f6 100%);
        }
        .lp-hero::before {
            content: "";
            position: absolute;
            width: 240px; height: 240px;
            right: -80px; top: -110px;
            border-radius: 50%;
            background: radial-gradient(circle, rgba(255,255,255,0.20), rgba(255,255,255,0) 70%);
            pointer-events: none;
        }
        .lp-brand {
            position: relative;
            display: inline-flex; align-items: center; gap: 10px;
            font-size: 12px; font-weight: 700; letter-spacing: 1px;
            color: rgba(255,255,255,0.78);
        }
        .lp-brand img {
            width: 26px; height: 26px;
            border-radius: 7px;
            object-fit: cover;
            background: rgba(255,255,255,0.2);
        }
        .login-title {
            position: relative;
            font-size: 28px; font-weight: 800;
            color: #fff; text-align: left;
            margin: 12px 0 6px;
        }
        .lp-hero-sub {
            position: relative;
            font-size: 13px;
            color: rgba(255,255,255,0.85);
        }
        .lp-body {
            padding: 24px 28px 26px;
        }
        .warning-text {
            display: {{ 'flex' if show_warning else 'none' }};
            align-items: flex-start; gap: 8px;
            padding: 10px 12px;
            border-radius: 12px;
            background: #fff5f2;
            border: 1px solid #ffd9cf;
            color: #c2410c;
            font-size: 12.5px;
            font-weight: 600;
            line-height: 1.55;
            margin-bottom: 16px;
        }
        .lp-field { margin-bottom: 14px; }
        .lp-field label {
            display: block;
            font-size: 12.5px; font-weight: 700;
            color: #46577d;
            margin-bottom: 7px;
        }
        .form-control {
            display: block;
            width: 100%;
            height: 46px;
            padding: 10px 14px;
            font-size: 15px;
            color: #1e293b;
            background: #f8faff;
            border: 1px solid #dce5f5;
            border-radius: 12px;
            outline: none;
            -webkit-appearance: none;
            appearance: none;
            transition: border-color 0.18s, box-shadow 0.18s, background 0.18s;
        }
        .form-control::placeholder { color: #a4b0c7; }
        .form-control:focus {
            background: #fff;
            border-color: #3b82f6;
            box-shadow: 0 0 0 3px rgba(59,130,246,0.14);
        }
        .lp-tip {
            padding: 10px 12px;
            border-radius: 12px;
            background: #f0f6ff;
            border: 1px solid #dbe8ff;
            color: #4a6494;
            font-size: 12px;
            line-height: 1.6;
            margin: 2px 0 16px;
        }
        .btn-submit {
            width: 100%;
            height: 50px;
            border: none;
            border-radius: 14px;
            font-size: 17px; font-weight: 700;
            color: #fff;
            background: linear-gradient(125deg, #1e3a8a, #2455c4 55%, #3b82f6);
            box-shadow: 0 10px 24px rgba(37,99,235,0.26);
            cursor: pointer;
            font-family: inherit;
            transition: transform 0.18s, box-shadow 0.18s;
            touch-action: manipulation;
        }
        .btn-submit:hover { transform: translateY(-2px); box-shadow: 0 14px 30px rgba(37,99,235,0.34); }
        .btn-submit:active { transform: scale(0.98); }
        .teacher-link {
            display: flex; align-items: center; justify-content: center; gap: 6px;
            margin-top: 18px;
            padding: 11px 14px;
            border-radius: 12px;
            background: #fff8ef;
            border: 1px solid #ffe3c2;
            color: #c2610c;
            font-size: 13.5px; font-weight: 600;
            text-decoration: none !important;
            cursor: pointer;
            transition: background 0.18s, border-color 0.18s, transform 0.18s;
            touch-action: manipulation;
        }
        .teacher-link:hover { background: #fff1df; border-color: #fcd19b; }
        .teacher-link:active { transform: scale(0.98); }
        {% if dark_mode %}
        body { background: linear-gradient(135deg, #0f172a 0%, #16213c 55%, #1a2746 100%); }
        .lp-back { background: rgba(35,46,72,0.86); border-color: rgba(255,255,255,0.08); color: #c3cbe0; }
        .lp-back:hover { background: #2c3a5e; color: #fff; }
        .login-card { background: rgba(27,36,58,0.96); border-color: rgba(255,255,255,0.08); box-shadow: 0 22px 60px rgba(0,0,0,0.45); }
        .lp-field label { color: #c3cbe0; }
        .form-control { background: rgba(255,255,255,0.06); border-color: rgba(255,255,255,0.12); color: #e8ecf6; }
        .form-control::placeholder { color: #707a94; }
        .form-control:focus { background: rgba(255,255,255,0.09); border-color: #60a5fa; box-shadow: 0 0 0 3px rgba(96,165,250,0.16); }
        .warning-text { background: rgba(194,65,12,0.14); border-color: rgba(251,146,60,0.28); color: #fdba74; }
        .lp-tip { background: rgba(59,130,246,0.12); border-color: rgba(96,165,250,0.22); color: #a9c4f5; }
        .teacher-link { background: rgba(245,158,11,0.12); border-color: rgba(251,191,36,0.26); color: #fcd34d; }
        .teacher-link:hover { background: rgba(245,158,11,0.2); }
        {% endif %}
        @media (max-width: 480px) {
            body { padding: 18px 14px; }
            .lp-back { top: 12px; left: 12px; font-size: 12.5px; padding: 6px 12px; }
            .lp-hero { padding: 22px 20px 20px; }
            .login-title { font-size: 24px; }
            .lp-body { padding: 20px 18px 22px; }
            .form-control { height: 44px; font-size: 15px; }
            .btn-submit { height: 46px; font-size: 16px; }
        }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
    <a href="{{ url_for('index') }}" class="lp-back">← 返回首页</a>
    <div class="login-card">
        <div class="lp-hero">
            <div class="lp-brand"><img src="/static/mzxw_2.png" alt="" onerror="this.style.display='none'">每周新闻</div>
            <div class="login-title">学生登录</div>
            <div class="lp-hero-sub">请输入考号、真实姓名与密码</div>
        </div>
        <div class="lp-body">
            <div class="warning-text">⚠️ 连续登录失败 5 次，该账号将被临时锁定 5 分钟</div>
            <form action="{{ url_for('do_login') }}" method="post" id="loginForm">
                <input type="hidden" name="next" value="{{ next_url }}">
                <div class="lp-field">
                    <label for="lpKaohao">考号</label>
                    <input id="lpKaohao" type="text" class="form-control" name="kaohao" placeholder="请输入考号" required inputmode="numeric">
                </div>
                <div class="lp-field">
                    <label for="lpPwd">密码</label>
                    <input id="lpPwd" type="password" class="form-control" name="password" placeholder="请输入密码（首次登录即为注册密码）" required>
                </div>
                <div class="lp-field">
                    <label for="lpName">真实姓名</label>
                    <input id="lpName" type="text" class="form-control" name="name" placeholder="请输入真实姓名" required>
                </div>
                <div id="formError" class="form-error"></div>
                <div class="lp-tip">首次登录无需注册：输入名单上的考号、真实姓名和密码，即自动注册并登录。</div>
                <button type="submit" class="btn-submit" id="loginBtn">确认登陆</button>
            </form>
            <a href="{{ teacher_login_href }}" class="teacher-link">我是老师🧑‍🏫要登录？</a>
        </div>
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, show_warning=show_warning, dark_mode=dark_mode, dark_mode_css=dark_mode_css, next_url=next_url, teacher_login_href=teacher_login_href)

@app.route('/login_page_teacher')
def login_page_teacher():
    ip = get_client_ip()
    if is_ip_banned(ip):
        return render_template_string("""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="UTF-8">
            <title>每周新闻</title>
            <style>
                body { font-family: "微软雅黑", sans-serif; min-height: 100vh; display: flex; align-items: center; justify-content: center; background: #f5f5f5; text-align: center; padding: 20px; }
                .ban-text { font-size: 32px; color: #ff3333; font-weight: bold; }
                .ban-sub { font-size: 18px; color: #666; margin-top: 12px; }
            </style>
        </head>
        <body>
            <div>
                <div class="ban-text">您的IP已被封禁！</div>
                <div class="ban-sub">请联系管理员处理</div>
            </div>
        </body>
        </html>
        """)
    show_warning = True
    dark_mode = False
    if 'logged_in' in session:
        dark_mode = get_user_dark_mode(session.get('login_kaohao', ''))
    dark_mode_css = get_dark_mode_css(dark_mode)
    next_url = _safe_next_url(request.args.get('next'))
    student_login_href = url_for('login_page', next=next_url) if next_url else url_for('login_page')
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>老师登录 - 每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        * { -webkit-tap-highlight-color: transparent; }
        body {
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            padding: 24px 18px;
            position: relative;
            background: linear-gradient(135deg, #eef4ff 0%, #e6efff 48%, #f4f7ff 100%);
        }
        body::before, body::after {
            content: "";
            position: fixed;
            border-radius: 50%;
            pointer-events: none;
        }
        body::before {
            width: 420px; height: 420px;
            top: -180px; right: -130px;
            background: radial-gradient(circle, rgba(59,130,246,0.20), rgba(59,130,246,0) 70%);
        }
        body::after {
            width: 360px; height: 360px;
            bottom: -170px; left: -120px;
            background: radial-gradient(circle, rgba(99,102,241,0.14), rgba(99,102,241,0) 70%);
        }
        .lp-back {
            position: absolute;
            top: 20px; left: 20px;
            display: inline-flex; align-items: center; gap: 6px;
            padding: 8px 15px;
            border-radius: 999px;
            background: rgba(255,255,255,0.82);
            border: 1px solid rgba(26,59,140,0.10);
            color: #46577d;
            font-size: 13.5px; font-weight: 600;
            text-decoration: none !important;
            box-shadow: 0 4px 14px rgba(26,59,140,0.06);
            transition: background 0.18s, color 0.18s, transform 0.18s;
            touch-action: manipulation;
        }
        .lp-back:hover { background: #eaf0ff; color: #1a3b8c; transform: translateY(-1px); }
        .lp-back:active { transform: scale(0.97); }
        .login-card {
            position: relative;
            width: 100%;
            max-width: 430px;
            background: rgba(255,255,255,0.96);
            border: 1px solid rgba(26,59,140,0.08);
            border-radius: 26px;
            overflow: hidden;
            box-shadow: 0 22px 60px rgba(26,59,140,0.14);
            margin-top: 10px;
        }
        .lp-hero {
            position: relative;
            overflow: hidden;
            padding: 26px 28px 24px;
            color: #fff;
            background: linear-gradient(125deg, #1e3a8a 0%, #2455c4 52%, #3b82f6 100%);
        }
        .lp-hero::before {
            content: "";
            position: absolute;
            width: 240px; height: 240px;
            right: -80px; top: -110px;
            border-radius: 50%;
            background: radial-gradient(circle, rgba(255,255,255,0.20), rgba(255,255,255,0) 70%);
            pointer-events: none;
        }
        .lp-brand {
            position: relative;
            display: inline-flex; align-items: center; gap: 10px;
            font-size: 12px; font-weight: 700; letter-spacing: 1px;
            color: rgba(255,255,255,0.78);
        }
        .lp-brand img {
            width: 26px; height: 26px;
            border-radius: 7px;
            object-fit: cover;
            background: rgba(255,255,255,0.2);
        }
        .login-title {
            position: relative;
            font-size: 28px; font-weight: 800;
            color: #fff; text-align: left;
            margin: 12px 0 6px;
        }
        .lp-hero-sub {
            position: relative;
            font-size: 13px;
            color: rgba(255,255,255,0.85);
        }
        .lp-body { padding: 24px 28px 26px; }
        .warning-text {
            display: {{ 'flex' if show_warning else 'none' }};
            align-items: flex-start; gap: 8px;
            padding: 10px 12px;
            border-radius: 12px;
            background: #fff5f2;
            border: 1px solid #ffd9cf;
            color: #c2410c;
            font-size: 12.5px;
            font-weight: 600;
            line-height: 1.55;
            margin-bottom: 16px;
        }
        .lp-field { margin-bottom: 14px; }
        .lp-field label {
            display: block;
            font-size: 12.5px; font-weight: 700;
            color: #46577d;
            margin-bottom: 7px;
        }
        .form-control {
            display: block;
            width: 100%;
            height: 46px;
            padding: 10px 14px;
            font-size: 15px;
            color: #1e293b;
            background: #f8faff;
            border: 1px solid #dce5f5;
            border-radius: 12px;
            outline: none;
            -webkit-appearance: none;
            appearance: none;
            transition: border-color 0.18s, box-shadow 0.18s, background 0.18s;
        }
        .form-control::placeholder { color: #a4b0c7; }
        .form-control:focus {
            background: #fff;
            border-color: #3b82f6;
            box-shadow: 0 0 0 3px rgba(59,130,246,0.14);
        }
        .lp-tip {
            padding: 10px 12px;
            border-radius: 12px;
            background: #fff8ef;
            border: 1px solid #ffe3c2;
            color: #9a5b14;
            font-size: 12px;
            line-height: 1.6;
            margin: 2px 0 16px;
        }
        .btn-submit {
            width: 100%;
            height: 50px;
            border: none;
            border-radius: 14px;
            font-size: 17px; font-weight: 700;
            color: #fff;
            background: linear-gradient(125deg, #1e3a8a, #2455c4 55%, #3b82f6);
            box-shadow: 0 10px 24px rgba(37,99,235,0.26);
            cursor: pointer;
            font-family: inherit;
            transition: transform 0.18s, box-shadow 0.18s;
            touch-action: manipulation;
        }
        .btn-submit:hover { transform: translateY(-2px); box-shadow: 0 14px 30px rgba(37,99,235,0.34); }
        .btn-submit:active { transform: scale(0.98); }
        .teacher-link {
            display: flex; align-items: center; justify-content: center; gap: 6px;
            margin-top: 18px;
            padding: 11px 14px;
            border-radius: 12px;
            background: #eef4ff;
            border: 1px solid #dbe8ff;
            color: #2455c4;
            font-size: 13.5px; font-weight: 600;
            text-decoration: none !important;
            cursor: pointer;
            transition: background 0.18s, border-color 0.18s, transform 0.18s;
            touch-action: manipulation;
        }
        .teacher-link:hover { background: #e2ecff; border-color: #c5daff; }
        .teacher-link:active { transform: scale(0.98); }
        {% if dark_mode %}
        body { background: linear-gradient(135deg, #0f172a 0%, #16213c 55%, #1a2746 100%); }
        .lp-back { background: rgba(35,46,72,0.86); border-color: rgba(255,255,255,0.08); color: #c3cbe0; }
        .lp-back:hover { background: #2c3a5e; color: #fff; }
        .login-card { background: rgba(27,36,58,0.96); border-color: rgba(255,255,255,0.08); box-shadow: 0 22px 60px rgba(0,0,0,0.45); }
        .lp-field label { color: #c3cbe0; }
        .form-control { background: rgba(255,255,255,0.06); border-color: rgba(255,255,255,0.12); color: #e8ecf6; }
        .form-control::placeholder { color: #707a94; }
        .form-control:focus { background: rgba(255,255,255,0.09); border-color: #60a5fa; box-shadow: 0 0 0 3px rgba(96,165,250,0.16); }
        .warning-text { background: rgba(194,65,12,0.14); border-color: rgba(251,146,60,0.28); color: #fdba74; }
        .lp-tip { background: rgba(245,158,11,0.12); border-color: rgba(251,191,36,0.26); color: #fcd34d; }
        .teacher-link { background: rgba(59,130,246,0.14); border-color: rgba(96,165,250,0.26); color: #93c5fd; }
        {% endif %}
        @media (max-width: 480px) {
            body { padding: 18px 14px; }
            .lp-back { top: 12px; left: 12px; font-size: 12.5px; padding: 6px 12px; }
            .lp-hero { padding: 22px 20px 20px; }
            .login-title { font-size: 24px; }
            .lp-body { padding: 20px 18px 22px; }
            .form-control { height: 44px; font-size: 15px; }
            .btn-submit { height: 46px; font-size: 16px; }
        }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
    <a href="{{ url_for('index') }}" class="lp-back">← 返回首页</a>
    <div class="login-card">
        <div class="lp-hero">
            <div class="lp-brand"><img src="/static/mzxw_2.png" alt="" onerror="this.style.display='none'">每周新闻</div>
            <div class="login-title">老师登录</div>
            <div class="lp-hero-sub">请输入姓名、所教课目与密码</div>
        </div>
        <div class="lp-body">
            <div class="warning-text">⚠️ 连续登录失败 5 次，该账号将被临时锁定 5 分钟</div>
            <form action="{{ url_for('do_login_teacher') }}" method="post" id="loginForm">
                <input type="hidden" name="next" value="{{ next_url }}">
                <div class="lp-field">
                    <label for="ltName">真实姓名</label>
                    <input id="ltName" type="text" class="form-control" name="name" placeholder="请输入真实姓名" required>
                </div>
                <div class="lp-field">
                    <label for="ltSubject">所教课目</label>
                    <input id="ltSubject" type="text" class="form-control" name="subject" placeholder="请输入所教课目" required>
                </div>
                <div class="lp-field">
                    <label for="ltPwd">密码</label>
                    <input id="ltPwd" type="password" class="form-control" name="password" placeholder="请输入密码（首次登录即为注册密码）" required>
                </div>
                <div id="formError" class="form-error"></div>
                <div class="lp-tip">首次登录无需注册：输入名单上的姓名、所教科目和密码，即自动注册并登录。</div>
                <button type="submit" class="btn-submit" id="loginBtn">确认登陆</button>
            </form>
            <a href="{{ student_login_href }}" class="teacher-link">我是学生，返回学生登录</a>
        </div>
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, show_warning=show_warning, dark_mode=dark_mode, dark_mode_css=dark_mode_css, next_url=next_url, student_login_href=student_login_href)

@app.route('/register_page_teacher')
def register_page_teacher():
    # 老师注册页面已移除：未注册老师可在登录页直接自动注册
    return redirect(url_for('login_page_teacher'))


@app.route('/do_register_teacher', methods=['POST'])
def do_register_teacher():
    # 老师注册接口已移除：统一引导到登录页自动注册
    return redirect(url_for('login_page_teacher'))


@app.route('/do_login_teacher', methods=['POST'])
def do_login_teacher():
    ip = get_client_ip()
    if is_ip_banned(ip):
        return render_modal('访问被拒绝', '您的IP已被封禁！请联系管理员处理。', color='#e74c3c', back_url='/')

    _cleanup_login_records()
    next_url = _safe_next_url(request.form.get('next'))
    login_back = url_for('login_page_teacher', next=next_url) if next_url else '/login_page_teacher'
    name = (request.form.get('name') or '').strip()
    subject = (request.form.get('subject') or '').strip()
    password = request.form.get('password') or ''

    key = _login_key(ip, 'teacher', name)
    lock_wait = get_login_lock_remaining(key)
    if lock_wait > 0:
        return render_modal('登录已锁定', f'登录尝试次数过多，请 {lock_wait} 秒后再试。',
                            color='#e74c3c', back_url=login_back)

    found = any(t['name'] == name and t['subject'] == subject for t in teacher_data)
    stored = teacher_passwords.get(name)
    # 自动注册：老师信息在名单内即可登录；未设置密码者用本次输入密码自动注册。
    if found and not stored and password:
        teacher_passwords[name] = password
        append_state_event('teacher_pwd', name=name, password=password)
        stored = password
    if not found or not stored or stored != password:
        register_login_failure(key)
        lock_wait = get_login_lock_remaining(key)
        if lock_wait > 0:
            return render_modal('登录已锁定', f'登录尝试次数过多，请 {lock_wait} 秒后再试。',
                                color='#e74c3c', back_url=login_back)
        return redirect(url_for('login_page_teacher', error='teacher_bad', next=next_url or None))

    clear_login_failures(key)
    session.clear()
    session['login_name'] = name
    session['login_kaohao'] = 'teacher_' + name
    session['logged_in'] = True
    session['is_teacher'] = True
    session['teacher_subject'] = subject
    return redirect(next_url or url_for('home'))


@app.route('/do_login', methods=['POST'])
def do_login():
    ip = get_client_ip()
    if is_ip_banned(ip):
        return render_modal('访问被拒绝', '您的IP已被封禁！请联系管理员处理。', color='#e74c3c', back_url='/')

    _cleanup_login_records()
    next_url = _safe_next_url(request.form.get('next'))
    login_back = url_for('login_page', next=next_url) if next_url else '/login_page'
    kaohao = (request.form.get('kaohao') or '').strip()
    password = request.form.get('password') or ''
    name = (request.form.get('name') or '').strip()

    key = _login_key(ip, 'student', kaohao)
    lock_wait = get_login_lock_remaining(key)
    if lock_wait > 0:
        return render_modal('登录已锁定', f'登录尝试次数过多，请 {lock_wait} 秒后再试。',
                            color='#e74c3c', back_url=login_back)

    if kaohao in ban_list:
        return redirect(url_for('ban_page'))

    # 自动注册：考号+姓名在名单内即可登录；未设置密码者用本次输入密码自动注册。
    found = None
    for user in user_data:
        if user['kaohao'] == kaohao and user['name'] == name:
            found = user
            break
    if found is not None and not found.get('password') and password:
        # 首次登录：把输入的密码写入并持久化（自动注册）
        found['password'] = password
        append_state_event('user_pwd', kaohao=kaohao, password=password)

    if found is not None and password and found.get('password') == password:
        clear_login_failures(key)
        session.clear()
        session['login_name'] = name
        session['login_kaohao'] = kaohao
        session['logged_in'] = True
        session['is_teacher'] = False
        if kaohao not in privacy_settings:
            privacy_settings[kaohao] = False
        return redirect(next_url or url_for('home'))

    register_login_failure(key)
    lock_wait = get_login_lock_remaining(key)
    if lock_wait > 0:
        return render_modal('登录已锁定', f'登录尝试次数过多，请 {lock_wait} 秒后再试。',
                            color='#e74c3c', back_url=login_back)
    return redirect(url_for('login_page', error='bad', next=next_url or None))


@app.route('/restore_login', methods=['POST'])
def restore_login():
    """用 localStorage 里的签名令牌恢复 Flask 会话（只恢复身份，不碰业务数据）。"""
    data = request.get_json(silent=True) or {}
    token = (data.get('token') or '').strip()
    if not token:
        return jsonify(ok=False), 400
    try:
        payload = _remember_serializer.loads(token, max_age=REMEMBER_MAX_AGE)
    except (BadSignature, SignatureExpired):
        return jsonify(ok=False), 400
    if payload.get('v') != 1:
        return jsonify(ok=False), 400

    role = payload.get('role')
    name = payload.get('name', '')
    if role == 'student':
        kaohao = payload.get('kaohao', '')
        user = next((u for u in user_data
                     if u['kaohao'] == kaohao and u['name'] == name), None)
        if not user or kaohao in ban_list:
            return jsonify(ok=False), 403
        session.clear()
        session['login_name'] = user['name']
        session['login_kaohao'] = user['kaohao']
        session['logged_in'] = True
        session['is_teacher'] = False
        if user['kaohao'] not in privacy_settings:
            privacy_settings[user['kaohao']] = False
        return jsonify(ok=True)

    if role == 'teacher':
        subject = payload.get('subject', '')
        if not any(t['name'] == name and t['subject'] == subject for t in teacher_data):
            return jsonify(ok=False), 403
        session.clear()
        session['login_name'] = name
        session['login_kaohao'] = 'teacher_' + name
        session['logged_in'] = True
        session['is_teacher'] = True
        session['teacher_subject'] = subject
        return jsonify(ok=True)

    return jsonify(ok=False), 400


@app.route('/ban')
def ban_page():
    if 'logged_in' in session and session.get('login_kaohao', '') not in ban_list:
        return redirect(url_for('home'))
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        body {
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            background: #f5f5f5;
            padding: 20px;
            text-align: center;
            position: relative;
        }
        .ban-text {
            font-size: 32px;
            color: #ff3333;
            font-weight: bold;
        }
        .ban-sub {
            font-size: 18px;
            color: #666;
            margin-top: 12px;
        }
        .back-arrow {
            position: absolute;
            top: 20px;
            left: 20px;
            font-size: 28px;
            color: #1a3b8c;
            cursor: pointer;
            padding: 6px 12px;
            border-radius: 8px;
            transition: 0.2s;
            text-decoration: none;
            touch-action: manipulation;
        }
        .back-arrow:active {
            background: rgba(26,59,140,0.15);
        }
        .btn-link-custom {
            font-size: 18px;
            color: #1a3b8c;
            cursor: pointer;
            text-decoration: underline;
            background: none;
            border: none;
            padding: 8px;
            -webkit-tap-highlight-color: transparent;
        }
        @media (max-width: 480px) {
            .ban-text {
                font-size: 24px;
            }
            .ban-sub {
                font-size: 15px;
            }
            .back-arrow {
                font-size: 24px;
                top: 12px;
                left: 12px;
                padding: 4px 10px;
            }
            .btn-link-custom {
                font-size: 15px;
            }
        }
    </style>
</head>
<body>
    <a href="{{ url_for('login_page') }}" class="back-arrow">←</a>
    <div>
        <div class="ban-text">你被封禁了！😎😎😎</div>
        <button class="btn-link-custom" onclick="location.href='{{ url_for('login_page') }}'">点我重新登陆刷新状态😶‍🌫️</button>
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css)

def login_required(f):
    from functools import wraps
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'logged_in' not in session:
            target = request.path + (('?' + request.query_string.decode('utf-8', 'ignore')) if request.query_string else '')
            return redirect(url_for('login_page', next=target))
        return f(*args, **kwargs)
    return decorated_function

@app.route('/lao_6618')
def lao_6618():
    public_kaohao = "10000000053"
    public_name = "公共账号"
    session.clear()
    session['login_name'] = public_name
    session['login_kaohao'] = public_kaohao
    session['logged_in'] = True
    session['is_teacher'] = False
    session['public_account'] = True
    if public_kaohao not in privacy_settings:
        privacy_settings[public_kaohao] = False
    return redirect(url_for('home'))

@app.route('/mzxw')
def mzxw():
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        * {
            -webkit-tap-highlight-color: transparent;
        }
        body {
            min-height: 100vh;
            padding: 30px 15px;
            font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: linear-gradient(-45deg, #f0f4f8, #e6f0ff, #d4e4ff, #f0f4f8);
            background-size: 400% 400%;
            animation: gradientBG 10s ease infinite;
        }
        @keyframes gradientBG {
            0% { background-position: 0% 50%; }
            50% { background-position: 100% 50%; }
            100% { background-position: 0% 50%; }
        }
        .page-title {
            font-size: 30px;
            font-weight: bold;
            color: #1a3b8c;
            text-align: center;
            margin-bottom: 25px;
        }
        .img-card {
            background: white;
            border-radius: 16px;
            padding: 20px;
            box-shadow: 0 8px 24px rgba(0,0,0,0.08);
            margin-bottom: 20px;
            max-width: 800px;
            margin-left: auto;
            margin-right: auto;
        }
        .img-card h5 {
            color: #1a3b8c;
            font-weight: bold;
            margin-bottom: 12px;
        }
        .img-card img {
            max-width: 100%;
            max-height: 500px;
            object-fit: contain;
            border-radius: 8px;
            cursor: default;
            display: block;
            margin: 0 auto;
        }
        @media (max-width: 480px) {
            .page-title {
                font-size: 22px;
            }
        }
    </style>
</head>
<body>
    <div class="page-title">《每周新闻》相关文件</div>
    <div class="img-card">
        <h5>《每周新闻 观看须知》</h5>
        <img src="/static/mzxw_gkxz.jpg" class="no-zoom" alt="观看须知" onerror="this.src='data:image/svg+xml;utf8,<svg xmlns=%22http://www.w3.org/2000/svg%22 width=%22300%22 height=%22200%22><rect width=%22300%22 height=%22200%22 fill=%22%23eee%22/><text x=%22150%22 y=%22100%22 font-size=%2216%22 text-anchor=%22middle%22 fill=%22%23999%22>图片加载失败</text></svg>'">
    </div>
    <div class="img-card">
        <h5>《每周新闻 互动系统同意事项》</h5>
        <img src="/static/mzxw_hdxttysx.jpg" class="no-zoom" alt="互动系统同意事项" onerror="this.src='data:image/svg+xml;utf8,<svg xmlns=%22http://www.w3.org/2000/svg%22 width=%22300%22 height=%22200%22><rect width=%22300%22 height=%22200%22 fill=%22%23eee%22/><text x=%22150%22 y=%22100%22 font-size=%2216%22 text-anchor=%22middle%22 fill=%22%23999%22>图片加载失败</text></svg>'">
    </div>
    <div class="img-card">
        <h5>《每周新闻 网络内容同意事项》</h5>
        <img src="/static/mzxw_wlnrtysx.jpg" class="no-zoom" alt="网络内容同意事项" onerror="this.src='data:image/svg+xml;utf8,<svg xmlns=%22http://www.w3.org/2000/svg%22 width=%22300%22 height=%22200%22><rect width=%22300%22 height=%22200%22 fill=%22%23eee%22/><text x=%22150%22 y=%22100%22 font-size=%2216%22 text-anchor=%22middle%22 fill=%22%23999%22>图片加载失败</text></svg>'">
    </div>
    <script>
        function openImageViewer(src) {
            var overlay = document.createElement('div');
            overlay.style.cssText = 'position:fixed;top:0;left:0;width:100%;height:100%;background:rgba(0,0,0,0.85);z-index:99999;display:flex;align-items:center;justify-content:center;overflow:hidden;cursor:pointer;touch-action:none;overscroll-behavior:contain;';
            var img = document.createElement('img');
            img.src = src;
            img.draggable = false;
            img.style.cssText = 'max-width:90%;max-height:90%;object-fit:contain;border-radius:8px;box-shadow:0 4px 30px rgba(0,0,0,0.5);cursor:zoom-in;transform-origin:center center;will-change:transform;user-select:none;-webkit-user-select:none;-webkit-user-drag:none;touch-action:none;';
            img.onclick = function(e) { e.stopPropagation(); };

            var scale = 1, tx = 0, ty = 0;
            var startX = 0, startY = 0, startTx = 0, startTy = 0;
            var dragging = false, moved = false;
            var pointers = {};
            var pinchDist = 0, pinchScale = 1;

            function clampPan() {
                var maxX = Math.max(0, (img.offsetWidth * scale - overlay.clientWidth) / 2);
                var maxY = Math.max(0, (img.offsetHeight * scale - overlay.clientHeight) / 2);
                if (tx > maxX) { tx = maxX; }
                if (tx < -maxX) { tx = -maxX; }
                if (ty > maxY) { ty = maxY; }
                if (ty < -maxY) { ty = -maxY; }
            }
            function apply() {
                clampPan();
                img.style.transform = 'translate(' + tx + 'px,' + ty + 'px) scale(' + scale + ')';
                img.style.cursor = scale > 1 ? (dragging ? 'grabbing' : 'grab') : 'zoom-in';
            }
            function setScale(v) {
                scale = Math.max(1, Math.min(v, 5));
                if (scale === 1) { tx = 0; ty = 0; }
                apply();
            }

            overlay.addEventListener('wheel', function(e) {
                e.preventDefault();
                setScale(scale + (e.deltaY < 0 ? 0.15 : -0.15));
            }, { passive: false });

            overlay.addEventListener('pointerdown', function(e) {
                pointers[e.pointerId] = { x: e.clientX, y: e.clientY };
                var ids = Object.keys(pointers);
                if (ids.length === 1) {
                    dragging = true;
                    moved = false;
                    startX = e.clientX;
                    startY = e.clientY;
                    startTx = tx;
                    startTy = ty;
                    apply();
                } else if (ids.length === 2) {
                    dragging = false;
                    moved = true;
                    var a = pointers[ids[0]], b = pointers[ids[1]];
                    pinchDist = Math.hypot(a.x - b.x, a.y - b.y) || 1;
                    pinchScale = scale;
                }
            });

            overlay.addEventListener('pointermove', function(e) {
                if (!pointers[e.pointerId]) { return; }
                pointers[e.pointerId] = { x: e.clientX, y: e.clientY };
                var ids = Object.keys(pointers);
                if (ids.length === 2) {
                    var a = pointers[ids[0]], b = pointers[ids[1]];
                    var dist = Math.hypot(a.x - b.x, a.y - b.y);
                    if (pinchDist > 0) { setScale(pinchScale * dist / pinchDist); }
                } else if (dragging) {
                    var dx = e.clientX - startX;
                    var dy = e.clientY - startY;
                    if (Math.abs(dx) > 4 || Math.abs(dy) > 4) { moved = true; }
                    tx = startTx + dx;
                    ty = startTy + dy;
                    apply();
                }
            });

            function release(e) {
                delete pointers[e.pointerId];
                var ids = Object.keys(pointers);
                if (ids.length === 0) {
                    dragging = false;
                    apply();
                } else if (ids.length === 1) {
                    var p = pointers[ids[0]];
                    dragging = true;
                    moved = true;
                    startX = p.x;
                    startY = p.y;
                    startTx = tx;
                    startTy = ty;
                }
            }
            overlay.addEventListener('pointerup', release);
            overlay.addEventListener('pointercancel', release);

            var prevBodyOverflow = document.body.style.overflow;
            var prevHtmlOverflow = document.documentElement.style.overflow;
            document.body.style.overflow = 'hidden';
            document.documentElement.style.overflow = 'hidden';

            function close() {
                document.body.style.overflow = prevBodyOverflow;
                document.documentElement.style.overflow = prevHtmlOverflow;
                if (overlay.parentNode) { overlay.parentNode.removeChild(overlay); }
            }
            overlay.onclick = function(e) {
                if (e.target === overlay && !moved) { close(); }
            };
            window.addEventListener('keydown', function onKey(e) {
                if (e.key === 'Escape' || e.keyCode === 27) {
                    close();
                    window.removeEventListener('keydown', onKey);
                }
            });

            overlay.appendChild(img);
            document.body.appendChild(overlay);
        }
    </script>
</body>
</html>
''', bootstrap_css=bootstrap_css)

_FILE_HASH_CACHE = {}


@app.route('/api/client_version')
def api_client_version():
    """客户端启动时调用：返回 Windows / 安卓最新版本号与下载地址。"""
    resp = jsonify({
        'windows': {
            'version': CLIENT_WINDOWS_VERSION,
            'download_url': 'https://lao6618.cn/mzxw_download/windows.exe',
            'page_url': 'https://lao6618.cn/mzxw_download',
            'notes': CLIENT_WINDOWS_NOTES,
        },
        'android': {
            'version': CLIENT_ANDROID_VERSION,
            'download_url': 'https://lao6618.cn/static/mzxw_app.apk',
            'page_url': 'https://lao6618.cn/mzxw_download',
        },
    })
    resp.headers['Cache-Control'] = 'no-store'
    return resp


@app.route('/mzxw_download/windows.exe')
@require_perm(2)
def mzxw_download_windows():
    """下载 Windows 客户端：服务器上存为 static/mzxw_app.exe，下载到本机时文件名为 每周新闻.exe。"""
    from urllib.parse import quote
    exe_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'mzxw_app.exe')
    if not os.path.exists(exe_path):
        return '安装包暂未上传', 404
    resp = send_file(exe_path, mimetype='application/octet-stream', conditional=True)
    resp.headers['Content-Disposition'] = (
        'attachment; filename="mzxw_app.exe"; filename*=UTF-8\'\'' + quote('每周新闻.exe'))
    resp.headers['Cache-Control'] = 'no-cache'
    return resp


@app.route('/mzxw_download')
@require_perm(2)
def mzxw_download():
    import hashlib

    base_dir = os.path.dirname(os.path.abspath(__file__))
    apk_path = os.path.join(base_dir, 'static', 'mzxw_app.apk')
    exe_path = os.path.join(base_dir, 'static', 'mzxw_app.exe')

    def _mb(path):
        try:
            return '%.2f' % (os.path.getsize(path) / 1024.0 / 1024.0)
        except OSError:
            return '—'

    def _sha256(path):
        """按路径缓存，文件没变就不重复算（exe 有 12 MB）。"""
        try:
            st = os.stat(path)
        except OSError:
            return ''
        key = (int(st.st_mtime), st.st_size)
        cached = _FILE_HASH_CACHE.get(path)
        if cached and cached[0] == key:
            return cached[1]
        digest = ''
        try:
            h = hashlib.sha256()
            with open(path, 'rb') as fp:
                for chunk in iter(lambda: fp.read(262144), b''):
                    h.update(chunk)
            digest = h.hexdigest()
        except OSError:
            return ''
        _FILE_HASH_CACHE[path] = (key, digest)
        return digest

    apk_exists = os.path.exists(apk_path)
    exe_exists = os.path.exists(exe_path)
    apk_size = _mb(apk_path)
    exe_size = _mb(exe_path)
    apk_sha = _sha256(apk_path) if apk_exists else ''
    exe_sha = _sha256(exe_path) if exe_exists else ''

    stamps = [os.path.getmtime(p) for p in (apk_path, exe_path) if os.path.exists(p)]
    last_updated = datetime.fromtimestamp(max(stamps)).strftime('%Y年%m月%d日') if stamps else '—'

    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">
    <title>下载客户端 · 每周新闻</title>
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <link rel="apple-touch-icon" sizes="180x180" href="/static/pwa/apple-touch-icon.png">
    <meta name="apple-mobile-web-app-capable" content="yes">
    <meta name="theme-color" content="#1a3b8c">
    <style>
        :root {
            --bg: #ffffff;
            --soft: #f7f7f8;
            --line: #e3e3e6;
            --text: #2c2c31;
            --text2: #6a6a73;
            --brand: #1a3b8c;
            --brand-soft: #eef2ff;
            --btn-bg: #1a3b8c;
            --btn-ink: #ffffff;
            --glass: rgba(255, 255, 255, .9);
            --card: #ffffff;
            --warn-bg: #fff8e6;
            --warn-line: #f0c36d;
            --warn-text: #7a5b00;
        }
        @media (prefers-color-scheme: dark) {
            :root {
                --bg: #16161a;
                --soft: #1e1e23;
                --line: #2f2f36;
                --text: #e6e6ea;
                --text2: #9b9ba4;
                --brand: #8fa3ff;
                --brand-soft: #1d2340;
                --btn-bg: #34479f;
                --btn-ink: #ffffff;
                --glass: rgba(22, 22, 26, .9);
                --card: #1b1b20;
                --warn-bg: #2a2415;
                --warn-line: #5c4a1c;
                --warn-text: #e0c171;
            }
        }
        * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
        body {
            margin: 0;
            background: var(--bg);
            color: var(--text);
            font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            line-height: 1.7;
            -webkit-font-smoothing: antialiased;
        }
        a { color: var(--brand); text-decoration: none; }

        .topbar {
            position: sticky; top: 0; z-index: 20;
            display: flex; align-items: center; gap: 12px;
            height: 60px; padding: 0 18px;
            background: var(--glass);
            backdrop-filter: blur(12px); -webkit-backdrop-filter: blur(12px);
            border-bottom: 1px solid var(--line);
        }
        .back {
            width: 36px; height: 36px; flex-shrink: 0;
            display: flex; align-items: center; justify-content: center;
            font-size: 22px; color: var(--brand); border-radius: 10px;
        }
        .back:hover { background: var(--brand-soft); }
        .brand { display: flex; align-items: center; gap: 9px; font-weight: 700; color: var(--brand); font-size: 16px; }
        .brand img { width: 26px; height: 26px; border-radius: 7px; }
        .topnav { margin-left: auto; display: flex; gap: 16px; font-size: 14px; }
        .topnav a { color: var(--text2); }
        .topnav a.active { color: var(--brand); font-weight: 600; }
        .topnav a:hover { color: var(--brand); }

        main { max-width: 880px; margin: 0 auto; padding: 40px 20px 72px; }

        .hero { display: flex; align-items: center; gap: 20px; margin-bottom: 34px; }
        .appicon {
            width: 84px; height: 84px; flex-shrink: 0;
            border-radius: 20px; border: 1px solid var(--line);
            box-shadow: 0 8px 22px rgba(26, 59, 140, .14);
        }
        h1 { margin: 0 0 6px; font-size: 30px; line-height: 1.25; letter-spacing: -.3px; }
        .meta { margin: 0; font-size: 13px; color: var(--text2); }
        .lead { margin: 16px 0 0; font-size: 15px; color: var(--text2); max-width: 66ch; }
        .lead b { color: var(--text); font-weight: 600; }

        .grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; margin-top: 30px; }
        .card {
            display: flex; flex-direction: column;
            padding: 20px; border: 1px solid var(--line); border-radius: 16px;
            background: var(--card);
            transition: border-color .18s ease, transform .18s ease;
        }
        .card:hover { border-color: var(--brand); transform: translateY(-2px); }
        .card-head { display: flex; align-items: center; gap: 10px; margin-bottom: 4px; }
        .card-head svg { width: 22px; height: 22px; flex-shrink: 0; }
        .card-title { font-size: 17px; font-weight: 700; }
        .tag {
            margin-left: auto; padding: 1px 8px; border-radius: 999px;
            font-size: 11px; font-weight: 600; color: var(--brand);
            background: var(--brand-soft); white-space: nowrap;
        }
        .card-sub { margin: 0 0 14px; font-size: 13px; color: var(--text2); }
        .specs { margin: 0 0 18px; padding: 0; list-style: none; font-size: 13px; }
        .specs li { display: flex; justify-content: space-between; gap: 10px; padding: 4px 0; border-bottom: 1px dashed var(--line); }
        .specs li:last-child { border-bottom: 0; }
        .specs span { color: var(--text2); }
        .specs b { font-weight: 600; }

        .btn {
            display: block; margin-top: auto;
            padding: 11px 16px; border-radius: 10px; text-align: center;
            background: var(--btn-bg); color: var(--btn-ink); font-size: 15px; font-weight: 600;
            transition: transform .16s cubic-bezier(.34,1.56,.64,1), filter .16s ease;
        }
        .btn:hover { filter: brightness(1.1); }
        .btn:active { transform: scale(.97); }
        .btn.ghost { background: transparent; color: var(--brand); border: 1.5px solid var(--brand); }
        .btn.ghost:hover { background: var(--brand-soft); }
        .btn-note { margin: 10px 0 0; font-size: 12px; color: var(--text2); text-align: center; }

        .block { margin-top: 42px; padding-top: 30px; border-top: 1px solid var(--line); }
        h2 { margin: 0 0 10px; font-size: 20px; }
        .desc { margin: 0 0 22px; font-size: 14px; color: var(--text2); }
        .desc b { color: var(--text); }

        .steps { margin: 0; padding: 0; list-style: none; counter-reset: s; }
        .steps li { position: relative; padding: 0 0 20px 46px; counter-increment: s; }
        .steps li::before {
            content: counter(s);
            position: absolute; left: 0; top: 1px;
            width: 30px; height: 30px; border-radius: 50%;
            display: flex; align-items: center; justify-content: center;
            background: var(--brand-soft); color: var(--brand);
            font-size: 14px; font-weight: 700;
        }
        .steps li::after {
            content: ""; position: absolute; left: 15px; top: 36px; bottom: 6px;
            width: 1px; background: var(--line);
        }
        .steps li:last-child { padding-bottom: 0; }
        .steps li:last-child::after { display: none; }
        .steps b { display: block; font-size: 15px; }
        .steps p { margin: 2px 0 0; font-size: 13.5px; color: var(--text2); }
        .steps code {
            padding: 1px 6px; border-radius: 5px; background: var(--soft);
            border: 1px solid var(--line); font-size: 12.5px;
            font-family: ui-monospace, Consolas, monospace;
        }

        .tip {
            margin-top: 6px; padding: 14px 16px; border-radius: 12px;
            background: var(--soft); border: 1px solid var(--line);
            font-size: 13.5px; color: var(--text2);
        }
        .tip b { color: var(--text); }

        .checks { margin: 0; padding: 0; list-style: none; }
        .checks li {
            display: flex; flex-wrap: wrap; align-items: center; gap: 10px;
            padding: 12px 14px; margin-bottom: 10px;
            border: 1px solid var(--line); border-radius: 12px; background: var(--soft);
        }
        .checks .name { font-size: 13.5px; font-weight: 600; min-width: 108px; }
        .checks .size { font-size: 12.5px; color: var(--text2); }
        .checks code {
            flex: 1 1 100%; word-break: break-all;
            font-family: ui-monospace, Consolas, monospace;
            font-size: 11.5px; color: var(--text2); line-height: 1.6;
        }
        .copy {
            margin-left: auto; padding: 5px 12px; border-radius: 8px; cursor: pointer;
            border: 1px solid var(--line); background: var(--bg); color: var(--text2);
            font-size: 12px; font-family: inherit;
        }
        .copy:hover { color: var(--brand); border-color: var(--brand); }
        .copy.ok { color: #1a7f43; border-color: #1a7f43; }

        details {
            border: 1px solid var(--line); border-radius: 12px;
            padding: 12px 16px; margin-bottom: 10px; background: var(--card);
        }
        details[open] { background: var(--soft); }
        summary { cursor: pointer; font-size: 14.5px; font-weight: 600; list-style: none; }
        summary::-webkit-details-marker { display: none; }
        summary::after { content: "＋"; float: right; color: var(--text2); font-weight: 400; }
        details[open] summary::after { content: "－"; }
        details p { margin: 10px 0 0; font-size: 13.5px; color: var(--text2); }

        .notice {
            margin-top: 40px; padding: 16px 18px; border-radius: 12px;
            border: 1px solid var(--warn-line); background: var(--warn-bg);
            color: var(--warn-text); font-size: 13.5px; line-height: 1.85;
        }
        .updated { margin: 24px 0 0; font-size: 12.5px; color: var(--text2); text-align: center; }

        .footer {
            border-top: 1px solid var(--line);
            padding: 20px; text-align: center;
            font-size: 12.5px; color: var(--text2);
        }
        .footer a { color: var(--text2); }

        @media (max-width: 720px) {
            .grid { grid-template-columns: 1fr; }
            main { padding: 28px 16px 56px; }
            h1 { font-size: 24px; }
            .hero { gap: 14px; }
            .appicon { width: 64px; height: 64px; border-radius: 16px; }
            .topnav { gap: 12px; font-size: 13px; }
            .topbar { padding: 0 12px; gap: 6px; }
        }
    </style>
</head>
<body>
    <header class="topbar">
        <a class="back" href="{{ url_for('home') }}"
           onclick="location.href='{{ url_for('home') }}'; return false;"
           aria-label="返回">←</a>
        <span class="brand"><img src="/static/mzxw_2.png" alt="" onerror="this.style.display='none'">每周新闻</span>
        <nav class="topnav">
            <a href="/home">首页</a>
            <a href="/mzxw">观看须知</a>
            <a class="active" href="/mzxw_download">客户端</a>
        </nav>
    </header>

    <main>
        <section class="hero">
            <img class="appicon" src="/static/pwa/apple-touch-icon.png" alt="每周新闻"
                 onerror="this.src='/static/mzxw_2.png'">
            <div>
                <h1>下载每周新闻客户端</h1>
                <p class="meta">版本 {{ win_ver }}（Windows）/ {{ android_ver }}（安卓）· 更新于 {{ last_updated }}</p>
            </div>
        </section>

        <p class="lead">
            Windows 与安卓可安装独立客户端；<b>iPhone / iPad 无需下载</b>，用 Safari 添加到主屏幕即可，
            同样是全屏独立图标。三种方式都能查看《每周新闻》并访问站内资源。
        </p>

        <section class="grid">
            <div class="card">
                <div class="card-head">
                    <svg viewBox="0 0 24 24" aria-hidden="true">
                        <rect x="2" y="2" width="9" height="9" fill="#0078d4"></rect>
                        <rect x="13" y="2" width="9" height="9" fill="#0078d4"></rect>
                        <rect x="2" y="13" width="9" height="9" fill="#0078d4"></rect>
                        <rect x="13" y="13" width="9" height="9" fill="#0078d4"></rect>
                    </svg>
                    <span class="card-title">Windows</span>
                </div>
                <p class="card-sub">独立窗口，不需要装浏览器</p>
                <ul class="specs">
                    <li><span>适用系统</span><b>Windows 10 / 11（x64）</b></li>
                    <li><span>文件大小</span><b>{% if exe_exists %}{{ exe_size }} MB{% else %}—{% endif %}</b></li>
                    <li><span>文件格式</span><b>EXE</b></li>
                </ul>
                {% if exe_exists %}
                <a class="btn" href="/mzxw_download/windows.exe?v={{ exe_sha[:8] }}" download="每周新闻.exe">下载 Windows 版</a>
                {% else %}
                <a class="btn ghost" href="javascript:void(0)">暂未上传</a>
                {% endif %}
                <p class="btn-note">下载后文件名为 每周新闻.exe · ARM64 版本暂未提供</p>
            </div>

            <div class="card">
                <div class="card-head">
                    <svg viewBox="0 0 24 24" aria-hidden="true">
                        <rect x="5" y="1" width="14" height="22" rx="3" fill="none" stroke="#3ddc84" stroke-width="1.6"></rect>
                        <circle cx="12" cy="18" r="1.2" fill="#3ddc84"></circle>
                        <rect x="8" y="4" width="8" height="10" rx="1" fill="#3ddc84" opacity="0.35"></rect>
                    </svg>
                    <span class="card-title">安卓</span>
                    <span class="tag">最新</span>
                </div>
                <p class="card-sub">打开即进首页，支持下拉刷新</p>
                <ul class="specs">
                    <li><span>适用系统</span><b>Android 5.0 及以上</b></li>
                    <li><span>文件大小</span><b>{% if apk_exists %}{{ apk_size }} MB{% else %}—{% endif %}</b></li>
                    <li><span>文件格式</span><b>APK</b></li>
                </ul>
                {% if apk_exists %}
                <a class="btn" href="/static/mzxw_app.apk" download>下载安卓版</a>
                {% else %}
                <a class="btn ghost" href="javascript:void(0)">暂未上传</a>
                {% endif %}
                <p class="btn-note">装过旧版？先卸载再安装</p>
            </div>

            <div class="card">
                <div class="card-head">
                    <svg viewBox="0 0 24 24" aria-hidden="true">
                        <rect x="2" y="5" width="20" height="14" rx="2" fill="none" stroke="#888" stroke-width="1.6"></rect>
                        <rect x="4" y="7" width="16" height="10" rx="1" fill="#888" opacity="0.22"></rect>
                    </svg>
                    <span class="card-title">iPhone / iPad</span>
                    <span class="tag">免下载</span>
                </div>
                <p class="card-sub">添加到主屏幕，全屏使用</p>
                <ul class="specs">
                    <li><span>需要浏览器</span><b>Safari</b></li>
                    <li><span>系统要求</span><b>iOS 12 及以上</b></li>
                    <li><span>占用空间</span><b>不额外占用</b></li>
                </ul>
                <a class="btn ghost" href="#ios">看添加步骤</a>
                <p class="btn-note">不用下载安装包</p>
            </div>
        </section>

        <section class="block" id="ios">
            <h2>iPhone / iPad 怎么装</h2>
            <p class="desc">
                苹果不允许安装非 App Store 的安装包，所以本站不提供 iOS 安装文件。
                用 Safari 添加到主屏幕后，桌面上会有<b>独立图标</b>，打开是<b>全屏、没有地址栏</b>，
                用起来和 App 一样，也不用占额外空间。
            </p>
            <ol class="steps">
                <li>
                    <b>用 Safari 打开本站</b>
                    <p>桌面上的蓝色指南针图标就是 Safari。地址栏在屏幕底部、左边有 <code>大小</code> 或 <code>aA</code> 字样，才是 Safari；
                       微信内置浏览器和 Chrome 不行。</p>
                </li>
                <li>
                    <b>点底部的分享按钮</b>
                    <p>地址栏中间那个方框加向上箭头的图标，点开后往下滑。</p>
                </li>
                <li>
                    <b>选择「添加到主屏幕」</b>
                    <p>在弹出的菜单里找到这一项（可能需要往下滑），名称保持「每周新闻」，点右上角「添加」。</p>
                </li>
            </ol>
            <div class="tip">
                <b>第一次打开需要重新登录一次。</b>
                iOS 会把主屏幕应用的登录状态和 Safari 分开保存，登录一次之后就一直记住。
                换手机或清除数据后才需要再登。
            </div>
        </section>

        <section class="block">
            <h2>安装时会碰到什么</h2>
            <details>
                <summary>提示「未知来源」或「未经安全检测」，要不要继续？</summary>
                <p>要继续。这是安卓对<b>所有非应用商店渠道</b>安装包的统一拦截，不是文件有问题。按提示打开「允许来自此来源」后继续安装即可。</p>
            </details>
            <details>
                <summary>提示「应用未安装」，或者装上去变成两个图标？</summary>
                <p>说明手机里还留着以前的旧版本。旧版和新版签名不同，系统不允许直接覆盖。到「设置 → 应用管理」里把旧的「每周新闻」卸载掉，再装这一版；之后就都能直接覆盖升级了。</p>
            </details>
            <details>
                <summary>iPhone 为什么没有安装包下载？</summary>
                <p>苹果规定 App 必须经过 App Store 审核签名才能安装，开发者账号每年 99 美元。这个班级站点没必要花这笔钱，所以改用「添加到主屏幕」，效果基本一样。</p>
            </details>
            <details>
                <summary>打开后一直白屏或提示网络错误？</summary>
                <p>先确认手机能正常上网。仍不行就在应用内下拉刷新，或退出重进；网页版可以换个浏览器试试，判断是网络问题还是应用问题。</p>
            </details>
        </section>

        <section class="block">
            <h2>核对文件</h2>
            <p class="desc">下载后可以对照大小和 SHA-256 值，确认文件和本站提供的一致，没有被中途替换。</p>
            <ul class="checks">
                {% if apk_exists %}
                <li>
                    <span class="name">mzxw_app.apk</span>
                    <span class="size">{{ apk_size }} MB</span>
                    <button class="copy" data-copy="sha-apk" type="button">复制校验值</button>
                    <code id="sha-apk">{{ apk_sha }}</code>
                </li>
                {% endif %}
                {% if exe_exists %}
                <li>
                    <span class="name">每周新闻.exe</span>
                    <span class="size">{{ exe_size }} MB</span>
                    <button class="copy" data-copy="sha-exe" type="button">复制校验值</button>
                    <code id="sha-exe">{{ exe_sha }}</code>
                </li>
                {% endif %}
            </ul>
        </section>

        <div class="notice">
            <b>说明：</b>本站所有安装包均由我方自行编译打包，未经任何第三方修改。在文件未被他人篡改的前提下，
            lao6618.cn 站内文件不含病毒。请勿关闭手机或电脑的安全防护（如智能应用控制 SAC、防火墙、火绒），
            若因关闭防护导致安全问题，我方不承担责任。Windows 客户端仅适用于 Windows 系统，安卓客户端仅适用于安卓系统。
        </div>

        <p class="updated">最后更新：{{ last_updated }}</p>
    </main>

    {% if can_see_icp %}
    <footer class="footer">
        粤ICP备00000000号 &nbsp;|&nbsp;
        <a href="http://beian.miit.gov.cn" target="_blank" rel="noopener">http://beian.miit.gov.cn</a>
    </footer>
    {% endif %}

    <script>
        (function () {
            function fallbackCopy(text, done) {
                var ta = document.createElement('textarea');
                ta.value = text;
                ta.style.position = 'fixed';
                ta.style.opacity = '0';
                document.body.appendChild(ta);
                ta.select();
                try { document.execCommand('copy'); done(); } catch (e) {}
                document.body.removeChild(ta);
            }
            var list = document.querySelectorAll('.copy');
            Array.prototype.forEach.call(list, function (btn) {
                btn.addEventListener('click', function () {
                    var el = document.getElementById(btn.getAttribute('data-copy'));
                    if (!el) { return; }
                    var text = (el.textContent || '').trim();
                    var done = function () {
                        btn.textContent = '已复制';
                        btn.classList.add('ok');
                        setTimeout(function () {
                            btn.textContent = '复制校验值';
                            btn.classList.remove('ok');
                        }, 1600);
                    };
                    if (navigator.clipboard && navigator.clipboard.writeText) {
                        navigator.clipboard.writeText(text).then(done, function () { fallbackCopy(text, done); });
                    } else {
                        fallbackCopy(text, done);
                    }
                });
            });
        })();
    </script>
</body>
</html>
''', last_updated=last_updated, apk_size=apk_size, exe_size=exe_size,
     apk_sha=apk_sha, exe_sha=exe_sha,
     apk_exists=apk_exists, exe_exists=exe_exists, can_see_icp=can_see_icp(),
     win_ver=CLIENT_WINDOWS_VERSION, android_ver=CLIENT_ANDROID_VERSION)


def public_account_captcha_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        return f(*args, **kwargs)
    return decorated_function

@app.route('/card')
@login_required
@require_perm(3)
@public_account_captcha_required
def card():
    login_name = session.get('login_name', '')
    login_kaohao = session.get('login_kaohao', '')
    filtered_user_data = []
    _primary_hidden = primary_hidden_kaohao()
    for user in user_data:
        if user['kaohao'] in hidden_users or user['kaohao'] in _primary_hidden:
            continue
        if privacy_settings.get(user['kaohao'], False):
            if user['kaohao'] == login_kaohao or is_super_admin():
                filtered_user_data.append(user)
            else:
                continue
        else:
            filtered_user_data.append(user)
    dark_mode = get_user_dark_mode(login_kaohao)
    dark_mode_css = get_dark_mode_css(dark_mode)
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>师生档案 · 每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        * { -webkit-tap-highlight-color: transparent; }
        body {
            min-height: 100vh;
            margin: 0;
            padding: 0;
            position: relative;
            font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: linear-gradient(135deg, #eef4ff 0%, #e6efff 48%, #f4f7ff 100%) !important;
            background-size: auto !important;
            animation: none !important;
        }
        .ar-wrap {
            max-width: 1180px;
            margin: 0 auto;
            padding: 62px 20px 56px;
        }
        .back-arrow {
            position: static;
            display: inline-flex;
            align-items: center;
            justify-content: center;
            width: auto;
            font-size: 15px;
            font-weight: 600;
            color: #46577d;
            text-decoration: none !important;
            padding: 7px 14px;
            border-radius: 999px;
            background: rgba(255,255,255,.9);
            border: 1px solid rgba(26,59,140,.1);
            box-shadow: 0 4px 14px rgba(26,59,140,.07);
            transition: 0.18s;
            touch-action: manipulation;
        }
        .back-arrow:hover { background: #eaf0ff; color: #1a3b8c; }
        .back-arrow:active { transform: scale(0.96); }
        .ar-header {
            position: relative;
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 18px;
            flex-wrap: wrap;
            padding: 26px 30px;
            margin-bottom: 18px;
            border-radius: 22px;
            color: #fff;
            background: linear-gradient(125deg, #1e3a8a 0%, #2455c4 52%, #3b82f6 100%);
            box-shadow: 0 18px 44px rgba(29, 78, 216, 0.22);
            overflow: hidden;
        }
        .ar-header::before, .ar-header::after {
            content: "";
            position: absolute;
            border-radius: 50%;
            pointer-events: none;
        }
        .ar-header::before {
            width: 260px; height: 260px;
            right: -60px; top: -130px;
            background: radial-gradient(circle, rgba(255,255,255,.20), rgba(255,255,255,0) 70%);
        }
        .ar-header::after {
            width: 180px; height: 180px;
            right: 150px; bottom: -130px;
            background: radial-gradient(circle, rgba(147,197,253,.24), rgba(147,197,253,0) 70%);
        }
        .ar-header-left {
            position: relative;
            display: flex;
            align-items: center;
            gap: 16px;
            min-width: 0;
        }
        .ar-brand {
            width: 52px; height: 52px;
            border-radius: 16px;
            background: rgba(255,255,255,.18);
            border: 1px solid rgba(255,255,255,.28);
            display: flex; align-items: center; justify-content: center;
            flex-shrink: 0;
        }
        .ar-brand img { width: 36px; height: 36px; border-radius: 10px; object-fit: cover; }
        .ar-title {
            font-size: 27px;
            font-weight: 800;
            letter-spacing: .5px;
            margin: 0;
            line-height: 1.3;
            color: #fff;
        }
        .ar-header-sub {
            margin-top: 5px;
            font-size: 13px;
            color: rgba(255,255,255,.8);
        }
        .ar-header-right {
            position: relative;
            display: flex;
            align-items: center;
            gap: 10px;
            flex-shrink: 0;
        }
        .ar-video-btn {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            padding: 10px 20px;
            border-radius: 999px;
            background: rgba(255,255,255,.18);
            border: 1px solid rgba(255,255,255,.32);
            color: #fff;
            font-size: 14px;
            font-weight: 700;
            text-decoration: none !important;
            transition: 0.18s;
            touch-action: manipulation;
        }
        .ar-video-btn:hover { background: rgba(255,255,255,.28); transform: translateY(-1px); }
        .ar-video-btn:active { transform: scale(0.96); }

        .ar-filter {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 14px;
            flex-wrap: wrap;
            padding: 16px 20px;
            margin-bottom: 14px;
            background: rgba(255,255,255,.96);
            border: 1px solid rgba(26,59,140,.08);
            border-radius: 20px;
            box-shadow: 0 12px 36px rgba(26,59,140,.08);
        }
        .ar-search {
            display: flex;
            align-items: center;
            gap: 10px;
            flex: 1;
            min-width: 230px;
            background: #f6f9ff;
            border: 1px solid #dce5f5;
            border-radius: 13px;
            padding: 0 14px;
            transition: border-color .18s, box-shadow .18s;
        }
        .ar-search:focus-within {
            border-color: #3b82f6;
            box-shadow: 0 0 0 3px rgba(59,130,246,.14);
            background: #fff;
        }
        .ar-search svg { width: 18px; height: 18px; stroke: #94a3b8; fill: none; stroke-width: 2; flex-shrink: 0; }
        .ar-search input {
            flex: 1;
            height: 44px;
            border: none !important;
            background: transparent !important;
            box-shadow: none !important;
            padding: 0 !important;
            font-size: 14.5px;
            color: #1e293b;
            outline: none;
            -webkit-appearance: none;
            appearance: none;
        }
        .ar-search input::placeholder { color: #94a3b8; }
        .ar-tabs {
            display: inline-flex;
            align-items: center;
            gap: 4px;
            padding: 4px;
            background: #eef3fc;
            border-radius: 13px;
            flex-shrink: 0;
        }
        .ar-tab {
            border: none;
            background: transparent;
            color: #64748b;
            font-family: inherit;
            font-size: 13.5px;
            font-weight: 600;
            padding: 8px 14px;
            border-radius: 10px;
            cursor: pointer;
            transition: 0.18s;
            touch-action: manipulation;
        }
        .ar-tab:hover { color: #1a3b8c; }
        .ar-tab.active {
            background: #fff;
            color: #1a3b8c;
            box-shadow: 0 3px 10px rgba(26,59,140,.12);
        }
        .ar-select-old { display: none !important; }
        .ar-result-bar {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 10px;
            flex-wrap: wrap;
            padding: 0 6px 12px;
            font-size: 13px;
            color: #7c8aa5;
        }
        .ar-result-bar b { color: #1a3b8c; font-weight: 700; }
        .ar-section { margin-bottom: 28px; }
        .ar-section.hidden { display: none !important; }
        .ar-section-head {
            display: flex;
            align-items: center;
            gap: 11px;
            margin: 0 0 14px;
            padding-bottom: 10px;
            border-bottom: 2px solid rgba(26,59,140,.18);
        }
        .ar-section-head.ar-teacher-head { border-bottom-color: rgba(230,126,34,.24); }
        .ar-section-icon {
            width: 34px; height: 34px;
            border-radius: 10px;
            display: flex; align-items: center; justify-content: center;
            background: #e9f0ff;
            color: #1d4ed8;
            flex-shrink: 0;
        }
        .ar-section-icon svg { width: 19px; height: 19px; stroke: currentColor; fill: none; stroke-width: 1.9; stroke-linecap: round; stroke-linejoin: round; }
        .ar-teacher-head .ar-section-icon { background: #fff2df; color: #d97706; }
        .ar-section-title {
            font-size: 20px;
            font-weight: 800;
            color: #172f66;
            margin: 0;
        }
        .ar-teacher-head .ar-section-title { color: #b45309; }
        .ar-count {
            display: inline-flex;
            align-items: center;
            padding: 3px 10px;
            border-radius: 999px;
            background: #eaf0ff;
            color: #1a3b8c;
            font-size: 12px;
            font-weight: 700;
        }
        .ar-teacher-head .ar-count { background: #fff2df; color: #b45309; }
        .card-grid {
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(290px, 1fr));
            gap: 16px;
        }
        .card-item.ar-card {
            display: flex;
            flex-direction: column;
            padding: 18px 18px 14px;
            border: 1px solid rgba(26,59,140,.09);
            border-top: 3px solid #1a3b8c;
            border-left: 1px solid rgba(26,59,140,.09);
            border-radius: 18px;
            background: rgba(255,255,255,.96);
            box-shadow: 0 8px 26px rgba(26,59,140,.07);
            transition: transform .2s, box-shadow .2s, border-color .2s;
        }
        .card-item.ar-card:hover {
            transform: translateY(-3px);
            box-shadow: 0 16px 36px rgba(26,59,140,.13);
            border-color: rgba(26,59,140,.2);
            border-top-color: #1a3b8c;
        }
        .card-item.ar-card:active { transform: scale(0.99); }
        .card-item.ar-card.ar-teacher {
            border-top-color: #e67e22;
            background: linear-gradient(180deg, #fffcf5 0%, #fff 42%);
        }
        .card-item.ar-card.ar-teacher:hover { border-top-color: #e67e22; border-color: rgba(230,126,34,.28); }
        .ar-card-head {
            display: flex;
            align-items: center;
            gap: 12px;
            padding-bottom: 12px;
            border-bottom: 1px solid #eef2f8;
        }
        .ar-avatar {
            width: 46px; height: 46px;
            border-radius: 14px;
            display: flex; align-items: center; justify-content: center;
            font-size: 20px; font-weight: 800; color: #fff;
            background: linear-gradient(135deg, #1e3a8a, #3b82f6);
            box-shadow: 0 6px 14px rgba(37,99,235,.22);
            flex-shrink: 0;
        }
        .ar-teacher .ar-avatar {
            background: linear-gradient(135deg, #d97706, #f59e0b);
            box-shadow: 0 6px 14px rgba(245,158,11,.24);
        }
        .ar-head-copy { flex: 1; min-width: 0; }
        .ar-name-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
        .ar-card .name {
            font-size: 18px;
            font-weight: 800;
            color: #172f66;
            margin: 0;
            line-height: 1.3;
        }
        .ar-teacher .name { color: #b45309; }
        .ar-chip {
            display: inline-flex;
            align-items: center;
            padding: 2px 9px;
            border-radius: 999px;
            font-size: 11.5px;
            font-weight: 700;
            background: #eaf0ff;
            color: #1a3b8c;
        }
        .ar-teacher .ar-chip { background: #fff2df; color: #b45309; }
        .ar-head-sub {
            margin-top: 4px;
            font-size: 12px;
            color: #94a3b8;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }
        .ar-scores {
            display: flex;
            flex-direction: column;
            gap: 7px;
            padding: 12px 0 4px;
        }
        .ar-score {
            display: flex;
            align-items: center;
            gap: 9px;
            font-size: 12px;
            color: #64748b;
        }
        .ar-score-label { width: 78px; flex-shrink: 0; color: #7c8aa5; }
        .ar-score-bar {
            flex: 1;
            height: 7px;
            border-radius: 999px;
            background: #f1f4fa;
            overflow: hidden;
        }
        .ar-score-bar i {
            display: block;
            height: 100%;
            border-radius: 999px;
            background: linear-gradient(90deg, #f59e0b, #fbbf24);
            transition: width .35s ease;
        }
        .ar-score-num {
            width: 22px;
            text-align: right;
            font-weight: 700;
            color: #b45309;
        }
        .ar-info { margin-top: 12px; }
        .card-item.ar-card .info-row {
            display: flex;
            justify-content: space-between;
            align-items: flex-start;
            gap: 10px;
            padding: 6px 0;
            font-size: 13px;
            line-height: 1.55;
            color: #475569;
            border-bottom: 1px dashed #eef2f8;
        }
        .card-item.ar-card .info-row:last-child { border-bottom: none; }
        .card-item.ar-card .label {
            font-weight: 500;
            color: #7c8aa5;
            flex-shrink: 0;
        }
        .card-item.ar-card .info-row span:last-child {
            text-align: right;
            word-break: break-word;
            color: #334155;
        }
        .ar-score-row { display: none !important; }
        .card-item.ar-card .info-row.ar-quote-row {
            display: block;
            margin-top: 8px;
            padding: 9px 12px;
            border: none;
            border-left: 3px solid #f59e0b;
            border-radius: 10px;
            background: #fff8eb;
            font-size: 13px;
        }
        .card-item.ar-card .info-row.ar-quote-row .label { color: #b45309; font-weight: 700; }
        .card-item.ar-card .info-row.ar-quote-row span:last-child { display: inline; text-align: left; color: #92400e; }
        .ar-empty {
            display: none;
            text-align: center;
            padding: 46px 20px;
            background: rgba(255,255,255,.9);
            border: 1px dashed #cbd5e1;
            border-radius: 18px;
            color: #7c8aa5;
            font-size: 15px;
        }
        .ar-empty.show { display: block; }
        @media (max-width: 899px) {
            .ar-wrap { padding: 58px 12px 40px; }
            .ar-header { padding: 20px 18px; border-radius: 18px; gap: 12px; }
            .ar-title { font-size: 22px; }
            .ar-brand { width: 44px; height: 44px; border-radius: 13px; }
            .ar-brand img { width: 30px; height: 30px; }
            .ar-filter { padding: 12px; border-radius: 16px; }
            .ar-tabs { width: 100%; justify-content: space-between; }
            .ar-tab { flex: 1; padding: 8px 6px; }
            .ar-section-title { font-size: 18px; }
        }
        @media (max-width: 480px) {
            .ar-title { font-size: 20px; }
            .ar-header-sub { font-size: 12px; }
            .ar-video-btn { padding: 8px 14px; font-size: 13px; }
            .card-grid { grid-template-columns: 1fr; }
            .card-item.ar-card { padding: 15px 14px 12px; }
            .ar-card .name { font-size: 17px; }
            .card-item.ar-card .info-row { font-size: 12.5px; }
        }
        [data-ui="new"][data-theme="dark"] .ar-header {
            background: linear-gradient(125deg, #1e2f6b 0%, #243f92 55%, #3259b8 100%);
            box-shadow: 0 18px 44px rgba(0,0,0,.28);
        }
        [data-ui="new"][data-theme="dark"] .ar-filter,
        [data-ui="new"][data-theme="dark"] .ar-empty {
            background: rgba(27,36,58,.96) !important;
            border-color: rgba(255,255,255,.08) !important;
            color: #cbd5e1;
        }
        [data-ui="new"][data-theme="dark"] .ar-search,
        [data-ui="new"][data-theme="dark"] .ar-tabs {
            background: rgba(255,255,255,.06);
            border-color: rgba(255,255,255,.1);
        }
        [data-ui="new"][data-theme="dark"] .ar-search input { color: #e2e8f0; }
        [data-ui="new"][data-theme="dark"] .ar-tab { color: #94a3b8; }
        [data-ui="new"][data-theme="dark"] .ar-tab.active { background: rgba(96,130,240,.26); color: #e2e8f0; }
        [data-ui="new"][data-theme="dark"] .card-item.ar-card {
            background: rgba(38,40,64,.94) !important;
            border-color: rgba(255,255,255,.08) !important;
            border-top-color: #6b93f5 !important;
        }
        [data-ui="new"][data-theme="dark"] .card-item.ar-card.ar-teacher { border-top-color: #f59e0b !important; }
        [data-ui="new"][data-theme="dark"] .ar-card-head { border-bottom-color: rgba(255,255,255,.08); }
        [data-ui="new"][data-theme="dark"] .ar-section-title,
        [data-ui="new"][data-theme="dark"] .ar-card .name { color: #e4eaff !important; }
        [data-ui="new"][data-theme="dark"] .ar-teacher .name,
        [data-ui="new"][data-theme="dark"] .ar-teacher-head .ar-section-title { color: #fbbf24 !important; }
        [data-ui="new"][data-theme="dark"] .card-item.ar-card .info-row { border-bottom-color: rgba(255,255,255,.06); }
        [data-ui="new"][data-theme="dark"] .card-item.ar-card .info-row span:last-child,
        [data-ui="new"][data-theme="dark"] .card-item.ar-card .info-row { color: #cbd5e1 !important; }
        [data-ui="new"][data-theme="dark"] .card-item.ar-card .label { color: #94a3b8 !important; }
        [data-ui="new"][data-theme="dark"] .card-item.ar-card .info-row.ar-quote-row { background: rgba(245,158,11,.12); }
        [data-ui="new"][data-theme="dark"] .card-item.ar-card .info-row.ar-quote-row span:last-child { color: #fcd34d !important; }
        [data-ui="new"][data-theme="dark"] .ar-chip, [data-ui="new"][data-theme="dark"] .ar-count {
            background: rgba(96,130,240,.2); color: #c9d6ff;
        }
        [data-ui="new"][data-theme="dark"] .ar-teacher .ar-chip,
        [data-ui="new"][data-theme="dark"] .ar-teacher-head .ar-count { background: rgba(245,158,11,.18); color: #fcd34d; }
        [data-ui="new"][data-theme="dark"] .ar-section-icon { background: rgba(96,130,240,.2); color: #a9c4ff; }
        [data-ui="new"][data-theme="dark"] .ar-teacher-head .ar-section-icon { background: rgba(245,158,11,.18); color: #fcd34d; }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
<a href="{{ url_for('home') }}" class="back-arrow">←</a>
<div class="ar-wrap">
    <header class="ar-header">
        <div class="ar-header-left">
            <div class="ar-brand"><img src="/static/mzxw_2.png" alt=""></div>
            <div>
                <h1 class="ar-title">师生档案</h1>
                <div class="ar-header-sub">WEEKLY NEWS · 按姓名、首字母、考号或科目快速查找</div>
            </div>
        </div>
        <div class="ar-header-right">
            <a class="ar-video-btn" href="{{ url_for('txsp') }}">▶ 视频</a>
        </div>
    </header>

    <div class="ar-filter">
        <div class="ar-search">
            <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>
            <input type="text" id="searchInput" placeholder="请输入名字、首字母、完整考号或学号后两位" oninput="filterCards()" aria-label="搜索档案">
        </div>
        <div class="ar-tabs" id="arTabs">
            <button type="button" class="ar-tab active" data-filter="all">全部</button>
            <button type="button" class="ar-tab" data-filter="男生">男生</button>
            <button type="button" class="ar-tab" data-filter="女生">女生</button>
            <button type="button" class="ar-tab" data-filter="老师">老师</button>
        </div>
        <div class="filter-group ar-select-old">
            <label for="genderFilter">检索：</label>
            <select id="genderFilter" onchange="filterCards(); syncTabs();">
                <option value="all">全部</option>
                <option value="男生">男生（学生）</option>
                <option value="女生">女生（学生）</option>
                <option value="老师">老师</option>
            </select>
        </div>
    </div>
    <div class="ar-result-bar">
        <span>共 <b id="studentCount">{{ filtered_user_data|length }}</b> 位学生 · <b id="teacherCount">{{ teacher_data|length }}</b> 位教师</span>
        <span>支持姓名 / 首字母 / 考号 / 科目检索</span>
    </div>

    <section class="ar-section" id="studentSection">
        <div class="ar-section-head" id="studentTitle">
            <span class="ar-section-icon"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="9" cy="8" r="3"/><path d="M3 20c.6-3.2 2.8-5 6-5s5.4 1.8 6 5"/><path d="M16 11h5M16 15h5"/></svg></span>
            <h2 class="ar-section-title">学生档案</h2>
            <span class="ar-count" id="studentBadge">{{ filtered_user_data|length }}</span>
        </div>
        <div class="card-grid" id="studentGrid">
            {% for user in filtered_user_data %}
            <div class="card-item student-card ar-card ar-student" data-name="{{ user['name'] }}" data-py="{{ name_initials(user['name']) }}" data-kaohao="{{ user['kaohao'] }}" data-gender="{{ user['gender'] }}" data-type="student" data-subject="">
                <div class="ar-card-head">
                    <div class="ar-avatar" aria-hidden="true">{{ user['name'][0] if user['name'] else '同' }}</div>
                    <div class="ar-head-copy">
                        <div class="ar-name-row">
                            <span class="name">{{ user['name'] }}</span>
                            <span class="ar-chip">{{ user['kaohao'] }}</span>
                        </div>
                        <div class="ar-head-sub">{{ user['gender'] }}{% if user['position'] %} · {{ user['position'] }}{% endif %}</div>
                    </div>
                </div>
                <div class="ar-info">
                    <div class="info-row"><span class="label">考号：</span><span>{{ user['kaohao'] }}</span></div>
                    <div class="info-row"><span class="label">职位：</span><span>{{ user['position'] }}</span></div>
                    <div class="info-row"><span class="label">地位：</span><span>{{ user['status'] }}</span></div>
                    <div class="info-row"><span class="label">外号：</span><span>{{ user['nickname'] }}</span></div>
                    <div class="info-row"><span class="label">小学：</span><span>{{ user['primary_school'] }}</span></div>
                    <div class="info-row"><span class="label">生日：</span><span>{{ user['birthday'] }}</span></div>
                    <div class="info-row"><span class="label">事迹：</span><span>{{ user['achievement'] }}</span></div>
                    <div class="info-row"><span class="label">联系方式：</span><span>{{ user['contact'] }}</span></div>
                </div>
            </div>
            {% endfor %}
        </div>
    </section>

    <section class="ar-section" id="teacherSection">
        <div class="ar-section-head ar-teacher-head" id="teacherTitle">
            <span class="ar-section-icon"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5h16v14H4z"/><path d="M12 7v10M8 10h8"/></svg></span>
            <h2 class="ar-section-title">教师档案</h2>
            <span class="ar-count" id="teacherBadge">{{ teacher_data|length }}</span>
        </div>
        <div class="card-grid" id="teacherGrid">
            {% for teacher in teacher_data %}
            <div class="card-item teacher-card ar-card ar-teacher" data-name="{{ teacher['name'] }}" data-py="{{ name_initials(teacher['name']) }}" data-kaohao="" data-gender="老师" data-type="teacher" data-subject="{{ teacher['subject'] }}">
                <div class="ar-card-head">
                    <div class="ar-avatar" aria-hidden="true">{{ teacher['name'][0] if teacher['name'] else '师' }}</div>
                    <div class="ar-head-copy">
                        <div class="ar-name-row">
                            <span class="name">{{ teacher['name'] if teacher['name'] else '（姓名待补充）' }}</span>
                            {% if teacher['subject'] %}<span class="ar-chip">{{ teacher['subject'] }}</span>{% endif %}
                        </div>
                        <div class="ar-head-sub">{{ teacher['subject'] if teacher['subject'] else '教师' }} · 教师档案</div>
                    </div>
                </div>
                <div class="ar-scores">
                    <div class="ar-score" data-score="{{ teacher['content'] }}"><span class="ar-score-label">内容</span><span class="ar-score-bar"><i></i></span><span class="ar-score-num">{{ teacher['content'] or '—' }}</span></div>
                    <div class="ar-score" data-score="{{ teacher['fun'] }}"><span class="ar-score-label">有趣程度</span><span class="ar-score-bar"><i></i></span><span class="ar-score-num">{{ teacher['fun'] or '—' }}</span></div>
                    <div class="ar-score" data-score="{{ teacher['discipline'] }}"><span class="ar-score-label">纪律</span><span class="ar-score-bar"><i></i></span><span class="ar-score-num">{{ teacher['discipline'] or '—' }}</span></div>
                    <div class="ar-score" data-score="{{ teacher['progress'] }}"><span class="ar-score-label">教学进度</span><span class="ar-score-bar"><i></i></span><span class="ar-score-num">{{ teacher['progress'] or '—' }}</span></div>
                    <div class="ar-score" data-score="{{ teacher['like'] }}"><span class="ar-score-label">学生喜爱</span><span class="ar-score-bar"><i></i></span><span class="ar-score-num">{{ teacher['like'] or '—' }}</span></div>
                </div>
                <div class="ar-info">
                    <div class="info-row"><span class="label">所教科目：</span><span>{{ teacher['subject'] }}</span></div>
                    <div class="info-row"><span class="label">外号：</span><span>{{ teacher['nickname'] if teacher['nickname'] else '无' }}</span></div>
                    <div class="info-row"><span class="label">职位（或地位）：</span><span>{{ teacher['position'] if teacher['position'] else '无' }}</span></div>
                    <div class="info-row"><span class="label">（预估）年龄（2027年）：</span><span>{{ teacher['age'] if teacher['age'] else '无' }}</span></div>
                    <div class="info-row ar-score-row"><span class="label">内容（10分制）：</span><span>{{ teacher['content'] if teacher['content'] else '无' }}</span></div>
                    <div class="info-row ar-score-row"><span class="label">有趣程度：</span><span>{{ teacher['fun'] if teacher['fun'] else '无' }}</span></div>
                    <div class="info-row ar-score-row"><span class="label">纪律：</span><span>{{ teacher['discipline'] if teacher['discipline'] else '无' }}</span></div>
                    <div class="info-row ar-score-row"><span class="label">教学进度：</span><span>{{ teacher['progress'] if teacher['progress'] else '无' }}</span></div>
                    <div class="info-row ar-score-row"><span class="label">学生喜爱程度：</span><span>{{ teacher['like'] if teacher['like'] else '无' }}</span></div>
                    <div class="info-row ar-quote-row"><span class="label">名言：</span><span>{{ teacher.get('quote') if teacher.get('quote') else '无' }}</span></div>
                    <div class="info-row"><span class="label">事迹：</span><span>{{ teacher['achievement'] if teacher['achievement'] else '无' }}</span></div>
                </div>
            </div>
            {% endfor %}
        </div>
    </section>

    <div class="ar-empty" id="arEmpty">没有找到匹配的档案，换个关键词试试～</div>
</div>
<script>
    function matchPy(card, searchVal) {
        const py = card.dataset.py || '';
        return py.split(' ').some(item => item && item.includes(searchVal));
    }
    function syncTabs() {
        const val = document.getElementById('genderFilter').value;
        document.querySelectorAll('#arTabs .ar-tab').forEach(btn => {
            btn.classList.toggle('active', btn.dataset.filter === val);
        });
    }
    function filterCards() {
        const searchVal = document.getElementById('searchInput').value.trim().toLowerCase();
        const genderVal = document.getElementById('genderFilter').value;
        document.getElementById('searchInput').placeholder = genderVal === '老师'
            ? '请输入名字、首字母或所教课目'
            : '请输入名字、首字母、完整考号或学号后两位';
        let studentShown = 0;
        document.querySelectorAll('#studentGrid .card-item').forEach(card => {
            const name = (card.dataset.name || '').toLowerCase();
            const kaohao = card.dataset.kaohao || '';
            const kaohaoTail = kaohao.slice(-2);
            const gender = card.dataset.gender;
            let matchSearch = true;
            let matchGender = true;
            if (searchVal) {
                matchSearch = name.includes(searchVal)
                    || matchPy(card, searchVal)
                    || kaohao === searchVal
                    || kaohaoTail === searchVal
                    || (searchVal.length === 1 && kaohao.slice(-1) === searchVal);
            }
            if (genderVal === '老师') {
                matchGender = false;
            } else if (genderVal === '男生' || genderVal === '女生') {
                matchGender = gender === genderVal;
            }
            const show = matchSearch && matchGender;
            card.style.display = show ? '' : 'none';
            if (show) studentShown++;
        });
        let teacherShown = 0;
        document.querySelectorAll('#teacherGrid .card-item').forEach(card => {
            const name = (card.dataset.name || '').toLowerCase();
            const subject = (card.dataset.subject || '').toLowerCase();
            let matchSearch = true;
            let matchGender = (genderVal === 'all' || genderVal === '老师');
            if (searchVal) {
                matchSearch = name.includes(searchVal) || subject.includes(searchVal) || matchPy(card, searchVal);
            }
            const show = matchSearch && matchGender;
            card.style.display = show ? '' : 'none';
            if (show) teacherShown++;
        });
        const showStudents = genderVal !== '老师';
        const showTeachers = (genderVal === 'all' || genderVal === '老师');
        document.getElementById('studentSection').style.display = showStudents ? '' : 'none';
        document.getElementById('teacherSection').style.display = showTeachers ? '' : 'none';
        document.getElementById('studentCount').textContent = studentShown;
        document.getElementById('teacherCount').textContent = teacherShown;
        document.getElementById('studentBadge').textContent = studentShown;
        document.getElementById('teacherBadge').textContent = teacherShown;
        document.getElementById('arEmpty').classList.toggle('show', studentShown === 0 && teacherShown === 0);
    }
    document.addEventListener('DOMContentLoaded', function() {
        document.querySelectorAll('.ar-score').forEach(row => {
            const v = parseFloat(row.dataset.score);
            const pct = isNaN(v) ? 0 : Math.max(0, Math.min(10, v)) * 10;
            const bar = row.querySelector('.ar-score-bar i');
            if (bar) bar.style.width = pct + '%';
        });
        document.querySelectorAll('#arTabs .ar-tab').forEach(btn => {
            btn.addEventListener('click', function() {
                document.getElementById('genderFilter').value = btn.dataset.filter;
                syncTabs();
                filterCards();
            });
        });
        document.getElementById('genderFilter').value = 'all';
        syncTabs();
        filterCards();
    });
</script>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, filtered_user_data=filtered_user_data, teacher_data=teacher_data, dark_mode_css=dark_mode_css, name_initials=name_initials)

@app.route('/news')
@login_required
@public_account_captcha_required
def news():
    dark_mode = get_user_dark_mode(session.get('login_kaohao', ''))
    dark_mode_css = get_dark_mode_css(dark_mode)
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        * {
            -webkit-tap-highlight-color: transparent;
        }
        body {
            min-height: 100vh;
            display: flex;
            flex-direction: column;
            justify-content: center;
            align-items: center;
            gap: 16px;
            padding: 60px 20px 30px;
            position: relative;
            font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: linear-gradient(-45deg, #f0f4f8, #e6f0ff, #d4e4ff, #f0f4f8);
            background-size: 400% 400%;
            animation: gradientBG 10s ease infinite;
        }
        @keyframes gradientBG {
            0% { background-position: 0% 50%; }
            50% { background-position: 100% 50%; }
            100% { background-position: 0% 50%; }
        }
        .back-arrow {
            position: absolute;
            top: 20px;
            left: 20px;
            font-size: 28px;
            color: #1a3b8c;
            cursor: pointer;
            padding: 6px 12px;
            border-radius: 8px;
            transition: 0.2s;
            text-decoration: none;
            touch-action: manipulation;
        }
        .back-arrow:active {
            background: rgba(26,59,140,0.15);
        }
        .news-title {
            font-size: 32px;
            font-weight: bold;
            color: #1a3b8c;
            text-align: center;
        }
        .news-btn {
            width: 100%;
            max-width: 300px;
            height: 50px;
            font-size: 18px;
            font-weight: bold;
            border: none;
            border-radius: 14px;
            background: #1a3b8c;
            color: white;
            cursor: pointer;
            transition: 0.2s;
            box-shadow: 0 4px 12px rgba(0,0,0,0.1);
            touch-action: manipulation;
        }
        .news-btn:active {
            transform: scale(0.97);
        }
        @media (max-width: 480px) {
            .news-title {
                font-size: 24px;
            }
            .news-btn {
                height: 44px;
                font-size: 16px;
                max-width: 260px;
            }
            .back-arrow {
                font-size: 24px;
                top: 12px;
                left: 12px;
                padding: 4px 10px;
            }
        }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
    <a href="{{ url_for('home') }}" class="back-arrow">←</a>
    <div class="news-title">每周新闻分类</div>
    <button class="news-btn" onclick="location.href='{{ url_for('news_formal') }}'">《每周新闻》正式刊</button>
    <button class="news-btn" onclick="location.href='{{ url_for('news_rule') }}'">《每周新闻》条例</button>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, dark_mode_css=dark_mode_css)

@app.route('/news_formal')
@login_required
def news_formal():
    dark_mode = get_user_dark_mode(session.get('login_kaohao', ''))
    dark_mode_css = get_dark_mode_css(dark_mode)
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        * {
            -webkit-tap-highlight-color: transparent;
        }
        body {
            min-height: 100vh;
            padding: 20px 15px;
            position: relative;
            font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: linear-gradient(-45deg, #f0f4f8, #e6f0ff, #d4e4ff, #f0f4f8);
            background-size: 400% 400%;
            animation: gradientBG 10s ease infinite;
        }
        @keyframes gradientBG {
            0% { background-position: 0% 50%; }
            50% { background-position: 100% 50%; }
            100% { background-position: 0% 50%; }
        }
        .back-arrow {
            position: absolute;
            top: 20px;
            left: 20px;
            font-size: 28px;
            color: #1a3b8c;
            cursor: pointer;
            padding: 6px 12px;
            border-radius: 8px;
            transition: 0.2s;
            text-decoration: none;
            touch-action: manipulation;
        }
        .back-arrow:active {
            background: rgba(26,59,140,0.15);
        }
        .sidebar-box {
            background: #333;
            color: white;
            border-radius: 12px;
            padding: 30px 20px;
            display: flex;
            flex-direction: column;
            justify-content: center;
            align-items: center;
            gap: 16px;
            min-height: 200px;
        }
        .sidebar-title {
            font-size: 20px;
            font-weight: bold;
            text-align: center;
        }
        .sidebar-box select {
            width: 100%;
            max-width: 200px;
            height: 42px;
            font-size: 16px;
            padding: 0 12px;
            border-radius: 8px;
            border: none;
            -webkit-appearance: none;
            appearance: none;
        }
        .sidebar-box input[type="number"] {
            width: 100%;
            max-width: 200px;
            height: 42px;
            font-size: 16px;
            padding: 0 12px;
            border-radius: 8px;
            border: none;
            -webkit-appearance: none;
            appearance: none;
            text-align: center;
        }
        .sidebar-box .btn-confirm {
            width: 100%;
            max-width: 200px;
            height: 42px;
            background: #1a3b8c;
            color: white;
            font-size: 16px;
            border: none;
            border-radius: 8px;
            cursor: pointer;
            touch-action: manipulation;
        }
        .sidebar-box .btn-confirm:active {
            transform: scale(0.97);
        }
        .main-content {
            display: flex;
            flex-direction: column;
            justify-content: center;
            align-items: center;
            min-height: 200px;
            padding: 20px 0;
        }
        .img-box {
            text-align: center;
            padding: 20px;
            min-height: 420px;
            display: flex;
            flex-direction: column;
            justify-content: center;
            align-items: center;
            background: #f5f5f5;
            border-radius: 8px;
            width: 100%;
        }
        .img-box img {
            max-width: 100%;
            max-height: 62vh;
            width: auto;
            object-fit: contain;
            border-radius: 8px;
            box-shadow: 0 4px 12px rgba(0,0,0,0.15);
            cursor: pointer;
        }
        .img-box .error-text {
            color: #999;
            font-size: 18px;
        }
        @media (max-width: 480px) {
            .sidebar-box {
                padding: 20px 15px;
                min-height: 150px;
            }
            .sidebar-title {
                font-size: 17px;
            }
            .sidebar-box select, .sidebar-box input[type="number"] {
                height: 38px;
                font-size: 14px;
            }
            .sidebar-box .btn-confirm {
                height: 38px;
                font-size: 14px;
            }
            .back-arrow {
                font-size: 24px;
                top: 12px;
                left: 12px;
                padding: 4px 10px;
            }
            .img-box {
                min-height: 300px;
            }
            .img-box img {
                max-height: 55vh;
            }
        }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
    <a href="{{ url_for('news') }}" class="back-arrow">←</a>
    <div class="container-fluid">
        <div class="row g-3 mt-2">
            <div class="col-md-4 col-lg-3">
                <div class="sidebar-box">
                    <div class="sidebar-title">请选择《周闻》刊数</div>
                    <select id="kan" class="form-select" onchange="document.getElementById('customKan').value=''">
                        {% for i in range(1, 101) %}
                        <option value="{{ i }}">第{{ i }}刊</option>
                        {% endfor %}
                    </select>
                    <div style="width: 100%; max-width: 200px; text-align: center; color: #aaa; font-size: 13px;">或</div>
                    <input type="number" id="customKan" min="1" placeholder="输入刊数" onkeydown="if(event.key==='Enter')showImg()">
                    <button class="btn-confirm" onclick="showImg()">确定</button>
                    <div class="issue-note">1-14刊暂无</div>
                </div>
            </div>
            <div class="col-md-8 col-lg-9">
                <div class="main-content">
                    <div id="img-box" class="img-box">
                        <p style="color: #999; font-size: 16px;">请选择刊数并点击确定</p>
                    </div>
                </div>
            </div>
        </div>
    </div>
    <script>
        function openImageViewer(src) {
            var overlay = document.createElement('div');
            overlay.style.cssText = 'position:fixed;top:0;left:0;width:100%;height:100%;background:rgba(0,0,0,0.85);z-index:99999;display:flex;align-items:center;justify-content:center;overflow:hidden;cursor:pointer;touch-action:none;overscroll-behavior:contain;';
            var img = document.createElement('img');
            img.src = src;
            img.draggable = false;
            img.style.cssText = 'max-width:90%;max-height:90%;object-fit:contain;border-radius:8px;box-shadow:0 4px 30px rgba(0,0,0,0.5);cursor:zoom-in;transform-origin:center center;will-change:transform;user-select:none;-webkit-user-select:none;-webkit-user-drag:none;touch-action:none;';
            img.onclick = function(e) { e.stopPropagation(); };

            var scale = 1, tx = 0, ty = 0;
            var startX = 0, startY = 0, startTx = 0, startTy = 0;
            var dragging = false, moved = false;
            var pointers = {};
            var pinchDist = 0, pinchScale = 1;

            function clampPan() {
                var maxX = Math.max(0, (img.offsetWidth * scale - overlay.clientWidth) / 2);
                var maxY = Math.max(0, (img.offsetHeight * scale - overlay.clientHeight) / 2);
                if (tx > maxX) { tx = maxX; }
                if (tx < -maxX) { tx = -maxX; }
                if (ty > maxY) { ty = maxY; }
                if (ty < -maxY) { ty = -maxY; }
            }
            function apply() {
                clampPan();
                img.style.transform = 'translate(' + tx + 'px,' + ty + 'px) scale(' + scale + ')';
                img.style.cursor = scale > 1 ? (dragging ? 'grabbing' : 'grab') : 'zoom-in';
            }
            function setScale(v) {
                scale = Math.max(1, Math.min(v, 5));
                if (scale === 1) { tx = 0; ty = 0; }
                apply();
            }

            overlay.addEventListener('wheel', function(e) {
                e.preventDefault();
                setScale(scale + (e.deltaY < 0 ? 0.15 : -0.15));
            }, { passive: false });

            overlay.addEventListener('pointerdown', function(e) {
                pointers[e.pointerId] = { x: e.clientX, y: e.clientY };
                var ids = Object.keys(pointers);
                if (ids.length === 1) {
                    dragging = true;
                    moved = false;
                    startX = e.clientX;
                    startY = e.clientY;
                    startTx = tx;
                    startTy = ty;
                    apply();
                } else if (ids.length === 2) {
                    dragging = false;
                    moved = true;
                    var a = pointers[ids[0]], b = pointers[ids[1]];
                    pinchDist = Math.hypot(a.x - b.x, a.y - b.y) || 1;
                    pinchScale = scale;
                }
            });

            overlay.addEventListener('pointermove', function(e) {
                if (!pointers[e.pointerId]) { return; }
                pointers[e.pointerId] = { x: e.clientX, y: e.clientY };
                var ids = Object.keys(pointers);
                if (ids.length === 2) {
                    var a = pointers[ids[0]], b = pointers[ids[1]];
                    var dist = Math.hypot(a.x - b.x, a.y - b.y);
                    if (pinchDist > 0) { setScale(pinchScale * dist / pinchDist); }
                } else if (dragging) {
                    var dx = e.clientX - startX;
                    var dy = e.clientY - startY;
                    if (Math.abs(dx) > 4 || Math.abs(dy) > 4) { moved = true; }
                    tx = startTx + dx;
                    ty = startTy + dy;
                    apply();
                }
            });

            function release(e) {
                delete pointers[e.pointerId];
                var ids = Object.keys(pointers);
                if (ids.length === 0) {
                    dragging = false;
                    apply();
                } else if (ids.length === 1) {
                    var p = pointers[ids[0]];
                    dragging = true;
                    moved = true;
                    startX = p.x;
                    startY = p.y;
                    startTx = tx;
                    startTy = ty;
                }
            }
            overlay.addEventListener('pointerup', release);
            overlay.addEventListener('pointercancel', release);

            var prevBodyOverflow = document.body.style.overflow;
            var prevHtmlOverflow = document.documentElement.style.overflow;
            document.body.style.overflow = 'hidden';
            document.documentElement.style.overflow = 'hidden';

            function close() {
                document.body.style.overflow = prevBodyOverflow;
                document.documentElement.style.overflow = prevHtmlOverflow;
                if (overlay.parentNode) { overlay.parentNode.removeChild(overlay); }
            }
            overlay.onclick = function(e) {
                if (e.target === overlay && !moved) { close(); }
            };
            window.addEventListener('keydown', function onKey(e) {
                if (e.key === 'Escape' || e.keyCode === 27) {
                    close();
                    window.removeEventListener('keydown', onKey);
                }
            });

            overlay.appendChild(img);
            document.body.appendChild(overlay);
        }
        function showImg(){
            let customVal = document.getElementById("customKan").value.trim();
            let num;
            if (customVal) {
                num = parseInt(customVal, 10);
                if (isNaN(num) || num < 1) {
                    if (window.mzxwToast) { window.mzxwToast("请输入有效的刊数！", "err"); } else { alert("请输入有效的刊数！"); }
                    return;
                }
            } else {
                num = document.getElementById("kan").value;
                if (!num) {
                    if (window.mzxwToast) { window.mzxwToast("请选择刊数！", "err"); } else { alert("请选择刊数！"); }
                    return;
                }
            }
            let imgBox = document.getElementById("img-box");
            let imgUrl = `/static/mzxw_${num}.jpg`;
            let extraUrls = new Array(5).fill(null);
            let checkCount = 0;
            let rendered = false;
            let seq = (showImg._seq = (showImg._seq || 0) + 1);

            for (let i = 1; i <= 5; i++) {
                let extraUrl = `/static/mzxw_${num}.${i}.jpg`;
                let testImg = new Image();
                testImg.onload = function() {
                    extraUrls[i - 1] = extraUrl;
                    checkCount++;
                    if (checkCount === 5) displayImages();
                };
                testImg.onerror = function() {
                    checkCount++;
                    if (checkCount === 5) displayImages();
                };
                testImg.src = extraUrl;
            }

            function makeImg(url, alt) {
                let el = document.createElement('img');
                el.src = url;
                el.alt = alt;
                el.loading = "lazy";
                el.className = 'no-zoom';
                el.style.cursor = 'default';
                return el;
            }

            function displayImages() {
                if (seq !== showImg._seq) return;
                rendered = true;
                imgBox.innerHTML = '';
                let mainImg = makeImg(imgUrl, "第" + num + "刊图片");
                mainImg.onerror = function() {
                    if (!extraUrls.some(Boolean)) {
                        imgBox.innerHTML = '<p style="color: #999; font-size: 18px; margin: 0;">图片加载失败</p>';
                    }
                };
                imgBox.appendChild(mainImg);
                extraUrls.filter(Boolean).forEach(function(url) {
                    let extraImg = makeImg(url, "第" + num + "刊额外图片");
                    extraImg.style.marginTop = "10px";
                    extraImg.onerror = function() { this.style.display = 'none'; };
                    imgBox.appendChild(extraImg);
                });
            }

            setTimeout(function() {
                if (seq !== showImg._seq || rendered) return;
                rendered = true;
                imgBox.innerHTML = '';
                let mainImg = makeImg(imgUrl, "第" + num + "刊图片");
                mainImg.onerror = function() {
                    imgBox.innerHTML = '<p style="color: #999; font-size: 18px; margin: 0;">图片加载失败</p>';
                };
                imgBox.appendChild(mainImg);
            }, 3000);
        }
        document.addEventListener('DOMContentLoaded', function() {
            setTimeout(function() {
                document.getElementById('kan').value = '1';
                showImg();
            }, 500);
        });
    </script>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, dark_mode_css=dark_mode_css)

@app.route('/news_rule')
@login_required
def news_rule():
    dark_mode = get_user_dark_mode(session.get('login_kaohao', ''))
    dark_mode_css = get_dark_mode_css(dark_mode)
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        * {
            -webkit-tap-highlight-color: transparent;
        }
        body {
            min-height: 100vh;
            padding: 20px 15px;
            position: relative;
            font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: linear-gradient(-45deg, #f0f4f8, #e6f0ff, #d4e4ff, #f0f4f8);
            background-size: 400% 400%;
            animation: gradientBG 10s ease infinite;
        }
        @keyframes gradientBG {
            0% { background-position: 0% 50%; }
            50% { background-position: 100% 50%; }
            100% { background-position: 0% 50%; }
        }
        .back-arrow {
            position: absolute;
            top: 20px;
            left: 20px;
            font-size: 28px;
            color: #1a3b8c;
            cursor: pointer;
            padding: 6px 12px;
            border-radius: 8px;
            transition: 0.2s;
            text-decoration: none;
            touch-action: manipulation;
        }
        .back-arrow:active {
            background: rgba(26,59,140,0.15);
        }
        .sidebar-box {
            background: #333;
            color: white;
            border-radius: 12px;
            padding: 30px 20px;
            display: flex;
            flex-direction: column;
            justify-content: center;
            align-items: center;
            gap: 16px;
            min-height: 200px;
        }
        .sidebar-title {
            font-size: 20px;
            font-weight: bold;
            text-align: center;
        }
        .sidebar-box select {
            width: 100%;
            max-width: 200px;
            height: 42px;
            font-size: 16px;
            padding: 0 12px;
            border-radius: 8px;
            border: none;
            -webkit-appearance: none;
            appearance: none;
        }
        .sidebar-box .btn-confirm {
            width: 100%;
            max-width: 200px;
            height: 42px;
            background: #1a3b8c;
            color: white;
            font-size: 16px;
            border: none;
            border-radius: 8px;
            cursor: pointer;
            touch-action: manipulation;
        }
        .sidebar-box .btn-confirm:active {
            transform: scale(0.97);
        }
        .main-content {
            display: flex;
            flex-direction: column;
            justify-content: center;
            align-items: center;
            min-height: 200px;
            padding: 20px 0;
        }
        .img-box {
            text-align: center;
            padding: 20px;
            min-height: 300px;
            display: flex;
            flex-direction: column;
            justify-content: center;
            align-items: center;
            background: #f5f5f5;
            border-radius: 8px;
            width: 100%;
        }
        .img-box img {
            max-width: 100%;
            max-height: 300px;
            object-fit: contain;
            border-radius: 8px;
            box-shadow: 0 4px 12px rgba(0,0,0,0.15);
            cursor: pointer;
        }
        .img-box .error-text {
            color: #999;
            font-size: 18px;
        }
        @media (max-width: 480px) {
            .sidebar-box {
                padding: 20px 15px;
                min-height: 150px;
            }
            .sidebar-title {
                font-size: 17px;
            }
            .sidebar-box select {
                height: 38px;
                font-size: 14px;
            }
            .sidebar-box .btn-confirm {
                height: 38px;
                font-size: 14px;
            }
            .back-arrow {
                font-size: 24px;
                top: 12px;
                left: 12px;
                padding: 4px 10px;
            }
            .img-box {
                min-height: 200px;
            }
        }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
    <a href="{{ url_for('news') }}" class="back-arrow">←</a>
    <div class="container-fluid">
        <div class="row g-3 mt-2">
            <div class="col-md-4 col-lg-3">
                <div class="sidebar-box">
                    <div class="sidebar-title">请选择《周闻》条例</div>
                    <select id="kan" class="form-select">
                        <option value="gkxz">《每周新闻 观看须知》</option>
                        <option value="hdxttysx">《每周新闻 互动系统同意事项》</option>
                        <option value="wlnrtysx">《每周新闻 网络内容同意事项》</option>
                    </select>
                    <button class="btn-confirm" onclick="showImg()">确定</button>
                </div>
            </div>
            <div class="col-md-8 col-lg-9">
                <div class="main-content">
                    <div id="img-box" class="img-box">
                        <p style="color: #999; font-size: 16px;">请选择条例并点击确定</p>
                    </div>
                </div>
            </div>
        </div>
    </div>
    <script>
        function openImageViewer(src) {
            var overlay = document.createElement('div');
            overlay.style.cssText = 'position:fixed;top:0;left:0;width:100%;height:100%;background:rgba(0,0,0,0.85);z-index:99999;display:flex;align-items:center;justify-content:center;overflow:hidden;cursor:pointer;touch-action:none;overscroll-behavior:contain;';
            var img = document.createElement('img');
            img.src = src;
            img.draggable = false;
            img.style.cssText = 'max-width:90%;max-height:90%;object-fit:contain;border-radius:8px;box-shadow:0 4px 30px rgba(0,0,0,0.5);cursor:zoom-in;transform-origin:center center;will-change:transform;user-select:none;-webkit-user-select:none;-webkit-user-drag:none;touch-action:none;';
            img.onclick = function(e) { e.stopPropagation(); };

            var scale = 1, tx = 0, ty = 0;
            var startX = 0, startY = 0, startTx = 0, startTy = 0;
            var dragging = false, moved = false;
            var pointers = {};
            var pinchDist = 0, pinchScale = 1;

            function clampPan() {
                var maxX = Math.max(0, (img.offsetWidth * scale - overlay.clientWidth) / 2);
                var maxY = Math.max(0, (img.offsetHeight * scale - overlay.clientHeight) / 2);
                if (tx > maxX) { tx = maxX; }
                if (tx < -maxX) { tx = -maxX; }
                if (ty > maxY) { ty = maxY; }
                if (ty < -maxY) { ty = -maxY; }
            }
            function apply() {
                clampPan();
                img.style.transform = 'translate(' + tx + 'px,' + ty + 'px) scale(' + scale + ')';
                img.style.cursor = scale > 1 ? (dragging ? 'grabbing' : 'grab') : 'zoom-in';
            }
            function setScale(v) {
                scale = Math.max(1, Math.min(v, 5));
                if (scale === 1) { tx = 0; ty = 0; }
                apply();
            }

            overlay.addEventListener('wheel', function(e) {
                e.preventDefault();
                setScale(scale + (e.deltaY < 0 ? 0.15 : -0.15));
            }, { passive: false });

            overlay.addEventListener('pointerdown', function(e) {
                pointers[e.pointerId] = { x: e.clientX, y: e.clientY };
                var ids = Object.keys(pointers);
                if (ids.length === 1) {
                    dragging = true;
                    moved = false;
                    startX = e.clientX;
                    startY = e.clientY;
                    startTx = tx;
                    startTy = ty;
                    apply();
                } else if (ids.length === 2) {
                    dragging = false;
                    moved = true;
                    var a = pointers[ids[0]], b = pointers[ids[1]];
                    pinchDist = Math.hypot(a.x - b.x, a.y - b.y) || 1;
                    pinchScale = scale;
                }
            });

            overlay.addEventListener('pointermove', function(e) {
                if (!pointers[e.pointerId]) { return; }
                pointers[e.pointerId] = { x: e.clientX, y: e.clientY };
                var ids = Object.keys(pointers);
                if (ids.length === 2) {
                    var a = pointers[ids[0]], b = pointers[ids[1]];
                    var dist = Math.hypot(a.x - b.x, a.y - b.y);
                    if (pinchDist > 0) { setScale(pinchScale * dist / pinchDist); }
                } else if (dragging) {
                    var dx = e.clientX - startX;
                    var dy = e.clientY - startY;
                    if (Math.abs(dx) > 4 || Math.abs(dy) > 4) { moved = true; }
                    tx = startTx + dx;
                    ty = startTy + dy;
                    apply();
                }
            });

            function release(e) {
                delete pointers[e.pointerId];
                var ids = Object.keys(pointers);
                if (ids.length === 0) {
                    dragging = false;
                    apply();
                } else if (ids.length === 1) {
                    var p = pointers[ids[0]];
                    dragging = true;
                    moved = true;
                    startX = p.x;
                    startY = p.y;
                    startTx = tx;
                    startTy = ty;
                }
            }
            overlay.addEventListener('pointerup', release);
            overlay.addEventListener('pointercancel', release);

            var prevBodyOverflow = document.body.style.overflow;
            var prevHtmlOverflow = document.documentElement.style.overflow;
            document.body.style.overflow = 'hidden';
            document.documentElement.style.overflow = 'hidden';

            function close() {
                document.body.style.overflow = prevBodyOverflow;
                document.documentElement.style.overflow = prevHtmlOverflow;
                if (overlay.parentNode) { overlay.parentNode.removeChild(overlay); }
            }
            overlay.onclick = function(e) {
                if (e.target === overlay && !moved) { close(); }
            };
            window.addEventListener('keydown', function onKey(e) {
                if (e.key === 'Escape' || e.keyCode === 27) {
                    close();
                    window.removeEventListener('keydown', onKey);
                }
            });

            overlay.appendChild(img);
            document.body.appendChild(overlay);
        }
        function showImg(){
            let num = document.getElementById("kan").value;
            let imgBox = document.getElementById("img-box");
            let imgUrl = `/static/mzxw_${num}.jpg`;
            let img = document.createElement('img');
            img.src = imgUrl;
            img.alt = num + "图片";
            img.loading = "lazy";
            img.className = 'no-zoom';
            img.style.cursor = 'default';
            img.onerror = function() {
                imgBox.innerHTML = '<p style="color: #999; font-size: 18px; margin: 0;">图片加载失败</p>';
            };
            imgBox.innerHTML = '';
            imgBox.appendChild(img);
        }
        document.addEventListener('DOMContentLoaded', function() {
            setTimeout(function() {
                document.getElementById('kan').value = 'gkxz';
                showImg();
            }, 500);
        });
    </script>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, dark_mode_css=dark_mode_css)

@app.route('/xian')
@login_required
@require_perm(2)
def xian():
    dark_mode = get_user_dark_mode(session.get('login_kaohao', ''))
    dark_mode_css = get_dark_mode_css(dark_mode)
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        * {
            -webkit-tap-highlight-color: transparent;
        }
        body {
            min-height: 100vh;
            display: flex;
            flex-direction: column;
            justify-content: center;
            align-items: center;
            gap: 12px;
            padding: 60px 20px 30px;
            position: relative;
            font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: linear-gradient(-45deg, #f0f4f8, #e6f0ff, #d4e4ff, #f0f4f8);
            background-size: 400% 400%;
            animation: gradientBG 10s ease infinite;
        }
        @keyframes gradientBG {
            0% { background-position: 0% 50%; }
            50% { background-position: 100% 50%; }
            100% { background-position: 0% 50%; }
        }
        .back-arrow {
            position: absolute;
            top: 20px;
            left: 20px;
            font-size: 28px;
            color: #1a3b8c;
            cursor: pointer;
            padding: 6px 12px;
            border-radius: 8px;
            transition: 0.2s;
            text-decoration: none;
            touch-action: manipulation;
        }
        .back-arrow:active {
            background: rgba(26,59,140,0.15);
        }
        .title {
            font-size: 36px;
            font-weight: bold;
            color: #1a3b8c;
            text-align: center;
        }
        .warning-text {
            font-size: 14px;
            color: #e74c3c;
            text-align: center;
            margin-bottom: 8px;
            padding: 6px 12px;
            background: #fdf0ed;
            border-radius: 8px;
            border: 1px solid #f5c6cb;
            max-width: 320px;
        }
        .xian-btn {
            width: 100%;
            max-width: 300px;
            height: 55px;
            font-size: 20px;
            font-weight: bold;
            border: none;
            border-radius: 16px;
            background: #1a3b8c;
            color: white;
            cursor: pointer;
            transition: 0.2s;
            box-shadow: 0 4px 12px rgba(0,0,0,0.1);
            touch-action: manipulation;
        }
        .xian-btn:active {
            transform: scale(0.97);
        }
        .xian-btn.gov {
            background: #c0392b;
        }
        .xian-btn.boring {
            background: #8e44ad;
        }
        .xian-btn.bilibili {
            background: #00a1d6;
        }
        .xian-btn.bj {
            background: #27ae60;
        }
        .xian-btn.yy {
            background: #e67e22;
        }
        .xian-btn.ls {
            background: #a0522d;
        }
        .xian-btn.wysz {
            background: #16a085;
        }
        @media (max-width: 480px) {
            .title {
                font-size: 28px;
            }
            .xian-btn {
                height: 48px;
                font-size: 17px;
                max-width: 260px;
            }
            .warning-text {
                font-size: 12px;
                max-width: 260px;
            }
            .back-arrow {
                font-size: 24px;
                top: 12px;
                left: 12px;
                padding: 4px 10px;
            }
        }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
    <a href="{{ url_for('home') }}" class="back-arrow">←</a>
    <div class="title">闲得慌</div>
    <div class="warning-text">⚠️ 以下跳转网站均不是《周闻》网站，请注意网络安全！</div>
    <button class="xian-btn gov" onclick="window.open('https://www.gov.cn/zhengce/', '_blank')">中国政府网</button>
    <button class="xian-btn gov" onclick="window.open('https://github.com/', '_blank')">查看网页源代码（隐私保护板）</button>
    <button class="xian-btn bj" onclick="window.open('https://example.com/', '_blank')">班级管理</button>
    <button class="xian-btn yy" onclick="window.open('https://example.com/', '_blank')">英语网站</button>
    <button class="xian-btn ls" onclick="window.open('https://example.com/', '_blank')">历史网站</button>
    <button class="xian-btn boring" onclick="window.open('https://ysnb.com.cn', '_blank')">无聊</button>
    <button class="xian-btn bilibili" onclick="window.open('https://example.com/', '_blank')">bilibili小约翰可汗</button>
    <button class="xian-btn bilibili" onclick="window.open('https://example.com/', '_blank')">小约翰可汗知识库</button>
    <button class="xian-btn wysz" onclick="window.open('https://example.com/', '_blank')">网页十中，啊不，时钟</button>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, dark_mode_css=dark_mode_css)

@app.route('/change_pwd')
@login_required
def change_pwd():
    if session.get('public_account', False):
        return redirect(url_for('user'))
    login_name = session.get('login_name', '')
    dark_mode = get_user_dark_mode(session.get('login_kaohao', ''))
    dark_mode_css = get_dark_mode_css(dark_mode)
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        * {
            -webkit-tap-highlight-color: transparent;
        }
        body {
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 30px 20px;
            position: relative;
            font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: linear-gradient(-45deg, #f0f4f8, #e6f0ff, #d4e4ff, #f0f4f8);
            background-size: 400% 400%;
            animation: gradientBG 10s ease infinite;
        }
        @keyframes gradientBG {
            0% { background-position: 0% 50%; }
            50% { background-position: 100% 50%; }
            100% { background-position: 0% 50%; }
        }
        .back-arrow {
            position: absolute;
            top: 20px;
            left: 20px;
            font-size: 28px;
            color: #1a3b8c;
            cursor: pointer;
            padding: 6px 12px;
            border-radius: 8px;
            transition: 0.2s;
            text-decoration: none;
            touch-action: manipulation;
        }
        .back-arrow:active {
            background: rgba(26,59,140,0.15);
        }
        .pwd-card {
            background: white;
            border-radius: 16px;
            padding: 30px 25px;
            box-shadow: 0 8px 24px rgba(0,0,0,0.1);
            max-width: 420px;
            width: 100%;
            margin-top: 10px;
        }
        .pwd-title {
            font-size: 30px;
            font-weight: bold;
            color: #1a3b8c;
            text-align: center;
            margin-bottom: 25px;
        }
        .form-control {
            height: 44px;
            font-size: 15px;
            border-radius: 8px;
            -webkit-appearance: none;
            appearance: none;
        }
        .form-control:focus {
            border-color: #1a3b8c;
            box-shadow: 0 0 0 0.2rem rgba(26,59,140,0.15);
        }
        .drop-zone {
            position: relative;
            min-height: 220px;
            border: 2px dashed #b8c6e6;
            border-radius: 14px;
            background: #f8fbff;
            display: flex;
            align-items: center;
            justify-content: center;
            cursor: pointer;
            transition: border-color .2s, background .2s, transform .15s;
            overflow: hidden;
        }
        .drop-zone:hover {
            border-color: #1a3b8c;
            background: #eef5ff;
        }
        .drop-zone.dragover {
            border-color: #1a3b8c;
            background: #e3efff;
            transform: scale(1.01);
        }
        .drop-input {
            position: absolute;
            inset: 0;
            width: 100%;
            height: 100%;
            opacity: 0;
            cursor: pointer;
            z-index: 2;
        }
        .drop-inner {
            text-align: center;
            padding: 24px 18px;
            pointer-events: none;
            z-index: 1;
        }
        .drop-icon {
            font-size: 44px;
            line-height: 1;
            margin-bottom: 12px;
        }
        .drop-text {
            font-size: 17px;
            color: #1a3b8c;
            font-weight: 600;
            margin-bottom: 8px;
        }
        .drop-hint {
            font-size: 13px;
            color: #777;
            line-height: 1.5;
            word-break: break-all;
        }
        @media (max-width: 480px) {
            .drop-zone {
                min-height: 180px;
            }
            .drop-icon {
                font-size: 36px;
            }
            .drop-text {
                font-size: 15px;
            }
            .drop-hint {
                font-size: 12px;
            }
        }
        .btn-submit {
            width: 100%;
            height: 46px;
            font-size: 17px;
            background: #1a3b8c;
            color: white;
            border: none;
            border-radius: 8px;
            cursor: pointer;
            margin-top: 10px;
            touch-action: manipulation;
        }
        .btn-submit:active {
            transform: scale(0.97);
        }
        .btn-back {
            width: 100%;
            height: 46px;
            font-size: 17px;
            background: #666;
            color: white;
            border: none;
            border-radius: 8px;
            cursor: pointer;
            margin-top: 12px;
            touch-action: manipulation;
        }
        .btn-back:active {
            transform: scale(0.97);
        }
        @media (max-width: 480px) {
            .pwd-card {
                padding: 20px 16px;
            }
            .pwd-title {
                font-size: 24px;
            }
            .form-control {
                height: 40px;
                font-size: 14px;
            }
            .btn-submit, .btn-back {
                height: 42px;
                font-size: 15px;
            }
            .back-arrow {
                font-size: 24px;
                top: 12px;
                left: 12px;
                padding: 4px 10px;
            }
        }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
    <a href="{{ url_for('user') }}" class="back-arrow">←</a>
    <div class="pwd-card">
        <div class="pwd-title">修改密码</div>
        <div class="mb-3" style="text-align:center; color:#666; font-size:14px;">当前账号：{{ login_name }}</div>
        <form action="{{ url_for('do_modify_pwd') }}" method="post">
            <div class="mb-3">
                <label class="form-label">原密码</label>
                <input type="password" class="form-control" name="old_pwd" placeholder="请输入您的原密码" required>
            </div>
            <div class="mb-3">
                <label class="form-label">新密码</label>
                <input type="password" class="form-control" name="new_pwd" placeholder="请输入您的新密码" required>
            </div>
            <div class="mb-3">
                <label class="form-label">确认密码</label>
                <input type="password" class="form-control" name="re_pwd" placeholder="请再次输入您的新密码" required>
            </div>
            <button class="btn-submit" type="submit">提交修改</button>
        </form>
        <button class="btn-back" onclick="location.href='{{ url_for('user') }}'">返回</button>
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, login_name=login_name, dark_mode_css=dark_mode_css)

@app.route('/do_modify_pwd', methods=['POST'])
@login_required
def do_modify_pwd():
    if session.get('public_account', False):
        return redirect(url_for('user'))
    kaohao = session.get('login_kaohao', '')
    realname = session.get('login_name', '')
    old_pwd = request.form.get("old_pwd", "")
    new_pwd = request.form.get("new_pwd", "")
    re_pwd = request.form.get("re_pwd", "")
    if not new_pwd or not new_pwd.strip():
        return render_modal('提示', '新密码不能为空！', color='#1a3b8c', back_url='/change_pwd')
    if new_pwd != re_pwd:
        return render_template_string('''
<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        body {
            background: rgba(0,0,0,0.04);
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 20px;
        }
        .modal-content {
            border-radius: 12px;
            border: none;
            box-shadow: 0 10px 40px rgba(0,0,0,0.15);
        }
        .modal-header {
            border-bottom: none;
            padding: 20px 24px 8px 24px;
        }
        .modal-header .modal-title {
            font-size: 18px;
            font-weight: 600;
            color: #1a3b8c;
        }
        .modal-header .btn-close {
            font-size: 14px;
        }
        .modal-body {
            padding: 8px 24px 20px 24px;
        }
        .modal-body p {
            font-size: 15px;
            color: #333;
            margin-bottom: 0;
        }
        .modal-footer {
            border-top: none;
            padding: 0 24px 20px 24px;
            justify-content: center;
        }
        .modal-footer .btn {
            background: #1a3b8c;
            color: white;
            border: none;
            border-radius: 8px;
            padding: 8px 40px;
            font-size: 14px;
            cursor: pointer;
        }
        .modal-footer .btn:hover {
            opacity: 0.9;
        }
    </style>
</head>
<body>
    <div class="modal show d-block" tabindex="-1">
        <div class="modal-dialog modal-dialog-centered" style="max-width: 380px;">
            <div class="modal-content">
                <div class="modal-header">
                    <h5 class="modal-title">提示</h5>
                    <button type="button" class="btn-close" onclick="history.back()"></button>
                </div>
                <div class="modal-body">
                    <p>两次输入的新密码不一致！</p>
                </div>
                <div class="modal-footer">
                    <button class="btn" onclick="history.back()">确定</button>
                </div>
            </div>
        </div>
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css)
    if session.get('is_teacher'):
        teacher_name = session.get('login_name', '')
        if old_pwd and teacher_passwords.get(teacher_name, '') == old_pwd:
            teacher_passwords[teacher_name] = new_pwd
            append_state_event('teacher_pwd', name=teacher_name, password=new_pwd)
            return render_modal('提示', '密码修改成功！', color='#1a3b8c', back_url=url_for('user'))
        return render_modal('提示', '原密码错误，修改失败！', color='#1a3b8c', back_url=url_for('change_pwd'))
    for user in user_data:
        if user["kaohao"] == kaohao and user["name"] == realname and user["password"] == old_pwd:
            user["password"] = new_pwd
            append_state_event('user_pwd', kaohao=user['kaohao'], password=new_pwd)
            return render_template_string('''
<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        body {
            background: rgba(0,0,0,0.04);
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 20px;
        }
        .modal-content {
            border-radius: 12px;
            border: none;
            box-shadow: 0 10px 40px rgba(0,0,0,0.15);
        }
        .modal-header {
            border-bottom: none;
            padding: 20px 24px 8px 24px;
        }
        .modal-header .modal-title {
            font-size: 18px;
            font-weight: 600;
            color: #1a3b8c;
        }
        .modal-header .btn-close {
            font-size: 14px;
        }
        .modal-body {
            padding: 8px 24px 20px 24px;
        }
        .modal-body p {
            font-size: 15px;
            color: #333;
            margin-bottom: 0;
        }
        .modal-footer {
            border-top: none;
            padding: 0 24px 20px 24px;
            justify-content: center;
        }
        .modal-footer .btn {
            background: #1a3b8c;
            color: white;
            border: none;
            border-radius: 8px;
            padding: 8px 40px;
            font-size: 14px;
            cursor: pointer;
        }
        .modal-footer .btn:hover {
            opacity: 0.9;
        }
    </style>
</head>
<body>
    <div class="modal show d-block" tabindex="-1">
        <div class="modal-dialog modal-dialog-centered" style="max-width: 380px;">
            <div class="modal-content">
                <div class="modal-header">
                    <h5 class="modal-title">提示</h5>
                    <button type="button" class="btn-close" onclick="location.href='{{ url_for('user') }}'"></button>
                </div>
                <div class="modal-body">
                    <p>密码修改成功！</p>
                </div>
                <div class="modal-footer">
                    <button class="btn" onclick="location.href='{{ url_for('user') }}'">确定</button>
                </div>
            </div>
        </div>
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css)
    return render_template_string('''
<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        body {
            background: rgba(0,0,0,0.04);
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 20px;
        }
        .modal-content {
            border-radius: 12px;
            border: none;
            box-shadow: 0 10px 40px rgba(0,0,0,0.15);
        }
        .modal-header {
            border-bottom: none;
            padding: 20px 24px 8px 24px;
        }
        .modal-header .modal-title {
            font-size: 18px;
            font-weight: 600;
            color: #1a3b8c;
        }
        .modal-header .btn-close {
            font-size: 14px;
        }
        .modal-body {
            padding: 8px 24px 20px 24px;
        }
        .modal-body p {
            font-size: 15px;
            color: #333;
            margin-bottom: 0;
        }
        .modal-footer {
            border-top: none;
            padding: 0 24px 20px 24px;
            justify-content: center;
        }
        .modal-footer .btn {
            background: #1a3b8c;
            color: white;
            border: none;
            border-radius: 8px;
            padding: 8px 40px;
            font-size: 14px;
            cursor: pointer;
        }
        .modal-footer .btn:hover {
            opacity: 0.9;
        }
    </style>
</head>
<body>
    <div class="modal show d-block" tabindex="-1">
        <div class="modal-dialog modal-dialog-centered" style="max-width: 380px;">
            <div class="modal-content">
                <div class="modal-header">
                    <h5 class="modal-title">提示</h5>
                    <button type="button" class="btn-close" onclick="history.back()"></button>
                </div>
                <div class="modal-body">
                    <p>原密码错误，修改失败！</p>
                </div>
                <div class="modal-footer">
                    <button class="btn" onclick="history.back()">确定</button>
                </div>
            </div>
        </div>
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css)

# ====================== 个人中心 ======================
@app.route('/user')
@login_required
def user():
    login_name = session.get('login_name', '')
    login_kaohao = session.get('login_kaohao', '')
    is_public = session.get('public_account', False)
    is_teacher = session.get('is_teacher', False)
    is_hidden = privacy_settings.get(login_kaohao, False)
    dark_mode = get_user_dark_mode(login_kaohao)
    dark_mode_css = get_dark_mode_css(dark_mode)
    ui_version = get_user_ui_version(login_kaohao)
    perm_active = perm_system_active()
    perm = current_permission() if perm_active else 3
    perm_name = PERM_LEVEL_NAMES.get(perm, '一权限') if perm_active else ''
    perm_desc = PERM_LEVEL_DESCS.get(perm, '') if perm_active else ''
    avatar_char = (login_name or '?').strip()[:1] or '?'
    if is_teacher:
        account_text = '教师账号（' + login_name + '）'
    elif is_public:
        account_text = '公共账号'
    else:
        account_text = '考号 ' + login_kaohao
    # 我的反馈记录（与反馈页一致：三权限及以上可查看反馈）
    has_feedback_access = perm >= 3
    all_my_feedback = []
    if has_feedback_access:
        all_my_feedback = sorted(
            [x for x in feedback_list if x.get('name') == login_name],
            key=lambda x: x.get('time') or datetime.min,
            reverse=True,
        )
    my_feedback_total = len(all_my_feedback)
    my_feedback = []
    for _item in all_my_feedback[:5]:
        _t = _item.get('time')
        my_feedback.append({
            'content': _item.get('content', ''),
            'time_str': _t.strftime('%Y-%m-%d %H:%M') if hasattr(_t, 'strftime') else '',
        })
    # 最新公告（当前生效的更新日志）
    latest_update = get_effective_update_log()
    update_excerpt = ''
    if latest_update:
        _content = (latest_update.get('content') or '').strip()
        update_excerpt = _content[:140] + ('…' if len(_content) > 140 else '')
    blocked_popup_items = []
    for _bk, _bt in (admin_popup_blocked.get(login_kaohao) or {}).items():
        blocked_popup_items.append({'key': _bk, 'title': blocked_popup_title(_bk, _bt)})
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>个人中心 - 每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        * {
            box-sizing: border-box;
            -webkit-tap-highlight-color: transparent;
        }
        body {
            min-height: 100vh;
            position: relative;
            font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: linear-gradient(-45deg, #f0f4f8, #e6f0ff, #d4e4ff, #f0f4f8);
            background-size: 400% 400%;
            animation: gradientBG 10s ease infinite;
            padding: 70px 16px 50px;
        }
        @keyframes gradientBG {
            0% { background-position: 0% 50%; }
            50% { background-position: 100% 50%; }
            100% { background-position: 0% 50%; }
        }
        .back-arrow {
            position: absolute;
            top: 20px;
            left: 20px;
            font-size: 28px;
            color: #1a3b8c;
            cursor: pointer;
            padding: 6px 12px;
            border-radius: 8px;
            transition: 0.2s;
            text-decoration: none;
            touch-action: manipulation;
        }
        .back-arrow:active {
            background: rgba(26,59,140,0.15);
        }
        .pc-wrap {
            max-width: 980px;
            margin: 0 auto;
            display: flex;
            flex-direction: column;
            gap: 18px;
        }
        .pc-card {
            background: #fff;
            border-radius: 18px;
            padding: 24px 26px;
            box-shadow: 0 8px 24px rgba(0,0,0,0.08);
        }
        .pc-hero {
            display: flex;
            align-items: center;
            gap: 20px;
            flex-wrap: wrap;
        }
        .pc-avatar {
            width: 72px;
            height: 72px;
            border-radius: 50%;
            background: linear-gradient(135deg, #1a3b8c, #3b6fd4);
            color: #fff;
            font-size: 32px;
            font-weight: bold;
            display: flex;
            align-items: center;
            justify-content: center;
            flex-shrink: 0;
            box-shadow: 0 6px 16px rgba(26,59,140,0.3);
        }
        .pc-hero-info {
            flex: 1;
            min-width: 200px;
        }
        .pc-name {
            font-size: 26px;
            font-weight: bold;
            color: #1a3b8c;
            word-break: break-all;
            display: flex;
            align-items: center;
            gap: 8px;
            flex-wrap: wrap;
        }
        .pc-tag {
            font-size: 12px;
            font-weight: 500;
            padding: 3px 10px;
            border-radius: 999px;
            white-space: nowrap;
        }
        .pc-tag-teacher { background: #fdebd0; color: #b9770e; }
        .pc-tag-public { background: #e8f0fe; color: #1a3b8c; }
        .pc-tag-perm { background: #1a3b8c; color: #fff; }
        .pc-sub {
            font-size: 14px;
            color: #666;
            margin-top: 6px;
            line-height: 1.6;
            word-break: break-all;
        }
        .pc-stats {
            display: flex;
            gap: 12px;
            flex-wrap: wrap;
            width: 100%;
            margin-top: 4px;
        }
        .pc-stat {
            flex: 1;
            min-width: 120px;
            background: #f4f7fc;
            border-radius: 12px;
            padding: 12px 14px;
            border: 1px solid #e4ebf7;
        }
        .pc-stat-label { font-size: 12px; color: #7a869a; }
        .pc-stat-value { font-size: 17px; font-weight: bold; color: #1a3b8c; margin-top: 4px; }
        .pc-title {
            font-size: 18px;
            font-weight: bold;
            color: #1a3b8c;
            margin-bottom: 14px;
            display: flex;
            align-items: center;
            gap: 8px;
        }
        .pc-title::before {
            content: '';
            width: 4px;
            height: 18px;
            border-radius: 2px;
            background: #1a3b8c;
            display: inline-block;
        }
        .pc-ui-row {
            padding: 14px 0 2px;
            border-top: 1px solid rgba(26,59,140,0.08);
        }
        .pc-ui-btns { display: flex; gap: 10px; margin-top: 10px; flex-wrap: wrap; }
        .pc-ui-btn {
            flex: 1; min-width: 120px;
            padding: 10px 14px;
            border-radius: 12px;
            border: 1px solid rgba(26,59,140,0.12);
            background: rgba(255,255,255,0.9);
            color: #46577d;
            font-size: 13.5px; font-weight: 700;
            font-family: inherit;
            cursor: pointer;
            transition: 0.18s;
        }
        .pc-ui-btn:hover { border-color: #3b82f6; color: #1a3b8c; }
        .pc-ui-btn.active {
            background: linear-gradient(125deg, #1e3a8a, #3b82f6);
            color: #fff; border-color: transparent;
            box-shadow: 0 6px 16px rgba(37,99,235,0.22);
        }
        .pc-row {
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 14px;
            padding: 13px 0;
            border-bottom: 1px solid #eee;
        }
        .pc-row:first-of-type { padding-top: 0; }
        .pc-row:last-child { border-bottom: none; padding-bottom: 0; }
        .pc-row-label { font-size: 16px; color: #333; font-weight: 500; }
        .pc-row-desc { font-size: 13px; color: #888; margin-top: 2px; }
        .switch {
            position: relative;
            width: 50px;
            height: 28px;
            flex-shrink: 0;
        }
        .switch input {
            opacity: 0;
            width: 0;
            height: 0;
        }
        .slider {
            position: absolute;
            cursor: pointer;
            top: 0;
            left: 0;
            right: 0;
            bottom: 0;
            background-color: #ccc;
            transition: .3s;
            border-radius: 28px;
        }
        .slider:before {
            position: absolute;
            content: "";
            height: 22px;
            width: 22px;
            left: 3px;
            bottom: 3px;
            background-color: white;
            transition: .3s;
            border-radius: 50%;
            box-shadow: 0 2px 4px rgba(0,0,0,0.2);
        }
        .switch input:checked + .slider {
            background-color: #1a3b8c;
        }
        .switch input:checked + .slider:before {
            transform: translateX(22px);
        }
        .pc-grid {
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
            gap: 12px;
        }
        .pc-tile {
            display: flex;
            flex-direction: column;
            gap: 4px;
            padding: 14px 16px;
            border-radius: 12px;
            background: #f4f7fc;
            border: 1px solid #e4ebf7;
            color: #1a3b8c;
            transition: 0.2s;
            cursor: pointer;
            touch-action: manipulation;
        }
        a.pc-tile,
        a.pc-tile:visited,
        a.pc-tile:hover {
            text-decoration: none !important;
        }
        .pc-tile:hover {
            transform: translateY(-2px);
            box-shadow: 0 6px 16px rgba(26,59,140,0.12);
            border-color: #c9d8f5;
        }
        .pc-tile:active { transform: scale(0.97); }
        .pc-tile-icon { font-size: 22px; }
        .pc-tile-label { font-size: 15px; font-weight: bold; color: #1a3b8c; }
        .pc-tile-desc { font-size: 12px; color: #7a869a; }
        .pc-feed-list { display: flex; flex-direction: column; gap: 10px; }
        .pc-feed-item {
            background: #f4f7fc;
            border: 1px solid #e4ebf7;
            border-radius: 10px;
            padding: 10px 14px;
        }
        .pc-feed-content { font-size: 15px; color: #333; word-break: break-word; line-height: 1.5; }
        .pc-feed-time { font-size: 12px; color: #8a94a6; margin-top: 4px; }
        .pc-empty { font-size: 14px; color: #8a94a6; padding: 8px 0; }
        .pc-link-btn {
            display: inline-block;
            margin-top: 12px;
            padding: 9px 20px;
            border-radius: 10px;
            background: #1a3b8c;
            color: #fff;
            font-size: 14px;
            text-decoration: none;
            cursor: pointer;
            border: none;
            touch-action: manipulation;
        }
        .pc-link-btn:hover { color: #fff; text-decoration: none; }
        .pc-link-btn:active { transform: scale(0.97); }
        .pc-update-ver { font-size: 16px; font-weight: bold; color: #1a3b8c; }
        .pc-update-time { font-size: 12px; color: #8a94a6; margin-left: 8px; }
        .pc-update-content {
            font-size: 14px;
            color: #555;
            margin-top: 8px;
            line-height: 1.7;
            white-space: pre-line;
            word-break: break-word;
        }
        .pc-update-img {
            max-width: 100%;
            max-height: 200px;
            margin-top: 8px;
            border-radius: 10px;
            display: block;
            object-fit: contain;
            background: #f3f6fc;
            pointer-events: none;
            user-select: none;
            -webkit-user-select: none;
        }
        .pc-logout-form { margin: 0; }
        .pc-logout {
            width: 100%;
            height: 50px;
            border: none;
            border-radius: 14px;
            background: #e74c3c;
            color: #fff;
            font-size: 17px;
            font-weight: bold;
            cursor: pointer;
            box-shadow: 0 6px 16px rgba(231,76,60,0.25);
            touch-action: manipulation;
        }
        .pc-logout:active { transform: scale(0.98); }
        @media (max-width: 600px) {
            body { padding: 60px 12px 40px; }
            .pc-card { padding: 18px 16px; border-radius: 14px; }
            .pc-hero { gap: 14px; }
            .pc-avatar { width: 58px; height: 58px; font-size: 26px; }
            .pc-name { font-size: 21px; }
            .pc-stat { min-width: calc(50% - 6px); }
            .back-arrow { font-size: 24px; top: 10px; left: 10px; padding: 4px 10px; }
        }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
    <a href="{{ url_for('home') }}" class="back-arrow">←</a>
    <div class="pc-wrap">
        <div class="pc-card pc-hero">
            <div class="pc-avatar">{{ avatar_char }}</div>
            <div class="pc-hero-info">
                <div class="pc-name">
                    {{ login_name }}
                    {% if is_teacher %}<span class="pc-tag pc-tag-teacher">老师</span>{% endif %}
                    {% if is_public %}<span class="pc-tag pc-tag-public">公共账号</span>{% endif %}
                    {% if perm_active %}<span class="pc-tag pc-tag-perm">{{ perm_name }}</span>{% endif %}
                </div>
                <div class="pc-sub">登录账号：{{ account_text }}{% if perm_active and perm_desc %} · {{ perm_desc }}{% endif %}</div>
            </div>
            <div class="pc-stats">
                <div class="pc-stat">
                    <div class="pc-stat-label">档案状态</div>
                    <div class="pc-stat-value">{% if is_public %}公共账号{% elif is_hidden %}🔒 已隐藏{% else %}👀 公开{% endif %}</div>
                </div>
                <div class="pc-stat">
                    <div class="pc-stat-label">界面主题</div>
                    <div class="pc-stat-value">{{ '🌙 深色' if dark_mode else '☀️ 浅色' }}</div>
                </div>
                <div class="pc-stat">
                    <div class="pc-stat-label">权限等级</div>
                    <div class="pc-stat-value">{{ perm_name if perm_active else '普通用户' }}</div>
                </div>
                <div class="pc-stat">
                    <div class="pc-stat-label">我的反馈</div>
                    <div class="pc-stat-value">{{ (my_feedback_total ~ ' 条') if has_feedback_access else '—' }}</div>
                </div>
            </div>
        </div>

        <div class="pc-card">
            <div class="pc-title">偏好设置</div>
            <form action="{{ url_for('do_settings') }}" method="post">
                <input type="hidden" name="back" value="user">
                {% if not is_public %}
                <div class="pc-row">
                    <div>
                        <div class="pc-row-label">师生档案</div>
                        <div class="pc-row-desc">{{ '当前已隐藏，其他同学看不到你的档案' if is_hidden else '当前公开，其他同学可以查看你的档案' }}</div>
                    </div>
                    <label class="switch">
                        <input type="checkbox" name="privacy" {% if is_hidden %}checked{% endif %} onchange="this.form.submit()">
                        <span class="slider"></span>
                    </label>
                </div>
                {% endif %}
                <div class="pc-row">
                    <div>
                        <div class="pc-row-label">深色模式</div>
                        <div class="pc-row-desc">{{ '🌙 已开启深色主题' if dark_mode else '☀️ 当前为浅色主题' }}</div>
                    </div>
                    <label class="switch">
                        <input type="checkbox" name="dark_mode" {% if dark_mode %}checked{% endif %} onchange="this.form.submit()">
                        <span class="slider"></span>
                    </label>
                </div>
            </form>
            <div class="pc-ui-row">
                <div class="pc-row-label">界面版本</div>
                <div class="pc-row-desc">新版：全站统一现代视觉；旧版：恢复原有经典界面</div>
                <form action="{{ url_for('user_ui_version') }}" method="post" class="pc-ui-btns">
                    <button type="submit" name="version" value="new" class="pc-ui-btn {{ 'active' if ui_version == 'new' else '' }}">✨ 新版界面{% if ui_version == 'new' %}（当前）{% endif %}</button>
                    <button type="submit" name="version" value="old" class="pc-ui-btn {{ 'active' if ui_version == 'old' else '' }}">📄 旧版界面{% if ui_version == 'old' %}（当前）{% endif %}</button>
                </form>
            </div>
        </div>

        <div class="pc-card">
            <div class="pc-title">快捷功能</div>
            <div class="pc-grid">
                {% if not is_public %}
                <a class="pc-tile" href="{{ url_for('change_pwd') }}">
                    <span class="pc-tile-icon">🔑</span>
                    <span class="pc-tile-label">修改密码</span>
                    <span class="pc-tile-desc">更换登录密码</span>
                </a>
                {% endif %}
                <a class="pc-tile" href="{{ url_for('settings') }}">
                    <span class="pc-tile-icon">⚙️</span>
                    <span class="pc-tile-label">设置</span>
                    <span class="pc-tile-desc">隐私与深色模式</span>
                </a>
                <a class="pc-tile" href="{{ url_for('changelog') }}">
                    <span class="pc-tile-icon">📢</span>
                    <span class="pc-tile-label">更新日志</span>
                    <span class="pc-tile-desc">查看网站更新记录</span>
                </a>
                <a class="pc-tile" href="{{ url_for('more') }}">
                    <span class="pc-tile-icon">🧩</span>
                    <span class="pc-tile-label">更多功能</span>
                    <span class="pc-tile-desc">全部功能入口</span>
                </a>
                {% if has_feedback_access %}
                <a class="pc-tile" href="{{ url_for('upload_page', mode='feedback') }}">
                    <span class="pc-tile-icon">📝</span>
                    <span class="pc-tile-label">意见反馈</span>
                    <span class="pc-tile-desc">提交你的建议</span>
                </a>
                {% endif %}
                <a class="pc-tile" href="{{ url_for('home') }}">
                    <span class="pc-tile-icon">🏠</span>
                    <span class="pc-tile-label">返回首页</span>
                    <span class="pc-tile-desc">回到主页</span>
                </a>
            </div>
        </div>

        {% if latest_update %}
        <div class="pc-card">
            <div class="pc-title">最新公告</div>
            <div>
                <span class="pc-update-ver">{{ latest_update.version or (latest_update.title or '更新日志') }}</span>
                {% if latest_update.time %}<span class="pc-update-time">{{ latest_update.time }}</span>{% endif %}
            </div>
            {% if latest_update.version and latest_update.title and latest_update.title != latest_update.version %}
            <div class="pc-sub" style="margin-top: 4px;">{{ latest_update.title }}</div>
            {% endif %}
            {% if latest_update.get('image') %}
            <img class="pc-update-img no-zoom" src="{{ latest_update.get('image') }}" alt="" draggable="false" onerror="this.style.display='none'">
            {% endif %}
            {% if update_excerpt %}
            <div class="pc-update-content">{{ update_excerpt }}</div>
            {% endif %}
            <a class="pc-link-btn" href="{{ url_for('changelog') }}">查看完整更新日志</a>
        </div>
        {% endif %}

        {% if has_feedback_access %}
        <div class="pc-card">
            <div class="pc-title">我的反馈</div>
            {% if my_feedback %}
            <div class="pc-feed-list">
                {% for f in my_feedback %}
                <div class="pc-feed-item">
                    <div class="pc-feed-content">{{ f.content }}</div>
                    {% if f.time_str %}<div class="pc-feed-time">{{ f.time_str }}</div>{% endif %}
                </div>
                {% endfor %}
            </div>
            {% if my_feedback_total > my_feedback|length %}
            <div class="pc-empty">仅显示最近 {{ my_feedback|length }} 条，共 {{ my_feedback_total }} 条</div>
            {% endif %}
            {% else %}
            <div class="pc-empty">你还没有提交过反馈</div>
            {% endif %}
            <a class="pc-link-btn" href="{{ url_for('upload_page', mode='feedback') }}">去提交反馈</a>
        </div>
        {% endif %}

        <div class="pc-card" id="pc-popups">
            <div class="pc-title">弹窗设置</div>
            <div class="pc-row-desc" style="margin-bottom:10px;">以下弹窗已被你设为「以后不再弹出」，可以在这里重新启用：</div>
            {% if blocked_popups %}
            <div class="pc-feed-list">
                {% for b in blocked_popups %}
                <div class="pc-feed-item" style="display:flex;align-items:center;justify-content:space-between;gap:10px;">
                    <div class="pc-feed-content">{{ b.title }}</div>
                    <form method="post" action="{{ url_for('user_popup_unblock') }}" style="margin:0;flex-shrink:0;">
                        <input type="hidden" name="key" value="{{ b.key }}">
                        <button type="submit" class="pc-link-btn" style="margin-top:0;padding:6px 14px;font-size:13px;">启用</button>
                    </form>
                </div>
                {% endfor %}
            </div>
            {% else %}
            <div class="pc-empty">暂无被禁止弹出的弹窗</div>
            {% endif %}
        </div>

        <form class="pc-logout-form" action="{{ url_for('logout') }}" method="get" data-confirm="确定要退出登录吗？">
            <button type="submit" class="pc-logout">退出登录</button>
        </form>
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, login_name=login_name, is_hidden=is_hidden, is_public=is_public, is_teacher=is_teacher, dark_mode_css=dark_mode_css, dark_mode=dark_mode, perm_active=perm_active, perm_name=perm_name, perm_desc=perm_desc, avatar_char=avatar_char, account_text=account_text, has_feedback_access=has_feedback_access, my_feedback=my_feedback, my_feedback_total=my_feedback_total, latest_update=latest_update, update_excerpt=update_excerpt, blocked_popups=blocked_popup_items, ui_version=ui_version)

@app.route('/user/ui_version', methods=['POST'])
@login_required
def user_ui_version():
    """个人中心切换全站新版 / 旧版界面。"""
    login_kaohao = session.get('login_kaohao', '')
    ver = 'old' if (request.form.get('version') or '').strip() == 'old' else 'new'
    ui_version_pref[login_kaohao] = ver
    append_state_event('ui_version', kaohao=login_kaohao, version=ver)
    return redirect(url_for('user'))


# ====================== 更新日志页面（V2.5.4-beta.2） ======================
@app.route('/update_log')
@login_required
def changelog():
    login_kaohao = session.get('login_kaohao', '')
    perm = current_permission()
    is_manager = perm >= 5
    latest = get_effective_update_log()
    history = sorted(update_logs, key=lambda x: x.get('id', 0), reverse=True)
    msg_map = {
        'added': '已保存新的更新日志',
        'edited': '已修改更新日志',
        'deleted': '已删除该条更新日志',
        'cleared': '已清空手动写入的更新日志',
        'toggled_on': '已开始读取 GitHub 上的更新日志',
        'toggled_off': '已停止读取 GitHub 上的更新日志',
        'refreshed': '已刷新 GitHub 最新发布',
        'refreshed_stale': '刷新失败，当前显示的是上次缓存的内容',
        'refreshed_fail': '读取 GitHub 最新发布失败，请稍后重试',
        'imported': '已把 GitHub 最新发布导入为手动更新日志',
        'import_fail': '导入失败：没有读取到 GitHub 最新发布',
        'invalid': '请填写更新内容后再保存',
        'image_too_big': '图片过大：单张图片不能超过 1MB',
        'image_invalid': '图片格式不支持或文件损坏（支持 jpg/png/gif/webp/bmp）',
        'image_save_fail': '图片保存失败，请稍后重试',
    }
    msg_code = request.args.get('msg', '')
    msg_text = msg_map.get(msg_code, '')
    msg_type = 'err' if msg_code in ('refreshed_fail', 'refreshed_stale', 'import_fail', 'invalid', 'image_too_big', 'image_invalid', 'image_save_fail') else 'ok'
    dark_mode = get_user_dark_mode(login_kaohao)
    dark_mode_css = get_dark_mode_css(dark_mode)
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>更新日志 - 每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        * { -webkit-tap-highlight-color: transparent; }
        body {
            min-height: 100vh;
            font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: linear-gradient(-45deg, #f0f4f8, #e6f0ff, #d4e4ff, #f0f4f8);
            background-size: 400% 400%;
            animation: gradientBG 10s ease infinite;
            padding: 70px 15px 40px;
        }
        @keyframes gradientBG {
            0% { background-position: 0% 50%; }
            50% { background-position: 100% 50%; }
            100% { background-position: 0% 50%; }
        }
        .back-arrow {
            position: absolute;
            top: 20px;
            left: 20px;
            font-size: 28px;
            color: #1a3b8c;
            cursor: pointer;
            padding: 6px 12px;
            border-radius: 8px;
            text-decoration: none;
            touch-action: manipulation;
        }
        .back-arrow:active { background: rgba(26,59,140,0.15); }
        .cl-wrap { max-width: 760px; margin: 0 auto; }
        .cl-card {
            background: #fff;
            border-radius: 16px;
            padding: 26px 22px;
            box-shadow: 0 10px 36px rgba(0,0,0,0.1);
        }
        .cl-title { font-size: 26px; color: #1a3b8c; margin: 0 0 16px; text-align: center; font-weight: 700; }
        .cl-msg { background: #e8f4ea; color: #1e6b33; border-radius: 8px; padding: 10px 14px; font-size: 14px; margin-bottom: 14px; text-align: center; }
        .cl-latest { border: 1px solid #dbe6ff; background: #f7faff; border-radius: 12px; padding: 16px 16px 14px; margin-bottom: 18px; }
        .cl-latest-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 8px; }
        .cl-latest-tag { font-size: 12px; font-weight: 700; color: #1a3b8c; background: #eef2ff; padding: 3px 10px; border-radius: 999px; }
        .cl-source { font-size: 12px; color: #6b7280; }
        .cl-latest h2 { font-size: 19px; color: #1a3b8c; margin: 0 0 4px; word-break: break-all; }
        .cl-sub { font-size: 12px; color: #6b7280; margin-bottom: 10px; }
        .cl-content { font-size: 14px; color: #333; line-height: 1.8; white-space: pre-wrap; word-break: break-word; }
        .cl-content.small { font-size: 13px; color: #444; margin-top: 6px; }
        .cl-img-wrap { margin: 8px 0 4px; }
        .cl-img { max-width: 100%; max-height: 360px; border-radius: 10px; display: block; object-fit: contain; background: #f3f6fc; pointer-events: none; user-select: none; -webkit-user-select: none; }
        .cl-form input[type="checkbox"] { width: auto; padding: 0; }
        .cl-form label.cl-check { flex-direction: row; align-items: center; gap: 6px; font-weight: 400; }
        .cl-form-preview { max-width: 220px; max-height: 160px; border-radius: 8px; display: block; object-fit: contain; background: #f3f6fc; }
        .cl-empty { background: #f5f5f5; color: #777; border-radius: 10px; padding: 18px; text-align: center; font-size: 14px; margin-bottom: 16px; }
        .cl-admin { background: #fffaf0; border: 1px solid #ffe0b2; border-radius: 12px; padding: 14px 14px 12px; margin-bottom: 18px; }
        .cl-admin-head { font-size: 15px; font-weight: 700; color: #b45309; margin-bottom: 10px; }
        .cl-admin-head span { font-size: 12px; font-weight: 400; color: #9a7b5a; }
        .cl-admin-row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; font-size: 13px; color: #555; margin-bottom: 10px; }
        .cl-admin-row b.on { color: #1e8e3e; }
        .cl-admin-row b.off { color: #c0392b; }
        .cl-btn { border: none; border-radius: 8px; padding: 8px 14px; background: #1a3b8c; color: #fff; font-size: 13px; cursor: pointer; text-decoration: none; display: inline-block; touch-action: manipulation; }
        .cl-btn.ghost { background: #eef2ff; color: #1a3b8c; }
        .cl-btn.danger { background: #e74c3c; }
        .cl-btn.small { padding: 6px 11px; font-size: 12px; }
        .cl-btn:active { transform: scale(0.96); }
        details.cl-add, details.cl-edit { margin-top: 10px; }
        details.cl-add summary, details.cl-edit summary { cursor: pointer; color: #1a3b8c; font-size: 14px; font-weight: 600; padding: 4px 0; }
        .cl-form { display: flex; flex-direction: column; gap: 10px; margin-top: 8px; }
        .cl-form .row2 { display: flex; gap: 10px; flex-wrap: wrap; }
        .cl-form .row2 label { flex: 1; min-width: 180px; }
        .cl-form label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; color: #555; }
        .cl-form input, .cl-form textarea { border: 1px solid #cfd8e8; border-radius: 8px; padding: 9px 10px; font-size: 14px; font-family: inherit; outline: none; background: #fff; color: #222; width: 100%; box-sizing: border-box; }
        .cl-form input:focus, .cl-form textarea:focus { border-color: #1a3b8c; box-shadow: 0 0 0 2px rgba(26,59,140,0.12); }
        .cl-history h3 { font-size: 15px; color: #333; margin: 0 0 8px; }
        .cl-item { border: 1px solid #e5e9f2; border-radius: 10px; padding: 12px 14px; margin-bottom: 10px; background: #fbfcff; }
        .cl-item-head { display: flex; justify-content: space-between; gap: 8px; flex-wrap: wrap; font-size: 14px; color: #1a3b8c; }
        .cl-item-head span { font-size: 12px; color: #888; font-weight: 400; }
        .cl-item-actions { display: flex; gap: 8px; margin-top: 8px; flex-wrap: wrap; align-items: flex-start; }
        .cl-inline { display: inline; margin: 0; }
        @media (max-width: 520px) {
            body { padding: 64px 10px 30px; }
            .cl-card { padding: 20px 14px; }
            .cl-title { font-size: 22px; }
            .cl-item-head { flex-direction: column; gap: 2px; }
        }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
    <a href="{{ url_for('home') }}" class="back-arrow">←</a>
    <div class="cl-wrap">
        <div class="cl-card">
            <h1 class="cl-title">更新日志</h1>
            {% if msg_text %}<div data-ui-toast="{{ msg_type }}" hidden>{{ msg_text }}</div>{% endif %}

            {% if latest %}
            <div class="cl-latest">
                <div class="cl-latest-head">
                    <span class="cl-latest-tag">最近一次更新提示</span>
                    <span class="cl-source">{{ '手动写入' if latest.source == 'manual' else 'GitHub 最新发布' }}</span>
                </div>
                <h2>{% if latest.version %}发现新版本 {{ latest.version }}{% else %}{{ latest.title or '更新提示' }}{% endif %}</h2>
                {% if latest.version and (latest.title or latest.time) %}
                <div class="cl-sub">{{ latest.title }}{% if latest.time %} · {{ latest.time }}{% endif %}</div>
                {% elif latest.time %}
                <div class="cl-sub">{{ latest.time }}</div>
                {% endif %}
                {% if latest.get('image') %}
                <div class="cl-img-wrap"><img class="cl-img no-zoom" src="{{ latest.get('image') }}" alt="" draggable="false" onerror="this.parentNode.style.display='none'"></div>
                {% endif %}
                <div class="cl-content">{{ latest.content or '暂无详细更新说明' }}</div>
                {% if latest.source == 'github' and latest.url %}
                <div style="margin-top:10px;"><a class="cl-btn ghost small" href="{{ latest.url }}" target="_blank" rel="noopener">在 GitHub 查看本次发布 →</a></div>
                {% endif %}
            </div>
            {% else %}
            <div class="cl-empty">暂无更新日志{% if not update_github_enabled %}（GitHub 自动读取已停止，且没有手动写入的日志）{% endif %}</div>
            {% endif %}

            {% if is_manager %}
            <div class="cl-admin">
                <div class="cl-admin-head">管理操作 <span>（仅五、六权限可见）</span></div>
                <div class="cl-admin-row">
                    <span>GitHub 自动读取：<b class="{{ 'on' if update_github_enabled else 'off' }}">{{ '已开启' if update_github_enabled else '已停止' }}</b></span>
                    <form class="cl-inline" method="post" action="{{ url_for('changelog_action') }}">
                        <input type="hidden" name="act" value="toggle_github">
                        <button type="submit" class="cl-btn small">{{ '停止读取 GitHub' if update_github_enabled else '开始读取 GitHub' }}</button>
                    </form>
                    <form class="cl-inline" method="post" action="{{ url_for('changelog_action') }}">
                        <input type="hidden" name="act" value="refresh_github">
                        <button type="submit" class="cl-btn ghost small">刷新 GitHub 最新发布</button>
                    </form>
                    <form class="cl-inline" method="post" action="{{ url_for('changelog_action') }}">
                        <input type="hidden" name="act" value="import_github">
                        <button type="submit" class="cl-btn ghost small">导入 GitHub 最新为手动日志</button>
                    </form>
                </div>
                <details class="cl-add" {% if not update_logs %}open{% endif %}>
                    <summary>＋ 增加更新日志</summary>
                    <form class="cl-form" method="post" action="{{ url_for('changelog_action') }}" enctype="multipart/form-data">
                        <input type="hidden" name="act" value="add">
                        <div class="row2">
                            <label>版本号（如 v2.5.4-beta.2）<input type="text" name="version" placeholder="v2.5.4-beta.2"></label>
                            <label>标题（可选）<input type="text" name="title" placeholder="每周新闻 V2.5.4-beta.2 更新提示"></label>
                        </div>
                        <label>更新内容（支持换行）<textarea name="content" rows="6" required placeholder="写入最近一次更新提示的内容…"></textarea></label>
                        <label>更新日志图片（可选，最大 1MB，支持 jpg/png/gif/webp/bmp）<input type="file" name="image_file" accept="image/*"></label>
                        <div><button type="submit" class="cl-btn">保存更新日志</button></div>
                    </form>
                </details>
            </div>
            {% endif %}

            {% if history %}
            <div class="cl-history">
                <h3>手动写入的更新日志（{{ history|length }} 条，新的在前）</h3>
                {% for e in history %}
                <div class="cl-item">
                    <div class="cl-item-head">
                        <b>{{ e.title or ('更新日志 ' ~ e.version) }}</b>
                        <span>{% if e.version %}{{ e.version }} · {% endif %}{{ e.time }}{% if e.author %} · {{ e.author }}{% endif %}</span>
                    </div>
                    {% if e.get('image') %}
                    <div class="cl-img-wrap"><img class="cl-img no-zoom" src="{{ e.get('image') }}" alt="" draggable="false" onerror="this.parentNode.style.display='none'"></div>
                    {% endif %}
                    <div class="cl-content small">{{ e.content }}</div>
                    {% if is_manager %}
                    <div class="cl-item-actions">
                        <details class="cl-edit">
                            <summary>修改这条</summary>
                            <form class="cl-form" method="post" action="{{ url_for('changelog_action') }}" enctype="multipart/form-data">
                                <input type="hidden" name="act" value="edit">
                                <input type="hidden" name="id" value="{{ e.id }}">
                                <div class="row2">
                                    <label>版本号<input type="text" name="version" value="{{ e.version }}"></label>
                                    <label>标题<input type="text" name="title" value="{{ e.title }}"></label>
                                </div>
                                <label>更新内容<textarea name="content" rows="6" required>{{ e.content }}</textarea></label>
                                <label>更新日志图片（可选，最大 1MB，支持 jpg/png/gif/webp/bmp）<input type="file" name="image_file" accept="image/*"></label>
                                {% if e.get('image') %}
                                <label class="cl-check"><input type="checkbox" name="remove_image" value="1"> 删除当前图片</label>
                                <img class="cl-form-preview no-zoom" src="{{ e.get('image') }}" alt="" onerror="this.style.display='none'">
                                {% endif %}
                                <div><button type="submit" class="cl-btn small">保存修改</button></div>
                            </form>
                        </details>
                        <form class="cl-inline" method="post" action="{{ url_for('changelog_action') }}" data-confirm="确定删除这条更新日志吗？">
                            <input type="hidden" name="act" value="delete">
                            <input type="hidden" name="id" value="{{ e.id }}">
                            <button type="submit" class="cl-btn danger small">删除</button>
                        </form>
                    </div>
                    {% endif %}
                </div>
                {% endfor %}
                {% if is_manager %}
                <form class="cl-inline" method="post" action="{{ url_for('changelog_action') }}" data-confirm="确定清空所有手动写入的更新日志吗？">
                    <input type="hidden" name="act" value="clear">
                    <button type="submit" class="cl-btn danger small">清空全部手动日志</button>
                </form>
                {% endif %}
            </div>
            {% endif %}
        </div>
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, is_manager=is_manager, latest=latest,
       history=history, update_github_enabled=update_github_enabled, msg_text=msg_text, msg_type=msg_type,
       dark_mode_css=dark_mode_css)


@app.route('/update_log/action', methods=['POST'])
def changelog_action():
    if 'logged_in' not in session:
        return redirect(url_for('login_page'))
    if current_permission() < 5:
        return render_no_perm()
    global next_update_log_id, update_github_enabled
    act = (request.form.get('act') or '').strip()
    msg = 'invalid'
    if act == 'add':
        version = (request.form.get('version') or '').strip()
        title = (request.form.get('title') or '').strip()
        content = (request.form.get('content') or '').strip()
        image, img_err = save_benditupian_image(request.files.get('image_file'))
        if img_err:
            msg = img_err
        elif content:
            if not title:
                title = ('更新日志 ' + version).strip() if version else '更新日志'
            uid = next_update_log_id
            next_update_log_id += 1
            entry = {
                'id': uid, 'version': version, 'title': title, 'content': content, 'image': image,
                'time': datetime.now().strftime('%Y-%m-%d %H:%M'),
                'author': session.get('login_name', ''),
            }
            update_logs.append(entry)
            append_state_event('update_add', **entry)
            msg = 'added'
    elif act == 'edit':
        try:
            uid = int(request.form.get('id', '0'))
        except (TypeError, ValueError):
            uid = 0
        target = next((x for x in update_logs if x.get('id') == uid), None)
        version = (request.form.get('version') or '').strip()
        title = (request.form.get('title') or '').strip()
        content = (request.form.get('content') or '').strip()
        new_image, img_err = save_benditupian_image(request.files.get('image_file'))
        if img_err:
            msg = img_err
        elif target is not None and content:
            if not title:
                title = ('更新日志 ' + version).strip() if version else '更新日志'
            old_image = target.get('image', '')
            if new_image:
                image = new_image
            elif request.form.get('remove_image'):
                image = ''
            else:
                image = clamp_popup_image(old_image)
            target['version'] = version
            target['title'] = title
            target['content'] = content
            target['image'] = image
            append_state_event('update_edit', id=uid, version=version, title=title, content=content, image=image)
            if image != old_image:
                remove_benditupian_image(old_image)
            msg = 'edited'
    elif act == 'delete':
        try:
            uid = int(request.form.get('id', '0'))
        except (TypeError, ValueError):
            uid = 0
        target = next((x for x in update_logs if x.get('id') == uid), None)
        old_image = target.get('image', '') if target else ''
        update_logs[:] = [x for x in update_logs if x.get('id') != uid]
        append_state_event('update_del', id=uid)
        remove_benditupian_image(old_image)
        msg = 'deleted'
    elif act == 'clear':
        for _item in list(update_logs):
            remove_benditupian_image(_item.get('image', ''))
        update_logs[:] = []
        append_state_event('update_clear')
        msg = 'cleared'
    elif act == 'toggle_github':
        update_github_enabled = not update_github_enabled
        append_state_event('update_cfg', github_enabled=update_github_enabled)
        msg = 'toggled_on' if update_github_enabled else 'toggled_off'
    elif act == 'refresh_github':
        gh, err = fetch_github_latest_release(force=True)
        if gh and not err:
            msg = 'refreshed'
        elif gh:
            msg = 'refreshed_stale'
        else:
            msg = 'refreshed_fail'
    elif act == 'import_github':
        gh, err = fetch_github_latest_release(force=False)
        if not gh:
            msg = 'import_fail'
        else:
            version = str(gh.get('version') or '').strip()
            title = str(gh.get('title') or '').strip() or (('更新日志 ' + version).strip() if version else '更新日志')
            content = clean_update_content(gh.get('content') or '') or '（GitHub 该版本暂无更新说明）'
            uid = next_update_log_id
            next_update_log_id += 1
            entry = {
                'id': uid, 'version': version, 'title': title, 'content': content, 'image': '',
                'time': datetime.now().strftime('%Y-%m-%d %H:%M'),
                'author': session.get('login_name', ''),
            }
            update_logs.append(entry)
            append_state_event('update_add', **entry)
            msg = 'imported'
    return redirect(url_for('changelog', msg=msg))


# ====================== 文件上传/反馈页面 ======================
@app.route('/upload')
@login_required
@require_perm(3)
def upload_page():
    login_kaohao = session.get('login_kaohao', '')
    login_name = session.get('login_name', '')
    mode = 'feedback' if request.args.get('mode') == 'feedback' else 'upload'
    now = datetime.now()
    is_admin = can_access_admin()
    
    feed_html = ""
    if feedback_list:
        for item in feedback_list:
            uname = item['name']
            content = item['content']
            create_time = item['time']
            fid = item['id']
            delta = (now - create_time).total_seconds()
            if is_admin or (uname == login_name and delta < 120):
                del_btn = (
                    f'<form action="/del_feed/{fid}" method="post" style="display:inline" '
                    f'data-confirm="确定删除该反馈吗？">'
                    f'<button type="submit" class="btn btn-danger btn-sm ms-2">删除</button></form>'
                )
            else:
                del_btn = ""
            feed_html += f'''
            <div class="card mb-2">
                <div class="card-body d-flex align-items-start flex-wrap">
                    <b class="me-2">{html_escape(uname)}：</b>
                    <span class="flex-grow-1" style="word-break:break-word;">{html_escape(content)}</span>
                    {del_btn}
                </div>
            </div>
            '''
    else:
        feed_html = '<p class="text-center text-muted">暂无反馈</p>'

    files = []
    if os.path.exists(UPLOAD_FOLDER):
        for fn in sorted(os.listdir(UPLOAD_FOLDER), key=lambda x: os.path.getmtime(os.path.join(UPLOAD_FOLDER, x)), reverse=True):
            fp = os.path.join(UPLOAD_FOLDER, fn)
            if os.path.isfile(fp):
                files.append({
                    'name': fn,
                    'size': round(os.path.getsize(fp) / 1024, 1),
                    'time': datetime.fromtimestamp(os.path.getmtime(fp)).strftime('%Y-%m-%d %H:%M')
                })

    dark_mode = get_user_dark_mode(login_kaohao)
    dark_mode_css = get_dark_mode_css(dark_mode)

    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        * { -webkit-tap-highlight-color: transparent; }
        body {
            min-height: 100vh;
            padding: 30px 15px;
            position: relative;
            font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: linear-gradient(-45deg, #f0f4f8, #e6f0ff, #d4e4ff, #f0f4f8);
            background-size: 400% 400%;
            animation: gradientBG 10s ease infinite;
        }
        @keyframes gradientBG {
            0% { background-position: 0% 50%; }
            50% { background-position: 100% 50%; }
            100% { background-position: 0% 50%; }
        }
        .back-arrow {
            position: absolute;
            top: 20px;
            left: 20px;
            font-size: 28px;
            color: #1a3b8c;
            cursor: pointer;
            padding: 6px 12px;
            border-radius: 8px;
            transition: 0.2s;
            text-decoration: none;
            touch-action: manipulation;
        }
        .back-arrow:active { background: rgba(26,59,140,0.15); }
        .upload-card {
            max-width: 700px;
            margin: 0 auto;
            background: white;
            border-radius: 16px;
            padding: 25px 20px;
            box-shadow: 0 8px 24px rgba(0,0,0,0.08);
            margin-top: 10px;
        }
        .page-title {
            font-size: 30px;
            font-weight: bold;
            color: #1a3b8c;
            text-align: center;
            margin-bottom: 20px;
        }
        .form-control:focus {
            border-color: #1a3b8c;
            box-shadow: 0 0 0 0.2rem rgba(26,59,140,0.15);
        }
        .btn-submit {
            width: 100%;
            height: 46px;
            font-size: 17px;
            background: #1a3b8c;
            color: white;
            border: none;
            border-radius: 8px;
            cursor: pointer;
            margin: 15px 0;
            touch-action: manipulation;
        }
        .btn-submit:active { transform: scale(0.97); }
        .btn-back {
            width: 100%;
            height: 46px;
            font-size: 17px;
            background: #666;
            color: white;
            border: none;
            border-radius: 8px;
            cursor: pointer;
            touch-action: manipulation;
        }
        .btn-back:active { transform: scale(0.97); }
        .drop-zone {
            position: relative;
            min-height: 220px;
            border: 2px dashed #b8c6e6;
            border-radius: 14px;
            background: #f8fbff;
            display: flex;
            align-items: center;
            justify-content: center;
            cursor: pointer;
            transition: border-color .2s, background .2s, transform .15s;
            overflow: hidden;
        }
        .drop-zone:hover {
            border-color: #1a3b8c;
            background: #eef5ff;
        }
        .drop-zone.dragover {
            border-color: #1a3b8c;
            background: #e3efff;
            transform: scale(1.01);
        }
        .drop-input {
            position: absolute;
            inset: 0;
            width: 100%;
            height: 100%;
            opacity: 0;
            cursor: pointer;
            z-index: 2;
        }
        .drop-inner {
            text-align: center;
            padding: 24px 18px;
            pointer-events: none;
            z-index: 1;
        }
        .drop-icon {
            font-size: 44px;
            line-height: 1;
            margin-bottom: 12px;
        }
        .drop-text {
            font-size: 17px;
            color: #1a3b8c;
            font-weight: 600;
            margin-bottom: 8px;
        }
        .drop-hint {
            font-size: 13px;
            color: #777;
            line-height: 1.5;
            word-break: break-all;
        }
        .page-drop-mask {
            position: fixed;
            inset: 0;
            z-index: 9990;
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 20px;
            background: rgba(26,59,140,0.12);
            -webkit-backdrop-filter: blur(2px);
            backdrop-filter: blur(2px);
            opacity: 0;
            visibility: hidden;
            pointer-events: none;
            transition: opacity .18s ease, visibility .18s ease;
        }
        .page-drop-mask.show {
            opacity: 1;
            visibility: visible;
        }
        .page-drop-box {
            width: 100%;
            max-width: 460px;
            padding: 34px 24px;
            border: 2px dashed #1a3b8c;
            border-radius: 18px;
            background: rgba(255,255,255,0.96);
            color: #1a3b8c;
            text-align: center;
            box-shadow: 0 18px 50px rgba(26,59,140,0.2);
        }
        .page-drop-icon {
            font-size: 46px;
            line-height: 1;
            margin-bottom: 12px;
        }
        .page-drop-title {
            font-size: 19px;
            font-weight: 700;
            margin-bottom: 6px;
        }
        .page-drop-sub {
            font-size: 13px;
            color: #666;
        }
        .switch-row {
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 12px;
            margin: 18px 0 6px;
        }
        .switch {
            position: relative;
            width: 56px;
            height: 30px;
            flex-shrink: 0;
        }
        .switch input { opacity: 0; width: 0; height: 0; }
        .slider {
            position: absolute;
            cursor: pointer;
            top: 0; left: 0; right: 0; bottom: 0;
            background-color: #ccc;
            transition: .3s;
            border-radius: 30px;
        }
        .slider:before {
            position: absolute;
            content: "";
            height: 24px;
            width: 24px;
            left: 3px;
            bottom: 3px;
            background-color: white;
            transition: .3s;
            border-radius: 50%;
            box-shadow: 0 2px 4px rgba(0,0,0,0.2);
        }
        .switch input:checked + .slider { background-color: #1a3b8c; }
        .switch input:checked + .slider:before { transform: translateX(26px); }
        .switch-label { font-size: 15px; color: #333; font-weight: 500; }
        .upload-list {
            margin-top: 10px;
        }
        .upload-item {
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding: 10px 12px;
            border-bottom: 1px solid #eee;
            flex-wrap: wrap;
            gap: 8px;
        }
        .upload-item:last-child { border-bottom: none; }
        .upload-item .name {
            font-weight: 500;
            color: #333;
            word-break: break-all;
            flex: 1;
            min-width: 120px;
        }
        .upload-item .meta { font-size: 12px; color: #999; white-space: nowrap; }
        .upload-item a {
            font-size: 13px;
            text-decoration: none;
            color: #1a3b8c;
            margin-left: 10px;
        }
        .selected-files {
            margin-top: 12px;
            padding: 10px 12px;
            border: 1px solid #dbe6f7;
            border-radius: 10px;
            background: #f8fbff;
            text-align: left;
        }
        .selected-head {
            display: flex;
            align-items: center;
            justify-content: space-between;
            font-size: 13px;
            color: #1a3b8c;
        }
        .clear-btn {
            border: none;
            background: none;
            color: #c0392b;
            font-size: 13px;
            cursor: pointer;
            padding: 2px 4px;
        }
        .selected-item {
            display: flex;
            align-items: center;
            gap: 8px;
            padding: 7px 0;
            border-top: 1px dashed #e1e9f7;
            margin-top: 6px;
            font-size: 13px;
        }
        .selected-item .sel-name {
            flex: 1;
            min-width: 0;
            color: #333;
            word-break: break-all;
        }
        .selected-item .sel-size {
            color: #888;
            font-size: 12px;
            white-space: nowrap;
        }
        .sel-del {
            flex-shrink: 0;
            border: 1px solid #e3b5b5;
            background: #fff5f5;
            color: #c0392b;
            border-radius: 6px;
            padding: 3px 9px;
            font-size: 12px;
            cursor: pointer;
        }
        .sel-del:active { background: #fde8e8; }
        .toast-custom {
            position: fixed;
            top: 20px;
            left: 50%;
            transform: translateX(-50%) translateY(-80px);
            background: rgba(30, 30, 40, 0.9);
            color: #fff;
            padding: 12px 28px;
            border-radius: 30px;
            font-size: 15px;
            z-index: 99999;
            opacity: 0;
            transition: transform .35s ease, opacity .35s ease;
            pointer-events: none;
            box-shadow: 0 8px 24px rgba(0,0,0,0.2);
        }
        .toast-custom.show {
            transform: translateX(-50%) translateY(0);
            opacity: 1;
        }
        .word-count {
            text-align: right;
            color: #888;
            font-size: 13px;
            margin-top: 4px;
        }
        @media (max-width: 480px) {
            .upload-card { padding: 18px 14px; }
            .page-title { font-size: 24px; }
            .btn-submit, .btn-back { height: 42px; font-size: 15px; }
            .back-arrow { font-size: 24px; top: 12px; left: 12px; padding: 4px 10px; }
        }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
    <a href="{{ url_for('home') }}" class="back-arrow">←</a>
    <div class="upload-card">
        <div class="page-title" id="pageTitle">{{ '反馈' if mode == 'feedback' else '文件与反馈' }}</div>

        <!-- 文件与反馈区域 -->
        <div id="uploadPanel"{% if mode == 'feedback' %} style="display:none;"{% endif %}>
            <form action="{{ url_for('do_upload') }}" method="post" enctype="multipart/form-data" id="uploadForm">
                <div class="drop-zone" id="dropZone">
                    <input class="drop-input" type="file" name="files" id="fileInput" multiple>
                    <div class="drop-inner">
                        <div class="drop-icon">📂</div>
                        <div class="drop-text">点击选择文件，或将文件拖到网页任意位置（可多选）</div>
                        <div class="drop-hint" id="fileNameHint">格式不限，单个文件最大 1MB，可同时选择多个文件</div>
                    </div>
                </div>
                <div class="selected-files" id="selectedFiles" style="display:none;">
                    <div class="selected-head">
                        <span>已选择 <b id="selectedCount">0</b> 个文件</span>
                        <button type="button" class="clear-btn" id="clearSelected">清空已选</button>
                    </div>
                    <div class="selected-list" id="selectedList"></div>
                </div>
                <button class="btn-submit" type="submit">上传</button>
            </form>
            <hr>
            <h5>已上传文件</h5>
            <div class="upload-list">
                {% if files %}
                    {% for f in files %}
                    <div class="upload-item">
                        <span class="name">{{ f.name }}</span>
                        <span class="meta">{{ f.size }}KB &nbsp; {{ f.time }}</span>
                        <span>
                            <a href="{{ url_for('static', filename='wenjian/' ~ f.name) }}" target="_blank">查看</a>
                            <a href="{{ url_for('static', filename='wenjian/' ~ f.name) }}" download="{{ f.name }}">下载</a>
                        </span>
                    </div>
                    {% endfor %}
                {% else %}
                    <p class="text-muted text-center">暂无上传文件</p>
                {% endif %}
            </div>
        </div>

        <!-- 反馈区域（默认隐藏，提交/删除后保持当前模式） -->
        <div id="feedbackPanel"{% if mode != 'feedback' %} style="display:none;"{% endif %}>
            <form action="{{ url_for('do_feedback') }}" method="post">
                <textarea id="feedInput" name="feed_content" class="form-control" rows="4" placeholder="请输入反馈内容..." required maxlength="200" oninput="checkLength()"></textarea>
                <div class="word-count" id="countText">0/200</div>
                <button class="btn-submit" type="submit">提交反馈</button>
            </form>
            <hr>
            <h5>全部反馈（所有人可见）</h5>
            <div class="feed-list">
                {{ feed_html|safe }}
            </div>
        </div>

        <!-- 切换开关 -->
        <div class="switch-row">
            <span class="switch-label" id="labelLeft">文件与反馈</span>
            <label class="switch">
                <input type="checkbox" id="modeToggle" onchange="toggleMode()"{% if mode == 'feedback' %} checked{% endif %}>
                <span class="slider"></span>
            </label>
            <span class="switch-label" id="labelRight">反馈</span>
        </div>

        <button class="btn-back" onclick="location.href='{{ url_for('home') }}'">返回</button>
    </div>

    <!-- 拖拽到网页任意位置时的提示遮罩 -->
    <div class="page-drop-mask" id="pageDropMask">
        <div class="page-drop-box">
            <div class="page-drop-icon">📤</div>
            <div class="page-drop-title">松开鼠标，自动选择文件</div>
            <div class="page-drop-sub">格式不限，单个文件最大 1MB，支持多选</div>
        </div>
    </div>

    <!-- Toast -->
    <div class="toast-custom" id="toastMsg"></div>

    <script>
        function showToast(msg) {
            const t = document.getElementById('toastMsg');
            t.textContent = msg;
            t.classList.add('show');
            clearTimeout(t._timer);
            t._timer = setTimeout(() => t.classList.remove('show'), 2200);
        }
        function toggleMode() {
            const on = document.getElementById('modeToggle').checked;
            document.getElementById('uploadPanel').style.display = on ? 'none' : 'block';
            document.getElementById('feedbackPanel').style.display = on ? 'block' : 'none';
            document.getElementById('pageTitle').textContent = on ? '反馈' : '文件与反馈';
            try { history.replaceState({}, '', on ? '/upload?mode=feedback' : '/upload'); } catch (e) {}
        }

        // ===== 多文件选择、拖拽与已选文件管理 =====
        (function() {
            const dropZone = document.getElementById('dropZone');
            const fileInput = document.getElementById('fileInput');
            const fileNameHint = document.getElementById('fileNameHint');
            const modeToggle = document.getElementById('modeToggle');
            const dropMask = document.getElementById('pageDropMask');
            const uploadForm = document.getElementById('uploadForm');
            const selectedBox = document.getElementById('selectedFiles');
            const selectedList = document.getElementById('selectedList');
            const selectedCount = document.getElementById('selectedCount');
            const clearBtn = document.getElementById('clearSelected');
            if (!dropZone || !fileInput) return;

            const defaultHint = fileNameHint ? fileNameHint.textContent : '';
            const MAX_SIZE = 1024 * 1024;
            let selectedFiles = [];
            let dragDepth = 0;

            function formatSize(bytes) {
                if (bytes >= 1024 * 1024) return (bytes / 1024 / 1024).toFixed(2) + 'MB';
                return (bytes / 1024).toFixed(1) + 'KB';
            }
            function fileKey(f) {
                return [f.name, f.size, f.lastModified].join('|');
            }
            function syncInput() {
                try {
                    const dt = new DataTransfer();
                    for (let i = 0; i < selectedFiles.length; i++) dt.items.add(selectedFiles[i]);
                    fileInput.files = dt.files;
                } catch (e) {}
            }
            function renderSelected() {
                if (!selectedBox || !selectedList || !selectedCount) return;
                selectedList.innerHTML = '';
                selectedCount.textContent = String(selectedFiles.length);
                selectedBox.style.display = selectedFiles.length ? 'block' : 'none';
                if (fileNameHint) {
                    if (selectedFiles.length) {
                        fileNameHint.textContent = '已选择 ' + selectedFiles.length + ' 个文件（格式不限，单个最大 1MB）';
                        fileNameHint.style.color = '#1a3b8c';
                    } else {
                        fileNameHint.textContent = defaultHint;
                        fileNameHint.style.color = '#777';
                    }
                }
                selectedFiles.forEach(function(f, idx) {
                    const row = document.createElement('div');
                    row.className = 'selected-item';
                    const nameEl = document.createElement('span');
                    nameEl.className = 'sel-name';
                    nameEl.textContent = f.name;
                    const sizeEl = document.createElement('span');
                    sizeEl.className = 'sel-size';
                    sizeEl.textContent = formatSize(f.size);
                    const delBtn = document.createElement('button');
                    delBtn.type = 'button';
                    delBtn.className = 'sel-del';
                    delBtn.textContent = '删除';
                    delBtn.title = '移除该文件';
                    delBtn.addEventListener('click', function() {
                        selectedFiles.splice(idx, 1);
                        syncInput();
                        renderSelected();
                    });
                    row.appendChild(nameEl);
                    row.appendChild(sizeEl);
                    row.appendChild(delBtn);
                    selectedList.appendChild(row);
                });
            }
            // 加入待上传列表；超过 1MB 的文件跳过并提示（格式不限）
            function addFiles(fileList) {
                let added = 0;
                let tooLarge = 0;
                const exists = {};
                selectedFiles.forEach(function(f) { exists[fileKey(f)] = true; });
                for (let i = 0; i < fileList.length; i++) {
                    const f = fileList[i];
                    if (!f) continue;
                    if (f.size > MAX_SIZE) { tooLarge++; continue; }
                    const k = fileKey(f);
                    if (exists[k]) continue;
                    exists[k] = true;
                    selectedFiles.push(f);
                    added++;
                }
                if (tooLarge > 0) showToast('已跳过 ' + tooLarge + ' 个超过 1MB 的文件（单个最大 1MB）');
                return added;
            }
            function switchToUpload() {
                if (modeToggle && modeToggle.checked) {
                    modeToggle.checked = false;
                    toggleMode();
                }
                try {
                    dropZone.scrollIntoView({ behavior: 'smooth', block: 'center' });
                } catch (e) {
                    try { dropZone.scrollIntoView(); } catch (err) {}
                }
            }
            function acceptDroppedFiles(files) {
                if (!files || files.length === 0) return;
                const added = addFiles(files);
                syncInput();
                renderSelected();
                if (added > 0 || (modeToggle && modeToggle.checked)) switchToUpload();
            }

            // 点击选择（可多选）：追加到已选列表
            fileInput.addEventListener('change', function() {
                if (fileInput.files && fileInput.files.length > 0) {
                    addFiles(fileInput.files);
                    syncInput();
                    renderSelected();
                }
            });

            if (clearBtn) {
                clearBtn.addEventListener('click', function() {
                    selectedFiles = [];
                    syncInput();
                    renderSelected();
                });
            }
            if (uploadForm) {
                uploadForm.addEventListener('submit', function(e) {
                    if (!selectedFiles.length) {
                        e.preventDefault();
                        showToast('请先选择文件');
                        return;
                    }
                    syncInput();
                });
            }

            function isFileDrag(e) {
                const dt = e.dataTransfer;
                if (!dt || !dt.types) return false;
                for (let i = 0; i < dt.types.length; i++) {
                    if (dt.types[i] === 'Files') return true;
                }
                return false;
            }
            function showMask() {
                if (dropMask) dropMask.classList.add('show');
                dropZone.classList.add('dragover');
            }
            function hideMask() {
                dragDepth = 0;
                if (dropMask) dropMask.classList.remove('show');
                dropZone.classList.remove('dragover');
            }
            window.addEventListener('dragenter', function(e) {
                if (!isFileDrag(e)) return;
                e.preventDefault();
                dragDepth++;
                showMask();
            });
            window.addEventListener('dragover', function(e) {
                if (!isFileDrag(e)) return;
                e.preventDefault();
                try { e.dataTransfer.dropEffect = 'copy'; } catch (err) {}
                showMask();
            });
            window.addEventListener('dragleave', function(e) {
                if (dragDepth <= 0) return;
                e.preventDefault();
                dragDepth--;
                if (dragDepth === 0) hideMask();
            });
            window.addEventListener('drop', function(e) {
                if (!isFileDrag(e)) return;
                e.preventDefault();
                hideMask();
                acceptDroppedFiles(e.dataTransfer && e.dataTransfer.files);
            });
            window.addEventListener('blur', hideMask);

            // 初始化（浏览器记住的已选文件也同步显示）
            if (fileInput.files && fileInput.files.length > 0) {
                addFiles(fileInput.files);
            }
            renderSelected();
        })();
        const maxLen = 200;
        const input = document.getElementById('feedInput');
        const countText = document.getElementById('countText');
        function checkLength() {
            if (!input) return;
            let val = input.value;
            if (val.length > maxLen) input.value = val.substring(0, maxLen);
            countText.innerText = input.value.length + "/" + maxLen;
        }
        if (input) checkLength();

        // 显示 flash-like toast（通过 URL 参数）
        const urlParams = new URLSearchParams(window.location.search);
        if (urlParams.get('toast') === 'upload') {
            showToast('上传成功');
            window.history.replaceState({}, '', '/upload');
        } else if (urlParams.get('toast') === 'part') {
            const okN = urlParams.get('ok') || '0';
            const failN = urlParams.get('fail') || '0';
            showToast('成功上传 ' + okN + ' 个，' + failN + ' 个超过 1MB 已跳过');
            window.history.replaceState({}, '', '/upload');
        } else if (urlParams.get('toast') === 'feedback') {
            showToast('反馈成功');
            window.history.replaceState({}, '', '/upload?mode=feedback');
        } else if (urlParams.get('toast') === 'err') {
            showToast('上传失败：没有可上传的文件或文件超过 1MB');
            window.history.replaceState({}, '', '/upload');
        }
    </script>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, files=files, feed_html=feed_html, dark_mode_css=dark_mode_css, mode=mode)

@app.route('/do_upload', methods=['POST'])
@login_required
@require_perm(3)
def do_upload():
    # 支持多选：优先取 files，兼容旧的单文件字段 file
    uploads = [f for f in (request.files.getlist('files') + request.files.getlist('file')) if f and f.filename]
    if not uploads:
        return redirect(url_for('upload_page', toast='err'))
    saved = 0
    failed = 0
    upload_root = os.path.abspath(UPLOAD_FOLDER)
    for f in uploads:
        # 检查大小（单个最大 1MB，格式不限）
        try:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(0)
        except Exception:
            failed += 1
            continue
        if size > MAX_UPLOAD_SIZE:
            failed += 1
            continue
        original = f.filename or ''
        filename = _clean_upload_filename(original)
        # 避免重名：如果存在则加后缀
        base, ext = os.path.splitext(filename)
        save_path = os.path.join(UPLOAD_FOLDER, filename)
        if os.path.exists(save_path):
            filename = f"{base}_{uuid.uuid4().hex[:6]}{ext}"
            save_path = os.path.join(UPLOAD_FOLDER, filename)
        # 双保险：最终路径必须仍在上传目录内
        try:
            inside = os.path.commonpath([upload_root, os.path.abspath(save_path)]) == upload_root
        except ValueError:
            inside = False
        if not inside:
            failed += 1
            continue
        try:
            f.save(save_path)
            saved += 1
        except Exception as e:
            logging.error(f"[上传] 保存文件失败: {e}")
            failed += 1
    if saved == 0:
        return redirect(url_for('upload_page', toast='err'))
    if failed > 0:
        return redirect(url_for('upload_page', toast='part', ok=saved, fail=failed))
    return redirect(url_for('upload_page', toast='upload'))


@app.route('/do_feedback', methods=['POST'])
@login_required
@require_perm(3)
def do_feedback():
    global next_feedback_id
    content = request.form.get("feed_content", "").strip()
    if len(content) > 200:
        content = content[:200]
    uname = session.get('login_name', '')
    if content:
        item = {
            'id': next_feedback_id,
            'name': uname,
            'content': content,
            'time': datetime.now(),
        }
        feedback_list.append(item)
        append_state_event(
            'feedback_add',
            id=item['id'],
            name=item['name'],
            content=item['content'],
            time=item['time'].isoformat(timespec='seconds'),
        )
        next_feedback_id += 1
    return redirect(url_for("upload_page", toast='feedback', mode='feedback'))

@app.route('/del_feed/<int:fid>', methods=['POST'])
@login_required
@require_perm(3)
def del_feed(fid):
    current_kaohao = session.get('login_kaohao', '')
    current_name = session.get("login_name", "")
    is_admin = can_access_admin()
    target = None
    for item in feedback_list:
        if item['id'] == fid:
            target = item
            break
    if target is None:
        return redirect(url_for("upload_page", mode='feedback'))
    delta = (datetime.now() - target['time']).total_seconds()
    if is_admin or (target['name'] == current_name and delta < 120):
        feedback_list.remove(target)
        append_state_event('feedback_del', id=fid)
    return redirect(url_for("upload_page", mode='feedback'))

# 保留旧 /feedback 兼容（重定向到上传页）
@app.route('/feedback')
@login_required
@require_perm(3)
def feedback():
    return redirect(url_for('upload_page', mode='feedback'))

@app.route('/settings')
@login_required
def settings():
    login_kaohao = session.get('login_kaohao', '')
    is_hidden = privacy_settings.get(login_kaohao, False)
    dark_mode = get_user_dark_mode(login_kaohao)
    dark_mode_css = get_dark_mode_css(dark_mode)
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        * {
            -webkit-tap-highlight-color: transparent;
        }
        body {
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 30px 20px;
            position: relative;
            font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: linear-gradient(-45deg, #f0f4f8, #e6f0ff, #d4e4ff, #f0f4f8);
            background-size: 400% 400%;
            animation: gradientBG 10s ease infinite;
        }
        @keyframes gradientBG {
            0% { background-position: 0% 50%; }
            50% { background-position: 100% 50%; }
            100% { background-position: 0% 50%; }
        }
        .back-arrow {
            position: absolute;
            top: 20px;
            left: 20px;
            font-size: 28px;
            color: #1a3b8c;
            cursor: pointer;
            padding: 6px 12px;
            border-radius: 8px;
            transition: 0.2s;
            text-decoration: none;
            touch-action: manipulation;
        }
        .back-arrow:active {
            background: rgba(26,59,140,0.15);
        }
        .settings-card {
            background: white;
            border-radius: 16px;
            padding: 30px 25px;
            box-shadow: 0 8px 24px rgba(0,0,0,0.1);
            max-width: 450px;
            width: 100%;
            margin-top: 10px;
        }
        .settings-title {
            font-size: 30px;
            font-weight: bold;
            color: #1a3b8c;
            text-align: center;
            margin-bottom: 25px;
        }
        .settings-item {
            display: flex;
            justify-content: space-between;
            align-items: center;
            padding: 15px 0;
            border-bottom: 1px solid #eee;
        }
        .settings-item:last-child {
            border-bottom: none;
        }
        .settings-item .label {
            font-size: 17px;
            color: #333;
            font-weight: 500;
        }
        .settings-item .desc {
            font-size: 13px;
            color: #888;
            margin-top: 2px;
        }
        .switch {
            position: relative;
            width: 50px;
            height: 28px;
            flex-shrink: 0;
        }
        .switch input {
            opacity: 0;
            width: 0;
            height: 0;
        }
        .slider {
            position: absolute;
            cursor: pointer;
            top: 0;
            left: 0;
            right: 0;
            bottom: 0;
            background-color: #ccc;
            transition: .3s;
            border-radius: 28px;
        }
        .slider:before {
            position: absolute;
            content: "";
            height: 22px;
            width: 22px;
            left: 3px;
            bottom: 3px;
            background-color: white;
            transition: .3s;
            border-radius: 50%;
            box-shadow: 0 2px 4px rgba(0,0,0,0.2);
        }
        .switch input:checked + .slider {
            background-color: #1a3b8c;
        }
        .switch input:checked + .slider:before {
            transform: translateX(22px);
        }
        .btn-back {
            width: 100%;
            height: 46px;
            font-size: 17px;
            background: #666;
            color: white;
            border: none;
            border-radius: 10px;
            cursor: pointer;
            margin-top: 20px;
            touch-action: manipulation;
        }
        .btn-back:active {
            transform: scale(0.97);
        }
        @media (max-width: 480px) {
            .settings-card {
                padding: 20px 16px;
            }
            .settings-title {
                font-size: 24px;
            }
            .settings-item .label {
                font-size: 15px;
            }
            .back-arrow {
                font-size: 24px;
                top: 12px;
                left: 12px;
                padding: 4px 10px;
            }
        }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
    <a href="{{ url_for('user') }}" class="back-arrow">←</a>
    <div class="settings-card">
        <div class="settings-title">设置</div>
        <form action="{{ url_for('do_settings') }}" method="post">
            <div class="settings-item">
                <div>
                    <div class="label">师生档案</div>
                    <div class="desc">{{ '🔒 已隐藏' if is_hidden else '👀 公开' }}</div>
                </div>
                <label class="switch">
                    <input type="checkbox" name="privacy" {% if is_hidden %}checked{% endif %} onchange="this.form.submit()">
                    <span class="slider"></span>
                </label>
            </div>
            <div class="settings-item">
                <div>
                    <div class="label">深色模式</div>
                    <div class="desc">{{ '🌙 深色' if dark_mode else '☀️ 浅色' }}</div>
                </div>
                <label class="switch">
                    <input type="checkbox" name="dark_mode" {% if dark_mode %}checked{% endif %} onchange="this.form.submit()">
                    <span class="slider"></span>
                </label>
            </div>
        </form>
        <button class="btn-back" onclick="location.href='{{ url_for('user') }}'">返回</button>
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, is_hidden=is_hidden, dark_mode=dark_mode, dark_mode_css=dark_mode_css)

@app.route('/do_settings', methods=['POST'])
@login_required
def do_settings():
    login_kaohao = session.get('login_kaohao', '')
    privacy_settings[login_kaohao] = (request.form.get('privacy') == 'on')
    dark_mode_preferences[login_kaohao] = (request.form.get('dark_mode') == 'on')
    append_state_event('privacy', kaohao=login_kaohao, value=privacy_settings[login_kaohao])
    append_state_event('dark', kaohao=login_kaohao, value=dark_mode_preferences[login_kaohao])
    if request.form.get('back') == 'user':
        return redirect(url_for('user'))
    return redirect(url_for('settings'))

@app.route('/logout')
def logout():
    session.clear()
    return render_template_string('''
<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        body {
            background: rgba(0,0,0,0.04);
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 20px;
        }
        .modal-content {
            border-radius: 12px;
            border: none;
            box-shadow: 0 10px 40px rgba(0,0,0,0.15);
        }
        .modal-header {
            border-bottom: none;
            padding: 20px 24px 8px 24px;
        }
        .modal-header .modal-title {
            font-size: 18px;
            font-weight: 600;
            color: #1a3b8c;
        }
        .modal-header .btn-close {
            font-size: 14px;
        }
        .modal-body {
            padding: 8px 24px 20px 24px;
        }
        .modal-body p {
            font-size: 15px;
            color: #333;
            margin-bottom: 0;
        }
        .modal-footer {
            border-top: none;
            padding: 0 24px 20px 24px;
            justify-content: center;
        }
        .modal-footer .btn {
            background: #1a3b8c;
            color: white;
            border: none;
            border-radius: 8px;
            padding: 8px 40px;
            font-size: 14px;
            cursor: pointer;
        }
        .modal-footer .btn:hover {
            opacity: 0.9;
        }
        .countdown {
            font-size: 24px;
            font-weight: bold;
            color: #1a3b8c;
        }
    </style>
</head>
<body>
    <div class="modal show d-block" tabindex="-1">
        <div class="modal-dialog modal-dialog-centered" style="max-width: 380px;">
            <div class="modal-content">
                <div class="modal-header">
                    <h5 class="modal-title">提示</h5>
                    <button type="button" class="btn-close" onclick="location.href='{{ url_for('index') }}'"></button>
                </div>
                <div class="modal-body text-center">
                    <p>未登录</p>
                    <p class="countdown" id="countdown">3</p>
                    <p>秒后重新登录</p>
                </div>
                <div class="modal-footer">
                    <button class="btn" onclick="location.href='{{ url_for('login_page') }}'">立即登录</button>
                </div>
            </div>
        </div>
    </div>
    <script>
        let count = 3;
        const countdownEl = document.getElementById('countdown');
        const interval = setInterval(function() {
            count--;
            if (count <= 0) {
                clearInterval(interval);
                location.href = '{{ url_for('login_page') }}';
            } else {
                countdownEl.textContent = count;
            }
        }, 1000);
    </script>
</body>
</html>
''', bootstrap_css=bootstrap_css)

@app.route('/register')
def register_page():
    # 注册页面已移除：未注册用户可在登录页直接自动注册
    return redirect(url_for('login_page'))


@app.route('/do_register', methods=['POST'])
def do_register():
    # 注册接口已移除：统一引导到登录页自动注册
    return redirect(url_for('login_page'))


# ====================== 照片（/txzp）图片列表 ======================
# 照片数量不写死：只要 static 目录里有以 mzxw_txzp 开头的图片（jpg/png 等任意图片格式），
# 就显示为一张照片；有几张显示几张，不按编号去重。每次进入页面随机打乱显示顺序。
_TXZP_IMG_EXTS = {'jpg', 'jpeg', 'png', 'gif', 'webp', 'bmp', 'jfif', 'avif'}


def list_txzp_photos():
    folder = app.static_folder or 'static'
    if not os.path.isabs(folder):
        folder = os.path.join(app.root_path, folder)
    try:
        names = os.listdir(folder)
    except Exception:
        names = []
    files = []
    for fn in names:
        if not fn.lower().startswith('mzxw_txzp'):
            continue
        if os.path.splitext(fn)[1][1:].lower() not in _TXZP_IMG_EXTS:
            continue
        try:
            if not os.path.isfile(os.path.join(folder, fn)):
                continue
        except Exception:
            continue
        files.append(fn)

    # 每次进入页面随机打乱照片顺序，不再按文件名数字排序
    random.shuffle(files)
    return [{'file': fn, 'label': i + 1} for i, fn in enumerate(files)]


@app.route('/txzp')
@login_required
@require_perm(3)
def txzp():
    dark_mode = get_user_dark_mode(session.get('login_kaohao', ''))
    dark_mode_css = get_dark_mode_css(dark_mode)
    txzp_photos = list_txzp_photos()
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        * {
            -webkit-tap-highlight-color: transparent;
        }
        body {
            min-height: 100vh;
            padding: 70px 20px 40px;
            position: relative;
            font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: linear-gradient(-45deg, #f0f4f8, #e6f0ff, #d4e4ff, #f0f4f8);
            background-size: 400% 400%;
            animation: gradientBG 10s ease infinite;
        }
        @keyframes gradientBG {
            0% { background-position: 0% 50%; }
            50% { background-position: 100% 50%; }
            100% { background-position: 0% 50%; }
        }
        .back-arrow {
            position: absolute;
            top: 20px;
            left: 20px;
            font-size: 28px;
            color: #1a3b8c;
            cursor: pointer;
            padding: 6px 12px;
            border-radius: 8px;
            transition: 0.2s;
            text-decoration: none;
            touch-action: manipulation;
        }
        .back-arrow:active {
            background: rgba(26,59,140,0.15);
        }
        .page-title {
            text-align: center;
            font-size: 30px;
            font-weight: bold;
            color: #1a3b8c;
            margin: 0 0 8px;
        }
        .page-sub {
            text-align: center;
            color: #7a8aa0;
            font-size: 14px;
            margin-bottom: 24px;
        }
        .photo-grid {
            max-width: 1100px;
            margin: 0 auto;
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(160px, 1fr));
            gap: 14px;
        }
        .photo-grid img {
            width: 100%;
            height: 190px;
            object-fit: cover;
            border-radius: 12px;
            background: #eef2f8;
            box-shadow: 0 4px 14px rgba(0,0,0,0.10);
            cursor: pointer;
            transition: transform 0.2s ease, box-shadow 0.2s ease;
        }
        .photo-grid img:hover {
            transform: translateY(-2px);
            box-shadow: 0 8px 22px rgba(0,0,0,0.16);
        }
        .photo-grid img:active {
            transform: scale(0.97);
        }
        /* 放大查看时隐藏并停止渲染底层照片列表，避免图片在查看器后方继续绘制 */
        .photo-grid.viewing-hidden {
            visibility: hidden;
            pointer-events: none;
        }
        .photo-empty {
            grid-column: 1 / -1;
            text-align: center;
            color: #7a8aa0;
            font-size: 15px;
            padding: 40px 0;
        }
        @media (max-width: 480px) {
            body {
                padding: 56px 12px 30px;
            }
            .page-title {
                font-size: 24px;
            }
            .back-arrow {
                font-size: 24px;
                top: 12px;
                left: 12px;
                padding: 4px 10px;
            }
            .photo-grid {
                grid-template-columns: repeat(2, 1fr);
                gap: 10px;
            }
            .photo-grid img {
                height: 140px;
            }
        }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
    <a href="{{ url_for('more') }}" class="back-arrow">←</a>
    <div class="page-title">照片</div>
    <div class="page-sub"><red>注意：本页面所有内容均为收集而来。</red></div>
    <div class="photo-grid" id="photoGrid">
        {% for p in txzp_photos %}
        <img src="{{ url_for('static', filename=p.file) }}" alt="照片 {{ p.label }}" loading="lazy" onclick="viewPhoto(this)" onerror="this.style.display='none'">
        {% endfor %}
        {% if not txzp_photos %}
        <div class="photo-empty">暂无照片</div>
        {% endif %}
    </div>
    <script>
        function viewPhoto(sourceImg) {
            var src = sourceImg.src;
            var photoGrid = document.getElementById('photoGrid');
            if (photoGrid) { photoGrid.classList.add('viewing-hidden'); }
            var overlay = document.createElement('div');
            overlay.style.cssText = 'position:fixed;top:0;left:0;width:100%;height:100%;background:rgba(0,0,0,0.85);z-index:99999;display:flex;align-items:center;justify-content:center;overflow:hidden;cursor:pointer;touch-action:none;overscroll-behavior:contain;';
            var img = document.createElement('img');
            img.src = src;
            img.draggable = false;
            img.style.cssText = 'max-width:90%;max-height:90%;object-fit:contain;border-radius:8px;box-shadow:0 4px 30px rgba(0,0,0,0.5);cursor:zoom-in;transform-origin:center center;will-change:transform;user-select:none;-webkit-user-select:none;-webkit-user-drag:none;touch-action:none;';
            img.onclick = function(e) { e.stopPropagation(); };

            var scale = 1, tx = 0, ty = 0;
            var startX = 0, startY = 0, startTx = 0, startTy = 0;
            var dragging = false, moved = false;
            var pointers = {};
            var pinchDist = 0, pinchScale = 1;

            function clampPan() {
                var maxX = Math.max(0, (img.offsetWidth * scale - overlay.clientWidth) / 2);
                var maxY = Math.max(0, (img.offsetHeight * scale - overlay.clientHeight) / 2);
                if (tx > maxX) { tx = maxX; }
                if (tx < -maxX) { tx = -maxX; }
                if (ty > maxY) { ty = maxY; }
                if (ty < -maxY) { ty = -maxY; }
            }
            function apply() {
                clampPan();
                img.style.transform = 'translate(' + tx + 'px,' + ty + 'px) scale(' + scale + ')';
                img.style.cursor = scale > 1 ? (dragging ? 'grabbing' : 'grab') : 'zoom-in';
            }
            function setScale(v) {
                scale = Math.max(1, Math.min(v, 5));
                if (scale === 1) { tx = 0; ty = 0; }
                apply();
            }

            overlay.addEventListener('wheel', function(e) {
                e.preventDefault();
                setScale(scale + (e.deltaY < 0 ? 0.15 : -0.15));
            }, { passive: false });

            overlay.addEventListener('pointerdown', function(e) {
                pointers[e.pointerId] = { x: e.clientX, y: e.clientY };
                var ids = Object.keys(pointers);
                if (ids.length === 1) {
                    dragging = true;
                    moved = false;
                    startX = e.clientX;
                    startY = e.clientY;
                    startTx = tx;
                    startTy = ty;
                    apply();
                } else if (ids.length === 2) {
                    dragging = false;
                    moved = true;
                    var a = pointers[ids[0]], b = pointers[ids[1]];
                    pinchDist = Math.hypot(a.x - b.x, a.y - b.y) || 1;
                    pinchScale = scale;
                }
            });

            overlay.addEventListener('pointermove', function(e) {
                if (!pointers[e.pointerId]) { return; }
                pointers[e.pointerId] = { x: e.clientX, y: e.clientY };
                var ids = Object.keys(pointers);
                if (ids.length === 2) {
                    var a = pointers[ids[0]], b = pointers[ids[1]];
                    var dist = Math.hypot(a.x - b.x, a.y - b.y);
                    if (pinchDist > 0) { setScale(pinchScale * dist / pinchDist); }
                } else if (dragging) {
                    var dx = e.clientX - startX;
                    var dy = e.clientY - startY;
                    if (Math.abs(dx) > 4 || Math.abs(dy) > 4) { moved = true; }
                    tx = startTx + dx;
                    ty = startTy + dy;
                    apply();
                }
            });

            function release(e) {
                delete pointers[e.pointerId];
                var ids = Object.keys(pointers);
                if (ids.length === 0) {
                    dragging = false;
                    apply();
                } else if (ids.length === 1) {
                    var p = pointers[ids[0]];
                    dragging = true;
                    moved = true;
                    startX = p.x;
                    startY = p.y;
                    startTx = tx;
                    startTy = ty;
                }
            }
            overlay.addEventListener('pointerup', release);
            overlay.addEventListener('pointercancel', release);

            var prevBodyOverflow = document.body.style.overflow;
            var prevHtmlOverflow = document.documentElement.style.overflow;
            document.body.style.overflow = 'hidden';
            document.documentElement.style.overflow = 'hidden';

            function close() {
                document.body.style.overflow = prevBodyOverflow;
                document.documentElement.style.overflow = prevHtmlOverflow;
                if (photoGrid) { photoGrid.classList.remove('viewing-hidden'); }
                if (overlay.parentNode) { overlay.parentNode.removeChild(overlay); }
            }
            overlay.onclick = function(e) {
                if (e.target === overlay && !moved) { close(); }
            };
            window.addEventListener('keydown', function onKey(e) {
                if (e.key === 'Escape' || e.keyCode === 27) {
                    close();
                    window.removeEventListener('keydown', onKey);
                }
            });

            overlay.appendChild(img);
            document.body.appendChild(overlay);
        }
    </script>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, dark_mode_css=dark_mode_css, txzp_photos=txzp_photos)


# ====================== 视频（/txsp）列表 ======================
# 视频数量不写死：只要 static 目录里有以 mzxw_txsp 开头的视频文件（mp4/webm 等），
# 就显示为一个视频；有几个显示几个，每次进入页面随机打乱显示顺序。
_TXSP_VIDEO_EXTS = {'mp4', 'webm', 'ogg', 'ogv', 'mov', 'm4v'}


def list_txsp_videos():
    folder = app.static_folder or 'static'
    if not os.path.isabs(folder):
        folder = os.path.join(app.root_path, folder)
    try:
        names = os.listdir(folder)
    except Exception:
        names = []
    files = []
    for fn in names:
        if not fn.lower().startswith('mzxw_txsp'):
            continue
        if os.path.splitext(fn)[1][1:].lower() not in _TXSP_VIDEO_EXTS:
            continue
        try:
            if not os.path.isfile(os.path.join(folder, fn)):
                continue
        except Exception:
            continue
        files.append(fn)

    # 每次进入页面随机打乱视频顺序，不再按文件名数字排序
    random.shuffle(files)
    return [{'file': fn, 'label': i + 1} for i, fn in enumerate(files)]


@app.route('/txsp')
@login_required
@require_perm(3)
def txsp():
    dark_mode = get_user_dark_mode(session.get('login_kaohao', ''))
    dark_mode_css = get_dark_mode_css(dark_mode)
    txsp_videos = list_txsp_videos()
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        * {
            -webkit-tap-highlight-color: transparent;
        }
        body {
            min-height: 100vh;
            padding: 70px 20px 40px;
            position: relative;
            font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: linear-gradient(-45deg, #f0f4f8, #e6f0ff, #d4e4ff, #f0f4f8);
            background-size: 400% 400%;
            animation: gradientBG 10s ease infinite;
        }
        @keyframes gradientBG {
            0% { background-position: 0% 50%; }
            50% { background-position: 100% 50%; }
            100% { background-position: 0% 50%; }
        }
        .back-arrow {
            position: absolute;
            top: 20px;
            left: 20px;
            font-size: 28px;
            color: #1a3b8c;
            cursor: pointer;
            padding: 6px 12px;
            border-radius: 8px;
            transition: 0.2s;
            text-decoration: none;
            touch-action: manipulation;
        }
        .back-arrow:active {
            background: rgba(26,59,140,0.15);
        }
        .page-title {
            text-align: center;
            font-size: 30px;
            font-weight: bold;
            color: #1a3b8c;
            margin: 0 0 8px;
        }
        .page-sub {
            text-align: center;
            color: #7a8aa0;
            font-size: 14px;
            margin-bottom: 24px;
        }
        .video-grid {
            max-width: 1100px;
            margin: 0 auto;
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
            gap: 14px;
        }
        .video-card {
            position: relative;
            border-radius: 12px;
            overflow: hidden;
            background: #000;
            box-shadow: 0 4px 14px rgba(0,0,0,0.10);
            cursor: pointer;
            transition: transform 0.2s ease, box-shadow 0.2s ease;
            touch-action: manipulation;
            outline: none;
        }
        .video-card:hover {
            transform: translateY(-2px);
            box-shadow: 0 8px 22px rgba(0,0,0,0.16);
        }
        .video-card:active {
            transform: scale(0.97);
        }
        .video-card video {
            display: block;
            width: 100%;
            height: 170px;
            object-fit: cover;
            background: #000;
            pointer-events: none;
        }
        .play-badge {
            position: absolute;
            inset: 0;
            display: flex;
            align-items: center;
            justify-content: center;
            pointer-events: none;
        }
        .play-badge span {
            width: 48px;
            height: 48px;
            border-radius: 50%;
            background: rgba(0,0,0,0.55);
            color: #fff;
            font-size: 18px;
            line-height: 48px;
            text-align: center;
            padding-left: 4px;
            box-sizing: border-box;
            box-shadow: 0 2px 10px rgba(0,0,0,0.35);
        }
        .video-label {
            position: absolute;
            left: 10px;
            bottom: 8px;
            color: #fff;
            font-size: 13px;
            font-weight: 600;
            text-shadow: 0 1px 4px rgba(0,0,0,0.85);
            pointer-events: none;
        }
        .photo-empty {
            grid-column: 1 / -1;
            text-align: center;
            color: #7a8aa0;
            font-size: 15px;
            padding: 40px 0;
        }
        @media (max-width: 480px) {
            body {
                padding: 56px 12px 30px;
            }
            .page-title {
                font-size: 24px;
            }
            .back-arrow {
                font-size: 24px;
                top: 12px;
                left: 12px;
                padding: 4px 10px;
            }
            .video-grid {
                grid-template-columns: 1fr;
                gap: 12px;
            }
            .video-card video {
                height: 200px;
            }
        }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
    <a href="{{ url_for('more') }}" class="back-arrow">←</a>
    <div class="page-title">视频</div>
    <div class="page-sub"><red>注意：本页面所有内容均为收集而来。</red></div>
    <div class="video-grid" id="videoGrid">
        {% for v in txsp_videos %}
        <div class="video-card" data-src="{{ url_for('static', filename=v.file) }}" role="button" tabindex="0" aria-label="播放视频 {{ v.label }}" onclick="viewVideo(this)" onkeydown="if(event.key==='Enter'){viewVideo(this);}">
            <video src="{{ url_for('static', filename=v.file) }}" preload="none" muted playsinline></video>
            <div class="play-badge"><span>▶</span></div>
            <div class="video-label">视频 {{ v.label }}</div>
        </div>
        {% endfor %}
        {% if not txsp_videos %}
        <div class="photo-empty">暂无视频</div>
        {% endif %}
    </div>
    <script>
        function viewVideo(card) {
            var src = card.getAttribute('data-src');
            if (!src) { return; }
            var overlay = document.createElement('div');
            overlay.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,0.9);z-index:99999;display:flex;align-items:center;justify-content:center;padding:16px;box-sizing:border-box;';
            var video = document.createElement('video');
            video.src = src;
            video.controls = true;
            video.autoplay = true;
            video.playsInline = true;
            video.setAttribute('playsinline', '');
            video.setAttribute('webkit-playsinline', '');
            video.style.cssText = 'max-width:100%;max-height:100%;width:auto;height:auto;border-radius:10px;background:#000;box-shadow:0 8px 40px rgba(0,0,0,0.6);outline:none;';
            var closeBtn = document.createElement('button');
            closeBtn.type = 'button';
            closeBtn.textContent = '✕';
            closeBtn.setAttribute('aria-label', '关闭');
            closeBtn.style.cssText = 'position:absolute;top:14px;right:14px;width:42px;height:42px;border-radius:50%;border:none;background:rgba(255,255,255,0.18);color:#fff;font-size:20px;line-height:42px;text-align:center;cursor:pointer;';
            var prevBodyOverflow = document.body.style.overflow;
            var prevHtmlOverflow = document.documentElement.style.overflow;
            document.body.style.overflow = 'hidden';
            document.documentElement.style.overflow = 'hidden';
            function close() {
                try { video.pause(); } catch (e) {}
                video.removeAttribute('src');
                try { video.load(); } catch (e) {}
                document.body.style.overflow = prevBodyOverflow;
                document.documentElement.style.overflow = prevHtmlOverflow;
                window.removeEventListener('keydown', onKey);
                if (overlay.parentNode) { overlay.parentNode.removeChild(overlay); }
            }
            function onKey(e) {
                if (e.key === 'Escape' || e.keyCode === 27) { close(); }
            }
            closeBtn.onclick = function (e) { e.stopPropagation(); close(); };
            overlay.onclick = function (e) { if (e.target === overlay) { close(); } };
            window.addEventListener('keydown', onKey);
            overlay.appendChild(video);
            overlay.appendChild(closeBtn);
            document.body.appendChild(overlay);
            try { var p = video.play(); if (p && p.catch) { p.catch(function () {}); } } catch (e) {}
        }
    </script>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, dark_mode_css=dark_mode_css, txsp_videos=txsp_videos)


@app.route('/more')
@login_required
@require_perm(1)
def more():
    login_kaohao = session.get('login_kaohao', '')
    perm_active = perm_system_active()
    if perm_active:
        perm = current_permission()
        perm_name = PERM_LEVEL_NAMES.get(perm, '一权限')
        can_history = perm >= 5
    else:
        # 权限系统生效前按旧版规则：所有登录用户可用普通功能
        perm = 3
        perm_name = ''
        can_history = legacy_history_admin()
    dark_mode = get_user_dark_mode(login_kaohao)
    dark_mode_css = get_dark_mode_css(dark_mode)
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>更多功能 - 每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
        body {
            min-height: 100vh;
            display: flex;
            flex-direction: column;
            font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: linear-gradient(135deg, #eef4ff 0%, #e6efff 48%, #f4f7ff 100%);
        }
        .more-topbar {
            width: 100%;
            padding: 14px 26px;
            display: flex; align-items: center; justify-content: space-between; gap: 12px;
            background: rgba(255,255,255,0.72);
            border-bottom: 1px solid rgba(26,59,140,0.08);
            backdrop-filter: blur(12px);
            -webkit-backdrop-filter: blur(12px);
        }
        .more-brand {
            display: inline-flex; align-items: center; gap: 10px;
            font-size: 15px; font-weight: 800; color: #172f66;
            text-decoration: none !important;
        }
        .more-brand img { width: 28px; height: 28px; border-radius: 8px; object-fit: cover; }
        .more-nav { display: flex; gap: 8px; flex-wrap: wrap; }
        .more-nav a {
            display: inline-flex; align-items: center;
            padding: 7px 14px; border-radius: 11px;
            background: rgba(255,255,255,0.78);
            border: 1px solid rgba(26,59,140,0.09);
            color: #46577d; font-size: 13.5px; font-weight: 600;
            text-decoration: none !important;
            transition: 0.18s;
        }
        .more-nav a:hover { background: #eaf0ff; color: #1a3b8c; transform: translateY(-1px); }
        .more-stage {
            flex: 1; width: 100%; max-width: 1040px;
            margin: 0 auto; padding: 34px 24px 44px;
        }
        .more-hero {
            position: relative; overflow: hidden;
            border-radius: 24px; padding: 32px 36px 28px;
            color: #fff;
            background: linear-gradient(125deg, #1e3a8a 0%, #2455c4 52%, #3b82f6 100%);
            box-shadow: 0 18px 44px rgba(29,78,216,0.22);
            margin-bottom: 24px;
        }
        .more-hero::before {
            content: ""; position: absolute;
            width: 260px; height: 260px; right: -70px; top: -120px;
            border-radius: 50%;
            background: radial-gradient(circle, rgba(255,255,255,0.18), rgba(255,255,255,0) 70%);
            pointer-events: none;
        }
        .more-eyebrow {
            position: relative;
            font-size: 12px; font-weight: 700; letter-spacing: 2px;
            color: rgba(255,255,255,0.72);
        }
        .page-title {
            position: relative;
            font-size: 30px; font-weight: 800; color: #fff;
            margin: 8px 0 8px; line-height: 1.35;
        }
        .perm-badge {
            position: relative;
            display: inline-block; padding: 5px 13px;
            border-radius: 999px;
            background: rgba(255,255,255,0.18);
            border: 1px solid rgba(255,255,255,0.24);
            color: #fff; font-size: 12.5px; font-weight: 600;
        }
        .more-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 18px; }
        .menu-btn {
            position: relative;
            display: flex; flex-direction: column; align-items: flex-start; gap: 12px;
            width: 100%; min-height: 158px; padding: 22px;
            text-align: left;
            border: 1px solid rgba(26,59,140,0.09);
            border-radius: 20px;
            background: rgba(255,255,255,0.94);
            box-shadow: 0 8px 26px rgba(26,59,140,0.07);
            cursor: pointer; font-family: inherit;
            transition: transform 0.2s, box-shadow 0.2s, border-color 0.2s;
            touch-action: manipulation;
        }
        .menu-btn:hover {
            transform: translateY(-4px);
            box-shadow: 0 16px 36px rgba(26,59,140,0.13);
            border-color: rgba(26,59,140,0.2);
        }
        .menu-btn:active { transform: scale(0.98); }
        .menu-btn-icon {
            width: 44px; height: 44px; border-radius: 14px;
            display: flex; align-items: center; justify-content: center;
            background: #e9f0ff; color: #1d4ed8; flex-shrink: 0;
        }
        .menu-btn-icon svg { width: 23px; height: 23px; stroke: currentColor; fill: none; stroke-width: 1.9; stroke-linecap: round; stroke-linejoin: round; }
        .menu-btn.tile-photo .menu-btn-icon { background: #e8f7f0; color: #0f9d6e; }
        .menu-btn.tile-upload .menu-btn-icon { background: #fff3e6; color: #d97706; }
        .menu-btn.tile-app .menu-btn-icon { background: #f1ecff; color: #7c3aed; }
        .menu-btn.tile-xian .menu-btn-icon { background: #ffeef2; color: #db2777; }
        .menu-btn.tile-history .menu-btn-icon { background: #e6f7f7; color: #0d9488; }
        .menu-btn-title { font-size: 18px; font-weight: 800; color: #172f66; line-height: 1.35; }
        .menu-btn-desc { display: block; margin-top: 5px; font-size: 12.5px; color: #7c8aa5; line-height: 1.5; }
        .menu-btn-arrow { position: absolute; right: 20px; bottom: 18px; font-size: 18px; color: #a8b7d4; transition: transform 0.2s, color 0.2s; }
        .menu-btn:hover .menu-btn-arrow { transform: translateX(3px); color: #1d4ed8; }
        .menu-btn.locked { opacity: 0.75; }
        .menu-btn.locked .menu-btn-icon { background: #f0f2f7; color: #98a5bc; }
        .perm-mask {
            position: fixed; inset: 0;
            background: rgba(0,0,0,0.45);
            display: none; align-items: center; justify-content: center;
            padding: 20px; z-index: 99999;
        }
        .perm-mask.show { display: flex; }
        .perm-dialog {
            background: #fff; border-radius: 18px; max-width: 340px; width: 100%;
            padding: 26px 22px; text-align: center;
            box-shadow: 0 14px 44px rgba(0,0,0,0.25);
        }
        .perm-dialog h3 { margin: 0 0 10px; font-size: 19px; font-weight: 700; color: #e74c3c; }
        .perm-dialog p { margin: 0 0 20px; font-size: 15px; color: #333; line-height: 1.7; }
        .perm-dialog button {
            width: 100%; height: 44px; border: none; border-radius: 12px;
            background: #1a3b8c; color: #fff; font-size: 15px; font-weight: 600; cursor: pointer;
        }
        .perm-dialog button:active { transform: scale(0.97); }
        {% if dark_mode %}
        body { background: linear-gradient(135deg, #0f172a 0%, #16213c 55%, #1a2746 100%); }
        .more-topbar { background: rgba(27,36,58,0.86); border-color: rgba(255,255,255,0.08); }
        .more-brand { color: #eef2ff; }
        .more-nav a { background: rgba(255,255,255,0.06); border-color: rgba(255,255,255,0.08); color: #cbd5e1; }
        .more-nav a:hover { background: #2c3a5e; color: #fff; }
        .menu-btn { background: rgba(27,36,58,0.96); border-color: rgba(255,255,255,0.08); box-shadow: 0 18px 50px rgba(0,0,0,0.42); }
        .menu-btn-title { color: #eef2ff; }
        .menu-btn-desc { color: #9aa3b8; }
        {% endif %}
        @media (max-width: 820px) { .more-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
        @media (max-width: 560px) {
            .more-topbar { padding: 12px 16px; }
            .more-stage { padding: 20px 14px 34px; }
            .more-hero { padding: 24px 22px 22px; }
            .page-title { font-size: 25px; }
            .more-grid { grid-template-columns: 1fr; gap: 14px; }
            .menu-btn { min-height: 120px; padding: 18px; }
        }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
    <div class="more-topbar">
        <a href="{{ url_for('home') }}" class="more-brand"><img src="/static/mzxw_2.png" alt="" onerror="this.style.display='none'">每周新闻</a>
        <div class="more-nav">
            <a href="{{ url_for('home') }}">主页</a>
            <a href="{{ url_for('user') }}">个人中心</a>
            <a href="{{ url_for('changelog') }}">更新日志</a>
        </div>
    </div>
    <div class="more-stage">
        <div class="more-hero">
            <div class="more-eyebrow">MORE FEATURES</div>
            <div class="page-title">更多功能</div>
            {% if perm_active %}<span class="perm-badge">当前权限：{{ perm_name }}</span>{% endif %}
        </div>
        <div class="more-grid">
            {% if perm >= 3 %}
            <button class="menu-btn" onclick="location.href='{{ url_for('txsp') }}'">
                <span class="menu-btn-icon"><svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="m10 9 5 3-5 3z"/></svg></span>
                <span class="menu-btn-title">视频</span><span class="menu-btn-desc">浏览视频内容</span><span class="menu-btn-arrow">→</span>
            </button>
            <button class="menu-btn tile-photo" onclick="location.href='{{ url_for('txzp') }}'">
                <span class="menu-btn-icon"><svg viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="8.5" cy="9.5" r="1.5"/><path d="m4 17 5-5 4 4 3-3 4 4"/></svg></span>
                <span class="menu-btn-title">照片</span><span class="menu-btn-desc">查看相册与照片</span><span class="menu-btn-arrow">→</span>
            </button>
            <button class="menu-btn tile-upload" onclick="location.href='{{ url_for('upload_page') }}'">
                <span class="menu-btn-icon"><svg viewBox="0 0 24 24"><path d="M12 16V4m0 0-4 4m4-4 4 4"/><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/></svg></span>
                <span class="menu-btn-title">文件与反馈</span><span class="menu-btn-desc">上传文件、提交意见</span><span class="menu-btn-arrow">→</span>
            </button>
            {% else %}
            <button class="menu-btn locked" onclick="showNoPerm()">
                <span class="menu-btn-icon"><svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="m10 9 5 3-5 3z"/></svg></span>
                <span class="menu-btn-title">视频 🔒</span><span class="menu-btn-desc">需要更高权限</span><span class="menu-btn-arrow">→</span>
            </button>
            <button class="menu-btn locked" onclick="showNoPerm()">
                <span class="menu-btn-icon"><svg viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="8.5" cy="9.5" r="1.5"/><path d="m4 17 5-5 4 4 3-3 4 4"/></svg></span>
                <span class="menu-btn-title">照片 🔒</span><span class="menu-btn-desc">需要更高权限</span><span class="menu-btn-arrow">→</span>
            </button>
            <button class="menu-btn locked" onclick="showNoPerm()">
                <span class="menu-btn-icon"><svg viewBox="0 0 24 24"><path d="M12 16V4m0 0-4 4m4-4 4 4"/><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/></svg></span>
                <span class="menu-btn-title">文件与反馈 🔒</span><span class="menu-btn-desc">需要更高权限</span><span class="menu-btn-arrow">→</span>
            </button>
            {% endif %}
            {% if perm >= 2 %}
            <button class="menu-btn tile-app" onclick="location.href='{{ url_for('mzxw_download') }}'">
                <span class="menu-btn-icon"><svg viewBox="0 0 24 24"><path d="M12 3v12m0 0-4-4m4 4 4-4"/><path d="M5 19h14"/></svg></span>
                <span class="menu-btn-title">软件下载</span><span class="menu-btn-desc">获取客户端程序</span><span class="menu-btn-arrow">→</span>
            </button>
            <button class="menu-btn tile-xian" onclick="location.href='{{ url_for('xian') }}'">
                <span class="menu-btn-icon"><svg viewBox="0 0 24 24"><path d="M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2h5c0-.8.4-1.5 1-2A6 6 0 0 0 12 3z"/><path d="M9 19h6m-5 2h4"/></svg></span>
                <span class="menu-btn-title">闲得慌</span><span class="menu-btn-desc">轻松一下的小功能</span><span class="menu-btn-arrow">→</span>
            </button>
            {% else %}
            <button class="menu-btn locked" onclick="showNoPerm()">
                <span class="menu-btn-icon"><svg viewBox="0 0 24 24"><path d="M12 3v12m0 0-4-4m4 4 4-4"/><path d="M5 19h14"/></svg></span>
                <span class="menu-btn-title">软件下载 🔒</span><span class="menu-btn-desc">需要更高权限</span><span class="menu-btn-arrow">→</span>
            </button>
            <button class="menu-btn locked" onclick="showNoPerm()">
                <span class="menu-btn-icon"><svg viewBox="0 0 24 24"><path d="M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2h5c0-.8.4-1.5 1-2A6 6 0 0 0 12 3z"/><path d="M9 19h6m-5 2h4"/></svg></span>
                <span class="menu-btn-title">闲得慌 🔒</span><span class="menu-btn-desc">需要更高权限</span><span class="menu-btn-arrow">→</span>
            </button>
            {% endif %}
            {% if can_history %}
            <button class="menu-btn tile-history" onclick="location.href='{{ url_for('history_admin') }}'">
                <span class="menu-btn-icon"><svg viewBox="0 0 24 24"><path d="M4 6h16M4 12h16M4 18h10"/><circle cx="18" cy="18" r="2"/></svg></span>
                <span class="menu-btn-title">历史背诵 · 数据管理</span><span class="menu-btn-desc">管理与导出历史记录</span><span class="menu-btn-arrow">→</span>
            </button>
            {% endif %}
        </div>
    </div>
    <div class="perm-mask" id="permMask" onclick="if(event.target===this)hideNoPerm()">
        <div class="perm-dialog">
            <h3>无权限</h3>
            <p>无权限，请联系管理员获取权限</p>
            <button type="button" onclick="hideNoPerm()">我知道了</button>
        </div>
    </div>
    <script>
        function showNoPerm() { document.getElementById('permMask').classList.add('show'); }
        function hideNoPerm() { document.getElementById('permMask').classList.remove('show'); }
    </script>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, dark_mode=dark_mode, dark_mode_css=dark_mode_css, perm=perm, perm_name=perm_name, perm_active=perm_active, can_history=can_history)

@app.route('/home')
@login_required
def home():
    login_name = session.get('login_name', '')
    login_kaohao = session.get('login_kaohao', '')
    is_teacher = session.get('is_teacher', False)
    is_public = session.get('public_account', False)
    perm_active = perm_system_active()
    if perm_active:
        perm = current_permission()
        perm_name = PERM_LEVEL_NAMES.get(perm, '一权限')
        show_admin = perm >= 4
        can_history_admin = perm >= 5
    else:
        # 权限系统生效前按旧版规则：所有登录用户可使用普通功能，不显示权限徽标与锁定按钮
        perm = 3
        perm_name = ''
        show_admin = legacy_admin()
        can_history_admin = legacy_history_admin()
    show_icp = can_see_icp()
    if is_public:
        welcome_msg = "您登录的是公共账号"
    else:
        welcome_msg = f"欢迎你，{login_name}！"
    dark_mode = get_user_dark_mode(login_kaohao)
    dark_mode_css = get_dark_mode_css(dark_mode)
    update_popup = None
    update_popup_block_key = ''
    latest_update = get_effective_update_log()
    if latest_update:
        update_popup_block_key = 'update:' + str(latest_update.get('key', ''))
        if update_popup_block_key not in (admin_popup_blocked.get(login_kaohao) or {}):
            seen_key = update_seen.get(login_kaohao, '')
            if seen_key != latest_update.get('key'):
                update_seen[login_kaohao] = latest_update.get('key', '')
                append_state_event('update_seen', kaohao=login_kaohao, version_key=latest_update.get('key', ''))
                update_popup = latest_update
        else:
            update_popup_block_key = ''
    # 弹窗管理里的自定义弹窗：按顺序排在“更新提示”等弹窗之后弹出；
    # 未达到显示次数的先放进队列，真正弹出时由前端调用 /api/popup_seen 记录一次。
    admin_popup_queue = []
    _blocked_popup_map_cur = admin_popup_blocked.get(login_kaohao)
    if not isinstance(_blocked_popup_map_cur, dict):
        _blocked_popup_map_cur = {}
    _seen_popup_map = admin_popup_seen.get(login_kaohao)
    if not isinstance(_seen_popup_map, dict):
        _seen_popup_map = {}
    for _item in admin_popups:
        _pid = str(_item.get('id', ''))
        if _pid and _pid in _blocked_popup_map_cur:
            continue
        _targets = parse_popup_targets(_item.get('targets', []))
        if _targets and login_kaohao not in _targets:
            continue
        _pkey = admin_popup_key(_item)
        _ptimes = parse_admin_popup_times(_item.get('times', 1), default=1)
        if _ptimes is None:
            _ptimes = 1
        try:
            _seen_cnt = int(_seen_popup_map.get(_pkey, 0) or 0)
        except (TypeError, ValueError):
            _seen_cnt = 0
        if _ptimes != -1 and _seen_cnt >= _ptimes:
            continue
        admin_popup_queue.append({
            'key': _pkey,
            'block_key': _pid,
            'title': _item.get('title', ''),
            'content': clamp_popup_content(_item.get('content', '')),
            'image': clamp_popup_image(_item.get('image', '')),
        })
    popup_notice_2027 = bool(
        notice_2027_active()
        and NOTICE_2027_BLOCK_KEY not in _blocked_popup_map_cur
        and not notice_2027_seen.get(login_kaohao)
    )
    # 主页侧边栏：按权限系统的分类（一~六权限）列出各功能入口，无权限的显示锁定
    show_super = is_super_admin()
    sidebar_groups = []
    for _lvl, _items in PERM_SIDEBAR_GROUPS:
        if _lvl <= 3:
            _allowed = perm >= _lvl
        elif _lvl == 4:
            _allowed = show_admin
        elif _lvl == 5:
            _allowed = can_history_admin
        else:
            _allowed = show_super
        sidebar_groups.append({
            'level': _lvl,
            'name': PERM_LEVEL_NAMES.get(_lvl, ''),
            'desc': PERM_LEVEL_DESCS.get(_lvl, ''),
            'allowed': _allowed,
            'items': [{'label': _label, 'url': url_for(_ep), 'allowed': _allowed} for _label, _ep in _items],
        })
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        * {
            -webkit-tap-highlight-color: transparent;
        }
        body {
            min-height: 100vh;
            display: flex;
            flex-direction: column;
            font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: #f5f8ff;
            background-image:
                radial-gradient(circle at 14% 16%, rgba(59, 130, 246, 0.11), transparent 36%),
                radial-gradient(circle at 88% 10%, rgba(99, 102, 241, 0.10), transparent 34%),
                linear-gradient(180deg, #f8faff 0%, #eef3fc 100%);
            background-attachment: fixed;
        }
        @keyframes gradientBG {
            0% { background-position: 0% 50%; }
            50% { background-position: 100% 50%; }
            100% { background-position: 0% 50%; }
        }
        /* 顶部栏：浅色毛玻璃，与客户端标题栏自然衔接 */
        .home-topbar {
            position: sticky;
            top: 0;
            z-index: 20;
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 12px;
            padding: 12px 28px;
            background: rgba(255, 255, 255, 0.84);
            backdrop-filter: blur(16px);
            -webkit-backdrop-filter: blur(16px);
            border-bottom: 1px solid rgba(26, 59, 140, 0.08);
            box-shadow: 0 8px 24px rgba(26, 59, 140, 0.04);
            flex-shrink: 0;
        }
        html.sidebar-collapsed .home-topbar { padding-left: 68px; }
        .home-brand {
            display: flex;
            align-items: center;
            gap: 10px;
            color: #17336f;
            font-weight: 800;
            font-size: 17px;
            letter-spacing: 0.3px;
            text-decoration: none !important;
            white-space: nowrap;
        }
        .home-brand img {
            width: 32px;
            height: 32px;
            border-radius: 10px;
            object-fit: cover;
            box-shadow: 0 4px 12px rgba(26, 59, 140, 0.18);
        }
        .home-brand-sub {
            font-size: 11.5px;
            font-weight: 500;
            color: #8b99b4;
            margin-left: 2px;
        }
        .home-nav {
            display: flex;
            align-items: center;
            gap: 8px;
            flex-wrap: wrap;
        }
        .home-nav a {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            color: #46577d;
            text-decoration: none !important;
            font-size: 14px;
            font-weight: 600;
            padding: 7px 14px;
            border-radius: 11px;
            background: rgba(255, 255, 255, 0.78);
            border: 1px solid rgba(26, 59, 140, 0.09);
            transition: background 0.18s, color 0.18s, border-color 0.18s, transform 0.18s;
            touch-action: manipulation;
        }
        .home-nav a:hover {
            background: #eaf0ff;
            color: #1a3b8c;
            border-color: rgba(26, 59, 140, 0.18);
            transform: translateY(-1px);
        }
        .home-nav a:active { transform: scale(0.97); }
        .home-nav a.nav-changelog { color: #1a3b8c; }
        .home-stage {
            flex: 1;
            width: 100%;
            max-width: 1040px;
            margin: 0 auto;
            padding: 34px 24px 40px;
            display: flex;
            flex-direction: column;
            justify-content: center;
            gap: 24px;
        }
        .home-hero {
            position: relative;
            overflow: hidden;
            border-radius: 24px;
            padding: 34px 36px 30px;
            color: #fff;
            background: linear-gradient(125deg, #1e3a8a 0%, #2455c4 52%, #3b82f6 100%);
            box-shadow: 0 18px 44px rgba(29, 78, 216, 0.22);
        }
        .home-hero::before, .home-hero::after {
            content: "";
            position: absolute;
            border-radius: 50%;
            pointer-events: none;
        }
        .home-hero::before {
            width: 280px; height: 280px;
            right: -70px; top: -120px;
            background: radial-gradient(circle, rgba(255,255,255,0.18), rgba(255,255,255,0) 70%);
        }
        .home-hero::after {
            width: 190px; height: 190px;
            right: 130px; bottom: -120px;
            background: radial-gradient(circle, rgba(147,197,253,0.22), rgba(147,197,253,0) 70%);
        }
        .home-hero-eyebrow {
            position: relative;
            font-size: 12px;
            font-weight: 700;
            letter-spacing: 2px;
            color: rgba(255, 255, 255, 0.72);
        }
        .welcome-text {
            position: relative;
            font-size: 31px;
            font-weight: 800;
            color: #fff;
            text-align: left;
            word-break: break-all;
            margin: 8px 0 10px;
            line-height: 1.4;
        }
        .home-hero-sub {
            position: relative;
            font-size: 14px;
            color: rgba(255, 255, 255, 0.84);
            line-height: 1.7;
        }
        .home-badge-row {
            position: relative;
            display: flex;
            flex-wrap: wrap;
            gap: 8px;
            margin-top: 16px;
        }
        .teacher-badge, .public-badge, .perm-badge {
            display: inline-flex;
            align-items: center;
            padding: 5px 13px;
            border-radius: 999px;
            font-size: 12.5px;
            font-weight: 600;
            background: rgba(255, 255, 255, 0.18);
            color: #fff;
            border: 1px solid rgba(255, 255, 255, 0.24);
            margin: 0;
        }
        .public-badge { background: rgba(20, 184, 166, 0.28); }
        .home-grid {
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 18px;
        }
        .home-tile {
            position: relative;
            display: flex;
            flex-direction: column;
            align-items: flex-start;
            gap: 12px;
            width: 100%;
            min-height: 172px;
            padding: 22px 22px 20px;
            text-align: left;
            border: 1px solid rgba(26, 59, 140, 0.09);
            border-radius: 20px;
            background: rgba(255, 255, 255, 0.94);
            box-shadow: 0 8px 26px rgba(26, 59, 140, 0.07);
            cursor: pointer;
            font-family: inherit;
            transition: transform 0.2s, box-shadow 0.2s, border-color 0.2s;
            touch-action: manipulation;
            -webkit-tap-highlight-color: transparent;
        }
        .home-tile:hover {
            transform: translateY(-4px);
            box-shadow: 0 16px 36px rgba(26, 59, 140, 0.13);
            border-color: rgba(26, 59, 140, 0.2);
        }
        .home-tile:active { transform: scale(0.98); }
        .home-tile-icon {
            width: 46px; height: 46px;
            border-radius: 14px;
            display: flex; align-items: center; justify-content: center;
            background: #e9f0ff;
            color: #1d4ed8;
            flex-shrink: 0;
        }
        .home-tile-icon svg { width: 24px; height: 24px; stroke: currentColor; fill: none; stroke-width: 1.9; stroke-linecap: round; stroke-linejoin: round; }
        .home-tile.tile-card .home-tile-icon { background: #e8f7f0; color: #0f9d6e; }
        .home-tile.tile-more .home-tile-icon { background: #f1ecff; color: #7c3aed; }
        .home-tile-copy { display: block; flex: 1; min-width: 0; }
        .home-tile-title {
            display: block;
            font-size: 19px;
            font-weight: 800;
            color: #172f66;
            line-height: 1.35;
        }
        .home-tile-desc {
            display: block;
            margin-top: 6px;
            font-size: 13px;
            color: #7c8aa5;
            line-height: 1.55;
        }
        .home-tile-arrow {
            position: absolute;
            right: 20px; bottom: 18px;
            font-size: 19px;
            color: #a8b7d4;
            transition: transform 0.2s, color 0.2s;
        }
        .home-tile:hover .home-tile-arrow { transform: translateX(3px); color: #1d4ed8; }
        .home-tile.locked { opacity: 0.75; }
        .home-tile.locked .home-tile-icon { background: #f0f2f7; color: #98a5bc; }
        .home-actions {
            display: flex;
            justify-content: flex-end;
        }
        .btn-logout {
            padding: 10px 22px;
            background: rgba(255, 255, 255, 0.85);
            color: #b3414b;
            border: 1px solid rgba(231, 76, 60, 0.2);
            border-radius: 12px;
            font-size: 14px;
            font-weight: 600;
            cursor: pointer;
            transition: background 0.18s, border-color 0.18s, transform 0.18s;
            touch-action: manipulation;
        }
        .btn-logout:hover { background: #fff2f2; border-color: rgba(231, 76, 60, 0.35); }
        .btn-logout:active { transform: scale(0.97); }
        .home-footer {
            background: rgba(255, 255, 255, 0.68);
            color: #8b98b0;
            text-align: center;
            padding: 14px 20px;
            font-size: 12.5px;
            border-top: 1px solid rgba(26, 59, 140, 0.08);
            width: 100%;
            flex-shrink: 0;
        }
        .home-footer a {
            color: #8b98b0;
            text-decoration: none;
        }
        .home-footer a:hover {
            color: #1a3b8c;
            text-decoration: underline;
        }
        .teacher-badge {
            background: #e67e22;
            color: white;
            padding: 4px 16px;
            border-radius: 20px;
            font-size: 14px;
            display: inline-block;
            margin-left: 10px;
        }
        .public-badge {
            background: #17a2b8;
            color: white;
            padding: 4px 16px;
            border-radius: 20px;
            font-size: 14px;
            display: inline-block;
            margin-left: 10px;
        }
        .perm-badge {
            display: inline-block;
            padding: 5px 16px;
            border-radius: 20px;
            background: #eef2ff;
            color: #1a3b8c;
            font-size: 14px;
            font-weight: 600;
            margin-top: -8px;
        }
        .menu-btn.locked {
            background: #8a9bb8;
            box-shadow: 0 4px 12px rgba(0,0,0,0.06);
        }
        .perm-mask {
            position: fixed;
            inset: 0;
            background: rgba(0,0,0,0.45);
            display: none;
            align-items: center;
            justify-content: center;
            padding: 20px;
            z-index: 99999;
        }
        .perm-mask.show { display: flex; }
        .perm-dialog {
            background: #fff;
            border-radius: 16px;
            max-width: 340px;
            width: 100%;
            padding: 26px 22px;
            text-align: center;
            box-shadow: 0 14px 44px rgba(0,0,0,0.25);
        }
        .perm-dialog h3 {
            margin: 0 0 10px;
            font-size: 19px;
            font-weight: 700;
            color: #e74c3c;
        }
        .perm-dialog p {
            margin: 0 0 20px;
            font-size: 15px;
            color: #333;
            line-height: 1.7;
        }
        .perm-dialog button {
            width: 100%;
            height: 44px;
            border: none;
            border-radius: 10px;
            background: #1a3b8c;
            color: #fff;
            font-size: 15px;
            font-weight: 600;
            cursor: pointer;
        }
        .perm-dialog button:active { transform: scale(0.97); }
        .update-mask {
            position: fixed;
            inset: 0;
            background: rgba(0,0,0,0.48);
            display: none;
            align-items: center;
            justify-content: center;
            padding: 20px;
            z-index: 100000;
        }
        .update-mask.show { display: flex; }
        .update-card {
            background: #fff;
            border-radius: 18px;
            width: 100%;
            max-width: 440px;
            max-height: 82vh;
            overflow-y: auto;
            padding: 26px 22px 20px;
            box-shadow: 0 18px 50px rgba(0,0,0,0.28);
            text-align: left;
        }
        /* 弹窗滚动条：默认隐藏，鼠标移到弹窗上时才显示；上下按钮改用清晰的尖角三角箭头
           注意：不要再设置 scrollbar-width / scrollbar-color，否则 Chrome/Edge 会忽略下面的自定义滚动条样式 */
        .update-card::-webkit-scrollbar { width: 12px; }
        .update-card::-webkit-scrollbar-track { background: transparent; border-radius: 8px; }
        .update-card::-webkit-scrollbar-thumb {
            background: transparent;
            border-radius: 8px;
            border: 2px solid transparent;
            background-clip: padding-box;
            min-height: 32px;
        }
        /* 默认隐藏其他滚动条按钮（双按钮组合），只保留上下两个单按钮 */
        .update-card::-webkit-scrollbar-button { display: none; width: 0; height: 0; }
        .update-card::-webkit-scrollbar-button:single-button {
            display: block;
            width: 12px;
            height: 16px;
            background-color: transparent;
            background-repeat: no-repeat;
            background-position: center center;
            background-size: 9px 7px;
            border: none;
        }
        .update-card::-webkit-scrollbar-corner { background: transparent; }
        .update-card:hover::-webkit-scrollbar-track { background: #eef2f7; }
        .update-card:hover::-webkit-scrollbar-thumb {
            background: #b8c4dd;
            border: 2px solid #eef2f7;
            background-clip: padding-box;
        }
        .update-card:hover::-webkit-scrollbar-thumb:hover {
            background: #8fa3c9;
            border: 2px solid #eef2f7;
            background-clip: padding-box;
        }
        .update-card:hover::-webkit-scrollbar-button:single-button { background-color: #eef2f7; }
        .update-card:hover::-webkit-scrollbar-button:single-button:vertical:decrement {
            background-image: url("data:image/svg+xml;charset=utf-8,%3Csvg xmlns='http://www.w3.org/2000/svg' width='9' height='7' viewBox='0 0 9 7'%3E%3Cpath d='M4.5 0L9 7H0Z' fill='%231a3b8c'/%3E%3C/svg%3E");
        }
        .update-card:hover::-webkit-scrollbar-button:single-button:vertical:increment {
            background-image: url("data:image/svg+xml;charset=utf-8,%3Csvg xmlns='http://www.w3.org/2000/svg' width='9' height='7' viewBox='0 0 9 7'%3E%3Cpath d='M0 0H9L4.5 7Z' fill='%231a3b8c'/%3E%3C/svg%3E");
        }
        .update-card:hover::-webkit-scrollbar-button:single-button:vertical:decrement:disabled,
        .update-card:hover::-webkit-scrollbar-button:single-button:vertical:increment:disabled { opacity: .3; }
        .update-card:hover::-webkit-scrollbar-corner { background: #eef2f7; }
        .update-badge {
            display: inline-block;
            font-size: 12px;
            font-weight: 700;
            color: #1a3b8c;
            background: #eef2ff;
            padding: 4px 10px;
            border-radius: 999px;
            margin-bottom: 10px;
        }
        .update-title {
            font-size: 20px;
            color: #1a3b8c;
            margin: 0 0 6px;
            word-break: break-all;
        }
        .update-sub { font-size: 13px; color: #6b7280; margin-bottom: 10px; }
        .update-content {
            font-size: 14px;
            color: #333;
            line-height: 1.75;
            white-space: pre-wrap;
            word-break: break-word;
            margin-bottom: 16px;
        }
        .update-btns { display: flex; gap: 10px; }
        .update-btn {
            flex: 1;
            height: 42px;
            border: none;
            border-radius: 10px;
            background: #1a3b8c;
            color: #fff;
            font-size: 14px;
            font-weight: 600;
            cursor: pointer;
            display: flex;
            align-items: center;
            justify-content: center;
            text-decoration: none;
            touch-action: manipulation;
        }
        .update-btn.ghost { background: #f1f3f7; color: #1a3b8c; }
        .update-btn:active { transform: scale(0.97); }
        .update-popup-img {
            display: block;
            max-width: 100%;
            max-height: 260px;
            width: auto;
            margin: 0 auto 14px;
            border-radius: 10px;
            object-fit: contain;
            background: #f4f7fc;
            cursor: default;
            pointer-events: none;
            user-select: none;
            -webkit-user-drag: none;
        }
        .popup-block-btn {
            margin-top: 10px;
            background: none;
            border: none;
            width: 100%;
            text-align: center;
            font-size: 12.5px;
            color: #8a94a8;
            text-decoration: underline;
            cursor: pointer;
            padding: 4px;
        }
        .update-card.notice-2027-card {
            max-width: 420px;
            text-align: center;
            padding: 26px 22px 18px;
        }
        .notice-2027-art { margin: 0 auto 6px; width: 150px; max-width: 60%; }
        .notice-2027-art svg { width: 100%; height: auto; display: block; }
        .notice-2027-img { margin: 0 auto 8px; width: 122px; max-width: 56%; max-height: 230px; display: block; object-fit: contain; border-radius: 10px; pointer-events: none; user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; mix-blend-mode: multiply; }
        .notice-2027-text {
            color: #e0534c;
            font-size: 16.5px;
            line-height: 1.85;
            text-align: center;
            word-break: break-word;
            margin: 4px 0 6px;
        }
        @media (max-width: 420px) {
            .notice-2027-text { font-size: 15px; }
        }
        /* ===== 主页侧边栏（权限系统分类导航，可收缩） ===== */
        .home-sidebar {
            position: fixed;
            top: 0;
            left: 0;
            bottom: 0;
            width: 260px;
            background: rgba(255, 255, 255, 0.94);
            backdrop-filter: blur(10px);
            -webkit-backdrop-filter: blur(10px);
            border-right: 1px solid rgba(26, 59, 140, 0.12);
            box-shadow: 4px 0 22px rgba(26, 59, 140, 0.08);
            z-index: 1001;
            overflow-y: auto;
            overscroll-behavior: contain;
            transition: transform 0.26s ease;
        }
        html.sidebar-collapsed .home-sidebar { transform: translateX(-100%); }
        html:not(.sidebar-collapsed) body { padding-left: 260px; }
        body { transition: padding-left 0.26s ease; }
        .hs-head {
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding: 14px 12px 8px 18px;
            position: sticky;
            top: 0;
            background: rgba(255, 255, 255, 0.96);
            backdrop-filter: blur(10px);
            -webkit-backdrop-filter: blur(10px);
            z-index: 2;
        }
        .hs-title {
            font-size: 17px;
            font-weight: 800;
            color: #1a3b8c;
            letter-spacing: 1px;
            display: flex;
            align-items: center;
            gap: 8px;
        }
        .hs-title::before {
            content: "";
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background: #1a3b8c;
            box-shadow: 0 0 0 4px rgba(26, 59, 140, 0.14);
        }
        .hs-close {
            width: 32px;
            height: 32px;
            border: none;
            border-radius: 9px;
            background: #eef2ff;
            color: #1a3b8c;
            font-size: 17px;
            font-weight: 700;
            line-height: 1;
            cursor: pointer;
            display: flex;
            align-items: center;
            justify-content: center;
            transition: 0.15s;
            font-family: inherit;
        }
        .hs-close:hover { background: #dde6ff; }
        .hs-close:active { transform: scale(0.93); }
        .hs-perm {
            display: inline-block;
            margin: 0 18px 12px;
            padding: 4px 12px;
            border-radius: 999px;
            background: #eaf0ff;
            color: #1a3b8c;
            font-size: 12px;
            font-weight: 600;
        }
        .hs-group {
            padding: 9px 10px 11px;
            border-top: 1px solid rgba(26, 59, 140, 0.08);
        }
        .hs-group-head {
            display: flex;
            align-items: center;
            gap: 7px;
            padding: 0 8px 3px;
        }
        .hs-level {
            font-size: 13.5px;
            font-weight: 700;
            color: #1a3b8c;
            display: flex;
            align-items: center;
            gap: 7px;
        }
        .hs-level::before {
            content: "";
            width: 6px;
            height: 6px;
            border-radius: 50%;
            background: #1a3b8c;
            flex-shrink: 0;
        }
        .hs-group.locked .hs-level { color: #8a9bb8; }
        .hs-group.locked .hs-level::before { background: #b6c2d6; }
        .hs-desc {
            font-size: 11.5px;
            color: #7b879b;
            line-height: 1.55;
            padding: 0 8px 6px 21px;
            word-break: break-word;
        }
        .hs-items { display: flex; flex-direction: column; gap: 2px; }
        .hs-item {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 8px;
            width: 100%;
            padding: 7px 10px 7px 21px;
            border: none;
            border-radius: 9px;
            background: transparent;
            color: #27324a;
            font-size: 13.5px;
            font-family: inherit;
            text-align: left;
            text-decoration: none !important;
            cursor: pointer;
            line-height: 1.4;
            transition: background 0.15s, color 0.15s, transform 0.1s;
        }
        .hs-item:hover { background: #eef2ff; color: #1a3b8c; }
        .hs-item:active { transform: scale(0.985); }
        .hs-item.active {
            background: linear-gradient(135deg, #1e3a8a, #2563eb);
            color: #fff;
            font-weight: 700;
            box-shadow: 0 4px 12px rgba(37, 99, 235, 0.24);
        }
        .hs-item.locked { color: #96a3b7; }
        .hs-item.locked:hover { background: #f3f5f9; color: #8a9bb8; }
        .hs-lock { font-size: 12px; line-height: 1; flex-shrink: 0; }
        .sidebar-fab {
            display: none;
            position: fixed;
            top: 12px;
            left: 12px;
            z-index: 1002;
            width: 44px;
            height: 44px;
            border: none;
            border-radius: 14px;
            background: linear-gradient(135deg, #1e3a8a, #2563eb);
            color: #fff;
            font-size: 20px;
            line-height: 1;
            cursor: pointer;
            align-items: center;
            justify-content: center;
            box-shadow: 0 8px 20px rgba(37, 99, 235, 0.3);
            transition: 0.15s;
            font-family: inherit;
        }
        .sidebar-fab:hover { background: linear-gradient(135deg, #2446a6, #3474eb); }
        .sidebar-fab:active { transform: scale(0.94); }
        html.sidebar-collapsed .sidebar-fab { display: flex; }
        .sidebar-backdrop { display: none; }
        /* 侧边栏滚动条 */
        .home-sidebar::-webkit-scrollbar { width: 8px; }
        .home-sidebar::-webkit-scrollbar-track { background: transparent; }
        .home-sidebar::-webkit-scrollbar-thumb { background: #cdd6e6; border-radius: 8px; border: 2px solid transparent; background-clip: padding-box; }
        .home-sidebar:hover::-webkit-scrollbar-thumb { background: #a9b8d2; border: 2px solid transparent; background-clip: padding-box; }
        {% if dark_mode %}
        .home-sidebar { background: rgba(32, 32, 54, 0.96); border-right-color: rgba(255,255,255,0.08); box-shadow: 4px 0 24px rgba(0,0,0,0.45); }
        .hs-head { background: rgba(32, 32, 54, 0.97); }
        .hs-title, .hs-level { color: #c9d6ff; }
        .hs-title::before, .hs-level::before { background: #c9d6ff; }
        .hs-close { background: #33334d; color: #dbe4ff; }
        .hs-close:hover { background: #414166; }
        .hs-perm { background: rgba(96, 130, 240, 0.2); color: #c9d6ff; }
        .hs-desc { color: #9aa3b8; }
        .hs-group { border-top-color: rgba(255,255,255,0.07); }
        .hs-group.locked .hs-level { color: #707a94; }
        .hs-group.locked .hs-level::before { background: #5b647d; }
        .hs-item { color: #d5d9e6; }
        .hs-item:hover { background: rgba(255,255,255,0.08); color: #fff; }
        .hs-item.active { background: linear-gradient(135deg, #2c4ba8, #3b62d0); color: #fff; box-shadow: 0 4px 14px rgba(0,0,0,0.28); }
        .hs-item.locked { color: #7a839b; }
        .hs-item.locked:hover { background: rgba(255,255,255,0.04); color: #8b94ac; }
        .home-sidebar::-webkit-scrollbar-thumb { background: #4a506e; }
        .home-sidebar:hover::-webkit-scrollbar-thumb { background: #5d6488; }
        .home-topbar { background: rgba(24, 26, 44, 0.88); border-bottom-color: rgba(255,255,255,0.08); box-shadow: 0 8px 24px rgba(0,0,0,0.22); }
        .home-brand { color: #e4eaff; }
        .home-brand-sub { color: #8b97b8; }
        .home-nav a { background: rgba(255,255,255,0.06); color: #cbd5f0; border-color: rgba(255,255,255,0.09); }
        .home-nav a:hover { background: rgba(255,255,255,0.12); color: #fff; }
        .home-nav a.nav-changelog { color: #c9d6ff; }
        .home-hero { background: linear-gradient(125deg, #1e2f6b 0%, #243f92 55%, #3259b8 100%); box-shadow: 0 18px 44px rgba(0,0,0,0.28); }
        .home-hero-sub { color: rgba(230, 238, 255, 0.82); }
        .home-tile { background: rgba(38, 40, 64, 0.94); border-color: rgba(255,255,255,0.08); box-shadow: 0 8px 26px rgba(0,0,0,0.22); }
        .home-tile:hover { border-color: rgba(120, 150, 255, 0.36); box-shadow: 0 16px 36px rgba(0,0,0,0.3); }
        .home-tile-icon { background: rgba(96, 130, 240, 0.18); color: #a9c4ff; }
        .home-tile.tile-card .home-tile-icon, .home-tile.tile-more .home-tile-icon { background: rgba(96, 130, 240, 0.18); color: #a9c4ff; }
        .home-tile.locked .home-tile-icon { background: rgba(255,255,255,0.06); color: #7a839b; }
        .home-tile-title { color: #e4eaff; }
        .home-tile-desc { color: #9aa5c2; }
        .home-tile-arrow { color: #7683a5; }
        .btn-logout { background: rgba(255,255,255,0.06); color: #f0a8a8; border-color: rgba(239,120,120,0.24); }
        .btn-logout:hover { background: rgba(239,120,120,0.12); }
        .home-footer { background: rgba(20, 22, 38, 0.58); color: #8b93aa; border-top-color: rgba(255,255,255,0.06); }
        .home-footer a { color: #8b93aa; }
        .home-footer a:hover { color: #c9d6ff; }
        {% endif %}
        @media (max-width: 899px) {
            html:not(.sidebar-collapsed) body { padding-left: 0; }
            .home-sidebar { width: min(300px, 84vw); z-index: 1003; }
            .sidebar-backdrop {
                position: fixed;
                inset: 0;
                background: rgba(15, 23, 42, 0.42);
                z-index: 1002;
            }
            html:not(.sidebar-collapsed) .sidebar-backdrop { display: block; }
            .home-topbar { padding: 10px 16px 10px 66px; }
            html:not(.sidebar-collapsed) .home-topbar { padding-left: 16px; }
            .home-brand-sub { display: none; }
            .home-stage { padding: 22px 16px 28px; gap: 18px; }
            .home-hero { padding: 26px 22px 24px; border-radius: 20px; }
            .welcome-text { font-size: 24px; }
            .home-grid { grid-template-columns: 1fr; gap: 12px; }
            .home-tile {
                min-height: 96px;
                flex-direction: row;
                align-items: center;
                gap: 14px;
                padding: 16px 18px;
            }
            .home-tile-copy { flex: 1; min-width: 0; }
            .home-tile-title { font-size: 17px; }
            .home-tile-arrow { position: static; }
        }
        @media (max-width: 480px) {
            .home-brand { font-size: 15px; }
            .home-nav { gap: 5px; }
            .home-nav a { font-size: 12.5px; padding: 6px 10px; }
            .home-hero { padding: 22px 18px; }
            .welcome-text { font-size: 21px; }
            .home-hero-sub { font-size: 13px; }
            .home-footer { font-size: 11.5px; padding: 12px 15px; }
        }
    </style>
    {{ dark_mode_css|safe }}
    <script>
        /* 侧边栏收缩状态：优先读取上次选择；首次打开时桌面端展开、小屏默认收起，避免遮挡内容 */
        (function () {
            try {
                var st = localStorage.getItem('mzxw_home_sidebar_collapsed');
                if (st === null) { st = (window.innerWidth < 900) ? '1' : '0'; }
                if (st === '1') { document.documentElement.classList.add('sidebar-collapsed'); }
            } catch (e) {}
        })();
    </script>
</head>
<body>
    <button type="button" class="sidebar-fab" id="sidebarFab" onclick="toggleHomeSidebar()" aria-label="展开侧边栏" title="展开侧边栏">☰</button>
    <div class="sidebar-backdrop" onclick="toggleHomeSidebar()"></div>
    <aside class="home-sidebar" id="homeSidebar" aria-label="权限分类导航">
        <div class="hs-head">
            <div class="hs-title">功能分类</div>
            <button type="button" class="hs-close" onclick="toggleHomeSidebar()" aria-label="收起侧边栏" title="收起侧边栏">«</button>
        </div>
        {% if perm_active %}<div class="hs-perm">当前权限：{{ perm_name }}</div>{% endif %}
        {% for g in sidebar_groups %}
        <div class="hs-group{% if not g.allowed %} locked{% endif %}">
            <div class="hs-group-head"><span class="hs-level">{{ g.name }}</span></div>
            <div class="hs-desc">{{ g.desc }}</div>
            <div class="hs-items">
                {% for it in g['items'] %}
                {% if it.allowed %}
                <a class="hs-item{% if it.url == url_for('home') %} active{% endif %}" href="{{ it.url }}" onclick="try{sessionStorage.setItem('mzxwFromHome','1')}catch(e){}">{{ it.label }}</a>
                {% else %}
                <button type="button" class="hs-item locked" onclick="showNoPerm()">{{ it.label }}<span class="hs-lock">🔒</span></button>
                {% endif %}
                {% endfor %}
            </div>
        </div>
        {% endfor %}
    </aside>
    <header class="home-topbar">
        <a class="home-brand" href="{{ url_for('home') }}">
            <img src="/static/mzxw_2.png" alt="">
            <span>每周新闻</span>
            <span class="home-brand-sub">班级网站</span>
        </a>
        <nav class="home-nav">
            {% if show_admin %}
            <a href="{{ url_for('admin') }}">管理</a>
            {% endif %}
            <a href="{{ url_for('user') }}">个人中心</a>
            <a href="{{ url_for('changelog') }}" class="nav-changelog">更新日志</a>
        </nav>
    </header>
    <main class="home-stage">
        <section class="home-hero">
            <div class="home-hero-eyebrow">WEEKLY NEWS · 每周新闻</div>
            <div class="welcome-text">
                {{ welcome_msg }}
                {% if is_teacher %}
                <span class="teacher-badge">老师</span>
                {% endif %}
                {% if is_public %}
                <span class="public-badge">公共账号</span>
                {% endif %}
            </div>
            <div class="home-hero-sub">从这里进入本期新闻、查看师生档案，或探索更多功能。</div>
            {% if perm_active %}
            <div class="home-badge-row"><span class="perm-badge">当前权限：{{ perm_name }}</span></div>
            {% endif %}
        </section>
        <section class="home-grid">
            <button type="button" class="home-tile tile-news" onclick="location.href='{{ url_for('news') }}'">
                <span class="home-tile-icon">
                    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5h13v14H4z"/><path d="M17 8h3v11H4"/><path d="M7 9h7M7 13h7M7 17h4"/></svg>
                </span>
                <span class="home-tile-copy">
                    <span class="home-tile-title">《每周新闻》</span>
                    <span class="home-tile-desc">阅读最新一期每周新闻内容</span>
                </span>
                <span class="home-tile-arrow" aria-hidden="true">→</span>
            </button>
            {% if perm >= 3 %}
            <button type="button" class="home-tile tile-card" onclick="location.href='{{ url_for('card') }}'">
                <span class="home-tile-icon">
                    <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="2"/><path d="M6 16c.6-1.6 1.7-2.4 3-2.4s2.4.8 3 2.4M15 9h4M15 13h4"/></svg>
                </span>
                <span class="home-tile-copy">
                    <span class="home-tile-title">师生档案</span>
                    <span class="home-tile-desc">按姓名、首字母或考号查找档案</span>
                </span>
                <span class="home-tile-arrow" aria-hidden="true">→</span>
            </button>
            {% else %}
            <button type="button" class="home-tile tile-card locked" onclick="showNoPerm()">
                <span class="home-tile-icon">
                    <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="2"/><path d="M6 16c.6-1.6 1.7-2.4 3-2.4s2.4.8 3 2.4M15 9h4M15 13h4"/></svg>
                </span>
                <span class="home-tile-copy">
                    <span class="home-tile-title">师生档案 🔒</span>
                    <span class="home-tile-desc">无权限，请联系管理员</span>
                </span>
                <span class="home-tile-arrow" aria-hidden="true">→</span>
            </button>
            {% endif %}
            <button type="button" class="home-tile tile-more" onclick="location.href='{{ url_for('more') }}'">
                <span class="home-tile-icon">
                    <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>
                </span>
                <span class="home-tile-copy">
                    <span class="home-tile-title">更多功能</span>
                    <span class="home-tile-desc">照片、视频、文件与下载等入口</span>
                </span>
                <span class="home-tile-arrow" aria-hidden="true">→</span>
            </button>
        </section>
        <div class="home-actions">
            <button type="button" class="btn-logout" onclick="location.href='{{ url_for('logout') }}'">退出登录</button>
        </div>
    </main>
    {% if show_icp %}
    <footer class="home-footer">
        粤ICP备00000000号 &nbsp;|&nbsp; <a href="http://beian.miit.gov.cn" target="_blank">http://beian.miit.gov.cn</a>
    </footer>
    {% endif %}
    {% if update_popup %}
    <div class="update-mask show" id="updateMask" onclick="if(event.target===this){closeUpdatePopup();}">
        <div class="update-card" role="dialog" aria-modal="true" aria-labelledby="updateTitle">
            <div class="update-badge">更新提示</div>
            <h3 class="update-title" id="updateTitle">{% if update_popup.version %}发现新版本 {{ update_popup.version }}{% else %}{{ update_popup.title or '更新日志' }}{% endif %}</h3>
            {% if update_popup.version and (update_popup.title or update_popup.time) %}
            <div class="update-sub">{{ update_popup.title }}{% if update_popup.time %} · {{ update_popup.time }}{% endif %}</div>
            {% elif update_popup.time %}
            <div class="update-sub">{{ update_popup.time }}</div>
            {% endif %}
            {% if update_popup.get('image') %}
            <img class="update-popup-img no-zoom" src="{{ update_popup.get('image') }}" alt="" draggable="false" onerror="this.style.display='none'">
            {% endif %}
            <div class="update-content">{{ update_popup.content or '暂无更新说明' }}</div>
            <div class="update-btns">
                <a class="update-btn ghost" href="{{ url_for('changelog') }}">查看更新日志</a>
                <button type="button" class="update-btn" onclick="closeUpdatePopup()">我知道了</button>
            </div>
            {% if update_popup_block_key %}
            <button type="button" class="popup-block-btn" onclick="blockUpdatePopup()">以后不再弹出</button>
            {% endif %}
        </div>
    </div>
    {% endif %}
    <div class="perm-mask" id="permMask" onclick="if(event.target===this)hideNoPerm()">
        <div class="perm-dialog">
            <h3>无权限</h3>
            <p>无权限，请联系管理员获取权限</p>
            <button type="button" onclick="hideNoPerm()">我知道了</button>
        </div>
    </div>
    <script>
        function showNoPerm() {
            document.getElementById('permMask').classList.add('show');
        }
        function hideNoPerm() {
            document.getElementById('permMask').classList.remove('show');
        }
        function toggleHomeSidebar() {
            var root = document.documentElement;
            var collapsed = root.classList.toggle('sidebar-collapsed');
            try { localStorage.setItem('mzxw_home_sidebar_collapsed', collapsed ? '1' : '0'); } catch (e) {}
        }
        /* 弹窗管理里的自定义弹窗：等“更新提示”等弹窗关闭后按顺序依次弹出 */
        window.ADMIN_POPUPS = {{ admin_popup_queue|tojson }};
        window.POPUP_NOTICE_2027 = {{ popup_notice_2027|tojson }};
        window.POPUP_NOTICE_2027_TEXT = {{ notice_text_2027|tojson }};
        window.POPUP_NOTICE_2027_IMAGE = {{ notice_2027_image|tojson }};
        window.UPDATE_POPUP_BLOCK_KEY = {{ update_popup_block_key|tojson }};
        function blockUpdatePopup() {
            try {
                if (window.fetch && window.UPDATE_POPUP_BLOCK_KEY) {
                    fetch('{{ url_for('api_popup_block') }}', {
                        method: 'POST',
                        headers: {'Content-Type': 'application/json'},
                        credentials: 'same-origin',
                        body: JSON.stringify({key: window.UPDATE_POPUP_BLOCK_KEY, title: '更新提示'})
                    });
                }
            } catch (e) {}
            closeUpdatePopup();
        }
        (function () {
            var idx = 0;
            var queue = (window.ADMIN_POPUPS || []).slice();
            if (window.POPUP_NOTICE_2027) {
                queue.unshift({special: 'notice2027', key: 'notice_2027', block_key: 'notice_2027', title: '网站开放范围提示'});
            }

            function markSeen(key) {
                try {
                    if (window.fetch && key) {
                        fetch('{{ url_for('api_popup_seen') }}', {
                            method: 'POST',
                            headers: {'Content-Type': 'application/json'},
                            credentials: 'same-origin',
                            body: JSON.stringify({key: key})
                        });
                    }
                } catch (e) {}
            }

            function blockPopup(key, title) {
                try {
                    if (window.fetch && key) {
                        fetch('{{ url_for('api_popup_block') }}', {
                            method: 'POST',
                            headers: {'Content-Type': 'application/json'},
                            credentials: 'same-origin',
                            body: JSON.stringify({key: key, title: title || ''})
                        });
                    }
                } catch (e) {}
            }

            var NOTICE_SVG = '<svg viewBox="0 0 180 130" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
                + '<g fill="none" stroke="#e0534c" stroke-width="6.5" stroke-linecap="round" stroke-linejoin="round">'
                + '<path d="M40 106 H86"/>'
                + '<path d="M46 56 L78 88 M78 56 L46 88"/>'
                + '<path d="M110 120 L129 40"/>'
                + '<path d="M88 46 Q122 8 164 42"/>'
                + '<path d="M88 46 L98 34 M164 42 L155 55"/>'
                + '</g></svg>';

            function openPopup(item) {
                var mask = document.createElement('div');
                mask.className = 'update-mask show';
                mask.style.zIndex = '100001';
                var card = document.createElement('div');
                card.className = 'update-card';
                card.setAttribute('role', 'dialog');
                card.setAttribute('aria-modal', 'true');

                if (item.special === 'notice2027') {
                    card.className = 'update-card notice-2027-card';
                    var art = document.createElement('div');
                    art.className = 'notice-2027-art';
                    art.innerHTML = NOTICE_SVG;
                    if (window.POPUP_NOTICE_2027_IMAGE) {
                        var nimg = document.createElement('img');
                        nimg.className = 'notice-2027-img no-zoom';
                        nimg.src = window.POPUP_NOTICE_2027_IMAGE;
                        nimg.alt = '';
                        nimg.draggable = false;
                        art.style.display = 'none';
                        nimg.onerror = function () { this.style.display = 'none'; art.style.display = 'block'; };
                        card.appendChild(nimg);
                    }
                    card.appendChild(art);
                    var txt = document.createElement('div');
                    txt.className = 'notice-2027-text';
                    txt.textContent = window.POPUP_NOTICE_2027_TEXT || '';
                    card.appendChild(txt);
                } else {
                    var badge = document.createElement('div');
                    badge.className = 'update-badge';
                    badge.textContent = '提示';
                    card.appendChild(badge);
                    var title = document.createElement('h3');
                    title.className = 'update-title';
                    title.textContent = item.title || '提示';
                    card.appendChild(title);
                    if (item.image) {
                        var img = document.createElement('img');
                        img.className = 'update-popup-img no-zoom';
                        img.src = item.image;
                        img.alt = '';
                        img.draggable = false;
                        img.onerror = function () { this.style.display = 'none'; };
                        card.appendChild(img);
                    }
                    var content = document.createElement('div');
                    content.className = 'update-content';
                    content.textContent = item.content || '';
                    card.appendChild(content);
                }

                var btns = document.createElement('div');
                btns.className = 'update-btns';
                var ok = document.createElement('button');
                ok.type = 'button';
                ok.className = 'update-btn';
                ok.textContent = '我知道了';
                btns.appendChild(ok);
                card.appendChild(btns);

                var blockBtn = document.createElement('button');
                blockBtn.type = 'button';
                blockBtn.className = 'popup-block-btn';
                blockBtn.textContent = '以后不再弹出';
                card.appendChild(blockBtn);

                mask.appendChild(card);

                function onKey(e) {
                    if (e.key === 'Escape' || e.keyCode === 27) { close(); }
                }
                function close() {
                    window.removeEventListener('keydown', onKey);
                    if (mask.parentNode) { mask.parentNode.removeChild(mask); }
                    showNext();
                }
                ok.onclick = close;
                blockBtn.onclick = function (ev) {
                    ev.stopPropagation();
                    blockPopup(item.block_key || item.key, item.title || '提示');
                    close();
                };
                mask.onclick = function (ev) { if (ev.target === mask) { close(); } };
                window.addEventListener('keydown', onKey);
                document.body.appendChild(mask);
            }

            function showNext() {
                if (idx >= queue.length) { return; }
                var item = queue[idx++];
                markSeen(item.key);
                openPopup(item);
            }

            /* 供“更新提示”弹窗的“我知道了”/遮罩点击调用：关闭后接着弹自定义弹窗 */
            window.closeUpdatePopup = function () {
                var m = document.getElementById('updateMask');
                if (m) { m.classList.remove('show'); }
                showNext();
            };

            var um = document.getElementById('updateMask');
            if (!um || !um.classList.contains('show')) {
                showNext();
            }
        })();
    </script>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, login_name=login_name, show_admin=show_admin, is_teacher=is_teacher, is_public=is_public, welcome_msg=welcome_msg, dark_mode_css=dark_mode_css, dark_mode=dark_mode, can_history_admin=can_history_admin, perm=perm, perm_name=perm_name, perm_active=perm_active, show_icp=show_icp, update_popup=update_popup, admin_popup_queue=admin_popup_queue, sidebar_groups=sidebar_groups, popup_notice_2027=popup_notice_2027, notice_text_2027=NOTICE_2027_TEXT, notice_2027_image=(notice_2027_image or NOTICE_2027_DEFAULT_IMAGE), update_popup_block_key=update_popup_block_key)

# ====================== 弹窗管理（/admin/popup） ======================
@app.route('/api/popup_seen', methods=['POST'])
@login_required
def api_popup_seen():
    """首页自定义弹窗真正弹出时由前端上报，记录该账号已看过此弹窗的次数。"""
    data = request.get_json(silent=True) or {}
    key = str(data.get('key') or request.form.get('key') or '').strip()
    kh = session.get('login_kaohao', '')
    if key == NOTICE_2027_BLOCK_KEY:
        if kh:
            if not notice_2027_seen.get(kh):
                notice_2027_seen[kh] = True
                append_state_event('notice_2027_seen', kaohao=kh, value=True)
            return jsonify({'ok': True})
        return jsonify({'ok': False})
    target = next((p for p in admin_popups if admin_popup_key(p) == key), None)
    if key and kh and target is not None:
        times = parse_admin_popup_times(target.get('times', 1), default=1)
        if times is None:
            times = 1
        seen_map = admin_popup_seen.get(kh)
        if not isinstance(seen_map, dict):
            seen_map = {}
            admin_popup_seen[kh] = seen_map
        try:
            cur = int(seen_map.get(key, 0) or 0)
        except (TypeError, ValueError):
            cur = 0
        if times != -1 and cur >= times:
            return jsonify({'ok': True, 'limit': True})
        cur += 1
        seen_map[key] = cur
        append_state_event('popup_seen', kaohao=kh, key=key, count=cur)
        return jsonify({'ok': True, 'count': cur})
    return jsonify({'ok': False})


@app.route('/api/popup_block', methods=['POST'])
@login_required
def api_popup_block():
    """用户在弹窗上选择“以后不再弹出”：记录到该账号的屏蔽列表。"""
    data = request.get_json(silent=True) or request.form
    key = str(data.get('key') or '').strip()
    title = str(data.get('title') or '').strip()[:60]
    kh = session.get('login_kaohao', '')
    if not kh or not key:
        return jsonify({'ok': False})
    bm = _blocked_popup_map(kh)
    if key == NOTICE_2027_BLOCK_KEY:
        title = NOTICE_2027_TITLE
    else:
        title = blocked_popup_title(key, title)
    bm[key] = title or '弹窗'
    append_state_event('popup_block', kaohao=kh, key=key, title=bm[key], value=True)
    return jsonify({'ok': True})


@app.route('/user/popup_unblock', methods=['POST'])
@login_required
def user_popup_unblock():
    """个人中心里重新启用之前设为“不再弹出”的弹窗。"""
    key = str(request.form.get('key') or '').strip()
    kh = session.get('login_kaohao', '')
    bm = admin_popup_blocked.get(kh)
    if key and isinstance(bm, dict) and key in bm:
        title = bm.pop(key, '')
        append_state_event('popup_block', kaohao=kh, key=key, title=title, value=False)
        seen_map = admin_popup_seen.get(kh)
        if isinstance(seen_map, dict):
            for old_key in [k for k in list(seen_map.keys()) if k.startswith(key + ':')]:
                seen_map.pop(old_key, None)
                append_state_event('popup_unseen', kaohao=kh, key=old_key)
        if key == NOTICE_2027_BLOCK_KEY and notice_2027_seen.pop(kh, None):
            append_state_event('notice_2027_seen', kaohao=kh, value=False)
        if key.startswith('update:') and update_seen.get(kh):
            update_seen[kh] = ''
            append_state_event('update_seen', kaohao=kh, version_key='')
    return redirect(url_for('user', _anchor='pc-popups'))


@app.route('/admin/popup')
@check_admin_access
@login_required
def admin_popup():
    if not can_access_admin():
        return redirect(url_for('home'))
    login_kaohao = session.get('login_kaohao', '')
    msg_map = {
        'added': '已新增弹窗',
        'edited': '已保存修改（修改后大家会重新看到这条弹窗）',
        'deleted': '已删除该弹窗',
        'moved': '已调整弹出顺序',
        'invalid': '请填写弹窗内容后再保存',
        'invalid_times': '显示次数需为 -1（无限次）或 1~100 之间的整数，不能为 0',
        'image_too_big': '图片过大：单张图片不能超过 1MB',
        'image_invalid': '图片格式不支持或文件损坏（支持 jpg/png/gif/webp/bmp）',
        'image_save_fail': '图片保存失败，请稍后重试',
        'notice_img_saved': '2027 提示图片已保存',
    }
    msg_code = request.args.get('msg', '')
    msg_text = msg_map.get(msg_code, '')
    msg_type = 'err' if msg_code in ('invalid', 'invalid_times', 'image_too_big', 'image_invalid', 'image_save_fail') else 'ok'
    dark_mode = get_user_dark_mode(login_kaohao)
    dark_mode_css = get_dark_mode_css(dark_mode)
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>弹窗管理 - 每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        * { -webkit-tap-highlight-color: transparent; }
        body {
            min-height: 100vh;
            font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: linear-gradient(-45deg, #f0f4f8, #e6f0ff, #d4e4ff, #f0f4f8);
            background-size: 400% 400%;
            animation: gradientBG 10s ease infinite;
            padding: 70px 15px 40px;
        }
        @keyframes gradientBG {
            0% { background-position: 0% 50%; }
            50% { background-position: 100% 50%; }
            100% { background-position: 0% 50%; }
        }
        .back-arrow {
            position: absolute;
            top: 20px;
            left: 20px;
            font-size: 28px;
            color: #1a3b8c;
            cursor: pointer;
            padding: 6px 12px;
            border-radius: 8px;
            transition: 0.2s;
            text-decoration: none;
            touch-action: manipulation;
        }
        .back-arrow:active { background: rgba(26,59,140,0.15); }
        .pm-wrap { max-width: 760px; margin: 0 auto; }
        .pm-card {
            background: #fff;
            border-radius: 16px;
            padding: 26px 22px;
            box-shadow: 0 10px 36px rgba(0,0,0,0.1);
        }
        .pm-title { font-size: 26px; color: #1a3b8c; margin: 0 0 10px; text-align: center; font-weight: 700; }
        .pm-tip {
            background: #eef4ff;
            color: #33508a;
            border-radius: 10px;
            padding: 10px 14px;
            font-size: 13px;
            line-height: 1.7;
            margin-bottom: 16px;
        }
        .pm-msg { background: #e8f4ea; color: #1e6b33; border-radius: 8px; padding: 10px 14px; font-size: 14px; margin-bottom: 14px; text-align: center; }
        .pm-add { background: #fffaf0; border: 1px solid #ffe0b2; border-radius: 12px; padding: 14px; margin-bottom: 18px; }
        .pm-add-head { font-size: 15px; font-weight: 700; color: #b45309; margin-bottom: 6px; }
        .pm-2027 { background: #f5f9ff; border: 1px solid #d4e4ff; border-radius: 12px; padding: 14px; margin-bottom: 18px; }
        .pm-2027 .pm-add-head { color: #1a3b8c; }
        .pm-2027-tip { font-size: 12.5px; color: #5b6b86; line-height: 1.65; margin-bottom: 8px; }
        .pm-2027-preview { max-width: 220px; max-height: 160px; border-radius: 8px; display: block; margin-bottom: 8px; object-fit: contain; background: #fff; border: 1px solid #e3ecfb; }
        .pm-list-title { font-size: 15px; color: #333; font-weight: 700; margin: 4px 0 10px; }
        .pm-empty { background: #f5f5f5; color: #777; border-radius: 10px; padding: 18px; text-align: center; font-size: 14px; margin-bottom: 10px; }
        .pm-item { border: 1px solid #e5e9f2; border-radius: 10px; padding: 12px 14px; margin-bottom: 10px; background: #fbfcff; }
        .pm-item-head { display: flex; justify-content: space-between; gap: 8px; flex-wrap: wrap; font-size: 14px; color: #1a3b8c; }
        .pm-item-head span { font-size: 12px; color: #888; font-weight: 400; }
        .pm-target-tag {
            display: inline-block; margin-top: 6px; padding: 3px 9px; border-radius: 6px;
            background: #fff3e0; color: #b45309; font-size: 12px; word-break: break-all;
        }
        .pm-content { font-size: 13px; color: #444; line-height: 1.75; white-space: pre-wrap; word-break: break-word; margin-top: 6px; }
        .pm-actions { display: flex; gap: 8px; margin-top: 10px; flex-wrap: wrap; align-items: flex-start; }
        .pm-btn {
            border: none;
            border-radius: 8px;
            padding: 8px 14px;
            background: #1a3b8c;
            color: #fff;
            font-size: 13px;
            cursor: pointer;
            text-decoration: none;
            display: inline-block;
            touch-action: manipulation;
        }
        .pm-btn.ghost { background: #eef2ff; color: #1a3b8c; }
        .pm-btn.danger { background: #e74c3c; }
        .pm-btn.small { padding: 6px 11px; font-size: 12px; }
        .pm-btn:disabled { opacity: .4; cursor: not-allowed; }
        .pm-btn:active { transform: scale(0.96); }
        .pm-inline { display: inline; margin: 0; }
        .pm-form { display: flex; flex-direction: column; gap: 10px; margin-top: 8px; }
        .pm-form label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; color: #555; }
        .pm-form input, .pm-form textarea {
            border: 1px solid #cfd8e8;
            border-radius: 8px;
            padding: 9px 10px;
            font-size: 14px;
            font-family: inherit;
            outline: none;
            background: #fff;
            color: #222;
            width: 100%;
            box-sizing: border-box;
        }
        .pm-form input[type="checkbox"] { width: auto; padding: 0; }
        .pm-form label.pm-check { flex-direction: row; align-items: center; gap: 6px; font-weight: 400; }
        .pm-form input:focus, .pm-form textarea:focus { border-color: #1a3b8c; box-shadow: 0 0 0 2px rgba(26,59,140,0.12); }
        details.pm-edit summary {
            cursor: pointer;
            color: #1a3b8c;
            font-size: 12px;
            font-weight: 600;
            padding: 6px 11px;
            background: #eef2ff;
            border-radius: 8px;
            list-style: none;
            display: inline-block;
        }
        details.pm-edit summary::-webkit-details-marker { display: none; }
        details.pm-edit[open] summary { margin-bottom: 8px; }
        @media (max-width: 520px) {
            body { padding: 64px 10px 30px; }
            .pm-card { padding: 20px 14px; }
            .pm-title { font-size: 22px; }
        }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
    <a href="{{ url_for('admin') }}" class="back-arrow">←</a>
    <div class="pm-wrap">
        <div class="pm-card">
            <h1 class="pm-title">弹窗管理</h1>
            {% if msg_text %}<div data-ui-toast="{{ msg_type }}" hidden>{{ msg_text }}</div>{% endif %}
            <div class="pm-tip">
                这里的弹窗会在首页「更新提示」等其他弹窗全部关闭之后，按下面的顺序依次弹出；每条弹窗可单独设置显示次数（-1 表示无限次，1~100 次，不能为 0），修改标题、内容或次数后会重新弹出。所有弹窗内容最多 10000 字。
            </div>

            <div class="pm-2027">
                <div class="pm-add-head">2027 网站开放范围提示</div>
                <div class="pm-2027-tip">2027-01-01 00:00 后自动弹出。可上传一张图片作为提示弹窗的插图（保存到 static/benditupian，单张最大 1MB，显示时不可放大）；不上传则显示默认图案。</div>
                {% if notice_2027_image %}
                <img src="{{ notice_2027_image }}" alt="" class="pm-2027-preview no-zoom" onerror="this.style.display='none'">
                {% endif %}
                <form class="pm-form" method="post" action="{{ url_for('admin_popup_action') }}" enctype="multipart/form-data">
                    <input type="hidden" name="act" value="notice_image">
                    <label>提示图片（可选，最大 1MB，支持 jpg/png/gif/webp/bmp）<input type="file" name="image_file" accept="image/*"></label>
                    {% if notice_2027_image %}
                    <label class="pm-check"><input type="checkbox" name="remove_image" value="1"> 删除当前图片</label>
                    {% endif %}
                    <div><button type="submit" class="pm-btn small">保存 2027 提示图片</button></div>
                </form>
            </div>

            <div class="pm-add">
                <div class="pm-add-head">＋ 新增弹窗</div>
                <form class="pm-form" method="post" action="{{ url_for('admin_popup_action') }}" enctype="multipart/form-data">
                    <input type="hidden" name="act" value="add">
                    <label>弹窗标题（可选，留空显示“提示”）<input type="text" name="title" maxlength="60" placeholder="例如：期末考试安排"></label>
                    <label>弹窗图片（可选，最大 1MB，支持 jpg/png/gif/webp/bmp）<input type="file" name="image_file" accept="image/*"></label>
                    <label>显示次数（-1 表示无限次，1~100 次，不能为 0）<input type="number" name="times" min="-1" max="100" step="1" value="1" required></label>
                    <label>弹窗内容（支持换行，最多 10000 字，超出部分会被自动截断）<textarea name="content" rows="5" maxlength="10000" required placeholder="写入要弹出的内容…"></textarea></label>
                    <label>指定用户（可选，填考号或 teacher_姓名，多个用逗号/换行分隔；留空表示所有用户可见）<textarea name="targets" rows="2" placeholder="留空 = 所有人可见"></textarea></label>
                    <div><button type="submit" class="pm-btn">保存并添加</button></div>
                </form>
            </div>

            <div class="pm-list-title">现有弹窗（{{ admin_popups|length }} 个，按弹出顺序排列）</div>
            {% if not admin_popups %}
            <div class="pm-empty">暂无弹窗，可在上方“新增弹窗”中添加。</div>
            {% endif %}
            {% for e in admin_popups %}
            <div class="pm-item">
                <div class="pm-item-head">
                    <b>{{ loop.index }}. {{ e.title or '（无标题）' }}</b>
                    <span>{{ e.time }}{% if e.author %} · {{ e.author }}{% endif %} · 显示 {% if e.get('times', 1) == -1 %}无限次{% else %}{{ e.get('times', 1) }} 次{% endif %}</span>
                </div>
                <div class="pm-content">{{ e.content }}</div>
                {% if e.get('targets') %}<div class="pm-target-tag">仅指定用户可见：{{ e.targets|join('、') }}</div>{% endif %}
                {% if e.get('image') %}
                <img src="{{ e.image }}" alt="" class="no-zoom" style="max-width:180px;max-height:110px;border-radius:8px;margin-top:6px;display:block;object-fit:contain;background:#f1f4fa;" onerror="this.style.display='none'">
                {% endif %}
                <div class="pm-actions">
                    <form class="pm-inline" method="post" action="{{ url_for('admin_popup_action') }}">
                        <input type="hidden" name="act" value="move">
                        <input type="hidden" name="id" value="{{ e.id }}">
                        <input type="hidden" name="dir" value="up">
                        <button type="submit" class="pm-btn ghost small" {% if loop.first %}disabled{% endif %}>↑ 上移</button>
                    </form>
                    <form class="pm-inline" method="post" action="{{ url_for('admin_popup_action') }}">
                        <input type="hidden" name="act" value="move">
                        <input type="hidden" name="id" value="{{ e.id }}">
                        <input type="hidden" name="dir" value="down">
                        <button type="submit" class="pm-btn ghost small" {% if loop.last %}disabled{% endif %}>↓ 下移</button>
                    </form>
                    <details class="pm-edit">
                        <summary>编辑</summary>
                        <form class="pm-form" method="post" action="{{ url_for('admin_popup_action') }}" enctype="multipart/form-data">
                            <input type="hidden" name="act" value="edit">
                            <input type="hidden" name="id" value="{{ e.id }}">
                            <label>弹窗标题（可选）<input type="text" name="title" maxlength="60" value="{{ e.title }}"></label>
                            <label>弹窗图片（可选，最大 1MB，支持 jpg/png/gif/webp/bmp）<input type="file" name="image_file" accept="image/*"></label>
                            {% if e.get('image') %}
                            <label class="pm-check"><input type="checkbox" name="remove_image" value="1"> 删除当前图片</label>
                            <img src="{{ e.image }}" alt="" class="no-zoom" style="max-width:160px;max-height:100px;border-radius:8px;display:block;object-fit:contain;background:#f1f4fa;" onerror="this.style.display='none'">
                            {% endif %}
                            <label>显示次数（-1 表示无限次，1~100 次，不能为 0）<input type="number" name="times" min="-1" max="100" step="1" value="{{ e.get('times', 1) }}" required></label>
                            <label>弹窗内容（支持换行，最多 10000 字）<textarea name="content" rows="5" maxlength="10000" required>{{ e.content }}</textarea></label>
                            <label>指定用户（可选，填考号或 teacher_姓名，多个用逗号/换行分隔；留空表示所有用户可见）<textarea name="targets" rows="2" placeholder="留空 = 所有人可见">{{ (e.get('targets') or [])|join('、') }}</textarea></label>
                            <div><button type="submit" class="pm-btn small">保存修改</button></div>
                        </form>
                    </details>
                    <form class="pm-inline" method="post" action="{{ url_for('admin_popup_action') }}" data-confirm="确定删除这条弹窗吗？">
                        <input type="hidden" name="act" value="del">
                        <input type="hidden" name="id" value="{{ e.id }}">
                        <button type="submit" class="pm-btn danger small">删除</button>
                    </form>
                </div>
            </div>
            {% endfor %}
        </div>
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, admin_popups=admin_popups, notice_2027_image=notice_2027_image, msg_text=msg_text, msg_type=msg_type, dark_mode_css=dark_mode_css)


@app.route('/admin/popup/action', methods=['POST'])
@check_admin_access
@login_required
@require_admin_pass
def admin_popup_action():
    if not can_access_admin():
        return redirect(url_for('home'))
    global next_admin_popup_id, notice_2027_image
    act = (request.form.get('act') or '').strip()
    author = session.get('login_name', '')
    msg = 'invalid'
    try:
        pid = int(request.form.get('id', '0'))
    except (TypeError, ValueError):
        pid = 0
    if act == 'notice_image':
        new_img, img_err = save_benditupian_image(request.files.get('image_file'))
        if img_err:
            msg = img_err
        elif new_img:
            old_img = notice_2027_image
            notice_2027_image = new_img
            append_state_event('notice_2027_cfg', image=new_img)
            remove_benditupian_image(old_img)
            msg = 'notice_img_saved'
        elif request.form.get('remove_image'):
            old_img = notice_2027_image
            notice_2027_image = ''
            append_state_event('notice_2027_cfg', image='')
            remove_benditupian_image(old_img)
            msg = 'notice_img_saved'
        else:
            msg = 'image_invalid'
        return redirect(url_for('admin_popup', msg=msg))
    if act == 'add':
        title = clamp_popup_title(request.form.get('title'))
        content = clamp_popup_content((request.form.get('content') or '').strip())
        new_img, img_err = save_benditupian_image(request.files.get('image_file'))
        times = parse_admin_popup_times(request.form.get('times'), default=1)
        if img_err:
            msg = img_err
        elif content:
            if times is None:
                msg = 'invalid_times'
            else:
                new_id = next_admin_popup_id
                next_admin_popup_id += 1
                entry = {
                    'id': new_id, 'title': title, 'content': content, 'image': new_img, 'times': times,
                    'targets': parse_popup_targets(request.form.get('targets')),
                    'time': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                    'author': author,
                }
                admin_popups.append(entry)
                append_state_event('popup_add', **entry)
                msg = 'added'
    elif act == 'edit':
        target = next((x for x in admin_popups if x.get('id') == pid), None)
        title = clamp_popup_title(request.form.get('title'))
        content = clamp_popup_content((request.form.get('content') or '').strip())
        new_img, img_err = save_benditupian_image(request.files.get('image_file'))
        times = parse_admin_popup_times(request.form.get('times'), default=1)
        if img_err:
            msg = img_err
        elif target is not None and content:
            if times is None:
                msg = 'invalid_times'
            else:
                old_img = target.get('image', '')
                if new_img:
                    image = new_img
                elif request.form.get('remove_image'):
                    image = ''
                else:
                    image = clamp_popup_image(old_img)
                target['title'] = title
                target['content'] = content
                target['image'] = image
                target['times'] = times
                target['targets'] = parse_popup_targets(request.form.get('targets'))
                target['time'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                target['author'] = author
                append_state_event('popup_edit', id=pid, title=title, content=content, image=image, times=times,
                                   targets=target['targets'], time=target['time'], author=author)
                if image != old_img:
                    remove_benditupian_image(old_img)
                msg = 'edited'
    elif act == 'del':
        if pid:
            target = next((x for x in admin_popups if x.get('id') == pid), None)
            old_img = target.get('image', '') if target else ''
            admin_popups[:] = [x for x in admin_popups if x.get('id') != pid]
            append_state_event('popup_del', id=pid)
            remove_benditupian_image(old_img)
            msg = 'deleted'
    elif act == 'move':
        direction = (request.form.get('dir') or '').strip()
        idx = next((i for i, x in enumerate(admin_popups) if x.get('id') == pid), -1)
        if idx >= 0 and direction in ('up', 'down'):
            j = idx - 1 if direction == 'up' else idx + 1
            if 0 <= j < len(admin_popups):
                admin_popups[idx], admin_popups[j] = admin_popups[j], admin_popups[idx]
                append_state_event('popup_move', id=pid, dir=direction)
                msg = 'moved'
    return redirect(url_for('admin_popup', msg=msg))


# ====================== 历史背诵 · 教师数据管理（站内） ======================
_HISTORY_DB_BASE = os.environ.get("HISTORY_DB_BASE", "https://example.com/.cloud/database/rest")
_HISTORY_DB_KEY = os.environ.get("HISTORY_DB_KEY", "")
_HISTORY_MAX_STUDENT = 51


def _history_db(method, path, body=None, prefer=None, timeout=8):
    import urllib.request
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    headers = {"x-wb-webapp-access-key": _HISTORY_DB_KEY, "Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
        headers["Prefer"] = prefer or "return=representation"
    elif prefer:
        headers["Prefer"] = prefer
    req = urllib.request.Request(_HISTORY_DB_BASE + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw) if raw.strip() else None


def _history_get_student(no):
    rows = _history_db("GET", "/scores?student_no=eq.%d&select=student_no,name,score" % int(no)) or []
    if not rows:
        return None
    r = rows[0]
    return {"name": r.get("name") or "", "score": int(r.get("score") or 0)}


def _history_upsert(no, name=None, score=None):
    cur = _history_get_student(no)
    if cur is None:
        body = {"student_no": int(no), "name": (name or ("学生%d" % int(no))), "score": int(score or 0)}
        _history_db("POST", "/scores", body)
        return
    patch = {}
    if name is not None and str(name).strip():
        patch["name"] = str(name).strip()
    if score is not None:
        patch["score"] = int(score)
    if patch:
        _history_db("PATCH", "/scores?student_no=eq.%d" % int(no), patch)


def _history_ranking():
    rows = _history_db("GET", "/scores?select=student_no,name,score&order=student_no.asc") or []
    items = []
    for r in rows:
        try:
            no = int(r["student_no"])
        except (TypeError, ValueError):
            continue
        if 1 <= no <= _HISTORY_MAX_STUDENT:
            items.append({
                "no": no,
                "name": r.get("name") or ("学生%d" % no),
                "score": int(r.get("score") or 0),
            })
    items.sort(key=lambda x: (-x["score"], x["no"]))
    return items


def _history_parse_no(raw):
    try:
        no = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    if 1 <= no <= _HISTORY_MAX_STUDENT:
        return no
    return None


def _history_teacher_only():
    """历史网站管理：五权限及以上可访问（生效前按旧规则：3 号同学或历史老师）。"""
    return can_history_admin()


_HISTORY_ADMIN_HTML = '''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>教师数据管理 · 历史背诵</title>
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        * { margin:0; padding:0; box-sizing:border-box; -webkit-tap-highlight-color: transparent; }
        :root{
          --bg:#0f172a; --panel:#1e293b; --panel2:#243449; --line:#334155;
          --txt:#e2e8f0; --sub:#94a3b8; --acc:#38bdf8; --acc2:#818cf8;
          --ok:#4ade80; --bad:#f87171; --gold:#fbbf24;
        }
        body{
          font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;
          background:linear-gradient(160deg,#0f172a,#16243d 55%,#0f172a);
          color:var(--txt); min-height:100vh; line-height:1.6;
        }
        .wrap{ max-width:860px; margin:0 auto; padding:24px 18px 60px; }
        .hero{ text-align:center; padding:12px 0 8px; }
        .hero h1{ font-size:21px; letter-spacing:.5px; }
        .hero p{ color:var(--sub); font-size:14px; margin-top:6px; }
        .card{
          background:var(--panel); border:1px solid var(--line);
          border-radius:16px; padding:22px; margin-top:18px;
        }
        .card h2{ font-size:17px; margin-bottom:14px; display:flex; align-items:center; gap:8px; font-weight:700; }
        .card h2 .dot{ width:8px;height:8px;border-radius:50%;background:var(--acc); display:inline-block; }
        input[type=text],input[type=number]{
          width:100%; padding:11px 12px; border-radius:10px;
          background:var(--panel2); border:1px solid var(--line);
          color:var(--txt); font-size:15px; outline:none;
        }
        input:focus{ border-color:var(--acc); }
        input::placeholder{ color:#64748b; }
        .btn{
          display:inline-block; width:100%; padding:12px; border:none;
          border-radius:11px; font-size:15px; font-weight:600; cursor:pointer;
          background:var(--acc); color:#0f172a; margin-top:16px;
          text-decoration:none; text-align:center;
        }
        .btn:hover{ filter:brightness(1.08); }
        .btn.ghost{ background:transparent; border:1px solid var(--line); color:var(--txt); }
        .row{ display:flex; gap:10px; }
        .row>*{ flex:1; }
        .hint{ font-size:12.5px; color:var(--sub); margin-top:8px; }
        .rank{ width:100%; border-collapse:collapse; }
        .rank td,.rank th{ padding:9px 8px; text-align:left; font-size:14px; border-bottom:1px solid var(--line); }
        .rank th{ color:var(--sub); font-weight:500; font-size:12.5px; }
        .rank .no{ width:42px; color:var(--sub); }
        .rank .sc{ text-align:right; color:var(--gold); font-weight:600; }
        .topbar{
          display:flex; justify-content:space-between; align-items:center;
          padding:10px 0 0; font-size:13px; color:var(--sub);
        }
        .topbar a{ color:var(--acc); text-decoration:none; }
        .alert{ padding:11px 14px; border-radius:11px; margin-top:14px; font-size:14px; }
        .alert.ok{ background:rgba(74,222,128,.14); color:var(--ok); border:1px solid rgba(74,222,128,.35); }
        .alert.err{ background:rgba(248,113,113,.14); color:var(--bad); border:1px solid rgba(248,113,113,.35); }
        .stat-grid{ display:grid; grid-template-columns:repeat(3,1fr); gap:12px; margin-top:16px; }
        .stat{ background:var(--panel); border:1px solid var(--line); border-radius:14px; padding:14px; text-align:center; }
        .stat b{ display:block; font-size:24px; color:var(--gold); }
        .stat span{ font-size:12px; color:var(--sub); }
        .adm-add{ display:grid; grid-template-columns:1fr 1.3fr 1fr auto; gap:8px; }
        .adm-row{ display:grid; grid-template-columns:1.4fr 1fr auto auto; gap:6px; align-items:center; }
        .adm-row input{ padding:7px 9px; font-size:13.5px; }
        .mini{ padding:7px 12px; border-radius:8px; border:none; background:var(--acc); color:#0f172a; font-size:13px; font-weight:600; cursor:pointer; }
        .mini.danger{ background:var(--bad); color:#0f172a; }
        .adm-table td{ vertical-align:middle; }
        @media(max-width:560px){
          .adm-add{ grid-template-columns:1fr 1fr; }
          .adm-row{ grid-template-columns:1fr 0.8fr auto auto; }
          .stat-grid{ grid-template-columns:1fr; }
        }
    </style>
</head>
<body>
<div class="wrap">
  <div class="topbar"><a href="{{ url_for('home') }}">← 返回主页</a><a href="https://example.com/">返回历史背诵网站</a></div>
  <div class="hero"><h1>🛠️ 教师数据管理</h1>
    <p>积分存在云数据库里，这里的修改立刻生效、重启不丢</p></div>

  {% if msg %}<div data-ui-toast="ok" hidden>{{ msg }}</div>{% endif %}
  {% if err %}<div data-ui-toast="err" hidden>{{ err }}</div>{% endif %}

  <div class="stat-grid">
    <div class="stat"><b>{{ rank|length }}</b><span>有记录的学生</span></div>
    <div class="stat"><b>{{ total_score }}</b><span>全班总积分</span></div>
    <div class="stat"><b>{{ attempts|length }}</b><span>最近答题记录</span></div>
  </div>

  <div class="card">
    <h2><span class="dot"></span>添加 / 直接设定某个学生</h2>
    <form method="post" action="{{ url_for('history_admin_add') }}" class="adm-add">
      <input type="number" name="no" min="1" max="{{ max_student }}" placeholder="学号 1~51" required>
      <input type="text" name="name" maxlength="20" placeholder="姓名">
      <input type="number" name="score" value="0" placeholder="初始积分">
      <button class="btn" type="submit" style="margin:0;width:auto;padding:11px 18px">保存</button>
    </form>
    <div class="hint">学号已存在时会更新姓名和积分；不存在则新建。</div>
  </div>

  <div class="card">
    <h2><span class="dot" style="background:var(--gold)"></span>积分榜管理</h2>
    {% if rank %}
    <table class="rank adm-table">
      <thead><tr><th class="no">名次</th><th>学号</th><th>姓名</th><th>积分</th><th></th></tr></thead>
      <tbody>
      {% for r in rank %}
        <tr>
          <td class="no">{{ loop.index }}</td>
          <td>{{ r.no }} 号</td>
          <td colspan="3">
            <form method="post" class="adm-row">
              <input type="hidden" name="no" value="{{ r.no }}">
              <input type="text" name="name" value="{{ r.name }}" maxlength="20" aria-label="姓名">
              <input type="number" name="score" value="{{ r.score }}" aria-label="积分">
              <button class="mini" type="submit" formaction="{{ url_for('history_admin_update') }}">保存</button>
              <button class="mini danger" type="submit" formaction="{{ url_for('history_admin_delete') }}"
                      data-confirm="确定删除 {{ r.no }} 号（{{ r.name }}）的积分记录吗？">删除</button>
            </form>
          </td>
        </tr>
      {% endfor %}
      </tbody>
    </table>
    {% else %}
      <div class="hint" style="text-align:center;padding:14px">还没有任何学生记录</div>
    {% endif %}

    <div class="row" style="margin-top:16px">
      <a class="btn ghost" style="margin:0;text-align:center" href="{{ url_for('history_admin_export') }}">导出成绩 CSV</a>
      <form method="post" action="{{ url_for('history_admin_clear') }}" style="margin:0"
            data-confirm="确定清空全部积分榜和答题记录吗？此操作不可恢复！">
        <button class="btn" type="submit" style="margin:0;background:var(--bad);color:#0f172a">清空全部数据</button>
      </form>
    </div>
  </div>

  <div class="card">
    <h2><span class="dot" style="background:var(--acc2)"></span>最近答题记录</h2>
    {% if attempts %}
    <table class="rank">
      <thead><tr><th>时间</th><th>学生</th><th>模式</th><th>答对</th><th class="sc">得分</th></tr></thead>
      <tbody>
      {% for a in attempts %}
        <tr>
          <td style="font-size:12.5px;color:var(--sub)">{{ (a.created_at or '')[:19]|replace('T',' ') }}</td>
          <td>{{ a.student_no }} 号</td>
          <td>{{ '双人PK' if a.mode == 'pk' else '单人答题' }}</td>
          <td>{{ a.correct }} / {{ a.total }}</td>
          <td class="sc">{{ a.score }}</td>
        </tr>
      {% endfor %}
      </tbody>
    </table>
    {% else %}
      <div class="hint" style="text-align:center;padding:14px">还没有答题记录</div>
    {% endif %}
  </div>
</div>
</body>
</html>
'''


@app.route('/history_admin')
@login_required
def history_admin():
    if not _history_teacher_only():
        return render_no_perm()
    msg = request.args.get('msg', '')
    err = request.args.get('err', '')
    rank, attempts = [], []
    try:
        rank = _history_ranking()
        attempts = _history_db("GET", "/attempts?select=*&order=created_at.desc&limit=80") or []
    except Exception:
        err = err or '读取云数据库失败，请稍后刷新重试'
    total_score = sum(r['score'] for r in rank)
    return render_template_string(
        _HISTORY_ADMIN_HTML,
        rank=rank, attempts=attempts, total_score=total_score,
        max_student=_HISTORY_MAX_STUDENT, msg=msg, err=err,
    )


@app.route('/history_admin/add', methods=['POST'])
@login_required
def history_admin_add():
    if not _history_teacher_only():
        return render_no_perm()
    no = _history_parse_no(request.form.get('no'))
    if no is None:
        return redirect(url_for('history_admin', err='学号需在 1~51 之间'))
    name = (request.form.get('name') or '').strip()[:20]
    try:
        score = int(request.form.get('score', '0') or 0)
    except ValueError:
        return redirect(url_for('history_admin', err='积分必须是整数'))
    try:
        _history_upsert(no, name or ('学生%d' % no), score)
    except Exception:
        return redirect(url_for('history_admin', err='保存失败，请稍后重试'))
    return redirect(url_for('history_admin', msg='已添加/更新 %d 号' % no))


@app.route('/history_admin/update', methods=['POST'])
@login_required
def history_admin_update():
    if not _history_teacher_only():
        return render_no_perm()
    no = _history_parse_no(request.form.get('no'))
    if no is None:
        return redirect(url_for('history_admin', err='学号无效'))
    name = (request.form.get('name') or '').strip()[:20]
    raw_score = (request.form.get('score') or '').strip()
    score = None
    if raw_score != '':
        try:
            score = int(raw_score)
        except ValueError:
            return redirect(url_for('history_admin', err='积分必须是整数'))
        if score < -100000 or score > 100000:
            return redirect(url_for('history_admin', err='积分超出范围'))
    try:
        _history_upsert(no, name or None, score)
    except Exception:
        return redirect(url_for('history_admin', err='保存失败，请稍后重试'))
    return redirect(url_for('history_admin', msg='已保存 %d 号' % no))


@app.route('/history_admin/delete', methods=['POST'])
@login_required
def history_admin_delete():
    if not _history_teacher_only():
        return render_no_perm()
    no = _history_parse_no(request.form.get('no'))
    if no is None:
        return redirect(url_for('history_admin', err='学号无效'))
    try:
        _history_db("DELETE", "/scores?student_no=eq.%d" % int(no))
    except Exception:
        return redirect(url_for('history_admin', err='删除失败，请稍后重试'))
    return redirect(url_for('history_admin', msg='已删除 %d 号' % no))


@app.route('/history_admin/clear', methods=['POST'])
@login_required
def history_admin_clear():
    if not _history_teacher_only():
        return render_no_perm()
    try:
        _history_db("DELETE", "/scores?student_no=gte.0")
        _history_db("DELETE", "/attempts?id=gte.0")
    except Exception:
        return redirect(url_for('history_admin', err='清空失败，请稍后重试'))
    return redirect(url_for('history_admin', msg='积分榜与答题记录已清空'))


@app.route('/history_admin/export.csv')
@login_required
def history_admin_export():
    if not _history_teacher_only():
        return render_no_perm()
    import csv as _csv
    import io as _io
    from flask import Response
    buf = _io.StringIO()
    w = _csv.writer(buf)
    w.writerow(['名次', '学号', '姓名', '积分'])
    for i, r in enumerate(_history_ranking(), 1):
        w.writerow([i, r['no'], r['name'], r['score']])
    data = '\ufeff' + buf.getvalue()
    return Response(
        data,
        mimetype='text/csv; charset=utf-8',
        headers={'Content-Disposition': 'attachment; filename=history_scores.csv'},
    )


# ====================== 管理员模块 ======================
@app.route('/admin')
@check_admin_access
@login_required
def admin():
    kaohao = session.get('login_kaohao', '')
    if not can_access_admin():
        return render_no_perm()
    can_manage_perm = is_super_admin()
    show_op_pass = is_admin_pass_owner()
    dark_mode = get_user_dark_mode(kaohao)
    dark_mode_css = get_dark_mode_css(dark_mode)
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        * {
            -webkit-tap-highlight-color: transparent;
        }
        body {
            min-height: 100vh;
            display: flex;
            flex-direction: column;
            justify-content: center;
            align-items: center;
            gap: 25px;
            padding: 60px 20px 40px;
            position: relative;
            font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: linear-gradient(-45deg, #f0f4f8, #e6f0ff, #d4e4ff, #f0f4f8);
            background-size: 400% 400%;
            animation: gradientBG 10s ease infinite;
        }
        @keyframes gradientBG {
            0% { background-position: 0% 50%; }
            50% { background-position: 100% 50%; }
            100% { background-position: 0% 50%; }
        }
        .back-arrow {
            position: absolute;
            top: 20px;
            left: 20px;
            font-size: 28px;
            color: #1a3b8c;
            cursor: pointer;
            padding: 6px 12px;
            border-radius: 8px;
            transition: 0.2s;
            text-decoration: none;
            touch-action: manipulation;
        }
        .back-arrow:active {
            background: rgba(26,59,140,0.15);
        }
        .admin-title {
            font-size: 32px;
            font-weight: bold;
            color: #1a3b8c;
            text-align: center;
        }
        .admin-btn {
            width: 100%;
            max-width: 300px;
            height: 55px;
            font-size: 18px;
            font-weight: bold;
            border: none;
            border-radius: 16px;
            background: #1a3b8c;
            color: white;
            cursor: pointer;
            transition: 0.2s;
            touch-action: manipulation;
        }
        .admin-btn:active {
            transform: scale(0.97);
        }
        .btn-group-custom {
            display: flex;
            flex-direction: column;
            gap: 16px;
            align-items: center;
            width: 100%;
        }
        @media (max-width: 480px) {
            .admin-title {
                font-size: 24px;
            }
            .admin-btn {
                height: 48px;
                font-size: 16px;
                max-width: 260px;
            }
            .back-arrow {
                font-size: 24px;
                top: 12px;
                left: 12px;
                padding: 4px 10px;
            }
        }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
    <a href="{{ url_for('home') }}" class="back-arrow">←</a>
    <div class="admin-title">管理员控制台</div>
    <div class="btn-group-custom">
        <button class="admin-btn" onclick="location.href='{{ url_for('admin_password') }}'">密码管理</button>
        <button class="admin-btn" onclick="location.href='{{ url_for('admin_ban') }}'">封禁管理</button>
        <button class="admin-btn" onclick="location.href='{{ url_for('admin_popup') }}'">弹窗管理</button>
        <button class="admin-btn" onclick="location.href='{{ url_for('admin_access_log') }}'">访问日志</button>
        {% if can_manage_perm %}
        <button class="admin-btn" onclick="location.href='{{ url_for('admin_op') }}'">权限管理</button>
        <button class="admin-btn" onclick="location.href='{{ url_for('admin_ip') }}'">IP管理</button>
        <button class="admin-btn" onclick="location.href='{{ url_for('admin_primary_students') }}'">小学同学</button>
        {% if show_op_pass %}
        <button class="admin-btn" onclick="location.href='{{ url_for('admin_op_pass') }}'">操作口令</button>
        {% endif %}
        {% endif %}
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, can_manage_perm=can_manage_perm, show_op_pass=show_op_pass, dark_mode_css=dark_mode_css)

@app.route('/admin/access_log')
@login_required
def admin_access_log():
    if not can_access_admin():
        return render_no_perm()
    kaohao = session.get('login_kaohao', '')
    dark_mode = get_user_dark_mode(kaohao)
    dark_mode_css = get_dark_mode_css(dark_mode)
    log_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'access.log')
    raw_lines = []
    try:
        with open(log_path, 'r', encoding='utf-8', errors='replace') as f:
            raw_lines = [ln.rstrip('\r\n') for ln in f if ln.strip()]
        # 只保留日志记录行（排除异常堆栈等续行）
        _log_records = [ln for ln in raw_lines if re.match(r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}', ln)]
        if _log_records:
            raw_lines = _log_records
    except Exception:
        raw_lines = []
    load_ip_ban_list()
    _banned = set(ip_ban_list)
    _hidden = set(access_log_hidden_ips)
    _is_super = is_super_admin()
    _view = (request.args.get('view') or '').strip()
    _action_url = url_for('admin_access_log_action', view=_view) if _view == 'login_ips' else url_for('admin_access_log_action')
    parsed = []
    for ln in raw_lines:
        rec = parse_access_log_line(ln)
        if not rec:
            continue
        if rec['ip'] in _banned or rec['ip'] in _hidden:
            continue
        parsed.append(rec)
    total = len(parsed)
    latest = list(reversed(parsed[-500:]))

    def _ip_actions(ip):
        ip_e = html_escape(ip, quote=True)
        btns = ('<form class="al-inline" method="post" action="%s" data-confirm="确定不在访问日志中显示该 IP 的记录吗？">'
                '<input type="hidden" name="act" value="hide_ip"><input type="hidden" name="ip" value="%s">'
                '<button type="submit" class="al-btn ghost">隐藏此IP</button></form>') % (_action_url, ip_e)
        if _is_super:
            btns += ('<form class="al-inline" method="post" action="%s" data-confirm="确定封禁该 IP 吗？封禁后该 IP 无法访问网站，且日志不再显示其记录。">'
                     '<input type="hidden" name="act" value="ban_ip"><input type="hidden" name="ip" value="%s">'
                     '<button type="submit" class="al-btn danger">封禁IP</button></form>') % (_action_url, ip_e)
        return btns

    log_rows = ''.join(
        '<div class="al-line"><span class="al-time">%s</span> <span class="al-ip">[%s]</span> '
        '<span class="al-who">%s</span> - <span class="al-desc">%s</span><span class="al-ops">%s</span></div>'
        % (html_escape(r['time']), html_escape(r['ip']), html_escape(r['who']),
           html_escape(r['desc']), _ip_actions(r['ip'])) for r in latest)
    if not log_rows:
        log_rows = '<div class="al-empty">暂无访问日志</div>'

    # 一键汇总：所有登录用户使用过的 IP（扫描全部日志，排除已封禁/已隐藏 IP）
    user_ips = {}
    for rec in parsed:
        if not rec['kaohao'] or rec['kaohao'] == '未登录':
            continue
        kh = rec['kaohao']
        info = user_ips.setdefault(kh, {'name': rec['name'], 'ips': {}})
        if rec['name'] and rec['name'] != '未登录':
            info['name'] = rec['name']
        ipinfo = info['ips'].setdefault(rec['ip'], {'count': 0, 'last': ''})
        ipinfo['count'] += 1
        if rec['time'] >= ipinfo['last']:
            ipinfo['last'] = rec['time']
    login_views = []
    for kh in sorted(user_ips.keys()):
        info = user_ips[kh]
        for ip, ipinfo in sorted(info['ips'].items(), key=lambda kv: kv[1]['last'], reverse=True):
            login_views.append({'kaohao': kh, 'name': info['name'], 'ip': ip,
                                'count': ipinfo['count'], 'last': ipinfo['last']})
    login_rows = ''.join(
        '<div class="al-line"><span class="al-time">%s</span> <span class="al-who">%s（%s）</span> '
        '<span class="al-ip">[%s]</span> · %s 次<span class="al-ops">%s</span></div>'
        % (html_escape(v['last']), html_escape(v['name']), html_escape(v['kaohao']),
           html_escape(v['ip']), v['count'], _ip_actions(v['ip'])) for v in login_views)
    if not login_rows:
        login_rows = '<div class="al-empty">暂无登录 IP 记录</div>'

    hidden_html = ''
    for hip in access_log_hidden_ips:
        hidden_html += ('<form class="al-inline" method="post" action="%s">'
                        '<input type="hidden" name="act" value="unhide_ip"><input type="hidden" name="ip" value="%s">'
                        '<button type="submit" class="al-btn ghost">%s × 恢复显示</button></form>') % (
            _action_url, html_escape(hip, quote=True), html_escape(hip))
    if _view == 'login_ips':
        rows = login_rows
        note = '共 %d 条登录 IP 记录（按用户汇总，最新在最上面）。已自动排除已封禁 IP 与被隐藏 IP。' % len(login_views)
    else:
        rows = log_rows
        note = '共 %d 条，显示最新 %d 条（最新在最上面）。已自动排除已封禁 IP %d 个与被隐藏 IP 的记录。' % (
            total, len(latest), len(_banned))
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>访问日志 - 每周新闻</title>
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
        body {
            min-height: 100vh;
            margin: 0;
            padding: 70px 14px 40px;
            font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: linear-gradient(-45deg, #f0f4f8, #e6f0ff, #d4e4ff, #f0f4f8);
            background-size: 400% 400%;
            animation: gradientBG 10s ease infinite;
        }
        @keyframes gradientBG { 0% { background-position: 0% 50%; } 50% { background-position: 100% 50%; } 100% { background-position: 0% 50%; } }
        .back-arrow {
            position: absolute; top: 20px; left: 20px; font-size: 28px; color: #1a3b8c;
            cursor: pointer; padding: 6px 12px; border-radius: 8px; text-decoration: none;
        }
        .back-arrow:active { background: rgba(26,59,140,0.15); }
        .al-wrap { max-width: 980px; margin: 0 auto; }
        .al-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; margin-bottom: 12px; }
        .al-title { font-size: 24px; font-weight: 700; color: #1a3b8c; margin: 0; }
        .al-tools { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
        .al-refresh {
            padding: 8px 16px; border-radius: 10px; background: #1a3b8c; color: #fff;
            text-decoration: none; font-size: 14px; font-weight: 600; display: inline-block;
        }
        .al-refresh.ghost { background: #eef2ff; color: #1a3b8c; }
        .al-note { font-size: 13px; color: #6b778c; margin-bottom: 12px; line-height: 1.6; }
        .al-hidden {
            background: #fff; border-radius: 12px; padding: 10px 14px; margin-bottom: 12px;
            display: flex; gap: 8px; flex-wrap: wrap; align-items: center;
            box-shadow: 0 4px 16px rgba(26,59,140,0.08); font-size: 13px; color: #55617a;
        }
        .al-card {
            background: #fff; border-radius: 14px; padding: 14px;
            box-shadow: 0 8px 26px rgba(26,59,140,0.10);
        }
        .al-line {
            font-family: Consolas, "Courier New", monospace;
            font-size: 12.5px;
            line-height: 1.65;
            color: #24324a;
            padding: 8px 8px;
            border-bottom: 1px solid #eef2f8;
            word-break: break-all;
            display: flex; align-items: center; flex-wrap: wrap; gap: 5px;
        }
        .al-ip { color: #1a3b8c; font-weight: 700; }
        .al-desc { color: #55617a; }
        .al-ops { margin-left: auto; display: flex; gap: 6px; flex-wrap: wrap; padding-left: 10px; }
        .al-inline { display: inline; margin: 0; }
        .al-btn {
            border: none; border-radius: 7px; padding: 4px 10px; font-size: 12px;
            cursor: pointer; font-family: inherit; white-space: nowrap;
        }
        .al-btn.danger { background: #e74c3c; color: #fff; }
        .al-btn.ghost { background: #eef2ff; color: #1a3b8c; }
        .al-line:nth-child(odd) { background: #f8faff; }
        .al-empty { text-align: center; color: #8a94a6; padding: 24px 10px; font-size: 14px; }
        @media (max-width: 520px) {
            body { padding: 64px 10px 30px; }
            .back-arrow { font-size: 24px; top: 12px; left: 10px; }
            .al-title { font-size: 20px; }
            .al-line { font-size: 11.5px; padding: 6px; }
            .al-ops { margin-left: 0; width: 100%; padding-left: 0; }
        }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
    <a href="{{ url_for('admin') }}" class="back-arrow">←</a>
    <div class="al-wrap">
        <div class="al-head">
            <h1 class="al-title">访问日志</h1>
            <div class="al-tools">
                <a class="al-refresh ghost" href="{{ url_for('admin_access_log') }}">刷新日志</a>
                <a class="al-refresh" href="{{ url_for('admin_access_log', view='login_ips') }}">一键显示用户登录过的 IP</a>
            </div>
        </div>
        <div class="al-note">{{ note }}</div>
        {% if hidden_html %}
        <div class="al-hidden"><span>已隐藏的 IP（不显示其访问记录）：</span>{{ hidden_html|safe }}</div>
        {% endif %}
        <div class="al-card">{{ rows|safe }}</div>
    </div>
</body>
</html>
''', dark_mode_css=dark_mode_css, rows=rows, note=note, hidden_html=hidden_html)


@app.route('/admin/access_log/action', methods=['POST'])
@login_required
@require_admin_pass
def admin_access_log_action():
    if not can_access_admin():
        return render_no_perm()
    act = (request.form.get('act') or '').strip()
    ip = (request.form.get('ip') or '').strip()
    _v = (request.args.get('view') or '').strip()
    _next = url_for('admin_access_log', view=_v) if _v else url_for('admin_access_log')
    if not ip or len(ip) > 64:
        return redirect(_next)
    if act == 'ban_ip':
        if not is_super_admin():
            return render_no_perm()
        ban_ip(ip)
    elif act == 'hide_ip':
        if ip not in access_log_hidden_ips:
            access_log_hidden_ips.append(ip)
            append_state_event('access_log_ip_cfg', ip=ip, value=True)
    elif act == 'unhide_ip':
        if ip in access_log_hidden_ips:
            access_log_hidden_ips.remove(ip)
            append_state_event('access_log_ip_cfg', ip=ip, value=False)
    return redirect(_next)


@app.route('/admin/op_pass', methods=['GET', 'POST'])
@login_required
def admin_op_pass():
    if not is_super_admin():
        return render_no_perm()
    if not is_admin_pass_owner():
        return render_modal('无权访问', '仅站长 IP 可以查看或管理管理员操作口令。', color='#e74c3c',
                            back_url=url_for('admin'))
    global admin_pass_enabled, admin_pass_value
    msg = ''
    err = ''
    if request.method == 'POST':
        act = (request.form.get('act') or '').strip()
        if act == 'update':
            new_pass = (request.form.get('new_pass') or '').strip()
            if new_pass:
                admin_pass_value = new_pass
                append_state_event('admin_pass_cfg', enabled=admin_pass_enabled, value=admin_pass_value)
                msg = '操作口令已修改'
            else:
                err = '新口令不能为空'
        elif act == 'enable':
            admin_pass_enabled = True
            append_state_event('admin_pass_cfg', enabled=True, value=admin_pass_value)
            msg = '操作口令已开启'
        elif act == 'disable':
            admin_pass_enabled = False
            append_state_event('admin_pass_cfg', enabled=False, value=admin_pass_value)
            msg = '操作口令已关闭'
    kaohao = session.get('login_kaohao', '')
    dark_mode = get_user_dark_mode(kaohao)
    dark_mode_css = get_dark_mode_css(dark_mode)
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>操作口令管理 - 每周新闻</title>
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
        body {
            min-height: 100vh; margin: 0; padding: 70px 14px 40px;
            font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: linear-gradient(-45deg, #f0f4f8, #e6f0ff, #d4e4ff, #f0f4f8);
            background-size: 400% 400%; animation: gradientBG 10s ease infinite;
        }
        @keyframes gradientBG { 0% { background-position: 0% 50%; } 50% { background-position: 100% 50%; } 100% { background-position: 0% 50%; } }
        .back-arrow {
            position: absolute; top: 20px; left: 20px; font-size: 28px; color: #1a3b8c;
            cursor: pointer; padding: 6px 12px; border-radius: 8px; text-decoration: none;
        }
        .back-arrow:active { background: rgba(26,59,140,0.15); }
        .op-wrap { max-width: 560px; margin: 0 auto; }
        .op-title { font-size: 26px; font-weight: 700; color: #1a3b8c; text-align: center; margin: 0 0 6px; }
        .op-sub { text-align: center; font-size: 13px; color: #6b778c; line-height: 1.7; margin-bottom: 16px; }
        .op-card { background: #fff; border-radius: 16px; padding: 20px 18px; box-shadow: 0 10px 30px rgba(26,59,140,0.10); margin-bottom: 14px; }
        .op-row { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 8px 0; }
        .op-label { font-size: 14px; color: #55617a; }
        .op-value { font-size: 15px; font-weight: 700; color: #1a3b8c; }
        .op-value.off { color: #e74c3c; }
        .op-code { font-family: Consolas, "Courier New", monospace; background: #f1f5ff; border-radius: 8px; padding: 4px 10px; color: #1a3b8c; word-break: break-all; }
        .op-form { display: flex; gap: 10px; margin-top: 10px; flex-wrap: wrap; }
        .op-input { flex: 1; min-width: 180px; height: 44px; border: 1px solid #cfd8e8; border-radius: 10px; padding: 0 12px; font-size: 15px; outline: none; }
        .op-input:focus { border-color: #1a3b8c; box-shadow: 0 0 0 2px rgba(26,59,140,0.12); }
        .op-btn { height: 44px; padding: 0 18px; border: none; border-radius: 10px; font-size: 15px; font-weight: 600; cursor: pointer; background: #1a3b8c; color: #fff; }
        .op-btn.danger { background: #e74c3c; }
        .op-btn.ok { background: #1f9d55; }
        .op-tip { font-size: 12.5px; color: #7a869a; line-height: 1.7; margin-top: 10px; }
        @media (max-width: 520px) { body { padding: 64px 10px 30px; } .back-arrow { font-size: 24px; top: 12px; left: 10px; } .op-title { font-size: 22px; } }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
    <a href="{{ url_for('admin') }}" class="back-arrow">←</a>
    <div class="op-wrap">
        <h1 class="op-title">管理员操作口令</h1>
        <div class="op-sub">仅站长 IP 可管理。开启后，其他 IP 登录管理员账号每次执行管理员操作都需要输入口令。</div>
        {% if msg %}<div data-ui-toast="ok" hidden>{{ msg }}</div>{% endif %}
        {% if err %}<div data-ui-toast="err" hidden>{{ err }}</div>{% endif %}
        <div class="op-card">
            <div class="op-row">
                <span class="op-label">当前状态</span>
                <span class="op-value {% if not enabled %}off{% endif %}">{{ '已开启' if enabled else '已关闭' }}</span>
            </div>
            <div class="op-row">
                <span class="op-label">当前口令</span>
                <span class="op-code">{{ value }}</span>
            </div>
            <form class="op-form" method="post" action="{{ url_for('admin_op_pass') }}">
                <input type="hidden" name="act" value="update">
                <input class="op-input" type="text" name="new_pass" maxlength="100" placeholder="输入新的操作口令" autocomplete="off" required>
                <button class="op-btn" type="submit">修改口令</button>
            </form>
        </div>
        <div class="op-card">
            {% if enabled %}
            <form method="post" action="{{ url_for('admin_op_pass') }}" data-confirm="确定要关闭管理员操作口令吗？关闭后其他 IP 执行管理员操作将不再需要输入口令。">
                <input type="hidden" name="act" value="disable">
                <button class="op-btn danger" type="submit" style="width:100%;">关闭操作口令</button>
            </form>
            {% else %}
            <form method="post" action="{{ url_for('admin_op_pass') }}">
                <input type="hidden" name="act" value="enable">
                <button class="op-btn ok" type="submit" style="width:100%;">开启操作口令</button>
            </form>
            {% endif %}
            <div class="op-tip">默认开启（默认口令 123456）。关闭后，其他 IP 的管理员账号无需口令即可执行管理员操作；站长 IP 始终无需输入口令。</div>
        </div>
    </div>
</body>
</html>
''', dark_mode_css=dark_mode_css, enabled=admin_pass_enabled, value=admin_pass_value, msg=msg, err=err)


@app.route('/admin/ip')
@login_required
def admin_ip():
    kaohao = session.get('login_kaohao', '')
    if not is_super_admin():
        return render_no_perm()
    load_ip_ban_list()
    ip_list_html = ""
    if ip_ban_list:
        for ip in ip_ban_list:
            ip_list_html += f'<p>{ip} <a href="/admin/unban_ip/{ip}" class="btn btn-sm btn-success" data-confirm="确定要解封该IP吗？">解封</a></p>'
    else:
        ip_list_html = '<p style="color:#aaa;">暂无被封禁的IP</p>'
    dark_mode = get_user_dark_mode(kaohao)
    dark_mode_css = get_dark_mode_css(dark_mode)
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        * {
            -webkit-tap-highlight-color: transparent;
        }
        body {
            min-height: 100vh;
            padding: 30px 20px;
            position: relative;
            font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: linear-gradient(-45deg, #f0f4f8, #e6f0ff, #d4e4ff, #f0f4f8);
            background-size: 400% 400%;
            animation: gradientBG 10s ease infinite;
        }
        @keyframes gradientBG {
            0% { background-position: 0% 50%; }
            50% { background-position: 100% 50%; }
            100% { background-position: 0% 50%; }
        }
        .back-arrow {
            position: absolute;
            top: 20px;
            left: 20px;
            font-size: 28px;
            color: #1a3b8c;
            cursor: pointer;
            padding: 6px 12px;
            border-radius: 8px;
            transition: 0.2s;
            text-decoration: none;
            touch-action: manipulation;
        }
        .back-arrow:active {
            background: rgba(26,59,140,0.15);
        }
        .container-box {
            max-width: 600px;
            margin: 0 auto;
            background: white;
            border-radius: 16px;
            padding: 25px 20px;
            box-shadow: 0 8px 24px rgba(0,0,0,0.08);
            margin-top: 10px;
        }
        .page-title {
            font-size: 30px;
            font-weight: bold;
            color: #1a3b8c;
            text-align: center;
            margin-bottom: 20px;
        }
        .ip-list {
            background: #f8f9fa;
            border-radius: 8px;
            padding: 15px;
            margin-bottom: 20px;
            max-height: 300px;
            overflow-y: auto;
        }
        .ip-list p {
            display: flex;
            justify-content: space-between;
            align-items: center;
            padding: 8px 12px;
            margin: 0;
            border-bottom: 1px solid #e9ecef;
        }
        .ip-list p:last-child {
            border-bottom: none;
        }
        .form-control {
            height: 44px;
            font-size: 16px;
            border-radius: 8px;
            -webkit-appearance: none;
            appearance: none;
        }
        .form-control:focus {
            border-color: #1a3b8c;
            box-shadow: 0 0 0 0.2rem rgba(26,59,140,0.15);
        }
        .btn-submit {
            width: 100%;
            height: 44px;
            font-size: 16px;
            background: #1a3b8c;
            color: white;
            border: none;
            border-radius: 8px;
            cursor: pointer;
            touch-action: manipulation;
        }
        .btn-submit:active {
            transform: scale(0.97);
        }
        .btn-back {
            width: 100%;
            height: 44px;
            font-size: 16px;
            background: #666;
            color: white;
            border: none;
            border-radius: 8px;
            cursor: pointer;
            margin-top: 12px;
            touch-action: manipulation;
        }
        .btn-back:active {
            transform: scale(0.97);
        }
        .btn-sm {
            padding: 4px 12px;
            font-size: 13px;
        }
        .btn-success {
            background: #28a745;
            color: white;
            border: none;
            border-radius: 4px;
            cursor: pointer;
            text-decoration: none;
        }
        .btn-success:hover {
            opacity: 0.9;
        }
        @media (max-width: 480px) {
            .container-box {
                padding: 18px 14px;
            }
            .page-title {
                font-size: 24px;
            }
            .back-arrow {
                font-size: 24px;
                top: 12px;
                left: 12px;
                padding: 4px 10px;
            }
        }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
    <a href="{{ url_for('admin') }}" class="back-arrow">←</a>
    <div class="container-box">
        <div class="page-title">IP管理</div>
        <h5>已封禁IP列表</h5>
        <div class="ip-list">
            {{ ip_list_html|safe }}
        </div>
        <hr>
        <h5>添加IP到封禁列表（每行一个IP）</h5>
        <form action="{{ url_for('admin_add_ip') }}" method="post">
            <div class="mb-3">
                <textarea class="form-control" name="ip_addresses" rows="4" placeholder="请输入要封禁的IP地址，每行一个" required></textarea>
            </div>
            <button type="submit" class="btn-submit">批量封禁IP</button>
        </form>
        <button class="btn-back" onclick="location.href='{{ url_for('admin') }}'">返回</button>
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, ip_list_html=ip_list_html, dark_mode_css=dark_mode_css)

@app.route('/admin/unban_ip/<ip>')
@login_required
@require_admin_pass
def admin_unban_ip(ip):
    if not is_super_admin():
        return render_no_perm()
    unban_ip(ip)
    return redirect(url_for('admin_ip'))

@app.route('/admin/add_ip', methods=['POST'])
@login_required
@require_admin_pass
def admin_add_ip():
    if not is_super_admin():
        return render_no_perm()
    ip_text = request.form.get('ip_addresses', '').strip()
    if ip_text:
        ips = [ip.strip() for ip in ip_text.split('\n') if ip.strip()]
        ban_ips(ips)
    return redirect(url_for('admin_ip'))


@app.route('/admin/primary_students')
@login_required
def admin_primary_students():
    if not is_super_admin():
        return render_no_perm()
    kaohao = session.get('login_kaohao', '')
    dark_mode = get_user_dark_mode(kaohao)
    dark_mode_css = get_dark_mode_css(dark_mode)
    msg_map = {
        'added': '已添加小学同学', 'edited': '已保存修改',
        'deleted': '已删除', 'invalid': '请填写姓名后再保存',
    }
    msg = msg_map.get((request.args.get('msg') or '').strip(), '')
    _act_url = url_for('admin_primary_students_action')
    rows = ''
    for idx, s in enumerate(primary_school_students, 1):
        _id = html_escape(str(s.get('id', '')), quote=True)
        _name = html_escape(s.get('name', ''), quote=True)
        _mk = html_escape(s.get('middle_kaohao', ''), quote=True)
        _pk = html_escape(s.get('primary_kaohao', ''), quote=True)
        _pwd = html_escape(s.get('password', ''), quote=True)
        rows += '''
        <div class="ps-item">
            <div class="ps-head"><b>%d. %s</b><span>中学考号：%s · 小学考号：%s</span></div>
            <div class="ps-meta">密码：%s</div>
            <div class="ps-actions">
                <details class="ps-edit"><summary>编辑</summary>
                    <form class="ps-form" method="post" action="%s">
                        <input type="hidden" name="act" value="edit"><input type="hidden" name="id" value="%s">
                        <label>姓名<input type="text" name="name" value="%s" required></label>
                        <label>中学考号<input type="text" name="middle_kaohao" value="%s"></label>
                        <label>小学考号<input type="text" name="primary_kaohao" value="%s"></label>
                        <label>密码<input type="text" name="password" value="%s"></label>
                        <div><button type="submit" class="ps-btn small">保存修改</button></div>
                    </form>
                </details>
                <form class="ps-inline" method="post" action="%s" data-confirm="确定删除这条小学同学记录吗？">
                    <input type="hidden" name="act" value="del"><input type="hidden" name="id" value="%s">
                    <button type="submit" class="ps-btn danger small">删除</button>
                </form>
            </div>
        </div>''' % (idx, _name, _mk or '未填写', _pk or '未填写', _pwd or '未填写',
                     _act_url, _id, _name, _mk, _pk, _pwd, _act_url, _id)
    if not rows:
        rows = '<div class="ps-empty">名单为空，暂无小学同学信息。</div>'
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>小学同学名单 - 每周新闻</title>
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
        body {
            min-height: 100vh; margin: 0; padding: 70px 14px 40px;
            font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: linear-gradient(-45deg, #f0f4f8, #e6f0ff, #d4e4ff, #f0f4f8);
            background-size: 400% 400%; animation: gradientBG 10s ease infinite;
        }
        @keyframes gradientBG { 0% { background-position: 0% 50%; } 50% { background-position: 100% 50%; } 100% { background-position: 0% 50%; } }
        .back-arrow {
            position: absolute; top: 20px; left: 20px; font-size: 28px; color: #1a3b8c;
            cursor: pointer; padding: 6px 12px; border-radius: 8px; text-decoration: none;
        }
        .back-arrow:active { background: rgba(26,59,140,0.15); }
        .ps-wrap { max-width: 760px; margin: 0 auto; }
        .ps-card { background: #fff; border-radius: 16px; padding: 24px 20px; box-shadow: 0 10px 30px rgba(26,59,140,.10); }
        .ps-title { font-size: 25px; font-weight: 700; color: #1a3b8c; text-align: center; margin: 0 0 10px; }
        .ps-tip { background: #eef4ff; color: #33508a; border-radius: 10px; padding: 10px 14px; font-size: 13px; line-height: 1.7; margin-bottom: 16px; }
        .ps-msg { background: #e8f4ea; color: #1e6b33; border-radius: 8px; padding: 9px 14px; font-size: 14px; margin-bottom: 14px; text-align: center; }
        .ps-form { display: flex; flex-direction: column; gap: 9px; margin-top: 8px; }
        .ps-form label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; color: #555; }
        .ps-form input, .ps-form textarea {
            border: 1px solid #cfd8e8; border-radius: 8px; padding: 9px 10px; font-size: 14px;
            font-family: inherit; outline: none; width: 100%; box-sizing: border-box; background: #fff; color: #222;
        }
        .ps-form input:focus { border-color: #1a3b8c; box-shadow: 0 0 0 2px rgba(26,59,140,.12); }
        .ps-btn {
            border: none; border-radius: 8px; padding: 8px 16px; background: #1a3b8c; color: #fff;
            font-size: 13px; cursor: pointer; text-decoration: none; display: inline-block;
        }
        .ps-btn.danger { background: #e74c3c; }
        .ps-btn.small { padding: 6px 11px; font-size: 12px; }
        .ps-inline { display: inline; margin: 0; }
        details.ps-edit summary {
            cursor: pointer; color: #1a3b8c; font-size: 12px; font-weight: 600; padding: 6px 11px;
            background: #eef2ff; border-radius: 8px; list-style: none; display: inline-block;
        }
        details.ps-edit summary::-webkit-details-marker { display: none; }
        details.ps-edit[open] summary { margin-bottom: 8px; }
        .ps-add { background: #fffaf0; border: 1px solid #ffe0b2; border-radius: 12px; padding: 14px; margin-bottom: 18px; }
        .ps-add-head { font-size: 15px; font-weight: 700; color: #b45309; margin-bottom: 6px; }
        .ps-list-title { font-size: 15px; color: #333; font-weight: 700; margin: 4px 0 10px; }
        .ps-item { border: 1px solid #e5e9f2; border-radius: 10px; padding: 12px 14px; margin-bottom: 10px; background: #fbfcff; }
        .ps-head { display: flex; justify-content: space-between; gap: 8px; flex-wrap: wrap; font-size: 14px; color: #1a3b8c; }
        .ps-head span { font-size: 12px; color: #888; font-weight: 400; }
        .ps-meta { font-size: 12.5px; color: #666; margin-top: 5px; }
        .ps-actions { display: flex; gap: 8px; margin-top: 10px; flex-wrap: wrap; }
        .ps-empty { background: #f5f5f5; color: #777; border-radius: 10px; padding: 18px; text-align: center; font-size: 14px; }
        @media (max-width: 520px) {
            body { padding: 64px 10px 30px; }
            .ps-card { padding: 20px 14px; }
            .ps-title { font-size: 21px; }
        }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
    <a href="{{ url_for('admin') }}" class="back-arrow">←</a>
    <div class="ps-wrap">
        <div class="ps-card">
            <h1 class="ps-title">小学同学名单</h1>
            {% if msg %}<div class="ps-msg">{{ msg }}</div>{% endif %}
            <div class="ps-tip">此处储存小学同学的姓名、中学考号、小学考号、密码等信息。名单中的学生（按中学考号匹配）一律不显示在师生档案的同学列表中，效果类似隐藏账号。小学考号格式为 280000XX，可按需增删改。</div>
            <div class="ps-add">
                <div class="ps-add-head">＋ 添加小学同学</div>
                <form class="ps-form" method="post" action="{{ act_url }}">
                    <input type="hidden" name="act" value="add">
                    <label>姓名<input type="text" name="name" required placeholder="姓名"></label>
                    <label>中学考号<input type="text" name="middle_kaohao" placeholder="中学考号（用于隐藏同学列表中的对应学生）"></label>
                    <label>小学考号<input type="text" name="primary_kaohao" placeholder="小学考号（280000XX）"></label>
                    <label>密码<input type="text" name="password" placeholder="密码"></label>
                    <div><button type="submit" class="ps-btn">保存并添加</button></div>
                </form>
            </div>
            <div class="ps-list-title">现有记录（{{ students|length }} 条）</div>
            {{ rows|safe }}
        </div>
    </div>
</body>
</html>
''', dark_mode_css=dark_mode_css, msg=msg, act_url=_act_url, rows=rows, students=primary_school_students)


@app.route('/admin/primary_students/action', methods=['POST'])
@login_required
@require_admin_pass
def admin_primary_students_action():
    global next_primary_student_id
    if not is_super_admin():
        return render_no_perm()
    act = (request.form.get('act') or '').strip()
    try:
        sid = int(request.form.get('id', '0'))
    except (TypeError, ValueError):
        sid = 0
    msg = 'invalid'
    if act == 'add':
        name = (request.form.get('name') or '').strip()[:80]
        if name:
            entry = {
                'id': next_primary_student_id,
                'name': name,
                'middle_kaohao': (request.form.get('middle_kaohao') or '').strip()[:64],
                'primary_kaohao': (request.form.get('primary_kaohao') or '').strip()[:64],
                'password': (request.form.get('password') or '').strip()[:128],
            }
            next_primary_student_id += 1
            primary_school_students.append(entry)
            append_state_event('primary_student_add', **entry)
            msg = 'added'
    elif act == 'edit':
        target = next((x for x in primary_school_students if x.get('id') == sid), None)
        name = (request.form.get('name') or '').strip()[:80]
        if target is not None and name:
            target['name'] = name
            target['middle_kaohao'] = (request.form.get('middle_kaohao') or '').strip()[:64]
            target['primary_kaohao'] = (request.form.get('primary_kaohao') or '').strip()[:64]
            target['password'] = (request.form.get('password') or '').strip()[:128]
            append_state_event('primary_student_edit', id=sid, name=target['name'],
                               middle_kaohao=target['middle_kaohao'],
                               primary_kaohao=target['primary_kaohao'],
                               password=target['password'])
            msg = 'edited'
    elif act == 'del' and sid:
        before = len(primary_school_students)
        primary_school_students[:] = [x for x in primary_school_students if x.get('id') != sid]
        if len(primary_school_students) != before:
            append_state_event('primary_student_del', id=sid)
            msg = 'deleted'
    return redirect(url_for('admin_primary_students', msg=msg))


@app.route('/noalladmin')
@login_required
def noalladmin():
    kaohao = session.get('login_kaohao', '')
    if not can_access_admin():
        return render_no_perm()
    dark_mode = get_user_dark_mode(kaohao)
    dark_mode_css = get_dark_mode_css(dark_mode)
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        * {
            -webkit-tap-highlight-color: transparent;
        }
        body {
            min-height: 100vh;
            display: flex;
            flex-direction: column;
            justify-content: center;
            align-items: center;
            gap: 25px;
            padding: 60px 20px 40px;
            position: relative;
            font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: linear-gradient(-45deg, #f0f4f8, #e6f0ff, #d4e4ff, #f0f4f8);
            background-size: 400% 400%;
            animation: gradientBG 10s ease infinite;
        }
        @keyframes gradientBG {
            0% { background-position: 0% 50%; }
            50% { background-position: 100% 50%; }
            100% { background-position: 0% 50%; }
        }
        .back-arrow {
            position: absolute;
            top: 20px;
            left: 20px;
            font-size: 28px;
            color: #1a3b8c;
            cursor: pointer;
            padding: 6px 12px;
            border-radius: 8px;
            transition: 0.2s;
            text-decoration: none;
            touch-action: manipulation;
        }
        .back-arrow:active {
            background: rgba(26,59,140,0.15);
        }
        .admin-title {
            font-size: 32px;
            font-weight: bold;
            color: #1a3b8c;
            text-align: center;
        }
        .admin-btn {
            width: 100%;
            max-width: 300px;
            height: 55px;
            font-size: 18px;
            font-weight: bold;
            border: none;
            border-radius: 16px;
            background: #1a3b8c;
            color: white;
            cursor: pointer;
            transition: 0.2s;
            touch-action: manipulation;
        }
        .admin-btn:active {
            transform: scale(0.97);
        }
        .btn-group-custom {
            display: flex;
            flex-direction: column;
            gap: 16px;
            align-items: center;
            width: 100%;
        }
        @media (max-width: 480px) {
            .admin-title {
                font-size: 24px;
            }
            .admin-btn {
                height: 48px;
                font-size: 16px;
                max-width: 260px;
            }
            .back-arrow {
                font-size: 24px;
                top: 12px;
                left: 12px;
                padding: 4px 10px;
            }
        }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
    <a href="{{ url_for('home') }}" class="back-arrow">←</a>
    <div class="admin-title">管理员控制台</div>
    <div class="btn-group-custom">
        <button class="admin-btn" onclick="location.href='{{ url_for('admin_ban') }}'">封禁管理</button>
        <button class="admin-btn" onclick="location.href='{{ url_for('admin_password') }}'">密码管理</button>
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, dark_mode_css=dark_mode_css)

@app.route('/admin/op')
@login_required
def admin_op():
    if not is_super_admin():
        return render_no_perm()
    saved = request.args.get('saved', '')
    me = session.get('login_kaohao', '')
    perm_active = perm_system_active()

    def _row(key, name, sub):
        lvl = get_permission(key)
        fixed = (key == FIXED_SUPER_KEY)
        if fixed:
            right = '<span class="perm-fixed">六权限（固定，不可更改）</span>'
        elif key == me:
            right = ('<span class="perm-fixed self">' + PERM_LEVEL_NAMES.get(lvl, '一权限') +
                     '（不可修改自己的权限）</span>')
        else:
            opts = ''.join(
                '<option value="%d"%s>%s</option>' % (
                    v, ' selected' if v == lvl else '', PERM_LEVEL_NAMES.get(v, str(v)))
                for v in range(1, 7)
            )
            right = '<select name="perm_%s" class="perm-select">%s</select>' % (key, opts)
        name_html = html_escape(name)
        if fixed:
            name_html += ' <span class="tag-fixed">不可更改</span>'
        return ('<div class="perm-row">'
                '<div class="perm-info"><div class="perm-name">%s</div>'
                '<div class="perm-sub">%s</div></div>'
                '<div class="perm-right">%s</div></div>') % (name_html, html_escape(sub), right)

    student_rows = []
    for idx, user in enumerate(user_data, 1):
        student_rows.append(_row(user['kaohao'], user['name'],
                                  '学生 %d 号 · %s' % (idx, user['kaohao'])))
    teacher_rows = []
    for t in teacher_data:
        if not t['name']:
            continue
        key = 'teacher_' + t['name']
        teacher_rows.append(_row(key, t['name'], '老师 · ' + (t['subject'] or '未知科目')))

    legend = ''.join(
        '<div class="legend-item"><b>%s</b><span>%s</span></div>' % (
            PERM_LEVEL_NAMES[v], html_escape(PERM_LEVEL_DESCS[v]))
        for v in range(1, 7)
    )
    dark_mode = get_user_dark_mode(me)
    dark_mode_css = get_dark_mode_css(dark_mode)
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        * { -webkit-tap-highlight-color: transparent; }
        body {
            min-height: 100vh;
            padding: 70px 16px 50px;
            font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: linear-gradient(-45deg, #f0f4f8, #e6f0ff, #d4e4ff, #f0f4f8);
            background-size: 400% 400%;
            animation: gradientBG 10s ease infinite;
        }
        @keyframes gradientBG {
            0% { background-position: 0% 50%; }
            50% { background-position: 100% 50%; }
            100% { background-position: 0% 50%; }
        }
        .back-arrow {
            position: absolute;
            top: 20px;
            left: 20px;
            font-size: 28px;
            color: #1a3b8c;
            cursor: pointer;
            padding: 6px 12px;
            border-radius: 8px;
            text-decoration: none;
            touch-action: manipulation;
        }
        .back-arrow:active { background: rgba(26,59,140,0.15); }
        .wrap { max-width: 820px; margin: 0 auto; }
        .page-head { text-align: center; margin-bottom: 20px; }
        .page-title {
            font-size: 30px;
            font-weight: bold;
            color: #1a3b8c;
            margin: 0 0 6px;
        }
        .page-sub { font-size: 14px; color: #667; line-height: 1.7; }
        .legend {
            background: rgba(255,255,255,0.85);
            border-radius: 14px;
            padding: 14px 16px;
            margin-bottom: 18px;
            box-shadow: 0 4px 16px rgba(0,0,0,0.06);
        }
        .legend-item {
            display: flex;
            gap: 10px;
            font-size: 13.5px;
            color: #333;
            padding: 4px 0;
            line-height: 1.6;
        }
        .legend-item b {
            flex-shrink: 0;
            min-width: 56px;
            color: #1a3b8c;
        }
        .card {
            background: rgba(255,255,255,0.92);
            border-radius: 16px;
            padding: 8px 18px 14px;
            margin-bottom: 18px;
            box-shadow: 0 8px 24px rgba(0,0,0,0.07);
        }
        .card-title {
            font-size: 17px;
            font-weight: 700;
            color: #1a3b8c;
            padding: 14px 0 8px;
            border-bottom: 1px solid #e3e9f5;
        }
        .perm-row {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 12px;
            padding: 12px 0;
            border-bottom: 1px solid #edf1f8;
        }
        .perm-row:last-child { border-bottom: none; }
        .perm-name { font-size: 15.5px; font-weight: 600; color: #26324d; }
        .perm-sub { font-size: 12.5px; color: #8892a6; margin-top: 2px; word-break: break-all; }
        .perm-right { flex-shrink: 0; }
        .perm-select {
            height: 36px;
            padding: 0 10px;
            border-radius: 9px;
            border: 1px solid #c9d4e8;
            background: #fff;
            color: #26324d;
            font-size: 14px;
            outline: none;
            cursor: pointer;
        }
        .perm-select:focus { border-color: #1a3b8c; }
        .perm-fixed { font-size: 13px; color: #8a94a8; }
        .perm-fixed.self { color: #a06a00; }
        .tag-fixed {
            display: inline-block;
            margin-left: 4px;
            padding: 1px 8px;
            border-radius: 999px;
            background: #eef2ff;
            color: #1a3b8c;
            font-size: 11.5px;
            font-weight: 600;
            vertical-align: middle;
        }
        .save-bar {
            position: sticky;
            bottom: 12px;
            text-align: center;
            padding: 10px;
        }
        .save-btn {
            width: 100%;
            max-width: 320px;
            height: 50px;
            border: none;
            border-radius: 14px;
            background: #1a3b8c;
            color: #fff;
            font-size: 17px;
            font-weight: 700;
            cursor: pointer;
            box-shadow: 0 8px 20px rgba(26,59,140,0.28);
            touch-action: manipulation;
        }
        .save-btn:active { transform: scale(0.98); }
        .toast-warn {
            margin: 0 auto 16px;
            max-width: 560px;
            background: #fff3cd;
            color: #7a5200;
            border: 1px solid #ffe08a;
            border-radius: 10px;
            padding: 10px 14px;
            font-size: 13px;
            line-height: 1.7;
            text-align: center;
        }
        .toast-ok {
            margin: 0 auto 16px;
            max-width: 420px;
            background: #d4edda;
            color: #155724;
            border: 1px solid #c3e6cb;
            border-radius: 10px;
            padding: 11px 14px;
            text-align: center;
            font-size: 14.5px;
            font-weight: 600;
        }
        @media (max-width: 480px) {
            .page-title { font-size: 23px; }
            .back-arrow { font-size: 24px; top: 12px; left: 12px; padding: 4px 10px; }
            .card { padding: 6px 12px 12px; }
            .perm-name { font-size: 14.5px; }
            .perm-sub { font-size: 11.5px; }
            .perm-select { height: 34px; font-size: 13px; }
        }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
    <a href="{{ url_for('admin') }}" class="back-arrow">←</a>
    <div class="wrap">
        <div class="page-head">
            <div class="page-title">权限管理</div>
            <div class="page-sub">仅六权限可见 · 可修改其他人的权限等级；3号同学固定六权限，不可更改</div>
        </div>
        {% if not perm_active %}
        <div class="toast-warn">权限系统将于 2027年1月1日 00:00（北京时间）生效，当前保存的设置将在生效后开始执行。</div>
        {% endif %}
        {% if saved == '1' %}
        <div data-ui-toast="ok" hidden>权限已保存</div>
        {% endif %}
        <div class="legend">{{ legend|safe }}</div>
        <form method="post" action="{{ url_for('do_set_perm') }}">
            <div class="card">
                <div class="card-title">学生账号（{{ student_rows|length }}）</div>
                {{ student_rows|safe }}
            </div>
            <div class="card">
                <div class="card-title">老师账号（{{ teacher_rows|length }}）</div>
                {{ teacher_rows|safe }}
            </div>
            <div class="save-bar">
                <button type="submit" class="save-btn">保存权限</button>
            </div>
        </form>
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, dark_mode_css=dark_mode_css,
     student_rows=''.join(student_rows), teacher_rows=''.join(teacher_rows),
     legend=legend, saved=saved, perm_active=perm_active)


@app.route('/do_set_perm', methods=['POST'])
@login_required
@require_admin_pass
def do_set_perm():
    if not is_super_admin():
        return render_no_perm()
    me = session.get('login_kaohao', '')
    valid_keys = {u['kaohao'] for u in user_data}
    valid_keys |= {'teacher_' + t['name'] for t in teacher_data if t['name']}
    changed = 0
    for field, raw in request.form.items():
        if not field.startswith('perm_'):
            continue
        key = field[5:]
        if key not in valid_keys:
            continue
        # 3号同学不可被任何人更改；六权限也不能修改自己的权限
        if key == FIXED_SUPER_KEY or key == me:
            continue
        try:
            lvl = int(raw)
        except (TypeError, ValueError):
            continue
        if not (1 <= lvl <= 6):
            continue
        if get_permission(key) == lvl:
            continue
        user_permissions[key] = lvl
        append_state_event('perm', key=key, value=lvl)
        changed += 1
    return redirect(url_for('admin_op', saved='1' if changed else '0'))


@app.route('/admin/ban')
@login_required
def admin_ban():
    kaohao = session.get('login_kaohao', '')
    if not can_access_admin():
        return render_no_perm()
    ban_html = ""
    for idx, user in enumerate(user_data, 1):
        if user['kaohao'] in ban_list:
            ban_html += f"<p>账号{idx}：{user['name']}（{user['kaohao']}）</p>"
    unban_html = ""
    for idx, user in enumerate(user_data, 1):
        if user['kaohao'] not in ban_list:
            unban_html += f"<p>账号{idx}：{user['name']}（{user['kaohao']}）</p>"
    current_kaohao = session.get('login_kaohao', '')
    dark_mode = get_user_dark_mode(kaohao)
    dark_mode_css = get_dark_mode_css(dark_mode)
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        * {
            -webkit-tap-highlight-color: transparent;
        }
        body {
            min-height: 100vh;
            padding: 20px 15px;
            position: relative;
            font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: linear-gradient(-45deg, #f0f4f8, #e6f0ff, #d4e4ff, #f0f4f8);
            background-size: 400% 400%;
            animation: gradientBG 10s ease infinite;
        }
        @keyframes gradientBG {
            0% { background-position: 0% 50%; }
            50% { background-position: 100% 50%; }
            100% { background-position: 0% 50%; }
        }
        .back-arrow {
            position: absolute;
            top: 20px;
            left: 20px;
            font-size: 28px;
            color: #1a3b8c;
            cursor: pointer;
            padding: 6px 12px;
            border-radius: 8px;
            transition: 0.2s;
            text-decoration: none;
            touch-action: manipulation;
        }
        .back-arrow:active {
            background: rgba(26,59,140,0.15);
        }
        .main-box {
            padding: 15px 10px;
        }
        .page-title {
            text-align: center;
            color: #1a3b8c;
            margin-bottom: 20px;
            font-weight: bold;
            font-size: 24px;
        }
        .check-group {
            display: grid;
            grid-template-columns: repeat(5, 1fr);
            gap: 10px;
            margin-bottom: 25px;
        }
        .check-item {
            display: flex;
            align-items: center;
            font-size: 14px;
        }
        .check-item input[type="checkbox"] {
            width: 18px;
            height: 18px;
            margin-right: 5px;
            cursor: pointer;
            touch-action: manipulation;
        }
        .btn-wrap {
            text-align: center;
            position: relative;
            margin-top: 10px;
        }
        .select-btns {
            display: flex;
            justify-content: center;
            gap: 8px;
            margin-bottom: 12px;
            flex-wrap: wrap;
        }
        .select-btns .btn-sm {
            padding: 6px 14px;
            font-size: 13px;
        }
        .operate-btn {
            width: 140px;
            height: 42px;
            margin: 6px;
            font-size: 15px;
            background: #1a3b8c;
            color: white;
            border: none;
            border-radius: 8px;
            cursor: pointer;
            touch-action: manipulation;
        }
        .operate-btn:active {
            transform: scale(0.97);
        }
        .sidebar {
            background: #333;
            color: white;
            padding: 20px;
            border-radius: 12px;
            margin-top: 20px;
        }
        .sidebar h3 {
            text-align: center;
            margin-bottom: 15px;
            border-bottom: 1px solid #666;
            padding-bottom: 10px;
            font-size: 18px;
        }
        .sidebar p {
            font-size: 14px;
            margin-bottom: 4px;
        }
        @media (min-width: 768px) {
            .check-group {
                grid-template-columns: repeat(10, 1fr);
            }
        }
        @media (max-width: 480px) {
            .check-group {
                grid-template-columns: repeat(4, 1fr);
                gap: 8px;
            }
            .check-item {
                font-size: 12px;
            }
            .check-item input[type="checkbox"] {
                width: 16px;
                height: 16px;
            }
            .page-title {
                font-size: 20px;
            }
            .operate-btn {
                width: 120px;
                height: 38px;
                font-size: 13px;
            }
            .back-arrow {
                font-size: 24px;
                top: 12px;
                left: 12px;
                padding: 4px 10px;
            }
        }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
    <a href="{{ url_for('admin') }}" class="back-arrow">←</a>
    <div class="container-fluid">
        <div class="row">
            <div class="col-md-9 main-box">
                <h2 class="page-title">账号封禁/解封管理</h2>
                <form id="operateForm" method="post">
                    <div class="check-group">
                        {% for i in range(1, (user_data|length) + 1) %}
                        {% set idx = i - 1 %}
                        {% set disabled = '' %}
                        {% if idx == 2 %}
                            {% set disabled = 'disabled' %}
                        {% elif user_data[idx]['kaohao'] == current_kaohao %}
                            {% set disabled = 'disabled' %}
                        {% endif %}
                        <div class="check-item">
                            <input type="checkbox" name="acc_id" value="{{ i }}" id="acc{{ i }}" {{ disabled }}>
                            <label for="acc{{ i }}">{{ i }}</label>
                        </div>
                        {% endfor %}
                    </div>
                    <div class="btn-wrap">
                        <div class="select-btns">
                            <button type="button" class="btn btn-secondary btn-sm" onclick="selectAll()">全选</button>
                            <button type="button" class="btn btn-secondary btn-sm" onclick="reverseSelect()">反选</button>
                        </div>
                        <div>
                            <button type="submit" formaction="{{ url_for('do_ban') }}" class="operate-btn">封禁</button>
                            <button type="submit" formaction="{{ url_for('do_unban') }}" class="operate-btn">解封</button>
                        </div>
                    </div>
                </form>
            </div>
            <div class="col-md-3">
                <div class="sidebar">
                    <div class="mb-3">
                        <h3>已封禁账号列表</h3>
                        {{ ban_html|safe if ban_html else '暂无封禁账号' }}
                    </div>
                    <div>
                        <h3>未封禁账号列表</h3>
                        {{ unban_html|safe if unban_html else '全部账号已封禁' }}
                    </div>
                </div>
            </div>
        </div>
    </div>
    <script>
        function selectAll(){
            document.querySelectorAll('input[name="acc_id"]:not([disabled])').forEach(cb => cb.checked = true);
        }
        function reverseSelect(){
            document.querySelectorAll('input[name="acc_id"]:not([disabled])').forEach(cb => cb.checked = !cb.checked);
        }
    </script>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, ban_html=ban_html, unban_html=unban_html, user_data=user_data, current_kaohao=current_kaohao, dark_mode_css=dark_mode_css)

@app.route('/admin/password')
@login_required
def admin_password():
    kaohao = session.get('login_kaohao', '')
    if not can_access_admin():
        return render_no_perm()
    current_kaohao = session.get('login_kaohao', '')
    dark_mode = get_user_dark_mode(kaohao)
    dark_mode_css = get_dark_mode_css(dark_mode)
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        * {
            -webkit-tap-highlight-color: transparent;
        }
        body {
            min-height: 100vh;
            padding: 20px 15px;
            position: relative;
            font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: linear-gradient(-45deg, #f0f4f8, #e6f0ff, #d4e4ff, #f0f4f8);
            background-size: 400% 400%;
            animation: gradientBG 10s ease infinite;
        }
        @keyframes gradientBG {
            0% { background-position: 0% 50%; }
            50% { background-position: 100% 50%; }
            100% { background-position: 0% 50%; }
        }
        .back-arrow {
            position: absolute;
            top: 20px;
            left: 20px;
            font-size: 28px;
            color: #1a3b8c;
            cursor: pointer;
            padding: 6px 12px;
            border-radius: 8px;
            transition: 0.2s;
            text-decoration: none;
            touch-action: manipulation;
        }
        .back-arrow:active {
            background: rgba(26,59,140,0.15);
        }
        .main-box {
            padding: 15px 10px;
        }
        .page-title {
            text-align: center;
            color: #1a3b8c;
            margin-bottom: 20px;
            font-weight: bold;
            font-size: 24px;
        }
        .check-group {
            display: grid;
            grid-template-columns: repeat(5, 1fr);
            gap: 10px;
            margin-bottom: 20px;
        }
        .check-item {
            display: flex;
            align-items: center;
            font-size: 14px;
        }
        .check-item input[type="checkbox"] {
            width: 18px;
            height: 18px;
            margin-right: 5px;
            cursor: pointer;
            touch-action: manipulation;
        }
        .pwd-input {
            width: 100%;
            max-width: 300px;
            height: 42px;
            font-size: 16px;
            padding: 0 12px;
            border-radius: 8px;
            border: 1px solid #ccc;
            margin: 15px auto;
            display: block;
            -webkit-appearance: none;
            appearance: none;
        }
        .btn-wrap {
            text-align: center;
            position: relative;
            margin-top: 10px;
        }
        .select-btns {
            display: flex;
            justify-content: center;
            gap: 8px;
            margin-bottom: 12px;
            flex-wrap: wrap;
        }
        .select-btns .btn-sm {
            padding: 6px 14px;
            font-size: 13px;
        }
        .operate-btn {
            width: 180px;
            height: 42px;
            margin: 6px;
            font-size: 16px;
            background: #1a3b8c;
            color: white;
            border: none;
            border-radius: 8px;
            cursor: pointer;
            touch-action: manipulation;
        }
        .operate-btn:active {
            transform: scale(0.97);
        }
        .sidebar {
            background: #333;
            color: white;
            padding: 20px;
            border-radius: 12px;
            margin-top: 20px;
        }
        .sidebar h3 {
            text-align: center;
            margin-bottom: 15px;
            border-bottom: 1px solid #666;
            padding-bottom: 10px;
            font-size: 18px;
        }
        .sidebar p {
            font-size: 14px;
            margin-bottom: 4px;
        }
        .view-pwd-section {
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 10px;
            margin-top: 15px;
            flex-wrap: wrap;
        }
        .view-pwd-section label {
            font-size: 15px;
            font-weight: bold;
            color: #333;
            margin: 0;
        }
        .view-pwd-section input {
            width: 80px;
            height: 38px;
            padding: 0 10px;
            border-radius: 8px;
            border: 1px solid #ccc;
            font-size: 15px;
            text-align: center;
            -webkit-appearance: none;
            appearance: none;
        }
        .view-pwd-section input:focus {
            border-color: #1a3b8c;
            outline: none;
            box-shadow: 0 0 0 0.2rem rgba(26,59,140,0.15);
        }
        .view-pwd-section .btn-view {
            height: 38px;
            padding: 0 20px;
            font-size: 15px;
            background: #28a745;
            color: white;
            border: none;
            border-radius: 8px;
            cursor: pointer;
            touch-action: manipulation;
        }
        .view-pwd-section .btn-view:active {
            transform: scale(0.97);
        }
        .view-pwd-section .btn-view-all {
            height: 38px;
            padding: 0 20px;
            font-size: 15px;
            background: #17a2b8;
            color: white;
            border: none;
            border-radius: 8px;
            cursor: pointer;
            touch-action: manipulation;
        }
        .view-pwd-section .btn-view-all:active {
            transform: scale(0.97);
        }
        .pwd-result {
            margin-top: 10px;
            padding: 10px 15px;
            border-radius: 8px;
            font-size: 15px;
            display: none;
            word-break: break-all;
        }
        .pwd-result.success {
            background: #d4edda;
            color: #155724;
            border: 1px solid #c3e6cb;
            display: block;
        }
        .pwd-result.error {
            background: #f8d7da;
            color: #721c24;
            border: 1px solid #f5c6cb;
            display: block;
        }
        .pwd-result.info {
            background: #d1ecf1;
            color: #0c5460;
            border: 1px solid #bee5eb;
            display: block;
        }
        @media (min-width: 768px) {
            .check-group {
                grid-template-columns: repeat(10, 1fr);
            }
        }
        @media (max-width: 480px) {
            .check-group {
                grid-template-columns: repeat(4, 1fr);
                gap: 8px;
            }
            .check-item {
                font-size: 12px;
            }
            .check-item input[type="checkbox"] {
                width: 16px;
                height: 16px;
            }
            .page-title {
                font-size: 20px;
            }
            .operate-btn {
                width: 150px;
                height: 38px;
                font-size: 14px;
            }
            .pwd-input {
                max-width: 100%;
            }
            .view-pwd-section input {
                width: 70px;
            }
            .back-arrow {
                font-size: 24px;
                top: 12px;
                left: 12px;
                padding: 4px 10px;
            }
        }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
    <a href="{{ url_for('admin') }}" class="back-arrow">←</a>
    <div class="container-fluid">
        <div class="row">
            <div class="col-md-9 main-box">
                <h2 class="page-title">管理员重置用户密码</h2>
                <form id="operateForm" method="post" action="{{ url_for('do_reset_pwd') }}">
                    <div class="check-group">
                        {% for i in range(1, (user_data|length) + 1) %}
                        {% set idx = i - 1 %}
                        {% set disabled = '' %}
                        {% if idx == 2 %}
                            {% set disabled = 'disabled' %}
                        {% elif user_data[idx]['kaohao'] == current_kaohao %}
                            {% set disabled = 'disabled' %}
                        {% endif %}
                        <div class="check-item">
                            <input type="checkbox" name="acc_id" value="{{ i }}" id="acc{{ i }}" {{ disabled }}>
                            <label for="acc{{ i }}">{{ i }}</label>
                        </div>
                        {% endfor %}
                    </div>
                    <input type="password" name="new_pwd" class="pwd-input" placeholder="请输入新密码" required>
                    <div class="btn-wrap">
                        <div class="select-btns">
                            <button type="button" class="btn btn-secondary btn-sm" onclick="selectAll()">全选</button>
                            <button type="button" class="btn btn-secondary btn-sm" onclick="reverseSelect()">反选</button>
                        </div>
                        <button type="submit" class="operate-btn">重置密码</button>
                    </div>
                </form>
                <hr style="margin: 25px 0;">
                <h4 style="text-align:center; color:#1a3b8c; margin-bottom:15px;">查看用户密码</h4>
                <div class="view-pwd-section">
                    <label for="viewUserId">账号序号：</label>
                    <input type="number" id="viewUserId" min="1" max="{{ user_data|length }}" placeholder="1-{{ user_data|length }}" oninput="validateNumber(this)">
                    <button class="btn-view" onclick="viewPassword()">查看密码</button>
                    <button class="btn-view-all" onclick="viewAllPassword()">一键查看已注册用户密码</button>
                </div>
                <div id="pwdResult" class="pwd-result"></div>
            </div>
            <div class="col-md-3">
                <div class="sidebar">
                    <h3>用户账号列表</h3>
                    {% for i in range(1, (user_data|length) + 1) %}
                    <p>账号{{ i }}：{{ user_data[i-1]['name'] }}</p>
                    {% endfor %}
                </div>
            </div>
        </div>
    </div>
    <script>
        function selectAll(){
            document.querySelectorAll('input[name="acc_id"]:not([disabled])').forEach(cb => cb.checked = true);
        }
        function reverseSelect(){
            document.querySelectorAll('input[name="acc_id"]:not([disabled])').forEach(cb => cb.checked = !cb.checked);
        }
        const maxUserId = {{ user_data|length }};
        function validateNumber(input) {
            let val = parseInt(input.value);
            if (val < 1 || val > maxUserId || isNaN(val)) {
                input.value = '';
            }
        }
        function askAdminPass() {
            return new Promise(function (resolve) {
                var mask = document.createElement('div');
                mask.style.cssText = 'position:fixed;inset:0;background:rgba(15,23,42,0.4);display:flex;align-items:center;justify-content:center;z-index:99999;padding:16px;';
                var card = document.createElement('div');
                card.style.cssText = 'background:#fff;border-radius:16px;padding:22px 20px;max-width:360px;width:100%;box-shadow:0 18px 50px rgba(0,0,0,0.25);';
                card.innerHTML = '<div style="font-size:18px;font-weight:700;color:#1a3b8c;text-align:center;margin-bottom:6px;">🔒 管理员操作验证</div>'
                    + '<div style="font-size:13px;color:#7a869a;text-align:center;margin-bottom:14px;">当前 IP 执行管理员操作需要输入操作口令</div>'
                    + '<input type="password" id="apModalInput" placeholder="请输入操作口令" autocomplete="off" style="width:100%;box-sizing:border-box;height:42px;border:1px solid #cfd8e8;border-radius:10px;padding:0 12px;font-size:15px;outline:none;">'
                    + '<div style="display:flex;gap:10px;margin-top:14px;">'
                    + '<button type="button" id="apModalCancel" style="flex:1;height:40px;border-radius:10px;border:none;background:#eef2ff;color:#1a3b8c;font-size:15px;cursor:pointer;">取消</button>'
                    + '<button type="button" id="apModalOk" style="flex:1;height:40px;border-radius:10px;border:none;background:#1a3b8c;color:#fff;font-size:15px;font-weight:600;cursor:pointer;">确认</button>'
                    + '</div>';
                mask.appendChild(card);
                document.body.appendChild(mask);
                var input = card.querySelector('#apModalInput');
                input.focus();
                function finish(v) {
                    if (mask.parentNode) { mask.parentNode.removeChild(mask); }
                    resolve(v);
                }
                card.querySelector('#apModalCancel').onclick = function () { finish(null); };
                card.querySelector('#apModalOk').onclick = function () { finish(input.value.trim() || ''); };
                input.addEventListener('keydown', function (e) {
                    if (e.key === 'Enter') { finish(input.value.trim() || ''); }
                });
            });
        }
        function postWithAdminPass(url, params) {
            function send(extra) {
                var body = new URLSearchParams(params || {});
                if (extra) { body.set('admin_pass', extra); }
                return fetch(url, {
                    method: 'POST',
                    headers: {'Content-Type': 'application/x-www-form-urlencoded'},
                    body: body.toString()
                }).then(function (r) { return r.json(); });
            }
            return send('').then(function (data) {
                if (data && data.need_admin_pass) {
                    return askAdminPass().then(function (pass) {
                        if (pass === null) { return {success: false, message: '已取消'}; }
                        if (!pass) { return {success: false, message: '请输入管理员口令'}; }
                        return send(pass);
                    });
                }
                return data;
            });
        }
        function viewPassword() {
            const input = document.getElementById('viewUserId');
            const result = document.getElementById('pwdResult');
            const num = parseInt(input.value);
            if (isNaN(num) || num < 1 || num > maxUserId) {
                result.className = 'pwd-result error';
                result.textContent = '⚠️ 请输入 1 到 ' + maxUserId + ' 之间的数字！';
                return;
            }
            postWithAdminPass('/get_user_password', {user_id: num})
            .then(data => {
                if (data.success) {
                    result.className = 'pwd-result success';
                    result.textContent = '✅ 账号 ' + num + '（' + data.name + '）的密码为：' + data.password;
                } else {
                    result.className = 'pwd-result error';
                    result.textContent = '❌ ' + data.message;
                }
            })
            .catch(error => {
                result.className = 'pwd-result error';
                result.textContent = '❌ 请求失败，请重试！';
            });
        }
        function viewAllPassword() {
            const result = document.getElementById('pwdResult');
            postWithAdminPass('/get_all_user_passwords', {})
            .then(data => {
                if (data.success) {
                    let html = '✅ 已注册用户密码列表：<br><br>';
                    html += '<strong>【学生】</strong><br>';
                    data.students.forEach(user => {
                        html += '账号 ' + user.id + '（' + user.name + '）：' + user.password + '<br>';
                    });
                    if (data.teachers && data.teachers.length > 0) {
                        html += '<br><strong>【老师】</strong><br>';
                        data.teachers.forEach(teacher => {
                            html += '老师（' + teacher.name + '）：' + teacher.password + '<br>';
                        });
                    } else {
                        html += '<br><strong>【老师】</strong><br>暂无注册老师';
                    }
                    result.className = 'pwd-result info';
                    result.innerHTML = html;
                } else {
                    result.className = 'pwd-result error';
                    result.textContent = '❌ ' + data.message;
                }
            })
            .catch(error => {
                result.className = 'pwd-result error';
                result.textContent = '❌ 请求失败，请重试！';
            });
        }
        document.getElementById('viewUserId').addEventListener('keydown', function(e) {
            if (e.key === 'Enter') {
                viewPassword();
            }
        });
    </script>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, user_data=user_data, current_kaohao=current_kaohao, dark_mode_css=dark_mode_css)

@app.route('/get_all_user_passwords', methods=['POST'])
@login_required
@require_admin_pass
def get_all_user_passwords():
    kaohao = session.get('login_kaohao', '')
    if not can_access_admin():
        return jsonify({'success': False, 'message': '无权限，请联系管理员获取权限'})
    me_super = is_super_admin()
    students = []
    for idx, user in enumerate(user_data, 1):
        if not me_super:
            if admin_key(user['kaohao']) and user['kaohao'] != kaohao:
                continue
        password = user.get('password', '')
        if password == '':
            password = '（未设置密码）'
        students.append({
            'id': idx,
            'name': user['name'],
            'password': ('（管理员密码不予显示）' if admin_key(user['kaohao']) else password)
        })
    teachers = []
    for name, password in teacher_passwords.items():
        teachers.append({
            'name': name,
            'password': ('（管理员密码不予显示）' if admin_key('teacher_' + name) else password)
        })
    return jsonify({
        'success': True,
        'students': students,
        'teachers': teachers
    })

@app.route('/get_user_password', methods=['POST'])
@login_required
@require_admin_pass
def get_user_password():
    kaohao = session.get('login_kaohao', '')
    if not can_access_admin():
        return jsonify({'success': False, 'message': '无权限，请联系管理员获取权限'})
    me_super = is_super_admin()
    user_id = request.form.get('user_id', type=int)
    if not user_id or user_id < 1 or user_id > len(user_data):
        return jsonify({'success': False, 'message': '无效的账号序号'})
    idx = user_id - 1
    if idx >= len(user_data):
        return jsonify({'success': False, 'message': '用户不存在'})
    user = user_data[idx]
    if not me_super:
        if admin_key(user['kaohao']) and user['kaohao'] != kaohao:
            return jsonify({'success': False, 'message': '无权限查看其他管理员的密码'})
    password = user.get('password', '')
    if password == '':
        password = '（未设置密码）'
    if admin_key(user['kaohao']):
        password = '（管理员密码不予显示）'
    return jsonify({
        'success': True,
        'name': user['name'],
        'password': password
    })

@app.route('/do_ban', methods=['POST'])
@login_required
@require_admin_pass
def do_ban():
    if not can_access_admin():
        return render_no_perm()
    selected = request.form.getlist('acc_id')
    current_kaohao = session.get('login_kaohao', '')
    for num in selected:
        idx = int(num) - 1
        if 0 <= idx < len(user_data):
            if idx == 2:
                continue
            kh = user_data[idx]['kaohao']
            if kh == current_kaohao:
                continue
            # 低权限不能封禁同级或更高权限的账号（3号固定六权限除外；权限系统生效前按旧规则）
            if perm_system_active() and current_kaohao != FIXED_SUPER_KEY and get_permission(kh) >= current_permission():
                continue
            if kh not in ban_list:
                ban_list.append(kh)
                append_state_event('ban', kaohao=kh, value=True)
    return redirect(url_for('admin_ban'))

@app.route('/do_unban', methods=['POST'])
@login_required
@require_admin_pass
def do_unban():
    if not can_access_admin():
        return render_no_perm()
    selected = request.form.getlist('acc_id')
    for num in selected:
        idx = int(num) - 1
        if 0 <= idx < len(user_data):
            if idx == 2:
                continue
            kh = user_data[idx]['kaohao']
            if kh in ban_list:
                ban_list.remove(kh)
                append_state_event('ban', kaohao=kh, value=False)
    return redirect(url_for('admin_ban'))

@app.route('/do_reset_pwd', methods=['POST'])
@login_required
@require_admin_pass
def do_reset_pwd():
    if not can_access_admin():
        return render_no_perm()
    selected = request.form.getlist('acc_id')
    current_kaohao = session.get('login_kaohao', '')
    new_pwd = request.form.get('new_pwd', '').strip()
    if not new_pwd:
        return render_template_string('''
<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        body {
            background: rgba(0,0,0,0.04);
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 20px;
        }
        .modal-content {
            border-radius: 12px;
            border: none;
            box-shadow: 0 10px 40px rgba(0,0,0,0.15);
        }
        .modal-header {
            border-bottom: none;
            padding: 20px 24px 8px 24px;
        }
        .modal-header .modal-title {
            font-size: 18px;
            font-weight: 600;
            color: #1a3b8c;
        }
        .modal-header .btn-close {
            font-size: 14px;
        }
        .modal-body {
            padding: 8px 24px 20px 24px;
        }
        .modal-body p {
            font-size: 15px;
            color: #333;
            margin-bottom: 0;
        }
        .modal-footer {
            border-top: none;
            padding: 0 24px 20px 24px;
            justify-content: center;
        }
        .modal-footer .btn {
            background: #1a3b8c;
            color: white;
            border: none;
            border-radius: 8px;
            padding: 8px 40px;
            font-size: 14px;
            cursor: pointer;
        }
        .modal-footer .btn:hover {
            opacity: 0.9;
        }
    </style>
</head>
<body>
    <div class="modal show d-block" tabindex="-1">
        <div class="modal-dialog modal-dialog-centered" style="max-width: 380px;">
            <div class="modal-content">
                <div class="modal-header">
                    <h5 class="modal-title">提示</h5>
                    <button type="button" class="btn-close" onclick="history.back()"></button>
                </div>
                <div class="modal-body">
                    <p>请输入新密码！</p>
                </div>
                <div class="modal-footer">
                    <button class="btn" onclick="history.back()">确定</button>
                </div>
            </div>
        </div>
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css)
    for num in selected:
        idx = int(num) - 1
        if 0 <= idx < len(user_data):
            if idx == 2:
                continue
            kh = user_data[idx]['kaohao']
            if kh == current_kaohao:
                continue
            # 低权限不能重置同级或更高权限账号的密码（3号固定六权限除外；权限系统生效前按旧规则）
            if perm_system_active() and current_kaohao != FIXED_SUPER_KEY and get_permission(kh) >= current_permission():
                continue
            user_data[idx]['password'] = new_pwd
            append_state_event('user_pwd', kaohao=kh, password=new_pwd)
    return render_template_string('''
<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        body {
            background: rgba(0,0,0,0.04);
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 20px;
        }
        .modal-content {
            border-radius: 12px;
            border: none;
            box-shadow: 0 10px 40px rgba(0,0,0,0.15);
        }
        .modal-header {
            border-bottom: none;
            padding: 20px 24px 8px 24px;
        }
        .modal-header .modal-title {
            font-size: 18px;
            font-weight: 600;
            color: #1a3b8c;
        }
        .modal-header .btn-close {
            font-size: 14px;
        }
        .modal-body {
            padding: 8px 24px 20px 24px;
        }
        .modal-body p {
            font-size: 15px;
            color: #333;
            margin-bottom: 0;
        }
        .modal-footer {
            border-top: none;
            padding: 0 24px 20px 24px;
            justify-content: center;
        }
        .modal-footer .btn {
            background: #1a3b8c;
            color: white;
            border: none;
            border-radius: 8px;
            padding: 8px 40px;
            font-size: 14px;
            cursor: pointer;
        }
        .modal-footer .btn:hover {
            opacity: 0.9;
        }
    </style>
</head>
<body>
    <div class="modal show d-block" tabindex="-1">
        <div class="modal-dialog modal-dialog-centered" style="max-width: 380px;">
            <div class="modal-content">
                <div class="modal-header">
                    <h5 class="modal-title">提示</h5>
                    <button type="button" class="btn-close" onclick="location.href='{{ url_for('admin_password') }}'"></button>
                </div>
                <div class="modal-body">
                    <p>密码重置成功！</p>
                </div>
                <div class="modal-footer">
                    <button class="btn" onclick="location.href='{{ url_for('admin_password') }}'">确定</button>
                </div>
            </div>
        </div>
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css)

@app.errorhandler(413)
def request_too_large(e):
    if request.path.startswith('/do_upload'):
        return redirect(url_for('upload_page', toast='err'))
    if request.path == '/admin/popup/action':
        return redirect(url_for('admin_popup', msg='image_too_big'))
    if request.path == '/update_log/action':
        return redirect(url_for('changelog', msg='image_too_big'))
    return render_modal('请求过大', '上传内容超过大小限制。', color='#e74c3c', back_url='/')

@app.errorhandler(404)
def page_not_found(e):
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=yes">
    <title>每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        body {
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            background: #f5f5f5;
            padding: 20px;
            text-align: center;
        }
        .error-text {
            font-size: 40px;
            font-weight: bold;
            color: #e74c3c;
        }
        .error-sub {
            font-size: 18px;
            color: #666;
            margin-top: 12px;
        }
        @media (max-width: 480px) {
            .error-text {
                font-size: 30px;
            }
            .error-sub {
                font-size: 15px;
            }
        }
    </style>
</head>
<body>
    <div>
        <div class="error-text">404</div>
        <div class="error-sub">页面不存在！！w(ﾟДﾟ)w🤔🤔🤔</div>
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css), 404

if __name__ == '__main__':
    app.run(host='127.0.0.1', port=5001, debug=False)