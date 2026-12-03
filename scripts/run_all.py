"""Run the whole study. Every stage resumes from its monthly checkpoints after an interruption or a
memory failure; a failed stage is retried once enough memory is free."""
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from de2030 import runner  # noqa: E402

STAGES = ["inspect_data.py", "calibrate.py", "backtest.py", "scenarios.py", "verify.py"]


def main(stages):
    for stage in stages:
        for attempt in range(1, 21):
            runner.wait_for_memory(1.5)
            started = time.time()
            print(f"== {stage} (attempt {attempt})", flush=True)
            code = subprocess.run([sys.executable, "-u", str(ROOT / "scripts" / stage)], cwd=ROOT).returncode
            print(f"== {stage} exit {code} after {(time.time() - started) / 60:.1f} min", flush=True)
            if code == 0:
                break
            log = (ROOT / "logs" / "run_all.log")
            tail = log.read_text(encoding="utf-8", errors="replace")[-4000:] if log.exists() else ""
            memory = code < 0 or code > 1000 or "MemoryError" in tail or "bad_alloc" in tail or "Unable to allocate" in tail
            if not memory and attempt >= 2:
                sys.exit(f"{stage} failed for a reason other than memory")
            time.sleep(300 if memory else 30)
        else:
            sys.exit(f"{stage} still failing after 20 attempts")


if __name__ == "__main__":
    main(sys.argv[1:] or STAGES)
