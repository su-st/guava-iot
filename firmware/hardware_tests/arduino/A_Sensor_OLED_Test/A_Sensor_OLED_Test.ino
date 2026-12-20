// A 硬體獨立感測器與 OLED 測試（待實板重新驗證）
// 不控制 GPIO18 / GPIO25；不包含正式控制或故障判定。
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include <DHT.h>

constexpr int ambientPin = 34;
constexpr int lampPin = 33;
constexpr int soilPin = 32;
constexpr int dhtPin = 27;
constexpr int sdaPin = 21;
constexpr int sclPin = 22;

DHT dht(dhtPin, DHT11);
Adafruit_SSD1306 display(128, 64, &Wire, -1);
bool oledReady = false;

bool i2cResponds(uint8_t address) {
  Wire.beginTransmission(address);
  return Wire.endTransmission() == 0;
}

void setup() {
  Serial.begin(115200);
  analogReadResolution(12);
  dht.begin();

  Wire.begin(sdaPin, sclPin);
  uint8_t address = 0;
  if (i2cResponds(0x3C)) address = 0x3C;
  else if (i2cResponds(0x3D)) address = 0x3D;

  if (address != 0) {
    oledReady = display.begin(SSD1306_SWITCHCAPVCC, address);
    if (oledReady) {
      Serial.printf("OLED address: 0x%02X\n", (unsigned int)address);
      display.clearDisplay();
      display.setTextSize(1);
      display.setTextColor(SSD1306_WHITE);
      display.setCursor(0, 0);
      display.println("GUAVA IoT");
      display.println("Sensor test");
      display.display();
    }
  }
  if (!oledReady) {
    Serial.println("OLED not found or initialization failed");
  }
}

void loop() {
  const int ambient = analogRead(ambientPin);
  const int lamp = analogRead(lampPin);
  const int soil = analogRead(soilPin);
  const float humidity = dht.readHumidity();
  const float temperature = dht.readTemperature();
  const bool dhtOK = !isnan(temperature) && !isnan(humidity);

  Serial.printf("Ambient: %d | Lamp: %d | Soil: %d",
                ambient, lamp, soil);
  if (dhtOK) {
    Serial.printf(" | Temp: %.1f C | Humidity: %.1f %%\n",
                  temperature, humidity);
  } else {
    Serial.println(" | DHT11: Read failed");
  }

  if (oledReady) {
    display.clearDisplay();
    display.setCursor(0, 0);
    display.println("GUAVA IoT");
    display.println("----------------");
    display.print("Ambient: "); display.println(ambient);
    display.print("Lamp:    "); display.println(lamp);
    display.print("Soil:    "); display.println(soil);
    display.print("Temp:    ");
    if (dhtOK) { display.print(temperature, 1); display.println(" C"); }
    else display.println("--");
    display.print("Hum:     ");
    if (dhtOK) { display.print(humidity, 1); display.println(" %"); }
    else display.println("--");
    display.display();
  }

  delay(2500);
}
