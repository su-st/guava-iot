"""C 平台 Dashboard 2.0 建置腳本：改寫 node-red/platform.json 的 C Dashboard 與模擬裝置節點。
重複執行結果相同。之後執行 node-red/merge.py 重產 flows.json。
七頁：總覽、環境監控、燈具控制、日照排程、歷史紀錄、節能估算（T14）、設備診斷。
- 全站樣式 site:style（色彩變數、淺／深色、側欄、卡片），規範見 DESIGN_SYSTEM.md
- 主題切換鈕 widget:ui，Teleport 到標題列，每頁可用
- 平台狀態函式：遙測、狀態、ACK、事件、排程、拒收、節點狀態，記憶體紀錄 50 筆
- 模擬裝置命令去重（重疊訂閱會讓同一命令到兩次）
- 入庫成功的 event 交 D 通知子流程（沿用 D 子流程 ID），結果進平台狀態與設備診斷
- 歷史頁資料庫查詢：參數白名單 → exec 執行 storage/query.py（唯讀）→ 結果表與 CSV 下載
- D_to_C_1222：retain 旗標全程保留、可信 boot、燈控 ACK／動作／光學分開、通知結果入庫、可停用模擬裝置
- 不動 MQTT 契約
用法：build_ui.py [目標 JSON，預設 node-red/platform.json] [--db 查詢的 SQLite，預設 platform.sqlite]
               [--boot-file 可信 boot 設定] [--no-sim-device]
               [--source simulation|measured] [--topic-root guava/sim/esp01/]
- --source measured：資料庫預設 data/measured/platform.sqlite、強制停用模擬裝置、需 --boot-file；
  命令與訂閱預設 guava/esp01/（2026-12-20 組內決定：模擬 guava/sim/esp01/、重播 guava/replay/esp01/、實測 guava/esp01/）。
"""
import argparse, json, re, sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")  # cp950 環境下中文輸出與錯誤訊息都用 UTF-8
sys.stderr.reconfigure(encoding="utf-8")
_ap = argparse.ArgumentParser()
_ap.add_argument("target", nargs="?", default=str(Path(__file__).resolve().parent.parent / "platform.json"))
_ap.add_argument("--db", help="SQLite 路徑；預設 simulation → data/simulated/output/platform.sqlite，measured → data/measured/platform.sqlite")
_ap.add_argument("--boot-file", help="可信 boot 設定檔（JSON：device_boot、host_boot）；省略時沿用 simulation.json 固定 boot")
_ap.add_argument("--clock", choices=("real", "sim"), default="real",
                 help="入庫判斷時效用的時鐘；sim 用 simulation.json 固定時間，只給測試站重播 B 的固定日期排程")
_ap.add_argument("--no-sim-device", action="store_true", help="停用 C 模擬 ESP32 分頁（與 D runner 聯測時一次只開一個裝置）")
_ap.add_argument("--source", choices=("simulation", "measured"), default="simulation", help="資料來源；模擬與實測分開保存")
_ap.add_argument("--allow-command", action="store_true",
                 help="measured 才需要：允許平台送燈控命令（須組長確認安全初始化與硬體條件，Broker 也要用 make_broker.py --allow-command）")
_ap.add_argument("--manual-on-seconds", type=int,
                 help="手動開燈租期秒數（30～590），照 D 的 manual_max_s 填；measured 加 --allow-command 時必填，模擬預設 300")
_ap.add_argument("--topic-root", help="訂閱與命令的 topic 根；預設 simulation → guava/sim/esp01/，measured → guava/esp01/")
ARGS = _ap.parse_args()
MEASURED = ARGS.source == "measured"
if MEASURED:
    if not ARGS.boot_file:
        _ap.error("--source measured 需要 --boot-file")
    if ARGS.clock != "real":
        _ap.error("--source measured 只能用 --clock real")
    ARGS.no_sim_device = True   # 實測不可混入 C 模擬裝置
CMD_LOCKED = MEASURED and not ARGS.allow_command   # 實測預設不送命令：按鈕停用，命令節點也直接丟棄
if MEASURED and ARGS.allow_command and ARGS.manual_on_seconds is None:
    _ap.error("--source measured 加 --allow-command 時，必須用 --manual-on-seconds 指定 D 的 manual_max_s")
ON_S = 300 if ARGS.manual_on_seconds is None else ARGS.manual_on_seconds
OFF_S = 600                                        # 手動關燈租期
if not 30 <= ON_S <= 590:
    _ap.error("--manual-on-seconds 須在 30～590（D 規定至少比單次亮燈上限 600 秒少 10 秒）")
def dur(sec): return f"{sec // 60} 分鐘" if sec % 60 == 0 else (f"{sec // 60} 分 {sec % 60} 秒" if sec > 60 else f"{sec} 秒")
REASONS = json.loads((Path(__file__).resolve().parent.parent / "reasons.json").read_text(encoding="utf8"))
ROOT = ARGS.topic_root or ("guava/esp01/" if MEASURED else "guava/sim/esp01/")
if not re.fullmatch(r"guava/([a-z0-9]+/)?esp01/", ROOT):
    _ap.error("--topic-root 格式為 guava/esp01/ 或 guava/<英數小寫>/esp01/（結尾要有 /）")
if MEASURED and ROOT.startswith(("guava/sim/", "guava/replay/")):
    _ap.error("measured 不可使用模擬或重播的 topic")
ARGS.db = ARGS.db or ("data/measured/platform.sqlite" if MEASURED else "data/simulated/output/platform.sqlite")
_db = Path(ARGS.db).as_posix().lower()
if ("/simulated/" in "/" + _db) == MEASURED or ("/measured/" in "/" + _db) != MEASURED:
    _ap.error("--db 必須放在對應來源的資料夾：simulation → data/simulated/，measured → data/measured/")
LAB = Path(ARGS.target)
flows = json.loads(LAB.read_text(encoding="utf8"))
def i2(n): return "c2%014d" % n

TAB2, BASE, THEME_NODE, PAGE = i2(0), i2(1), i2(2), i2(3)
STATE_ID, CMD_ID = i2(20), i2(40)
TAB1, SPLIT_ID, WRAP_ID = "c100000000000000", "c100000000000005", "c100000000000003"
# 封裝入庫行：retain 只傳布林，缺省或非布林傳 null（未知），不能把未知當成 false
WRAP = """// 保留原始 bytes 與實收 retain 旗標，交給 ingest.py 用 D 的驗證器檢查；旗標未知時送 null
if (!Buffer.isBuffer(msg.payload)) return null;
msg.payload = JSON.stringify({ topic: msg.topic, b64: msg.payload.toString('base64'),
    retained: typeof msg.retain === 'boolean' ? msg.retain : null });
return msg;"""
# 建立命令：主機 boot 與目標裝置 boot 只用 ingest.py 宣告的可信設定與該開機的新鮮上線狀態
MKCMD = """// 網頁只提出請求：組 v1.1 command，等 ACK 與燈旁回饋，不在此改燈狀態
const op = msg.payload;
if (!['ON', 'OFF', 'AUTO'].includes(op)) return null;
if (__CMD_LOCKED__) return null;   // 實測未授權燈控：不組、不送命令
const boot = global.get('device_boot'), host = global.get('host_boot');
const iso = d => new Date(d + 8 * 3600e3).toISOString().replace(/\\.\\d{3}Z$/, '+08:00');
const ms = Math.floor(Date.now() / 1000) * 1000;   // 命令時間取整秒
const seq = Math.max(ms, (context.get('seq') || 0) + 1);  // 毫秒遞增，重啟後仍大於舊值
context.set('seq', seq);
const id = 'c-' + seq;
if (!boot || !host) return [null, { topic: 'ui/command', payload: { command_id: id, operation: op, stage: 'NO_DEVICE', target_boot: boot || null } }];
const lease = op === 'AUTO' ? null : ms + (op === 'ON' ? __ON_S__ : __OFF_S__) * 1000;   // 開燈與關燈租期不同
const cmd = {
    schema_version: '1.1', device_id: 'esp01', site_id: 'sim-site', data_source: '__SOURCE__',
    boot_id: host, seq: seq, timestamp: iso(ms), time_valid: true, target_boot_id: boot,
    command_id: id, command_seq: seq, operation: op, expires_at: iso(ms + 30000),
    lease_until: lease === null ? null : iso(lease), kind: 'command'
};
return [
    { topic: '__ROOT__command', payload: JSON.stringify(cmd), qos: 1, retain: false },
    { topic: 'ui/command', payload: { command_id: id, operation: op, stage: 'SENT', target_boot: boot, lease_until: lease } }
];"""
MKCMD = MKCMD.replace("__ON_S__", str(ON_S)).replace("__OFF_S__", str(OFF_S)).replace("__SOURCE__", ARGS.source).replace("__ROOT__", ROOT).replace("__CMD_LOCKED__", "true" if CMD_LOCKED else "false")
MQTT_IN, DAEMON = "c100000000000002", "c100000000000004"

# ---------------------------------------------------------------- 全站樣式
STYLE = r"""
:root, html[data-gx="light"] {
 --gx-bg:#F4F5EF; --gx-surface:#FFFFFF; --gx-tile:#F2F3EC; --gx-text:#1E2D27; --gx-text-2:#56635A; --gx-line:#E3E5DC;
 --gx-bar:#FFFFFF; --gx-bar-text:#1E2D27; --gx-nav:#173D32; --gx-nav-text:#D3E2D8; --gx-nav-active:rgba(255,255,255,.13); --gx-nav-accent:#B9D78B;
 --gx-btn:#1F4A3B; --gx-on-btn:#FFFFFF; --gx-shadow:0 6px 22px rgba(24,52,41,.07);
 --gx-ok:#1E6B2A; --gx-ok-bg:#E3F1E4; --gx-pending:#7A5A00; --gx-pending-bg:#FFF2CC; --gx-warn:#9A4A00; --gx-warn-bg:#FDE6CF;
 --gx-error:#A1201A; --gx-error-bg:#FBE0DE; --gx-unknown:#4F5450; --gx-unknown-bg:#E9E9E5; --gx-idle:#3A4236; --gx-idle-bg:#ECEDE6;
 --gx-sim:#6B4E00; --gx-sim-bg:#FFF3CD; color-scheme: light; }
html[data-gx="dark"] {
 --gx-bg:#202124; --gx-surface:#292A2D; --gx-tile:#303134; --gx-text:#E8EAED; --gx-text-2:#9AA0A6; --gx-line:#3C4043;
 --gx-bar:#292A2D; --gx-bar-text:#E8EAED; --gx-nav:#1B1C1E; --gx-nav-text:#BDC1C6; --gx-nav-active:rgba(129,201,149,.14); --gx-nav-accent:#81C995;
 --gx-btn:#81C995; --gx-on-btn:#202124; --gx-shadow:none;
 --gx-ok:#81C995; --gx-ok-bg:rgba(129,201,149,.16); --gx-pending:#FDD663; --gx-pending-bg:rgba(253,214,99,.14);
 --gx-warn:#FCAD70; --gx-warn-bg:rgba(252,173,112,.16); --gx-error:#F28B82; --gx-error-bg:rgba(242,139,130,.16);
 --gx-unknown:#BDC1C6; --gx-unknown-bg:rgba(189,193,198,.12); --gx-idle:#E8EAED; --gx-idle-bg:#3C4043;
 --gx-sim:#FDD663; --gx-sim-bg:rgba(253,214,99,.12); color-scheme: dark; }

html .v-application { background: var(--gx-bg) !important; color: var(--gx-text);
 font-family: "Microsoft JhengHei","Noto Sans TC",system-ui,sans-serif !important; }
html .v-app-bar { background: var(--gx-bar) !important; color: var(--gx-bar-text) !important; border-bottom:1px solid var(--gx-line); box-shadow:none !important; }
html .v-app-bar .v-toolbar-title, html .v-app-bar .v-btn, html .v-app-bar .v-icon { color: var(--gx-bar-text) !important; }
html .v-navigation-drawer { background: var(--gx-nav) !important; color: var(--gx-nav-text) !important; border:0 !important; }
html .v-navigation-drawer .v-list-item { color: var(--gx-nav-text) !important; border-radius:10px; margin:2px 8px; min-height:44px; }
html .v-navigation-drawer .v-list-item--active { background: var(--gx-nav-active) !important; color:#fff !important; box-shadow: inset 3px 0 0 var(--gx-nav-accent); }
html .v-navigation-drawer .v-list-item--active .v-list-item__overlay { opacity:0 !important; }
html[data-gx="dark"] .v-navigation-drawer .v-list-item--active { color: var(--gx-text) !important; }
html .v-card.bg-group-background { background: var(--gx-surface) !important; color: var(--gx-text) !important;
 border:1px solid var(--gx-line) !important; border-radius:14px !important; box-shadow: var(--gx-shadow) !important; }
html .nrdb-ui-group .v-card-item { padding-bottom:4px; }
html .nrdb-ui-group .v-card-title { font-size:16px !important; font-weight:700 !important; color: var(--gx-text) !important; letter-spacing:0; }
html .gx .btns .b.v-btn { background-color: var(--gx-btn) !important; color: var(--gx-on-btn) !important; border-radius:10px; }

.gx { color: var(--gx-text); font-size:14px; line-height:1.5; }
.gx .num { font-variant-numeric: tabular-nums; }
.gx .chip { display:inline-flex; align-items:center; gap:4px; font-size:12px; font-weight:600; padding:2px 8px; border-radius:20px; white-space:nowrap; }
.gx .s-ok { color:var(--gx-ok); background:var(--gx-ok-bg); } .gx .s-pending { color:var(--gx-pending); background:var(--gx-pending-bg); }
.gx .s-warn { color:var(--gx-warn); background:var(--gx-warn-bg); } .gx .s-error { color:var(--gx-error); background:var(--gx-error-bg); }
.gx .s-unknown { color:var(--gx-unknown); background:var(--gx-unknown-bg); } .gx .s-idle { color:var(--gx-idle); background:var(--gx-idle-bg); }
.gx .s-sim { color:var(--gx-sim); background:var(--gx-sim-bg); }
.gx .muted { color:var(--gx-text-2); font-size:12px; }
.gx .note { display:flex; gap:8px; align-items:flex-start; background:var(--gx-sim-bg); color:var(--gx-sim); border-radius:10px; padding:10px 12px; font-size:13px; }
.gx .note.info { background:var(--gx-tile); color:var(--gx-text-2); }
.gx .empty-state { text-align:center; padding:28px 12px; color:var(--gx-text-2); }
.gx .empty-state .v-icon { opacity:.7; margin-bottom:6px; }
.gx .empty-state b { display:block; color:var(--gx-text); font-size:15px; margin-bottom:4px; }
.gx .row { display:flex; align-items:center; gap:12px; padding:11px 0; border-bottom:1px solid var(--gx-line); }
.gx .row:last-child { border-bottom:0; }
.gx .row .ico { width:38px; height:38px; flex:none; display:grid; place-items:center; border-radius:10px; background:var(--gx-tile); color:var(--gx-text-2); }
.gx .row .main { flex:1; min-width:0; }
.gx .row .main b { display:block; font-size:14px; font-weight:600; }
.gx table.t { width:100%; border-collapse:collapse; font-size:13px; }
.gx table.t th { text-align:left; color:var(--gx-text-2); font-weight:600; font-size:12px; padding:8px; border-bottom:1px solid var(--gx-line); white-space:nowrap; }
.gx table.t td { padding:9px 8px; border-bottom:1px solid var(--gx-line); vertical-align:top; }
.gx table.t tr:last-child td { border-bottom:0; }
.gx .scroll { overflow-x:auto; }
.gx-theme-btn { display:inline-flex; align-items:center; gap:6px; min-height:36px; padding:0 12px; margin-right:12px; border-radius:18px;
 border:1px solid var(--gx-line); background: var(--gx-surface); color: var(--gx-text); font: inherit; font-size:13px; cursor:pointer; }
.gx-theme-btn:focus-visible, .gx button:focus-visible { outline:2px solid var(--gx-ok); outline-offset:2px; }
@media (prefers-reduced-motion: no-preference) { .gx .chip, .gx .tile, .gx-theme-btn { transition: background-color 150ms, color 150ms; } }
@media (max-width: 600px) { .gx-theme-btn .txt { display:none; } .gx-theme-btn { padding:0 9px; margin-right:6px; } }
"""

