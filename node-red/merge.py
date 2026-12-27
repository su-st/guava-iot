"""C 匯出最終 flows.json：D 的通知子流程在前、C 的平台流程在後，保留雙方節點 ID。

用法（專案根目錄）：
  .venv\\Scripts\\python.exe node-red/merge.py
      沿用 node-red/notify/subflow.json（第二階段配對快照）
  .venv\\Scripts\\python.exe node-red/merge.py --d-build <D 的 node-red/notify/build.cjs> --boot <裝置 boot> [--out 路徑]
      以 D 的 build(responses=[], deviceBoot) 產生新版通知子流程（不改 D 的檔案），boot 須與可信 boot 設定一致
"""
import argparse, json, subprocess, sys
from pathlib import Path

HERE = Path(__file__).parent
SUBFLOW, FUNC = "a124000000000003", "a124000000000004"


def load(name):
    return json.loads((HERE / name).read_text(encoding="utf8"))


def d_build(build, boot):
    """呼叫 D 的 build.cjs 匯出子流程；只取回傳 JSON，不寫入 D 的目錄。"""
    js = ("const b=require(process.argv[1]);"
          "process.stdout.write(JSON.stringify(b.build([],process.argv[2])))")
    out = subprocess.run(["node", "-e", js, str(Path(build).resolve()), boot],
                         capture_output=True, text=True, encoding="utf8", check=True)
    nodes = json.loads(out.stdout)
    ids = [n["id"] for n in nodes]
    if ids[:2] != [SUBFLOW, FUNC]:
        raise SystemExit(f"D 子流程 ID 不符：{ids}")
    if f'"{boot}"' not in nodes[1]["func"]:
        raise SystemExit("D 子流程未帶入指定 boot")
    return nodes


def merge(notify=None, out=None):
    notify = notify or load("notify/subflow.json")
    flows = notify + load("platform.json")
    ids = [n["id"] for n in flows]
    dup = {i for i in ids if ids.count(i) > 1}
    if dup:
        raise SystemExit(f"節點 ID 重複：{sorted(dup)}")
    (Path(out) if out else HERE / "flows.json").write_text(
        json.dumps(flows, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    return len(flows)


if __name__ == "__main__":
    sys.stderr.reconfigure(encoding="utf-8")  # cp950 環境下中文錯誤訊息也用 UTF-8
    ap = argparse.ArgumentParser()
    ap.add_argument("--d-build", help="D 的 node-red/notify/build.cjs 路徑")
    ap.add_argument("--boot", help="交給 D build() 的裝置 boot")
    ap.add_argument("--out", help="輸出路徑，預設 node-red/flows.json")
    a = ap.parse_args()
    if bool(a.d_build) != bool(a.boot):
        ap.error("--d-build 與 --boot 需一起提供")
    print("flows.json nodes", merge(d_build(a.d_build, a.boot) if a.d_build else None, a.out))
