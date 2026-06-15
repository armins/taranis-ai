#!/usr/bin/env python3

from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path


def load_env_file(path: Path) -> dict[str, str]:
    env: dict[str, str] = {}
    if not path.exists():
        return env

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        key, _, value = line.partition("=")
        env[key.strip()] = value.strip()
    return env


def rewrite_vm_sqlite_uri(uri: str, repo_root: Path) -> str:
    vm_prefix = "sqlite:////workdir/"
    if not uri.startswith(vm_prefix):
        return uri

    vm_repo_root = Path("/workdir")
    if repo_root == vm_repo_root:
        return uri

    relative_path = uri.removeprefix(vm_prefix)
    return f"sqlite:////{repo_root / relative_path}"


def wait_for_redis(port: str, timeout: int) -> None:
    deadline = time.monotonic() + timeout
    last_error: str | None = None

    while time.monotonic() < deadline:
        result = subprocess.run(
            ["redis-cli", "-p", port, "PING"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            check=False,
        )
        output = (result.stdout or "").strip()
        if result.returncode == 0 and output == "PONG":
            print(f"[ready] redis is available on port {port}", flush=True)
            return
        last_error = output or f"exit code {result.returncode}"
        time.sleep(1)

    raise RuntimeError(f"Timed out waiting for redis on port {port}: {last_error or 'unknown error'}")


def wait_for_command(cmd: list[str], cwd: Path, env: dict[str, str], timeout: int, label: str) -> None:
    deadline = time.monotonic() + timeout
    last_error: str | None = None

    while time.monotonic() < deadline:
        result = subprocess.run(
            cmd,
            cwd=cwd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            check=False,
        )
        output = (result.stdout or "").strip()
        if result.returncode == 0:
            print(f"[ready] {label} passed healthcheck", flush=True)
            return
        last_error = output or f"exit code {result.returncode}"
        time.sleep(1)

    raise RuntimeError(f"Timed out waiting for {label} healthcheck: {last_error or 'unknown error'}")


def stream_output(name: str, pipe) -> None:
    try:
        for line in iter(pipe.readline, ""):
            print(f"[{name}] {line.rstrip()}", flush=True)
    finally:
        pipe.close()


@dataclass
class ManagedProcess:
    name: str
    popen: subprocess.Popen[str]
    thread: threading.Thread


class Supervisor:
    def __init__(self, repo_root: Path):
        self.repo_root = repo_root
        self.state_dir = repo_root / "browservm" / "state"
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.processes: list[ManagedProcess] = []
        self.stopping = False

        env_dir = self.repo_root / "browservm" / "env"
        common_env = load_env_file(env_dir / "common.env")
        self.common_env = {**os.environ, **common_env}
        self.core_env = {**self.common_env, **load_env_file(env_dir / "core.env")}
        self.frontend_env = {**self.common_env, **load_env_file(env_dir / "frontend.env")}
        self.worker_env = {**self.common_env, **load_env_file(env_dir / "worker.env")}

        workdir = str(self.repo_root)
        self.core_env["SQLALCHEMY_DATABASE_URI"] = rewrite_vm_sqlite_uri(
            self.core_env.get("SQLALCHEMY_DATABASE_URI", f"sqlite:////{workdir}/browservm/state/taranis-browservm.db"),
            self.repo_root,
        )
        self.frontend_env.setdefault("TARANIS_CORE_URL", f"http://127.0.0.1:{self.common_env['BROWSERVM_CORE_PORT']}/api")
        self.frontend_env.setdefault("TARANIS_CORE_HOST", f"http://127.0.0.1:{self.common_env['BROWSERVM_CORE_PORT']}")
        self.worker_env.setdefault("TARANIS_CORE_URL", f"http://127.0.0.1:{self.common_env['BROWSERVM_CORE_PORT']}/api")
        self.worker_env.setdefault("TARANIS_CORE_HOST", f"127.0.0.1:{self.common_env['BROWSERVM_CORE_PORT']}")

    def start_process(self, name: str, cmd: list[str], cwd: Path, env: dict[str, str]) -> None:
        print(f"[start] {name}: {' '.join(cmd)}", flush=True)
        popen = subprocess.Popen(
            cmd,
            cwd=cwd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        assert popen.stdout is not None
        thread = threading.Thread(target=stream_output, args=(name, popen.stdout), daemon=True)
        thread.start()
        self.processes.append(ManagedProcess(name=name, popen=popen, thread=thread))

    def stop(self, signum: int | None = None, _frame=None) -> None:
        if self.stopping:
            return
        self.stopping = True
        if signum is not None:
            print(f"[stop] received signal {signum}, shutting down", flush=True)
        else:
            print("[stop] shutting down", flush=True)

        for proc in reversed(self.processes):
            if proc.popen.poll() is None:
                proc.popen.terminate()

        deadline = time.monotonic() + 10
        for proc in reversed(self.processes):
            if proc.popen.poll() is not None:
                continue
            remaining = max(0.0, deadline - time.monotonic())
            try:
                proc.popen.wait(timeout=remaining)
            except subprocess.TimeoutExpired:
                proc.popen.kill()

    def check_processes(self) -> None:
        for proc in self.processes:
            rc = proc.popen.poll()
            if rc is not None:
                raise RuntimeError(f"{proc.name} exited unexpectedly with code {rc}")

    def run(self) -> int:
        signal.signal(signal.SIGINT, self.stop)
        signal.signal(signal.SIGTERM, self.stop)

        redis_port = self.common_env["BROWSERVM_REDIS_PORT"]
        frontend_port = self.common_env["BROWSERVM_FRONTEND_PORT"]

        redis_dir = self.state_dir / "redis"
        redis_dir.mkdir(parents=True, exist_ok=True)

        self.start_process(
            "redis",
            [
                "redis-server",
                "--bind",
                "127.0.0.1",
                "--port",
                redis_port,
                "--dir",
                str(redis_dir),
                "--dbfilename",
                "browservm.rdb",
                "--save",
                "",
                "--appendonly",
                "no",
            ],
            cwd=self.repo_root,
            env=self.common_env,
        )
        wait_for_redis(redis_port, timeout=30)

        self.start_process(
            "core",
            ["uv", "run", "--no-sync", "--frozen", "taranis-ai"],
            cwd=self.repo_root / "src" / "core",
            env=self.core_env,
        )
        wait_for_command(
            ["uv", "run", "--no-sync", "--frozen", "taranis-core-healthcheck"],
            cwd=self.repo_root / "src" / "core",
            env=self.core_env,
            timeout=60,
            label="core",
        )

        self.start_process(
            "frontend",
            ["uv", "run", "--no-sync", "--frozen", "python", "-m", "flask", "run"],
            cwd=self.repo_root / "src" / "frontend",
            env=self.frontend_env,
        )
        wait_for_command(
            ["uv", "run", "--no-sync", "--frozen", "taranis-frontend-healthcheck"],
            cwd=self.repo_root / "src" / "frontend",
            env=self.frontend_env,
            timeout=60,
            label="frontend",
        )

        if self.common_env.get("BROWSERVM_ENABLE_MINIMAL_WORKER", "").lower() == "true":
            self.start_process(
                "worker",
                ["uv", "run", "--frozen", "taranis-worker"],
                cwd=self.repo_root / "src" / "worker",
                env=self.worker_env,
            )
            wait_for_command(
                ["uv", "run", "--frozen", "taranis-worker-healthcheck", "--mode", "worker"],
                cwd=self.repo_root / "src" / "worker",
                env=self.worker_env,
                timeout=90,
                label="worker",
            )

        print("[ready] taranis browser demo stack is up", flush=True)
        print(f"[ready] login at http://127.0.0.1:{frontend_port}/login", flush=True)

        try:
            while not self.stopping:
                self.check_processes()
                time.sleep(1)
        except RuntimeError as exc:
            print(f"[error] {exc}", flush=True)
            self.stop()
            return 1
        finally:
            self.stop()
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the Taranis browser-VM demo stack.")
    parser.add_argument("--repo-root", default=str(Path(__file__).resolve().parents[1]))
    args = parser.parse_args()

    supervisor = Supervisor(Path(args.repo_root).resolve())
    return supervisor.run()


if __name__ == "__main__":
    sys.exit(main())