THEME = r"""<template>
 <Teleport v-if="ready" to="#app-bar-actions">
  <button type="button" class="gx-theme-btn" @click="nextTheme" :aria-label="'切換主題，目前：' + text" :title="'主題：' + text">
   <v-icon :icon="icon" size="18"/><span class="txt">{{ text }}</span></button>
 </Teleport>
</template>
<script>
export default {
 data() { return { ready: false, gxTheme: 'auto' } },
 mounted() {
  try { this.gxTheme = localStorage.getItem('gx-theme') || 'auto' } catch (e) {}
  this.mq = window.matchMedia('(prefers-color-scheme: dark)')
  this.onMq = () => this.applyTheme()
  this.mq.addEventListener('change', this.onMq)
  this.onStore = e => { if (e.key === 'gx-theme') { this.gxTheme = e.newValue || 'auto'; this.applyTheme() } }
  window.addEventListener('storage', this.onStore)
  this.applyTheme()
  this.$nextTick(() => { this.ready = !!document.getElementById('app-bar-actions') })
 },
 unmounted() { this.mq.removeEventListener('change', this.onMq); window.removeEventListener('storage', this.onStore) },
 computed: {
  text() { return { auto: '跟隨系統', light: '淺色', dark: '深色' }[this.gxTheme] },
  icon() { return { auto: 'mdi-theme-light-dark', light: 'mdi-white-balance-sunny', dark: 'mdi-weather-night' }[this.gxTheme] }
 },
 methods: {
  applyTheme() {
   const dark = this.gxTheme === 'dark' || (this.gxTheme === 'auto' && this.mq.matches)
   document.documentElement.dataset.gx = dark ? 'dark' : 'light'
  },
  nextTheme() {
   let cur = this.gxTheme
   try { cur = localStorage.getItem('gx-theme') || 'auto' } catch (e) {}
   this.gxTheme = { auto: 'light', light: 'dark', dark: 'auto' }[cur] || 'auto'
   try { localStorage.setItem('gx-theme', this.gxTheme) } catch (e) {}
   this.applyTheme()
  }
 }
}
</script>"""

# ---------------------------------------------------------------- 總覽：第一層狀態列
TOP = r"""<template>
 <div class="gx">
  <div class="note" v-if="sim" style="margin-bottom:10px"><v-icon icon="mdi-flask-outline" size="18"/>
   <span><b>模擬資料，非實測。</b>__SIM_NOTE__</span></div>
  <div class="note" v-else-if="measured" style="margin-bottom:10px"><v-icon icon="mdi-access-point" size="18"/>
   <span><b>實測資料。</b>來自實體裝置，另存實測資料庫，不與模擬資料混用。</span></div>
  <div class="bar">
   <div v-for="t in tiles" :key="t.k" class="tile" :class="t.cls" role="status" :aria-label="t.k + '：' + t.v">
    <div class="k">{{ t.k }}</div>
    <div class="v"><v-icon :icon="t.icon" size="22"/> {{ t.v }}</div>
    <div class="d">{{ t.d }}</div>
   </div>
  </div>
 </div>
</template>
<script>
export default {
 data() { return { now: Date.now() } },
 mounted() { this.timer = setInterval(() => { this.now = Date.now() }, 1000) },
 unmounted() { clearInterval(this.timer) },
 computed: {
  p() { return (this.msg && this.msg.payload) || {} },
  t() { return this.p.telemetry || null },
  sim() { return !!this.t && this.t.data_source === 'simulation' },
  measured() { return !!this.t && this.t.data_source === 'measured' },
  sec() { return this.p.received ? Math.max(0, Math.round((this.now - this.p.received) / 1000)) : null },
  tiles() {
   const t = this.t, c = this.p.ctl || {}, st = this.p.status
   const tile = (k, s, v, icon, d) => ({ k, cls: 's-' + s, v, icon, d })
   let lamp
   const fb = c.lamp_feedback, rq = c.lamp_command
   if (!fb) lamp = tile('燈具實際狀態', 'unknown', '未知', 'mdi-help-circle-outline', '尚未收到燈旁回饋')
   else if ((rq === 'ON' || rq === 'OFF') && (fb === 'ON' || fb === 'OFF') && rq !== fb)
    lamp = tile('燈具實際狀態', 'error', fb === 'ON' ? '亮（與要求不符）' : '滅（與要求不符）', 'mdi-alert-octagon', '控制端要求' + (rq === 'ON' ? '亮' : '滅') + '，請檢查燈具與繼電器')
   else if (fb === 'ON') lamp = tile('燈具實際狀態', 'ok', '亮', 'mdi-lightbulb-on', '依燈旁光學回饋確認')
   else if (fb === 'OFF') lamp = tile('燈具實際狀態', 'idle', '滅', 'mdi-lightbulb-off-outline', '依燈旁光學回饋確認')
   else if (fb === 'PENDING') lamp = tile('燈具實際狀態', 'pending', '確認中', 'mdi-timer-sand', '等待燈旁回饋穩定')
   else lamp = tile('燈具實際狀態', 'unknown', '未知', 'mdi-help-circle-outline', '燈旁回饋無法判定')
   const S = { NORMAL: ['ok', '自動・正常', 'mdi-check-circle', '依日落與環境光判斷'], MANUAL: ['ok', '手動', 'mdi-hand-back-right', '手動租期內，到期回自動'],
    HOLD: ['warn', '維持現狀', 'mdi-pause-circle', '環境光可疑，暫不切換'], S0: ['warn', '時間備援 S0', 'mdi-clock-outline', '環境光失效，依官方夜窗'],
    BLOCKED: ['error', '保護鎖定', 'mdi-lock-alert', '硬體禁止或保護鎖，燈具保持關閉'] }
   const s = t && S[t.control_strategy]
   const strat = s ? tile('控制策略', s[0], s[1], s[2], s[3]) : tile('控制策略', 'unknown', '未知', 'mdi-help-circle-outline', '尚無遙測資料')
   let link
   if (st && st.online === false) link = tile('裝置連線', 'error', '離線', 'mdi-lan-disconnect', '裝置回報離線')
   else if (this.sec === null) link = tile('裝置連線', 'unknown', '尚無資料', 'mdi-help-circle-outline', '尚未收到任何訊息')
   else if (this.sec > 60) link = tile('裝置連線', 'warn', '可能失聯', 'mdi-lan-pending', this.sec + ' 秒沒有新資料')
   else link = tile('裝置連線', 'ok', '上線', 'mdi-lan-connect', '最後更新 ' + this.sec + ' 秒前')
   let data
   if (!t) data = tile('資料有效性', 'unknown', '未知', 'mdi-help-circle-outline', '尚無遙測資料')
   else {
    const bad = []
    if (!t.time_valid) bad.push(['error', '時間無效'])
    if (!t.schedule_valid) bad.push(['warn', '排程無效'])
    const amb = { SUSPECT: 'warn', STALE: 'warn', RECOVERING: 'warn', INVALID: 'error', MISSING: 'error' }[t.ambient_health]
    if (amb) bad.push([amb, '環境光' + ({ SUSPECT: '可疑', STALE: '過期', RECOVERING: '恢復中', INVALID: '無效', MISSING: '缺失' }[t.ambient_health])])
    if (!bad.length) data = tile('資料有效性', 'ok', '全部有效', 'mdi-check-circle', '時間、排程、環境光皆有效')
    else { const worst = bad.some(b => b[0] === 'error') ? 'error' : 'warn'
     data = tile('資料有效性', worst, bad.length + ' 項異常', worst === 'error' ? 'mdi-alert-octagon' : 'mdi-alert', bad.map(b => b[1]).join('、')) }
   }
   return [lamp, strat, link, data]
  }
 }
}
</script>
<style>
.gx .bar { display:grid; grid-template-columns: repeat(4, 1fr); gap:10px; }
.gx .tile { border-radius:12px; padding:12px 14px; }
.gx .tile .k { font-size:13px; font-weight:500; opacity:.85; }
.gx .tile .v { font-size:20px; font-weight:700; display:flex; align-items:center; gap:6px; margin:2px 0; }
.gx .tile .d { font-size:12px; opacity:.9; }
@media (max-width: 900px) { .gx .bar { grid-template-columns: 1fr 1fr; } }
</style>"""

# ---------------------------------------------------------------- 環境感測數值格
MON = r"""<template>
 <div class="gx">
  <div class="grid">
   <div v-for="r in rows" :key="r.k" class="cell">
    <div class="head"><span class="k">{{ r.k }}</span>
     <span class="chip" :class="r.h.cls"><v-icon :icon="r.h.icon" size="14"/>{{ r.h.text }}</span></div>
    <div class="v num" :class="{ unknown: r.v === null }">{{ r.v === null ? (r.empty || '未知') : r.v }}<span class="u" v-if="r.v !== null && r.u">{{ r.u }}</span></div>
    <div class="muted">{{ r.note }}</div>
   </div>
  </div>
  <div class="muted foot">相對亮度：0% 為有效範圍最暗、100% 為最亮，依排程門檻換算，不是照度（lx）。</div>
  <div class="muted">{{ footer }}</div>
 </div>
</template>
<script>
export default {
 methods: {
  health(h) {
   const H = { VALID: ['ok', '有效', 'mdi-check-circle'], SUSPECT: ['warn', '可疑', 'mdi-alert'], STALE: ['warn', '過期', 'mdi-clock-alert-outline'],
    RECOVERING: ['pending', '恢復中', 'mdi-timer-sand'], INVALID: ['error', '無效', 'mdi-alert-octagon'], MISSING: ['unknown', '缺失', 'mdi-help-circle-outline'] }
   return H[h] ? { cls: 's-' + H[h][0], text: H[h][1], icon: H[h][2] } : { cls: 's-unknown', text: '未知', icon: 'mdi-help-circle-outline' }
  }
 },
 computed: {
  p() { return (this.msg && this.msg.payload) || {} },
  t() { return this.p.telemetry || {} },
  rows() {
   const health = h => this.health(h)
   const t = this.t, L = this.p.light || {}, ch = t.channel_health || {}, age = t.channel_age_ms || {}
   const has = x => x !== null && x !== undefined
   const ago = ms => has(ms) ? '取樣距送出 ' + (ms < 1000 ? ms + ' 毫秒' : (ms / 1000).toFixed(1) + ' 秒') : '無取樣時間'
   const none = { cls: 's-unknown', text: '未知', icon: 'mdi-help-circle-outline' }
   if (!t.kind) return ['相對亮度', '估算照度', '溫度', '空氣濕度', '土壤', '燈旁光感'].map(k => ({ k, v: null, h: none, note: '尚無資料' }))
   const lux = t.lux_estimate_valid && has(t.ambient_lux_estimated)
   return [
    { k: '相對亮度', v: has(L.pct) ? L.pct : null, u: ' %', empty: '無法換算', h: health(t.ambient_health),
      note: (L.why ? L.why + '・' : '') + '原始 ADC ' + (has(t.ambient_raw) ? t.ambient_raw : '未知') + '・' + ago(age.ambient) },
    { k: '估算照度', v: lux ? t.ambient_lux_estimated : null, u: ' lx',
      h: lux ? { cls: 's-ok', text: '模型 ' + t.lux_model_version, icon: 'mdi-check-circle' } : { cls: 's-unknown', text: '未校正', icon: 'mdi-help-circle-outline' },
      empty: '不提供', note: lux ? '估算值，非照度計實測' : '尚無驗證模型，只用 ADC 判斷' },
    { k: '溫度', v: has(t.temperature_c) ? t.temperature_c : null, u: ' °C', h: health(ch.dht), note: ago(age.dht) },
    { k: '空氣濕度', v: has(t.humidity_pct) ? t.humidity_pct : null, u: ' %', h: health(ch.dht), note: ago(age.dht) },
    { k: '土壤', v: has(t.soil_raw) ? t.soil_raw : null, u: ' ADC', h: health(ch.soil), note: ago(age.soil) },
    { k: '燈旁光感', v: has(t.lamp_sensor_raw) ? t.lamp_sensor_raw : null, u: ' ADC', h: health(ch.lamp), note: '用於確認燈是否真的亮' }
   ]
  },
  footer() {
   if (!this.p.received) return '尚未收到資料'
   const t = this.t
   return '收到時間 ' + new Date(this.p.received).toLocaleTimeString('zh-TW', { hour12: false }) +
     '・時間來源 ' + (t.time_valid ? t.time_source : '無效') + '・序號 ' + t.seq
  }
 }
}
</script>
<style>
.gx .grid { display:grid; grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); gap:10px; }
.gx .cell { background:var(--gx-tile); border-radius:12px; padding:10px 12px; min-width:0; }
.gx .head { display:flex; justify-content:space-between; align-items:center; gap:6px; }
.gx .k { font-size:13px; font-weight:500; color:var(--gx-text-2); white-space:nowrap; }
.gx .v { font-size:24px; font-weight:700; margin:2px 0; }
.gx .v .u { font-size:14px; font-weight:500; color:var(--gx-text-2); }
.gx .v.unknown { color:var(--gx-unknown); font-weight:500; font-size:20px; }
.gx .foot { margin-top:10px; }
@media (max-width: 420px) { .gx .grid { grid-template-columns: 1fr 1fr; } }
</style>"""

