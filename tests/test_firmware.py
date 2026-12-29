"""Compile and run actual firmware with host-only HAL/FSP doubles."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FIRMWARE = ROOT / "firmware/ra8"
DOUBLES = Path(__file__).resolve().parent / "firmware"


@pytest.mark.skipif(shutil.which("gcc") is None, reason="gcc is not installed")
@pytest.mark.parametrize("name,sources", [
    ("uart_queue", ["comm.c", "board_hal_fsp.c"]),
    ("app", ["app.c", "arm.c", "comm.c", "line_follow.c", "motor.c", "obstacle.c", "voice.c"]),
])
def test_firmware_regression(tmp_path, name, sources):
    binary = tmp_path / name
    command = ["gcc", "-std=c11", "-Wall", "-Wextra", "-Werror",
               "-I" + str(DOUBLES), "-I" + str(FIRMWARE / "include"),
               str(DOUBLES / f"test_{name}.c")]
    command += [str(FIRMWARE / "src" / source) for source in sources]
    command += ["-lm", "-o", str(binary)]
    subprocess.run(command, check=True, capture_output=True, text=True, timeout=30)
    result = subprocess.run([str(binary)], check=True, capture_output=True, text=True, timeout=5)
    assert "OK" in result.stdout
