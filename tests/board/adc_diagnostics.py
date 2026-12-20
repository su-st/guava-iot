"""A 實測探索摘要。只用原始 ADC、單調時鐘與已知命令，情境只供事後分組。"""
from pathlib import Path
import csv,sys,itertools,statistics

def features(rows):
    t=[r[0] for r in rows]
    if not t or any(b<=a for a,b in zip(t,t[1:])):
        raise ValueError("同次開機時間須遞增")
    a,b=([r[i] for r in rows] for i in (1,2))
    def summary(v):
        return (min(v),max(v),round(statistics.pstdev(v),1),
                round(statistics.mean(abs(y-x) for x,y in zip(v,v[1:])),1) if len(v)>1 else None)
    return len(t),t[-1]-t[0],summary(a),summary(b),round(statistics.mean(x-y for x,y in zip(a,b)),1)

for path in sorted(Path(sys.argv[1]).rglob("A_T*.csv")):
    if path.parent.name!="實測CSV": continue
    with path.open(encoding="utf-8-sig",newline="") as stream:
        for boot,group in itertools.groupby(csv.DictReader(stream),key=lambda x:x["boot_id"]):
            data=list(group)
            if not boot or any(r["source"]!="measured" or r["time_local"] for r in data):
                raise ValueError("非預期資料來源")
            raw=[tuple(int(r[k]) for k in ("mono_ms","ambient_adc","lamp_adc")) for r in data]
            features(raw)
            # 人工註記只選定事後報告區間，不是演算法或偵測器輸入。
            for key,part in itertools.groupby(range(len(data)),key=lambda i:(data[i]["notes"].split("；")[0],data[i]["command"])):
                print(path.name[:4],*key,*features([raw[i] for i in part]))
