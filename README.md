# 每周新闻 · 折桂叁班班级站点

一个面向班级内部使用的综合网站，基于 **Flask** 开发，单文件承载全部页面。
提供新闻刊发、个人信息卡、同学照片、文件上传、班级导航、后台管理等模块。

- 线上地址：<https://lao6618.cn>
- 站点入口：`/home`（登录后首页）
- 单文件体量：约 8300 行 / 310 KB，49 个路由

---

## 一、功能一览

| 模块 | 路由 | 说明 |
|---|---|---|
| 登录 / 注册 | `/login_page`、`/register` | 学生用「考号 + 姓名 + 密码」登录；需注册后由本人设置密码 |
| 教师入口 | `/login_page_teacher`、`/register_page_teacher` | 教师用「姓名 + 科目 + 密码」登录，独立账号体系 |
| 首页 | `/home` | 登录后的功能聚合页，按角色显示不同入口 |
| 新闻 | `/news`、`/news_formal`、`/news_informal`、`/news_rule` | 正式刊、非正式刊（暂未开放）、投稿规则 |
| 个人信息卡 | `/card` | 个人资料/信息展示卡片 |
| 同学照片 | `/txzp` | 班级同学照片墙 |
| 文件上传 | `/upload`、`/do_upload` | 上传班级文件，白名单校验 + 大小限制 |
| 班级导航 | `/xian` | 常用站点快捷入口（政府网、B 站等） |
| 客户端下载 | `/mzxw`、`/mzxw_download` | 下载安卓 APK / Windows EXE，页面自动读取文件大小与 SHA-256 |
| 意见反馈 | `/feedback`、`/do_feedback` | 提交与查看反馈，管理员可删除 |
| 个人设置 | `/settings`、`/do_settings` | 深色模式、隐私开关等个人偏好 |
| 修改密码 | `/change_pwd`、`/do_modify_pwd` | 用户自助改密 |
| 公共账号 | `/lao_6618` | 免登录进入公共浏览模式（访客视角） |
| 管理后台 | `/admin`、`/admin/ip`、`/admin/op`、`/admin/ban`、`/admin/password` | IP 管理、管理员授权、账号封禁/解封、重置用户密码 |
| 人机校验 | `/refresh_captcha`、`/verify_captcha` | 登录/敏感操作前的图形验证码 |

---

## 二、技术栈

- **后端**：Python 3 / Flask（唯一第三方依赖），`werkzeug`（随 Flask 安装）
- **前端**：Jinja2 模板字符串 + 原生 CSS/JS，无构建步骤、无前端框架
- **会话**：Flask `session`（签名 Cookie）
- **反向代理**：nginx（HTTPS 终止、静态资源、PWA 相关头部注入）
- **部署面板**：宝塔面板

`requirements.txt`：

```txt
Flask>=2.0
```

---

## 三、目录结构

```text
lao_6618.py               主程序（全部路由与页面模板）
README.md                 本文件
log.txt                   状态事件日志（JSON Lines，运行后自动生成）
ban.txt                   IP 封禁列表（运行后自动生成）
access.log                访问日志（UTF-8，运行后自动生成）
static/
  ├─ wenjian/             用户上传文件目录（自动创建）
  ├─ mzxw_app.apk         安卓客户端安装包（下载页读取）
  ├─ mzxw_app.exe         Windows 客户端（下载页读取）
  └─ pwa/                 PWA 图标与 manifest（icon-192/512、apple-touch-icon）
```

> 本项目**不使用数据库**，所有业务状态以「事件日志」形式落盘，详见下一节。

---

## 四、数据存储方式（重要）

程序采用 **事件溯源（Event Sourcing）** 的轻量实现：

1. 每次状态变更（改密码、授权、封禁、隐私设置、反馈）都会向 `log.txt` **追加一行 JSON**；
2. 程序启动时按顺序**回放**该文件，把密码、OP 名单、封禁名单、深色模式等状态恢复到内存；
3. 首次运行且 `log.txt` 不存在时，会把内置初始数据写成一份快照。

事件类型示例：`user_pwd`、`teacher_pwd`、`op`、`ban`、`privacy`、`dark`、`feedback_add`、`feedback_del`。

