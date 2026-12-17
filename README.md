# Black Tomato (`v2rayN-Gemini-Checker`)

**Black Tomato**（原名 `v2rayN-Gemini-Checker`）是一款面向 **Windows (`v2rayN` · Black Tomato v1.5.1)** 的 **Google Gemini / Antigravity 地区准入批量检测、美国细分州定位与后台热切换控制台**；仓库同时收录社区适配的 **macOS (`Clash Verge Rev` · Gemini 地区检测 v0.1.0)** 子项目。

> **为什么需要它？**  
> 很多代理节点可以正常访问 Google / YouTube，第三方 IP 库也显示为美国/台湾，且访问 `gemini.google.com` 返回 HTTP 200，但 Google 实际将出口 IP 判定为不支持地区（如中国大陆“送中”），导致 Gemini 或 Google Antigravity 无法使用。本工具通过 **Google 自身双源免认证接口**交叉验证出口 IP 的真实地区归属，一键筛选真正可用的节点。

---

## 仓库目录与平台区分

| 平台与名称 | 对应代理客户端 | 源码目录 | Releases 压缩包 | 核心特性 |
|---|---|---|---|---|
| **Black Tomato (`v1.5.1`)** · Windows 版 | `v2rayN`（`velocore` 内核版） | 仓库根目录（`app.py` / `cli.py` / `src/`） | `BlackTomato-Portable-win64.zip` | PyQt6 现代界面、CLI、快速推荐、热切换直连、v2rayN 后台静默托管、美国 50 州定位、按需 IP 纯净度评估 |
| **Gemini 地区检测 (`v0.1.0`)** · macOS 版 | `Clash Verge Rev` | [`macos/`](macos/) 子目录（详见 [macos/README.md](macos/README.md)） | `Gemini-Region-Checker-macOS-ClashVerge-v0.1.0.zip` | 零第三方 Python 依赖、`Gemini 地区检测.app` 菜单入口、支持当前代理 / 美国节点 / 全量独立节点检测并输出报告 |

---

## 一、Windows 版：Black Tomato (`v1.5.1`)

### 核心特性

1. **Google 原生双源地区准入检测（免登录、免 API Key、零额度消耗）**
   - 流式抓取 `gemini.google.com/app`（提取 `WIZ_global_data["vXmutd"]` 国家码与 `rtQCxc` 时区偏移，命中关键字段即中断传输，约 150KB）并与 `policies.google.com/terms?hl=en`（`Country version`）交叉互验，不盲信 HTTP 200 或第三方 IP 库。
   - 细分为 **9 种状态**（准入通过 / 地区受限 / 访问受限 / 请求受限 / 身份认证失败 / 连接失败 / 无法确定 / 未测试 / 检测中）。
   - 支持 **3 种检测模式**：标准模式（Gemini 网页版 / Antigravity）、严格模式（含 Gemini API / AI Studio，将港澳记为受限）、API 增强模式（可选 Windows DPAPI 加密存储个人 Gemini API Key）。
2. **高速单波并发与隔离沙盒内核**
   - 只读读取 `v2rayN` 配置（`binConfigs/velo-nodes.conf`、`guiConfigs/guiNDB.db`、`guiConfigs/guiNConfig.json`），为每个待测节点动态分配本地端口并启动无 GeoIP 负载的隔离 `velocore` 临时进程，完全不修改原配置、不影响当前正在使用的代理连接。
   - 单波全并发 + 同出口 IP 抢占去重（提速并减少触发 429 风控）。
3. **美国 50 州 + DC 细分定位与时区核验**
   - 对美国节点进一步定位具体 **州与城市**（如 `加州 (CA) · Los Angeles`、`弗吉尼亚 (VA) · Ashburn`），与 Google `rtQCxc` 返回时区核验一致性，支持按州下拉筛选。
4. **分区视图、本地常用记录与「⚡ 快速推荐」**
   - 加载时自动将美国节点聚拢在前、其他地区在后（按延迟升序）；顶部提供「`全部节点`」「`★ 常用`」「`仅美国`」「`其他地区`」四个分区标签。
   - 默认每次启动或「刷新重置」均同步最新节点并重置测试状态，同时持久保留本地收藏与连接使用次数（`data/usage_stats.json`）。
   - **⚡ 快速推荐**：按 **常用节点 → 美国节点 → 其他地区节点** 三层瀑布顺序并发探测，命中首个可用节点立即停止并弹窗支持一键连接或「换一个推荐」。
