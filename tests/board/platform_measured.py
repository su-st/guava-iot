"""在臨時副本驗證已審查 C 平台，測試不使用 Broker、LINE 或正式資料庫。"""
from contracts.v1.validate import BASE, SIM, Receiver, load, encode, time
import subprocess,sys,json,importlib.util,shutil,base64,tempfile,inspect
from pathlib import Path
if not __debug__: raise RuntimeError("需要 assert")
with tempfile.TemporaryDirectory() as work:
    root=Path(work)
    c=Path(sys.argv[1])
    for src in (c/"node-red",Path("contracts"),Path("config")):
        if src.name=="config":
            (root/"config").mkdir()
            shutil.copy(src/"simulation.json",root/"config")
        else:
            shutil.copytree(src,root/src.name,ignore=shutil.ignore_patterns("node_modules","__pycache__","*.sqlite","*cred*"))
    boot=dict(device_boot="test-device",host_boot="test-host")
    (root/"boot.json").write_text(json.dumps(boot))
    def run(*args):
        return subprocess.run([sys.executable,"-B",*args],cwd=root,input=b"",capture_output=True,timeout=15)
    start=("node-red/storage/ingest.py","--source","measured","--clock","real","--db")
    dbfile="data/measured/isolated.sqlite"
    assert run(*start,dbfile).returncode
    assert run(*start,"data/simulated/o.sqlite","--boot-file","boot.json").returncode
    result=run(*start,dbfile,"--boot-file","boot.json")
    assert result.returncode==0,result.stderr
    assert json.loads(result.stdout.splitlines()[0]).get("control")=="boot",result.stdout
    assert b"boot_file" in run(*start,dbfile,"--boot-file","absent.json").stdout
    spec=importlib.util.spec_from_file_location("ingest",root/"node-red/storage/ingest.py")
    ingest=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ingest)
    rx=Receiver(dict(SIM,**boot,data_source="measured"))
    # 使用 C 原生開庫函式。舊版若僅有單參數，仍應能重現其來源衝突。
    scoped="source" in inspect.signature(ingest.connect).parameters
    db=ingest.connect(root/dbfile,"measured") if scoped else ingest.connect(root/dbfile)
    rejected=[]
    try:
        for p in sorted((BASE/"examples/measured").glob("*.json")):
            m=load(p)
            envelope=json.dumps(dict(topic=rx.topic(p.stem),retained=False,b64=base64.b64encode(encode(m)).decode()))
            def store(): return ingest.handle(db,rx,envelope,time(SIM["now"]))
            result=store()
            if not result.get("stored"):
                rejected.append((p.stem,result.get("reason")))
                continue
            assert store().get("stored") is False
        stored=db.execute("select count(distinct kind) from messages").fetchone()[0]
        assert db.execute("select count(*) from notifications").fetchone()[0]==0
    finally: db.close()
    if scoped:
        try:
            unexpected=ingest.connect(root/dbfile,"simulation")
        except ValueError as err:
            assert str(err)=="db_source"
        else:
            unexpected.close()
            raise AssertionError("不同來源不得重開同一資料庫")
    print("C boot, DB isolation OK",stored,"stored",rejected)
    if "--locked" in sys.argv:
        # station_guard 在空白保護槽、禁止輸出下產出的合成資料。隔離庫不可混入實板資料。
        runner=subprocess.check_output(["wsl.exe","-d","Ubuntu","--",".venv/board-station-guard"])
        db=ingest.connect(root/"data/measured/locked.sqlite","measured")
        receiver=Receiver(dict(SIM,**boot,data_source="measured"))
        packets=[row[7:] for row in runner.splitlines() if row.startswith(b"PACKET ")]
        assert packets
        for raw in packets:
            env=json.dumps(dict(topic=receiver.topic("telemetry"),retained=False,
                                b64=base64.b64encode(raw).decode()))
            outcome=ingest.handle(db,receiver,env,time(SIM["now"]))
            assert outcome.get("stored"),outcome
        db.close()
        with ingest.connect(root/"data/measured/locked.sqlite","measured") as saved:
            rows=saved.execute("SELECT body FROM messages ORDER BY seq").fetchall()
            assert [json.loads(x[0]) for x in rows]==[json.loads(p) for p in packets]
        query_spec=importlib.util.spec_from_file_location("field_query",root/"node-red/storage/query.py")
        query=importlib.util.module_from_spec(query_spec)
        query_spec.loader.exec_module(query)
        path=root/"field.csv"
        assert query.export_csv(saved,query.parse_params({"kind":"telemetry"}),path)==len(rows)
        import csv
        with path.open(encoding="utf8",newline="") as f:
            exported=list(csv.reader(f))[1:]
        assert sorted(row[-1] for row in exported)==sorted(row[0] for row in rows)
        saved.close()
        print("locked telemetry -> C SQLite reopen + CSV OK",len(rows))
    shutil.copy(root/"node-red/flows.json",root/"out.json")
    build=run("node-red/ui/build_ui.py","out.json","--source","measured","--topic-root","guava/esp01/","--boot-file","boot.json")
    assert not build.returncode,build.stderr
    flow=load(root/"out.json")
    assert any(n.get("topic")=="guava/esp01/#" and n["type"]=="mqtt in" for n in flow)
    cmd=next(n["func"] for n in flow if n.get("name")=="建立命令")
    assert "guava/esp01/command" in cmd and "measured" in cmd
    assert any("data/measured/" in str(n) and "--source measured" in str(n) for n in flow)
    # 執行已審查的建立命令函式，僅回傳 JSON 給記憶體接收器。
    js="""
    const vm=require("node:vm"),fs=require("node:fs");
    const src=fs.readFileSync(0,"utf8"), state={}, boot=JSON.parse(process.argv[1]);
    const Clock=class extends Date {static now(){return Number(process.argv[2])}};
    for(const op of ["ON","OFF","AUTO"]) {
      const p=vm.runInNewContext("(function(msg){"+src+"\\n})(msg)",
       {msg:{payload:op},Date:Clock,context:{get:k=>state[k],set:(k,v)=>state[k]=v},global:{get:k=>boot[k]}},
       {timeout:1000})[0];
      console.log(JSON.stringify(p));
    }
    """
    now=time(SIM["now"])
    out=subprocess.check_output(["node","-e",js,json.dumps(boot),str(int(now.timestamp()*1000))],
                                input=cmd.encode(),timeout=10)
    commands=Receiver(rx.cfg)
    for line,op in zip(out.splitlines(),["ON","OFF","AUTO"],strict=True):
        packet=json.loads(line)
        assert packet["qos"]==1 and packet["retain"] is False
        assert commands.accept(packet["payload"].encode(),packet["topic"],now,False)["operation"]==op
    print("C measured Dashboard config OK")
    assert not rejected and stored==6,rejected
