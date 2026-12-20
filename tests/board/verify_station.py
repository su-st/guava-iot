"""只讀桌面 runner 的合成封包。不開啟網路。"""
import json,subprocess
from contracts.v1.validate import SIM,Receiver,time
if not __debug__: raise RuntimeError("需要 assert")
cfg=dict(SIM,data_source="measured",device_boot="test-device",host_boot="test-host")
rx=Receiver(cfg)
run=subprocess.run(["wsl.exe","-d","Ubuntu","--",".venv/board-measured"],capture_output=True,timeout=30)
if run.returncode: raise RuntimeError(run.stderr)
messages=[]
for line in run.stdout.splitlines():
    topic,raw=line.split(b" ",1)
    m=rx.accept(raw,topic.decode(),time(SIM["now"]),False)
    messages.append(m)
assert {m["kind"] for m in messages}=={"event","status","telemetry","ack"}
assert all(m.get("lamp_command","OFF")=="OFF" for m in messages)
acks=[m for m in messages if m["kind"]=="ack"]
assert len(acks)==2 and acks[0]["result"]==acks[1]["result"]
js="""
const {register}=require('./node-red/notify/policy.cjs');
const [cfg,m]=JSON.parse(process.argv[1]);
for (const data_source of ['measured','replay']){
 const r=register({},'guava/esp01/event',{...m,data_source},cfg,()=>{throw Error('unexpected')},0,false);
 if (r.reason!=='ISOLATION') throw Error(r.reason);
}
"""
subprocess.run(["node","-e",js,json.dumps([cfg,next(m for m in messages if m["kind"]=="event")])],check=True)
print("station output schema, NVS image lock, duplicate ACK, LINE isolation OK")