# ---------------------------------------------------------------- 燈具控制（四步）
CTL = r"""<template>
 <div class="gx">
  <div class="now">
   <div><span class="muted">模式</span><b>{{ { AUTO: '自動', MANUAL: '手動' }[c.mode] || '未知' }}</b></div>
   <div><span class="muted">裝置動作（回報）</span><b>{{ lamp(c.lamp_command) }}</b></div>
   <div><span class="muted">燈旁光學回饋</span><b>{{ stale ? '過期' : lamp(c.lamp_feedback) }}</b>
    <span class="muted small" v-if="c.fbAt">{{ age }}</span></div>
  </div>
  <div class="steps" v-if="cmd" aria-live="polite">
   <div class="title">最近命令：{{ opText[cmd.operation] }} <span class="muted">{{ cmd.command_id }}</span></div>
   <div v-for="(s, i) in steps" :key="i" class="step" :class="{ final: i === steps.length - 1 }">
    <span class="chip" :class="s.cls"><v-icon :icon="s.icon" size="14"/>{{ s.state }}</span>
    <span class="label">{{ i + 1 }}. {{ s.k }}</span><span class="muted">{{ s.d }}</span>
   </div>
   <div class="hint" v-if="hint">{{ hint }}</div>
  </div>
  <div class="muted empty" v-else>尚未送出命令。按鈕只送出請求；ACK、裝置動作與燈旁光學確認分開判定，ACK 不代表燈已亮。</div>
  <div class="btns">
   <v-btn v-for="b in buttons" :key="b.op" :disabled="busy || __CMD_LOCKED__ || (b.op === 'ON' && !!c.onBlock)" @click="send({ payload: b.op })"
     :prepend-icon="b.icon" variant="flat" class="b" :aria-label="b.label">{{ b.label }}</v-btn>
  </div>
  <div class="note info" v-if="left" style="margin-top:10px"><v-icon icon="mdi-timer-outline" size="18"/><span>手動剩餘 <b class="num">{{ left }}</b>，到期後返回自動。</span></div>
  <div class="note" v-if="!__CMD_LOCKED__ && c.onBlock" style="margin-top:10px"><v-icon icon="mdi-information-outline" size="18"/><span>暫時不能手動開燈：{{ c.onBlock }}</span></div>
  <div class="muted" v-if="__CMD_LOCKED__" style="margin-top:6px">實測模式未授權燈控：按鈕停用，Broker 也不放行命令。只做感測資料傳輸。</div>
  <div class="muted" v-else-if="busy" style="margin-top:6px">等待裝置 ACK 中，收到回應或 30 秒逾時後才能再送出。</div>
  <div class="muted" v-else style="margin-top:6px">手動開燈最長 __ON_TXT__，手動關燈最長 __OFF_TXT__，到期返回自動。返回自動後若仍然夠暗，裝置會自動再開燈。</div>
 </div>
</template>
<script>
export default {
 data() { return { tickNow: Date.now(), timer: null, opText: { ON: '手動開燈', OFF: '手動關燈', AUTO: '返回自動' },
  buttons: [ { op: 'ON', label: '手動開燈', icon: 'mdi-lightbulb-on-outline' }, { op: 'OFF', label: '手動關燈', icon: 'mdi-lightbulb-off-outline' }, { op: 'AUTO', label: '返回自動', icon: 'mdi-autorenew' } ] } },
 mounted() { this.timer = setInterval(() => { this.tickNow = Date.now() }, 1000) },
 unmounted() { clearInterval(this.timer) },
 computed: {
  c() { return ((this.msg && this.msg.payload) || {}).ctl || {} },
  cmd() { return this.c.cmd },
  stale() { return !!this.c.fbAt && this.tickNow - this.c.fbAt > 60000 },
  age() { const s = Math.max(0, Math.round((this.tickNow - this.c.fbAt) / 1000)); return s + ' 秒前' },
  left() { const x = this.c.lease ? Math.ceil((this.c.lease - this.tickNow) / 1000) : 0; return x > 0 ? Math.floor(x / 60) + ':' + String(x % 60).padStart(2, '0') : '' },
  busy() { return !!this.cmd && this.cmd.stage === 'SENT' },
  steps() {
   const m = this.cmd, st = m.stage, want = { ON: 'ON', OFF: 'OFF' }[m.operation]
   const S = (cls, state, icon) => ({ cls: 's-' + cls, state, icon })
   const tm = x => x ? new Date(x).toLocaleTimeString('zh-TW', { hour12: false }) : ''
   const NA = { ...S('unknown', '未開始', 'mdi-minus-circle-outline'), d: '' }
   const s1 = st === 'NO_DEVICE' ? { ...S('error', '未送出', 'mdi-alert-octagon'), d: '裝置未上線或無可信開機設定' } : { ...S('ok', '已送出', 'mdi-check-circle'), d: tm(m.sent) }
   const ack = { SENT: S('pending', '等待中', 'mdi-timer-sand'), ACCEPTED: S('ok', '已受理', 'mdi-check-circle'), APPLIED: S('ok', '已執行', 'mdi-check-circle'),
    REJECTED: S('error', '被拒絕', 'mdi-alert-octagon'), FAILED: S('error', '執行失敗', 'mdi-alert-octagon'), TIMEOUT: S('error', '逾時', 'mdi-clock-alert-outline'),
    NO_DEVICE: S('unknown', '未開始', 'mdi-minus-circle-outline'), BOOT_CHANGED: S('error', '裝置已換代', 'mdi-restart-alert') }[st]
   const s2 = { ...ack, d: m.reason ? '原因：' + (m.reasonText || m.reason) : (st === 'TIMEOUT' ? '30 秒沒有回應' : st === 'BOOT_CHANGED' ? '舊開機的命令作廢' : '') }
   let s3 = NA
   if (m.action) {
    const ok = !want || m.action.lamp_command === want
    s3 = ok ? { ...S('ok', want ? '動作' + this.lamp(want) : '已切換', 'mdi-check-circle'), d: '模式 ' + (m.action.mode || '') }
            : st === 'ACCEPTED' ? { ...S('pending', '待執行', 'mdi-timer-sand'), d: '受理時仍為' + this.lamp(m.action.lamp_command) }
            : { ...S('warn', '動作不符', 'mdi-alert'), d: '裝置回報' + this.lamp(m.action.lamp_command) }
   }
   const o = m.optical || {}
   const s4 = !want ? { ...S('unknown', '不需要', 'mdi-minus-circle-outline'), d: '返回自動不判定燈況' }
    : o.state === 'OK' ? { ...S('ok', '已確認', 'mdi-check-circle'), d: '實際' + this.lamp(o.fb) + '・' + o.src }
    : o.state === 'FAIL' ? { ...S('error', '確認失敗', 'mdi-alert-octagon'), d: '實際' + this.lamp(o.fb) + '・' + o.src }
    : o.state === 'TIMEOUT' ? { ...S('warn', '未確認', 'mdi-clock-alert-outline'), d: '180 秒內沒有相符的燈旁回饋' }
    : o.state === 'WAIT' && m.ack ? { ...S('pending', '確認中', 'mdi-timer-sand'), d: '等相符的新鮮回饋或確認事件' }
    : NA
   const R = { OK: { ...S('ok', '成功', 'mdi-check-decagram'), d: want ? 'ACK 與光學確認都一致' : '裝置已受理' },
    FAIL: { ...S('error', '失敗', 'mdi-close-circle'), d: '不可視為成功' },
    UNCONFIRMED: { ...S('warn', '未確認', 'mdi-help-circle-outline'), d: '已受理但燈況未獲確認' },
    PENDING: { ...S('pending', '進行中', 'mdi-timer-sand'), d: '' } }
   return [ { k: '要求送出', ...s1 }, { k: '裝置回應（ACK）', ...s2 }, { k: '裝置動作', ...s3 }, { k: '燈旁光學確認', ...s4 }, { k: '結果判定', ...(R[m.result] || R.PENDING) } ]
  },
  hint() {
   const st = this.cmd.stage
   if (st === 'TIMEOUT') return '裝置 30 秒內沒有回應。請確認裝置連線後再試；系統不會自動反向操作。'
   if (st === 'REJECTED') return '裝置拒絕了這個命令，燈具狀態沒有改變。'
   if (st === 'FAILED') return '裝置嘗試執行但失敗，請查看歷史紀錄的異常事件。'
   if (st === 'NO_DEVICE') return '目前沒有上線的裝置，命令沒有送出。'
   if (st === 'BOOT_CHANGED') return '裝置已重新開機（換代），舊命令不再接受回應，請重新送出。'
   if (this.cmd.result === 'UNCONFIRMED') return '裝置已受理，但燈旁回饋沒有在時限內與要求一致，請到現場確認燈具。'
   return ''
  }
 },
 methods: { lamp(x) { return { ON: '亮', OFF: '滅', UNKNOWN: '未知', PENDING: '確認中' }[x] || '未知' } }
}
</script>
<style>
.gx .now { display:grid; grid-template-columns: repeat(3, 1fr); gap:10px; }
.gx .now > div { background:var(--gx-tile); border-radius:12px; padding:10px 12px; display:flex; flex-direction:column; }
.gx .now b { font-size:20px; }
.gx .small { font-size:12px; }
.gx .steps { margin-top:12px; border:1px solid var(--gx-line); border-radius:12px; padding:10px 12px; }
.gx .title { font-size:14px; font-weight:600; margin-bottom:6px; }
.gx .step { display:flex; align-items:center; gap:8px; padding:4px 0; flex-wrap:wrap; }
.gx .step.final { border-top:1px dashed var(--gx-line); margin-top:4px; padding-top:8px; }
.gx .step .chip { min-width:76px; justify-content:center; }
.gx .label { font-size:14px; font-weight:500; }
.gx .hint { margin-top:6px; font-size:13px; color:var(--gx-error); }
.gx .empty { margin-top:12px; }
.gx .btns { display:grid; grid-template-columns: repeat(3, 1fr); gap:10px; margin-top:14px; }
.gx .btns .b { min-height:44px; }
@media (max-width: 600px) { .gx .btns { grid-template-columns: 1fr; } }
</style>"""

# ---------------------------------------------------------------- 紀錄（總覽 5 筆／歷史頁全部）
LOG_SCRIPT = r"""<script>
export default {
 data() { return { cat: 'all', cats: [ ['all', '全部'], ['control', '控制'], ['device', '裝置'], ['data', '資料'], ['system', '系統'] ] } },
 computed: {
  p() { return (this.msg && this.msg.payload) || {} },
  all() { return this.p.log || [] },
  list() { const l = this.cat === 'all' ? this.all : this.all.filter(e => e.cat === this.cat); return this.limit ? l.slice(0, this.limit) : l }
 },
 methods: {
  tm(x) { return new Date(x).toLocaleTimeString('zh-TW', { hour12: false }) },
  catText(c) { return { control: '控制', device: '裝置', data: '資料', system: '系統' }[c] || c },
  icon(cls) { return { ok: 'mdi-check-circle', pending: 'mdi-timer-sand', warn: 'mdi-alert', error: 'mdi-alert-octagon', unknown: 'mdi-help-circle-outline', idle: 'mdi-circle-small' }[cls] || 'mdi-circle-small' },
  label(cls) { return { ok: '正常', pending: '進行中', warn: '注意', error: '錯誤', unknown: '未知', idle: '紀錄' }[cls] || '紀錄' }
 }
}
</script>"""

RECENT = r"""<template>
 <div class="gx">
  <div v-if="!list.length" class="empty-state"><v-icon icon="mdi-history" size="28"/><b>尚無紀錄</b>平台啟動後的命令、狀態變化與異常會列在這裡。</div>
  <div v-for="(e, i) in list" :key="i" class="row">
   <span class="chip" :class="'s-' + e.cls"><v-icon :icon="icon(e.cls)" size="14"/>{{ label(e.cls) }}</span>
   <div class="main"><b>{{ e.text }}</b><span class="muted">{{ catText(e.cat) }}</span></div>
   <span class="muted num">{{ tm(e.t) }}</span>
  </div>
  <div class="muted" style="margin-top:8px">只列最近 5 筆，完整紀錄請到左側「歷史紀錄」。</div>
 </div>
</template>
""" + LOG_SCRIPT.replace("data() { return { cat: 'all'", "data() { return { limit: 5, cat: 'all'")

HIST = r"""<template>
 <div class="gx">
  <div class="note info" style="margin-bottom:12px"><v-icon icon="mdi-information-outline" size="18"/>
   <span>平台這次啟動後的即時紀錄（記憶體，最多 50 筆，重啟會清空）。要查已存入資料庫的歷史資料，請用上方「資料庫查詢」。</span></div>
  <div class="filters" role="group" aria-label="紀錄類型篩選">
   <button v-for="c in cats" :key="c[0]" type="button" class="f" :class="{ on: cat === c[0] }" :aria-pressed="cat === c[0]" @click="cat = c[0]">{{ c[1] }}</button>
  </div>
  <div v-if="!list.length" class="empty-state"><v-icon icon="mdi-history" size="28"/><b>沒有符合的紀錄</b>換一個類型，或等平台收到新的訊息。</div>
  <div v-else class="scroll"><table class="t">
   <thead><tr><th>時間</th><th>類型</th><th>內容</th><th>狀態</th></tr></thead>
   <tbody><tr v-for="(e, i) in list" :key="i">
    <td class="num">{{ tm(e.t) }}</td><td>{{ catText(e.cat) }}</td><td>{{ e.text }}</td>
    <td><span class="chip" :class="'s-' + e.cls"><v-icon :icon="icon(e.cls)" size="14"/>{{ label(e.cls) }}</span></td>
   </tr></tbody></table></div>
 </div>
</template>
""" + LOG_SCRIPT + r"""
<style>
.gx .filters { display:flex; gap:6px; flex-wrap:wrap; margin-bottom:10px; }
.gx .f { min-height:36px; padding:0 14px; border-radius:18px; border:1px solid var(--gx-line); background:var(--gx-surface); color:var(--gx-text-2); font:inherit; font-size:13px; cursor:pointer; }
.gx .f.on { background:var(--gx-ok-bg); color:var(--gx-ok); border-color:transparent; font-weight:600; }
</style>"""

# ---------------------------------------------------------------- 歷史頁：資料庫查詢與 CSV
QUERY = r"""<template>
 <div class="gx">
  <form class="qf" @submit.prevent="run">
   <label>類型<select v-model="kind">
    <option v-for="k in kinds" :key="k[0]" :value="k[0]">{{ k[1] }}</option></select></label>
   <label>開始（台灣時間）<input type="datetime-local" v-model="since"></label>
   <label>結束<input type="datetime-local" v-model="until"></label>
   <label>最多筆數<select v-model.number="limit"><option :value="100">100</option><option :value="500">500</option><option :value="2000">2000</option></select></label>
   <div class="qb">
    <button type="submit" class="b" :disabled="busy"><v-icon :icon="busy ? 'mdi-timer-sand' : 'mdi-magnify'" size="18"/>{{ busy ? '查詢中' : '查詢' }}</button>
    <button type="button" class="b alt" :disabled="busy || !csvRows.length" @click="csv"><v-icon icon="mdi-download" size="18"/>匯出 CSV</button>
   </div>
  </form>
  <div v-if="err" class="note" style="margin-top:10px"><v-icon icon="mdi-alert-octagon" size="18"/><span>{{ err }}</span></div>
  <div v-if="!res && !err" class="empty-state"><v-icon icon="mdi-database-search-outline" size="28"/><b>尚未查詢</b>選擇類型與時間範圍後按「查詢」。不填時間就查最新的資料。</div>
  <template v-if="res">
   <div class="muted" style="margin:10px 0 6px">
    找到 {{ res.count }} 筆<span v-if="res.truncated">（只列最新 {{ res.limit }} 筆，請縮小時間範圍）</span>・時間為裝置送出時間，拒收為平台收到時間・查詢於 {{ at }}
   </div>
   <div v-if="!res.rows.length" class="empty-state"><v-icon icon="mdi-database-off-outline" size="28"/><b>這個範圍沒有資料</b>換一個類型或時間範圍。</div>
   <div v-else class="scroll"><table class="t">
    <thead><tr><th>時間</th><th>類型</th><th>內容</th><th>序號</th></tr></thead>
    <tbody><tr v-for="r in shown" :key="r.kind + r.id">
     <td class="num">{{ tm(r.occurred) }}</td><td><span class="chip" :class="r.kind === 'reject' ? 's-warn' : 's-idle'">{{ kname(r.kind) }}</span></td>
     <td>{{ r.summary }}</td><td class="num muted">{{ r.seq === null ? '—' : r.seq }}</td>
    </tr></tbody></table></div>
   <div v-if="res.rows.length > shown.length" class="muted" style="margin-top:6px">畫面只列前 {{ shown.length }} 筆，CSV 會包含全部 {{ csvRows.length }} 筆訊息。</div>
   <div class="muted" style="margin-top:6px">CSV 欄位：device, boot, kind, seq, occurred, received, body（完整原文）；拒收紀錄沒有原文，不放進 CSV。</div>
  </template>
 </div>
</template>
<script>
export default {
 data() { return { kind: 'all', since: '', until: '', limit: 500, busy: false, err: '', res: null, at: '', timer: null,
  kinds: [['all', '全部'], ['telemetry', '遙測'], ['status', '裝置狀態'], ['event', '事件'], ['command', '命令'], ['ack', '命令回應'], ['schedule', '排程'], ['reject', '拒收']] } },
 computed: {
  shown() { return this.res ? this.res.rows.slice(0, 200) : [] },
  csvRows() { return this.res ? this.res.rows.filter(r => r.body) : [] }
 },
 watch: {
  msg(m) {
   if (!m || m.topic !== 'history/result') return
   clearTimeout(this.timer); this.busy = false
   const p = m.payload || {}
   if (p.ok) { this.res = p; this.err = ''; this.at = new Date().toLocaleTimeString('zh-TW', { hour12: false }) }
   else { this.res = null; this.err = this.reason(p.reason) }
  }
 },
 methods: {
  reason(c) { return ({ kind: '類型不正確', since: '開始時間格式不正確', until: '結束時間格式不正確', range: '開始時間晚於結束時間',
   limit: '筆數不正確', db: '找不到資料庫，平台可能還沒收到任何訊息', params: '查詢參數不正確', exec: '查詢程式沒有回應' }[c] || '查詢失敗') + '（' + (c || '未知') + '）' },
  run() {
   if (this.since && this.until && this.since > this.until) { this.err = this.reason('range'); return }
   this.busy = true; this.err = ''
   this.send({ topic: 'history/query', payload: { kind: this.kind, since: this.since || null, until: this.until || null, limit: this.limit } })
   clearTimeout(this.timer)
   this.timer = setTimeout(() => { if (this.busy) { this.busy = false; this.err = this.reason('exec') } }, 20000)
  },
  tm(x) { if (!x) return '—'; const d = new Date(x); return isNaN(d) ? x : d.toLocaleString('zh-TW', { hour12: false }) },
  kname(k) { return Object.fromEntries(this.kinds)[k] || k },
  csv() {
   const q = v => v === null || v === undefined ? '' : (/[",\r\n]/.test(String(v)) ? '"' + String(v).replace(/"/g, '""') + '"' : String(v))
   const rows = this.csvRows.slice().reverse()
   const lines = [['device', 'boot', 'kind', 'seq', 'occurred', 'received', 'body'].join(',')]
    .concat(rows.map(r => [r.device, r.boot, r.kind, r.seq, r.occurred, r.received, r.body].map(q).join(',')))
   const blob = new Blob(['\ufeff' + lines.join('\r\n') + '\r\n'], { type: 'text/csv;charset=utf-8' })
   const a = document.createElement('a'), d = new Date(), z = n => String(n).padStart(2, '0'), stamp = '' + d.getFullYear() + z(d.getMonth() + 1) + z(d.getDate()) + '-' + z(d.getHours()) + z(d.getMinutes())
   a.href = URL.createObjectURL(blob); a.download = 'guava-history-' + this.kind + '-' + stamp + '.csv'
   document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 1000)
  }
 },
 unmounted() { clearTimeout(this.timer) }
}
</script>
<style>
.gx .qf { display:grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap:10px 12px; align-items:end; }
.gx .qf label { display:flex; flex-direction:column; gap:4px; font-size:13px; font-weight:500; color:var(--gx-text-2); }
.gx .qf select, .gx .qf input { min-height:40px; padding:0 10px; border:1px solid var(--gx-line); border-radius:10px; background:var(--gx-surface); color:var(--gx-text); font:inherit; font-size:14px; color-scheme: inherit; }
.gx .qf select:focus-visible, .gx .qf input:focus-visible, .gx .qb .b:focus-visible { outline:2px solid var(--gx-btn); outline-offset:2px; }
.gx .qb { display:flex; gap:8px; }
.gx .qb .b { flex:1; display:inline-flex; align-items:center; justify-content:center; gap:6px; min-height:40px; border:0; border-radius:10px; background:var(--gx-btn); color:var(--gx-on-btn); font:inherit; font-size:14px; font-weight:600; cursor:pointer; }
.gx .qb .b.alt { background:transparent; color:var(--gx-text); border:1px solid var(--gx-line); }
.gx .qb .b:disabled { opacity:.45; cursor:not-allowed; }
</style>"""

