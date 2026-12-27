import csv, re, sys, time
from pathlib import Path
from datetime import datetime
from contextlib import ExitStack
BASE = Path(__file__).resolve().parent
sys.path.insert(0,str(BASE/'vendor'))
import serial
from serial.tools import list_ports

PAT = re.compile(
    r'mono_ms=(\d+) \| CMD=(ON|OFF) FB=([A-Z]+) \| AMB raw=(\S+) value=(\S+) ([A-Z]+) '
    r'\| LAMP raw=(\S+) ([A-Z]+) \| SOIL raw=(\S+) ([A-Z]+) '
    r'\| TEMP=(\S+) ([A-Z]+) HUM=(\S+) ([A-Z]+) \| OLED=([01])')
HEADER = 'time_local,port,segment,mono_ms,command,feedback,ambient_adc,ambient_value,ambient_health,lamp_adc,lamp_health,soil_adc,soil_health,temp_c,temp_health,humidity_pct,humidity_health,oled,flags'.split(',')
def stamp():
    return datetime.now().astimezone().isoformat(timespec='milliseconds')

def parse(line):
    m = PAT.fullmatch(line.strip())
    if not m: return
    fields=list(m.groups())
    for i in (3,4,6,8,10,12):
        if not re.fullmatch(r'-?(?:\d+(?:\.\d+)?|nan|inf)',fields[i],re.I): return
    return fields

def connect(port):
    s=serial.Serial(port=None,baudrate=115200,timeout=0.25)
    s.dtr=s.rts=False
    s.port=port
    s.open()
    return s

def record(port,seconds,root,opener=connect,stop=lambda:False):
    folder=root/(datetime.now().strftime('%Y%m%d_%H%M%S_%f')+('_test' if seconds else '_field'))
    folder.mkdir(parents=True)
    print('儲存位置',folder,flush=True)
    n=seg=good=0
    s=prev=None
    buf=b''
    with ExitStack() as stack:
        def output(name):
            return stack.enter_context((folder/name).open('x',encoding='utf-8-sig',newline='',buffering=1))
        raw=output('raw.txt')
        events=output('events.txt')
        out=csv.writer(output('light.csv'))
        out.writerow(HEADER)
        def event(msg):
            line=stamp()+' '+msg
            print(line,flush=True)
            events.write(line+'\n')
        event('START '+port+' 115200')
        start=last=time.monotonic()
        retry=start
        warned=wrong=False
        try:
            while not stop():
                now=time.monotonic()
                if seconds and now-start>=seconds: break
                if now-last>=5 and not warned:
                    event('GAP 超過 5 秒沒有收到符合格式的資料，請檢查連線及板子。')
                    warned=True
                if s is None and now<retry:
                    time.sleep(.15)
                    continue
                try:
                    if s is None:
                        s=opener(port)
                        seg+=1
                        prev=None
                        wrong=False
                        event('OPEN 第 %d 段，等待第一塊板的 AMB raw 資料'%seg)
                    chunk=s.read(2048)
                except (OSError,serial.SerialException) as exc:
                    event('SERIAL_ERROR '+str(exc)+'，3 秒後重試原通訊埠')
                    if buf: raw.write(stamp()+' | PARTIAL '+buf.decode('ascii','replace')+'\n')
                    buf=b''
                    if s:
                        try: s.close()
                        except OSError: pass
                    s=None
                    retry=time.monotonic()+3
                    continue
                buf+=chunk
                while b'\n' in buf:
                    part,buf=buf.split(b'\n',1)
                    line=part.rstrip(b'\r').decode('ascii','replace')
                    ts=stamp()
                    raw.write(ts+' | '+line+'\n')
                    if 'rst:0x' in line: event('BOOT '+line)
                    f=parse(line)
                    if not f:
                        if not wrong and ('Soil Raw:' in line or 'mono_ms=' in line):
                            event('FORMAT 輸出不符，請確認使用第一塊板的 Hardware Bench 程式。')
                            wrong=True
                        continue
                    if warned: event('RESUME 恢復收到資料')
                    warned=False
                    last=time.monotonic()
                    ms=int(f[0])
                    flags=[]
                    if prev is not None:
                        if ms<prev:
                            seg+=1
                            event('CLOCK_BACK 板端時間倒退，已另起一段')
                            flags.append('CLOCK_BACK')
                        elif ms==prev: flags.append('DUPLICATE')
                        elif ms-prev>1500:
                            event('INTERVAL 板端相隔 %d ms'%(ms-prev))
                            flags.append('GAP')
                    prev=ms
                    if f[1]!='OFF': flags.append('CMD_ON')
                    if f[2]=='ON': flags.append('FB_ON')
                    if f[5]!='VALID' or not f[3].isdigit() or not 0<int(f[3])<4095:
                        flags.append('CHECK_AMB')
                    if not flags: good+=1
                    n+=1
                    out.writerow([ts,port,seg]+f+['+'.join(flags) or 'OK'])
                    print(ts[11:19], '#%d AMB=%s %s LAMP=%s CMD=%s FB=%s'%(n,f[3],f[5],f[6],f[1],f[2]),*flags,flush=True)
                if len(buf)>8192:
                    raw.write(stamp()+' | PARTIAL '+buf.decode('ascii','replace')+'\n')
                    buf=b''
                    event('PARTIAL 過長或缺少換行')
        except KeyboardInterrupt:
            pass
        finally:
            if s:
                try: s.close()
                except OSError as e: event(str(e))
            if buf: raw.write(stamp()+' | PARTIAL '+buf.decode('ascii','replace')+'\n')
            event('END 共 %d 筆，無警示 %d 筆，需檢查 %d 筆'%(n,good,n-good))
            if not n: event('未錄到光照資料，請勿當作有效實測。')
            print(folder)
    return folder

def main():
    import msvcrt
    print('芭樂園自然光紀錄｜第一塊 ESP32，先確認燈具實際熄滅、電腦時間正確。')
    for item in list_ports.comports(): print(item.device,item.description)
    port=input('請輸入第一塊板的 COM 編號（例如 COM7） ').strip().upper()
    if port.isdigit(): port='COM'+port
    if not re.fullmatch('COM[0-9]+',port): return print('通訊埠格式錯誤')
    choice=input('1 試錄 60 秒，2 正式持續錄製，其他離開：').strip()
    if choice not in ('1','2'): return
    print('按 Q 停止並存檔。不要關閉視窗或讓電腦睡眠。')
    record(port,60 if choice=='1' else 0,BASE/'logs',stop=lambda:msvcrt.kbhit() and msvcrt.getwch().lower()=='q')
if __name__=='__main__': main()
