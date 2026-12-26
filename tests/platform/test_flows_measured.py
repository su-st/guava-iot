"""公開的實測流程不可帶真實開機編號、IP、權杖，燈控須上鎖，網頁與 LINE 文字須和來源檔一致。"""
import json, re, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEXT = (ROOT / "node-red/flows.measured.json").read_text(encoding="utf8")
NODES = {n["id"]: n for n in json.loads(TEXT)}


class MeasuredFlow(unittest.TestCase):
    def test_no_private_values(self):
        self.assertEqual(set(re.findall(r"dev-[0-9a-f]{32}", TEXT)), {"dev-" + "0" * 32})
        self.assertIsNone(re.search(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", TEXT))
        self.assertIsNone(re.search(r"Bearer [A-Za-z0-9+/=]{20,}", TEXT))
        self.assertFalse([i for i, n in NODES.items() if "credentials" in n])

    def test_command_locked(self):
        self.assertIn("if (true) return null;", NODES["c200000000000040"]["func"])
        self.assertIn("if (true) return no(403, 'locked')", NODES["c400000000000019"]["func"])

    def test_same_as_sources(self):
        self.assertEqual(NODES["c400000000000003"]["template"], (ROOT / "node-red/ui/v3.html").read_text(encoding="utf8"))
        policy = (ROOT / "node-red/notify/policy.cjs").read_text(encoding="utf8")
        words = re.findall(r"'([^'\n]*[\u4e00-\u9fff][^'\n]*)'", policy)
        self.assertTrue(words)
        self.assertEqual([w for w in words if w not in NODES["a124000000000004"]["func"]], [])


if __name__ == "__main__":
    unittest.main()
