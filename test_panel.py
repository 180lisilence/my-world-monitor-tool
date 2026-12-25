"""
MC 状态服务离线自动化测试（不依赖真实 MC 服务器、不依赖 mcstatus）。

运行：
    python -m unittest test_panel -v
或：
    python test_panel.py

覆盖：配置加载与环境变量覆盖、日志翻译、内存单位换算、
TPS/内存解析（严格/宽松/缺失）、日志文件缺失兜底、离线状态返回。
"""
import json
import os
import tempfile
import unittest

import mc_server


class TestConfig(unittest.TestCase):
    def setUp(self):
        self.saved = dict(mc_server.CONFIG)

    def tearDown(self):
        mc_server.CONFIG.update(self.saved)

    def test_defaults_present(self):
        for key in mc_server.DEFAULTS:
            self.assertIn(key, mc_server.CONFIG)

    def test_env_override_int(self):
        os.environ["SERVICE_PORT"] = "9123"
        os.environ["MC_HOST"] = "127.0.0.1"
        try:
            cfg = mc_server._load_config()
            self.assertEqual(cfg["service_port"], 9123)
            self.assertEqual(cfg["mc_host"], "127.0.0.1")
        finally:
            os.environ.pop("SERVICE_PORT", None)
            os.environ.pop("MC_HOST", None)

    def test_env_int_invalid_falls_back(self):
        os.environ["CACHE_TTL"] = "not-a-number"
        try:
            cfg = mc_server._load_config()
            # 解析失败时保留 config.json / 默认值，不抛异常
            self.assertIsInstance(cfg["cache_ttl"], int)
        finally:
            os.environ.pop("CACHE_TTL", None)

    def test_config_json_override(self):
        with tempfile.TemporaryDirectory() as d:
            cfg_path = os.path.join(d, "config.json")
            with open(cfg_path, "w", encoding="utf-8") as f:
                json.dump({"mc_port": 25565, "log_lines": 120}, f)
            # 临时把脚本目录指向临时目录：_load_config 用 __file__ 目录
            orig_file = mc_server.__file__
            try:
                mc_server.__file__ = os.path.join(d, "mc_server.py")
                cfg = mc_server._load_config()
            finally:
                mc_server.__file__ = orig_file
            self.assertEqual(cfg["mc_port"], 25565)
            self.assertEqual(cfg["log_lines"], 120)


class TestTranslate(unittest.TestCase):
    def test_known_phrase(self):
        out = mc_server.translate_line("Steve joined the game")
        self.assertIn("加入了游戏", out)

    def test_long_phrase_wins(self):
        # 长词优先，避免短词先替换破坏长句
        line = "Done (3.2s)! Server started"
        out = mc_server.translate_line(line)
        self.assertIn("启动完成", out)

    def test_unknown_line_kept(self):
        line = "some random line without dictionary words"
        self.assertEqual(mc_server.translate_line(line), line)


class TestMemoryUnit(unittest.TestCase):
    def test_mb(self):
        self.assertEqual(mc_server._to_mb("512", "MB"), 512.0)

    def test_gib_to_mb(self):
        self.assertEqual(mc_server._to_mb("1", "GiB"), 1024.0)

    def test_kib_to_mb(self):
        self.assertEqual(mc_server._to_mb("2048", "KiB"), 2.0)

    def test_invalid_number(self):
        self.assertIsNone(mc_server._to_mb("abc", "MB"))


class TestParsePerformance(unittest.TestCase):
    def test_tps_three_values(self):
        lines = ["[12:00:00] [Server thread/INFO]: TPS: 20.0, 19.9, 19.8"]
        perf = mc_server.parse_performance(lines)
        self.assertIsNotNone(perf["tps"])
        self.assertEqual(perf["tps"]["one_min"], 20.0)
        self.assertEqual(perf["tps"]["five_min"], 19.9)
        self.assertEqual(perf["tps"]["fifteen_min"], 19.8)

    def test_memory_strict(self):
        lines = ["[12:00:00] [Server thread/INFO]: Used memory: 256.0MiB / 1024.0MiB"]
        perf = mc_server.parse_performance(lines)
        mem = perf["memory"]
        self.assertEqual(mem["used_mb"], 256.0)
        self.assertEqual(mem["total_mb"], 1024.0)
        self.assertEqual(mem["percent"], 25.0)

    def test_memory_loose_no_unit(self):
        lines = ["[12:00:00] [Server thread/INFO]: Memory: 300/600"]
        perf = mc_server.parse_performance(lines)
        self.assertEqual(perf["memory"]["used_mb"], 300.0)
        self.assertEqual(perf["memory"]["total_mb"], 600.0)

    def test_empty_lines(self):
        perf = mc_server.parse_performance([])
        self.assertIsNone(perf["tps"])
        self.assertIsNone(perf["memory"])

    def test_latest_value_wins(self):
        lines = [
            "TPS: 10.0, 10.0, 10.0",
            "TPS: 20.0, 20.0, 20.0",
        ]
        perf = mc_server.parse_performance(lines)
        self.assertEqual(perf["tps"]["one_min"], 20.0)