QPARAM = r"""// 歷史查詢參數：只放行白名單與固定格式，轉成單一 base64 參數交給 query.py（再驗證一次）
const p = msg.payload || {};
const KINDS = ['all', 'telemetry', 'status', 'event', 'command', 'ack', 'schedule', 'reject'];
const T = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/;
const bad = c => ({ topic: 'history/result', _client: msg._client, payload: { ok: false, reason: c } });
if (!KINDS.includes(p.kind)) return [null, bad('kind')];
for (const k of ['since', 'until']) if (p[k] !== null && p[k] !== undefined && !T.test(p[k])) return [null, bad(k)];
if (![100, 500, 2000].includes(p.limit)) return [null, bad('limit')];
const q = { kind: p.kind, since: p.since || null, until: p.until || null, limit: p.limit };
return [{ _client: msg._client, payload: Buffer.from(JSON.stringify(q)).toString('base64') }, null];"""

QRESULT = r"""// 查詢結果：query.py 輸出一行 JSON；解析失敗回 exec 錯誤
let r;
try { r = JSON.parse(String(msg.payload).trim().split('\n').pop()); } catch (e) { r = { ok: false, reason: 'exec' }; }
if (!r || typeof r.ok !== 'boolean') r = { ok: false, reason: 'exec' };
return { topic: 'history/result', _client: msg._client, payload: r };"""

# ---------------------------------------------------------------- T14 節能估算
ENERGY = r"""<template>
 <div class="gx">
  <div class="note info" style="margin-bottom:12px"><v-icon icon="mdi-information-outline" size="18"/>
   <span>每夜固定比較 18:00 至次日 06:00（12 小時）。開燈時數只算燈旁回饋確認亮的時間；命令要求亮另列，不混算。
   樣本間隔超過 {{ gapS }} 秒算失聯，回饋未知也不當關燈；有缺口的夜晚只列範圍，不給單一數字。</span></div>
  <form class="qf" @submit.prevent="run">
   <label>最後一夜（開始日期）<input type="date" v-model="end" required></label>
   <label>天數<select v-model.number="days"><option :value="1">1 夜</option><option :value="7">7 夜</option><option :value="14">14 夜</option></select></label>
   <label>{{ res && res.power_w ? '綠光功率（設定值）' : '假設功率 W（假設情境）' }}
    <input v-if="!(res && res.power_w)" type="number" min="0.1" max="9999" step="0.1" v-model.number="assumeW" placeholder="未提供，不計 kWh">
    <span v-else class="pw">{{ res.power_w }} W・來源 LAMP_POWER_W</span></label>
   <div class="qb"><button type="submit" class="b" :disabled="busy"><v-icon :icon="busy ? 'mdi-timer-sand' : 'mdi-calculator-variant-outline'" size="18"/>{{ busy ? '計算中' : '計算' }}</button></div>
  </form>
  <div v-if="err" class="note" style="margin-top:10px"><v-icon icon="mdi-alert-octagon" size="18"/><span>{{ err }}</span></div>
  <div v-if="!W && res" class="note" style="margin-top:10px"><v-icon icon="mdi-alert" size="18"/>
   <span>綠光功率尚未提供（A 的綠光配置未核定），只列時數不計 kWh。可在上方輸入假設功率，結果會標示「假設」。</span></div>
  <template v-if="res">
   <div class="scroll" style="margin-top:12px"><table class="t">
    <thead><tr><th>夜晚</th><th>確認亮</th><th>確認滅</th><th>未知</th><th>失聯</th><th>命令要求亮<br><span class="muted">（推估，另列）</span></th><th>判定</th><th>節省 kWh<span v-if="hypo" class="muted">（假設）</span></th></tr></thead>
    <tbody><tr v-for="n in res.nights" :key="n.night">
     <td class="num">{{ nightTxt(n.night) }}</td>
     <td class="num"><b>{{ h(n.confirmed_on_h) }}</b></td><td class="num">{{ h(n.confirmed_off_h) }}</td>
     <td class="num">{{ h(n.unknown_h) }}</td><td class="num">{{ h(n.lost_h) }}</td><td class="num muted">{{ h(n.command_on_h) }}</td>
     <td><span class="chip" :class="'s-' + st(n)[0]">{{ st(n)[1] }}</span></td>
     <td class="num">{{ save(n) }}</td>
    </tr></tbody></table></div>
   <div class="muted" style="margin-top:6px">節省 kWh = 功率 W ×（12 − 確認亮小時）÷ 1000。有缺口時列「未知全亮～未知全滅」的範圍。計算於 {{ at }}。</div>
   <h4 class="sub">每日累計（本地午夜切分）</h4>
   <div class="scroll"><table class="t">
    <thead><tr><th>日期</th><th>確認亮</th><th>未知</th><th>失聯</th><th>命令要求亮（推估）</th><th>樣本數</th></tr></thead>
    <tbody><tr v-for="d in res.days" :key="d.day">
     <td class="num">{{ d.day }}<span v-if="!d.complete" class="muted">（未結束）</span></td>
     <td class="num"><b>{{ h(d.confirmed_on_h) }}</b></td><td class="num">{{ h(d.unknown_h) }}</td><td class="num">{{ h(d.lost_h) }}</td>
     <td class="num muted">{{ h(d.command_on_h) }}</td><td class="num">{{ d.samples }}</td>
    </tr></tbody></table></div>
  </template>
 </div>
</template>
<script>
export default {
 data() { const d = new Date(), z = n => String(n).padStart(2, '0')
  return { end: d.getFullYear() + '-' + z(d.getMonth() + 1) + '-' + z(d.getDate()), days: 7, assumeW: null, busy: false, err: '', res: null, at: '', timer: null } },
 computed: {
  W() { return (this.res && this.res.power_w) || (this.assumeW > 0 ? this.assumeW : null) },
  hypo() { return !(this.res && this.res.power_w) && this.assumeW > 0 },
  gapS() { return this.res ? this.res.max_gap_s : 60 }
 },
 watch: {
  msg(m) {
   if (!m || m.topic !== 'energy/result') return
   clearTimeout(this.timer); this.busy = false
   const p = m.payload || {}
   if (p.ok) { this.res = p; this.err = ''; this.at = new Date().toLocaleTimeString('zh-TW', { hour12: false }) }
   else { this.res = null; this.err = ({ end: '日期格式不正確', days: '天數不正確', db: '找不到資料庫，平台可能還沒收到任何訊息', exec: '計算程式沒有回應' }[p.reason] || '計算失敗') + '（' + (p.reason || '未知') + '）' }
  }
 },
 mounted() { this.run() },
 unmounted() { clearTimeout(this.timer) },
 methods: {
  run() {
   if (!/^\d{4}-\d{2}-\d{2}$/.test(this.end)) { this.err = '日期格式不正確（end）'; return }
   this.busy = true; this.err = ''
   this.send({ topic: 'energy/query', payload: { end: this.end, days: this.days } })
   clearTimeout(this.timer)
   this.timer = setTimeout(() => { if (this.busy) { this.busy = false; this.err = '計算程式沒有回應（exec）' } }, 20000)
  },
  h(x) { return x === null || x === undefined ? '—' : x.toFixed(2) + ' h' },
  nightTxt(d) { const t = new Date(d + 'T00:00:00'), n = new Date(t.getTime() + 86400000), f = x => (x.getMonth() + 1) + '/' + x.getDate(); return f(t) + ' 晚 → ' + f(n) + ' 早' },
  st(n) { return n.comparable ? ['ok', '可比較'] : ({ in_progress: ['pending', '進行中'], not_started: ['idle', '尚未開始'], no_data: ['unknown', '無資料'], gaps: ['warn', '有缺口'] }[n.reason] || ['unknown', '未知']) },
  save(n) {
   const W = this.W; if (!W || !n.complete || !n.samples) return '—'
   const on = n.confirmed_on_h, gap = n.unknown_h + n.lost_h, f = x => (W * x / 1000).toFixed(3)
   return n.comparable ? f(12 - on) : f(12 - on - gap) + ' ～ ' + f(12 - on)
  }
 }
}
</script>
<style>
.gx .qf { display:grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap:10px 12px; align-items:end; }
.gx .qf label { display:flex; flex-direction:column; gap:4px; font-size:13px; font-weight:500; color:var(--gx-text-2); }
.gx .qf select, .gx .qf input { min-height:40px; padding:0 10px; border:1px solid var(--gx-line); border-radius:10px; background:var(--gx-surface); color:var(--gx-text); font:inherit; font-size:14px; }
.gx .qf .pw { min-height:40px; display:flex; align-items:center; color:var(--gx-text); font-size:14px; }
.gx .qf select:focus-visible, .gx .qf input:focus-visible, .gx .qb .b:focus-visible { outline:2px solid var(--gx-btn); outline-offset:2px; }
.gx .qb { display:flex; gap:8px; }
.gx .qb .b { flex:1; display:inline-flex; align-items:center; justify-content:center; gap:6px; min-height:40px; border:0; border-radius:10px; background:var(--gx-btn); color:var(--gx-on-btn); font:inherit; font-size:14px; font-weight:600; cursor:pointer; }
.gx .qb .b:disabled { opacity:.45; cursor:not-allowed; }
.gx h4.sub { margin:18px 0 6px; font-size:15px; font-weight:700; color:var(--gx-text); }
</style>"""

EPARAM = r"""// 節能估算參數：日期格式與天數白名單，轉單一 base64 參數交給 energy.py（再驗證一次）
const p = msg.payload || {};
const bad = c => ({ topic: 'energy/result', _client: msg._client, payload: { ok: false, reason: c } });
if (typeof p.end !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(p.end)) return [null, bad('end')];
if (![1, 7, 14].includes(p.days)) return [null, bad('days')];
return [{ _client: msg._client, payload: Buffer.from(JSON.stringify({ end: p.end, days: p.days })).toString('base64') }, null];"""

ERESULT = QRESULT.replace("history/result", "energy/result")

# ---------------------------------------------------------------- 環境監控：逐來源健康
SRC = r"""<template>
 <div class="gx">
  <div class="muted" style="margin-bottom:4px">逐來源列出，不用一顆綠燈代表整體正常。</div>
  <div v-for="r in rows" :key="r.k" class="row">
   <span class="ico"><v-icon :icon="r.icon" size="20"/></span>
   <div class="main"><b>{{ r.k }}</b><span class="muted">{{ r.d }}</span></div>
   <span class="chip" :class="r.cls"><v-icon :icon="r.si" size="14"/>{{ r.s }}</span>
  </div>
 </div>
</template>
<script>
export default {
 computed: {
  t() { return ((this.msg && this.msg.payload) || {}).telemetry || null },
  rows() {
   const t = this.t || {}, ch = t.channel_health || {}, age = t.channel_age_ms || {}
   const H = { VALID: ['ok', '有效', 'mdi-check-circle'], SUSPECT: ['warn', '可疑', 'mdi-alert'], STALE: ['warn', '過期', 'mdi-clock-alert-outline'],
    RECOVERING: ['pending', '恢復中', 'mdi-timer-sand'], INVALID: ['error', '無效', 'mdi-alert-octagon'], MISSING: ['unknown', '缺失', 'mdi-help-circle-outline'] }
   const h = x => H[x] ? { cls: 's-' + H[x][0], s: H[x][1], si: H[x][2] } : { cls: 's-unknown', s: '未知', si: 'mdi-help-circle-outline' }
   const b = (ok, yes, no, lvl) => ok === undefined ? { cls: 's-unknown', s: '未知', si: 'mdi-help-circle-outline' } :
     ok ? { cls: 's-ok', s: yes, si: 'mdi-check-circle' } : { cls: 's-' + (lvl || 'warn'), s: no, si: 'mdi-alert' }
   const a = ms => (ms === null || ms === undefined) ? '無取樣時間' : '取樣距送出 ' + (ms < 1000 ? ms + ' 毫秒' : (ms / 1000).toFixed(1) + ' 秒')
   if (!this.t) return [{ k: '尚無遙測資料', d: '收到裝置的 telemetry 後才會顯示各來源狀態', icon: 'mdi-help-circle-outline', cls: 's-unknown', s: '未知', si: 'mdi-help-circle-outline' }]
   return [
    { k: '環境光感測（LDR-A）', d: a(age.ambient), icon: 'mdi-white-balance-sunny', ...h(t.ambient_health) },
    { k: '燈旁光感（LDR-B）', d: '獨立確認燈是否真的亮・' + a(age.lamp), icon: 'mdi-lightbulb-outline', ...h(ch.lamp) },
    { k: '溫濕度（DHT）', d: a(age.dht), icon: 'mdi-thermometer', ...h(ch.dht) },
    { k: '土壤濕度', d: a(age.soil), icon: 'mdi-water-outline', ...h(ch.soil) },
    { k: '裝置時鐘', d: '來源 ' + (t.time_source || '未知'), icon: 'mdi-clock-outline', ...b(t.time_valid, '有效', '無效', 'error') },
    { k: '日落排程', d: '版本 ' + (t.schedule_version ?? '未知'), icon: 'mdi-weather-sunset', ...b(t.schedule_valid, '有效', '無效') },
    { k: '照度估算模型', d: t.lux_estimate_valid ? '模型 ' + t.lux_model_version : '尚無驗證模型，只用 ADC 判斷', icon: 'mdi-chart-bell-curve', ...(t.lux_estimate_valid ? { cls: 's-ok', s: '可用', si: 'mdi-check-circle' } : { cls: 's-unknown', s: '不提供', si: 'mdi-minus-circle-outline' }) }
   ]
  }
 }
}
</script>"""

# ---------------------------------------------------------------- 燈具控制頁：命令紀錄＋判定規則
CMDS = r"""<template>
 <div class="gx">
  <div v-if="!cmds.length" class="empty-state"><v-icon icon="mdi-format-list-checks" size="28"/><b>尚未送出命令</b>按下左側按鈕後，每一筆命令的處理結果會列在這裡。</div>
  <div v-else class="scroll"><table class="t">
   <thead><tr><th>時間</th><th>操作</th><th>ACK</th><th>結果</th></tr></thead>
   <tbody><tr v-for="m in cmds" :key="m.command_id">
    <td class="num">{{ tm(m.sent) }}</td>
    <td>{{ op[m.operation] }}<div class="muted">{{ m.command_id }}</div></td>
    <td>{{ ack[m.stage] || m.stage }}<div class="muted" v-if="m.reason">{{ m.reasonText || m.reason }}</div></td>
    <td><span class="chip" :class="'s-' + verdict(m)[0]">{{ verdict(m)[1] }}</span></td>
   </tr></tbody></table></div>
  <div class="rules">
   <b>判定規則</b>
   <ul>
    <li>ACK、裝置動作、燈旁光學確認分開判定；ACK 不代表燈已亮。</li>
    <li>開／關燈需同一開機、同一命令的確認事件，或 ACK 之後新鮮且與要求一致的燈旁回饋，才算成功。</li>
    <li>30 秒沒有 ACK 判為逾時；已受理但 180 秒沒有光學確認判為未確認。系統不會自動反向操作。</li>
    <li>已結束的命令不會被遲到或較舊的 ACK 改回；裝置換代後舊命令作廢。</li>
   </ul>
  </div>
 </div>
</template>
<script>
export default {
 data() { return { op: { ON: '手動開燈', OFF: '手動關燈', AUTO: '返回自動' },
  ack: { SENT: '等待中', ACCEPTED: '已受理', APPLIED: '已執行', REJECTED: '被拒絕', FAILED: '執行失敗', TIMEOUT: '逾時', NO_DEVICE: '未送出', BOOT_CHANGED: '裝置已換代' } } },
 computed: { cmds() { return ((this.msg && this.msg.payload) || {}).cmds || [] } },
 methods: {
  tm(x) { return x ? new Date(x).toLocaleTimeString('zh-TW', { hour12: false }) : '' },
  verdict(m) {
   return { OK: ['ok', '成功'], FAIL: ['error', '失敗'], UNCONFIRMED: ['warn', '未確認'] }[m.result] || ['pending', '進行中']
  }
 }
}
</script>
<style>
.gx .rules { margin-top:14px; background:var(--gx-tile); border-radius:12px; padding:10px 14px; font-size:13px; }
.gx .rules ul { margin:6px 0 0; padding-left:18px; }
.gx .rules li { margin:2px 0; }
</style>"""

