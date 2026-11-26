"""
Cursor Agent CLI（headless）封装：subprocess 调用 agent，stdout/stderr 写入 logs/。
"""
from __future__ import annotations

import json
import logging
import os
import queue
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import List, Optional, TextIO

logger = logging.getLogger(__name__)

# Connection lost, reconnecting ... (attempt 1)...
# Retry attempt 1...
_RECONNECT_ATTEMPT_RE = re.compile(
    r"(?:Connection lost.*?attempt\s+(\d+)|Retry attempt\s+(\d+))",
    re.IGNORECASE,
)


@dataclass
class CursorAgentRunResult:
    returncode: int
    log_path: Path
    timed_out: bool = False
    aborted_reconnect: bool = False
    idle_timed_out: bool = False


def resolve_agent_bin(agent_bin: str) -> str:
    """解析 agent 可执行路径：绝对路径存在则用之，否则走 PATH。"""
    raw = (agent_bin or "").strip()
    if not raw:
        raise ValueError("未配置 agent_bin")
    p = Path(raw)
    if p.is_file():
        return str(p.resolve())
    found = shutil.which(raw)
    if found:
        return found
    raise ValueError(f"找不到 Cursor Agent 可执行文件: {agent_bin}")


def ensure_output_dirs(output_dir: str | Path) -> tuple[Path, Path]:
    """
    确保 output_dir/logs 存在（仅存 CLI 日志；用例产物在 workspace_dir/iterations）。
    返回 (output_root, logs_dir)。
    """
    root = Path(output_dir)
    if not root.is_absolute():
        root = root.resolve()
    logs_dir = root / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    return root, logs_dir


def build_prompt(
    base_prompt: str,
    *,
    upload_dir: str,
    submitter: str | None = None,
    title: str | None = None,
) -> str:
    """组装推送给 Cursor Agent 的 prompt：读取本地 uploads 需求目录生成用例。"""
    body = (base_prompt or "").strip() or "根据 uploads 目录中的需求文档生成测试用例"
    path = (upload_dir or "").strip()
    if not path:
        raise ValueError("upload_dir 不能为空")
    prompt = f'{body}\n需求目录：{path}'
    t = (title or "").strip()
    if t:
        prompt += f"\n任务标题：{t}"
    name = (submitter or "").strip()
    if name:
        prompt += f"\n提交人：{name}"
    prompt += (
        "\n请使用 Skill requirement-testcase-generation："
        "读取需求目录文件，将用例写入 workspace 的 iterations/{任务标题}/"
        "（含 testcases.json 与 testcases.md）。仅使用本地文件，不要调用外部项目管理系统。"
    )
    return prompt


