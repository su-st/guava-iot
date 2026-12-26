"""A 交接 CSV 離線重播。只傳原始取樣值和開機期毫秒給 A/D 測試程式。"""
import csv
import itertools
import subprocess
import sys
from pathlib import Path
from statistics import mean

def stats(values):
    return f"{min(values)}..{max(values)} avg={mean(values):.2f}"

def replay(root):
    files=sorted(root.rglob("A_T*.csv"))
    if not files:
        raise ValueError("找不到交接 CSV")
    for path in files:
        with path.open(encoding="utf-8-sig",newline="") as stream:
            rows=list(csv.DictReader(stream))
        if path.parent.name!="實測CSV":
            print("排除",path.name,len(rows))
            continue
        print(path.name,len(rows))
        seen=set()
        for boot,segment in itertools.groupby(rows,key=lambda r:r["boot_id"]):
            group=list(segment)
            if not boot or boot in seen:
                raise ValueError("開機期缺漏或不連續")
            seen.add(boot)
            data=[]
            for r in group:
                if r["source"]!="measured" or r["time_local"]:
                    raise ValueError("只讀未校時實測資料")
                t,x,y,v,w=(int(r[k]) for k in ("mono_ms","ambient_ms","lamp_ms","ambient_adc","lamp_adc"))
                if not (0<=x<=t and 0<=y<=t and 0<=v<=4095 and 0<=w<=4095):
                    raise ValueError("採樣範圍錯誤")
                if data and any(a<=b for a,b in zip((t,x,y),data[-1][:3])):
                    raise ValueError("同次開機時間未遞增")
                data.append((t,x,y,v,w))
            payload="".join(" ".join(map(str,row))+"\n" for row in data)
            process=subprocess.run(["wsl.exe","-d","Ubuntu","--",".venv/acquisition"],
                input=payload.encode(),capture_output=True,check=True)
            flags=[tuple(map(int,s.split())) for s in process.stdout.splitlines()]
            # 人工註記只用於輸出分組，不能當診斷依據。
            pairs=zip(group,data,flags,strict=True)
            for label,part in itertools.groupby(pairs,key=lambda p:(p[0]["notes"].split("；")[0],p[0]["command"])):
                segment=list(part)
                print(len(seen),*label,len(segment),end=" ")
                for i in range(2):
                    values=[d[3+i] for _,d,_ in segment]
                    good=[f[i] for _,_,f in segment]
                    longest=max((len(list(g)) for valid,g in itertools.groupby(good) if valid),default=0)
                    print(stats(values),"nonvalid",good.count(0),"maxRun",longest,end=" | ")
                print()
if __name__=="__main__":
    replay(Path(sys.argv[1]))
