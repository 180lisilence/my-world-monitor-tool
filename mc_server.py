"""
MC服务器本地状态服务
运行后，HTML面板会从 http://localhost:8765 读取真实服务器数据

配置优先级（从高到低）：环境变量 > config.json > 内置默认值
config.json 与本脚本同目录即可，可复制 config.example.json 改名。
"""
import html
import json
import os
import re
import sys
import threading
import time
from collections import deque
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

try:
    from mcstatus import JavaServer
except ImportError:  # 允许在未装依赖时仍能启动自检页
    JavaServer = None

# ---------- 默认配置 ----------
DEFAULTS = {
    "mc_host": "localhost",
    "mc_port": 43906,
    "service_port": 8765,
    "log_file": r"E:\MSL\MSL\Server1\logs\latest.log",
    "cache_ttl": 5,
    "log_lines": 80,
    "query_timeout": 3,
}

ENV_MAP = {
    "mc_host": "MC_HOST",
    "mc_port": "MC_PORT",
    "service_port": "SERVICE_PORT",
    "log_file": "LOG_FILE",
    "cache_ttl": "CACHE_TTL",
    "log_lines": "LOG_LINES",
    "query_timeout": "QUERY_TIMEOUT",
}

# 数值配置的合法区间（越界或解析失败一律回退默认值）
INT_RANGES = {
    "mc_port": (1, 65535),
    "service_port": (1, 65535),
    "cache_ttl": (0, 3600),
    "log_lines": (1, 500),
    "query_timeout": (1, 60),
}

# 单次接口最多返回的日志行数，防止 query 传入超大值把整文件读入内存
MAX_LOG_LINES = 500


def _coerce_int(raw, default, lo, hi):
    """把原始值转成区间内的整数；失败或越界返回 default。"""
    try:
        v = int(raw)
    except (TypeError, ValueError):
        return default
    if v < lo or v > hi:
        return default
    return v


