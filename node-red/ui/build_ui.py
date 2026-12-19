"""C 平台 Dashboard 2.0 建置腳本：改寫 node-red/platform.json 的 C Dashboard 與模擬裝置節點。
重複執行結果相同。之後執行 node-red/merge.py 重產 flows.json。
七頁：總覽、環境監控、燈具控制、日照排程、歷史紀錄、節能估算（T14）、設備診斷。
- 全站樣式 site:style（色彩變數、淺／深色、側欄、卡片），規範見 DESIGN_SYSTEM.md
- 主題切換鈕 widget:ui，Teleport 到標題列，每頁可用
- 平台狀態函式：遙測、狀態、ACK、事件、排程、拒收、節點狀態，記憶體紀錄 50 筆
- 模擬裝置命令去重（重疊訂閱會讓同一命令到兩次）
- 入庫成功的 event 交 D 通知子流程（沿用 D 子流程 ID），結果進平台狀態與設備診斷
- 歷史頁資料庫查詢：參數白名單 → exec 執行 storage/query.py（唯讀）→ 結果表與 CSV 下載
- 不動 MQTT 契約與入庫程式
用法：build_ui.py [目標 JSON，預設 node-red/platform.json] [--db 查詢的 SQLite，預設 platform.sqlite]
"""
import argparse, json
from pathlib import Path

_ap = argparse.ArgumentParser()
_ap.add_argument("target", nargs="?", default=str(Path(__file__).resolve().parent.parent / "platform.json"))
_ap.add_argument("--db", default="data/simulated/output/platform.sqlite")
ARGS = _ap.parse_args()
LAB = Path(ARGS.target)
flows = json.loads(LAB.read_text(encoding="utf8"))
def i2(n): return "c2%014d" % n

