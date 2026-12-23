# OpenEMR 「API + UI + DB + CI/CD」全链路混合自动化测试框架

基于 **Docker 本地化部署 OpenEMR 7.0.2 + MariaDB 10.11**，使用 **Python + Playwright + Pytest + PyMySQL + Allure + GitHub Actions** 构建的医疗管理系统全链路混合自动化测试框架。

项目覆盖 OAuth2 鉴权与越权校验、患者/就诊 REST API CRUD、核心计费收款主线的 **UI + 网络接口 + MySQL 数据库三端一致性校验**、Playwright `page.route()` 故障注入（500 / 网络超时防脏扣款）、`pytest-xdist` 并发隔离、Allure 可观测性（失败自动挂载 Trace / 截图 / 接口日志）以及可选 AI 失败归因与飞书/钉钉 Webhook 通知。

---

## 系统架构

```mermaid
flowchart LR
    subgraph Env["本地 / CI 容器化被测环境 (Docker Compose)"]
        Web["OpenEMR 7.0.2\nHTTP :8300 / HTTPS :9300"]
        DB["MariaDB 10.11\nTCP :3307"]
        Web <--> DB
    end

    subgraph Framework["混合自动化测试框架 (Pytest + xdist)"]
        Cfg["config/settings.py\n(.env 环境变量管理)"]
        ApiLayer["api/\nOAuth2 Token 缓存 & REST Service"]
        DbLayer["db/mysql_client.py\nPyMySQL 落库校验 & Teardown 清理"]
        PomLayer["pages/\nBasePage + 5 个页面对象 (无断言)"]
        Tests["tests/\napi/ (32) + e2e/ (10, 含 3 条故障注入)"]
        Obs["conftest.py + utils/ai_triage.py\nper-worker storage_state + Trace/截图/日志 + AI 归因"]
    end

    subgraph CI["CI/CD & 报告可观测性"]
        GHA[".github/workflows/ci.yml\nsmoke / api / e2e 分层执行"]
        Allure["Allure Report\n(Trace.zip / PNG / API Logs)"]
        Notify["scripts/notify_webhook.py\n飞书 / 钉钉通知"]
    end

    Cfg --> ApiLayer & DbLayer & PomLayer
    Tests --> ApiLayer & DbLayer & PomLayer
    ApiLayer -->|OAuth2 + HTTPS REST| Web
    PomLayer -->|Playwright Chromium + page.route / expect_response| Web
    DbLayer -->|PyMySQL 直连校验 & 清理| DB
    Tests --> Obs --> Allure --> Notify
    GHA --> Env & Framework
```

---

## 目录结构

```text
openemr_ui_automation/
├── .github/workflows/ci.yml        # GitHub Actions 流水线（起容器 -> 初始化 -> 分层跑 -> Allure -> 通知）
├── api/
│   ├── auth.py                     # OAuth2 Password Grant Token 管理（按 scope 缓存与过期前自动刷新）
│   ├── client.py                   # requests.Session 封装 + 最近 20 条接口请求/响应日志缓冲
│   └── patient_service.py          # Patient / Encounter / Facility 领域 API Service
├── config/
│   └── settings.py                 # .env 环境变量集中加载（无硬编码密钥/密码）
├── data/
│   └── patients.json               # 虚构患者测试模板
├── db/
│   └── mysql_client.py             # PyMySQL 直连查询（patient_data / form_encounter / billing / ar_activity）与级联清理
├── pages/
│   ├── base_page.py                # OpenEMR 多 iframe 导航等待与原生 dialog 安全监听
│   ├── login_page.py               # 登录页（含首启注册遮罩防御与语言切换）
│   ├── patient_page.py             # 患者登记、查重弹窗、modalframe 搜索与选人
│   ├── encounter_page.py           # 就诊创建与 Visit History 打开 API 预置就诊
│   ├── fee_sheet_page.py           # Fee Sheet CPT4 99213 添加、定价与 POST 拦截
│   └── billing_page.py             # Payment 应收/余额读取、现金收款与 Generate Invoice 拦截
├── scripts/
│   ├── start_env.ps1               # Windows 一键拉起容器 + 自动初始化 + Phase 1 三端连通验证
│   ├── init_openemr_api.py         # 跨平台轮询就绪、开启 REST API/OAuth2、动态注册并启用客户端
│   ├── verify_phase1.py            # Web 登录 + OAuth2 API + MySQL 直连三端连通性验证
│   ├── ai_triage.py                # 可选 AI 失败归因后处理脚本（OpenAI/DeepSeek 兼容，无 Key 自动跳过）
│   └── notify_webhook.py           # Allure 结果去重统计 + 飞书/钉钉 Webhook 通知脚本
├── tests/
│   ├── api/                        # 32 条接口自动化用例（OAuth2 鉴权/越权、Patient/Encounter CRUD、边界/幂等/异常码）
│   └── e2e/                        # 10 条 E2E 用例（登录、患者 UI+DB、三端一致计费主线、3 条 page.route 故障注入）
├── utils/
│   ├── data_factory.py             # worker_id + UTC 时间戳 + UUID 并发隔离数据工厂
│   └── ai_triage.py                # Trace 摘要提取 + 4 类失败归因分类器
├── conftest.py                     # per-worker storage_state 复用、API 造数 fixture、teardown 清理、Allure 失败附件钩子
├── docker-compose.yml              # OpenEMR 7.0.2 + MariaDB 10.11 容器编排与健康检查
├── pytest.ini                      # Pytest markers（smoke / api / e2e / fault）与 Allure 输出配置
├── requirements.txt                # Python 依赖清单
└── .env.example                    # 环境变量模板
```

