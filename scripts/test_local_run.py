"""用临时模拟服务验证 Windows 启停，不导入业务代码、不访问真实数据库或 Dify。

用法：backend/.venv/Scripts/python.exe scripts/test_local_run.py。
依赖已安装的 Node、Windows PowerShell；测试占用本机 8000/5173 端口。
"""

import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import unittest
import venv


class LocalRunTest(unittest.TestCase):
    """在含空格和中文的目录运行真实脚本，覆盖进程所有权与重复启动。"""

    def test_start_repeat_stop_and_port_conflict(self):
        """启动后服务可访问，重复启动不增进程，停止不误杀占端口的其他服务。"""
        source = Path(__file__).with_name("local-run.ps1")
        self.assertTrue(source.is_file(), "缺少启停脚本")
        with tempfile.TemporaryDirectory(prefix="career 启停 test ") as directory:
            root = Path(directory)
            (root / "scripts").mkdir()
            shutil.copy2(source, root / "scripts/local-run.ps1")
            backend = root / "backend"
            backend.mkdir()
            venv.create(backend / ".venv", with_pip=False)
            (backend / "uvicorn.py").write_text(
                "from http.server import BaseHTTPRequestHandler, HTTPServer\n"
                "class Handler(BaseHTTPRequestHandler):\n"
                " def do_GET(self):\n"
                "  self.send_response(200); self.end_headers(); self.wfile.write(b'{}')\n"
                "HTTPServer(('127.0.0.1', 8000), Handler).serve_forever()\n",
                encoding="utf-8",
            )
            tasks = backend / "app/tasks"
            tasks.mkdir(parents=True)
            (tasks / "worker.py").write_text("import time\ntime.sleep(300)\n")
            vite = root / "frontend/node_modules/vite/bin/vite.js"
            vite.parent.mkdir(parents=True)
            vite.write_text(
                "require('http').createServer((q,s)=>s.end('ok'))"
                ".listen(5173, '127.0.0.1');\n"
            )
            command = [
                "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(root / "scripts/local-run.ps1"),
            ]

            def run(action):
                # 后台进程可能继承管道句柄；使用文件捕获，避免等待后台服务关闭才返回。
                with tempfile.TemporaryFile() as output:
                    result = subprocess.run(
                        command + ["-Action", action, "-NoBrowser"],
                        stdout=output, stderr=subprocess.STDOUT, timeout=60,
                    )
                    output.seek(0)
                    result.stdout, result.stderr = output.read(), b""
                    return result

            state = root / ".local-run/processes.json"
            try:
                first = run("start")
                self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
                original = json.loads(state.read_text(encoding="utf-8-sig"))
                self.assertEqual(len(original), 3)
                repeat = run("start")
                self.assertEqual(repeat.returncode, 0, repeat.stdout + repeat.stderr)
                self.assertEqual(original, json.loads(state.read_text(encoding="utf-8-sig")))
                stopped = run("stop")
                self.assertEqual(stopped.returncode, 0, stopped.stdout + stopped.stderr)
                self.assertFalse(state.exists())
                self.assertEqual(run("stop").returncode, 0)
                with socket.socket() as listener:
                    listener.bind(("127.0.0.1", 8000))
                    listener.listen()
                    conflict = run("start")
                    self.assertNotEqual(conflict.returncode, 0)
                    self.assertFalse(state.exists())
                    self.assertEqual(listener.getsockname()[1], 8000)
                # 伪造过期 PID 记录：即使 PID 恰好属于当前测试，也不能将其终止。
                state.write_text(json.dumps([
                    {"name": "stale", "pid": os.getpid(), "started": "0"}
                ]))
                self.assertEqual(run("stop").returncode, 0)
                self.assertFalse(state.exists())
                (tasks / "worker.py").write_text("raise SystemExit(1)\n")
                # 延后页面就绪，确保失败发生在启动检查阶段，不依赖操作系统调度顺序。
                vite.write_text(
                    "setTimeout(()=>require('http').createServer((q,s)=>s.end('ok'))"
                    ".listen(5173, '127.0.0.1'), 1500);\n"
                )
                failed = run("start")
                self.assertNotEqual(failed.returncode, 0)
                self.assertFalse(state.exists())
                for port in (8000, 5173):
                    with socket.socket() as probe:
                        self.assertNotEqual(probe.connect_ex(("127.0.0.1", port)), 0)
            finally:
                run("stop")


if __name__ == "__main__":
    unittest.main()
