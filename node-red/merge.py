"""C 匯出最終 flows.json：D 的通知子流程在前、C 的平台流程在後，保留雙方節點 ID。

用法（專案根目錄）：.venv\\Scripts\\python.exe node-red/merge.py
"""
import json
from pathlib import Path

HERE = Path(__file__).parent


def load(name):
    return json.loads((HERE / name).read_text(encoding="utf8"))


def merge():
    notify, platform = load("notify/subflow.json"), load("platform.json")
    flows = notify + platform
    ids = [n["id"] for n in flows]
    dup = {i for i in ids if ids.count(i) > 1}
    if dup:
        raise SystemExit(f"節點 ID 重複：{sorted(dup)}")
    (HERE / "flows.json").write_text(json.dumps(flows, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    return len(flows)


if __name__ == "__main__":
    print("flows.json nodes", merge())
