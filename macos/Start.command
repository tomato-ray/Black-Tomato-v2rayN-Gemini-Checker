#!/bin/zsh
cd "${0:A:h}" || exit 1
echo "Gemini 地区检测 · Clash Verge"
echo "1  仅检测当前代理"
echo "2  检测当前代理和美国节点（默认）"
echo "3  检测全部独立节点（会使用订阅流量）"
read "choice?请选择，按回车开始："
case "$choice" in
  1) mode=current ;;
  2|"") mode=us ;;
  3) mode=all ;;
  *) exit 1 ;;
esac
if ! /usr/bin/xcode-select -p >/dev/null 2>&1; then
  echo "需要 Apple 命令行工具。请在终端运行 xcode-select --install"
  read "reply?按回车关闭"
  exit 1
fi
/usr/bin/python3 -B checker.py "$mode" || echo "未完成，请确认 Clash Verge 正在运行。"
read "donekey?按回车关闭"
