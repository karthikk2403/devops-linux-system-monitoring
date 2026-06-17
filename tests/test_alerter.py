#!/usr/bin/env python3
"""
test_alerter.py — Unit tests for alerter.py logic.
Run from the project root:  python3 tests/test_alerter.py

No external dependencies — stdlib unittest only.
"""

import importlib.util
import unittest
from pathlib import Path

_alerter_path = Path(__file__).parent.parent / "scripts" / "alerter.py"
_spec = importlib.util.spec_from_file_location("alerter", _alerter_path)
_mod  = importlib.util.module_from_spec(_spec)  # type: ignore[arg-type]
_spec.loader.exec_module(_mod)                   # type: ignore[union-attr]
evaluate      = _mod.evaluate
make_incident = _mod.make_incident


SAMPLE_CONFIG = {
    "CPU_THRESHOLD":            "85",
    "MEMORY_THRESHOLD":         "90",
    "DISK_THRESHOLD":           "85",
    "LOAD_THRESHOLD":           "2.0",
    "NET_MBPS_THRESHOLD":       "100",
    "PROCESS_COUNT_THRESHOLD":  "300",
    "ZOMBIE_THRESHOLD":         "5",
    "SEV_CRITICAL":             "CRITICAL",
    "SEV_WARNING":              "WARNING",
}

BASE_SNAP = {
    "CPU": "50", "MEMORY": "60", "DISK": "40",
    "LOAD1": "1.0", "LOAD5": "0.9", "LOAD15": "0.8",
    "NET_RX_KB": "0", "NET_TX_KB": "0",
    "TOTAL_PROCS": "150", "ZOMBIES": "0",
}


def snap(**overrides) -> dict:
    s = dict(BASE_SNAP)
    s.update(overrides)
    return s


class TestBasicThresholds(unittest.TestCase):

    def test_all_ok(self):
        self.assertEqual(evaluate(SAMPLE_CONFIG, snap()), [])

    def test_cpu_warning(self):
        incidents = evaluate(SAMPLE_CONFIG, snap(CPU="90"))
        self.assertEqual(len(incidents), 1)
        self.assertIn("CPU", incidents[0])
        self.assertIn("WARNING", incidents[0])

    def test_cpu_critical(self):
        incidents = evaluate(SAMPLE_CONFIG, snap(CPU="97"))
        self.assertIn("CRITICAL", incidents[0])

    def test_memory_breach(self):
        incidents = evaluate(SAMPLE_CONFIG, snap(MEMORY="95"))
        self.assertEqual(len(incidents), 1)
        self.assertIn("MEMORY", incidents[0])

    def test_disk_breach(self):
        incidents = evaluate(SAMPLE_CONFIG, snap(DISK="90"))
        self.assertEqual(len(incidents), 1)
        self.assertIn("DISK", incidents[0])

    def test_service_down(self):
        s = snap()
        s["SERVICE_DOWN"] = ["nginx", "redis"]
        incidents = evaluate(SAMPLE_CONFIG, s)
        self.assertEqual(len(incidents), 2)
        joined = " ".join(incidents)
        self.assertIn("nginx", joined)
        self.assertIn("redis", joined)

    def test_multiple_breaches(self):
        s = snap(CPU="92", MEMORY="95", DISK="88")
        s["SERVICE_DOWN"] = ["ssh"]
        incidents = evaluate(SAMPLE_CONFIG, s)
        self.assertEqual(len(incidents), 4)

    def test_incident_format(self):
        line = make_incident("CPU", "92%", "85%", "WARNING", "test msg")
        self.assertEqual(len(line.split("|")), 7)


class TestNewFeatures(unittest.TestCase):

    def test_load_average_warning(self):
        incidents = evaluate(SAMPLE_CONFIG, snap(LOAD1="3.5"))
        self.assertTrue(any("LOAD_AVG" in i for i in incidents))
        self.assertTrue(any("WARNING" in i for i in incidents))

    def test_load_average_critical(self):
        # > 2x threshold (2.0 * 2 = 4.0) → CRITICAL
        incidents = evaluate(SAMPLE_CONFIG, snap(LOAD1="5.0"))
        self.assertTrue(any("LOAD_AVG" in i and "CRITICAL" in i for i in incidents))

    def test_load_average_ok(self):
        incidents = evaluate(SAMPLE_CONFIG, snap(LOAD1="1.5"))
        self.assertFalse(any("LOAD_AVG" in i for i in incidents))

    def test_network_rx_breach(self):
        # threshold is 100 MB/s = 102400 KB/s
        incidents = evaluate(SAMPLE_CONFIG, snap(NET_RX_KB="110000"))
        self.assertTrue(any("NET_RX" in i for i in incidents))

    def test_network_ok(self):
        incidents = evaluate(SAMPLE_CONFIG, snap(NET_RX_KB="500", NET_TX_KB="200"))
        self.assertFalse(any("NET_" in i for i in incidents))

    def test_process_count_breach(self):
        incidents = evaluate(SAMPLE_CONFIG, snap(TOTAL_PROCS="350"))
        self.assertTrue(any("PROCESS_COUNT" in i for i in incidents))

    def test_process_count_ok(self):
        incidents = evaluate(SAMPLE_CONFIG, snap(TOTAL_PROCS="200"))
        self.assertFalse(any("PROCESS_COUNT" in i for i in incidents))

    def test_zombie_warning(self):
        incidents = evaluate(SAMPLE_CONFIG, snap(ZOMBIES="8"))
        self.assertTrue(any("ZOMBIES" in i and "WARNING" in i for i in incidents))

    def test_zombie_critical(self):
        # > 3x threshold (5 * 3 = 15) → CRITICAL
        incidents = evaluate(SAMPLE_CONFIG, snap(ZOMBIES="16"))
        self.assertTrue(any("ZOMBIES" in i and "CRITICAL" in i for i in incidents))

    def test_zombie_ok(self):
        incidents = evaluate(SAMPLE_CONFIG, snap(ZOMBIES="2"))
        self.assertFalse(any("ZOMBIES" in i for i in incidents))

    def test_all_new_breach_together(self):
        s = snap(LOAD1="6.0", NET_RX_KB="150000", TOTAL_PROCS="400", ZOMBIES="20")
        s["SERVICE_DOWN"] = ["cron"]
        incidents = evaluate(SAMPLE_CONFIG, s)
        # LOAD, NET_RX, PROCESS_COUNT, ZOMBIES, SERVICE = 5 incidents minimum
        self.assertGreaterEqual(len(incidents), 5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
