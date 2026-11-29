<!-- ppt-master-schema: spec-lock/v1 -->
# Execution Lock

## canvas
- viewBox: 0 0 1280 720
- format: PPT 16:9

## communication
- primary_language: zh-CN
- audience: 银行 AI 智能体比赛决赛评委，熟悉手机银行业务与风控，刚看完现场演示
- objective: 7 分钟内接在 HTML 演示之后，按赛题三项核心技术要求讲清为什么这样设计、靠什么做到、凭什么可信
- core_message: 大模型只负责听懂和规划，资金动作交给确定性系统和分级核身；言出必行，行必有据
- consumption_mode: presentation

## mode
- mode: custom
- mode_behavior: 简报式证据陈述：标题即结论，3–5 条要点在一侧，截图或矢量图做证据在另一侧；按内容分节，场景墙快速带过，关键页讲透。

## visual_style
- visual_style: custom
- visual_style_behavior: 白底与浅灰面板分层，品牌红只用于短竖条、节标签、关键数字和主节点；圆角 12 浅灰卡片承载要点，截图放在细边框白色圆角框；架构、DAG、链路用原生矩形与箭头重绘；风险用柔和绿黄红小圆点与浅底标；无渐变、无装饰图案，留白充足。

## colors
- background: #FFFFFF
- secondary_bg: #F5F6F8
- primary: #C8102E
- accent: #A30D25
- secondary_accent: #FCEBEE
- body_text: #1F2329
- secondary_text: #646A73
- divider: #E5E6EB
- risk_green: #2F9E6E
- risk_green_bg: #E8F5EE
- risk_yellow: #D99A1E
- risk_yellow_bg: #FFF5DC
- risk_red: #D9534F
- risk_red_bg: #FDECEC

## typography
- font_family: "PingFang SC", Arial, sans-serif
- title_family: "PingFang SC", Arial, sans-serif
- body_family: "PingFang SC", Arial, sans-serif
- body: 20
- title: 36
- subtitle: 24
- annotation: 15
- lead: 22
- footnote: 13
- cover_title: 64
- hero: 44
- tag: 14

## icons
- library: tabler-outline
- stroke_width: 2
- inventory: user, users, heart, cake, gift, wallet, credit-card, lock, shield-check, shield-lock, receipt, chart-bar, chart-pie, calendar-event, list-check, route, sitemap, cpu, brain, code, robot, alert-triangle, hand-stop, history, file-search, scale, target, flag, arrow-right, repeat, bell, coin, building-bank, message-chatbot, key, fingerprint, git-branch, circle-check, circle-x, clock, pig-money, arrows-exchange, calendar-repeat, trending-up, lock-access, eye-check, link, ban, checklist, hourglass, face-id, settings, bolt, device-mobile, world, message-circle, server, cash, certificate, box, packages, zoom-question

## images
- logo: images/logo.png | source=user | crop=no-crop
- plan_done_pot: images/plan_done_pot.png | source=user | crop=no-crop
- wechat_mp_qr: images/wechat_mp_qr.jpg | source=user | crop=no-crop
- android_qr: images/android_qr.png | source=user | crop=no-crop
- red_new_payee: images/red_new_payee.png | source=user | crop=no-crop
- red_loosen_limit: images/red_loosen_limit.png | source=user | crop=no-crop
- kb_card_stolen: images/kb_card_stolen.png | source=user | crop=no-crop
- refuse_other_account: images/refuse_other_account.png | source=user | crop=no-crop
- breaker_card: images/breaker_card.png | source=user | crop=no-crop
- lock_after_breaker: images/lock_after_breaker.png | source=user | crop=no-crop
- admin_hashchain: images/admin_hashchain.png | source=user | crop=no-crop
- plan_birthday: images/plan_birthday.png | source=user | crop=no-crop
- pot_purpose_mismatch: images/pot_purpose_mismatch.png | source=user | crop=no-crop

## page_rhythm
- P01: anchor
- P02: dense
- P03: dense
- P04: dense
- P05: dense
- P06: dense
- P07: dense
- P08: dense
- P09: dense
- P10: dense
- P11: dense
- P12: dense
- P13: dense
- P14: anchor

## pptx_structure
- mode: flat

## forbidden
- `mask`, `<style>`, `class`, external CSS, `<foreignObject>`, `textPath`, `@font-face`, `<animate*>`, `<set>`, `<script>` / event attributes, `<iframe>`
- HTML named entities in text; write typography as raw Unicode and escape XML reserved characters
