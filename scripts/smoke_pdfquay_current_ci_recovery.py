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
    evidence_setting = os.environ.get("PDFQUAY_SMOKE_EVIDENCE_DIR")
    if evidence_setting:
        evidence = Path(evidence_setting).expanduser().resolve()
        evidence.mkdir(parents=True, exist_ok=True)
    else:
        evidence_root = temporary_root / "pdfquay-current-ci-recovery-evidence"
        evidence_root.mkdir(parents=True, exist_ok=True)
        evidence = Path(tempfile.mkdtemp(prefix="recovery-", dir=evidence_root))

    environment = os.environ.copy()
    environment["TMPDIR"] = str(temporary_root)
    environment["PDFQUAY_SMOKE_EVIDENCE_DIR"] = str(evidence)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"

    with tempfile.TemporaryDirectory(
        prefix="pdfquay-current-ci-venv-", dir=temporary_root
    ) as temporary_venv:
        venv_path = Path(temporary_venv)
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
            [str(python), str(ROOT / "scripts" / "smoke_pdf_add_page_numbers.py")],
            cwd=ROOT,
            env=environment,
            log_path=evidence / "browser-smoke.log",
        )


if __name__ == "__main__":
    main()