# ---------------------------------------------------------------- 日照排程
SCHED = r"""<template>
 <div class="gx">
  <div v-if="!s" class="empty-state"><v-icon icon="mdi-weather-sunset" size="32"/><b>尚未收到日落排程</b>
   排程由日落計算程式（B）發布到 schedule topic，平台驗證並入庫後會顯示在這裡。<br>
   <span v-if="t">裝置目前回報：排程版本 {{ t.schedule_version ?? '未知' }}・{{ t.schedule_valid ? '有效' : '無效' }}</span></div>
  <template v-else>
   <div class="head">
    <div class="kv"><span class="muted">排程版本</span><b>v{{ s.schedule_version }}</b></div>
    <div class="kv"><span class="muted">來源</span><b>{{ src[s.source] || s.source }}</b></div>
    <div class="kv"><span class="muted">更新時間</span><b class="num">{{ dt(s.updated_at) }}</b></div>
    <div class="kv"><span class="muted">有效期限</span><b class="num">{{ dt(s.valid_until) }}</b>
     <span class="chip" :class="expired ? 's-error' : 's-ok'">{{ expired ? '已過期' : '有效期內' }}</span></div>
   </div>
   <div class="note" v-if="s.data_source === 'simulation'" style="margin:10px 0"><v-icon icon="mdi-flask-outline" size="18"/><span>這份排程是模擬資料。</span></div>
   <div class="sub">三日日出日落</div>
   <div class="scroll"><table class="t">
    <thead><tr><th>日期</th><th>田區計算日出</th><th>田區計算日落</th><th>氣象署日出</th><th>氣象署日落</th><th>日出差（分）</th><th>日落差（分）</th><th>有效性</th></tr></thead>
    <tbody><tr v-for="d in s.days" :key="d.date">
     <td class="num">{{ d.date }}</td><td class="num">{{ hm(d.calc_sunrise) }}</td><td class="num">{{ hm(d.calc_sunset) }}</td>
     <td class="num">{{ hm(d.cwa_sunrise) }}</td><td class="num">{{ hm(d.cwa_sunset) }}</td><td class="num">{{ d.rise_diff_min ?? '—' }}</td><td class="num">{{ d.set_diff_min ?? '—' }}</td>
     <td><span class="chip" :class="d.calc_valid && d.cwa_valid ? 's-ok' : 's-warn'">{{ d.calc_valid && d.cwa_valid ? '兩者有效' : (d.calc_valid ? '僅計算值' : (d.cwa_valid ? '僅氣象署' : '皆無效')) }}</span></td>
    </tr></tbody></table></div>
   <div class="sub">日落校正</div>
   <div class="head">
    <div class="kv"><span class="muted">目標日</span><b class="num">{{ cal.target_date }}</b></div>
    <div class="kv"><span class="muted">訓練天數</span><b>{{ cal.n }} / 3</b></div>
    <div class="kv"><span class="muted">偏差</span><b>{{ cal.offset_min === null ? '不提供' : cal.offset_min + ' 分' }}</b></div>
    <div class="kv"><span class="muted">預測天黑</span><b class="num">{{ cal.predicted_dark ? hm(cal.predicted_dark) : '不提供' }}</b></div>
    <div class="kv"><span class="muted">預測可開燈（正常來源）</span><b class="num">{{ cal.predicted_ready ? hm(cal.predicted_ready) : '不提供' }}</b></div>
    <div class="kv"><span class="muted">S1 候選（未致動）</span><b class="num">{{ cal.s1_ready ? hm(cal.s1_ready) : '不提供' }}</b></div>
    <div class="kv"><span class="muted">校正狀態</span><span class="chip" :class="cal.valid ? 's-ok' : 's-warn'">{{ cal.valid ? '有效' : '未達條件' }}</span></div>
   </div>
   <div class="muted" style="margin-top:8px">正常來源 {{ src[cal.normal_source] || cal.normal_source || '未提供' }}・校正來源 {{ src[cal.calibration_source] || cal.calibration_source || '未提供' }}・校正版本 {{ cal.cal_version || '未提供' }}・訓練日 {{ (cal.training_dates || []).join('、') || '無' }}</div>
   <div class="muted">S1 只是獨立候選預估，不直接控制燈具；正式備援仍依 S0。</div>
   <template v-if="s.threshold">
    <div class="sub">環境光門檻</div>
    <div class="head">
     <div class="kv"><span class="muted">相對亮度低於此值可開燈</span><b class="num">{{ L.on ?? '—' }} %</b><span class="muted">ADC {{ low ? '高於' : '低於' }} {{ low ? flip(s.threshold.on_below) : s.threshold.on_below }}</span></div>
     <div class="kv"><span class="muted">相對亮度高於此值關燈</span><b class="num">{{ L.off ?? '—' }} %</b><span class="muted">ADC {{ low ? '低於' : '高於' }} {{ low ? flip(s.threshold.off_above) : s.threshold.off_above }}</span></div>
     <div class="kv"><span class="muted">有效範圍（ADC）</span><b class="num">{{ s.threshold.valid_min }}–{{ s.threshold.valid_max }}</b></div>
     <div class="kv"><span class="muted">門檻版本</span><b>{{ s.threshold.version }}</b></div>
    </div>
   </template>
   <div class="muted" style="margin-top:10px">收到時間 {{ tm(p.scheduleAt) }}・設定版本 {{ s.config_version }}</div>
  </template>
 </div>
</template>
<script>
export default {
 data() { return { now: Date.now(), src: { SIMULATION: '模擬', 'FIELD+CWA': '田區＋氣象署', FIELD: '田區計算', CWA: '氣象署', NONE: '無' } } },
 mounted() { this.timer = setInterval(() => { this.now = Date.now() }, 30000) },
 unmounted() { clearInterval(this.timer) },
 computed: {
  p() { return (this.msg && this.msg.payload) || {} },
  s() { return this.p.schedule || null },
  L() { return this.p.light || {} },
  low() { return this.s.threshold.direction === 'BRIGHTER_LOW' },
  t() { return this.p.telemetry || null },
  cal() { return (this.s && this.s.calibration) || {} },
  expired() { return this.s && Date.parse(this.s.valid_until) < this.now }
 },
 methods: {
  flip(v) { return this.s.threshold.valid_min + this.s.threshold.valid_max - v },
  hm(x) { return x ? x.slice(11, 16) : '—' },
  dt(x) { return x ? x.slice(5, 10).replace('-', '/') + ' ' + x.slice(11, 16) : '—' },
  tm(x) { return x ? new Date(x).toLocaleTimeString('zh-TW', { hour12: false }) : '' }
 }
}
</script>
<style>
.gx .head { display:flex; flex-wrap:wrap; gap:10px; }
.gx .kv { background:var(--gx-tile); border-radius:12px; padding:10px 14px; display:flex; flex-direction:column; gap:2px; min-width:140px; }
.gx .kv b { font-size:17px; }
.gx .kv .chip { align-self:flex-start; }
.gx .sub { font-weight:600; margin:16px 0 6px; }
</style>"""

# ---------------------------------------------------------------- 設備診斷
DIAG = r"""<template>
 <div class="gx">
  <div class="note" v-if="sim" style="margin-bottom:8px"><v-icon icon="mdi-flask-outline" size="18"/>
   <span>裝置是 C 的模擬裝置，這裡的「正常」不代表實體硬體已通過測試。</span></div>
  <div v-for="r in rows" :key="r.k" class="row">
   <span class="ico"><v-icon :icon="r.icon" size="20"/></span>
   <div class="main"><b>{{ r.k }}</b><span class="muted">{{ r.d }}</span></div>
   <span class="chip" :class="'s-' + r.c"><v-icon :icon="ic[r.c]" size="14"/>{{ r.s }}</span>
  </div>
  <div class="muted" style="margin-top:8px">平台啟動於 {{ tm(p.started) }}</div>
 </div>
</template>
<script>
export default {
 data() { return { now: Date.now(), ic: { ok: 'mdi-check-circle', pending: 'mdi-timer-sand', warn: 'mdi-alert', error: 'mdi-alert-octagon', unknown: 'mdi-help-circle-outline', idle: 'mdi-circle-small' } } },
 mounted() { this.timer = setInterval(() => { this.now = Date.now() }, 1000) },
 unmounted() { clearInterval(this.timer) },
 computed: {
  p() { return (this.msg && this.msg.payload) || {} },
  sim() { return !!this.p.telemetry && this.p.telemetry.data_source === 'simulation' },
  rows() {
   const p = this.p, n = p.nodes || {}, st = p.status, t = p.telemetry, k = p.counts || {}
   const node = (x, name) => {
    if (!x) return { c: 'unknown', s: '未知', d: name + '尚未回報狀態' }
    const c = { green: 'ok', yellow: 'pending', red: 'error', grey: 'unknown', blue: 'pending' }[x.fill] || 'unknown'
    let s = x.text || ''
    if (/disconnected/.test(s)) s = '已中斷'; else if (/connecting/.test(s)) s = '連線中'; else if (/connected/.test(s)) s = '已連線'
    else if (/running/.test(s)) s = '執行中'; else if (/stopped/.test(s)) s = '已停止'; else if (/error/.test(s)) s = '錯誤'
    return { c, s: s || '未知', d: name + '・' + (x.inferred ? '依最近寫入推斷，' + this.ago(x.t) : this.ago(x.t) + '更新') }
   }
   const mq = node(n.mqtt, 'MQTT 訂閱 __ROOT__#')
   const ing = node(n.ingest, '驗證與寫入 SQLite（ingest.py）')
   let dev
   if (!st && !t) dev = { c: 'unknown', s: '尚無資料', d: '尚未收到 status 或 telemetry' }
   else if (st && st.online === false) dev = { c: 'error', s: '離線', d: '裝置回報離線' + (st.error ? '・' + st.error : '') }
   else dev = { c: 'ok', s: '上線', d: '開機 ' + (st ? st.boot_id : t.boot_id) + (st ? '・運行 ' + Math.round(st.uptime_ms / 60000) + ' 分' : '') + '・最後訊息 ' + this.ago(p.received) }
   const stored = Object.values(k).reduce((a, b) => a + b, 0)
   const db = { c: stored ? 'ok' : 'unknown', s: stored ? '寫入中' : '尚無寫入', d: '新寫入 ' + stored + ' 筆・重送略過 ' + (p.dupes || 0) + ' 筆' }
   const rj = p.rejects || 0
   const rej = { c: rj ? 'warn' : 'ok', s: rj ? rj + ' 筆' : '無', d: rj ? '最近原因：' + p.lastReject.reason + '（' + this.ago(p.lastReject.t) + '）' : '格式或語意不符的訊息會被拒收並記錄' }
   const nt = p.notify || {}
   const ntf = !nt.count ? { c: 'unknown', s: '尚無事件', d: '入庫成功的事件會交給 D 的通知子流程（目前只模擬，不送 LINE）' }
    : { c: 'idle', s: nt.last.status === 'MOCK_ONLY' ? '僅模擬' : nt.last.status, d: '已交 ' + nt.count + ' 筆・最近 ' + nt.last.event_id + ' ' + nt.last.phase + '（' + this.ago(nt.last.t) + '）' }
   const gk = Object.keys(p.gaps || {})
   const hm = x => new Date(x).toLocaleTimeString('zh-TW', { hour12: false })
   const gap = !gk.length ? { c: 'ok', s: '未發生', d: '本次開機尚未回報 OUTBOX_GAP 或 RECONCILE' }
    : { c: 'warn', s: '本次開機曾發生', d: gk.map(x => x + ' 首次 ' + hm(p.gaps[x].first) + '（seq ' + p.gaps[x].firstSeq + '）、最近 ' + hm(p.gaps[x].last)).join('；') + '。是曾發生的紀錄，不代表目前仍在缺；換代後清除' }
   const clk = !t ? { c: 'unknown', s: '未知', d: '尚無遙測' } : t.time_valid ? { c: 'ok', s: '有效', d: '來源 ' + t.time_source } : { c: 'error', s: '無效', d: '裝置時間不可信' }
   return [
    { k: 'MQTT Broker', icon: 'mdi-access-point-network', ...mq },
    { k: '入庫程式', icon: 'mdi-database-arrow-down-outline', ...ing },
    { k: 'ESP32 裝置', icon: 'mdi-chip', ...dev },
    { k: '資料庫寫入', icon: 'mdi-database-outline', ...db },
    { k: '拒收訊息', icon: 'mdi-shield-alert-outline', ...rej },
    { k: '資料缺口（本次開機）', icon: 'mdi-database-alert-outline', ...gap },
    { k: '通知子流程（D）', icon: 'mdi-bell-outline', ...ntf },
    { k: '裝置時鐘', icon: 'mdi-clock-outline', ...clk }
   ]
  }
 },
 methods: {
  tm(x) { return x ? new Date(x).toLocaleString('zh-TW', { hour12: false }) : '未知' },
  ago(x) { if (!x) return '未知'; const s = Math.max(0, Math.round((this.now - x) / 1000)); return s < 60 ? s + ' 秒前' : Math.round(s / 60) + ' 分前' }
 }
}
</script>"""