---

## 核心工程设计与稳定性治理

1. **API 秒级造数 + DB 幂等清理**：E2E 用例通过 `api_patient` / `api_patient_with_encounter` fixture 经 REST API 毫秒级创建前置患者与就诊，用例结束通过 `created_pids` teardown 级联清理 `ar_activity` / `ar_session` / `billing` / `forms` / `form_encounter` / `patient_data`，跑完数据库零残留。
2. **三端一致性校验**：核心计费主线（[tests/e2e/test_billing_e2e.py](tests/e2e/test_billing_e2e.py)）同时断言 **UI 页面余额（100.00 → 60.00）**、**Playwright `expect_response` 拦截 `/forms/fee_sheet/new.php` 与 `/front_payment.php` HTTP 200 响应体**、以及 **MySQL `billing` 与 `ar_activity` 计算净余额完全一致**。
3. **Per-Worker `storage_state` 登录态复用**：OpenEMR 默认 `prevent_browser_refresh=2` 会在首次打开 `main.php` 后销毁 `token_main`，且将当前选中患者存放在服务端 PHP `$_SESSION['pid']`。项目在初始化阶段将 `prevent_browser_refresh` 设为 `0`，并在 session 级按 `xdist` 的 `worker_id` 持久化独立 `storage_state/auth_{worker_id}.json`：单 worker 内用例免重复登录，跨 worker 会话天然隔离不串号。
4. **根治无慢放模式下的真实 Flaky**：
   - 在 `browser_context_args` 中开启 `reduced_motion="reduce"`，消除本地高速响应时 Bootstrap 4 模态框 300ms fade 过渡期内 `dlgclose()` 被 `_isTransitioning` 静默丢弃导致的白屏卡死；
   - 精确区分 Fee Sheet 选码 `OK` 与 `Save Current` 的双 POST 时序，等待 `bill[0][id]` 落库后再填价保存，消除重复计费与价格被覆盖竞态；
   - 全局零 `time.sleep` 硬等待。
5. **故障注入防脏扣款**：通过 `page.route()` 模拟 Fee Sheet POST 返回 500、Payment POST 返回 500 与网络超时中断（`route.abort("timedout")`），同时校验前端错误/未出票与 MySQL 无误扣款流水。

---

## 快速开始（Windows PowerShell）

### 1. 安装依赖
```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium
```

### 2. 一键启动本地 OpenEMR + MariaDB 并初始化 OAuth2
```powershell
.\scripts\start_env.ps1
```
*(自动从 `.env.example` 生成 `.env`，启动容器、轮询建表就绪、开启 REST API & OAuth2 Password Grant、注册启用客户端并运行三端连通性验证。)*

### 3. 分层运行与并发执行
```powershell
# 冒烟集（API + 核心三端主线 + 登录）
pytest -m smoke -v

# 接口测试集（32 条）
pytest -m api -n 4 --reruns 1 --reruns-delay 1

# E2E + 故障注入测试集（10 条）
pytest -m e2e -n 4 --reruns 1 --reruns-delay 1

# 全量并发回归（42 条）
pytest -n 4 --reruns 1 --reruns-delay 1 --clean-alluredir

# 生成 Allure 报告（需已安装 Allure CLI）
allure generate allure-results --clean -o allure-report
allure open allure-report

# 可选：AI 失败归因 & 通知预览（未配置密钥时自动跳过）
python scripts/ai_triage.py
python scripts/notify_webhook.py --dry-run
```

---

## 实测数据（本地 Docker 环境）

| 指标项 | 实测结果 |
| :--- | :--- |
| **Phase 1 三端连通性验证** | Web 登录 + OAuth2 REST API + MySQL 直连 **3/3 通过**，耗时 **1.88s** |
| **接口自动化用例（`tests/api/`）** | **32 条**（全部通过，单跑串行 **5.95s**） |
| **UI / E2E 用例（`tests/e2e/`）** | **10 条**（含 1 条三端一致性主线 + 3 条 `page.route()` 故障注入） |
| **Smoke 冒烟分层（`-m smoke`）** | **5/5 通过**，耗时 **10.24s** |
| **全量串行执行（`pytest`）** | **42/42 通过**，0 失败，耗时 **44.24s** |
| **全量 4 进程并发（`pytest -n 4 --reruns 1`）** | **42/42 通过**，0 失败，耗时 **28.46s**（较串行提速 **35.7%**） |
| **数据清理幂等性** | 全量跑完后 `patient_data / form_encounter / billing / ar_activity` 残留行数均为 **0** |
| **硬等待检查** | 全仓 Python 代码 `time.sleep` 出现次数：**0** |