class TestLogsFallback(unittest.TestCase):
    def setUp(self):
        self.saved = dict(mc_server.CONFIG)

    def tearDown(self):
        mc_server.CONFIG.update(self.saved)

    def test_missing_log_file_no_raise(self):
        mc_server.CONFIG["log_file"] = os.path.join(tempfile.gettempdir(),
                                                     "nonexistent_mc_panel_log_xyz.log")
        r = mc_server.get_logs()
        self.assertEqual(r["logs"], [])
        self.assertEqual(r["raw_logs"], [])
        self.assertIsNotNone(r["performance"])

    def test_log_file_reads_tail(self):
        with tempfile.NamedTemporaryFile("w", suffix=".log", delete=False, encoding="utf-8") as f:
            for i in range(5):
                f.write("[12:00:0%d] [Server thread/INFO]: Player%d joined the game\n" % (i, i))
            path = f.name
        try:
            mc_server.CONFIG["log_file"] = path
            r = mc_server.get_logs(lines=3)
            self.assertEqual(len(r["raw_logs"]), 3)
            self.assertGreaterEqual(r["total"], 5)
        finally:
            os.unlink(path)


class TestStatusFallback(unittest.TestCase):
    def test_offline_when_mcstatus_missing(self):
        saved = mc_server.JavaServer
        try:
            mc_server.JavaServer = None
            r = mc_server.get_status()
            self.assertFalse(r["online"])
            self.assertIn("error", r)
        finally:
            mc_server.JavaServer = saved

    def test_lookup_failure_is_offline(self):
        # 本机未装 mcstatus 时走 None 分支；若已装，指向不可达地址也应离线不崩
        saved = mc_server.CONFIG["mc_host"]
        mc_server.CONFIG["mc_host"] = "127.0.0.1"
        mc_server.CONFIG["mc_port"] = 1
        mc_server.CONFIG["query_timeout"] = 1
        try:
            r = mc_server.get_status()
            self.assertFalse(r["online"])
        finally:
            mc_server.CONFIG["mc_host"] = saved


class TestCoerceInt(unittest.TestCase):
    def test_within_range(self):
        self.assertEqual(mc_server._coerce_int(120, 80, 1, 500), 120)

    def test_out_of_range_falls_back(self):
        self.assertEqual(mc_server._coerce_int(70000, 8765, 1, 65535), 8765)
        self.assertEqual(mc_server._coerce_int(-3, 80, 1, 500), 80)

    def test_non_numeric_falls_back(self):
        self.assertEqual(mc_server._coerce_int("x", 80, 1, 500), 80)
        self.assertEqual(mc_server._coerce_int(None, 80, 1, 500), 80)


class TestParsePerformanceEdge(unittest.TestCase):
    def test_memory_used_exceeds_total_capped(self):
        lines = ["[12:00:00] Used memory: 900.0MiB / 800.0MiB"]
        perf = mc_server.parse_performance(lines)
        mem = perf["memory"]
        self.assertEqual(mem["used_mb"], 800.0)
        self.assertLessEqual(mem["percent"], 100)


class TestLinesClamp(unittest.TestCase):
    def setUp(self):
        self.saved = dict(mc_server.CONFIG)

    def tearDown(self):
        mc_server.CONFIG.update(self.saved)

    def _make_log(self, n=10):
        with tempfile.NamedTemporaryFile("w", suffix=".log", delete=False, encoding="utf-8") as f:
            for i in range(n):
                f.write("[12:00:0%d] INFO: Player%d joined the game\n" % (i % 10, i))
            return f.name

    def test_zero_negative_huge_lines_do_not_break(self):
        path = self._make_log(10)
        try:
            mc_server.CONFIG["log_file"] = path
            for bad in (0, -5, 999999):
                r = mc_server.get_logs(lines=bad)
                self.assertEqual(r["total"], 10)
                self.assertTrue(r["raw_logs"])
                self.assertLessEqual(len(r["raw_logs"]), mc_server.MAX_LOG_LINES)
        finally:
            os.unlink(path)

    def test_config_json_bad_type_falls_back(self):
        with tempfile.TemporaryDirectory() as d:
            cfg_path = os.path.join(d, "config.json")
            with open(cfg_path, "w", encoding="utf-8") as f:
                json.dump({"mc_port": "abc", "log_lines": "x"}, f)
            orig_file = mc_server.__file__
            try:
                mc_server.__file__ = os.path.join(d, "mc_server.py")
                cfg = mc_server._load_config()
            finally:
                mc_server.__file__ = orig_file
            self.assertIsInstance(cfg["mc_port"], int)
            self.assertEqual(cfg["mc_port"], mc_server.DEFAULTS["mc_port"])
            self.assertEqual(cfg["log_lines"], mc_server.DEFAULTS["log_lines"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