# ---------------------------------------------------------------- 平台狀態
STATE = r"""// 依入庫結果更新共用狀態；所有頁面卡片共用。
// 可信 boot 只來自 ingest.py 的設定宣告（control=boot），不從來訊認領；換代時清空即時狀態、舊命令不再接受 ACK。
// 即時狀態以裝置 seq 遞增更新，舊 seq 只歸檔紀錄；命令的 ACK、裝置動作、光學確認分開判定，終態不可逆。
const now = Date.now();
const OPT_WAIT_MS = 180000, ACK_WAIT_MS = 30000;
const fresh = () => ({ mode: null, lamp_command: null, lamp_feedback: null, fbAt: null, seq: -1, cmd: null });
const p = context.get('p') || { started: now, telemetry: null, status: null, snapshot: null, schedule: null, scheduleAt: null, received: null,
    ctl: fresh(), cmds: [], log: [], counts: {}, dupes: 0, rejects: 0, lastReject: null, nodes: {} };
p.notify = p.notify || { count: 0, last: null, stored: 0 };
p.archived = p.archived || 0;
p.events = p.events || [];
p.statusSeq = p.statusSeq ?? -1;
// 本次開機曾回報的資料缺口：裝置 status.error 一次只放一個值（LOCKED 優先），平台自己記住首次與最近一次，換代才清除
p.gaps = p.gaps || {};
const GAP_TXT = { OUTBOX_GAP: '待送佇列溢出，部分事件或 ACK 未送達', RECONCILE: '有未結案事件缺可信起訖，待對帳' };
const c = p.ctl;
const ACK_END = ['REJECTED', 'FAILED', 'APPLIED', 'TIMEOUT', 'NO_DEVICE', 'BOOT_CHANGED'];
const log = (cat, cls, text) => { p.log.unshift({ t: now, cat, cls, text }); if (p.log.length > 50) p.log.length = 50; };
const archive = text => { p.archived++; log('data', 'idle', '歸檔：' + text); };
if (msg.payload && typeof msg.payload.ok === 'boolean' && !p.nodes.ingest) p.nodes.ingest = { fill: 'green', text: 'running', t: now, inferred: true };
if (msg.payload && typeof msg.payload.ok === 'boolean' && p.nodes.ingest && p.nodes.ingest.inferred) p.nodes.ingest.t = now;
const lampTxt = x => ({ ON: '亮', OFF: '滅', UNKNOWN: '未知', PENDING: '確認中' }[x] || '未知');
const stTxt = x => { const k = String(x || '').replace(/^node-red:common\.status\./, ''); return { connected: '已連線', disconnected: '已中斷', connecting: '連線中', running: '執行中', stopped: '已停止', error: '錯誤' }[k] || k; };
const opTxt = { ON: '手動開燈', OFF: '手動關燈', AUTO: '返回自動' };
const ackTxt = { ACCEPTED: '已受理', APPLIED: '已執行', REJECTED: '被拒絕', FAILED: '執行失敗' };
const REASON = __REASON__;
const TRIGGER = __TRIGGER__;
const reasonTxt = x => !x ? '' : REASON[x] ? REASON[x] + '（' + x + '）' : x;
// 相對亮度：以排程門檻的有效範圍換算；BRIGHTER_LOW（越亮讀值越低）先以上下限之和減讀值，與裝置算法相同
function light() {
    const t = p.telemetry, s = p.schedule, h = s && s.threshold, L = { pct: null, on: null, off: null, why: '' };
    const span = h && h.unit === 'ADC' ? h.valid_max - h.valid_min : 0;
    const pc = v => Math.round((v - h.valid_min) / span * 100);
    if (span > 0) { L.on = pc(h.on_below); L.off = pc(h.off_above); }
    if (!t) L.why = '尚無讀值';
    else if (t.ambient_health !== 'VALID') L.why = '感測器狀態不是有效';
    else if (t.ambient_raw === null || t.ambient_raw === undefined) L.why = '尚無讀值';
    else if (!(span > 0)) L.why = '尚未收到可用的排程門檻';
    else if (s.config_version !== t.config_version) L.why = '門檻版本與裝置不同';
    else if (t.ambient_raw < h.valid_min || t.ambient_raw > h.valid_max) L.why = '讀值超出有效範圍';
    else L.pct = pc(h.direction === 'BRIGHTER_LOW' ? h.valid_min + h.valid_max - t.ambient_raw : t.ambient_raw);
    return L;
}
// 開燈按鈕提示：只供畫面提早說明，最後仍由裝置判斷；關燈與返回自動不受影響
function onBlock() {
    const t = p.telemetry;
    if (!p.status || p.status.online !== true) return '裝置離線或尚未上線';
    if (!t) return '';
    if (t.control_strategy === 'BLOCKED') return REASON.SAFETY_LOCK;
    if (t.ambient_health !== 'VALID') return REASON.AMBIENT_FAULT;
    if (c.mode === 'MANUAL' && c.lamp_command === 'OFF') return REASON.MANUAL_OFF_ACTIVE;
    return '';
}
// 手動剩餘時間只取自己送出且已受理的最近命令；裝置回到自動、換代或到期就不顯示
function lease() {
    const x = p.cmds.find(y => ['ACCEPTED', 'APPLIED'].includes(y.stage));
    return x && x.lease_until > now && c.mode === 'MANUAL' && p.boot && x.target_boot === p.boot.device ? x.lease_until : null;
}
function done() {
    p.light = light(); c.onBlock = onBlock(); c.lease = lease();
    context.set('p', p);
    return { payload: p };
}
const target = cmd => ({ ON: 'ON', OFF: 'OFF' }[cmd.operation] || null);

// 結果判定：ACK 失敗即失敗；返回自動只看 ACK；開關燈須有光學確認（事件 CONFIRMED 或 ACK 之後的新鮮遙測）
function judge(cmd) {
    if (['REJECTED', 'FAILED', 'TIMEOUT', 'NO_DEVICE', 'BOOT_CHANGED'].includes(cmd.stage)) cmd.result = 'FAIL';
    else if (!['ACCEPTED', 'APPLIED'].includes(cmd.stage)) cmd.result = 'PENDING';
    else if (!target(cmd)) cmd.result = 'OK';
    else cmd.result = { OK: 'OK', FAIL: 'FAIL', TIMEOUT: 'UNCONFIRMED' }[cmd.optical.state] || 'PENDING';
}
// 裝置最新回報（模式、動作、光學回饋）：只接受同一開機且 seq 較新的訊息
function live(m, withFeedback) {
    if (m.seq <= c.seq) return false;
    c.seq = m.seq; c.mode = m.mode; c.lamp_command = m.lamp_command;
    if (withFeedback) { c.lamp_feedback = m.lamp_feedback; c.fbAt = now; }
    return true;
}
function setBoot(r) {
    const old = p.boot;
    p.boot = { device: r.device_boot, host: r.host_boot, t: now };
    global.set('host_boot', r.host_boot);
    if (old && old.device === r.device_boot && old.host === r.host_boot) return;
    // 換代：舊即時狀態全部作廢，進行中的命令判為裝置換代，之後的舊 ACK 由 ingest 以 boot 拒收
    p.telemetry = null; p.status = null; p.snapshot = null; p.statusSeq = -1; p.gaps = {};
    Object.assign(c, fresh());
    for (const x of p.cmds) {
        if (x.result !== 'PENDING') continue;
        if (!ACK_END.includes(x.stage)) x.stage = 'BOOT_CHANGED';
        if (x.optical.state === 'WAIT') x.optical.state = 'NA';
        judge(x);
        if (x.result === 'PENDING') { x.stage = 'BOOT_CHANGED'; judge(x); }   // 已受理但未確認者也一併作廢
    }
    global.set('device_boot', null);
    log('system', 'warn', '採用可信開機設定：裝置 ' + r.device_boot + '／主機 ' + r.host_boot + (old ? '（換代，清除舊即時狀態）' : ''));
}

if (msg.status) {                                   // 節點狀態（MQTT 連線、入庫程式）
    const key = msg.status.source.id === 'c100000000000002' ? 'mqtt' : 'ingest';
    const prev = p.nodes[key];
    p.nodes[key] = { fill: msg.status.fill, text: msg.status.text, t: now };
    if (!prev || prev.text !== msg.status.text) {
        const bad = msg.status.fill === 'red';
        log('system', bad ? 'error' : (msg.status.fill === 'green' ? 'ok' : 'pending'), (key === 'mqtt' ? 'MQTT 連線：' : '入庫程式：') + stTxt(msg.status.text));
    }
} else if (msg.topic === 'ui/command') {
    const cmd = Object.assign({ sent: now, ack: null, action: null, optical: { state: 'WAIT' }, result: 'PENDING' }, msg.payload);
    if (!target(cmd)) cmd.optical.state = 'NA';
    judge(cmd);
    c.cmd = cmd;
    p.cmds.unshift(cmd); if (p.cmds.length > 10) p.cmds.length = 10;
    if (cmd.stage === 'NO_DEVICE') log('control', 'error', opTxt[cmd.operation] + '：裝置未上線或尚無可信開機設定，沒有送出');
    else log('control', 'pending', '送出命令：' + opTxt[cmd.operation] + '（' + cmd.command_id + '）');
} else if (msg.topic === 'notify/result') {           // D 通知子流程回傳（目前只模擬，不送 LINE）
    const r = msg.payload || {};
    p.notify.count++; p.notify.last = { t: now, status: r.status, outcome: r.outcome, event_id: r.event_id, phase: r.phase, level: r.level, retry_key: r.retry_key };
    log('system', 'idle', '通知（' + (r.status === 'MOCK_ONLY' ? '僅模擬' : r.status) + (r.outcome ? '・' + r.outcome : '') + '）：' + r.event_id + ' ' + r.phase);
} else if (msg.topic === 'tick') {
    let changed = false;
    for (const x of p.cmds) {
        if (x.stage === 'SENT' && now - x.sent > ACK_WAIT_MS) {
            x.stage = 'TIMEOUT'; changed = true;
            log('control', 'error', opTxt[x.operation] + ' 逾時：30 秒沒有 ACK，不自動反向操作');
        } else if (x.result === 'PENDING' && x.optical.state === 'WAIT' && x.ack && now - x.ack.at > OPT_WAIT_MS) {
            x.optical.state = 'TIMEOUT'; changed = true;
            log('control', 'warn', opTxt[x.operation] + '：已受理但 180 秒內沒有光學確認');
        } else continue;
        judge(x);
    }
    if (!changed) return null;
} else if (msg.payload && msg.payload.control === 'boot') {
    setBoot(msg.payload);
} else if (msg.payload && msg.payload.control === 'notify') {
    p.notify.stored++;
    context.set('p', p);
    return null;
} else if (msg.payload && msg.payload.ok === false) {   // 拒收
    const RS = { boot: '開機識別不符', coverage: '排程天數不足', delta: '日落差異過大', duplicate: '重複訊息', expired: '時間已過期',
        gap: '排程日期不連續', lease: '手動租期不合法', old_schedule: '排程版本較舊', recovery: '事件恢復順序錯誤', size: '訊息過大',
        stale: '訊息過舊', start: '事件開始資料錯誤', timezone: '時區不符', route: '主題與內容不符', conflict: '同序號內容不同',
        envelope: '封包格式錯誤', revision: '事件版本倒退', seq: '序號倒退', retained: '保留或旗標未知的事件／命令',
        feedback: '燈具確認與回饋矛盾', seq_range: '序號超出範圍', boot_file: '可信開機設定不可用', notify: '通知結果格式錯誤' };
    const code = String(msg.payload.reason || '未知'), base = code.split(':')[0];
    const zh = base === 'schema' ? '格式不符' : (RS[base] || '未分類');
    p.rejects++; p.lastReject = { t: now, reason: zh + '（' + code + '）', topic: msg.payload.topic || '' };
    log('data', 'warn', '拒收訊息：' + p.lastReject.reason + (p.lastReject.topic ? '（' + p.lastReject.topic.split('/').pop() + '）' : ''));
} else {
    const r = msg.payload, m = r.message;
    if (!m) return null;
    if (p.boot && m.kind !== 'command' && m.kind !== 'schedule' && m.boot_id !== p.boot.device) { archive('非目前開機的 ' + m.kind + '（' + m.boot_id + '）'); return done(); }
    if (r.stored === false && !(r.kind === 'status' && r.retained === false)) { p.dupes++; context.set('p', p); return null; }   // QoS1 重送
    if (r.stored !== false) p.counts[r.kind] = (p.counts[r.kind] || 0) + 1;
    if (r.kind === 'telemetry') {
        const old = p.telemetry;
        if (!live(m, true)) { archive('舊遙測 seq ' + m.seq); return done(); }
        p.telemetry = m; p.received = now;
        // 光學確認：ACK 之後的新鮮遙測，命令與回饋都等於目標才算
        for (const x of p.cmds) {
            const want = target(x);
            if (want && x.optical.state === 'WAIT' && x.ack && ['ACCEPTED', 'APPLIED'].includes(x.stage) && m.seq > x.ack.seq
                && x.target_boot === m.boot_id && m.lamp_command === want && m.lamp_feedback === want) {
                x.optical = { state: 'OK', fb: m.lamp_feedback, src: '遙測 seq ' + m.seq, at: now }; judge(x);
                log('control', 'ok', opTxt[x.operation] + '：燈旁回饋確認' + lampTxt(want));
            }
        }
        if (old && old.control_strategy !== m.control_strategy) log('device', m.control_strategy === 'BLOCKED' ? 'error' : (['HOLD', 'S0'].includes(m.control_strategy) ? 'warn' : 'ok'), '控制策略：' + old.control_strategy + ' → ' + m.control_strategy);
        if (old && old.lamp_feedback !== m.lamp_feedback) log('device', 'idle', '燈旁回饋：' + lampTxt(old.lamp_feedback) + ' → ' + lampTxt(m.lamp_feedback));
        if (old && old.ambient_health !== m.ambient_health) log('data', m.ambient_health === 'VALID' ? 'ok' : 'warn', '環境光：' + old.ambient_health + ' → ' + m.ambient_health);
    } else if (r.kind === 'status') {
        if (r.retained !== false) {            // 保留或旗標未知：只當歷史快照，不改上線狀態
            p.snapshot = m;
            log('device', 'idle', '收到保留的狀態快照（seq ' + m.seq + '），不視為目前上線');
        } else if (m.seq <= p.statusSeq) {
            archive('舊狀態 seq ' + m.seq);
        } else {
            const old = p.status;
            p.status = m; p.statusSeq = m.seq; p.received = now;
            if (GAP_TXT[m.error]) {
                const g = p.gaps[m.error];
                if (!g) log('device', 'warn', '本次開機曾發生資料缺口：' + m.error + '（' + GAP_TXT[m.error] + '，seq ' + m.seq + '）');
                p.gaps[m.error] = { first: g ? g.first : now, firstSeq: g ? g.firstSeq : m.seq, last: now, lastSeq: m.seq, boot: m.boot_id };
            }
            global.set('device_boot', m.online ? m.boot_id : null);
            if (!old || old.online !== m.online || old.boot_id !== m.boot_id) log('device', m.online ? 'ok' : 'error', m.online ? '裝置上線（開機 ' + m.boot_id + '）' : '裝置離線');
        }
    } else if (r.kind === 'ack') {
        const x = p.cmds.find(y => y.command_id === m.command_id);
        live(m, false);
        if (!x) { archive('找不到原命令的 ACK ' + m.command_id); return done(); }
        if (x.target_boot !== m.boot_id) archive('開機不符的 ACK ' + m.command_id);
        else if (ACK_END.includes(x.stage)) archive('已結束命令的 ACK ' + m.result + '（' + m.command_id + '，維持 ' + x.stage + '）');
        else if (x.ack && m.seq <= x.ack.seq) archive('較舊的 ACK ' + m.result + ' seq ' + m.seq);
        else {
            x.stage = m.result; x.reason = m.reason; x.reasonText = reasonTxt(m.reason);
            x.ack = { result: m.result, reason: m.reason, seq: m.seq, at: now };
            x.action = { lamp_command: m.lamp_command, mode: m.mode };
            if (m.result === 'REJECTED' || m.result === 'FAILED') x.optical.state = x.optical.state === 'WAIT' ? 'NA' : x.optical.state;
            judge(x);
            log('control', { APPLIED: 'ok', ACCEPTED: 'pending' }[m.result] || 'error', 'ACK ' + (ackTxt[m.result] || m.result) + '：' + opTxt[x.operation] + (m.reason ? '：' + reasonTxt(m.reason) : ''));
        }
    } else if (r.kind === 'event') {
        live(m, true);
        // 觸發原因只取第 1 版；後續版本的 decision_reason 會變成光學結果
        let e = p.events.find(y => y.event_id === m.event_id && y.boot === m.boot_id);
        if (!e) {
            e = { event_id: m.event_id, boot: m.boot_id, t: now, type: m.event_type, trigger: null, command_id: null, revision: 0 };
            p.events.unshift(e); if (p.events.length > 30) p.events.length = 30;
        }
        if (m.revision === 1) e.trigger = TRIGGER[m.decision_reason] || m.decision_reason;
        if (m.revision > e.revision) Object.assign(e, { revision: m.revision, phase: m.phase, last: now });
        e.command_id = e.command_id || m.command_id;
        const sev = String(m.severity || '').toUpperCase();
        log('device', /CRIT|ERR|HIGH/.test(sev) ? 'error' : (/WARN|MED/.test(sev) ? 'warn' : 'ok'), '事件 ' + m.event_type + '（' + m.phase + '）' + '・觸發：' + (e.trigger || '未知'));
        const x = m.command_id && p.cmds.find(y => y.command_id === m.command_id);
        if (x && (m.event_type === 'LAMP_ON' || m.event_type === 'LAMP_OFF') && x.target_boot === m.boot_id) {
            if (['OK', 'FAIL'].includes(x.optical.state)) archive('已判定命令的光學事件 ' + m.phase);
            else if (m.phase === 'CONFIRMED') { x.optical = { state: 'OK', fb: m.lamp_feedback, src: '事件 ' + m.event_id + ' #' + m.revision, at: now }; judge(x); }
            else if (m.phase === 'FAILED') { x.optical = { state: 'FAIL', fb: m.lamp_feedback, src: '事件 ' + m.event_id + ' #' + m.revision, at: now }; judge(x); }
        }
    } else if (r.kind === 'schedule') {
        p.schedule = m; p.scheduleAt = now;
        log('data', 'ok', '收到日落排程 v' + m.schedule_version + '（' + m.source + '）');
    } else if (r.kind !== 'command') return null;
}
return done();"""