5. **一键热切换与 v2rayN 后台静默托管**
   - 顶部状态胶囊实时同步 `v2rayN` 运行状态；若未启动可自动在后台静默拉起并隐藏其任务栏主窗口（代理内核与系统托盘照常运行）。
   - 表格双击或右键即可通过本地 `velocore` 控制接口（`PUT /proxies/proxy`）毫秒级热切换连接节点，日常无需切回 `v2rayN` 界面。
6. **按需 IP 纯净度评估（独立附属功能）**
   - 仅在选中节点点击「纯净度测试」时单独执行，不拖慢日常 Gemini 检测。
   - 结合 `proxycheck.io v2`、`ip-api.com`、`api.ipapi.is`（rDNS/ASN）与**实测 Google Search `/sorry/` 探针**给出 0–100 综合评分与类型（住宅家宽 / 机房 / VPN），并与 Gemini 检测结果**双向独立保留**（先测任意一项再测另一项均不会丢失）。

### Windows 快速开始

#### 方式 1：直接下载绿色便携版（推荐，无需 Python）
1. 前往 [**Releases**](../../releases) 下载最新 `BlackTomato-Portable-win64.zip` 并解压到任意目录。
2. 双击运行 **`BlackTomato.exe`**，程序会自动定位本机运行中或常见路径下的 `v2rayN` 目录（内置 `portable.flag`，配置保存在同级 `data/` 下，可随文件夹拷贝到其他电脑使用）。
3. 点击 **「⚡ 快速推荐」** 数秒锁定可用节点并一键直连，或点击 **「测美国」** / **「测全部」** 批量筛选。

#### 方式 2：从源码运行与自行打包
需要 Windows 10/11 (64 位) 与 Python 3.10+：

```powershell
pip install -r requirements.txt

# 启动桌面 GUI
python app.py

# 命令行版：快速推荐 / 仅测美国节点 / 全量检测并导出
python cli.py --recommend
python cli.py --us-only --concurrency 12 --export-csv us_results.csv --export-passed passed.txt
python cli.py --all --mode strict_api --export-json detail.json

# 自行打包 Windows 便携版（生成于 release/）
pip install pyinstaller
powershell -ExecutionPolicy Bypass -File scripts\build_exe.ps1
```

---

## 二、macOS 版：Gemini 地区检测 (`Clash Verge Rev` · v0.1.0)

本版本由金sir提供。
位于 [`macos/`](macos/) 子目录（保持原名），沿用相同的 Google 双源网页判定思路，专为 **macOS + Clash Verge Rev** 独立适配实现（零第三方 Python 依赖，仅使用 macOS 系统 Python 3、curl 与 Ruby）。

- **支持模式**：仅检测当前代理（实时 `mixed-port`）、批量检测美国节点（独立隔离 `verge-mihomo` 临时内核与端口，不改变当前节点与系统代理）、批量检测全部独立节点。
- **使用方式**：
  1. 前往 [**Releases**](../../releases) 下载 `Gemini-Region-Checker-macOS-ClashVerge-v0.1.0.zip`，解压运行 `Gemini 地区检测.app`；
  2. 或进入 [`macos/`](macos/) 目录审阅源码后运行 `./build.sh` 自行构建，或直接执行 `zsh Start.command` / `python3 -B checker.py [current|us|all]`。
  3. 详细说明与限制请参阅：[macos/README.md](macos/README.md)。

---

## 测试

```powershell
# 运行 Windows 模块与 GUI 单元测试
pytest tests -v

# 在 macOS 上运行解析与汇总单元测试
python3 -B -m unittest discover -s macos -p "test_*.py" -v
```

> **安全与隐私提示**：  
> - 本工具仅用于检测代理出口 IP 的服务地区准入状态，不用于绕过任何服务商限制；同时请注意，Gemini / Antigravity 除出口 IP 外亦校验 Google 账号自身归属地。  
> - 若在本地使用 Windows 版保存过个人 Gemini API Key（经本机 DPAPI 加密）或常用节点使用记录，向外分享程序文件夹前请先清空 `data/` 目录；macOS 批量报告保存于 `~/Library/Application Support/GeminiRegionChecker/Reports/`，分享前请注意对节点名称脱敏。
> - 本项目由antigravity辅助开发。

---

## License

[MIT License](LICENSE)
