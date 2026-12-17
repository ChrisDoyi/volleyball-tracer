import os
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import ZipFile

import pytest


@pytest.mark.skipif(sys.platform != "win32", reason="Windows launcher")
def test_update(tmp_path):
    src = Path(__file__).resolve().parents[1]
    dest = tmp_path / "companion"
    (dest / "tools").mkdir(parents=True)
    batch = dest / "start_helper_windows.bat"
    shutil.copy(src / batch.name, batch)
    script = Path("tools/start_windows.ps1")
    shutil.copy(src / script, dest / script)
    downloads = tmp_path / "Downloads"
    downloads.mkdir()

    def check():
        return subprocess.check_output([str(batch), "--dry-run"], text=True,
                                       env=dict(os.environ, USERPROFILE=str(tmp_path)), timeout=15)

    assert "No matching" in check()
    old = downloads / "volleyball-tracer-prototype.zip"
    old.touch()
    os.utime(old, (1e9, 1e9))
    new = downloads / "volleyball-tracer-prototype (2).zip"
    marker = tmp_path / ".updated"
    with ZipFile(new, "w") as archive:
        archive.writestr("volleyball-tracer/companion/tools/start_windows.ps1", "Write-Host 'stub'")
        for name in [".venv", "models"]:
            (dest / name).mkdir()
            (dest / name / "keep").write_text("local")
            archive.writestr(f"volleyball-tracer/companion/{name}/keep", "replacement")
    assert "Would install " + new.name in check()
    assert not marker.exists()
    marker.touch()
    os.utime(marker, ns=(new.stat().st_mtime_ns,)*2)
    assert "not newer" in check()
    os.utime(marker, (1e9, 1e9))
    assert "Would install" in check()
    # Exercise the real copy in isolation. The zip replaces startup with a stub.
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(dest / script)],
                   env=dict(os.environ, USERPROFILE=str(tmp_path)), check=True, timeout=20)
    assert marker.stat().st_mtime >= new.stat().st_mtime
    for name in [".venv", "models"]:
        assert (dest / name / "keep").read_text() == "local"
