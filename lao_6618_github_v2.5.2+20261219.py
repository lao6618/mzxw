from flask import Flask, render_template_string, request, redirect, url_for, session, jsonify, send_file, send_from_directory
from datetime import datetime, timedelta, timezone
from html import escape as html_escape
import os
import re
import time
import json
import logging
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
CLIENT_WINDOWS_VERSION = '2.2.0'
CLIENT_ANDROID_VERSION = '1.1.0'
CLIENT_WINDOWS_NOTES = '· 新增：托盘菜单可「打开登录信息」「检测更新」\n· 启动画面：已保存登录信息时随机展示一张同学照片（每次不同）\n· 优化：修复已知问题，提升使用体验'

# ====================== 全局 UI 增强 ======================
# 统一注入：View Transitions、按钮 95% 按压回弹、输入框错误抖动、图片拉幕动画。
# 放在 after_request 里，避免逐个修改 49 个模板。
_GLOBAL_UI_STYLE = '''
<style id="dsh-global-ui">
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
}
/* 个人中心页原右上角的重复返回箭头隐藏，统一使用左上角固定箭头 */
.side-back { display: none !important; }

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
    var PARENTS = {
        '/login_page': '/',
        '/login_page_teacher': '/',
        '/ban': '/login_page',
        '/mzxw_download': '/home',
        '/card': '/home',
        '/news': '/home',
        '/news_formal': '/news',
        '/news_rule': '/news',
        '/xian': '/home',
        '/change_pwd': '/user',
        '/user': '/home',
        '/update_log': '/home',
        '/upload': '/home',
        '/settings': '/user',
        '/txzp': '/home',
        '/history_admin': '/home',
        '/admin': '/home',
        '/admin/ip': '/admin',
        '/noalladmin': '/home',
        '/admin/op': '/admin',
        '/admin/ban': '/admin',
        '/admin/password': '/admin'
    };
    function parentOf(el) {
        var path = window.location.pathname || '/';
        while (path.length > 1 && path.charAt(path.length - 1) === '/') { path = path.slice(0, -1); }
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
    '/txzp': '同学照片',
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
privacy_settings = {}

teacher_data = [
    {"name": "教师01", "subject": "语文", "nickname": "", "position": "", "age": "", "content": "5", "fun": "5", "discipline": "1", "progress": "8", "like": "7", "achievement": ""},
    {"name": "教师02", "subject": "数学", "nickname": "", "position": "", "age": "", "content": "7", "fun": "8", "discipline": "6", "progress": "8", "like": "9", "achievement": ""},
    {"name": "教师03", "subject": "英语", "nickname": "", "position": "", "age": "", "content": "8", "fun": "3", "discipline": "9", "progress": "-11451410086", "like": "7", "achievement": ""},
    {"name": "教师04", "subject": "物理", "nickname": "", "position": "", "age": "", "content": "6", "fun": "6", "discipline": "8", "progress": "9", "like": "7", "achievement": ""},
    {"name": "教师05", "subject": "化学", "nickname": "", "position": "", "age": "", "content": "", "fun": "", "discipline": "", "progress": "", "like": "", "achievement": ""},
    {"name": "教师06", "subject": "历史", "nickname": "", "position": "", "age": "", "content": "9", "fun": "10", "discipline": "2", "progress": "9", "like": "11451410086", "achievement": ""},
    {"name": "教师07", "subject": "道法", "nickname": "", "position": "", "age": "", "content": "7", "fun": "3", "discipline": "10", "progress": "7", "like": "-11451410086", "achievement": ""},
    {"name": "教师08", "subject": "生物", "nickname": "", "position": "", "age": "", "content": "7", "fun": "6", "discipline": "7", "progress": "6", "like": "6", "achievement": ""},
    {"name": "教师09", "subject": "地理", "nickname": "", "position": "", "age": "", "content": "7", "fun": "5", "discipline": "8", "progress": "7", "like": "5", "achievement": ""},
    {"name": "教师10", "subject": "体育", "nickname": "", "position": "", "age": "", "content": "略", "fun": "10", "discipline": "-11451410086", "progress": "略", "like": "略", "achievement": ""},
    {"name": "教师11", "subject": "信息", "nickname": "", "position": "", "age": "", "content": "7", "fun": "3", "discipline": "1", "progress": "略", "like": "略", "achievement": ""},
    {"name": "教师12", "subject": "音乐", "nickname": "", "position": "", "age": "", "content": "3", "fun": "7", "discipline": "3", "progress": "7", "like": "略", "achievement": ""},
    {"name": "教师13", "subject": "美术", "nickname": "", "position": "", "age": "", "content": "3", "fun": "2", "discipline": "2", "progress": "7", "like": "略", "achievement": ""},
    {"name": "教师14", "subject": "劳动", "nickname": "", "position": "", "age": "", "content": "略", "fun": "8", "discipline": "4", "progress": "略", "like": "略", "achievement": ""},
    {"name": "教师15", "subject": "心理", "nickname": "", "position": "", "age": "", "content": "略", "fun": "7", "discipline": "3", "progress": "略", "like": "略", "achievement": ""},
    {"name": "教师16", "subject": "语文", "nickname": "", "position": "", "age": "", "content": "", "fun": "", "discipline": "", "progress": "", "like": "", "achievement": ""},
    {"name": "教师17", "subject": "英语", "nickname": "", "position": "", "age": "", "content": "", "fun": "", "discipline": "", "progress": "", "like": "", "achievement": ""},
    {"name": "教师18", "subject": "物理", "nickname": "", "position": "", "age": "", "content": "", "fun": "", "discipline": "", "progress": "", "like": "", "achievement": ""},
    {"name": "教师19", "subject": "历史", "nickname": "", "position": "", "age": "", "content": "", "fun": "", "discipline": "", "progress": "", "like": "", "achievement": ""},
]

teacher_passwords = {}
op_list = ["10000000003"]  # 旧的普通管理员列表，仅用于权限迁移兼容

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
    1: '首页、设置、个人中心',
    2: '每周新闻下载、闲得慌',
    3: '文件与反馈、同学照片、师生档案',
    4: '原普通管理权限（密码管理、封禁管理）',
    5: '历史网站管理',
    6: '最高权限：全部功能 + 权限管理 + 显示备案号',
}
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
    global next_feedback_id, next_update_log_id, update_github_enabled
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

# ====================== 更新日志（V2.5.2） ======================
GITHUB_RELEASES_REPO = 'lao6618/mzxw'
GITHUB_LATEST_RELEASE_API = 'https://api.github.com/repos/lao6618/mzxw/releases/latest'
GITHUB_TAGS_API = 'https://api.github.com/repos/lao6618/mzxw/tags?per_page=1'
update_logs = []            # 五、六权限手动写入的更新日志
next_update_log_id = 1
update_github_enabled = True   # 没有手动日志时，是否自动读取 GitHub 最新 Release
update_seen = {}            # {考号: 已看过弹窗的版本 key}
_gh_update_cache = {'ts': 0.0, 'fail_ts': 0.0, 'data': None, 'error': ''}
_UPDATE_CACHE_SECONDS = 30 * 60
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
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'txt',
                      'pdf', 'doc', 'docx', 'ppt', 'pptx', 'zip'}
# 文件大小限制：1MB
MAX_UPLOAD_SIZE = 1024 * 1024

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def get_user_dark_mode(kaohao):
    if kaohao and kaohao in dark_mode_preferences:
        return dark_mode_preferences[kaohao]
    return False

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
            padding: 20px;
            background: linear-gradient(-45deg, #f0f4f8, #e6f0ff, #d4e4ff, #f0f4f8);
            background-size: 400% 400%;
            animation: gradientBG 10s ease infinite;
        }
        @keyframes gradientBG {
            0% { background-position: 0% 50%; }
            50% { background-position: 100% 50%; }
            100% { background-position: 0% 50%; }
        }
        .main-card {
            background: white;
            border-radius: 20px;
            padding: 40px 30px;
            box-shadow: 0 10px 40px rgba(0,0,0,0.1);
            text-align: center;
            max-width: 420px;
            width: 100%;
        }
        .main-title {
            font-size: 36px;
            font-weight: bold;
            color: #1a3b8c;
            letter-spacing: 2px;
            white-space: nowrap;
            margin: 0;
        }
        .main-subtitle {
            font-size: 22px;
            color: #2c52b6;
            margin-top: 6px;
        }
        .agreement-text {
            font-size: 11px;
            color: #888;
            margin-top: 10px;
            line-height: 1.4;
        }
        .update-info {
            color: #555;
            margin-top: 8px;
            font-size: 14px;
        }
        .btn-group-custom {
            margin-top: 25px;
            display: flex;
            flex-direction: column;
            gap: 12px;
        }
        .btn-custom {
            padding: 14px 40px;
            font-size: 18px;
            border-radius: 30px;
            background: #1a3b8c;
            color: white;
            border: none;
            transition: all 0.2s;
            -webkit-tap-highlight-color: transparent;
            touch-action: manipulation;
            cursor: pointer;
            width: 100%;
        }
        .btn-custom:active {
            transform: scale(0.97);
        }
        .btn-link-custom {
            font-size: 15px;
            color: #1a3b8c;
            cursor: pointer;
            text-decoration: underline;
            background: none;
            border: none;
            padding: 8px;
            -webkit-tap-highlight-color: transparent;
        }
        .avatar-img {
            width: 70px;
            height: 70px;
            border-radius: 12px;
            margin-top: 18px;
            object-fit: cover;
            cursor: pointer;
        }
        @media (max-width: 480px) {
            .main-card {
                padding: 30px 20px;
            }
            .main-title {
                font-size: 28px;
            }
            .main-subtitle {
                font-size: 18px;
            }
            .btn-custom {
                padding: 12px 30px;
                font-size: 16px;
            }
            .agreement-text {
                font-size: 10px;
            }
        }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
    <div class="main-card">
        <h1 class="main-title">《每周新闻》</h1>
        <div class="agreement-text">登录即代表您同意<a href="/mzxw" target="_blank" style="color:blue;text-decoration:underline;">《每周新闻 观看须知》《每周新闻 互动系统同意事项》《每周新闻 网络内容同意事项》</a></div>
        <div class="btn-group-custom">
            <button class="btn-custom" onclick="location.href='{{ url_for('login_page') }}'">登陆</button>
        </div>
        <img src="/static/mzxw_1.png" class="avatar-img" alt="图标" onclick="openImageViewer('/static/mzxw_1.png')" onerror="this.style.display='none'">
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
        document.querySelectorAll('img[src*="/static/"]').forEach(img => {
            if (!img.onclick) {
                const src = img.src;
                img.style.cursor = 'pointer';
                img.onclick = function(e) {
                    e.stopPropagation();
                    openImageViewer(src);
                };
            }
        });
    </script>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, dark_mode_css=dark_mode_css)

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
            padding: 20px;
            position: relative;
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
        .login-card {
            background: white;
            border-radius: 16px;
            padding: 35px 30px;
            box-shadow: 0 8px 24px rgba(0,0,0,0.1);
            max-width: 400px;
            width: 100%;
            margin-top: 10px;
        }
        .login-title {
            font-size: 36px;
            font-weight: bold;
            color: #1a3b8c;
            text-align: center;
            margin-bottom: 25px;
        }
        .form-control {
            height: 48px;
            font-size: 16px;
            border-radius: 10px;
            -webkit-appearance: none;
            appearance: none;
        }
        .form-control:focus {
            border-color: #1a3b8c;
            box-shadow: 0 0 0 0.2rem rgba(26, 59, 140, 0.15);
        }
        .btn-submit {
            padding: 12px 30px;
            font-size: 18px;
            background: #1a3b8c;
            color: white;
            border: none;
            border-radius: 10px;
            cursor: pointer;
            transition: 0.2s;
            touch-action: manipulation;
            width: 100%;
        }
        .btn-submit:active {
            transform: scale(0.97);
        }
        .register-link {
            color: #1a3b8c;
            cursor: pointer;
            text-decoration: underline;
            font-size: 14px;
            white-space: nowrap;
        }
        .teacher-link {
            color: #e67e22;
            cursor: pointer;
            text-decoration: underline;
            font-size: 14px;
            white-space: nowrap;
            margin-top: 8px;
            display: block;
            text-align: center;
        }
        .warning-text {
            color: #e74c3c;
            font-size: 14px;
            text-align: center;
            margin-bottom: 10px;
            font-weight: bold;
            display: {{ 'block' if show_warning else 'none' }};
        }
        @media (max-width: 480px) {
            .login-card {
                padding: 25px 18px;
            }
            .login-title {
                font-size: 28px;
            }
            .form-control {
                height: 44px;
                font-size: 15px;
            }
            .btn-submit {
                font-size: 16px;
                padding: 10px 20px;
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
    <a href="{{ url_for('index') }}" class="back-arrow">←</a>
    <div class="login-card">
        <div class="login-title">登录</div>
        <div class="warning-text">⚠️ 连续登录失败 5 次，该账号将被临时锁定 5 分钟</div>
        <form action="{{ url_for('do_login') }}" method="post" id="loginForm">
            <input type="hidden" name="next" value="{{ next_url }}">
            <div class="mb-3">
                <input type="text" class="form-control" name="kaohao" placeholder="请输入考号" required inputmode="numeric">
            </div>
            <div class="mb-3">
                <input type="password" class="form-control" name="password" placeholder="请输入密码（首次登录即为注册密码）" required>
            </div>
            <div class="mb-4">
                <input type="text" class="form-control" name="name" placeholder="请输入真实姓名" required>
            </div>
            <div id="formError" class="form-error"></div>
            <div style="color:#e67e22;font-size:13px;text-align:center;margin:-6px 0 12px;line-height:1.6">
                首次登录无需注册：输入名单上的考号、真实姓名和密码，即自动注册并登录。
            </div>
            <div class="d-flex flex-column align-items-center gap-3">
                <button type="submit" class="btn-submit" id="loginBtn">确认登陆</button>
            </div>
        </form>
        <span class="teacher-link" onclick="location.href='{{ teacher_login_href }}'">我是老师🧑‍🏫要登录？</span>
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, show_warning=show_warning, dark_mode_css=dark_mode_css, next_url=next_url, teacher_login_href=teacher_login_href)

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
            padding: 20px;
            position: relative;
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
        .login-card {
            background: white;
            border-radius: 16px;
            padding: 35px 30px;
            box-shadow: 0 8px 24px rgba(0,0,0,0.1);
            max-width: 400px;
            width: 100%;
            margin-top: 10px;
        }
        .login-title {
            font-size: 36px;
            font-weight: bold;
            color: #e67e22;
            text-align: center;
            margin-bottom: 25px;
        }
        .form-control {
            height: 48px;
            font-size: 16px;
            border-radius: 10px;
            -webkit-appearance: none;
            appearance: none;
        }
        .form-control:focus {
            border-color: #e67e22;
            box-shadow: 0 0 0 0.2rem rgba(230, 126, 34, 0.15);
        }
        .btn-submit {
            padding: 12px 30px;
            font-size: 18px;
            background: #e67e22;
            color: white;
            border: none;
            border-radius: 10px;
            cursor: pointer;
            transition: 0.2s;
            touch-action: manipulation;
            width: 100%;
        }
        .btn-submit:active {
            transform: scale(0.97);
        }
        .back-link {
            color: #1a3b8c;
            cursor: pointer;
            text-decoration: underline;
            font-size: 14px;
            white-space: nowrap;
            display: block;
            text-align: center;
            margin-top: 12px;
        }
        .teacher-register-link {
            color: #e67e22;
            cursor: pointer;
            text-decoration: underline;
            font-size: 14px;
            white-space: nowrap;
            display: block;
            text-align: center;
            margin-top: 8px;
        }
        .warning-text {
            color: #e74c3c;
            font-size: 14px;
            text-align: center;
            margin-bottom: 10px;
            font-weight: bold;
            display: {{ 'block' if show_warning else 'none' }};
        }
        @media (max-width: 480px) {
            .login-card {
                padding: 25px 18px;
            }
            .login-title {
                font-size: 28px;
            }
            .form-control {
                height: 44px;
                font-size: 15px;
            }
            .btn-submit {
                font-size: 16px;
                padding: 10px 20px;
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
    <a href="{{ url_for('index') }}" class="back-arrow">←</a>
    <div class="login-card">
        <div class="login-title">老师登录</div>
        <div class="warning-text">⚠️ 连续登录失败 5 次，该账号将被临时锁定 5 分钟</div>
        <form action="{{ url_for('do_login_teacher') }}" method="post" id="loginForm">
            <input type="hidden" name="next" value="{{ next_url }}">
            <div class="mb-3">
                <input type="text" class="form-control" name="name" placeholder="请输入真实姓名" required>
            </div>
            <div class="mb-3">
                <input type="text" class="form-control" name="subject" placeholder="请输入所教课目" required>
            </div>
            <div class="mb-4">
                <input type="password" class="form-control" name="password" placeholder="请输入密码（首次登录即为注册密码）" required>
            </div>
            <div id="formError" class="form-error"></div>
            <div style="color:#e67e22;font-size:13px;text-align:center;margin:-6px 0 12px;line-height:1.6">
                首次登录无需注册：输入名单上的姓名、所教科目和密码，即自动注册并登录。
            </div>
            <button type="submit" class="btn-submit">确认登陆</button>
        </form>
        <span class="back-link" onclick="location.href='{{ student_login_href }}'">学生登录</span>
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, show_warning=show_warning, dark_mode_css=dark_mode_css, next_url=next_url, student_login_href=student_login_href)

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
            cursor: pointer;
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
        <img src="/static/mzxw_gkxz.jpg" alt="观看须知" onclick="openImageViewer('/static/mzxw_gkxz.jpg')" onerror="this.src='data:image/svg+xml;utf8,<svg xmlns=%22http://www.w3.org/2000/svg%22 width=%22300%22 height=%22200%22><rect width=%22300%22 height=%22200%22 fill=%22%23eee%22/><text x=%22150%22 y=%22100%22 font-size=%2216%22 text-anchor=%22middle%22 fill=%22%23999%22>图片加载失败</text></svg>'">
    </div>
    <div class="img-card">
        <h5>《每周新闻 互动系统同意事项》</h5>
        <img src="/static/mzxw_hdxttysx.jpg" alt="互动系统同意事项" onclick="openImageViewer('/static/mzxw_hdxttysx.jpg')" onerror="this.src='data:image/svg+xml;utf8,<svg xmlns=%22http://www.w3.org/2000/svg%22 width=%22300%22 height=%22200%22><rect width=%22300%22 height=%22200%22 fill=%22%23eee%22/><text x=%22150%22 y=%22100%22 font-size=%2216%22 text-anchor=%22middle%22 fill=%22%23999%22>图片加载失败</text></svg>'">
    </div>
    <div class="img-card">
        <h5>《每周新闻 网络内容同意事项》</h5>
        <img src="/static/mzxw_wlnrtysx.jpg" alt="网络内容同意事项" onclick="openImageViewer('/static/mzxw_wlnrtysx.jpg')" onerror="this.src='data:image/svg+xml;utf8,<svg xmlns=%22http://www.w3.org/2000/svg%22 width=%22300%22 height=%22200%22><rect width=%22300%22 height=%22200%22 fill=%22%23eee%22/><text x=%22150%22 y=%22100%22 font-size=%2216%22 text-anchor=%22middle%22 fill=%22%23999%22>图片加载失败</text></svg>'">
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
            本站站内文件不含病毒。请勿关闭手机或电脑的安全防护（如智能应用控制 SAC、防火墙、火绒），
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
    for user in user_data:
        if user['kaohao'] in hidden_users:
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
    <title>每周新闻</title>
    <link href="{{ bootstrap_css }}" rel="stylesheet">
    <link rel="icon" href="/static/mzxw_2.png" type="image/png">
    <style>
        * {
            -webkit-tap-highlight-color: transparent;
        }
        body {
            min-height: 100vh;
            padding: 15px 10px 30px;
            position: relative;
            font-family: "微软雅黑", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: linear-gradient(-45deg,
                #f0f4f8,  /* 冷白 */
                #d4e4ff,  /* 淡蓝 */
                #c9f0e2,  /* 薄荷绿 */
                #fdf3c9,  /* 淡黄 */
                #fbd6e3,  /* 浅粉 */
                #e3d4ff,  /* 淡紫 */
                #f0f4f8   /* 回到冷白，首尾呼应 */
            );
            background-size: 400% 400%;
            animation: gradientBG 18s ease infinite;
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
            font-size: 30px;
            font-weight: bold;
            color: #1a3b8c;
            text-align: center;
            margin-bottom: 18px;
        }
        .filter-section {
            display: flex;
            flex-direction: column;
            gap: 12px;
            margin-bottom: 20px;
            padding: 15px;
            background: white;
            border-radius: 12px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.06);
        }
        .search-group {
            display: flex;
            align-items: center;
            gap: 10px;
            flex-wrap: wrap;
        }
        .search-group label {
            font-size: 15px;
            font-weight: bold;
            color: #333;
            margin: 0;
        }
        .search-group input {
            flex: 1;
            min-width: 150px;
            height: 38px;
            padding: 0 12px;
            border-radius: 8px;
            border: 1px solid #ddd;
            font-size: 15px;
            -webkit-appearance: none;
            appearance: none;
        }
        .search-group input:focus {
            border-color: #1a3b8c;
            outline: none;
            box-shadow: 0 0 0 0.2rem rgba(26,59,140,0.15);
        }
        .filter-group {
            display: flex;
            align-items: center;
            gap: 10px;
            flex-wrap: wrap;
        }
        .filter-group label {
            font-size: 15px;
            font-weight: bold;
            color: #333;
            margin: 0;
        }
        .filter-group select {
            height: 38px;
            padding: 0 12px;
            border-radius: 8px;
            border: 1px solid #ddd;
            font-size: 15px;
            background: white;
            cursor: pointer;
            flex: 1;
            min-width: 120px;
            -webkit-appearance: none;
            appearance: none;
        }
        .card-grid {
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
            gap: 15px;
        }
        .card-item {
            background: white;
            border-radius: 12px;
            padding: 15px 16px;
            box-shadow: 0 2px 12px rgba(0,0,0,0.08);
            transition: transform 0.2s, box-shadow 0.2s;
            border-left: 4px solid #1a3b8c;
        }
        .card-item:active {
            transform: scale(0.99);
        }
        .card-item.teacher-card {
            background: #fef9e7;
            border-left: 4px solid #e67e22;
        }
        /* 学生档案：毛玻璃背景（20px 模糊） */
        .card-item.student-card {
            background: rgba(255, 255, 255, 0.42);
            backdrop-filter: blur(20px);
            -webkit-backdrop-filter: blur(20px);
            border: 1px solid rgba(255, 255, 255, 0.75);
            border-left: 4px solid #1a3b8c;
            box-shadow: 0 8px 32px rgba(31, 38, 135, 0.12);
        }
        @supports not ((backdrop-filter: blur(20px)) or (-webkit-backdrop-filter: blur(20px))) {
            .card-item.student-card {
                background: rgba(255, 255, 255, 0.92);
            }
        }
        .card-item .name {
            font-size: 18px;
            font-weight: bold;
            color: #1a3b8c;
            margin-bottom: 6px;
        }
        .card-item.teacher-card .name {
            color: #e67e22;
        }
        .card-item .info-row {
            display: flex;
            justify-content: space-between;
            padding: 2px 0;
            font-size: 13px;
            color: #555;
            border-bottom: 1px solid #f0f0f0;
            gap: 8px;
        }
        .card-item .info-row:last-child {
            border-bottom: none;
        }
        .card-item .label {
            font-weight: 600;
            color: #333;
            flex-shrink: 0;
        }
        .card-item .info-row span:last-child {
            text-align: right;
            word-break: break-word;
        }
        .section-title {
            font-size: 24px;
            font-weight: bold;
            color: #1a3b8c;
            margin: 25px 0 15px;
            padding-bottom: 8px;
            border-bottom: 2px solid #1a3b8c;
        }
        .section-title.teacher-title {
            color: #e67e22;
            border-bottom-color: #e67e22;
        }
        @media (max-width: 480px) {
            .page-title {
                font-size: 24px;
            }
            .card-grid {
                grid-template-columns: 1fr;
            }
            .card-item {
                padding: 12px 14px;
            }
            .card-item .name {
                font-size: 16px;
            }
            .card-item .info-row {
                font-size: 12px;
            }
            .filter-section {
                padding: 12px;
            }
            .search-group input {
                font-size: 14px;
                height: 36px;
            }
            .filter-group select {
                font-size: 14px;
                height: 36px;
            }
            .section-title {
                font-size: 20px;
            }
            .back-arrow {
                font-size: 24px;
                top: 12px;
                left: 12px;
                padding: 4px 10px;
            }
        }
        @media (min-width: 768px) {
            .filter-section {
                flex-direction: row;
                justify-content: space-between;
                align-items: center;
            }
            .search-group input {
                width: 250px;
            }
        }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
    <a href="{{ url_for('home') }}" class="back-arrow">←</a>
    <div class="container">
        <h1 class="page-title">个人信息卡片</h1>
        <div class="filter-section">
            <div class="search-group">
                <label for="searchInput" id="searchLabel">搜索：</label>
                <input type="text" id="searchInput" placeholder="请输入名字、完整考号或学号后两位" oninput="filterCards()">
            </div>
            <div class="filter-group">
                <label for="genderFilter">检索：</label>
                <select id="genderFilter" onchange="filterCards()">
                    <option value="all">全部</option>
                    <option value="男生">男生（学生）</option>
                    <option value="女生">女生（学生）</option>
                    <option value="老师">老师</option>
                </select>
            </div>
        </div>
        <div class="section-title" id="studentTitle">学生档案</div>
        <div class="card-grid" id="studentGrid">
            {% for user in filtered_user_data %}
            <div class="card-item student-card" data-name="{{ user['name'] }}" data-kaohao="{{ user['kaohao'] }}" data-gender="{{ user['gender'] }}" data-type="student" data-subject="">
                <div class="name">{{ user['name'] }}</div>
                <div class="info-row"><span class="label">考号：</span><span>{{ user['kaohao'] }}</span></div>
                <div class="info-row"><span class="label">职位：</span><span>{{ user['position'] }}</span></div>
                <div class="info-row"><span class="label">地位：</span><span>{{ user['status'] }}</span></div>
                <div class="info-row"><span class="label">外号：</span><span>{{ user['nickname'] }}</span></div>
                <div class="info-row"><span class="label">小学：</span><span>{{ user['primary_school'] }}</span></div>
                <div class="info-row"><span class="label">生日：</span><span>{{ user['birthday'] }}</span></div>
                <div class="info-row"><span class="label">事迹：</span><span>{{ user['achievement'] }}</span></div>
                <div class="info-row"><span class="label">联系方式：</span><span>{{ user['contact'] }}</span></div>
            </div>
            {% endfor %}
        </div>
        <div class="section-title teacher-title" id="teacherTitle">教师档案</div>
        <div class="card-grid" id="teacherGrid">
            {% for teacher in teacher_data %}
            <div class="card-item teacher-card" data-name="{{ teacher['name'] }}" data-kaohao="" data-gender="老师" data-type="teacher" data-subject="{{ teacher['subject'] }}">
                <div class="name">{{ teacher['name'] if teacher['name'] else '（姓名待补充）' }}</div>
                <div class="info-row"><span class="label">所教科目：</span><span>{{ teacher['subject'] }}</span></div>
                <div class="info-row"><span class="label">外号：</span><span>{{ teacher['nickname'] if teacher['nickname'] else '无' }}</span></div>
                <div class="info-row"><span class="label">职位（或地位）：</span><span>{{ teacher['position'] if teacher['position'] else '无' }}</span></div>
                <div class="info-row"><span class="label">（预估）年龄（2027年）：</span><span>{{ teacher['age'] if teacher['age'] else '无' }}</span></div>
                <div class="info-row"><span class="label">内容（10分制）：</span><span>{{ teacher['content'] if teacher['content'] else '无' }}</span></div>
                <div class="info-row"><span class="label">有趣程度：</span><span>{{ teacher['fun'] if teacher['fun'] else '无' }}</span></div>
                <div class="info-row"><span class="label">纪律：</span><span>{{ teacher['discipline'] if teacher['discipline'] else '无' }}</span></div>
                <div class="info-row"><span class="label">教学进度：</span><span>{{ teacher['progress'] if teacher['progress'] else '无' }}</span></div>
                <div class="info-row"><span class="label">学生喜爱程度：</span><span>{{ teacher['like'] if teacher['like'] else '无' }}</span></div>
                <div class="info-row"><span class="label">事迹：</span><span>{{ teacher['achievement'] if teacher['achievement'] else '无' }}</span></div>
            </div>
            {% endfor %}
        </div>
    </div>
    <script>
        function filterCards() {
            const searchVal = document.getElementById('searchInput').value.trim().toLowerCase();
            const genderVal = document.getElementById('genderFilter').value;
            if (genderVal === '老师') {
                document.getElementById('searchInput').placeholder = '请输入名字或所教课目';
            } else {
                document.getElementById('searchInput').placeholder = '请输入名字、完整考号或学号后两位';
            }
            const studentCards = document.querySelectorAll('#studentGrid .card-item');
            studentCards.forEach(card => {
                const name = card.dataset.name.toLowerCase();
                const kaohao = card.dataset.kaohao;
                const kaohaoTail = kaohao.slice(-2);
                const gender = card.dataset.gender;
                let matchSearch = true;
                let matchGender = true;
                if (searchVal) {
                    matchSearch = name.includes(searchVal)
                        || kaohao === searchVal
                        || kaohaoTail === searchVal
                        || (searchVal.length === 1 && kaohao.slice(-1) === searchVal);
                }
                if (genderVal === '老师') {
                    matchGender = false;
                } else if (genderVal === '男生' || genderVal === '女生') {
                    matchGender = gender === genderVal;
                } else {
                    matchGender = true;
                }
                if (matchSearch && matchGender) {
                    card.style.display = 'block';
                } else {
                    card.style.display = 'none';
                }
            });
            const teacherCards = document.querySelectorAll('#teacherGrid .card-item');
            teacherCards.forEach(card => {
                const name = card.dataset.name.toLowerCase();
                const subject = card.dataset.subject.toLowerCase();
                let matchSearch = true;
                let matchGender = false;
                if (searchVal) {
                    matchSearch = name.includes(searchVal) || subject.includes(searchVal);
                }
                if (genderVal === 'all' || genderVal === '老师') {
                    matchGender = true;
                }
                if (matchSearch && matchGender) {
                    card.style.display = 'block';
                } else {
                    card.style.display = 'none';
                }
            });
            const studentTitle = document.getElementById('studentTitle');
            if (genderVal === '老师') {
                studentTitle.style.display = 'none';
                document.getElementById('studentGrid').style.display = 'none';
            } else {
                studentTitle.style.display = 'block';
                document.getElementById('studentGrid').style.display = 'grid';
            }
            const teacherTitle = document.getElementById('teacherTitle');
            if (genderVal === 'all' || genderVal === '老师') {
                teacherTitle.style.display = 'block';
                document.getElementById('teacherGrid').style.display = 'grid';
            } else {
                teacherTitle.style.display = 'none';
                document.getElementById('teacherGrid').style.display = 'none';
            }
        }
        document.addEventListener('DOMContentLoaded', function() {
            document.getElementById('genderFilter').value = 'all';
            filterCards();
        });
    </script>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, filtered_user_data=filtered_user_data, teacher_data=teacher_data, dark_mode_css=dark_mode_css)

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
                    alert("请输入有效的刊数！");
                    return;
                }
            } else {
                num = document.getElementById("kan").value;
                if (!num) {
                    alert("请选择刊数！");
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
                el.style.cursor = 'pointer';
                el.onclick = function(e) {
                    e.stopPropagation();
                    openImageViewer(url);
                };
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
            img.style.cursor = 'pointer';
            img.onclick = function(e) {
                e.stopPropagation();
                openImageViewer(imgUrl);
            };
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
    <button class="xian-btn bilibili" onclick="window.open('https://www.bilibili.com/', '_blank')">bilibili小约翰可汗</button>
    <button class="xian-btn bilibili" onclick="window.open('https://www.example.com/', '_blank')">小约翰可汗知识库</button>
    <button class="xian-btn wysz" onclick="window.open('https://example.com/', '_blank')">网页时钟</button>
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
        .sidebar {
            background: #333;
            color: white;
            min-height: 200px;
            padding: 30px 20px 20px;
            position: relative;
        }
        .side-back {
            position: absolute;
            top: 16px;
            right: 16px;
            font-size: 28px;
            color: white;
            cursor: pointer;
            padding: 4px 12px;
            border-radius: 8px;
            transition: 0.2s;
            text-decoration: none;
            touch-action: manipulation;
        }
        .side-back:active {
            background: rgba(255,255,255,0.2);
        }
        .sidebar-item {
            padding: 14px 18px;
            font-size: 17px;
            cursor: pointer;
            transition: 0.2s;
            border-radius: 8px;
            touch-action: manipulation;
        }
        .sidebar-item:active {
            background: #1a3b8c;
        }
        .main-content {
            min-height: 60vh;
            display: flex;
            flex-direction: column;
            justify-content: center;
            align-items: center;
            padding: 30px 20px;
        }
        .main-title {
            font-size: 32px;
            font-weight: bold;
            color: #1a3b8c;
            margin-bottom: 15px;
            text-align: center;
        }
        .user-name {
            font-size: 22px;
            color: #333;
            text-align: center;
            word-break: break-all;
        }
        .privacy-status {
            margin-top: 15px;
            padding: 10px 20px;
            border-radius: 8px;
            font-size: 16px;
            text-align: center;
        }
        .privacy-status.hidden {
            background: #f8d7da;
            color: #721c24;
            border: 1px solid #f5c6cb;
        }
        .privacy-status.visible {
            background: #d4edda;
            color: #155724;
            border: 1px solid #c3e6cb;
        }
        .uc-changelog-btn {
            margin-top: 18px;
            display: inline-block;
            padding: 12px 34px;
            background: #1a3b8c;
            color: #fff;
            border-radius: 10px;
            font-size: 16px;
            text-decoration: none;
            transition: 0.2s;
            touch-action: manipulation;
        }
        .uc-changelog-btn:active { transform: scale(0.97); }
        @media (max-width: 480px) {
            .sidebar {
                min-height: 150px;
                padding: 20px 15px 15px;
            }
            .side-back {
                font-size: 24px;
                top: 12px;
                right: 12px;
                padding: 4px 8px;
            }
            .sidebar-item {
                font-size: 15px;
                padding: 12px 14px;
            }
            .main-title {
                font-size: 26px;
            }
            .user-name {
                font-size: 18px;
            }
            .back-arrow {
                font-size: 24px;
                top: 12px;
                left: 12px;
                padding: 4px 10px;
            }
        }
        @media (min-width: 768px) {
            .sidebar {
                min-height: 100vh;
            }
            .main-content {
                min-height: 100vh;
            }
        }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
    <a href="{{ url_for('home') }}" class="back-arrow">←</a>
    <div class="container-fluid">
        <div class="row">
            <div class="col-md-3 col-lg-2 sidebar">
                <a href="{{ url_for('home') }}" class="side-back">←</a>
                <div style="margin-top: 40px;">
                    {% if not is_public %}
                    <div class="sidebar-item" onclick="location.href='{{ url_for('change_pwd') }}'">修改密码</div>
                    {% endif %}
                    <div class="sidebar-item" onclick="location.href='{{ url_for('settings') }}'">设置</div>
                </div>
            </div>
            <div class="col-md-9 col-lg-10 main-content">
                <div class="main-title">个人中心</div>
                <div class="user-name">当前登录：{{ login_name }}</div>
                {% if not is_public %}
                <div class="privacy-status {{ 'hidden' if is_hidden else 'visible' }}">
                    当前档案状态：{{ '🔒 已隐藏' if is_hidden else '👀 公开' }}
                </div>
                {% endif %}
                <a href="{{ url_for('changelog') }}" class="uc-changelog-btn">更新日志</a>
            </div>
        </div>
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, login_name=login_name, is_hidden=is_hidden, is_public=is_public, dark_mode_css=dark_mode_css)

# ====================== 更新日志页面（V2.5.2） ======================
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
    }
    msg_text = msg_map.get(request.args.get('msg', ''), '')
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
            {% if msg_text %}<div class="cl-msg">{{ msg_text }}</div>{% endif %}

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
                    <form class="cl-form" method="post" action="{{ url_for('changelog_action') }}">
                        <input type="hidden" name="act" value="add">
                        <div class="row2">
                            <label>版本号（如 v2.5.2+20261219）<input type="text" name="version" placeholder="v2.5.2+20261219"></label>
                            <label>标题（可选）<input type="text" name="title" placeholder="每周新闻 V2.5.2 更新提示"></label>
                        </div>
                        <label>更新内容（支持换行）<textarea name="content" rows="6" required placeholder="写入最近一次更新提示的内容…"></textarea></label>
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
                    <div class="cl-content small">{{ e.content }}</div>
                    {% if is_manager %}
                    <div class="cl-item-actions">
                        <details class="cl-edit">
                            <summary>修改这条</summary>
                            <form class="cl-form" method="post" action="{{ url_for('changelog_action') }}">
                                <input type="hidden" name="act" value="edit">
                                <input type="hidden" name="id" value="{{ e.id }}">
                                <div class="row2">
                                    <label>版本号<input type="text" name="version" value="{{ e.version }}"></label>
                                    <label>标题<input type="text" name="title" value="{{ e.title }}"></label>
                                </div>
                                <label>更新内容<textarea name="content" rows="6" required>{{ e.content }}</textarea></label>
                                <div><button type="submit" class="cl-btn small">保存修改</button></div>
                            </form>
                        </details>
                        <form class="cl-inline" method="post" action="{{ url_for('changelog_action') }}" onsubmit="return confirm('确定删除这条更新日志吗？');">
                            <input type="hidden" name="act" value="delete">
                            <input type="hidden" name="id" value="{{ e.id }}">
                            <button type="submit" class="cl-btn danger small">删除</button>
                        </form>
                    </div>
                    {% endif %}
                </div>
                {% endfor %}
                {% if is_manager %}
                <form class="cl-inline" method="post" action="{{ url_for('changelog_action') }}" onsubmit="return confirm('确定清空所有手动写入的更新日志吗？');">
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
       history=history, update_github_enabled=update_github_enabled, msg_text=msg_text,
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
        if content:
            if not title:
                title = ('更新日志 ' + version).strip() if version else '更新日志'
            uid = next_update_log_id
            next_update_log_id += 1
            entry = {
                'id': uid, 'version': version, 'title': title, 'content': content,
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
        if target is not None and content:
            if not title:
                title = ('更新日志 ' + version).strip() if version else '更新日志'
            target['version'] = version
            target['title'] = title
            target['content'] = content
            append_state_event('update_edit', id=uid, version=version, title=title, content=content)
            msg = 'edited'
    elif act == 'delete':
        try:
            uid = int(request.form.get('id', '0'))
        except (TypeError, ValueError):
            uid = 0
        update_logs[:] = [x for x in update_logs if x.get('id') != uid]
        append_state_event('update_del', id=uid)
        msg = 'deleted'
    elif act == 'clear':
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
                'id': uid, 'version': version, 'title': title, 'content': content,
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
                    f'onsubmit="return confirm(\'确定删除该反馈吗？\')">'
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
                    <input class="drop-input" type="file" name="file" id="fileInput" accept=".png,.jpg,.jpeg,.txt,.pdf,.doc,.docx,.ppt,.pptx,.zip" required>
                    <div class="drop-inner">
                        <div class="drop-icon">📂</div>
                        <div class="drop-text">点击选择文件，或将文件拖到网页任意位置</div>
                        <div class="drop-hint" id="fileNameHint">支持 png、jpg、jpeg、txt、pdf、doc、docx、ppt、pptx、zip，最大 1MB</div>
                    </div>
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
                            <a href="/static/wenjian/{{ f.name }}" target="_blank">查看</a>
                            <a href="/static/wenjian/{{ f.name }}" download>下载</a>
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
            <div class="page-drop-sub">支持 png、jpg、txt、pdf、Word、PPT、zip，最大 1MB</div>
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

        // ===== 拖拽上传：拖到网页任意位置即可自动选择文件 =====
        (function() {
            const dropZone = document.getElementById('dropZone');
            const fileInput = document.getElementById('fileInput');
            const fileNameHint = document.getElementById('fileNameHint');
            const modeToggle = document.getElementById('modeToggle');
            const dropMask = document.getElementById('pageDropMask');
            if (!dropZone || !fileInput) return;

            const defaultHint = fileNameHint ? fileNameHint.textContent : '';
            const MAX_SIZE = 1024 * 1024;
            const ALLOWED_EXT = ['png', 'jpg', 'jpeg', 'txt', 'pdf', 'doc', 'docx', 'ppt', 'pptx', 'zip'];
            let dragDepth = 0;

            function fileExt(name) {
                const i = (name || '').lastIndexOf('.');
                return i >= 0 ? name.slice(i + 1).toLowerCase() : '';
            }
            function showFileName() {
                if (!fileNameHint) return;
                if (fileInput.files && fileInput.files.length > 0) {
                    const f = fileInput.files[0];
                    const sizeKB = (f.size / 1024).toFixed(1);
                    fileNameHint.textContent = '已选择：' + f.name + '（' + sizeKB + 'KB）';
                    fileNameHint.style.color = '#1a3b8c';
                } else {
                    fileNameHint.textContent = defaultHint;
                    fileNameHint.style.color = '#777';
                }
            }
            function validateFile(f) {
                if (!f) return false;
                if (ALLOWED_EXT.indexOf(fileExt(f.name)) === -1) {
                    showToast('不支持的文件类型');
                    return false;
                }
                if (f.size > MAX_SIZE) {
                    showToast('文件过大，最大 1MB');
                    return false;
                }
                return true;
            }
            function selectFile(f) {
                if (!validateFile(f)) return false;
                try {
                    const dt = new DataTransfer();
                    dt.items.add(f);
                    fileInput.files = dt.files;
                } catch (e) {
                    showToast('当前浏览器不支持拖拽选择，请点击选择文件');
                    return false;
                }
                showFileName();
                if (modeToggle && modeToggle.checked) {
                    modeToggle.checked = false;
                    toggleMode();
                }
                try {
                    dropZone.scrollIntoView({ behavior: 'smooth', block: 'center' });
                } catch (e) {
                    dropZone.scrollIntoView();
                }
                return true;
            }

            fileInput.addEventListener('change', function() {
                if (fileInput.files && fileInput.files.length > 0 && !validateFile(fileInput.files[0])) {
                    fileInput.value = '';
                }
                showFileName();
            });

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
                const files = e.dataTransfer && e.dataTransfer.files;
                if (!files || files.length === 0) return;
                selectFile(files[0]);
            });
            window.addEventListener('blur', hideMask);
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
        } else if (urlParams.get('toast') === 'feedback') {
            showToast('反馈成功');
            window.history.replaceState({}, '', '/upload?mode=feedback');
        } else if (urlParams.get('toast') === 'err') {
            showToast('上传失败：文件类型或大小不符合要求（最大 1MB）');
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
    if 'file' not in request.files:
        return redirect(url_for('upload_page', toast='err'))
    f = request.files['file']
    if not f or not f.filename:
        return redirect(url_for('upload_page', toast='err'))
    if not allowed_file(f.filename):
        return redirect(url_for('upload_page', toast='err'))
    # 检查大小（最大 1MB）
    f.seek(0, os.SEEK_END)
    size = f.tell()
    f.seek(0)
    if size > MAX_UPLOAD_SIZE:
        return redirect(url_for('upload_page', toast='err'))
    # 保存：文件名只保留安全字符，扩展名单独保留，避免路径穿越
    original = f.filename or ''
    ext = os.path.splitext(original)[1].lower()
    if ext not in {'.' + e for e in ALLOWED_EXTENSIONS}:
        return redirect(url_for('upload_page', toast='err'))
    stem = secure_filename(os.path.splitext(original)[0]) or f"upload_{uuid.uuid4().hex[:12]}"
    filename = stem + ext
    # 避免重名：如果存在则加后缀
    base, ext = os.path.splitext(filename)
    save_path = os.path.join(UPLOAD_FOLDER, filename)
    if os.path.exists(save_path):
        filename = f"{base}_{uuid.uuid4().hex[:6]}{ext}"
        save_path = os.path.join(UPLOAD_FOLDER, filename)
    # 双保险：最终路径必须仍在上传目录内
    upload_root = os.path.abspath(UPLOAD_FOLDER)
    try:
        inside = os.path.commonpath([upload_root, os.path.abspath(save_path)]) == upload_root
    except ValueError:
        inside = False
    if not inside:
        return redirect(url_for('upload_page', toast='err'))
    try:
        f.save(save_path)
    except Exception as e:
        logging.error(f"[上传] 保存文件失败: {e}")
        return redirect(url_for('upload_page', toast='err'))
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


# ====================== 同学照片（/txzp）图片列表 ======================
# 照片数量不写死：只要 static 目录里有以 mzxw_txzp 开头的图片（jpg/png 等任意图片格式），
# 就显示为一张照片；有几张显示几张，不按编号去重。按文件名中的数字排序，无数字的排在后面。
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

    def _sort_key(fn):
        m = re.search(r'(\d+)', fn[len('mzxw_txzp'):])
        return (0, int(m.group(1)), fn.lower()) if m else (1, 0, fn.lower())

    files.sort(key=_sort_key)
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
    <a href="{{ url_for('home') }}" class="back-arrow">←</a>
    <div class="page-title">同学照片</div>
    <div class="page-sub"><red>注意：本页面所有内容均为收集而来。</red></div>
    <div class="photo-grid" id="photoGrid">
        {% for p in txzp_photos %}
        <img src="{{ url_for('static', filename=p.file) }}" alt="同学照片 {{ p.label }}" loading="lazy" onclick="viewPhoto(this)" onerror="this.style.display='none'">
        {% endfor %}
        {% if not txzp_photos %}
        <div class="photo-empty">暂无同学照片</div>
        {% endif %}
    </div>
    <script>
        function viewPhoto(img) {
            var src = img.src;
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
''', bootstrap_css=bootstrap_css, bg_color=bg_color, dark_mode_css=dark_mode_css, txzp_photos=txzp_photos)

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
    latest_update = get_effective_update_log()
    if latest_update:
        seen_key = update_seen.get(login_kaohao, '')
        if seen_key != latest_update.get('key'):
            update_seen[login_kaohao] = latest_update.get('key', '')
            append_state_event('update_seen', kaohao=login_kaohao, version_key=latest_update.get('key', ''))
            update_popup = latest_update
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
            background: linear-gradient(-45deg, #f0f4f8, #e6f0ff, #d4e4ff, #f0f4f8);
            background-size: 400% 400%;
            animation: gradientBG 10s ease infinite;
        }
        @keyframes gradientBG {
            0% { background-position: 0% 50%; }
            50% { background-position: 100% 50%; }
            100% { background-position: 0% 50%; }
        }
        .navbar-custom {
            background: #333;
            padding: 12px 20px;
            display: flex;
            justify-content: flex-end;
            gap: 15px;
            flex-wrap: wrap;
        }
        .navbar-custom a {
            color: white;
            text-decoration: none;
            padding: 8px 16px;
            border-radius: 6px;
            transition: 0.2s;
            font-size: 15px;
            touch-action: manipulation;
        }
        .navbar-custom a:active {
            background: rgba(255,255,255,0.2);
        }
        .container-center {
            flex: 1;
            display: flex;
            flex-direction: column;
            justify-content: center;
            align-items: center;
            gap: 20px;
            padding: 30px 20px;
        }
        .welcome-text {
            font-size: 32px;
            font-weight: bold;
            color: #1a3b8c;
            text-align: center;
            word-break: break-all;
        }
        .menu-btn {
            width: 100%;
            max-width: 320px;
            height: 56px;
            font-size: 18px;
            font-weight: bold;
            border: none;
            border-radius: 16px;
            background: #1a3b8c;
            color: white;
            cursor: pointer;
            transition: 0.2s;
            box-shadow: 0 4px 12px rgba(0,0,0,0.1);
            touch-action: manipulation;
            -webkit-tap-highlight-color: transparent;
        }
        .menu-btn:active {
            transform: scale(0.97);
            box-shadow: 0 2px 6px rgba(0,0,0,0.1);
        }
        .btn-logout {
            margin-top: 5px;
            padding: 12px 30px;
            background: #e74c3c;
            color: white;
            border: none;
            border-radius: 10px;
            font-size: 16px;
            cursor: pointer;
            transition: 0.2s;
            touch-action: manipulation;
            width: 100%;
            max-width: 320px;
        }
        .btn-logout:active {
            transform: scale(0.97);
        }
        .footer-custom {
            background: #333;
            color: #aaa;
            text-align: center;
            padding: 15px 20px;
            font-size: 14px;
            border-top: 1px solid #444;
            width: 100%;
            flex-shrink: 0;
        }
        .footer-custom a {
            color: #aaa;
            text-decoration: none;
        }
        .footer-custom a:hover {
            color: #fff;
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
        @media (max-width: 480px) {
            .navbar-custom {
                padding: 10px 15px;
                gap: 10px;
            }
            .navbar-custom a {
                font-size: 13px;
                padding: 6px 12px;
            }
            .welcome-text {
                font-size: 24px;
            }
            .menu-btn {
                height: 50px;
                font-size: 16px;
                max-width: 280px;
            }
            .btn-logout {
                font-size: 14px;
                max-width: 280px;
                padding: 10px 20px;
            }
            .footer-custom {
                font-size: 12px;
                padding: 12px 15px;
            }
        }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
    <div class="navbar-custom">
        {% if show_admin %}
        <a href="{{ url_for('admin') }}">管理</a>
        {% endif %}
        <a href="{{ url_for('user') }}">个人中心</a>
        <a href="{{ url_for('changelog') }}" class="nav-changelog">更新日志</a>
    </div>
    <div class="container-center">
        <div class="welcome-text">
            {{ welcome_msg }}
            {% if is_teacher %}
            <span class="teacher-badge">老师</span>
            {% endif %}
            {% if is_public %}
            <span class="public-badge">公共账号</span>
            {% endif %}
        </div>
        {% if perm_active %}<div class="perm-badge">当前权限：{{ perm_name }}</div>{% endif %}
        <button class="menu-btn" onclick="location.href='{{ url_for('news') }}'">《每周新闻》</button>
        {% if perm >= 3 %}
        <button class="menu-btn" onclick="location.href='{{ url_for('card') }}'">师生档案</button>
        <button class="menu-btn" onclick="location.href='{{ url_for('txzp') }}'">同学照片</button>
        <button class="menu-btn" onclick="location.href='{{ url_for('upload_page') }}'">文件与反馈</button>
        {% else %}
        <button class="menu-btn locked" onclick="showNoPerm()">师生档案 🔒</button>
        <button class="menu-btn locked" onclick="showNoPerm()">同学照片 🔒</button>
        <button class="menu-btn locked" onclick="showNoPerm()">文件与反馈 🔒</button>
        {% endif %}
        {% if perm >= 2 %}
        <button class="menu-btn" onclick="location.href='{{ url_for('mzxw_download') }}'">软件下载</button>
        <button class="menu-btn" onclick="location.href='{{ url_for('xian') }}'">闲得慌</button>
        {% else %}
        <button class="menu-btn locked" onclick="showNoPerm()">软件下载 🔒</button>
        <button class="menu-btn locked" onclick="showNoPerm()">闲得慌 🔒</button>
        {% endif %}
        {% if can_history_admin %}
        <button class="menu-btn" onclick="location.href='{{ url_for('history_admin') }}'">历史背诵 · 数据管理</button>
        {% endif %}
        <button class="btn-logout" onclick="location.href='{{ url_for('logout') }}'">退出登录</button>
    </div>
    {% if show_icp %}
    <div class="footer-custom">
        粤ICP备00000000号 &nbsp;|&nbsp; <a href="http://beian.miit.gov.cn" target="_blank">http://beian.miit.gov.cn</a>
    </div>
    {% endif %}
    {% if update_popup %}
    <div class="update-mask show" id="updateMask" onclick="if(event.target===this)this.classList.remove('show')">
        <div class="update-card" role="dialog" aria-modal="true" aria-labelledby="updateTitle">
            <div class="update-badge">更新提示</div>
            <h3 class="update-title" id="updateTitle">{% if update_popup.version %}发现新版本 {{ update_popup.version }}{% else %}{{ update_popup.title or '更新日志' }}{% endif %}</h3>
            {% if update_popup.version and (update_popup.title or update_popup.time) %}
            <div class="update-sub">{{ update_popup.title }}{% if update_popup.time %} · {{ update_popup.time }}{% endif %}</div>
            {% elif update_popup.time %}
            <div class="update-sub">{{ update_popup.time }}</div>
            {% endif %}
            <div class="update-content">{{ update_popup.content or '暂无更新说明' }}</div>
            <div class="update-btns">
                <a class="update-btn ghost" href="{{ url_for('changelog') }}">查看更新日志</a>
                <button type="button" class="update-btn" onclick="document.getElementById('updateMask').classList.remove('show')">我知道了</button>
            </div>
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
    </script>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, login_name=login_name, show_admin=show_admin, is_teacher=is_teacher, is_public=is_public, welcome_msg=welcome_msg, dark_mode_css=dark_mode_css, can_history_admin=can_history_admin, perm=perm, perm_name=perm_name, perm_active=perm_active, show_icp=show_icp, update_popup=update_popup)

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

  {% if msg %}<div class="alert ok">{{ msg }}</div>{% endif %}
  {% if err %}<div class="alert err">{{ err }}</div>{% endif %}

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
                      onclick="return confirm('确定删除 {{ r.no }} 号（{{ r.name }}）的积分记录吗？')">删除</button>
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
            onsubmit="return confirm('确定清空全部积分榜和答题记录吗？此操作不可恢复！')">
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
        {% if can_manage_perm %}
        <button class="admin-btn" onclick="location.href='{{ url_for('admin_op') }}'">权限管理</button>
        <button class="admin-btn" onclick="location.href='{{ url_for('admin_ip') }}'">IP管理</button>
        {% endif %}
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, can_manage_perm=can_manage_perm, dark_mode_css=dark_mode_css)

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
            ip_list_html += f'<p>{ip} <a href="/admin/unban_ip/{ip}" class="btn btn-sm btn-success" onclick="return confirm(\'确定要解封该IP吗？\')">解封</a></p>'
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
def admin_unban_ip(ip):
    if not is_super_admin():
        return render_no_perm()
    unban_ip(ip)
    return redirect(url_for('admin_ip'))

