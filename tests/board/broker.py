"""WSL 本機獨立 Mosquitto 2.x。僅接受模擬資料，不使用系統 Broker 或帳密。"""
import json
import os
from pathlib import Path
import queue
import socket
import subprocess
import sys
import tempfile
import threading
import time

if not __debug__:
    raise RuntimeError("需要啟用斷言")
root=Path(sys.argv[1]).resolve()
root.relative_to(Path(".venv").resolve())
sys.path.insert(0,str(root/"py"))
import paho.mqtt.client as mqtt

prefix="guava/sim/esp01/"
clients=[]
def client(name,filters,will=None):
    c=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,client_id=name,protocol=mqtt.MQTTv311,
                  clean_session=True,reconnect_on_failure=False)
    clients.append(c)
    ready=threading.Event()
    c.inbox=queue.Queue()
    if will:
        c.will_set(prefix+"status",will,qos=1,retain=True)
    def on_connect(client,userdata,flags,reason,props):
        if not reason.is_failure:
            client.subscribe([(prefix+k,1) for k in filters])
    def on_subscribe(client,userdata,mid,reasons,props):
        if len(reasons)==len(filters) and all(r.value==1 for r in reasons):
            ready.set()
    c.on_connect=on_connect
    c.on_subscribe=on_subscribe
    c.on_message=lambda client,user,msg: client.inbox.put(msg)
    c.connect("127.0.0.1",port)
    c.loop_start()
    assert ready.wait(4)
    return c

def receive(c,kind,retained=False):
    m=c.inbox.get(timeout=4)
    assert m.topic==prefix+kind and m.qos==int(kind!="telemetry") and m.retain==retained
    return m.payload

def send(c,payload):
    obj=json.loads(payload)
    k=obj["kind"]
    assert obj["data_source"]=="simulation" and k in ("schedule","command","ack","telemetry","event","status")
    result=c.publish(prefix+k,payload,qos=int(k!="telemetry"),retain=k in ("schedule","status"))
    result.wait_for_publish(4)
    assert result.is_published()
    return k

def run():
    # Mosquitto 2.x 無設定檔只監聽回環，核對實際監聽位址後才送資料。
    for _ in range(100):
        assert broker.poll() is None
        bound=set()
        for name in ["tcp","tcp6"]:
            for line in Path("/proc/net",name).read_text().splitlines()[1:]:
                fields=line.split()
                ip,p=fields[1].split(":")
                if int(p,16)==port and fields[3]=="0A":
                    bound.add(ip)
        if "0100007F" in bound:
            break
        time.sleep(.03)
    assert "0100007F" in bound and bound<={"0100007F","00000000000000000000000001000000"}
    host=client("host",["event","ack","status","telemetry"])
    schedule=Path(sys.argv[2]).read_bytes()
    send(host,schedule)
    runner=[".venv/board-session",sys.argv[2],"stream"]
    will=subprocess.check_output(runner,input=b"",timeout=5).splitlines()[0]
    dev=client("device",["command","schedule"],will)
    received=receive(dev,"schedule",True)
    assert received==schedule
    commands=[line[1:].strip() for line in sys.stdin.buffer if line.startswith(b"c")]
    assert len(commands)==3
    expired=dict(json.loads(commands[0]),expires_at="2026-12-22T17:30:01+08:00",command_id="late")
    expired["command_seq"]=json.loads(commands[-1])["command_seq"]+1
    sequence=[commands[0],*commands,json.dumps(expired,separators=(",",":")).encode()]
    orders=[]
    for item in sequence:
        send(host,item)
        orders.append(receive(dev,"command"))
    assert orders==sequence
    with tempfile.NamedTemporaryFile() as f:
        f.write(received)
        f.flush()
        result=subprocess.run([runner[0],f.name,"stream"],capture_output=True,check=True,timeout=5,
                              input=b"".join(b"c"+v+b"\n" for v in orders))
    trace=[int(r.split()[1]) for r in result.stderr.splitlines()]
    packets=result.stdout.splitlines()[1:]
    event=next(p for p in packets if json.loads(p)["kind"]=="event")
    answers=[]
    for p in packets+[event]:
        k=send(dev,p)
        body=receive(host,k)
        assert body==p
        answers.append(json.loads(body))
    assert {a["kind"] for a in answers}=={"ack","telemetry","event","status"}
    acks=[a for a in answers if a["kind"]=="ack"]
    assert trace==[2,2,3,3,3],(trace,[a["reason"] for a in acks])
    assert [a["command_id"] for a in acks]==[json.loads(c)["command_id"] for c in orders]
    assert acks[-1]["reason"]=="TIME" and all(a["result"]=="APPLIED" for a in acks[:-1])
    dev.socket().shutdown(socket.SHUT_RDWR)
    assert receive(host,"status")==will
    dev.loop_stop()
    reconnected=client("device",["#"],will)
    retained=[reconnected.inbox.get(timeout=4) for _ in range(2)]
    assert all(m.retain and m.qos==1 for m in retained)
    assert {m.topic:m.payload for m in retained}=={prefix+"status":will,prefix+"schedule":schedule}
    online=next(p for p in packets if json.loads(p)["kind"]=="status")
    send(reconnected,online)
    assert receive(host,"status")==online and receive(reconnected,"status")==online
    print("Mosquitto loopback 6 routes QoS SUBACK retain LWT reconnect duplicate expiry ACK event OK",file=sys.stderr)
    print(json.dumps(answers))

with socket.socket() as s:
    s.bind(("127.0.0.1",0))
    port=s.getsockname()[1]
env=dict(os.environ,LD_LIBRARY_PATH=str(root/"local/usr/lib/x86_64-linux-gnu"))
broker=subprocess.Popen([root/"local/usr/sbin/mosquitto","-p",str(port)],env=env,stderr=subprocess.DEVNULL)
try:
    run()
finally:
    for c in clients:
        c.disconnect()
        c.loop_stop()
    broker.terminate()
    broker.wait(timeout=5)