TAB2, BASE, THEME_NODE, PAGE = i2(0), i2(1), i2(2), i2(3)
STATE_ID, CMD_ID = i2(20), i2(40)
TAB1, SPLIT_ID = "c100000000000000", "c100000000000005"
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
   <span><b>模擬資料，非實測。</b>目前沒有連接實體裝置，數值由 C 的模擬裝置產生。</span></div>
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
  <div class="muted foot">{{ footer }}</div>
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
   const t = this.t, ch = t.channel_health || {}, age = t.channel_age_ms || {}
   const has = x => x !== null && x !== undefined
   const ago = ms => has(ms) ? '取樣距送出 ' + (ms < 1000 ? ms + ' 毫秒' : (ms / 1000).toFixed(1) + ' 秒') : '無取樣時間'
   const none = { cls: 's-unknown', text: '未知', icon: 'mdi-help-circle-outline' }
   if (!t.kind) return ['環境光', '估算照度', '溫度', '空氣濕度', '土壤', '燈旁光感'].map(k => ({ k, v: null, h: none, note: '尚無資料' }))
   const lux = t.lux_estimate_valid && has(t.ambient_lux_estimated)
   return [
    { k: '環境光', v: has(t.ambient_raw) ? t.ambient_raw : null, u: ' ADC', h: health(t.ambient_health), note: ago(age.ambient) },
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
   <div><span class="muted">控制端要求</span><b>{{ lamp(c.lamp_command) }}</b></div>
   <div><span class="muted">燈旁回饋（實際）</span><b>{{ lamp(c.lamp_feedback) }}</b></div>
  </div>
  <div class="steps" v-if="cmd" aria-live="polite">
   <div class="title">最近命令：{{ opText[cmd.operation] }} <span class="muted">{{ cmd.command_id }}</span></div>
   <div v-for="(s, i) in steps" :key="i" class="step" :class="{ final: i === 3 }">
    <span class="chip" :class="s.cls"><v-icon :icon="s.icon" size="14"/>{{ s.state }}</span>
    <span class="label">{{ i + 1 }}. {{ s.k }}</span><span class="muted">{{ s.d }}</span>
   </div>
   <div class="hint" v-if="hint">{{ hint }}</div>
  </div>
  <div class="muted empty" v-else>尚未送出命令。按鈕只送出請求，燈是否亮以裝置回應與燈旁回饋為準。</div>
  <div class="btns">
   <v-btn v-for="b in buttons" :key="b.op" :disabled="busy" @click="send({ payload: b.op })"
     :prepend-icon="b.icon" variant="flat" class="b" :aria-label="b.label">{{ b.label }}</v-btn>
  </div>
  <div class="muted" v-if="busy" style="margin-top:6px">命令處理中，完成或逾時後才能再送出。</div>
  <div class="muted" v-else style="margin-top:6px">手動開／關燈會進入手動租期 10 分鐘，到期自動回到自動模式。</div>
 </div>
</template>
<script>
export default {
 data() { return { opText: { ON: '手動開燈', OFF: '手動關燈', AUTO: '返回自動' },
  buttons: [ { op: 'ON', label: '手動開燈', icon: 'mdi-lightbulb-on-outline' }, { op: 'OFF', label: '手動關燈', icon: 'mdi-lightbulb-off-outline' }, { op: 'AUTO', label: '返回自動', icon: 'mdi-autorenew' } ] } },
 computed: {
  c() { return ((this.msg && this.msg.payload) || {}).ctl || {} },
  cmd() { return this.c.cmd },
  busy() { return !!this.cmd && (this.cmd.stage === 'SENT' || this.cmd.stage === 'ACCEPTED') },
  steps() {
   const m = this.cmd, st = m.stage
   const S = (cls, state, icon) => ({ cls: 's-' + cls, state, icon })
   const tm = x => x ? new Date(x).toLocaleTimeString('zh-TW', { hour12: false }) : ''
   const s1 = st === 'NO_DEVICE' ? { ...S('error', '未送出', 'mdi-alert-octagon'), d: '裝置未上線' } : { ...S('ok', '已送出', 'mdi-check-circle'), d: tm(m.sent) }
   const ack = { SENT: S('pending', '等待中', 'mdi-timer-sand'), ACCEPTED: S('pending', '已受理', 'mdi-timer-sand'), APPLIED: S('ok', '已執行', 'mdi-check-circle'),
    REJECTED: S('error', '被拒絕', 'mdi-alert-octagon'), FAILED: S('error', '執行失敗', 'mdi-alert-octagon'), TIMEOUT: S('error', '逾時', 'mdi-clock-alert-outline'), NO_DEVICE: S('unknown', '未開始', 'mdi-minus-circle-outline') }[st]
   const s2 = { ...ack, d: m.reason ? '原因：' + m.reason : (st === 'TIMEOUT' ? '30 秒沒有回應' : '') }
   let s3
   if (st !== 'APPLIED') s3 = { ...S('unknown', '未開始', 'mdi-minus-circle-outline'), d: '裝置執行後才確認' }
   else {
    const fb = this.c.lamp_feedback, want = { ON: 'ON', OFF: 'OFF' }[m.operation]
    if (fb === 'PENDING') s3 = { ...S('pending', '確認中', 'mdi-timer-sand'), d: '' }
    else if (fb !== 'ON' && fb !== 'OFF') s3 = { ...S('unknown', '無法判定', 'mdi-help-circle-outline'), d: '燈旁回饋未知' }
    else if (want && fb !== want) s3 = { ...S('error', '不符', 'mdi-alert-octagon'), d: '實際' + this.lamp(fb) + '，要求' + this.lamp(want) }
    else s3 = { ...S('ok', '已確認', 'mdi-check-circle'), d: '實際' + this.lamp(fb) }
   }
   let s4
   if (['TIMEOUT', 'REJECTED', 'FAILED', 'NO_DEVICE'].includes(st) || s3.cls === 's-error') s4 = { ...S('error', '失敗', 'mdi-close-circle'), d: '不可視為成功' }
   else if (s3.cls === 's-ok') s4 = { ...S('ok', '成功', 'mdi-check-decagram'), d: 'ACK 與燈旁回饋都一致' }
   else if (st === 'APPLIED') s4 = { ...S('pending', '待確認', 'mdi-timer-sand'), d: '等燈旁回饋' }
   else s4 = { ...S('pending', '進行中', 'mdi-timer-sand'), d: '' }
   return [ { k: '要求送出', ...s1 }, { k: '裝置回應（ACK）', ...s2 }, { k: '燈旁回饋確認', ...s3 }, { k: '結果判定', ...s4 } ]
  },
  hint() {
   const st = this.cmd.stage
   if (st === 'TIMEOUT') return '裝置 30 秒內沒有回應。請確認裝置連線後再試；系統不會自動反向操作。'
   if (st === 'REJECTED') return '裝置拒絕了這個命令，燈具狀態沒有改變。'
   if (st === 'FAILED') return '裝置嘗試執行但失敗，請查看歷史紀錄的異常事件。'
   if (st === 'NO_DEVICE') return '目前沒有上線的裝置，命令沒有送出。'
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
    <td>{{ ack[m.stage] || m.stage }}<div class="muted" v-if="m.reason">{{ m.reason }}</div></td>
    <td><span class="chip" :class="'s-' + verdict(m)[0]">{{ verdict(m)[1] }}</span></td>
   </tr></tbody></table></div>
  <div class="rules">
   <b>判定規則</b>
   <ul>
    <li>裝置回 APPLIED，且燈旁回饋與要求一致，才算成功。</li>
    <li>命令送出不等於燈亮；ACK 和燈旁回饋分開判斷。</li>
    <li>30 秒沒有回應判為逾時，系統不會自動反向操作。</li>
    <li>遲到的 ACK 只更新原本那筆命令，不覆蓋目前狀態。</li>
   </ul>
  </div>
 </div>
</template>
<script>
export default {
 data() { return { op: { ON: '手動開燈', OFF: '手動關燈', AUTO: '返回自動' },
  ack: { SENT: '等待中', ACCEPTED: '已受理', APPLIED: '已執行', REJECTED: '被拒絕', FAILED: '執行失敗', TIMEOUT: '逾時', NO_DEVICE: '未送出' } } },
 computed: { cmds() { return ((this.msg && this.msg.payload) || {}).cmds || [] } },
 methods: {
  tm(x) { return x ? new Date(x).toLocaleTimeString('zh-TW', { hour12: false }) : '' },
  verdict(m) {
   if (['TIMEOUT', 'REJECTED', 'FAILED', 'NO_DEVICE'].includes(m.stage)) return ['error', '失敗']
   if (m.stage !== 'APPLIED') return ['pending', '進行中']
   const want = { ON: 'ON', OFF: 'OFF' }[m.operation]
   if (m.fb !== 'ON' && m.fb !== 'OFF') return ['pending', '待確認']
   return (!want || m.fb === want) ? ['ok', '成功'] : ['error', '回饋不符']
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
    <thead><tr><th>日期</th><th>計算日出</th><th>計算日落</th><th>氣象署日出</th><th>氣象署日落</th><th>日落差（分）</th><th>有效性</th></tr></thead>
    <tbody><tr v-for="d in s.days" :key="d.date">
     <td class="num">{{ d.date }}</td><td class="num">{{ hm(d.calc_sunrise) }}</td><td class="num">{{ hm(d.calc_sunset) }}</td>
     <td class="num">{{ hm(d.cwa_sunrise) }}</td><td class="num">{{ hm(d.cwa_sunset) }}</td><td class="num">{{ d.set_diff_min ?? '—' }}</td>
     <td><span class="chip" :class="d.calc_valid && d.cwa_valid ? 's-ok' : 's-warn'">{{ d.calc_valid && d.cwa_valid ? '兩者有效' : (d.calc_valid ? '僅計算值' : (d.cwa_valid ? '僅氣象署' : '皆無效')) }}</span></td>
    </tr></tbody></table></div>
   <div class="sub">日落校正</div>
   <div class="head">
    <div class="kv"><span class="muted">目標日</span><b class="num">{{ cal.target_date }}</b></div>
    <div class="kv"><span class="muted">訓練天數</span><b>{{ cal.n }} / 3</b></div>
    <div class="kv"><span class="muted">偏差</span><b>{{ cal.offset_min === null ? '不提供' : cal.offset_min + ' 分' }}</b></div>
    <div class="kv"><span class="muted">預測天黑</span><b class="num">{{ cal.predicted_dark ? hm(cal.predicted_dark) : '不提供' }}</b></div>
    <div class="kv"><span class="muted">校正狀態</span><span class="chip" :class="cal.valid ? 's-ok' : 's-warn'">{{ cal.valid ? '有效' : '未達條件' }}</span></div>
   </div>
   <div class="muted" style="margin-top:10px">收到時間 {{ tm(p.scheduleAt) }}・設定版本 {{ s.config_version }}</div>
  </template>
 </div>
</template>
<script>
export default {
 data() { return { now: Date.now(), src: { SIMULATION: '模擬', 'FIELD+CWA': '田區＋氣象署', FIELD: '田區', CWA: '氣象署' } } },
 mounted() { this.timer = setInterval(() => { this.now = Date.now() }, 30000) },
 unmounted() { clearInterval(this.timer) },
 computed: {
  p() { return (this.msg && this.msg.payload) || {} },
  s() { return this.p.schedule || null },
  t() { return this.p.telemetry || null },
  cal() { return (this.s && this.s.calibration) || {} },
  expired() { return this.s && Date.parse(this.s.valid_until) < this.now }
 },
 methods: {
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
   const mq = node(n.mqtt, 'MQTT 訂閱 guava/sim/esp01/#')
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
   const clk = !t ? { c: 'unknown', s: '未知', d: '尚無遙測' } : t.time_valid ? { c: 'ok', s: '有效', d: '來源 ' + t.time_source } : { c: 'error', s: '無效', d: '裝置時間不可信' }
   return [
    { k: 'MQTT Broker', icon: 'mdi-access-point-network', ...mq },
    { k: '入庫程式', icon: 'mdi-database-arrow-down-outline', ...ing },
    { k: 'ESP32 裝置', icon: 'mdi-chip', ...dev },
    { k: '資料庫寫入', icon: 'mdi-database-outline', ...db },
    { k: '拒收訊息', icon: 'mdi-shield-alert-outline', ...rej },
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
STATE = r"""// 依入庫結果更新共用狀態；所有頁面卡片共用。遲到 ACK 只歸原單，不覆蓋目前狀態
const now = Date.now();
const p = context.get('p') || { started: now, telemetry: null, status: null, schedule: null, scheduleAt: null, received: null,
    ctl: { mode: null, lamp_command: null, lamp_feedback: null, cmd: null }, cmds: [], log: [], counts: {}, dupes: 0, rejects: 0, lastReject: null, nodes: {} };
const c = p.ctl;
p.notify = p.notify || { count: 0, last: null };
const done = s => ['APPLIED', 'TIMEOUT', 'REJECTED', 'FAILED', 'NO_DEVICE'].includes(s);
const log = (cat, cls, text) => { p.log.unshift({ t: now, cat, cls, text }); if (p.log.length > 50) p.log.length = 50; };
if (msg.payload && typeof msg.payload.ok === 'boolean' && !p.nodes.ingest) p.nodes.ingest = { fill: 'green', text: 'running', t: now, inferred: true };
if (msg.payload && typeof msg.payload.ok === 'boolean' && p.nodes.ingest && p.nodes.ingest.inferred) p.nodes.ingest.t = now;
const lampTxt = x => ({ ON: '亮', OFF: '滅', UNKNOWN: '未知', PENDING: '確認中' }[x] || '未知');
const stTxt = x => { const k = String(x || '').replace(/^node-red:common\.status\./, ''); return { connected: '已連線', disconnected: '已中斷', connecting: '連線中', running: '執行中', stopped: '已停止', error: '錯誤' }[k] || k; };
const opTxt = { ON: '手動開燈', OFF: '手動關燈', AUTO: '返回自動' };
const ackTxt = { ACCEPTED: '已受理', APPLIED: '已執行', REJECTED: '被拒絕', FAILED: '執行失敗' };

if (msg.status) {                                   // 節點狀態（MQTT 連線、入庫程式）
    const key = msg.status.source.id === 'c100000000000002' ? 'mqtt' : 'ingest';
    const prev = p.nodes[key];
    p.nodes[key] = { fill: msg.status.fill, text: msg.status.text, t: now };
    if (!prev || prev.text !== msg.status.text) {
        const bad = msg.status.fill === 'red';
        log('system', bad ? 'error' : (msg.status.fill === 'green' ? 'ok' : 'pending'), (key === 'mqtt' ? 'MQTT 連線：' : '入庫程式：') + stTxt(msg.status.text));
    }
} else if (msg.topic === 'ui/command') {
    c.cmd = Object.assign({ sent: now }, msg.payload);
    p.cmds.unshift(c.cmd); if (p.cmds.length > 10) p.cmds.length = 10;
    if (c.cmd.stage === 'NO_DEVICE') log('control', 'error', opTxt[c.cmd.operation] + '：裝置未上線，沒有送出');
    else log('control', 'pending', '送出命令：' + opTxt[c.cmd.operation] + '（' + c.cmd.command_id + '）');
} else if (msg.topic === 'notify/result') {           // D 通知子流程回傳（目前只模擬，不送 LINE）
    const r = msg.payload || {};
    p.notify.count++; p.notify.last = { t: now, status: r.status, event_id: r.event_id, phase: r.phase };
    log('system', 'idle', '通知（' + (r.status === 'MOCK_ONLY' ? '僅模擬，未實際送出' : r.status) + '）：' + r.event_id + ' ' + r.phase);
} else if (msg.topic === 'tick') {
    if (!(c.cmd && !done(c.cmd.stage) && now - c.cmd.sent > 30000)) return null;
    c.cmd.stage = 'TIMEOUT';
    log('control', 'error', opTxt[c.cmd.operation] + ' 逾時：30 秒沒有回應，不自動反向操作');
} else if (msg.payload && msg.payload.ok === false) {   // 拒收
    const RS = { boot: '開機識別不符', coverage: '排程天數不足', delta: '日落差異過大', duplicate: '重複訊息', expired: '時間已過期',
        gap: '排程日期不連續', lease: '手動租期不合法', old_schedule: '排程版本較舊', recovery: '事件恢復順序錯誤', size: '訊息過大',
        stale: '訊息過舊', start: '事件開始資料錯誤', timezone: '時區不符', route: '主題與內容不符', conflict: '同序號內容不同',
        envelope: '封包格式錯誤', revision: '事件版本倒退', seq: '序號倒退' };
    const code = String(msg.payload.reason || '未知'), base = code.split(':')[0];
    const zh = base === 'schema' ? '格式不符' : (RS[base] || '未分類');
    p.rejects++; p.lastReject = { t: now, reason: zh + '（' + code + '）', topic: msg.payload.topic || '' };
    log('data', 'warn', '拒收訊息：' + p.lastReject.reason + (p.lastReject.topic ? '（' + p.lastReject.topic.split('/').pop() + '）' : ''));
} else {
    const r = msg.payload, m = r.message;
    if (!m) return null;
    if (r.stored === false) { p.dupes++; context.set('p', p); return null; }   // QoS1 重送：已入庫過，只計數
    p.counts[r.kind] = (p.counts[r.kind] || 0) + 1;
    if (r.kind === 'telemetry') {
        const old = p.telemetry;
        p.telemetry = m; p.received = now;
        global.set('device_boot', m.boot_id);
        if (!c.cmd || done(c.cmd.stage)) Object.assign(c, { mode: m.mode, lamp_command: m.lamp_command, lamp_feedback: m.lamp_feedback });
        if (old && old.control_strategy !== m.control_strategy) log('device', m.control_strategy === 'BLOCKED' ? 'error' : (['HOLD', 'S0'].includes(m.control_strategy) ? 'warn' : 'ok'), '控制策略：' + old.control_strategy + ' → ' + m.control_strategy);
        if (old && old.lamp_feedback !== m.lamp_feedback) log('device', 'idle', '燈旁回饋：' + lampTxt(old.lamp_feedback) + ' → ' + lampTxt(m.lamp_feedback));
        if (old && old.ambient_health !== m.ambient_health) log('data', m.ambient_health === 'VALID' ? 'ok' : 'warn', '環境光：' + old.ambient_health + ' → ' + m.ambient_health);
    } else if (r.kind === 'status') {
        const old = p.status;
        p.status = m; p.received = now;
        global.set('device_boot', m.online ? m.boot_id : null);
        if (!old || old.online !== m.online || old.boot_id !== m.boot_id) log('device', m.online ? 'ok' : 'error', m.online ? '裝置上線（開機 ' + m.boot_id + '）' : '裝置離線');
    } else if (r.kind === 'ack') {
        const target = p.cmds.find(x => x.command_id === m.command_id);
        if (!target) return null;
        target.stage = m.result; target.reason = m.reason;
        if (m.result === 'APPLIED') target.fb = m.lamp_feedback;
        log('control', { APPLIED: 'ok', ACCEPTED: 'pending' }[m.result] || 'error', 'ACK ' + (ackTxt[m.result] || m.result) + '：' + opTxt[target.operation] + (m.reason ? '（' + m.reason + '）' : ''));
        if (c.cmd !== target) { context.set('p', p); return { payload: p }; }   // 遲到 ACK：只更新原單
        Object.assign(c, { mode: m.mode, lamp_command: m.lamp_command, lamp_feedback: m.lamp_feedback });
    } else if (r.kind === 'event') {
        const sev = String(m.severity || '').toUpperCase();
        log('device', /CRIT|ERR|HIGH/.test(sev) ? 'error' : (/WARN|MED/.test(sev) ? 'warn' : 'ok'), '事件 ' + m.event_type + '（' + m.phase + '）' + (m.action ? '：' + m.action : ''));
    } else if (r.kind === 'schedule') {
        p.schedule = m; p.scheduleAt = now;
        log('data', 'ok', '收到日落排程 v' + m.schedule_version + '（' + m.source + '）');
    } else return null;
}
context.set('p', p);
return { payload: p };"""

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
    (i2(67), i2(53), "資料庫查詢", 12, 1, True), (i2(65), i2(53), "本次即時紀錄", 12, 2, True),
    (i2(66), i2(54), "系統元件", 12, 1, True),
    (i2(68), i2(55), "開燈時數與節能（T14）", 12, 1, True),
]
TEMPLATES = [  # id, group, name, format, wires
    (i2(24), i2(6), "系統狀態列", TOP, []), (i2(21), i2(4), "環境感測卡", MON, []), (i2(22), i2(5), "燈具控制卡", CTL, [CMD_ID]),
    (i2(25), i2(7), "最近紀錄卡", RECENT, []),
    (i2(70), i2(60), "即時感測（監控頁）", MON, []), (i2(71), i2(61), "來源健康", SRC, []),
    (i2(72), i2(62), "燈具控制（控制頁）", CTL, [CMD_ID]), (i2(73), i2(63), "命令紀錄", CMDS, []),
    (i2(74), i2(64), "日照排程卡", SCHED, []), (i2(75), i2(65), "歷史紀錄卡", HIST, []), (i2(76), i2(66), "設備診斷卡", DIAG, []),
]
STYLE_ID, THEMEW_ID, STATUS_ID = i2(80), i2(81), i2(90)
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
    if n["id"] == "c300000000000004":
        n["func"] = n["func"].replace("ambient_health: 'VALID', control_strategy: 'NORMAL',",
                                      "ambient_health: 'VALID', control_strategy: s.mode === 'MANUAL' ? 'MANUAL' : 'NORMAL',")
        assert "s.mode === 'MANUAL' ? 'MANUAL'" in n["func"]
flows = [n for n in flows if n["id"] != PAGE]
for pid, name, path, icon, order in PAGES:
    flows.append({**base_page, "id": pid, "name": name, "path": path, "icon": icon, "order": order, "breakpoints": BP})
for gid, page, name, width, order, title in GROUPS:
    flows.append({"id": gid, "type": "ui-group", "name": name, "page": page, "width": str(width), "height": "1", "order": order,
                  "showTitle": title, "className": "", "visible": "true", "disabled": "false", "groupType": "default"})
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
# 已驗證事件交 D 通知子流程：只送新入庫（stored=true）的 event，沿用 D 的子流程定義 ID，不改 D 的節點
flows.append({"id": EVT_ID, "type": "function", "z": TAB1, "name": "已驗證事件交 D",
              "func": "// 只放行通過 Receiver 驗證且第一次入庫的 event；QoS 1 重送（stored=false）不再通知\n"
                      "const r = msg.payload || {};\nif (r.ok !== true || r.kind !== 'event' || r.stored !== true || !r.message) return null;\n"
                      "return { topic: r.topic, payload: r.message };",
              "outputs": 1, "timeout": 0, "noerr": 0, "initialize": "", "finalize": "", "libs": [], "x": 740, "y": 160,
              "wires": [[NOTIFY_INST]]})
flows.append({"id": NOTIFY_INST, "type": "subflow:" + D_SUBFLOW, "z": TAB1, "name": "D 通知（模擬）", "x": 940, "y": 160,
              "wires": [[NRES_ID]]})
flows.append({"id": NRES_ID, "type": "function", "z": TAB1, "name": "通知結果",
              "func": "// D 回傳 key = [device, event_id, phase, 通道]；轉成平台狀態可讀的欄位\n"
                      "let k = [];\ntry { k = JSON.parse(msg.payload.key); } catch (e) {}\n"
                      "return { topic: 'notify/result', payload: { status: msg.payload.status, event_id: k[1] || null, phase: k[2] || null, detail: msg.payload } };",
              "outputs": 1, "timeout": 0, "noerr": 0, "initialize": "", "finalize": "", "libs": [], "x": 1120, "y": 160,
              "wires": [[STATE_ID]]})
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
ids = [n["id"] for n in flows]
assert len(ids) == len(set(ids)), "duplicate id"
LAB.write_text(json.dumps(flows, ensure_ascii=False, indent=2), encoding="utf8")
print("platform nodes", len(flows))