⚠️ **安全提示**
- `log.txt` 中保存的是**明文密码**，请勿提交到公开仓库、勿放进 Web 根目录、勿随源码外传。
- 迁移服务器时，`log.txt` 与 `ban.txt` 必须一并复制，否则所有用户密码与封禁状态会丢失。
- 如需彻底重置数据，删除 `log.txt` 后重启即可（会按代码内置初始数据重新生成）。

---

## 五、本地运行

```bash
# 1. 安装依赖
pip install flask

# 2. 设置会话密钥（生产环境必须设置，否则使用默认的开发密钥）
export SECRET_KEY="换成你自己的随机字符串"

# 3. 启动
python lao_6618.py
```

默认监听 `127.0.0.1:5001`，浏览器打开 <http://127.0.0.1:5001> 即可。

> Windows 下设置环境变量：`set SECRET_KEY=你的随机字符串`（cmd）或 `$env:SECRET_KEY="..."`（PowerShell）。

---

## 六、部署说明

1. 将项目目录上传到服务器（如 `/www/wwwroot/lao6618.cn/`）。
2. 安装依赖：`pip install -r requirements.txt`。
3. 设置环境变量 `SECRET_KEY`。
4. 常驻运行（当前方式）：后台启动内置服务器，监听 `127.0.0.1:5001`。
   ```bash
   nohup python lao_6618.py >> run.log 2>&1 &
   ```
5. nginx 站点配置反向代理到 `127.0.0.1:5001`，并负责 443 HTTPS、静态资源缓存。
6. 修改代码后需**重启进程**才生效（Flask 未开启 debug 自动重载）。

生产环境建议改用 WSGI 容器，例如：

```bash
pip install waitress
waitress-serve --listen=127.0.0.1:5001 lao_6618:app
```

---

## 七、安全机制

| 机制 | 说明 |
|---|---|
| 登录失败锁定 | 同一「IP + 角色 + 账号」10 分钟内失败 5 次，锁定 5 分钟（不永久封 IP） |
| 图形验证码 | 登录及敏感接口需通过验证码校验 |
| IP 封禁 | 支持手动/自动封禁，`ban.txt` 持久化，管理员可在后台解封 |
| 地域限制 | 通过 `ip-api.com` 判断来源国，非中国大陆 IP 可被拦截 |
| 上传校验 | 扩展名白名单：`png jpg jpeg txt pdf doc docx ppt pptx zip`；单文件上限 767 KB；请求体上限 2 MB |
| 会话安全 | 全站 `login_required` 装饰器守卫，教师/学生双角色隔离 |
| 日志审计 | `before_request` 记录 IP、账号、方法、路径到 `access.log`（显式 UTF-8） |

---

## 八、常见问题

**Q：登录提示「登录已锁定」怎么办？**
A：同一账号连续输错 5 次会锁定 5 分钟，等待后重试即可；忘记密码请联系管理员在 `/admin/password` 重置。

**Q：下载页显示的版本大小不对？**
A：下载页读取的是 `static/mzxw_app.apk`、`static/mzxw_app.exe` 的**实际**文件大小与哈希（带缓存），替换文件后刷新即可，无需改代码。

**Q：上传文件失败？**
A：检查扩展名是否在白名单内、大小是否超过 767 KB（站点级请求体上限 2 MB）。

**Q：页面改了没生效？**
A：Flask 未开启 debug 自动重载，改完代码必须重启进程。

**Q：数据怎么备份？**
A：备份整个目录即可，核心是 `log.txt`（业务状态）、`ban.txt`（封禁记录）、`static/wenjian/`（上传文件）。

---

## 九、版本

| 版本 | 说明 |
|---|---|
| v2.3.1 | 全局 UI 增强（View Transitions、按压回弹、错误抖动）、状态事件日志、IP 限流改造 |
| v2.x | 新增个人信息卡、同学照片、客户端下载、PWA 支持 |
| v1.x | 初版：登录、新闻刊发、文件上传 |

---

## 十、许可

仅用于折桂叁班班级内部交流使用，未经作者同意请勿用于其他用途或公开分发。
