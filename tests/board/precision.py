"""獨立固定答案，核對 Python、板端 JSON、正常與 S1 路徑。"""
from datetime import timedelta
import subprocess
import sys
import json
from pathlib import Path
from contracts.v1.validate import BASE, SIM, Receiver, encode, load, time
from firmware.guava_controller.src.mqtt.snapshot import fields

def vector(label, seconds, expected, wrong=0, cutoff=False, late=False):
    m=load(BASE/"examples/valid/schedule.json")
    d=m["days"][1]
    sunset=time(d["cwa_sunset"])
    if late:
        sunset=sunset.replace(hour=23,minute=59,second=59)
    d.update(calc_sunset=sunset.isoformat(),cwa_sunset=sunset.isoformat(),set_diff_min=0)
    dark=sunset+timedelta(seconds=expected+wrong)
    ready=max(sunset,dark+timedelta(seconds=120))
    offset=seconds/60
    m["calibration"].update(valid=True,n=3,offset_min=offset,
        training_dates=[(sunset-timedelta(days=i)).date().isoformat() for i in (3,2,1)],
        predicted_dark=dark.isoformat(),predicted_ready=ready.isoformat(),s1_ready=ready.isoformat())
    rx=Receiver()
    rx.accept(encode(m),rx.topic("schedule"),time(SIM["now"]))
    ts=lambda x:int(x.timestamp())
    stop=ready if cutoff else sunset+timedelta(hours=6)
    args=(ts(sunset),repr(offset),ts(dark),ts(ready),ts(stop),ts(time(SIM["now"])))
    return label,m,' '.join(map(str,args))+' '+encode(m).decode(),not wrong,not (wrong or cutoff),ts(ready)

tests=[vector("zero",0,0),vector("whole",63,63),vector("negative",-63,-63),
       vector("third",1/3,1),vector("two-thirds",2/3,1),vector("minus-third",-1/3,0),
       vector("minus-two-thirds",-2/3,0),vector("near+",1.000001,2),vector("near-",-.999999,0),
       vector("binary",31.000000000000004,31),vector("carry",1/3,1,late=True),
       vector("cutoff",1/3,1,cutoff=True),vector("early",1/3,1,-1),
       vector("late",-1/3,0,1),vector("wrong-second",1,1,1)]
proc=subprocess.run(["wsl.exe","-d","Ubuntu","--",".venv/board-precision"],
    input=('\n'.join(x[2] for x in tests)+'\n').encode(),capture_output=True,check=True)
fail=[]
for (label,m,_,valid,usable,ready),line in zip(tests,proc.stdout.splitlines(),strict=True):
    normal,shadow,wire=map(int,line.split())
    try:
        result=fields(m)
        assert result[-2]==m["calibration"]["offset_min"]
        accepted=True
    except ValueError:
        accepted=False
    for layer,actual,expected in [('planner',normal,ready if usable else 0),('S1',shadow,usable),
                                  ('board',wire,valid),('python',accepted,valid)]:
        if actual!=expected:
            fail.append((label,layer,actual,expected))
print("R5 vectors",len(tests),"disagreements",len(fail))
for f in fail: print(*f)
if fail: sys.exit(1)
if len(sys.argv)>1:
    m=json.loads(Path(sys.argv[1]).read_bytes())
    assert fields(m)[-2]==m["calibration"]["offset_min"]
    print("B JSON offset preserved")
