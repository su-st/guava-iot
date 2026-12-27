// Grove Capacitive Moisture Sensor (Corrosion Resistant)
// ESP32 Dev Module, GPIO32 (ADC1), 3.3V sensor power.
// Standalone test. No relay / Wi-Fi / NVS writes.
const int SOIL_PIN = 32;

void setup() {
    Serial.begin(115200);
    analogReadResolution(12);
    analogSetPinAttenuation(SOIL_PIN, ADC_11db);
    Serial.println("Grove Capacitive Soil Sensor Test");
    Serial.println("mono_ms,soil_raw,soil_mv");
}

void loop() {
    int raw = analogRead(SOIL_PIN);
    uint32_t mv = analogReadMilliVolts(SOIL_PIN);
    Serial.print(millis());
    Serial.print(",");
    Serial.print(raw);
    Serial.print(",");
    Serial.println(mv);
    delay(1000);
}
