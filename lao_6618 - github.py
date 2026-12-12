from flask import Flask, render_template_string, request, redirect, url_for, session, jsonify, send_file, send_from_directory
from datetime import datetime, timedelta
from html import escape as html_escape
import os
import time
import json
import logging
import threading
import uuid
from functools import wraps
from werkzeug.utils import secure_filename

app = Flask(__name__)
# 限制整个请求体大小（略大于单个文件上限，给 multipart 头留空间）
app.config['MAX_CONTENT_LENGTH'] = 2 * 1024 * 1024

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
    if (window.history && history.replaceState) {
        history.replaceState({}, '', window.location.pathname);
    }
})();
</script>
'''

@app.after_request
def add_global_ui(response):
    if request.method == 'HEAD' or response.status_code != 200:
        return response
    if response.mimetype != 'text/html' or response.direct_passthrough:
        return response
    html = response.get_data(as_text=True)
    if 'id="dsh-global-ui"' in html:
        return response
    changed = False
    if '</head>' in html:
        html = html.replace('</head>', _GLOBAL_UI_STYLE + '</head>', 1)
        changed = True
    if '</body>' in html:
        html = html.replace('</body>', _GLOBAL_UI_SCRIPT + '</body>', 1)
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

# ====================== 自定义日志中间件 ======================
# 显式使用 UTF-8，避免服务器 locale 是 GBK/GB18030 时 access.log 写成非 UTF-8，
# 导致面板/编辑器打开时报“文件编码不被兼容”。
_access_log_handler = logging.FileHandler('access.log', encoding='utf-8')
_access_log_handler.setFormatter(logging.Formatter(
    '%(asctime)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S',
))
logging.basicConfig(level=logging.INFO, handlers=[_access_log_handler])

@app.before_request
def log_request():
    method = request.method
    path = request.path
    ip = request.remote_addr
    username = session.get('login_name', '未登录')
    kaohao = session.get('login_kaohao', '')
    log_msg = f"[{ip}] {username}({kaohao}) - {method} {path}"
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
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'logged_in' not in session:
            return redirect(url_for('login_page'))
        kaohao = session.get('login_kaohao', '')
        if kaohao not in op_list:
            ip = get_client_ip()
            ip_admin_warn_count[ip] = ip_admin_warn_count.get(ip, 0) + 1
            logging.warning(f"[安全] {ip}（{kaohao}）尝试访问管理页面，累计 {ip_admin_warn_count[ip]} 次")
            return render_modal(
                '⚠️ 无访问权限',
                '您正在尝试访问需要管理员权限的页面。\n此操作已被记录，请返回首页。',
                color='#e74c3c',
                back_url=url_for('home'),
                back_text='返回首页'
            )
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
op_list = ["10000000003"]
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

def load_state_log():
    """启动时回放 log.txt：恢复密码、OP、封禁、隐私、深色模式、反馈。"""
    global next_feedback_id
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
                                'time': datetime.fromisoformat(event['time']) if event.get('time') else datetime.now(),
                            })
                            next_feedback_id = max(next_feedback_id, fid + 1)
                    elif etype == 'feedback_del':
                        fid = int(event.get('id', 0))
                        feedback_list[:] = [x for x in feedback_list if x.get('id') != fid]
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

load_state_log()
write_state_snapshot()

# 上传目录
UPLOAD_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'wenjian')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'txt',
                      'pdf', 'doc', 'docx', 'ppt', 'pptx', 'zip'}
#文件大小限制
MAX_UPLOAD_SIZE = 767 * 1024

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
        '/lao_6618', '/mzxw', '/ban', '/favicon.ico', '/logout', '/mzxw_download'
    ]
    path = request.path
    is_allowed = False
    for route in allowed_routes_no_login:
        if path == route or path.startswith(route + '/'):
            is_allowed = True
            break
    if 'logged_in' not in session and not is_allowed:
        return redirect(url_for('login_page'))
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
            <button class="btn-link-custom" onclick="location.href='{{ url_for('register_page') }}'">注册</button>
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
            <div class="mb-3">
                <input type="text" class="form-control" name="kaohao" placeholder="请输入考号" required inputmode="numeric">
            </div>
            <div class="mb-3">
                <input type="password" class="form-control" name="password" placeholder="请输入密码" required>
            </div>
            <div class="mb-4">
                <input type="text" class="form-control" name="name" placeholder="请输入真实姓名" required>
            </div>
            <div id="formError" class="form-error"></div>
            <div class="d-flex flex-column align-items-center gap-3">
                <button type="submit" class="btn-submit" id="loginBtn">确认登陆</button>
                <span class="register-link" onclick="location.href='{{ url_for('register_page') }}'">没有账号？注册账号</span>
            </div>
        </form>
        <span class="teacher-link" onclick="location.href='{{ url_for('login_page_teacher') }}'">我是老师🧑‍🏫要登录？</span>
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, show_warning=show_warning, dark_mode_css=dark_mode_css)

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
    <a href="{{ url_for('login_page') }}" class="back-arrow">←</a>
    <div class="login-card">
        <div class="login-title">老师登录</div>
        <div class="warning-text">⚠️ 连续登录失败 5 次，该账号将被临时锁定 5 分钟</div>
        <form action="{{ url_for('do_login_teacher') }}" method="post" id="loginForm">
            <div class="mb-3">
                <input type="text" class="form-control" name="name" placeholder="请输入真实姓名" required>
            </div>
            <div class="mb-3">
                <input type="text" class="form-control" name="subject" placeholder="请输入所教课目" required>
            </div>
            <div class="mb-4">
                <input type="password" class="form-control" name="password" placeholder="请输入密码" required>
            </div>
            <div id="formError" class="form-error"></div>
            <button type="submit" class="btn-submit">确认登陆</button>
        </form>
        <span class="teacher-register-link" onclick="location.href='{{ url_for('register_page_teacher') }}'">我是老师🧑‍🏫要注册？</span>
        <span class="back-link" onclick="location.href='{{ url_for('login_page') }}'">学生登录</span>
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, show_warning=show_warning, dark_mode_css=dark_mode_css)

@app.route('/register_page_teacher')
def register_page_teacher():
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
        .reg-card {
            background: white;
            border-radius: 16px;
            padding: 35px 30px;
            box-shadow: 0 8px 24px rgba(0,0,0,0.1);
            max-width: 400px;
            width: 100%;
            margin-top: 10px;
        }
        .reg-title {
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
        @media (max-width: 480px) {
            .reg-card {
                padding: 25px 18px;
            }
            .reg-title {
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
    <a href="{{ url_for('login_page_teacher') }}" class="back-arrow">←</a>
    <div class="reg-card">
        <div class="reg-title">老师注册</div>
        <form action="{{ url_for('do_register_teacher') }}" method="post" id="registerForm">
            <div class="mb-3">
                <input type="text" class="form-control" name="name" placeholder="请输入真实姓名" required>
            </div>
            <div class="mb-3">
                <input type="text" class="form-control" name="subject" placeholder="请输入所教课目" required>
            </div>
            <div class="mb-3">
                <input type="password" class="form-control" name="password" placeholder="请设置密码" required>
            </div>
            <div class="mb-4">
                <input type="password" class="form-control" name="confirm_password" placeholder="请确认密码" required>
            </div>
            <div id="formError" class="form-error"></div>
            <button type="submit" class="btn-submit">确认注册</button>
        </form>
        <span class="back-link" onclick="location.href='{{ url_for('login_page_teacher') }}'">已有老师账号？去登录</span>
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, dark_mode_css=dark_mode_css)

@app.route('/do_register_teacher', methods=['POST'])
def do_register_teacher():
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
    name = request.form.get('name')
    subject = request.form.get('subject')
    password = request.form.get('password')
    confirm_password = request.form.get('confirm_password')
    if not password or not password.strip():
        return redirect(url_for('register_page_teacher', error='emptypwd'))
    dark_mode = False
    if 'logged_in' in session:
        dark_mode = get_user_dark_mode(session.get('login_kaohao', ''))
    dark_mode_css = get_dark_mode_css(dark_mode)
    if password != confirm_password:
        return redirect(url_for('register_page_teacher', error='pwdmismatch'))
    found = False
    for teacher in teacher_data:
        if teacher['name'] == name and teacher['subject'] == subject:
            found = True
            break
    if not found:
        return redirect(url_for('register_page_teacher', error='notfound'))
    if name in teacher_passwords:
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
            color: #e67e22;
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
            background: #e67e22;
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
    {{ dark_mode_css|safe }}
</head>
<body>
    <div class="modal show d-block" tabindex="-1">
        <div class="modal-dialog modal-dialog-centered" style="max-width: 380px;">
            <div class="modal-content">
                <div class="modal-header">
                    <h5 class="modal-title">提示</h5>
                    <button type="button" class="btn-close" onclick="location.href='{{ url_for('login_page_teacher') }}'"></button>
                </div>
                <div class="modal-body">
                    <p>该老师已注册，请直接登录！</p>
                </div>
                <div class="modal-footer">
                    <button class="btn" onclick="location.href='{{ url_for('login_page_teacher') }}'">去登录</button>
                </div>
            </div>
        </div>
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css, dark_mode_css=dark_mode_css)
    teacher_passwords[name] = password
    append_state_event('teacher_pwd', name=name, password=password)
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
            color: #e67e22;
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
            background: #e67e22;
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
            color: #e67e22;
        }
    </style>
    {{ dark_mode_css|safe }}
</head>
<body>
    <div class="modal show d-block" tabindex="-1">
        <div class="modal-dialog modal-dialog-centered" style="max-width: 380px;">
            <div class="modal-content">
                <div class="modal-header">
                    <h5 class="modal-title">提示</h5>
                    <button type="button" class="btn-close" onclick="location.href='{{ url_for('login_page_teacher') }}'"></button>
                </div>
                <div class="modal-body text-center">
                    <p>老师注册成功！</p>
                    <p class="countdown" id="countdown">3</p>
                    <p>秒后跳转登录</p>
                </div>
                <div class="modal-footer">
                    <button class="btn" onclick="location.href='{{ url_for('login_page_teacher') }}'">立即登录</button>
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
                location.href = '{{ url_for('login_page_teacher') }}';
            } else {
                countdownEl.textContent = count;
            }
        }, 1000);
    </script>
</body>
</html>
''', bootstrap_css=bootstrap_css, dark_mode_css=dark_mode_css)