def write_generation_context(
    workspace_dir: str | Path,
    *,
    submitter: str,
    job_id: int,
    title: str,
    upload_dir: str,
) -> Path:
    """写入当前生成任务上下文，供 Skill 读取提交人/产物目录约定。"""
    ws = Path(workspace_dir)
    if not ws.is_dir():
        raise ValueError(f"workspace_dir 不存在或不是目录: {workspace_dir}")
    ctx_dir = ws / ".cursor"
    ctx_dir.mkdir(parents=True, exist_ok=True)
    path = ctx_dir / "generation-context.json"
    payload = {
        "submitter": (submitter or "").strip(),
        "job_id": int(job_id),
        "title": (title or "").strip(),
        "upload_dir": (upload_dir or "").strip(),
        "requested_at": datetime.now().isoformat(timespec="seconds"),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info(
        "已写入生成上下文: path=%s submitter=%s job_id=%s title=%s",
        path,
        payload["submitter"],
        payload["job_id"],
        payload["title"],
    )
    return path


def _parse_reconnect_attempt(line: str) -> Optional[int]:
    m = _RECONNECT_ATTEMPT_RE.search(line or "")
    if not m:
        return None
    for g in m.groups():
        if g:
            try:
                return int(g)
            except ValueError:
                return None
    return None


def _kill_process_tree(proc: subprocess.Popen) -> None:
    """终止子进程及其子树（Windows 上 agent.cmd 常带孙进程）。"""
    if proc.poll() is not None:
        return
    pid = proc.pid
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
        else:
            proc.kill()
    except Exception:
        logger.exception("终止 Cursor Agent 进程失败: pid=%s", pid)
    try:
        proc.wait(timeout=10)
    except Exception:
        pass


def _build_agent_command(
    bin_path: str,
    workspace_path: Path,
    prompt: str,
    model: Optional[str],
) -> List[str]:
    """生成用例等写工作区任务的 Agent 命令。带 --force，允许改文件。"""
    cmd: List[str] = [
        bin_path,
        "--disable-auto-update",
        "-p",
        "--force",
        "--trust",
        "--workspace",
        str(workspace_path.resolve()),
        "--output-format",
        "text",
    ]
    model_name = (model or "").strip()
    if model_name:
        cmd.extend(["--model", model_name])
    cmd.append(prompt)
    return cmd


def run_agent_cli(
    *,
    agent_bin: str,
    workspace_dir: str | Path,
    prompt: str,
    log_path: Path,
    timeout_seconds: int,
    api_key: Optional[str] = None,
    model: Optional[str] = None,
    max_reconnect_attempts: int = 3,
    idle_timeout_seconds: int = 300,
    env: dict | None = None,
) -> CursorAgentRunResult:
    """
    同步执行 agent -p ...，将合并后的 stdout/stderr 写入 log_path。
    独立读线程避免 readline 阻塞导致硬超时失效；支持空闲超时与重连次数终止。
    env 为 None 时复制当前进程环境；传入 env 时只使用该字典，不再复制 os.environ。
    """
    bin_path = resolve_agent_bin(agent_bin)
    ws = Path(workspace_dir)
    if not ws.is_dir():
        raise ValueError(f"workspace_dir 不存在或不是目录: {workspace_dir}")

    log_path.parent.mkdir(parents=True, exist_ok=True)
    model_name = (model or "").strip()
    # agent.cmd 走 cmd.exe，命令行大约 8191 字符。追问会带上整份报告，超长时改为让 Agent 读文件。
    cli_prompt = prompt
    if len(prompt) > 4500:
        prompt_file = log_path.with_name(log_path.stem + ".prompt.md")
        prompt_file.write_text(prompt, encoding="utf-8")
        cli_prompt = (
            "请先完整阅读下面这个文件，并严格执行其中的全部要求，不要只看文件开头：\n"
            f"{prompt_file.resolve()}"
        )
    cmd = _build_agent_command(bin_path, ws, cli_prompt, model_name)
    run_env = os.environ.copy() if env is None else dict(env)
    key = (api_key or run_env.get("CURSOR_API_KEY") or "").strip()
    if key:
        run_env["CURSOR_API_KEY"] = key
    return _execute_agent_cli(
        bin_path=bin_path,
        cmd=cmd,
        prompt=prompt,
        ws=ws,
        log_path=log_path,
        run_env=run_env,
        model_name=model_name,
        timeout_seconds=timeout_seconds,
        idle_timeout_seconds=idle_timeout_seconds,
        max_reconnect_attempts=max_reconnect_attempts,
    )


def _execute_agent_cli(
    *,
    bin_path: str,
    cmd: list[str],
    prompt: str,
    ws: Path,
    log_path: Path,
    run_env: dict,
    model_name: str,
    timeout_seconds: int,
    idle_timeout_seconds: int,
    max_reconnect_attempts: int,
) -> CursorAgentRunResult:
    hard_timeout = max(60, int(timeout_seconds))
    idle_timeout = max(30, int(idle_timeout_seconds))
    max_reconnect = max(1, int(max_reconnect_attempts))
    logger.info(
        "启动 Cursor Agent CLI: bin=%s workspace=%s model=%s log=%s timeout=%ss idle_timeout=%ss max_reconnect=%s",
        bin_path,
        ws,
        model_name or "(default)",
        log_path,
        hard_timeout,
        idle_timeout,
        max_reconnect,
    )

    timed_out = False
    idle_timed_out = False
    aborted_reconnect = False
    returncode = -1
    highest_attempt = 0
    deadline = time.monotonic() + hard_timeout
    # 首行输出前仅看硬超时；有输出后再启用空闲超时
    last_output_at: Optional[float] = None

    try:
        with open(log_path, "w", encoding="utf-8") as log_f:
            log_f.write(f"# cmd: {' '.join(cmd[:-1])} <prompt>\n")
            log_f.write(f"# started_at: {datetime.now().isoformat(timespec='seconds')}\n")
            log_f.write("# ----- prompt begin -----\n")
            log_f.write(prompt)
            if not prompt.endswith("\n"):
                log_f.write("\n")
            log_f.write("# ----- prompt end -----\n\n")
            log_f.flush()

            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                env=run_env,
                cwd=str(ws.resolve()),
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
            assert proc.stdout is not None
            stdout: TextIO = proc.stdout
            line_q: queue.Queue[Optional[str]] = queue.Queue()

            def _reader() -> None:
                try:
                    while True:
                        line = stdout.readline()
                        if line == "":
                            break
                        line_q.put(line)
                except Exception:
                    logger.exception("Cursor Agent CLI 读线程异常: log=%s", log_path)
                finally:
                    line_q.put(None)

            reader = threading.Thread(
                target=_reader,
                name="cursor_agent_stdout",
                daemon=True,
            )
            reader.start()
            try:
                while True:
                    now = time.monotonic()
                    if now >= deadline:
                        timed_out = True
                        log_f.write(f"\n# timed_out after {hard_timeout}s\n")
                        log_f.flush()
                        logger.error(
                            "Cursor Agent CLI 超时: log=%s timeout=%ss",
                            log_path,
                            hard_timeout,
                        )
                        _kill_process_tree(proc)
                        break

                    if last_output_at is not None and (now - last_output_at) >= idle_timeout:
                        idle_timed_out = True
                        log_f.write(f"\n# idle_timeout after {idle_timeout}s without output\n")
                        log_f.flush()
                        logger.error(
                            "Cursor Agent CLI 空闲超时: log=%s idle_timeout=%ss",
                            log_path,
                            idle_timeout,
                        )
                        _kill_process_tree(proc)
                        break

                    try:
                        line = line_q.get(timeout=0.2)
                    except queue.Empty:
                        if proc.poll() is not None and not reader.is_alive() and line_q.empty():
                            break
                        continue

                    if line is None:
                        # 读线程结束；排空队列中剩余行已由 get 消费，此处为 sentinel
                        while True:
                            try:
                                extra = line_q.get_nowait()
                            except queue.Empty:
                                break
                            if extra is None:
                                continue
                            log_f.write(extra)
                            log_f.flush()
                            last_output_at = time.monotonic()
                            attempt = _parse_reconnect_attempt(extra)
                            if attempt is not None:
                                highest_attempt = max(highest_attempt, attempt)
                        break

                    log_f.write(line)
                    log_f.flush()
                    last_output_at = time.monotonic()
                    attempt = _parse_reconnect_attempt(line)
                    if attempt is not None:
                        highest_attempt = max(highest_attempt, attempt)
                        logger.warning(
                            "Cursor Agent 连接重试: attempt=%s/%s log=%s",
                            highest_attempt,
                            max_reconnect,
                            log_path,
                        )
                        if highest_attempt >= max_reconnect:
                            aborted_reconnect = True
                            log_f.write(
                                f"\n# aborted: reconnect attempt {highest_attempt} "
                                f">= max_reconnect_attempts {max_reconnect}\n"
                            )
                            log_f.flush()
                            logger.error(
                                "Cursor Agent 重连次数过多，主动终止: attempt=%s max=%s log=%s",
                                highest_attempt,
                                max_reconnect,
                                log_path,
                            )
                            _kill_process_tree(proc)
                            break

                if proc.poll() is None:
                    _kill_process_tree(proc)
                returncode = int(proc.returncode) if proc.returncode is not None else -1
                if aborted_reconnect or timed_out or idle_timed_out:
                    returncode = -1
            finally:
                try:
                    stdout.close()
                except Exception:
                    pass
                reader.join(timeout=5)
    except Exception:
        logger.exception("Cursor Agent CLI 执行异常: log=%s", log_path)
        raise

    logger.info(
        "Cursor Agent CLI 结束: returncode=%s timed_out=%s idle_timed_out=%s aborted_reconnect=%s log=%s",
        returncode,
        timed_out,
        idle_timed_out,
        aborted_reconnect,
        log_path,
    )
    return CursorAgentRunResult(
        returncode=returncode,
        log_path=log_path,
        timed_out=timed_out,
        aborted_reconnect=aborted_reconnect,
        idle_timed_out=idle_timed_out,
    )


def has_new_artifacts(root_dir: str | Path, since: datetime) -> bool:
    """
    判断 root_dir 下是否存在 since 之后新增或更新的文件。
    since 建议用任务开始时刻；比较用 mtime（本地文件系统时间）。
    """
    root = Path(root_dir)
    if not root.is_dir():
        return False
    since_ts = since.timestamp()
    try:
        for p in root.rglob("*"):
            if not p.is_file():
                continue
            try:
                if p.stat().st_mtime >= since_ts:
                    return True
            except OSError:
                continue
    except OSError:
        return False
    return False


def find_recent_iteration_dir(workspace_dir: str | Path, since: datetime) -> Optional[Path]:
    """
    在 workspace_dir/iterations 下查找 since 之后有更新的迭代目录。
    优先含 testcases.json / testcases.md 的目录；返回 mtime 最新的一个。
    """
    iterations = Path(workspace_dir) / "iterations"
    if not iterations.is_dir():
        return None
    since_ts = since.timestamp()
    best: Optional[Path] = None
    best_mtime = -1.0
    try:
        for p in iterations.rglob("*"):
            if not p.is_file():
                continue
            try:
                mtime = p.stat().st_mtime
            except OSError:
                continue
            if mtime < since_ts:
                continue
            # 迭代目录：通常为 iterations/{project}/{iteration_name}/
            cand = p.parent
            if p.name in ("testcases.json", "testcases.md"):
                score_mtime = mtime + 1e9  # 优先用例真源所在目录
            else:
                score_mtime = mtime
            if score_mtime > best_mtime:
                best_mtime = score_mtime
                best = cand
    except OSError:
        return None
    return best