def _load_config():
    cfg = dict(DEFAULTS)
    # 1. config.json（脚本同目录）
    cfg_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
    if os.path.exists(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                user_cfg = json.load(f)
            for k in DEFAULTS:
                if k not in user_cfg or user_cfg[k] is None:
                    continue
                if k in INT_RANGES:
                    lo, hi = INT_RANGES[k]
                    cfg[k] = _coerce_int(user_cfg[k], DEFAULTS[k], lo, hi)
                else:
                    val = str(user_cfg[k]).strip()
                    cfg[k] = val or DEFAULTS[k]
        except (json.JSONDecodeError, OSError, TypeError):
            pass
    # 2. 环境变量覆盖
    for key, env_name in ENV_MAP.items():
        val = os.environ.get(env_name)
        if val is None or val == "":
            continue
        if key in INT_RANGES:
            lo, hi = INT_RANGES[key]
            cfg[key] = _coerce_int(val, DEFAULTS[key], lo, hi)
        else:
            cfg[key] = val.strip() or cfg[key]
    return cfg


CONFIG = _load_config()

# 性能解析向前扫描的日志行数（避免整文件遍历）
LOG_SCAN_LINES = 200

# MC日志常用词翻译词典
TRANSLATIONS = {
    "joined the game": "加入了游戏",
    "left the game": "离开了游戏",
    "lost connection": "连接断开",
    "Disconnected": "断开连接",
    "Starting minecraft server": "正在启动MC服务器",
    "Done (": "启动完成，耗时 ",
    "Stopping server": "正在关闭服务器",
    "Saving players": "正在保存玩家数据",
    "Saving worlds": "正在保存世界",
    "Preparing spawn area": "正在生成出生点区域",
    "Preparing start region": "正在准备启动区域",
    "Loaded": "已加载",
    "recipes": "合成配方",
    "advancements": "成就",
    "recipes loaded": "个合成配方已加载",
    "Caught exception": "捕获到异常",
    "Exception": "异常",
    "Error": "错误",
    "WARN": "警告",
    "INFO": "信息",
    "Can't keep up": "服务器卡顿，tick跟不上",
    "memory": "内存",
    "out of memory": "内存不足",
    "There are": "当前",
    "of a max of": "人在线 / 最大",
    "players": "人",
    "UUID": "唯一ID",
    "game profile": "游戏档案",
    "authentication": "身份验证",
    "logged in": "已登录",
    "Server thread": "服务器主线程",
    "Network": "网络",
    "Connection": "连接",
    "accepted": "已接受",
    "thread": "线程",
    "level": "世界",
    "Chunk": "区块",
    "Loading": "正在加载",
    "Unloading": "正在卸载",
    "Time elapsed": "已用时",
    "TPS": "TPS",
    "Memory": "内存",
    "Heap": "堆内存",
    "Non-heap": "非堆内存",
    "Classes": "类",
    "Threads": "线程",
    "all the leaks": "泄漏检测",
    "Memory Leaks detected": "检测到内存泄漏",
    "force_refresh": "强制刷新",
    "Player": "玩家",
    "ServerPlayer": "在线玩家",
    "ChunkAccess": "区块访问",
    "LevelChunk": "区块数据",
    "minecraft": "我的世界",
    # —— 补充常见日志词条 ——
    "joined the server": "加入了服务器",
    "kicked": "被踢出",
    "has been kicked": "已被踢出",
    "banned": "被封禁",
    "timed out": "连接超时",
    "Timed out": "连接超时",
    "Disconnecting": "正在断开连接",
    "Connection refused": "连接被拒绝",
    "Unknown host": "无法解析域名",
    "Reloading": "正在重载",
    "Reloading complete": "重载完成",
    "Unloading chunk": "卸载区块",
    "Loading chunk": "加载区块",
    "Freeing memory": "释放内存",
    "Forcing reload": "强制重载",
    "took": "耗时",
    "elapsed": "已用时",
    "ping": "延迟",
    "pong": "回包",
    "Read": "读取",
    "Write": "写入",
    "chat": "聊天",
    "chatted": "发言",
    "whisper": "私信",
    "dead": "死亡",
    "slain": "击杀",
    "drowned": "溺亡",
    "fell": "坠落",
    "exploded": "爆炸",
    "respawned": "重生",
    "teleported": "传送",
    "Spawn": "出生点",
    "worldborder": "世界边界",
    "server properties": "服务器属性",
    "white-list": "白名单",
    "whitelist": "白名单",
    "offline-mode": "离线模式",
    "online-mode": "正版模式",
    "version": "版本",
}

cache = {"data": None, "ts": 0}
_cache_lock = threading.Lock()


def translate_line(line):
    """简单的MC日志中英翻译"""
    result = line
    # 按词典长度从长到短替换，避免短词覆盖长词
    for en, zh in sorted(TRANSLATIONS.items(), key=lambda x: -len(x[0])):
        result = result.replace(en, zh)
    return result


def _to_mb(num_str, unit):
    """把带单位的内存数值换算成 MB。"""
    try:
        v = float(num_str)
    except ValueError:
        return None
    unit = unit.lower()
    if unit in ("g", "gb", "gib"):
        return round(v * 1024, 1)
    if unit in ("m", "mb", "mib"):
        return round(v, 1)
    if unit in ("k", "kb", "kib"):
        return round(v / 1024, 1)
    return round(v, 1)


def parse_performance(lines):
    """从日志尾部扫描最近的 TPS 与内存数据。解析不到返回 None。"""
    tps = None
    memory = None
    # 从后往前扫，取最后一次出现的有效读数
    for line in reversed(lines[-LOG_SCAN_LINES:]):
        if tps is None:
            m = re.search(
                r"(?:TPS|Tick rate|Current TPS)[:：]\s*"
                r"([0-9]+(?:\.[0-9]+)?)(?:\s*[,/]\s*([0-9]+(?:\.[0-9]+)?))?"
                r"(?:\s*[,/]\s*([0-9]+(?:\.[0-9]+)?))?",
                line,
            )
            if m:
                vals = [g for g in m.groups() if g is not None]
                tps = {
                    "one_min": float(vals[0]) if len(vals) >= 1 else None,
                    "five_min": float(vals[1]) if len(vals) >= 2 else None,
                    "fifteen_min": float(vals[2]) if len(vals) >= 3 else None,
                }
        if memory is None:
            used = total = None
            # 严格格式：带单位，如 Used memory: 123.4MiB / 456.7MiB
            m = re.search(
                r"(?:Memory|Heap|Used memory)[:：]\s*"
                r"([0-9]+(?:\.[0-9]+)?)\s*(KiB|MiB|GiB|KB|MB|GB|k|m|g)\s*/\s*"
                r"([0-9]+(?:\.[0-9]+)?)\s*(KiB|MiB|GiB|KB|MB|GB|k|m|g)",
                line,
            )
            if m:
                used = _to_mb(m.group(1), m.group(2))
                total = _to_mb(m.group(3), m.group(4))
            else:
                # 宽松格式：数值/数值，单位可省略，默认 MB
                m = re.search(
                    r"(?:Memory|Heap|Used memory)[:：]\s*"
                    r"([0-9]+(?:\.[0-9]+)?)\s*/\s*([0-9]+(?:\.[0-9]+)?)",
                    line,
                )
                if m:
                    used = _to_mb(m.group(1), "MB")
                    total = _to_mb(m.group(2), "MB")
            if used is not None and total and total > 0:
                # 读数偶发 used>total（采集时刻错位），封顶到 total，避免百分比超过 100
                used = min(used, total)
                memory = {
                    "used_mb": used,
                    "total_mb": total,
                    "percent": round(min(used / total * 100, 100), 1),
                }
        if tps and memory:
            break
    return {"tps": tps, "memory": memory}


def _clamp_lines(lines):
    """把请求行数收敛到合法区间；None 用默认值，0/负数/超大值回退或封顶。"""
    if lines is None:
        return CONFIG["log_lines"]
    return _coerce_int(lines, CONFIG["log_lines"], 1, MAX_LOG_LINES)


def _tail_lines(path, n):
    """流式读取文件尾部 n 行，不全量载入内存；返回 (尾部行列表, 总行数)。"""
    tail = deque(maxlen=n)
    total = 0
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            total += 1
            tail.append(line.rstrip("\n"))
    return list(tail), total


def _tail_log_lines(n):
    try:
        lines, _ = _tail_lines(CONFIG["log_file"], n)
        return lines
    except OSError:
        return []


def get_logs(lines=None):
    n = _clamp_lines(lines)
    # 性能解析需要扫描尾部一段历史，保留行数取 max(请求行数, 扫描窗口)
    keep = max(n, LOG_SCAN_LINES)
    try:
        tail_all, total = _tail_lines(CONFIG["log_file"], keep)
        tail = [l.rstrip() for l in tail_all[-n:]]
        translated = [translate_line(l) for l in tail]
        perf = parse_performance(tail_all)
        return {
            "logs": translated,
            "raw_logs": tail,
            "total": total,
            "performance": perf,
        }
    except Exception as e:
        # 内部异常细节仅输出到服务端 stderr，不回显给客户端，避免泄露路径/堆栈
        print("读取日志失败:", repr(e), file=sys.stderr)
        return {"logs": [], "raw_logs": [], "error": "日志读取失败",
                "performance": {"tps": None, "memory": None}}


def get_status():
    global cache
    with _cache_lock:
        if cache["data"] and time.time() - cache["ts"] < CONFIG["cache_ttl"]:
            return cache["data"]
    if JavaServer is None:
        return {"online": False, "error": "mcstatus 未安装：pip install mcstatus"}
    try:
        s = JavaServer.lookup(f"{CONFIG['mc_host']}:{CONFIG['mc_port']}",
                              timeout=CONFIG["query_timeout"])
        status = s.status()
        players = getattr(status, "players", None)
        sample = getattr(players, "sample", None) or []
        data = {
            "online": True,
            "players": {
                "online": getattr(players, "online", 0) or 0,
                "max": getattr(players, "max", 0) or 0,
                "list": [p.name for p in sample if getattr(p, "name", None)],
            },
            "version": {
                "name_clean": getattr(getattr(status, "version", None), "name", "未知"),
            },
            "ping": round(status.latency, 1) if status.latency is not None else None,
            "performance": parse_performance(_tail_log_lines(LOG_SCAN_LINES)),
        }
        with _cache_lock:
            cache = {"data": data, "ts": time.time()}
        return data
    except Exception as e:
        # 内部异常细节仅输出到服务端 stderr，不回显给客户端，避免泄露连接串/路径
        print("查询服务器失败:", repr(e), file=sys.stderr)
        return {"online": False, "error": "无法连接服务器"}


class Handler(BaseHTTPRequestHandler):
    def _send_json(self, obj, status=200):
        try:
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            # 客户端提前断开，不影响后续请求
            pass

    def _route(self, path, query):
        if path == "/status":
            self._send_json(get_status())
        elif path == "/logs":
            raw = query["lines"][0] if "lines" in query else None
            self._send_json(get_logs(raw))
        elif path == "/config":
            self._send_json({
                "mc_host": CONFIG["mc_host"],
                "mc_port": CONFIG["mc_port"],
                "service_port": CONFIG["service_port"],
                "cache_ttl": CONFIG["cache_ttl"],
                "log_lines": CONFIG["log_lines"],
            })
        elif path == "/":
            safe_host = html.escape(str(CONFIG["mc_host"]))
            safe_port = html.escape(str(CONFIG["mc_port"]))
            safe_service = html.escape(str(CONFIG["service_port"]))
            body = (
                f"<h1>MC状态服务运行中</h1>"
                f"<p>端口: {safe_service}</p>"
                f"<p>MC服务器: {safe_host}:{safe_port}</p>"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass
        else:
            self.send_response(404)
            self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        try:
            self._route(parsed.path, query)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            print("处理请求失败:", repr(e), file=sys.stderr)
            self._send_json({"online": False, "error": "服务内部错误"}, status=500)

    def log_message(self, format, *args):
        pass  # 静默日志


if __name__ == "__main__":
    print(f"MC状态服务已启动: http://localhost:{CONFIG['service_port']}")
    print(f"查询目标: {CONFIG['mc_host']}:{CONFIG['mc_port']}")
    print(f"日志文件: {CONFIG['log_file']}")
    print("按 Ctrl+C 停止")
    server = HTTPServer(("0.0.0.0", CONFIG["service_port"]), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n服务已停止")
