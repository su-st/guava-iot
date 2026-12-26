#include <esp_system.h>
const int ambientPin = 34;
const int lampPin = 35;
const int ledPin = 18;
bool running = false;
bool lampOn = false;
bool switched = false;
int scenario = 4;
int trials[8] = {};
unsigned long actionId = 0;
unsigned long startMs = 0;
unsigned long nextMs = 0;
unsigned long actionMs = 0;
unsigned long observedMs = 0;
char bootId[16];
const char* observed = "不確定";
const char* health(int adc) { return (adc == 0 || adc == 4095) ? "Suspect" : "Valid"; }
void setLamp(bool on) {
  lampOn = on;
  digitalWrite(ledPin, on ? LOW : HIGH);
  actionMs = millis();
  actionId++;
  observed = "不確定";
  observedMs = 0;
}
void startTest(int test) {
  scenario = test;
  trials[scenario]++;
  switched = false;
  running = true;
  // T4：初始關燈
  // T5：初始開燈
  setLamp(scenario == 5);
  startMs = millis();
  nextMs = startMs;
  Serial.println(
    "source,scenario,trial,boot_id,time_local,"
    "mono_ms,ambient_ms,lamp_ms,ambient_adc,lamp_adc,"
    "ambient_health,lamp_health,command,action_id,"
    "feedback,observed,notes"
  );
}
void setup() {
  Serial.begin(115200);
  analogReadResolution(12);
  digitalWrite(ledPin,HIGH);
  pinMode(ledPin,OUTPUT);
  snprintf(bootId,sizeof(bootId),"B%08lX",(unsigned long)esp_random());
  Serial.println("4 = Start T4");
  Serial.println("5 = Start T5");
  Serial.println("0 = Observed OFF");
  Serial.println("1 = Observed ON");
}
void loop() {
  while (Serial.available()) {
    char c=Serial.read();
    if (!running && (c=='4'||c=='5')) startTest(c-'0');
    else if (running && c=='0') { observed="滅"; observedMs=millis(); }
    else if (running && c=='1') { observed="亮"; observedMs=millis(); }
  }
  if (!running) return;
  unsigned long now=millis();
  unsigned long elapsed=now-startMs;
  if (!switched && elapsed>=10000) {setLamp(scenario==4);switched=true;}
  if (elapsed>=40000) {running=false;setLamp(false);Serial.println("TEST COMPLETE");return;}
  if ((long)(now-nextMs)>=0) {
    nextMs=now+1000;
    int ambient=analogRead(ambientPin);
    unsigned long ambientMs=millis();
    int lamp=analogRead(lampPin);
    unsigned long lampMs=millis();
    unsigned long monoMs=millis();
    Serial.printf(
      "measured,T%d,%d,%s,,%lu,%lu,%lu,"
      "%d,%d,%s,%s,%s,%lu,Unknown,%s,"
      "RGB LED替代燈具；繼電器未接；室內固定位置；"
      "未校時；命令時間=%lu；肉眼標記時間=%lu\n",
      scenario,trials[scenario],bootId,monoMs,ambientMs,lampMs,
      ambient,lamp,health(ambient),health(lamp),lampOn?"ON":"OFF",
      actionId,observed,actionMs,observedMs
    );
  }
}
