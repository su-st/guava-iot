"""建立 .venv/tree 副本，需要時套用 A 的修改檔，並放入合成的私人標頭供編譯。"""
from pathlib import Path
import shutil
import subprocess
from datetime import datetime

from tests.demo import fixture
from tools import demo_station as t

tree = t.ROOT / ".venv/tree"
if tree.exists():
    shutil.rmtree(tree, onexc=lambda f, p, e: (Path(p).chmod(0o600), f(p)))
names = subprocess.check_output(["git", "ls-files", "-co", "--exclude-standard", "-z", "firmware", "contracts", "tests"],
                                cwd=t.ROOT).decode().split("\0")
for n in filter(None, names):
    (tree / n).parent.mkdir(parents=True, exist_ok=True)
    data = (t.ROOT / n).read_bytes()
    # 統一換行，避免 autocrlf 影響修改檔與 WSL 腳本。
    (tree / n).write_bytes(data.replace(b"\r\n", b"\n"))
if not (tree / t.RELAY.relative_to(t.ROOT)).exists():
    subprocess.run(["git", "init", "-q", "."], cwd=tree, check=True)
    subprocess.run(["git", "apply", str(t.ROOT / "docs/team/demo/A_relay_feedback.patch")], cwd=tree, check=True)
    print("A 修改檔僅套用於暫存副本")
now = int(datetime.fromisoformat(fixture.NOW).timestamp())
cfg = fixture.config(now)
t.validate(cfg, now)
(tree / "private-fixture").mkdir()
(tree / "private-fixture/private_demo.hpp").write_text(t.header(cfg), "ascii")
