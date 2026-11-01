<!-- ppt-master-schema: spec-lock/v1 -->
# Execution Lock

## canvas
- viewBox: 0 0 1280 720
- format: PPT 16:9

## communication
- primary_language: zh-CN
- audience: 银行 AI 智能体比赛评委，熟悉手机银行业务与风控
- objective: 约 9 分钟讲清为谁、什么问题、什么方法，并让评委在方案、创新、安全各段找到带分母和口径的证据
- core_message: 言行把一句家庭生活目标变成可改、可追踪、按授权到期办理的计划；言出即办，行必有据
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
- inventory: user, users, heart, cake, gift, wallet, credit-card, lock, shield-check, shield-lock, receipt, chart-bar, chart-pie, calendar-event, list-check, route, sitemap, cpu, brain, code, robot, alert-triangle, hand-stop, history, file-search, scale, target, flag, arrow-right, repeat, bell, coin, building-bank, message-chatbot, key, fingerprint, git-branch, circle-check, circle-x, clock, pig-money, arrows-exchange, calendar-repeat, trending-up, lock-access, eye-check, link, ban, checklist, hourglass, face-id, settings

## images
- cover_plan_birthday: images/cover_plan_birthday.png | source=user | crop=no-crop
- plan_birthday_top: images/plan_birthday_top.png | source=user | crop=no-crop
- plan_v2_no_cake: images/plan_v2_no_cake.png | source=user | crop=no-crop
- plan_chair_done: images/plan_chair_done.png | source=user | crop=no-crop
- wall_report_month: images/wall_report_month.png | source=user | crop=no-crop
- wall_report_year: images/wall_report_year.png | source=user | crop=no-crop
- wall_mandate_receipt: images/wall_mandate_receipt.png | source=user | crop=no-crop
- wall_contacts: images/wall_contacts.png | source=user | crop=no-crop
- wall_pots: images/wall_pots.png | source=user | crop=no-crop
- wall_sub_guide: images/wall_sub_guide.png | source=user | crop=no-crop
- wall_wealth_quiz: images/wall_wealth_quiz.png | source=user | crop=no-crop
- wall_lock_receipt: images/wall_lock_receipt.png | source=user | crop=no-crop
- pay_agreement: images/pay_agreement.png | source=user | crop=no-crop
- pay_wheel: images/pay_wheel.png | source=user | crop=no-crop
- pay_nopwd_800: images/pay_nopwd_800.png | source=user | crop=no-crop
- pay_over_2001: images/pay_over_2001.png | source=user | crop=no-crop
- risk_jailbreak_red: images/risk_jailbreak_red.png | source=user | crop=no-crop
- risk_anomaly: images/risk_anomaly.png | source=user | crop=no-crop
- risk_breaker: images/risk_breaker.png | source=user | crop=no-crop
- risk_support_released: images/risk_support_released.png | source=user | crop=no-crop
- risk_admin_hashchain: images/risk_admin_hashchain.png | source=user | crop=no-crop
- kb_card_stolen: images/kb_card_stolen.png | source=user | crop=no-crop
- wecom_handoff_face: images/wecom_handoff_face.png | source=user | crop=no-crop
- wecom_handoff_prefilled: images/wecom_handoff_prefilled.png | source=user | crop=no-crop

## page_rhythm
- P01: anchor
- P02: breathing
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
- P14: dense
- P15: dense
- P16: dense
- P17: dense
- P18: anchor
- P19: dense
- P20: dense

## pptx_structure
- mode: flat

## forbidden
- `mask`, `<style>`, `class`, external CSS, `<foreignObject>`, `textPath`, `@font-face`, `<animate*>`, `<set>`, `<script>` / event attributes, `<iframe>`
- HTML named entities in text; write typography as raw Unicode and escape XML reserved characters
