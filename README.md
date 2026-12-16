# v2rayN Gemini 地区可用性批量检测工具

一个面向 Windows `v2rayN`（`velocore` 内核版）的 **Google Gemini / Antigravity 地区准入批量检测伴生工具**，提供开箱即用的桌面界面（GUI）与命令行工具（CLI）。

> **为什么需要它？**  
> 很多代理节点可以正常访问 Google / YouTube，第三方 IP 库也显示为美国/台湾，且访问 `gemini.google.com` 返回 HTTP 200，但 Google 实际将出口 IP 判定为不支持地区（如中国大陆“送中”），导致 Gemini 或 Google Antigravity 无法使用。本工具通过 **Google 自身双源免认证接口**交叉验证出口 IP 的真实地区归属，一键批量筛选真正可用的节点。

---

## 核心特性

- **免登录、免 API Key、零额度消耗**：基于 `gemini.google.com/app`（`WIZ_global_data["vXmutd"]` 与时区偏移 `rtQCxc`）+ `policies.google.com/terms`（Google 法务国家归属）双源交叉判定，不盲信 HTTP 200 或第三方 IP 库。
- **零侵入、完全隔离**：以只读方式读取本地 `v2rayN` 节点列表，检测时在独立随机本地端口启动临时 `velocore` 进程（禁用系统代理回退），绝不修改原配置、不影响正在使用的代理节点，结束或取消后自动清理全部临时进程。
- **一键测试美国节点 + 细分到美国州**：
  - 顶部一键检测全部美国节点，并附带同出口 IP 去重（降低并发触发 429 风控风险）。
  - 对通过的美国节点进一步定位具体 **美国州与城市**（如 `加州 (CA) · Los Angeles [美西✓]`、`弗吉尼亚 (VA) · Ashburn [美东✓]`），与 Gemini 返回时区交叉核验，支持按州筛选，方便固定使用同一州的稳定节点。
- **区分不同 Google AI 服务**：支持「标准模式（Gemini 网页版 / Antigravity）」、「严格模式（含 Gemini API / AI Studio，将港澳记为受限）」与「可选 API Key 增强模式（Windows DPAPI 本机账户加密存储）」。
- **清晰的状态分类与导出**：8+ 种状态配色标记（准入通过 / 地区受限 / 访问受限 / 请求受限 / 身份认证失败 / 连接失败 / 无法确定 / 未测试），支持表头排序、状态筛选、关键词搜索、判定证据查看以及导出 CSV / JSON / 仅通过节点 TXT。
- **绿色便携、跨电脑即用**：内置 `portable.flag` 便携数据目录与跨设备 `v2rayN` 自动定位，无需安装 Python。

---

## 快速开始

### 方式一：直接下载便携版（推荐，无需 Python）

1. 前往本仓库右侧 [**Releases**](../../releases) 下载最新 `v2rayN-Gemini-Checker-Portable-win64.zip`。
2. 解压到任意目录，双击运行 **`v2rayN-Gemini-Checker.exe`**。
3. 程序会自动定位本机正在运行或常见路径下的 `v2rayN` 目录（未自动找到时可手动选择）。
4. 点击顶部 **「一键测试美国节点」** 或 **「一键测试全部」**，也可在节点列表右键测试单个或多个节点。

### 方式二：从源码运行

需要 Windows 10/11 (64位) 与 Python 3.10+：

```powershell
pip install -r requirements.txt

# 启动桌面 GUI
python app.py

# 或使用命令行版（一键测美国节点 / 全量检测）
python cli.py --us-only --concurrency 6
python cli.py --all --export-csv results.csv --export-passed passed.txt
```

### 自行打包 Windows 便携版

```powershell
pip install pyinstaller
powershell -ExecutionPolicy Bypass -File scripts\build_exe.ps1
```

---

## 检测模式与状态说明

| 模式 | 适用场景 | 港澳 IP 判定 |
|---|---|---|
| **标准模式（默认）** | Gemini 网页版 / Google Antigravity（免认证） | 准入通过（附注 API 不支持提示） |
| **严格模式** | 同时需要 Gemini API / Google AI Studio（免认证） | 地区受限 |
| **API 增强模式（可选）** | 使用个人 Gemini API Key 补充校验 `/v1beta/models`（零推理消耗） | 以 API 实际返回为准 |

> **说明**：本工具仅用于检测代理出口 IP 的服务地区准入状态，不用于绕过任何服务商限制；同时请注意，Gemini / Antigravity 除出口 IP 外亦校验 Google 账号自身归属地。

---

## License

[MIT License](LICENSE)
