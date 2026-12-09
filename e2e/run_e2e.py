"""Career Studio 端到端冒烟（5 条主流程）。

用法（Windows 本机，需系统 Chrome/Edge）：
    cd backend
    uv run python ../e2e/run_e2e.py

脚本会：
- 在临时目录建独立 SQLite（不碰开发库），跑 alembic upgrade head；
- 启动 8010 API、8010 对应 Worker、5180 Vite（避开开发服务的 8000/5173）；
- 用 Playwright（系统 Chrome/Edge）跑工作台/资料库/简历导出 PDF/投递/设置五条流程；
- 结束后清理子进程；失败时保留临时目录并打印各进程日志末尾。
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
API = "http://127.0.0.1:8010"
WEB = "http://127.0.0.1:5180"

temp_root = Path(tempfile.mkdtemp(prefix="career-e2e-"))
db_path = temp_root / "e2e.db"
storage = temp_root / "storage"

env = os.environ.copy()
# 默认强制关闭 Dify：CI/日常 E2E 只验证确定性 fallback，不访问外部模型。
# E2E_REAL_DIFY=1 时从根 .env 读取 DIFY_*，用于手动浏览器 AI smoke；CI 永不设置。
REAL_DIFY = os.getenv("E2E_REAL_DIFY") == "1"
if REAL_DIFY:
    from dotenv import dotenv_values

    for key, value in dotenv_values(ROOT / ".env").items():
        if key.startswith("DIFY_"):
            env[key] = value or ""
else:
    env.update({
        "DIFY_BASE_URL": "",
        "DIFY_SUGGEST_API_KEY": "",
        "DIFY_AUDIT_API_KEY": "",
    })
    for name in ("DIFY_SUGGEST_VERSION", "DIFY_AUDIT_VERSION"):
        env[name] = ""
env.update({
    "DATABASE_URL": f"sqlite:///{db_path.as_posix()}",
    "STORAGE_DIR": str(storage),
    "OWNER_ID": "local-owner",
    "AI_PROVIDER": "dify",
    # Vite 开发代理默认指向 8000；E2E 显式指向自己的临时 API，避免误打真实开发库。
    "VITE_API_TARGET": API,
})

os.environ.update({key: env[key] for key in ("DATABASE_URL", "STORAGE_DIR", "OWNER_ID", "AI_PROVIDER")})

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402

config = Config(str(BACKEND / "alembic.ini"))
config.set_main_option("script_location", str(BACKEND / "alembic"))
config.set_main_option("prepend_sys_path", str(BACKEND))
config.set_main_option("sqlalchemy.url", env["DATABASE_URL"])
command.upgrade(config, "head")

processes: list[subprocess.Popen] = []


def start(args, cwd):
    log = open(temp_root / f"proc-{len(processes)}.log", "wb")
    process = subprocess.Popen(args, cwd=str(cwd), env=env, stdout=log, stderr=subprocess.STDOUT)
    processes.append(process)
    return process


def wait(url: str, timeout: float = 60.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if response.status < 500:
                    return
        except Exception:
            pass
        time.sleep(0.4)
    raise RuntimeError(f"服务未就绪: {url}")


def call(method: str, path: str, payload=None):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(API + path, data=data, method=method, headers={"content-type": "application/json"})
    try:
        with opener.open(request) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        # 失败时把后端错误体带上，避免只看到“HTTP 400”无法定位注册/seed 哪一步。
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{method} {path} -> {exc.code}: {body}") from None


# V1.1 起业务 API 都要会话；E2E 在临时库注册一次性 admin 并登录，cookie 由 opener 保存。
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
E2E_USER = "e2e-admin"
E2E_PASSWORD = "e2e-password"
# seed 造的简历/版本 id：v2 起文档导出并入 /resumes，浏览器要直接打开这份简历才能导出 PDF。
SEED_IDS: dict[str, str] = {}


def login_for_e2e() -> None:
    """临时库首个注册账号自动 admin；seed 与浏览器共用同一权限模型。"""
    call("POST", "/api/auth/register", {"username": E2E_USER, "password": E2E_PASSWORD})
    call("POST", "/api/auth/login", {"username": E2E_USER, "password": E2E_PASSWORD})


def seed() -> None:
    resume = call("POST", "/api/resumes", {"title": "E2E 简历"})
    version = resume["versions"][0]
    SEED_IDS["resume_id"] = resume["id"]
    SEED_IDS["version_id"] = version["id"]
    call("PUT", f"/api/resume-versions/{version['id']}/items", {
        "revision": version["revision"],
        "items": [
            {"item_type": "basics", "data": {"name": "张明", "title": "后端工程师", "city": "上海"}, "position": 0},
            {"item_type": "summary", "data": {"text": "五年的后端开发经验。"}, "position": 1},
            {"item_type": "skills", "data": {"skills": ["Python", "FastAPI"]}, "position": 2},
        ],
    })
    call("POST", f"/api/resume-versions/{version['id']}/confirm")
    job = call("POST", "/api/jobs", {"title": "E2E 岗位", "jd_text": "Python 后端"})
    job_version = job["versions"][0]
    call("PUT", f"/api/job-versions/{job_version['id']}/requirements", {
        "requirements": [{"category": "skill", "text": "Python", "weight": 3, "required": True, "position": 0}],
    })
    call("POST", f"/api/job-versions/{job_version['id']}/confirm")
    call("POST", "/api/applications", {
        "job_version_id": job_version["id"],
        "resume_version_id": version["id"],
        "channel": "E2E",
    })


def browser_channel(playwright):
    for channel in ("chrome", "msedge"):
        try:
            return playwright.chromium.launch(headless=True, channel=channel), channel
        except Exception:
            continue
    # Linux CI 没有系统 Chrome/Edge，但可预装 Playwright Chromium。
    return playwright.chromium.launch(headless=True), "bundled-chromium"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    start([sys.executable, "-m", "uvicorn", "app.main:app", "--port", "8010", "--host", "127.0.0.1"], BACKEND)
    start([sys.executable, "-m", "app.tasks.worker"], BACKEND)
    node = shutil.which("node") or "node"
    start([node, "node_modules/vite/bin/vite.js", "--port", "5180", "--strictPort", "--host", "127.0.0.1"], FRONTEND)
    wait(API + "/health")
    wait(WEB + "/")
    login_for_e2e()
    seed()

    from playwright.sync_api import sync_playwright

    results: list[tuple[str, str]] = []
    shot = temp_root / "failure.png"

    with sync_playwright() as playwright:
        browser, channel = browser_channel(playwright)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        # V1.1 认证：先登录，再跑原来的五条业务流；cookie 由浏览器上下文保存。
        page.goto(WEB + "/login", wait_until="networkidle")
        page.fill('input[autocomplete="username"]', E2E_USER)
        page.fill('input[type="password"]', E2E_PASSWORD)
        page.click('button[type="submit"]')
        page.wait_for_url(WEB + "/", timeout=10000)

        def check(name: str, fn) -> None:
            try:
                fn()
                results.append((name, "PASS"))
                print(f"PASS  {name}")
            except Exception as error:  # noqa: BLE001
                page.screenshot(path=str(shot), full_page=True)
                results.append((name, f"FAIL: {error}"))
                print(f"FAIL  {name}: {error}")

        def workspace() -> None:
            page.goto(WEB + "/", wait_until="networkidle")
            page.wait_for_timeout(800)
            # 2026-11-04 岗位与匹配功能下线：工作台不再有目标岗位/匹配卡片，
            # 保留标题、当天待办与投递面板作为冒烟锚点。
            assert "把下一步" in page.locator(".page-head h1").inner_text()
            assert page.locator(".todos").count() == 1
            assert "正在推进的投递" in page.content()

        def library() -> None:
            sample = temp_root / "e2e-notes.md"
            sample.write_text("# E2E Facts\n- FastAPI\n", encoding="utf-8")
            page.goto(WEB + "/library", wait_until="networkidle")
            page.locator("input[type=file]").set_input_files(str(sample))
            page.wait_for_function("() => [...document.querySelectorAll('.file-row')].some(row => row.innerText.includes('e2e-notes.md'))", timeout=15000)
            row = page.locator(".file-row").filter(has_text="e2e-notes.md").first
            assert "已提取" in row.inner_text()
            row.get_by_role("button", name="查看文本").click()
            page.wait_for_function("() => document.querySelector('.text-body')?.innerText.includes('FastAPI')", timeout=10000)

        def documents() -> None:
            # 列表与编辑已拆成两个路由：先打开编辑页，再在「导出与模板」弹窗里生成 PDF。
            page.goto(WEB + f"/resumes/{SEED_IDS['resume_id']}", wait_until="networkidle")
            page.get_by_role("button", name="导出与模板").click()
            page.wait_for_selector(".el-dialog", timeout=10000)
            page.get_by_role("button", name="生成 PDF").click()
            page.wait_for_function("() => [...document.querySelectorAll('.doc-row')].some(row => row.innerText.includes('已生成'))", timeout=90000)
            response = page.request.get(API + "/api/documents")
            documents_list = response.json()
            ready = next(item for item in documents_list if item["status"] == "ready")
            pdf = page.request.get(API + f"/api/documents/{ready['id']}/pdf")
            assert pdf.status == 200 and pdf.body()[:4] == b"%PDF"
            assert ready["page_count"] >= 1

        def applications() -> None:
            page.goto(WEB + "/applications", wait_until="networkidle")
            page.wait_for_timeout(1000)
            card = page.locator(".app-card").filter(has_text="E2E 岗位").first
            assert card.count() == 1
            # 2026-11-02 视觉改造：状态更新改为「先选下一状态，再点更新状态」。
            card.locator(".status-edit .el-select").click()
            page.locator(".el-select-dropdown__item").filter(has_text="已投递").first.click()
            card.get_by_role("button", name="更新状态").click()
            page.wait_for_function("() => document.querySelector('.notice')?.innerText.includes('已更新为')", timeout=15000)
            card.get_by_role("button", name=re.compile("^历史")).click()
            page.wait_for_timeout(500)
            assert page.locator(".timeline li").count() >= 2
            # FUT-11 浏览器冒烟：打开求职信，空态时生成；AI 关闭走模板，开启走真实 Dify。
            card.get_by_role("button", name="求职信").click()
            page.wait_for_timeout(600)
            cover_generate = page.get_by_role("button", name="生成求职信")
            if cover_generate.count():
                cover_generate.click()
            page.wait_for_selector(".cover-body", timeout=30000)
            assert page.locator(".cover-body").input_value().strip()
            page.get_by_role("button", name="关闭").click()
            # FUT-12 浏览器冒烟：生成/打开面试准备，四个用户标注可点，保存后仍在。
            card.get_by_role("button", name="面试准备").click()
            page.wait_for_timeout(600)
            generate = page.get_by_role("button", name="生成面试准备")
            if generate.count():
                generate.click()
            page.wait_for_selector(".prep-question", timeout=15000)
            assert page.locator(".prep-question .el-radio-button").count() >= 4
            page.locator(".prep-question").first.get_by_text("不会", exact=True).click()
            page.get_by_role("button", name="保存").click()
            page.wait_for_function("() => [...document.querySelectorAll('.notice')].some((el) => el.innerText.includes('已保存'))", timeout=15000)
            page.get_by_role("button", name="关闭").click()

        def settings() -> None:
            page.goto(WEB + "/settings", wait_until="networkidle")
            page.wait_for_timeout(600)
            assert "设置" in page.locator(".page-head h1").inner_text()
            assert "数据边界" in page.content()
            assert page.locator(".channels li").count() == 7

        for name, fn in (("工作台", workspace), ("资料库上传与提取", library), ("简历导出 PDF 与下载", documents), ("投递状态与历史", applications), ("设置/关于", settings)):
            check(name, fn)
        browser.close()

    failed = [item for item in results if not item[1].startswith("PASS")]
    print("-" * 60)
    print(f"channel={channel} failures={len(failed)}")
    if failed:
        print(f"screenshot={shot}")
        print(f"logs={temp_root}")
        return 1
    print("ALL PASS: 5/5")
    return 0


try:
    exit_code = 1
    exit_code = main()
finally:
    for process in processes:
        try:
            process.kill()
        except Exception:
            pass
    try:
        from app.db.session import engine  # noqa: F401
        engine.dispose()
    except Exception:
        pass
    if exit_code == 0:
        shutil.rmtree(temp_root, ignore_errors=True)
    else:
        # CI 销毁运行环境后无法读取临时目录，保留各子进程的最后 50 行。
        for log_path in sorted(temp_root.glob("proc-*.log")):
            lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
            print(f"--- {log_path.name} ---")
            print("\n".join(lines[-50:]))
        print(f"保留失败现场: {temp_root}")

sys.exit(exit_code)