@app.route('/do_login_teacher', methods=['POST'])
def do_login_teacher():
    ip = get_client_ip()
    if is_ip_banned(ip):
        return render_modal('访问被拒绝', '您的IP已被封禁！请联系管理员处理。', color='#e74c3c', back_url='/')

    _cleanup_login_records()
    name = (request.form.get('name') or '').strip()
    subject = (request.form.get('subject') or '').strip()
    password = request.form.get('password') or ''

    key = _login_key(ip, 'teacher', name)
    lock_wait = get_login_lock_remaining(key)
    if lock_wait > 0:
        return render_modal('登录已锁定', f'登录尝试次数过多，请 {lock_wait} 秒后再试。',
                            color='#e74c3c', back_url='/login_page_teacher')

    found = any(t['name'] == name and t['subject'] == subject for t in teacher_data)
    stored = teacher_passwords.get(name)
    if not found or not stored or stored != password:
        register_login_failure(key)
        lock_wait = get_login_lock_remaining(key)
        if lock_wait > 0:
            return render_modal('登录已锁定', f'登录尝试次数过多，请 {lock_wait} 秒后再试。',
                                color='#e74c3c', back_url='/login_page_teacher')
        return redirect(url_for('login_page_teacher', error='teacher_bad'))

    clear_login_failures(key)
    session.clear()
    session['login_name'] = name
    session['login_kaohao'] = 'teacher_' + name
    session['logged_in'] = True
    session['is_teacher'] = True
    return redirect(url_for('home'))


