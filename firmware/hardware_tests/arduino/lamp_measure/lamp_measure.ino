// 第二塊板：控制繼電器，同時量兩顆光敏的最小與最大值
// 跳帽必須在 H，只接低壓 LED。序列埠 115200
// 1 = 開燈，0 = 關燈，r = 清除最小最大值，重新開始記

const int RELAY_PIN = 25;
const int ENV_PIN   = 34;   // 環境光敏，還沒接就不用看這欄
const int LAMP_PIN  = 33;   // 燈旁光敏

int envMin, envMax, lampMin, lampMax;
unsigned long startMs = 0, lastMs = 0;
bool lampOn = false;

void resetStat() {
  envMin = lampMin = 4095;
  envMax = lampMax = 0;
  startMs = millis();
  Serial.println("--- 重新開始記 ---");
}

void setup() {
  digitalWrite(RELAY_PIN, LOW);
  pinMode(RELAY_PIN, OUTPUT);
  digitalWrite(RELAY_PIN, LOW);

  Serial.begin(115200);
  delay(300);
  analogReadResolution(12);
  Serial.println();
  Serial.println("LAMP MEASURE, boot = OFF");
  Serial.println("1 = ON, 0 = OFF, r = 重新記");
  resetStat();
}

void loop() {
  if (Serial.available()) {
    char c = Serial.read();
    if (c == '1' || c == '0') {
      lampOn = (c == '1');
      digitalWrite(RELAY_PIN, lampOn ? HIGH : LOW);
      delay(500);          // 等燈穩定再開始記
      resetStat();
    } else if (c == 'r') {
      resetStat();
    }
  }

  if (millis() - lastMs < 500) return;
  lastMs = millis();

  int env = analogRead(ENV_PIN);
  int lamp = analogRead(LAMP_PIN);
  if (env < envMin) envMin = env;
  if (env > envMax) envMax = env;
  if (lamp < lampMin) lampMin = lamp;
  if (lamp > lampMax) lampMax = lamp;

  Serial.printf("%3lu 秒 燈=%s  燈旁=%4d (最小 %4d 最大 %4d)  環境=%4d (最小 %4d 最大 %4d)\n",
                (millis() - startMs) / 1000, lampOn ? "ON " : "OFF",
                lamp, lampMin, lampMax, env, envMin, envMax);
}
