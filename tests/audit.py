"""以暫存 Git 目錄審查工作樹，完全不修改專案 Git 設定。"""
from pathlib import Path
import re, subprocess, tempfile, hashlib

def git(*args):
    return subprocess.check_output(["git", *args],encoding="utf8").splitlines()

with tempfile.TemporaryDirectory() as folder:
    git("init","-q",folder)
    opts = ["--git-dir="+str(Path(folder)/".git"),"--work-tree=."]
    probes = [".venv/a","config/secrets.h","config/platform.env","node-red/flows_cred.json",
              ".env","data/measured/private.csv","data/replay/test.csv","data/simulated/output/a.sqlite",
              "ai-logs/A/private.md","evidence/B/private.png","private.zip","private.key",
              "private/notes.txt","docs/signature.jpg","docs/class.pdf","report.xlsx",
              "config/real.example.json","ai-logs/A/raw/README.md","evidence/B/raw/README.md",
              "data/simulated/actual.csv","raw.csv","node-red/live.env","client.pfx"]
    assert set(git(*opts,"check-ignore",*probes)) == set(probes)
    files = git(*opts,"ls-files","--others","--exclude-standard")
    if Path(".git").exists():
        assert not git("ls-files","-ci","--exclude-standard"), "追蹤檔案符合忽略規則，請逐一檢查"
    for name in ["README.md","AGENTS.md","contracts/v1/messages.schema.json","config/simulation.json",
                 "node-red/flows.json","config/platform.env.example","docs/phase2-report.md"]:
        assert name in files,name
    patterns = [r"-----BEGIN [A-Z ]*PRIVATE KEY-----",r"gh[pousr]_[A-Za-z0-9]{30,}",
                r"(?i)bearer\s+\S{20,}",r"[\w.+-]+@[\w.-]+\.[a-z]{2,}",
                r"(?im)^\s*(?:#define\s+)?(?:\w*PASSWORD|LINE_CHANNEL_ACCESS_TOKEN|LINE_USER_ID|CWA_API_KEY)[ =]+['\"]?[^'\"\s]+"] 
    # 只排除這一行搜尋規則：檔名與整行內容都要完全相同，同檔其他行仍照常檢查
    rule=("tests/platform/test_flows_measured.py",
          '        self.assertIsNone(re.search(r"Bearer'+' [A-Za-z0-9+/=]{20,}", TEXT))')
    for name in files:
        body=Path(name).read_text("utf8")
        body="\n".join("" if (name,line)==rule else line for line in body.split("\n"))
        for pattern in patterns:
            assert not re.search(pattern,body),name
    print("Git audit",len(files),"files",len(probes),"ignore probes")
    plan=Path("docs/test-plan.md").read_text("utf8")
    assert re.findall(r"^\| T(\d\d) \|",plan,re.M)==[f"{n:02}" for n in range(1,29)]
    spec=list(Path().glob("*v2.0.md"))
    if spec:
        assert hashlib.sha256(spec[0].read_bytes()).hexdigest()=="8aa00e754aad204e507d412335bec8aa1d525ab864f53156f84ea1fc0fe0db29"
        print("spec SHA256 OK")
    else:
        print("SKIP local spec")