@app.route('/do_login', methods=['POST'])
def do_login():
    ip = get_client_ip()
    if is_ip_banned(ip):
        return render_modal('访问被拒绝', '您的IP已被封禁！请联系管理员处理。', color='#e74c3c', back_url='/')

    _cleanup_login_records()
    kaohao = (request.form.get('kaohao') or '').strip()
    password = request.form.get('password') or ''
    name = (request.form.get('name') or '').strip()

    key = _login_key(ip, 'student', kaohao)
    lock_wait = get_login_lock_remaining(key)
    if lock_wait > 0:
        return render_modal('登录已锁定', f'登录尝试次数过多，请 {lock_wait} 秒后再试。',
                            color='#e74c3c', back_url='/login_page')

    if kaohao in ban_list:
        return redirect(url_for('ban_page'))

    # 只有“账号已设置密码”且“提交了非空密码”才允许登录，
    # 避免把空密码当成有效密码（data 里很多账号 password 为空）。
    if password:
        for user in user_data:
            if (user['password'] and user['kaohao'] == kaohao
                    and user['password'] == password and user['name'] == name):
                clear_login_failures(key)
                session.clear()
                session['login_name'] = name
                session['login_kaohao'] = kaohao
                session['logged_in'] = True
                session['is_teacher'] = False
                if kaohao not in privacy_settings:
                    privacy_settings[kaohao] = False
                return redirect(url_for('home'))

    register_login_failure(key)
    lock_wait = get_login_lock_remaining(key)
    if lock_wait > 0:
        return render_modal('登录已锁定', f'登录尝试次数过多，请 {lock_wait} 秒后再试。',
                            color='#e74c3c', back_url='/login_page')
    return redirect(url_for('login_page', error='bad'))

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
            return redirect(url_for('login_page'))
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

