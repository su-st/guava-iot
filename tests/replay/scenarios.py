"""以合成序列驅動與韌體共用的 step。每列均檢查預期命令及策略。"""
from datetime import date, datetime, timedelta
import subprocess, sys
from contracts.v1.validate import SIM, BASE, load, time

schedule = load(BASE/"examples/valid/schedule.json")
r = schedule["threshold"]
lines = [[r["on_below"],r["off_above"],SIM["dark_s"],SIM["bright_s"],SIM["max_gap_s"],SIM["max_lease_s"],SIM["recovery_samples"]]]
expected = []

def case(label, samples, day="2026-12-22", start="17:30", field=True, official=True,
         online=True, clock=True, expired=False, setting="17:21"):
    base = time(day+"T"+start+":00+08:00")
    def window(sunset, sunrise, valid):
        s = time(base.date().isoformat()+"T"+sunset+":00+08:00")
        e = time(base.date().isoformat()+"T"+sunrise+":00+08:00")+timedelta(days=1)
        ttl = base if expired else e+timedelta(hours=1)
        return [int(s.timestamp()),int(e.timestamp()),int(ttl.timestamp()),int(valid)]
    initial=base
    for n, (seconds, value, result, strategy, *extra) in enumerate(samples):
        opts = extra[0] if extra else {}
        base = initial + timedelta(days=opts.get("day",0))
        now = int(initial.timestamp())+seconds+opts.get("clock_offset",0)
        unavailable = opts.get("no_schedule",False)
        lines.append([2 if opts.get("restart") else int(n==0),now,opts.get("mono",seconds),int(opts.get("clock",clock)),int(online),
                      *window(setting,opts.get("field_end","06:32"),field and not unavailable),*window("17:22","06:31",official and not unavailable),
                      value or 0,opts.get("health",1 if value is not None else 3),opts.get("sample",opts.get("mono",seconds)*1000),opts.get("feedback",0),
                      int("feedback" in opts),opts.get("cmd",0),now+30,now+opts.get("lease",60)])
        expected.append((label,result,strategy,"NONE" if unavailable else "FIELD" if field and not expired else
                         "CWA" if official and not expired else "NONE",opts))
dark = [(0,1000,0,"NORMAL"),(60,1000,0,"NORMAL"),(120,1000,1,"NORMAL")]
case("01 daylight",[(0,3000,0,"NORMAL")],start="12:00")
case("02 dark day",dark[:2]+[(120,1000,0,"NORMAL")],start="12:00")
case("03 persistent",dark)
case("04 headlights",dark+[(130,3000,1,"NORMAL"),(150,1000,1,"NORMAL")])
case("05 bright",dark+[(140,3000,1,"NORMAL"),(200,3000,0,"NORMAL")])
case("06 failed",[(0,None,0,"BLOCKED",{"opened":1})],official=False)
case("07 S0",[(0,None,1,"S0")])
case("08 mismatch",dark+[(130,1000,0,"BLOCKED",{"feedback":3,"opened":2})])
case("09 offline",dark,online=False)
case("10 restart",[(0,1000,0,"BLOCKED",{"opened":4})],clock=False,online=False)
case("11 recovered",[(0,None,1,"S0"),(4,1000,1,"S0",{"stable":True}),(7,1000,1,"S0",{"stable":True}),(10,1000,1,"NORMAL",{"cleared":1})])
case("12 repeated",[(0,None,1,"S0"),(10,None,1,"S0",{"none":True})])
case("13 lease",[(0,2000,1,"MANUAL",{"cmd":2}),(60,2000,0,"NORMAL")])
case("14 midnight",dark,start="23:59")
for day,setting in [("2026-03-20","18:10"),("2026-06-21","18:50"),("2026-09-23","17:55"),
                    ("2026-12-22","17:21"),("2028-02-29","18:00"),("2026-12-31","17:25")]:
    case("15 "+day,dark,start="23:59",day=day,setting=setting)
case("16 expired",[(0,1000,0,"BLOCKED")],expired=True)
case("17 combined",[(0,None,0,"BLOCKED",{"opened":1|8|16})],official=False,online=False)
case("official normal",dark,field=False)
case("field only",dark,official=False)
case("manual day",[(0,1000,0,"NORMAL",{"cmd":2})],start="12:00")
case("manual auto",[(0,2000,1,"MANUAL",{"cmd":2}),(10,2000,0,"NORMAL",{"cmd":1})])
case("S0 before sunset",[(0,None,0,"S0")],start="17:21")
case("field before official",dark,start="17:19")
case("manual over limit",[(0,2000,0,"NORMAL",{"cmd":2,"lease":SIM["max_lease_s"]+1})])
case("invalid clock manual",[(0,2000,0,"BLOCKED",{"cmd":2})],clock=False)
case("cutoff",[(0,None,1,"S0"),(23520,None,0,"S0")],start="23:59")
case("dawn source switch",[(0,None,1,"S0"),(23520,None,0,"S0"),
     (23521,1000,0,"S0"),(23522,1000,0,"S0"),(23523,1000,0,"NORMAL"),
     (23524,1000,0,"NORMAL",{"cmd":2})],start="23:59")
