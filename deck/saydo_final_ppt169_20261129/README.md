# 决赛答辩 PPT（14 页，7 分钟）

沿用初赛 PPT（`../saydo_defense_ppt169_20261101`）的风格，按赛题三项核心技术要求组织：方案总览、权限分级、安全机制、意图理解与任务规划、证据与落地，末页放公众号和安卓 App 二维码、网页版网址。

| 路径 | 内容 |
|---|---|
| `design_spec.md`、`spec_lock.md` | 设计规范与锁定值 |
| `svg_output/` | 14 页源 SVG |
| `notes/total.md` | 7 分钟演讲稿（约 1,860 字），导出时拆进每页备注；可读版在 `docs/17-决赛答辩PPT演讲稿.md` |
| `sources/capture/` | 演示截图脚本 |

## 重新生成

1. 截图（`images/` 不入库）。先构建答辩演示 `dist/demo/言行答辩演示.html`，再运行：

   ```bash
   node sources/capture/crop.mjs sources/capture/specs.json <输出目录>
   node sources/capture/admin_cap.mjs <输出目录>/admin_hashchain.png
   ```

   脚本按聊天消息块截图，不带手机圆角，对话完整。截完把上下背景裁掉，再各补 48 px 留白（后台图补 40 px），放进 `images/`。`logo.png` 取自 `apps/web/public/icons/icon-512.png`；两个二维码取自答辩演示的 `apps/web/demo/assets/`，存为 `wechat_mp_qr.jpg` 和 `android_qr.png`。

2. 导出：流程同 `../README.md` 第 3、4 步，项目路径换成本目录，输出文件名用 `言行SayDo-决赛答辩PPT.pptx`。