@app.route('/mzxw_download')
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
        <a class="back" href="javascript:void(0)"
           onclick="if (history.length > 1) { history.back(); } else { location.href='/home'; }"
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
                <p class="meta">版本 1.0.1 · 更新于 {{ last_updated }}</p>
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
                <a class="btn" href="/static/mzxw_app.exe" download>下载 Windows 版</a>
                {% else %}
                <a class="btn ghost" href="javascript:void(0)">暂未上传</a>
                {% endif %}
                <p class="btn-note">ARM64 版本暂未提供</p>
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
                    <span class="name">mzxw_app.exe</span>
                    <span class="size">{{ exe_size }} MB</span>
                    <button class="copy" data-copy="sha-exe" type="button">复制校验值</button>
                    <code id="sha-exe">{{ exe_sha }}</code>
                </li>
                {% endif %}
            </ul>
        </section>

        <div class="notice">
            <b>说明：</b>本站所有安装包均由我方自行编译打包，未经任何第三方修改。在文件未被他人篡改的前提下，
            本站文件不含病毒。请勿关闭手机或电脑的安全防护（如智能应用控制 SAC、防火墙、火绒），
            若因关闭防护导致安全问题，我方不承担责任。Windows 客户端仅适用于 Windows 系统，安卓客户端仅适用于安卓系统。
        </div>

        <p class="updated">最后更新：{{ last_updated }}</p>
    </main>

    <footer class="footer">
        粤ICP备00000000号 &nbsp;|&nbsp;
        <a href="http://beian.miit.gov.cn" target="_blank" rel="noopener">http://beian.miit.gov.cn</a>
    </footer>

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
     apk_exists=apk_exists, exe_exists=exe_exists)


def public_account_captcha_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        return f(*args, **kwargs)
    return decorated_function

@app.route('/card')
@login_required
@public_account_captcha_required
def card():
    login_name = session.get('login_name', '')
    login_kaohao = session.get('login_kaohao', '')
    filtered_user_data = []
    for user in user_data:
        if user['kaohao'] in hidden_users:
            continue
        if privacy_settings.get(user['kaohao'], False):
            if user['kaohao'] == login_kaohao or login_kaohao == "10000000003":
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
    <button class="news-btn" onclick="location.href='{{ url_for('news_informal') }}'">《每周新闻》非正式刊</button>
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

