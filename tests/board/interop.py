"""以 D 的模擬 C++ 執行檔驗證 v1.1，選用已核對的 B、C git archive。"""
import argparse
import base64
import copy
import importlib.util
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
from contracts.v1.validate import BASE, Receiver, SIM, encode, load, time

args = argparse.ArgumentParser()
args.add_argument("--solar", type=Path)
args.add_argument("--platform", type=Path)
args.add_argument("--native", action="store_true")
args.add_argument("--broker", type=Path, help="WSL 隔離 Mosquitto 與 Paho 測試目錄")
opt = args.parse_args()
base = BASE / "examples/valid"
now = time(SIM["now"])
schedule = (opt.solar / "sunset/examples/schedule.simulation.json"
            if opt.solar else base / "schedule.json")
schedule = schedule.relative_to(Path.cwd()) if schedule.is_absolute() else schedule
cmd = load(base / "command.json")
if opt.native:
    runner = [".venv/board-session"]
else:
    runner = ["wsl.exe", "-d", "Ubuntu", "--", ".venv/board-session"]


def execute(lines=None):
    run = subprocess.run(runner + [schedule.as_posix()] + ([] if lines is None else ["stream"]),
                         input=("\n".join(lines or []) + "\n").encode(), capture_output=True,
                         timeout=45, check=True)
    messages = [json.loads(row) for row in run.stdout.splitlines()]
    receiver = Receiver()
    for m in messages:
        receiver.accept(encode(m), receiver.topic(m["kind"]), now, False)
    return messages, [list(map(int, row.split())) for row in run.stderr.splitlines()]


def data(kind, msg):
    return kind[0] + encode(msg).decode()


def cases():
    original = load(schedule)
    fresh = dict(original, schedule_version=original["schedule_version"]+1)
    bad = []
    for key, value in [("target_boot_id", "old"), ("boot_id", "old"),
                       ("site_id", "wrong"), ("data_source", "measured"),
                       ("operation", "AUTO"), ("lease_until", None), ("time_valid", 1),
                       ("timestamp", "2026-12-22T17:30:00.1+08:00"), ("command_seq", -1),
                       ("seq", 2**63), ("operation", "on"), ("extra", True)]:
        bad.append(data("command", dict(cmd, **{key: value})))
    bad.extend([data("command", cmd)+"x", data("command", cmd).replace(
        '"operation":', '"operation":"ON","operation":')])
    for key, value in [("date","2026-02-30"), ("calc_source","CWA"),
                       ("cwa_valid",False), ("rise_diff_min",999), ("calc_sunset",None)]:
        edited = copy.deepcopy(fresh)
        edited["days"][1][key] = value
        bad.append(data("schedule", edited))
    for key, value in [("threshold",dict(fresh["threshold"], on_below=99999)),
                       ("days",[{}, {}, {}]), ("config_version","wrong"),
                       ("valid_until",SIM["now"]), ("source","CWA")]:
        bad.append(data("schedule", dict(fresh, **{key:value})))
    messages, trace = execute(bad + [data("schedule", fresh), data("schedule", original)])
    for i, row in enumerate(trace[:-2]):
        assert row == [i+1, 1, original["schedule_version"]], (i,row)
    assert len(trace)==len(bad)+2
    assert trace[-2]==[len(bad),1,fresh["schedule_version"]]
    assert trace[-1]==[len(bad)+1,1,fresh["schedule_version"]]
    assert not any(m["kind"]=="ack" for m in messages)
    print("rejections", len(bad), "and version rollback OK")
    expired = dict(cmd,expires_at="2026-12-22T17:30:01+08:00")
    new = dict(cmd, command_id="new", command_seq=8)
    lines = [expired, new, new, dict(new,operation="ON"), dict(new,command_id="old")]
    replies, trace = execute([data("command", x) for x in lines])
    acks = [m for m in replies if m["kind"]=="ack"]
    assert [m["reason"] for m in acks]==["TIME","TARGET_SET","TARGET_SET","ID_CONFLICT","SEQUENCE"]
    assert all(x[1]==1 for x in trace)
    print("expiry / duplicate / conflict / sequence OK")


def platform():
    path = opt.platform / "node-red"
    # 執行已核對快照中的 C 命令函式，固定模擬時鐘，沒有 Broker。
    js = """
    const vm=require('node:vm'),fs=require('node:fs');
    const flow=JSON.parse(fs.readFileSync(process.argv[1],"utf8"));
    const src=flow.find(n=>n.name==="建立命令").func;
    const state={}, ctx={get:k=>state[k],set:(k,v)=>state[k]=v};
    const clock=class extends Date { static now(){return Number(process.argv[2])} };
    const boot={device_boot:"sim-01",host_boot:"host-1"};
    for (const op of ["ON","OFF","AUTO"]) {
      const p=vm.runInNewContext("(function(msg){"+src+"\\n})(msg)",
        {msg:{payload:op},context:ctx,global:{get:k=>boot[k]},Date:clock},{timeout:1500})[0];
      if(p.qos!==1||p.retain!==false||p.topic!=="guava/sim/esp01/command") throw Error("route");
      console.log("c"+p.payload);
    }
    """
    lines = subprocess.check_output(["node","-e",js,str(path/"platform.json"),
                                     str(int(now.timestamp())*1000)],text=True).splitlines()
    assert len(lines)==3
    replies, trace = execute(lines)
    acks = [m for m in replies if m["kind"]=="ack"]
    assert [m["result"] for m in acks]==["APPLIED"]*3, acks
    assert [m["lamp_command"] for m in acks]==["ON","OFF","OFF"]
    assert [m["command_id"] for m in acks]==[json.loads(line[1:])["command_id"] for line in lines]
    assert [x[1] for x in trace]==[2,3,3]
    if opt.broker:
        proc=subprocess.run(["wsl.exe","-d","Ubuntu","--","python3","-B",
            "tests/board/broker.py",opt.broker.as_posix(),schedule.as_posix()],
            input=("\n".join(lines)+"\n").encode(),stdout=subprocess.PIPE,check=True,timeout=60)
        packets=json.loads(proc.stdout)
        assert packets[-1]["kind"]=="event" and packets[-1] in packets[:-1]
        replies=packets[:-1]
    spec=importlib.util.spec_from_file_location("c_receiver",path/"storage/ingest.py")
    ingest=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ingest)
    with tempfile.TemporaryDirectory() as folder:
        db=ingest.connect(Path(folder)/"sim.sqlite")
        rx=Receiver()
        try:
            def store(m):
                envelope=dict(topic=rx.topic(m["kind"]),retained=False,
                              b64=base64.b64encode(encode(m)).decode())
                return ingest.handle(db,rx,json.dumps(envelope),now)
            for m in replies:
                result=store(m)
                assert result.get("stored"), (m["kind"],result.get("reason"))
            event=next(m for m in replies if m["kind"]=="event")
            assert store(packets[-1] if opt.broker else event).get("stored") is False
            print("C ON/OFF/AUTO -> D -> C SQLite",len(replies),"stored, event redelivery OK")
        finally:
            db.close()


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("不得關閉 assert")
    result,_=execute()
    assert {x["kind"] for x in result}=={"ack","event","telemetry","status"}
    print("v1.1 outbound schema and receiver OK")
    cases()
    if opt.platform:
        platform()
