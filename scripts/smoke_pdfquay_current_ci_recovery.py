"""Prepare a temporary CI-matched environment and run the browser recovery smoke."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import shlex
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]


def ci_python() -> str:
    if sys.version_info[:2] == (3, 11):
        return sys.executable

    candidates = [shutil.which("python3.11")]
    uv = shutil.which("uv")
    if uv:
        result = subprocess.run(
            [uv, "python", "find", "3.11"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=False,
        )
        if result.returncode == 0:
            candidates.append(result.stdout.strip())

    for candidate in candidates:
        if candidate:
            result = subprocess.run(
                [candidate, "--version"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                check=False,
            )
            if result.returncode == 0 and result.stdout.startswith("Python 3.11."):
                return candidate

    raise SystemExit(
        "此 CI 恢复检查需要 Python 3.11；请安装 Python 3.11，或提供可用的 uv Python 3.11。"
    )


def run_logged(command: list[str], *, cwd: Path, env: dict[str, str], log_path: Path) -> None:
    print(f"$ {shlex.join(command)}", flush=True)
    result = subprocess.run(
        command,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
    )
    log_path.write_text(result.stdout, encoding="utf-8")
    print(result.stdout, end="" if result.stdout.endswith("\n") else "\n", flush=True)
    if result.returncode:
        raise subprocess.CalledProcessError(result.returncode, command)


def main() -> None:
    python_311 = ci_python()

    temporary_root = Path(
        os.environ.get("TMPDIR") or tempfile.gettempdir()
    ).expanduser().resolve()
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="pdfquay-current-ci-recovery-", dir=temporary_root
    ) as temporary_workspace:
        workspace = Path(temporary_workspace)
        temporary_files = workspace / "tmp"
        temporary_files.mkdir()
        evidence = workspace / "evidence"
        evidence.mkdir()

        environment = os.environ.copy()
        environment["TMPDIR"] = str(temporary_files)
        environment["PDFQUAY_SMOKE_EVIDENCE_DIR"] = str(evidence)
        environment["PYTHONDONTWRITEBYTECODE"] = "1"

        venv_path = workspace / "venv"
        python = venv_path / "bin" / "python"
        run_logged(
            [python_311, "-m", "venv", str(venv_path)],
            cwd=ROOT,
            env=environment,
            log_path=evidence / "venv.log",
        )
        run_logged(
            [str(python), "-m", "pip", "install", "--no-cache-dir", "."],
            cwd=ROOT,
            env=environment,
            log_path=evidence / "install-project.log",
        )
        run_logged(
            [str(python), "-m", "pip", "install", "--no-cache-dir", "playwright"],
            cwd=ROOT,
            env=environment,
            log_path=evidence / "install-playwright.log",
        )
        run_logged(
            [str(python), str(ROOT / "scripts" / "smoke_a4_print_copy.py")],
            cwd=ROOT,
            env=environment,
            log_path=evidence / "browser-smoke.log",
        )
        verification_path = evidence / "verification.txt"
        if verification_path.is_file():
            print(verification_path.read_text(encoding="utf-8"), end="", flush=True)
        print("Temporary recovery evidence cleaned.", flush=True)


if __name__ == "__main__":
    main()
