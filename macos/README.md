# Gemini 地区检测 · macOS / Clash Verge Rev

社区适配版 0.1.0，供 [tomato-ray/v2rayn-gemini-checker](https://github.com/tomato-ray/v2rayn-gemini-checker) 维护者评估。沿用项目的双网页判断思路，独立实现 macOS 入口和 Clash Verge Rev 适配。没有修改 Windows 端。 

## 使用

1. 准备 Apple 命令行工具（终端运行 `xcode-select --install` 即可安装），确保系统提供 Python 3.9+、curl 和 Ruby。无需额外的 Python 包。
2. 启动 Clash Verge Rev，启用服务模式和混合端口。应用应位于 /Applications 或 ~/Applications。
3. 打开 dist 中的「Gemini 地区检测.app」。可单独把这个应用拖至「应用程序」并固定到 Dock。它会打开终端菜单。建议首次输入 1，仅检查当前代理。按回车默认批量检查美国节点，选 3 检查全部独立节点。批量检测会消耗订阅流量。
4. 应用使用本地临时签名，未经 Apple 公证。如果系统阻止打开，建议先审阅源码，再在 macos 目录中运行 `./build.sh` 重新构建，或直接运行 `zsh Start.command`。

单次结果显示在终端。批量报告保存在 `~/Library/Application Support/GeminiRegionChecker/Reports/`。报告包含节点名称，分享前请脱敏。

## 项目集成

保留 macos 目录作为独立子项目。提交源码时可排除 dist，把构建产物放在 Releases。图标源文件为 icon.swift，重绘时先创建 Region.iconset 目录，再运行 `swift icon.swift` 和 `iconutil -c icns Region.iconset`。

在 macos 目录中运行以下命令。

```sh
python3 -B -m unittest -v
python3 -B checker.py current
# 批量模式使用 us 或 all
./build.sh
```

## 判读与限制

- 从 Google 条款页读取 Country version，从 Gemini 网页读取 vXmutd 和 rtQCxc。ZZ 表示未知，时区字段只供参考。双源美国仅指两个网页一致显示美国。其他国家保留原始字段，未做完整的支持地区映射。网页字段可能变化，结果不代表账号、API 或 Antigravity 权限。
- 只读访问 Clash Verge Rev 的本机控制套接字。当前代理检测使用实时 mixed-port，实际路由取决于用户规则。批量检测读取 clash-verge.yaml 中的独立 proxies，跳过代理链和仅存在于 providers 中的节点。美国筛选依据节点名称。只使用可信的本机配置和订阅。
- 批量检测使用 Clash 自带内核和临时回环端口，默认并发 3，不更改选中节点或系统代理。临时配置含连接信息，在内核启动后删除，正常结束时清理临时目录。未使用 Google 账号、浏览器 Cookie 或 API Key。检测会向 Google 发送网页请求。
- 开发环境为 Apple Silicon、macOS 27.0、Clash Verge Rev 2.5.10。构建目标 macOS 12+，含 arm64 和 x86_64。Intel 和旧版系统尚未实机验证。当前包不包含 Windows 原版 GUI、API Key 模式和美国州定位。