off_loss=[(0,None,0,"MANUAL",{"cmd":3,"lease":300}),
          (1,None,0,"BLOCKED",{"clock":False})]
case("OFF survives clock loss",off_loss+[(2,None,0,"MANUAL"),(300,None,1,"S0")])
case("OFF released by AUTO",off_loss+[(2,None,0,"MANUAL"),(3,None,1,"S0",{"cmd":1})])
case("recovery interrupted",[(0,None,1,"S0",{"opened":1}),
    (1,1000,1,"S0",{"health":2,"stable":True}),
    (2,1000,1,"S0",{"health":5,"stable":True}),
    (3,1000,1,"S0",{"stable":True}),(4,None,1,"S0",{"stable":True}),
    (5,1000,1,"S0",{"stable":True}),(6,1000,1,"S0",{"stable":True}),
    (7,1000,1,"NORMAL",{"cleared":1}),(8,1000,1,"NORMAL",{"stable":True})])
case("initial suspect",[(0,1000,0,"HOLD",{"health":2,"stable":True})])
case("field cutoff persists",[(23399,1000,1,"MANUAL",{"cmd":2,"field_end":"06:29","lease":120}),
    (23400,1000,0,"NORMAL",{"field_end":"06:29"}),(23401,None,0,"S0"),
    (86400,None,1,"S0",{"day":1})],start="23:59")
case("OFF blocks ON",[(0,None,0,"MANUAL",{"cmd":3}),(1,None,0,"MANUAL",{"cmd":2})])
case("unique recovery samples",[(0,None,1,"S0"),(1,1000,1,"S0"),(2,1000,1,"S0",{"sample":1000}),
    (3,1000,1,"S0"),(65,1000,1,"S0"),(66,1000,1,"S0"),(67,1000,1,"NORMAL",{"cleared":1})])
case("reboot closed night",[(23400,1000,0,"NORMAL",{"field_end":"06:29"}),
     (23401,None,0,"BLOCKED",{"restart":True,"mono":0,"clock":False}),
     (23402,None,0,"S0",{"mono":1})],start="23:59")
case("reboot OFF",[(0,None,0,"MANUAL",{"cmd":3,"lease":300}),
     (10,None,0,"BLOCKED",{"restart":True,"mono":0,"clock":False}),
     (20,None,0,"MANUAL",{"mono":10}),(300,None,1,"S0",{"mono":290})])
case("reboot ON cancelled",[(0,2000,1,"MANUAL",{"cmd":2}),
     (1,2000,0,"NORMAL",{"restart":True,"mono":0})])
case("suspect then valid",[(0,1000,0,"HOLD",{"health":2,"stable":True}),
     (2,1000,0,"NORMAL",{"stable":True})])
if "--edges" in sys.argv:
    # 獨立執行合併審查發現的邊界，基準 43 組不變。
    del lines[1:]
    expected.clear()
    case("old sample",[(5,1000,0,"NORMAL"),(6,None,1,"S0",{"sample":0}),
         (7,1000,1,"S0",{"sample":5000}),(8,1000,1,"S0"),(9,1000,1,"S0",{"stable":True}),
         (10,1000,1,"NORMAL",{"cleared":1})])
    case("untrusted clock",[(0,None,1,"S0"),(1,1000,0,"BLOCKED",{"clock":False}),
         (2,1000,0,"BLOCKED",{"clock":False}),(3,1000,0,"BLOCKED",{"clock":False,"stable":True}),
         (4,1000,1,"S0"),(5,1000,1,"S0"),(6,1000,1,"NORMAL",{"cleared":1})])
    case("OFF restored before schedule",[(0,None,0,"MANUAL",{"cmd":3,"lease":300}),
         (10,None,0,"BLOCKED",{"restart":True,"mono":0,"no_schedule":True}),
         (20,None,0,"MANUAL",{"mono":10,"clock_offset":-5}),
         (300,None,1,"S0",{"mono":290,"clock_offset":-5})])
raw="".join(" ".join(map(str,row))+"\n" for row in lines)
runner = ["wsl.exe","-d","Ubuntu","--","./.venv/runner-linux"] if "--wsl" in sys.argv else [".venv/runner.exe"]
out=subprocess.run(runner,input=raw,text=True,capture_output=True,check=True)
errors=[]
for (label,on,strategy,source,opt),line in zip(expected,out.stdout.splitlines(),strict=True):
    actual,path,src,opened,cleared,fb=line.split()
    if (int(actual),path,src)!=(on,strategy,source) or (opt.get("stable") and (int(opened) or int(cleared))):
        errors.append((label,line,on,strategy))
        continue
    assert int(fb)==opt.get("feedback",0)
    for name,val in [("opened",opened),("cleared",cleared)]:
        if int(val)&opt.get(name,0)!=opt.get(name,0): errors.append((label,line,name))
    if "none" in opt: assert not int(opened)
assert not errors,errors
print(len(set(x[0] for x in expected)), "cases",len(expected),"steps")