@app.route('/admin/add_ip', methods=['POST'])
@login_required
def admin_add_ip():
    if not is_super_admin():
        return render_no_perm()
    ip_text = request.form.get('ip_addresses', '').strip()
    if ip_text:
        ips = [ip.strip() for ip in ip_text.split('\n') if ip.strip()]
        ban_ips(ips)
    return redirect(url_for('admin_ip'))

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
        <div class="toast-ok">权限已保存</div>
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
        function viewPassword() {
            const input = document.getElementById('viewUserId');
            const result = document.getElementById('pwdResult');
            const num = parseInt(input.value);
            if (isNaN(num) || num < 1 || num > maxUserId) {
                result.className = 'pwd-result error';
                result.textContent = '⚠️ 请输入 1 到 ' + maxUserId + ' 之间的数字！';
                return;
            }
            fetch('/get_user_password', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/x-www-form-urlencoded',
                },
                body: 'user_id=' + num
            })
            .then(response => response.json())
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
            fetch('/get_all_user_passwords', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/x-www-form-urlencoded',
                }
            })
            .then(response => response.json())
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
            'password': password
        })
    teachers = []
    for name, password in teacher_passwords.items():
        teachers.append({
            'name': name,
            'password': password
        })
    return jsonify({
        'success': True,
        'students': students,
        'teachers': teachers
    })

@app.route('/get_user_password', methods=['POST'])
@login_required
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
    return jsonify({
        'success': True,
        'name': user['name'],
        'password': password
    })

@app.route('/do_ban', methods=['POST'])
@login_required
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