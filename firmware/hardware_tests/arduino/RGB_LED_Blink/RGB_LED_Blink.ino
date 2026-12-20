const int lampPin = 18;
void setup() {
  Serial.begin(115200);
  digitalWrite(lampPin, HIGH);
  pinMode(lampPin, OUTPUT);
}
void loop() {
  digitalWrite(lampPin, LOW);
  Serial.println("Lamp command: ON");
  delay(5000);
  digitalWrite(lampPin, HIGH);
  Serial.println("Lamp command: OFF");
  delay(5000);
}
