"""只驗證設定、編譯及核對離線備份。不存取 COM，不上傳或擦除。"""
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / ".venv/readonly"
CONFIG = PRIVATE / "station.local.json"
TEMPLATE = ROOT / "firmware/board_station/station.example.json"
PART = "148b959cbff1c38aa8e1d5c0ba9d612c54997b945e56a63f41223eef650653a1"


def require(ok, field):
    if not ok:
        raise ValueError(field)


def unique(items):
    result = dict(items)
    require(len(result) == len(items), "duplicate")
    return result


def validate(c, now):
    spec = json.loads(TEMPLATE.read_text("utf8"))
    require(type(c) is dict and c.keys() == spec.keys(), "fields")
    for k in ("board", "mode", "source", "device_id", "gpio"):
        require(c[k] == spec[k], k)
    require(all(type(v) is int for v in c["gpio"].values()), "gpio")
    require(c["isolated"] is True and type(c["oled"]) is bool, "isolation")
    for k in ("ssid","wifi_pass","user","password","ntp","client_id","broker","host_boot","efuse_hex","approved_config"):
        v = c[k]
        require(type(v) is str and v.isprintable() and len(v.encode()) <= 128
                and (k == "approved_config" or v.strip()) and not v.startswith("<"), k)
    require(len(c["ssid"].encode()) <= 32 and 8 <= len(c["wifi_pass"].encode()) <= 63, "wifi")
    require(re.fullmatch(r"[a-zA-Z0-9.-]+", c["ntp"]) and all(
        re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", s)
        for s in c["ntp"].split(".")), "ntp")
    m = re.fullmatch(r"mqtt://([0-9.]+):1884", c["broker"])
    require(m and any(ipaddress.IPv4Address(m[1]) in ipaddress.IPv4Network(net)
                      for net in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")), "broker")
    for k in ("client_id", "host_boot", "approved_config"):
        if k == "approved_config" and not c[k]:
            continue
        require(re.fullmatch(r"[A-Za-z0-9_-]{1,80}", c[k])
                and c[k] not in ("host-1","sim-01","test-host","test-device"), k)
    require(re.fullmatch("[0-9A-Fa-f]{12}", c["efuse_hex"])
            and int(c["efuse_hex"],16) not in (0,2**48-1), "efuse_hex")
    for k in ("feedback_timeout","feedback_age","profile","adc_ms","dht_ms","adc_age","dht_age","gap_s","recovery_samples",
              "earliest","latest","ttl","lease","clock_ttl","max_jump"):
        require(type(c[k]) is int and (0 if k=="max_jump" else 1) <= c[k] <= 2147483647, k)
    require(c["earliest"] <= now < c["latest"] <= 2147454847 and
            c["clock_ttl"] <= c["latest"]-c["earliest"], "clock")
    require(c["ttl"] <= 60 and c["lease"] <= 900, "identity")
    require(c["adc_ms"] < c["adc_age"] <= c["gap_s"]*1000 and
            2500 <= c["dht_ms"] < c["dht_age"] and c["recovery_samples"] >= 2, "timing")


def header(c):
    def q(k):
        return '"' + ''.join("\\%03o" % b for b in c[k].encode()) + '"'
    return f"""#pragma once
#if !defined(GUAVA_MEASURED) || defined(GUAVA_RGB_BENCH)
#error "station_read only"
#endif
inline const Station* localStation() {{
    static Station s{{}};
    s.expectedDevice=0x{c['efuse_hex']}ULL;
    s.profile={c['profile']}ULL;
    s.lab.ssid={q('ssid')}; s.lab.pass={q('wifi_pass')}; s.lab.ntp={q('ntp')};
    s.lab.broker={q('broker')}; s.lab.clientId={q('client_id')};
    s.lab.user={q('user')}; s.lab.password={q('password')};
    s.lab.identity={{"",{q('host_boot')},{c['ttl']},{c['lease']},{q('approved_config')}}};
    s.lab.clock={{{c['earliest']},{c['latest']},{c['clock_ttl']},{c['max_jump']}}};
    s.sensors={{4095,LightDirection::BrighterLower,{c['adc_age']},{c['dht_age']}}};
    s.timing={{{c['adc_ms']},{c['dht_ms']}}};
    s.soil.installed=Probe::ResistiveFork;
    s.feedback={{{c['feedback_timeout']},{c['feedback_age']}}};
    s.policy.gap={c['gap_s']}; s.policy.recovery_samples={c['recovery_samples']};
    s.policy.max_lease={c['lease']};
    s.inputsVerified=true; s.oledVerified={str(c['oled']).lower()};
    return &s;
}}
"""


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def git(*args):
    return subprocess.check_output(["git",*args], cwd=ROOT, text=True).strip()


def inventory():
    output = PRIVATE / "build/station_read"
    images = {0x1000: output/"bootloader.bin", 0x8000: output/"partitions.bin",
              0xe000: ROOT/".venv/board-pio/packages/framework-arduinoespressif32/tools/partitions/boot_app0.bin",
              0x10000: output/"firmware.bin"}
    require(digest(images[0x8000]) == PART, "partition")
    for (address,path), end in zip(images.items(), (0x8000,0x9000,0x10000,0x150000)):
        require(0 < path.stat().st_size <= end-address, "image")
    return dict(commit=git("rev-parse","HEAD"), config=digest(CONFIG), target="station_read",
                images={hex(a):[p.relative_to(ROOT).as_posix(),digest(p)] for a,p in images.items()})


def backup(a,b):
    require(not a.samefile(b) and a.stat().st_size==b.stat().st_size==4194304, "backup size")
    require(digest(a)==digest(b), "backup mismatch")
    data=a.read_bytes()
    if data==b"\xff"*4194304:
        return digest(a)
    require(hashlib.sha256(data[0x8000:0x8c00]).hexdigest()==PART, "board partition")
    require(data[0x9000:0xe000] == b"\xff"*0x5000, "NVS not erased: stop")
    return digest(a)


def main(args):
    require(args in (["check"],["build"]) or (len(args)==3 and args[0]=="compare"), "command")
    require(PRIVATE.resolve()==PRIVATE and CONFIG.resolve()==CONFIG, "path")
    require(not git("ls-files","--",".venv","**/private_station.hpp","**/station.local.json"), "tracked")
    git("check-ignore",".venv/readonly/station.local.json")
    c=json.loads(CONFIG.read_text("utf-8-sig"),object_pairs_hook=unique)
    validate(c,int(time.time()))
    print("station_read 設定格式通過，未確認實板或授權")
    if args==["check"]:
        return
    require(not git("status","--porcelain") and (ROOT/"firmware/guava_controller/src/drivers/hardware_adapter.hpp").is_file(), "clean clone")
    manifest=PRIVATE/"inventory.json"
    if args==["build"]:
        require(not manifest.exists() and not (PRIVATE/"build").exists(), "fresh directory")
        with (PRIVATE/"private_station.hpp").open("x",encoding="ascii") as f:
            f.write(header(c))
        env={k:v for k,v in os.environ.items() if not k.startswith("PLATFORMIO_")}
        env.update(PLATFORMIO_CORE_DIR=str(ROOT/".venv/board-pio"),
                   PLATFORMIO_BUILD_DIR=str(PRIVATE/"build"),
                   PLATFORMIO_SETTING_ENABLE_TELEMETRY="false",
                   PLATFORMIO_BUILD_FLAGS="-DGUAVA_LOCAL_STATION=1 -I.venv/readonly")
        subprocess.run([ROOT/".venv/board-tools/Scripts/pio.exe","run","-c","firmware/station.ini",
                        "-e","station_read","-j","3"],env=env,cwd=ROOT,check=True)
        with manifest.open("x", encoding="utf8") as f:
            json.dump(inventory(),f,indent=2)
        print("僅產生私人映像與 inventory.json，未授權寫入")
    else:
        require(inventory()==json.loads(manifest.read_text("utf8")), "inventory")
        fingerprint=backup(*map(Path,args[1:]))
        print("備份 SHA256",fingerprint)
        print("清單 SHA256",digest(manifest))
        print("離線檔案比對一致，仍須人工核對板號、備份來源與授權")


if __name__=="__main__":
    try:
        main(sys.argv[1:])
    except ValueError as e:
        # 僅回報固定欄位名，不輸出原始設定或例外內容。
        field=str(e)
        if field in (*json.loads(TEMPLATE.read_text("utf8")), "isolation","fields","clock",
                     "timing","identity","duplicate","wifi","command","path","tracked",
                     "clean clone","fresh directory","backup size","backup mismatch",
                     "board partition","NVS not erased: stop","inventory","partition","image"):
            print("檢查項目",field)
        sys.exit("驗證失敗，停止。")
    except (OSError,TypeError,subprocess.SubprocessError):
        sys.exit("停止。請在本機核對設定、分割表、備份與建置條件，不要公開私人內容。")