STATE = (STATE.replace("__REASON__", json.dumps(REASONS["ack"], ensure_ascii=False))
         .replace("__TRIGGER__", json.dumps(REASONS["trigger"], ensure_ascii=False)))

# ---------------------------------------------------------------- 歷史頁：燈具事件與手動操作
EVENTS = r"""<template>
 <div class="gx">
  <div v-if="!rows.length" class="empty-state"><v-icon icon="mdi-lightbulb-on-outline" size="28"/><b>尚無燈具事件或手動操作</b>開關燈、感測異常與手動命令會列在這裡。</div>
  <div v-else class="scroll"><table class="t">
   <thead><tr><th>時間</th><th>項目</th><th>觸發原因</th><th>結果</th><th>命令</th></tr></thead>
   <tbody><tr v-for="r in rows" :key="r.id">
    <td class="num">{{ tm(r.t) }}</td><td>{{ r.name }}<div class="muted">{{ r.kind }}</div></td><td>{{ r.trigger }}</td>
    <td><span class="chip" :class="'s-' + r.cls">{{ r.state }}</span><div class="muted" v-if="r.note">{{ r.note }}</div></td>
    <td class="muted">{{ r.cmd || '—' }}</td>
   </tr></tbody></table></div>
  <div class="muted" style="margin-top:8px">平台這次啟動後最近 30 個事件與 10 個命令。燈原本就亮時按開燈（或原本就滅時按關燈），裝置不會產生燈具事件，只有命令紀錄。</div>
 </div>
</template>
<script>
export default {
 computed: {
  p() { return (this.msg && this.msg.payload) || {} },
  rows() {
   const N = { LAMP_ON: '開燈', LAMP_OFF: '關燈', LAMP_FAULT: '燈具異常', AMBIENT_FAULT: '環境光異常', TIME_FAULT: '時間異常', OFFLINE: '連線中斷', CWA_FAULT: '氣象署資料異常', SCHEDULE_FAULT: '排程異常' }
   const H = { REQUESTED: ['pending', '已要求'], CONFIRMED: ['ok', '光學已確認'], DEGRADED: ['warn', '異常中'], RECOVERED: ['ok', '已恢復'], FAILED: ['error', '失敗'] }
   const A = { SENT: ['pending', '等待回應'], ACCEPTED: ['pending', '已受理'], APPLIED: ['ok', '已執行'], REJECTED: ['error', '被拒絕'], FAILED: ['error', '執行失敗'], TIMEOUT: ['error', '逾時'], NO_DEVICE: ['error', '未送出'], BOOT_CHANGED: ['error', '裝置已換代'] }
   const ev = this.p.events || []
   const a = ev.map(e => { const h = H[e.phase] || ['unknown', e.phase]
    return { id: 'e' + e.boot + e.event_id, t: e.t, name: N[e.type] || e.type, kind: '事件', trigger: e.trigger || '未知（未收到第 1 版）', cls: h[0], state: h[1], note: '', cmd: e.command_id } })
   const b = (this.p.cmds || []).map(m => { const h = A[m.stage] || ['unknown', m.stage], linked = ev.some(e => e.command_id === m.command_id)
    return { id: 'c' + m.command_id, t: m.sent, name: { ON: '手動開燈', OFF: '手動關燈', AUTO: '返回自動' }[m.operation], kind: '命令', trigger: '手動', cls: h[0], state: h[1],
     note: m.stage === 'REJECTED' || m.stage === 'FAILED' ? m.reasonText : (m.stage === 'APPLIED' && m.operation !== 'AUTO' && !linked ? '沒有收到對應的燈具事件' : ''), cmd: m.command_id } })
   return a.concat(b).sort((x, y) => y.t - x.t)
  }
 },
 methods: { tm(x) { return new Date(x).toLocaleTimeString('zh-TW', { hour12: false }) } }
}
</script>"""

# ---------------------------------------------------------------- C 模擬裝置（只發 guava/sim/，非實測）
SIM_DEVICE = r"""// 模擬裝置：無硬體時展示用，只發布 guava/sim/esp01/*，非實測。
// 情境由本分頁的「情境」按鈕切換；拒絕原因與返回自動的行為照 D 的第二階段文件，光照數值為假設。
const ON_S = __ON_S__, OFF_S = __OFF_S__, DARK_MS = 20000;
const now = Date.now();
const iso = d => new Date(d + 8 * 3600e3).toISOString().replace(/\.\d{3}Z$/, '+08:00');
const s = context.get('s') || { mode: 'AUTO', lamp: 'ON', fb: 'ON', scene: 'night', why: 'DARK_CONFIRMED', seq: 0, boot: now, darkAt: 0, lease: 0, amb: null };
context.set('s', s);
const base = () => { s.seq = Math.max(Date.now(), s.seq + 1);
    return { schema_version: '1.1', device_id: 'esp01', site_id: 'sim-site', data_source: 'simulation',
        boot_id: 'sim-01', seq: s.seq, timestamp: iso(Date.now()), time_valid: true }; };
const pub = (kind, m) => node.send({ topic: 'guava/sim/esp01/' + kind, payload: JSON.stringify(m), qos: kind === 'telemetry' ? 0 : 1, retain: kind === 'status' });
const strategy = () => s.scene === 'locked' ? 'BLOCKED' : s.mode === 'MANUAL' ? 'MANUAL' : s.scene === 'fault' ? 'S0' : 'NORMAL';
const state = () => ({ ambient_health: s.scene === 'fault' ? 'MISSING' : 'VALID', control_strategy: strategy(), decision_reason: s.why,
    schedule_valid: true, candidate_s1: null, candidate_s2: null, lamp_command: s.lamp, lamp_feedback: s.fb, mode: s.mode,
    config_version: 'sim-c1', schedule_version: 3, normal_source: 'FIELD', calibration_source: 'CWA' });
const event = (e, revision, phase, severity, why, extra) => pub('event', Object.assign(base(), state(), { event_id: e.id, revision, phase,
    event_type: e.type, severity, decision_reason: why, started_at: e.at, recovered_at: null, action: e.action, basis: 'SIMULATION',
    limitations: 'SIMULATED_DEVICE', command_id: e.cmd || null, notification_status: 'UNSENT', kind: 'event' }, extra || {}));
const open = (type, action, cmd) => ({ id: 'esp01-sim-01-' + (++s.seq), type, action, cmd, at: iso(Date.now()) });
function lamp(want, why, cmd) {
    s.why = why;
    if (s.lamp === want) return;                    // 燈況沒變就沒有燈具事件，與 D 裝置相同
    s.lamp = want; s.fb = 'PENDING';
    const e = open('LAMP_' + want, 'GREEN_' + want, cmd);
    event(e, 1, 'REQUESTED', 'INFO', why);
    setTimeout(() => {
        if (s.lamp !== want) return event(e, 2, 'FAILED', 'WARNING', 'SUPERSEDED');
        s.fb = want; event(e, 2, 'CONFIRMED', 'INFO', 'OPTICAL_MATCH'); }, 1000);
}
function endManual() { s.mode = 'AUTO'; s.lease = 0; s.darkAt = Date.now() + DARK_MS; lamp('OFF', 'MANUAL_ENDED'); }
function auto() {
    if (s.mode === 'MANUAL' && Date.now() >= s.lease) endManual();
    if (s.mode === 'MANUAL') return;
    if (s.scene === 'locked') lamp('OFF', 'GUARD_LOCK_RESTORED');
    else if (s.scene === 'day') lamp('OFF', 'BRIGHT_CONFIRMED');
    else if (s.scene === 'fault') lamp('ON', 'CWA_S0');
    else if (Date.now() >= s.darkAt) lamp('ON', 'DARK_CONFIRMED');
}
function telemetry() {
    pub('telemetry', Object.assign(base(), state(), { uptime_ms: Date.now() - s.boot, firmware_version: 'sim-fw',
        ambient_raw: s.scene === 'fault' ? null : (s.scene === 'day' ? 3200 : 500) + Math.round(Math.random() * 100), ambient_lux: null, ambient_lux_estimated: null,
        lux_model_version: null, lux_reference_type: null, lux_estimate_valid: false, ambient_sensor_ok: s.scene !== 'fault',
        lamp_sensor_raw: s.lamp === 'ON' ? 2800 : 300, lamp_sensor_role: 'LAMP_FEEDBACK', ambient_aux_valid: false,
        soil_raw: 1750, soil_relative_pct: null, temperature_c: 26, humidity_pct: 78,
        channel_age_ms: { ambient: 0, lamp: 0, soil: 10, dht: 500 }, channel_health: { lamp: 'VALID', soil: 'VALID', dht: 'VALID' },
        time_source: 'NTP', kind: 'telemetry' }));
}
if (msg.topic === 'tick') { auto(); telemetry(); }
else if (msg.topic === 'online') {
    pub('status', Object.assign(base(), { online: true, uptime_ms: now - s.boot, time_source: 'NTP', schedule_version: 3,
        schedule_valid: true, active_event_ids: [], error: null, kind: 'status' }));
} else if (msg.topic === 'scene') {
    if (!['night', 'day', 'fault', 'locked', 'disabled'].includes(msg.payload)) return null;
    if (s.mode === 'MANUAL') endManual();
    s.scene = msg.payload; s.darkAt = Date.now() + DARK_MS;
    if (s.scene !== 'fault') auto();                 // 先切換燈況，再結束感測異常
    if (s.scene === 'fault' && !s.amb) { s.amb = open('AMBIENT_FAULT', 'S0'); event(s.amb, 1, 'DEGRADED', 'WARNING', 'AMBIENT_UNAVAILABLE'); }
    else if (s.scene !== 'fault' && s.amb) { event(s.amb, 2, 'RECOVERED', 'RECOVERY', 'CLEARED', { recovered_at: iso(Date.now()) }); s.amb = null; }
    auto();
    if (s.scene === 'locked') event(open('LAMP_FAULT', 'LOCKED'), 1, 'FAILED', 'CRITICAL', 'GUARD_LOCK_RESTORED');
    telemetry();
} else {
    let c; try { c = JSON.parse(msg.payload); } catch (e) { return null; }
    if (c.kind !== 'command') return null;
    const ack = (result, reason) => pub('ack', Object.assign(base(), { command_id: c.command_id, result, reason,
        mode: s.mode, lamp_command: s.lamp, lamp_feedback: s.fb, kind: 'ack' }));
    const op = c.operation, len = c.lease_until ? Date.parse(c.lease_until) - Date.parse(c.timestamp) : 0;
    const no = c.target_boot_id !== 'sim-01' ? 'WRONG_BOOT' : s.scene === 'locked' ? 'SAFETY_LOCK'
        : op === 'OFF' ? (len > OFF_S * 1000 ? 'LEASE_LIMIT' : '') : op !== 'ON' ? ''
        : s.scene === 'disabled' ? 'MANUAL_DISABLED' : s.scene === 'fault' ? 'AMBIENT_FAULT' : s.scene === 'day' ? 'NOT_NIGHT'
        : s.mode === 'MANUAL' && s.lamp === 'OFF' ? 'MANUAL_OFF_ACTIVE' : len > ON_S * 1000 ? 'LEASE_LIMIT' : '';
    if (no) { ack('REJECTED', no); return null; }
    ack('ACCEPTED', 'CORE_ACCEPTED');
    setTimeout(() => {
        if (op === 'AUTO') { if (s.mode === 'MANUAL') endManual(); }
        else { s.mode = 'MANUAL'; s.lease = Date.parse(c.lease_until); lamp(op, 'MANUAL', c.command_id); }
        ack('APPLIED', 'TARGET_SET');
    }, 1500);
}
return null;""".replace("__ON_S__", str(ON_S)).replace("__OFF_S__", str(OFF_S))
# 模擬排程：門檻沿用契約範例，日期改成今天前後三日，讓模擬站也能換算相對亮度；不保留（retain false）
SIM_SCHEDULE = r"""const iso = d => new Date(d + 8 * 3600e3).toISOString().replace(/\.\d{3}Z$/, '+08:00');
const now = Math.floor(Date.now() / 1000) * 1000, day = n => iso(now + n * 86400e3).slice(0, 10);
const m = __SCHEDULE__;
m.seq = now; m.timestamp = m.updated_at = m.calibration.frozen_at = iso(now);
m.valid_until = day(2) + 'T00:00:00+08:00'; m.calibration.target_date = day(0);
m.days.forEach((d, i) => { d.date = day(i - 1); for (const k of ['calc_sunrise', 'calc_sunset', 'cwa_sunrise', 'cwa_sunset']) d[k] = d.date + d[k].slice(10); });
return { topic: 'guava/sim/esp01/schedule', payload: JSON.stringify(m), qos: 1, retain: false };""".replace("__SCHEDULE__", json.dumps(
    json.loads((Path(__file__).resolve().parents[2] / "contracts/v1/examples/valid/schedule.json").read_text(encoding="utf8")), ensure_ascii=False))

# ---------------------------------------------------------------- 節點組裝
BP = [{"name": "Default", "px": "0", "cols": "6"}, {"name": "Desktop", "px": "1024", "cols": "12"}]
PAGES = [  # id, name, path, icon, order
    (PAGE, "總覽", "/overview", "view-dashboard-outline", 1),
    (i2(50), "環境監控", "/monitor", "chart-line", 2),
    (i2(51), "燈具控制", "/control", "lightbulb-outline", 3),
    (i2(52), "日照排程", "/schedule", "weather-sunset", 4),
    (i2(53), "歷史紀錄", "/history", "history", 5),
    (i2(55), "節能估算", "/energy", "leaf", 6),
    (i2(54), "設備診斷", "/devices", "stethoscope", 7),
]
GROUPS = [  # id, page, name, width, order, showTitle
    (i2(6), PAGE, "系統狀態", 12, 1, False), (i2(4), PAGE, "環境感測", 6, 2, True), (i2(5), PAGE, "燈具控制", 6, 3, True),
    (i2(7), PAGE, "最近紀錄", 12, 4, True),
    (i2(60), i2(50), "即時感測", 7, 1, True), (i2(61), i2(50), "資料來源健康", 5, 2, True),
    (i2(62), i2(51), "綠光驅蛾燈", 7, 1, True), (i2(63), i2(51), "命令紀錄", 5, 2, True),
    (i2(64), i2(52), "日落排程與校正", 12, 1, True),
    (i2(67), i2(53), "資料庫查詢", 12, 1, True), (i2(69), i2(53), "燈具事件與手動操作", 12, 2, True),
    (i2(65), i2(53), "本次即時紀錄", 12, 3, True),
    (i2(66), i2(54), "系統元件", 12, 1, True),
    (i2(68), i2(55), "開燈時數與節能（T14）", 12, 1, True),
]
TEMPLATES = [  # id, group, name, format, wires
    (i2(24), i2(6), "系統狀態列", TOP, []), (i2(21), i2(4), "環境感測卡", MON, []), (i2(22), i2(5), "燈具控制卡", CTL, [CMD_ID]),
    (i2(25), i2(7), "最近紀錄卡", RECENT, []),
    (i2(70), i2(60), "即時感測（監控頁）", MON, []), (i2(71), i2(61), "來源健康", SRC, []),
    (i2(72), i2(62), "燈具控制（控制頁）", CTL, [CMD_ID]), (i2(73), i2(63), "命令紀錄", CMDS, []),
    (i2(74), i2(64), "日照排程卡", SCHED, []), (i2(75), i2(65), "歷史紀錄卡", HIST, []), (i2(76), i2(66), "設備診斷卡", DIAG, []),
    (i2(79), i2(69), "燈具事件卡", EVENTS, []),
]
STYLE_ID, THEMEW_ID, STATUS_ID = i2(80), i2(81), i2(90)
# 發布命令：c644b40 起 i2(41) 被查詢節點占用，原 MQTT 輸出節點遺失、命令沒有送出；改用 i2(47) 補回
PUB_ID = i2(47)
QUERY_ID, QPARAM_ID, QEXEC_ID, QRESULT_ID = i2(77), i2(41), i2(42), i2(43)
ENERGY_ID, EPARAM_ID, EEXEC_ID, ERESULT_ID = i2(78), i2(44), i2(45), i2(46)
EVT_ID, NOTIFY_INST, NRES_ID, D_SUBFLOW = "c100000000000010", "c100000000000011", "c100000000000012", "a124000000000003"
OWN = {p[0] for p in PAGES} | {g[0] for g in GROUPS} | {t[0] for t in TEMPLATES} | {STYLE_ID, THEMEW_ID, STATUS_ID, QUERY_ID, QPARAM_ID, QEXEC_ID, QRESULT_ID, ENERGY_ID, EPARAM_ID, EEXEC_ID, ERESULT_ID, EVT_ID, NOTIFY_INST, NRES_ID}
base_page = next(n for n in flows if n["id"] == PAGE)