@app.route('/news_informal')
@login_required
def news_informal():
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
            font-size: 30px;
            font-weight: bold;
            color: #1a3b8c;
            text-align: center;
        }
        @media (max-width: 480px) {
            .title {
                font-size: 22px;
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
    <a href="{{ url_for('news') }}" class="back-arrow">←</a>
    <div class="title">暂没有提供《每周新闻》非正式刊的想法</div>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, dark_mode_css=dark_mode_css)

@app.route('/xian')
@login_required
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
    <button class="xian-btn gov" onclick="window.open('https://github.com/', '_blank')">查看网页源代码（隐私保护板）</button>
    <button class="xian-btn gov" onclick="window.open('https://www.gov.cn/zhengce/', '_blank')">中国政府网</button>
    <button class="xian-btn boring" onclick="window.open('https://ysnb.com.cn', '_blank')">无聊</button>
    <button class="xian-btn bilibili" onclick="window.open('https://www.bilibili.com/', '_blank')">bilibili小约翰可汗</button>
    <button class="xian-btn bj" onclick="window.open('https://example.com/', '_blank')">班级管理</button>
    <button class="xian-btn yy" onclick="window.open('https://example.com/', '_blank')">英语打卡</button>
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
                    <div class="sidebar-item" onclick="location.href='{{ url_for('upload_page') }}'">文件上传</div>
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
            </div>
        </div>
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, login_name=login_name, is_hidden=is_hidden, is_public=is_public, dark_mode_css=dark_mode_css)

# ====================== 文件上传/反馈页面 ======================
@app.route('/upload')
@login_required
def upload_page():
    login_kaohao = session.get('login_kaohao', '')
    login_name = session.get('login_name', '')
    now = datetime.now()
    is_admin = (login_kaohao in op_list)
    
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
    <a href="{{ url_for('user') }}" class="back-arrow">←</a>
    <div class="upload-card">
        <div class="page-title" id="pageTitle">文件上传</div>

        <!-- 文件上传区域 -->
        <div id="uploadPanel">
            <form action="{{ url_for('do_upload') }}" method="post" enctype="multipart/form-data" id="uploadForm">
                <div class="drop-zone" id="dropZone">
                    <input class="drop-input" type="file" name="file" id="fileInput" accept=".png,.jpg,.jpeg,.txt,.pdf,.doc,.docx,.ppt,.pptx,.zip" required>
                    <div class="drop-inner">
                        <div class="drop-icon">📂</div>
                        <div class="drop-text">点击选择文件，或将文件拖拽到此处</div>
                        <div class="drop-hint" id="fileNameHint">支持 png、jpg、jpeg、txt、pdf、doc、docx、ppt、pptx、zip，最大 767KB</div>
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

        <!-- 反馈区域（默认隐藏） -->
        <div id="feedbackPanel" style="display:none;">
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
            <span class="switch-label" id="labelLeft">文件上传</span>
            <label class="switch">
                <input type="checkbox" id="modeToggle" onchange="toggleMode()">
                <span class="slider"></span>
            </label>
            <span class="switch-label" id="labelRight">反馈</span>
        </div>

        <button class="btn-back" onclick="location.href='{{ url_for('user') }}'">返回</button>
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
            document.getElementById('pageTitle').textContent = on ? '反馈' : '文件上传';
        }

        // ===== 拖拽上传 =====
        (function() {
            const dropZone = document.getElementById('dropZone');
            const fileInput = document.getElementById('fileInput');
            const fileNameHint = document.getElementById('fileNameHint');
            if (!dropZone || !fileInput) return;

            const defaultHint = fileNameHint ? fileNameHint.textContent : '';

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

            fileInput.addEventListener('change', showFileName);

            ['dragenter', 'dragover'].forEach(function(evt) {
                dropZone.addEventListener(evt, function(e) {
                    e.preventDefault();
                    e.stopPropagation();
                    dropZone.classList.add('dragover');
                });
            });

            ['dragleave', 'drop'].forEach(function(evt) {
                dropZone.addEventListener(evt, function(e) {
                    e.preventDefault();
                    e.stopPropagation();
                    dropZone.classList.remove('dragover');
                });
            });

            dropZone.addEventListener('drop', function(e) {
                e.preventDefault();
                e.stopPropagation();
                dropZone.classList.remove('dragover');
                const files = e.dataTransfer && e.dataTransfer.files;
                if (!files || files.length === 0) return;
                // 只取第一个文件
                const dt = new DataTransfer();
                dt.items.add(files[0]);
                fileInput.files = dt.files;
                showFileName();
            });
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
            window.history.replaceState({}, '', '/upload');
        } else if (urlParams.get('toast') === 'err') {
            showToast('上传失败：文件类型或大小不符合要求（最大 767KB）');
            window.history.replaceState({}, '', '/upload');
        }
    </script>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, files=files, feed_html=feed_html, dark_mode_css=dark_mode_css)

