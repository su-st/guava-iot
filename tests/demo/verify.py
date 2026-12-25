"""以共同契約逐包驗證情境輸出，再把事件交給實測通知政策。不連網路、不讀憑證。"""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import subprocess
import sys

from contracts.v1.validate import SIM, Receiver

if not __debug__:
    raise RuntimeError("需要 assert")
TPE = timezone(timedelta(hours=8))
receivers, events = {}, {}
kinds = set()
for line in Path(sys.argv[1]).read_text("utf8").splitlines():
    _, name, now, topic, raw = line.split(" ", 4)
    rx = receivers.setdefault(name, Receiver(dict(SIM, data_source="measured", device_boot="dev-"+name, host_boot="demo-host")))
    m = rx.accept(raw.encode(), topic, datetime.fromtimestamp(int(now), TPE), topic.endswith("status"))
    kinds.add(m["kind"])
    if m["kind"] == "event":
        events.setdefault(name, []).append(m)
assert kinds == {"telemetry", "event", "status", "ack"}
result = json.loads(subprocess.check_output(["node", "tests/demo/policy.cjs"], input=json.dumps(events).encode(), timeout=30))
short = {k: [x["text"] for x in v] for k, v in result.items()}
result = {k: [x["detail"] for x in v] for k, v in result.items()}
# LINE 只放短句，完整內容仍在 detail。
for t in sum(short.values(), []):
    assert t.startswith("測試中\n") and len(t.split("\n")) <= 5 and not re.search("[A-Za-z]", t), t
for word in ("因為：天黑了", "因為：變亮了", "因為：光線感應器沒反應，改看氣象署時間，現在已經日落", "光線感應器沒有反應", "光線感應器好了"):
    assert any(word in t for t in short["video"]), word
texts = result["video"]
for word in ("觸發 日落", "觸發 光照", "觸發 備援", "環境光照感測異常", "採用氣象署 S0 時間備援"):
    assert any(word in t for t in texts), word
assert all(t.startswith("【實測展示・") for v in result.values() for t in v)
assert sum("環境光照感測異常\n" in t for t in texts) == 1 and sum("環境光照感測異常已解除" in t for t in texts) == 1
assert any("開燈已由光學回饋確認" in t and "觸發 手動" in t for t in result["manual"])
assert any("觸發 手動（返回自動）" in t for t in result["manual"])
# 手動開燈未亮與燈具鎖定同輪發生，依既有規則只推一則。
assert sum("燈具回饋異常" in t for t in result["manuallock"]) == 1
assert any("觸發 手動" in t for t in result["manualoff"])
assert any("觸發 日落（夜間時段結束）" in t for t in result["cutoff"])
# 鎖定後的失敗事件曾因 lamp_command 仍為 ON 被契約拒收。
failed = [m for v in events.values() for m in v if m["event_type"] == "LAMP_ON" and m["phase"] == "FAILED"]
assert {m["decision_reason"] for m in failed} >= {"FEEDBACK_MISMATCH", "DRIVER_REJECTED"}
assert all(m["lamp_command"] == "OFF" for m in failed)
print("contract packets", sum(len(v) for v in events.values()), "events; notices", sum(map(len, result.values())), "OK")