flows = [n for n in flows if not (n["type"] == "ui-button" and n.get("z") == TAB2)]
flows = [n for n in flows if n["id"] not in OWN or n["id"] in (PAGE,)]
for n in flows:
    if n["id"] == BASE: n.update(navigationStyle="fixed")
    if n["id"] == THEME_NODE: n["colors"].update(primary="#1F4A3B", bgPage="#F4F5EF", groupOutline="#E3E5DC")
    if n["id"] == SPLIT_ID: n["wires"] = [["c100000000000006", STATE_ID, EVT_ID], ["c100000000000007", STATE_ID]]
    if n["id"] == STATE_ID: n.update(func=STATE, outputs=1, wires=[[t[0] for t in TEMPLATES]])
    if n["id"] == WRAP_ID: n["func"] = WRAP
    if n["id"] == DAEMON:
        n["args"] = ("node-red/storage/ingest.py --clock " + ARGS.clock + " --db " + ARGS.db
                     + (" --boot-file " + ARGS.boot_file if ARGS.boot_file else "")
                     + (" --source measured" if MEASURED else ""))
    if n["id"] == MQTT_IN:
        n.update(topic=ROOT + "#", name="訂閱實測裝置" if MEASURED else "訂閱模擬裝置")  # 名稱過長會超出編輯器畫布
    if n["id"] == TAB1 and (MEASURED or ROOT != "guava/sim/esp01/"):
        n["info"] = ("實測" if MEASURED else "模擬") + f" topic {ROOT}# → 契約驗證 → SQLite {ARGS.db}。Node-RED 只連本機 Broker。"
    if n["id"] == "c100000000000001" and MEASURED:
        n["name"] = "本機 Broker（實測）"
    if n["id"] == CMD_ID: n.update(func=MKCMD, wires=[[PUB_ID], [STATE_ID]])
    if n["id"] == "c300000000000000": n["disabled"] = bool(ARGS.no_sim_device)
    if n["id"] == "c300000000000000" and ARGS.no_sim_device: n["info"] = "與 D runner 聯測時停用，一次只啟動一個裝置"
    if n["id"] == "c300000000000004":
        n["func"] = SIM_DEVICE
flows = [n for n in flows if n["id"] != PAGE]
for pid, name, path, icon, order in PAGES:
    flows.append({**base_page, "id": pid, "name": name, "path": path, "icon": icon, "order": order, "breakpoints": BP})
for gid, page, name, width, order, title in GROUPS:
    flows.append({"id": gid, "type": "ui-group", "name": name, "page": page, "width": str(width), "height": "1", "order": order,
                  "showTitle": title, "className": "", "visible": "true", "disabled": "false", "groupType": "default"})
SIM_NOTE = ("資料標記為 simulation，來自聯測裝置（C 模擬裝置已停用），不能當實測結果。" if ARGS.no_sim_device
            else "目前沒有連接實體裝置，數值由 C 的模擬裝置產生。")
TEMPLATES = [(tid, gid, name, fmt.replace("__ROOT__", ROOT).replace("__SIM_NOTE__", SIM_NOTE).replace("__CMD_LOCKED__", "true" if CMD_LOCKED else "false")
              .replace("__ON_TXT__", dur(ON_S)).replace("__OFF_TXT__", dur(OFF_S)), wires)
             for tid, gid, name, fmt, wires in TEMPLATES]
for k, (tid, gid, name, fmt, wires) in enumerate(TEMPLATES):
    flows.append({"id": tid, "type": "ui-template", "z": TAB2, "group": gid, "page": "", "ui": "", "name": name,
                  "order": 1, "width": "0", "height": "0", "head": "", "format": fmt, "storeOutMessages": True,
                  "passthru": False, "resendOnRefresh": True, "templateScope": "local", "className": "",
                  "x": 600, "y": 40 + 40 * k, "wires": [wires]})
flows.append({"id": STYLE_ID, "type": "ui-template", "z": TAB2, "group": "", "page": "", "ui": BASE, "name": "全站樣式",
              "order": 0, "width": 0, "height": 0, "head": "", "format": STYLE, "storeOutMessages": True, "passthru": True,
              "resendOnRefresh": True, "templateScope": "site:style", "className": "", "x": 140, "y": 420, "wires": [[]]})
flows.append({"id": THEMEW_ID, "type": "ui-template", "z": TAB2, "group": "", "page": "", "ui": BASE, "name": "主題切換鈕",
              "order": 0, "width": 0, "height": 0, "head": "", "format": THEME, "storeOutMessages": True, "passthru": True,
              "resendOnRefresh": True, "templateScope": "widget:ui", "className": "", "x": 140, "y": 460, "wires": [[]]})
flows.append({"id": STATUS_ID, "type": "status", "z": TAB1, "name": "入庫節點狀態", "scope": [MQTT_IN, DAEMON],
              "x": 380, "y": 220, "wires": [[STATE_ID]]})
# 歷史查詢：模板 → 參數白名單 → exec（query.py 唯讀，cwd 為專案根目錄）→ 結果 → 同一模板。不接平台狀態廣播。
flows.append({"id": QUERY_ID, "type": "ui-template", "z": TAB2, "group": i2(67), "page": "", "ui": "", "name": "資料庫查詢",
              "order": 1, "width": "0", "height": "0", "head": "", "format": QUERY, "storeOutMessages": False,
              "passthru": False, "resendOnRefresh": False, "templateScope": "local", "className": "",
              "x": 160, "y": 560, "wires": [[QPARAM_ID]]})
flows.append({"id": QPARAM_ID, "type": "function", "z": TAB2, "name": "查詢參數白名單", "func": QPARAM, "outputs": 2,
              "timeout": 0, "noerr": 0, "initialize": "", "finalize": "", "libs": [], "x": 370, "y": 560,
              "wires": [[QEXEC_ID], [QUERY_ID]]})
flows.append({"id": QEXEC_ID, "type": "exec", "z": TAB2, "name": "query.py（唯讀）",
              "command": ".venv\\Scripts\\python.exe node-red/storage/query.py --db " + ARGS.db + " --q",
              "addpay": "payload", "append": "", "useSpawn": "false", "timer": "15", "winHide": True, "oldrc": False,
              "x": 580, "y": 560, "wires": [[QRESULT_ID], [], []]})
flows.append({"id": QRESULT_ID, "type": "function", "z": TAB2, "name": "查詢結果", "func": QRESULT, "outputs": 1,
              "timeout": 0, "noerr": 0, "initialize": "", "finalize": "", "libs": [], "x": 780, "y": 560,
              "wires": [[QUERY_ID]]})
# T14 節能估算：同查詢模式，energy.py 唯讀；功率只讀 Node-RED 程序環境變數 LAMP_POWER_W
flows.append({"id": ENERGY_ID, "type": "ui-template", "z": TAB2, "group": i2(68), "page": "", "ui": "", "name": "節能估算",
              "order": 1, "width": "0", "height": "0", "head": "", "format": ENERGY, "storeOutMessages": False,
              "passthru": False, "resendOnRefresh": False, "templateScope": "local", "className": "",
              "x": 160, "y": 620, "wires": [[EPARAM_ID]]})
flows.append({"id": EPARAM_ID, "type": "function", "z": TAB2, "name": "節能參數白名單", "func": EPARAM, "outputs": 2,
              "timeout": 0, "noerr": 0, "initialize": "", "finalize": "", "libs": [], "x": 370, "y": 620,
              "wires": [[EEXEC_ID], [ENERGY_ID]]})
flows.append({"id": EEXEC_ID, "type": "exec", "z": TAB2, "name": "energy.py（唯讀）",
              "command": ".venv\\Scripts\\python.exe node-red/storage/energy.py --db " + ARGS.db + " --q",
              "addpay": "payload", "append": "", "useSpawn": "false", "timer": "15", "winHide": True, "oldrc": False,
              "x": 580, "y": 620, "wires": [[ERESULT_ID], [], []]})
flows.append({"id": ERESULT_ID, "type": "function", "z": TAB2, "name": "節能結果", "func": ERESULT, "outputs": 1,
              "timeout": 0, "noerr": 0, "initialize": "", "finalize": "", "libs": [], "x": 780, "y": 620,
              "wires": [[ENERGY_ID]]})
# 已驗證事件交 D 通知子流程：沿用 D 的子流程定義 ID，不改 D 的節點。
# event：通過驗證、第一次入庫、實收 retain 明確 false；status：通過驗證且 retain 明確 false（新鮮心跳，供 D 對帳）
flows.append({"id": EVT_ID, "type": "function", "z": TAB1, "name": "已驗證事件交 D",
              "func": "// 保留實收旗標轉交 D：保留包、未知旗標、QoS 1 重送的事件都不轉\n"
                      "const r = msg.payload || {};\nif (r.ok !== true || !r.message || r.retained !== false) return null;\n"
                      "if (r.kind === 'event' && r.stored !== true) return null;\n"
                      "if (r.kind !== 'event' && r.kind !== 'status') return null;\n"
                      "return { topic: r.topic, payload: r.message, retain: false };",
              "outputs": 1, "timeout": 0, "noerr": 0, "initialize": "", "finalize": "", "libs": [], "x": 740, "y": 160,
              "wires": [[NOTIFY_INST]]})
flows.append({"id": NOTIFY_INST, "type": "subflow:" + D_SUBFLOW, "z": TAB1, "name": "D 通知（模擬）", "x": 940, "y": 160,
              "wires": [[NRES_ID]]})
# 通知結果：一路寫回 ingest.py 入 notifications（以 retry_key 更新），一路給平台狀態顯示
flows.append({"id": NRES_ID, "type": "function", "z": TAB1, "name": "通知結果",
              "func": "// 新版 D 子流程回傳 event_id、phase、level、outcome、retry_key、attempts；舊版只回 key\n"
                      "const d = msg.payload || {};\nlet k = [];\ntry { k = JSON.parse(d.key); } catch (e) {}\n"
                      "const view = { status: d.status, outcome: d.outcome || null, level: d.level || null, retry_key: d.retry_key || null,\n"
                      "    event_id: d.event_id || k[1] || null, phase: d.phase || k[2] || null };\n"
                      "return [{ payload: JSON.stringify({ notify: d }) }, { topic: 'notify/result', payload: view }];",
              "outputs": 2, "timeout": 0, "noerr": 0, "initialize": "", "finalize": "", "libs": [], "x": 1120, "y": 160,
              "wires": [[DAEMON], [STATE_ID]]})
flows = [n for n in flows if n["id"] != PUB_ID]
flows.append({"id": PUB_ID, "type": "mqtt out", "z": TAB2, "name": "發布命令", "topic": "", "qos": "1", "retain": "false",
              "respTopic": "", "contentType": "", "userProps": "", "correl": "", "expiry": "", "broker": "c100000000000001",
              "x": 540, "y": 280, "wires": []})
# 模擬裝置命令去重：兩個重疊訂閱共用同一 broker 連線，命令會收到兩次
DEDUP_ID = "c300000000000010"
for n in flows:
    if n["id"] == "c300000000000003": n["wires"] = [[DEDUP_ID]]
flows = [n for n in flows if n["id"] != DEDUP_ID]
flows.append({"id": DEDUP_ID, "type": "function", "z": "c300000000000000", "name": "命令去重",
              "func": "// 重疊訂閱會讓同一命令到兩次；同一 command_id 只交給模擬裝置一次\n"
                      "let id; try { id = JSON.parse(msg.payload).command_id; } catch (e) { return msg; }\n"
                      "const seen = context.get('seen') || [];\nif (seen.includes(id)) return null;\n"
                      "seen.push(id); if (seen.length > 50) seen.shift(); context.set('seen', seen);\nreturn msg;",
              "outputs": 1, "timeout": 0, "noerr": 0, "initialize": "", "finalize": "", "libs": [], "x": 330, "y": 200,
              "wires": [["c300000000000004"]]})
# 模擬裝置情境按鈕與模擬排程（同分頁，--no-sim-device 時一併停用）
SIM_TAB, SIM_DEV, SIM_OUT = "c300000000000000", "c300000000000004", "c300000000000005"
SCENES = [("night", "情境：夜間正常"), ("day", "情境：白天"), ("fault", "情境：環境光拔線"), ("locked", "情境：異常重置鎖定"), ("disabled", "情境：未開放手動開燈")]
SIM_IDS = ["c3000000000000%02d" % (20 + k) for k in range(len(SCENES) + 2)]
flows = [n for n in flows if n["id"] not in SIM_IDS]
def inject(nid, name, topic, payload, y, once, wire):
    return {"id": nid, "type": "inject", "z": SIM_TAB, "name": name, "props": [{"p": "topic", "vt": "str"}, {"p": "payload"}],
            "repeat": "", "crontab": "", "once": once, "onceDelay": "1", "topic": topic, "payload": payload, "payloadType": "str",
            "x": 140, "y": y, "wires": [[wire]]}
for k, (scene, name) in enumerate(SCENES):
    flows.append(inject(SIM_IDS[k], name, "scene", scene, 260 + 40 * k, False, SIM_DEV))
flows.append(inject(SIM_IDS[-2], "模擬排程", "schedule", "", 480, True, SIM_IDS[-1]))
flows.append({"id": SIM_IDS[-1], "type": "function", "z": SIM_TAB, "name": "產生模擬排程", "func": SIM_SCHEDULE, "outputs": 1,
              "timeout": 0, "noerr": 0, "initialize": "", "finalize": "", "libs": [], "x": 340, "y": 480, "wires": [[SIM_OUT]]})
ids = [n["id"] for n in flows]
assert len(ids) == len(set(ids)), "duplicate id"
# 「C MQTT 入庫」分頁版面：只改座標，不改節點或連線。主線一排、通知一排、除錯與狀態一排。
LAYOUT = {
    "c100000000000002": (130, 100),   # 訂閱
    "c100000000000003": (320, 100),   # 封裝入庫行
    "c100000000000004": (510, 100),   # ingest.py
    "c100000000000005": (700, 100),   # 分流結果
    "c100000000000006": (900, 60),    # 入庫成功（debug）
    "c100000000000007": (900, 100),   # 拒收（debug）
    "c100000000000010": (900, 200),   # 已驗證事件交 D
    NOTIFY_INST: (1100, 200),         # D 通知（模擬）
    NRES_ID: (1290, 200),             # 通知結果 → 回 ingest 寫入 notifications
    "c100000000000008": (700, 300),   # ingest 錯誤與結束碼（debug）
    "c200000000000090": (320, 300),   # 入庫節點狀態
}
# 「C Dashboard」分頁：卡片依頁面順序成一欄、兩張燈控卡相鄰並接右側的建立命令／發布命令，
# 平台狀態置於卡片欄中段，樣式與查詢／節能各一排在下方。同樣只改座標。
CARDS = [i2(24), i2(21), i2(22), i2(72), i2(25), i2(73), i2(70), i2(71), i2(74), i2(75), i2(76), i2(79)]
LAYOUT.update({cid: (660, 40 + 40 * k) for k, cid in enumerate(CARDS)})
LAYOUT.update({
    i2(23): (150, 240),               # 每 5 秒檢查逾時
    STATE_ID: (390, 240),             # 平台狀態
    CMD_ID: (920, 140),               # 建立命令（接兩張燈控卡）
    i2(47): (1110, 140),              # 發布命令
    i2(80): (150, 560), i2(81): (390, 560),                                   # 全站樣式、主題切換鈕
    i2(77): (150, 640), i2(41): (390, 640), i2(42): (640, 640), i2(43): (880, 640),   # 歷史查詢
    i2(78): (150, 700), i2(44): (390, 700), i2(45): (640, 700), i2(46): (880, 700),   # 節能估算
})
for n in flows:
    if n["id"] in LAYOUT and n.get("z") in (TAB1, TAB2):
        n["x"], n["y"] = LAYOUT[n["id"]]
LAB.write_text(json.dumps(flows, ensure_ascii=False, indent=2), encoding="utf8")
print("platform nodes", len(flows))