@app.route('/do_upload', methods=['POST'])
@login_required
def do_upload():
    if 'file' not in request.files:
        return redirect(url_for('upload_page', toast='err'))
    f = request.files['file']
    if not f or not f.filename:
        return redirect(url_for('upload_page', toast='err'))
    if not allowed_file(f.filename):
        return redirect(url_for('upload_page', toast='err'))
    # 检查大小（最大 767KB）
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
    return redirect(url_for("upload_page", toast='feedback'))

@app.route('/del_feed/<int:fid>', methods=['POST'])
@login_required
def del_feed(fid):
    current_kaohao = session.get('login_kaohao', '')
    current_name = session.get("login_name", "")
    is_admin = current_kaohao in op_list
    target = None
    for item in feedback_list:
        if item['id'] == fid:
            target = item
            break
    if target is None:
        return redirect(url_for("upload_page"))
    delta = (datetime.now() - target['time']).total_seconds()
    if is_admin or (target['name'] == current_name and delta < 120):
        feedback_list.remove(target)
        append_state_event('feedback_del', id=fid)
    return redirect(url_for("upload_page"))

# 保留旧 /feedback 兼容（重定向到上传页）
@app.route('/feedback')
@login_required
def feedback():
    return redirect(url_for('upload_page'))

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
        .reg-card {
            background: white;
            border-radius: 16px;
            padding: 30px 25px;
            box-shadow: 0 8px 24px rgba(0,0,0,0.1);
            max-width: 420px;
            width: 100%;
            margin-top: 10px;
        }
        .reg-title {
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
            box-shadow: 0 0 0 0.2rem rgba(26,59,140,0.15);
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
        .login-link {
            color: #1a3b8c;
            cursor: pointer;
            text-decoration: underline;
            font-size: 14px;
            white-space: nowrap;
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
        @media (max-width: 480px) {
            .reg-card {
                padding: 20px 16px;
            }
            .reg-title {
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
    <div class="reg-card">
        <div class="reg-title">注册</div>
        <div id="formError" class="form-error"></div>
        <form action="{{ url_for('do_register') }}" method="post" id="registerForm">
            <div class="mb-3">
                <input type="text" class="form-control" name="kaohao" placeholder="请输入考号" required inputmode="numeric">
            </div>
            <div class="mb-3">
                <input type="password" class="form-control" name="password" placeholder="请设置新密码" required>
            </div>
            <div class="mb-4">
                <input type="text" class="form-control" name="name" placeholder="请输入真实姓名" required>
            </div>
            <div class="d-flex flex-column flex-sm-row align-items-center gap-3">
                <button type="submit" class="btn-submit">确认注册</button>
                <span class="login-link" onclick="location.href='{{ url_for('login_page') }}'">已有账号？登陆账号</span>
            </div>
        </form>
        <span class="teacher-register-link" onclick="location.href='{{ url_for('register_page_teacher') }}'">我是老师🧑‍🏫要注册？</span>
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, dark_mode_css=dark_mode_css)

@app.route('/do_register', methods=['POST'])
def do_register():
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
    kaohao = request.form.get('kaohao')
    new_pwd = request.form.get('password')
    name = request.form.get('name')
    if not new_pwd or not new_pwd.strip():
        return redirect(url_for('register_page', error='emptypwd'))
    target_user = None
    for user in user_data:
        if user['kaohao'] == kaohao and user['name'] == name:
            target_user = user
            break
    if target_user is not None:
        if target_user['password'] != '':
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
                    <p>已注册</p>
                    <p class="countdown" id="countdown">3</p>
                    <p>秒后登录</p>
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
        target_user['password'] = new_pwd
        append_state_event('user_pwd', kaohao=target_user['kaohao'], password=new_pwd)
        return redirect(url_for('login_page'))
    else:
        return redirect(url_for('register_page', error='mismatch'))

@app.route('/txzp')
@login_required
def txzp():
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
    <div class="photo-grid">
        {% for i in range(1, 21) %}
        <img src="/static/mzxw_txzp_{{ i }}.jpg" alt="同学照片 {{ i }}" loading="lazy" data-n="{{ i }}" data-step="0" onclick="viewPhoto(this)" onerror="photoFallback(this)">
        {% endfor %}
    </div>
    <script>
        function photoFallback(img) {
            var step = parseInt(img.getAttribute('data-step') || '0', 10);
            var n = img.getAttribute('data-n');
            var exts = ['png', 'jpeg', 'webp'];
            if (step < exts.length) {
                img.setAttribute('data-step', String(step + 1));
                img.src = '/static/mzxw_txzp_' + n + '.' + exts[step];
            } else {
                img.style.display = 'none';
            }
        }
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
''', bootstrap_css=bootstrap_css, bg_color=bg_color, dark_mode_css=dark_mode_css)

@app.route('/home')
@login_required
def home():
    login_name = session.get('login_name', '')
    login_kaohao = session.get('login_kaohao', '')
    is_teacher = session.get('is_teacher', False)
    is_public = session.get('public_account', False)
    show_admin = login_kaohao in op_list
    if is_public:
        welcome_msg = "您登录的是公共账号"
    else:
        welcome_msg = f"欢迎你，{login_name}！"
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
        <button class="menu-btn" onclick="location.href='{{ url_for('news') }}'">《每周新闻》</button>
        <button class="menu-btn" onclick="location.href='{{ url_for('card') }}'">师生档案</button>
        <button class="menu-btn" onclick="location.href='{{ url_for('txzp') }}'">同学照片</button>
        <button class="menu-btn" onclick="location.href='{{ url_for('upload_page') }}'">文件上传</button>
        <button class="menu-btn" onclick="location.href='{{ url_for('mzxw_download') }}'">软件下载</button>
        <button class="menu-btn" onclick="location.href='{{ url_for('xian') }}'">闲得慌</button>
        <button class="btn-logout" onclick="location.href='{{ url_for('logout') }}'">退出登录</button>
    </div>
    <div class="footer-custom">
        粤ICP备00000000号 &nbsp;|&nbsp; <a href="http://beian.miit.gov.cn" target="_blank">http://beian.miit.gov.cn</a>
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, login_name=login_name, show_admin=show_admin, is_teacher=is_teacher, is_public=is_public, welcome_msg=welcome_msg, dark_mode_css=dark_mode_css)

# ====================== 管理员模块 ======================
@app.route('/admin')
@check_admin_access
@login_required
def admin():
    kaohao = session.get('login_kaohao', '')
    if kaohao not in op_list:
        # 无权限只做拒绝访问，不再把账号加入封禁列表
        return redirect(url_for('home'))
    is_dong = kaohao == "10000000003"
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
        {% if is_dong %}
        <button class="admin-btn" onclick="location.href='{{ url_for('admin_op') }}'">管理人员</button>
        <button class="admin-btn" onclick="location.href='{{ url_for('admin_ip') }}'">IP管理</button>
        {% endif %}
    </div>
</body>
</html>
''', bootstrap_css=bootstrap_css, bg_color=bg_color, is_dong=is_dong, dark_mode_css=dark_mode_css)

@app.route('/admin/ip')
@login_required
def admin_ip():
    kaohao = session.get('login_kaohao', '')
    if kaohao != "10000000003":
        # 仅超级管理员可访问；无权限不封禁，直接回管理页
        return redirect(url_for('admin'))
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
    kaohao = session.get('login_kaohao', '')
    if kaohao != "10000000003":
        return redirect(url_for('admin'))
    unban_ip(ip)
    return redirect(url_for('admin_ip'))

@app.route('/admin/add_ip', methods=['POST'])
@login_required
def admin_add_ip():
    kaohao = session.get('login_kaohao', '')
    if kaohao != "10000000003":
        return redirect(url_for('admin'))
    ip_text = request.form.get('ip_addresses', '').strip()
    if ip_text:
        ips = [ip.strip() for ip in ip_text.split('\n') if ip.strip()]
        ban_ips(ips)
    return redirect(url_for('admin_ip'))

@app.route('/noalladmin')
@login_required
def noalladmin():
    kaohao = session.get('login_kaohao', '')
    if kaohao not in op_list:
        # 无权限只做拒绝访问，不再把账号加入封禁列表
        return redirect(url_for('home'))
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
    kaohao = session.get('login_kaohao', '')
    if kaohao != "10000000003":
        # 仅超级管理员可访问；无权限不封禁，直接回管理页
        return redirect(url_for('admin'))
    op_html = ""
    for idx, user in enumerate(user_data, 1):
        if user['kaohao'] in op_list:
            op_html += f"<p>账号{idx}：{user['name']}（{user['kaohao']}）</p>"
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
                <h2 class="page-title">选择管理</h2>
                <form id="operateForm" method="post">
                    <div class="check-group">
                        {% for i in range(1, (user_data|length) + 1) %}
                        {% set idx = i - 1 %}
                        {% set disabled = 'disabled' if idx == 2 else '' %}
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
                            <button type="submit" formaction="{{ url_for('do_give_op') }}" class="operate-btn">给予OP</button>
                            <button type="submit" formaction="{{ url_for('do_revoke_op') }}" class="operate-btn">取消OP</button>
                        </div>
                    </div>
                </form>
            </div>
            <div class="col-md-3">
                <div class="sidebar">
                    <h3>管理人员列表</h3>
                    {{ op_html|safe if op_html else "<p style='text-align:center;color:#aaa;'>暂无管理人员</p>" }}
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
''', bootstrap_css=bootstrap_css, bg_color=bg_color, user_data=user_data, op_html=op_html, dark_mode_css=dark_mode_css)

@app.route('/do_give_op', methods=['POST'])
@login_required
def do_give_op():
    if session.get('login_kaohao') != "10000000003":
        return redirect(url_for('home'))
    selected = request.form.getlist('acc_id')
    for num in selected:
        idx = int(num) - 1
        if 0 <= idx < len(user_data):
            if idx == 2:
                continue
            kh = user_data[idx]['kaohao']
            if kh not in op_list:
                op_list.append(kh)
                append_state_event('op', kaohao=kh, value=True)
    return redirect(url_for('admin_op'))

@app.route('/do_revoke_op', methods=['POST'])
@login_required
def do_revoke_op():
    if session.get('login_kaohao') != "10000000003":
        return redirect(url_for('home'))
    selected = request.form.getlist('acc_id')
    for num in selected:
        idx = int(num) - 1
        if 0 <= idx < len(user_data):
            if idx == 2:
                continue
            kh = user_data[idx]['kaohao']
            if kh in op_list:
                op_list.remove(kh)
                append_state_event('op', kaohao=kh, value=False)
    return redirect(url_for('admin_op'))

@app.route('/admin/ban')
@login_required
def admin_ban():
    kaohao = session.get('login_kaohao', '')
    if kaohao not in op_list:
        # 无权限只做拒绝访问，不再把账号加入封禁列表
        return redirect(url_for('home'))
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
    if kaohao not in op_list:
        # 无权限只做拒绝访问，不再把账号加入封禁列表
        return redirect(url_for('home'))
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
    if kaohao not in op_list:
        return jsonify({'success': False, 'message': '无权限'})
    students = []
    for idx, user in enumerate(user_data, 1):
        if kaohao != "10000000003":
            if user['kaohao'] in op_list and user['kaohao'] != kaohao:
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
    if kaohao not in op_list:
        return jsonify({'success': False, 'message': '无权限'})
    user_id = request.form.get('user_id', type=int)
    if not user_id or user_id < 1 or user_id > len(user_data):
        return jsonify({'success': False, 'message': '无效的账号序号'})
    idx = user_id - 1
    if idx >= len(user_data):
        return jsonify({'success': False, 'message': '用户不存在'})
    user = user_data[idx]
    if kaohao != "10000000003":
        if user['kaohao'] in op_list and user['kaohao'] != kaohao:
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
    if session.get('login_kaohao') not in op_list:
        return redirect(url_for('home'))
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
            if kh not in ban_list:
                ban_list.append(kh)
                append_state_event('ban', kaohao=kh, value=True)
    return redirect(url_for('admin_ban'))

@app.route('/do_unban', methods=['POST'])
@login_required
def do_unban():
    if session.get('login_kaohao') not in op_list:
        return redirect(url_for('home'))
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
    if session.get('login_kaohao') not in op_list:
        return redirect(url_for('home'))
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
