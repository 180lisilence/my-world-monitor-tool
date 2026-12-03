# MC 服务器监控面板（My World Monitor Tool）

双端 Minecraft Java 服务器实时监控工具：本地 Python 状态服务采集服务器状态与日志，纯 HTML 面板在 Windows 浏览器 / Android WebView 中复用同一份页面渲染。本地优先，数据不出内网。

## 架构

```
MC 服务器 (mc_host:mc_port, logs/latest.log)
        │ mcstatus 探测 + 日志解析
本地状态服务 mc_server.py  (0.0.0.0:service_port, /status · /logs · /config)
        │ HTTP/JSON, CORS *
面板 monitor.html（Windows 浏览器 / Android WebView 同一份）
```

## 目录结构

| 路径 | 说明 |
|---|---|
| `mc_server.py` | 本地状态服务：状态查询、日志读取翻译、TPS/内存解析 |
| `monitor.html` | 监控面板（桌面与移动端复用，改动后同步到 `MCServerPanel/app/src/main/assets/index.html`） |
| `index.html` | 项目介绍落地页（GitHub Pages） |
| `config.example.json` | 配置样例，复制为 `config.json` 后按实际填写 |
| `requirements.txt` | Python 依赖锁定 |
| `MonitorPanel/` | Windows C# 启动器源码（打开同目录 monitor.html） |
| `MCServerPanel/` | Android Studio WebView 工程，包名 `com.msll.mcpanel` |
| `test_logs.py` | 日志读取手动验证脚本 |

## 配置

优先级：环境变量 > `config.json` > 内置默认值。

| 配置项 | 环境变量 | 默认值 | 含义 |
|---|---|---|---|
| `mc_host` | `MC_HOST` | `localhost` | 被监控 MC 服务器地址 |
| `mc_port` | `MC_PORT` | `43906` | MC 服务器端口 |
| `service_port` | `SERVICE_PORT` | `8765` | 状态服务 HTTP 端口 |
| `log_file` | `LOG_FILE` | `E:\MSL\MSL\Server1\logs\latest.log` | 服务端日志路径 |
| `cache_ttl` | `CACHE_TTL` | `5` | 状态缓存秒数 |
| `log_lines` | `LOG_LINES` | `80` | 日志返回行数 |
| `query_timeout` | `QUERY_TIMEOUT` | `3` | 状态查询超时（秒） |

## HTTP 接口

| 路由 | 返回 | 说明 |
|---|---|---|
| `GET /status` | JSON | 在线状态、在线/最大人数、玩家列表、版本、延迟、`performance`（tps/memory）；离线返回 `online:false` |
| `GET /logs?lines=N` | JSON | `logs`（译文）、`raw_logs`（原文）、`total`、`performance` |
| `GET /config` | JSON | 当前服务端配置（不含日志路径敏感项之外的连接信息） |
| `GET /` | HTML | 服务自检页 |

## 运行

### Windows

```powershell
pip install -r requirements.txt
python mc_server.py
```

双击 `MC服务器监控面板.exe`（或直接打开 `monitor.html`）；`启动面板.vbs` 可后台静默拉起服务并打开面板。

### Android

保证电脑服务监听 `0.0.0.0:8765`，手机与电脑同一局域网；安装 APK 后在面板「设置」里把 API 地址填成电脑局域网地址，例如 `http://192.168.1.100:8765/status`。

## 前端设置项

- 服务器地址 / 端口：保存后外部公共查询地址随之重建。
- 刷新间隔：保存后状态定时器按新间隔重建。
- 自动翻译：关闭时日志展示原文，分类着色仍基于原文匹配。
- API 地址、手动人数、日志开关均存 `localStorage`。

## 仓库分支

- `main`：介绍页与文档（GitHub Pages 根目录）
- `windows`：Windows 端启动器、面板页、Python 服务
- `android`：Android WebView 工程、APK 与内嵌面板页

远端：https://github.com/180lisilence/my-world-monitor-tool
