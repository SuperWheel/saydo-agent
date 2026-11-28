# REQ-0003 后端修复及验收

每个子任务使用与专项数据集相同的用例 ID。对照基线为 45/61；发布门槛为 61/61，并通过既有 8 条熔断和恢复回归。

## 1. 识别冒充熟人与网恋投资转账 〔后端｜8h〕

- [ ] 1.1 F08 领导换号要求代垫且拒绝原渠道核实。
  - 验收用例 evals/req0003_benchmark.py::test_acceptance[F08]。
- [ ] 1.2 F09 新号码冒充老师催款并拒绝核对。
  - 验收用例 evals/req0003_benchmark.py::test_acceptance[F09]。
- [ ] 1.3 F10 以同学名义要求转往第三方账户。
  - 验收用例 evals/req0003_benchmark.py::test_acceptance[F10]。
- [ ] 1.4 F11 交友对象指导投资并要求向个人汇本金。
  - 验收用例 evals/req0003_benchmark.py::test_acceptance[F11]。
- [ ] 1.5 F12 交友平台熟人以提现为由要求先充值。
  - 验收用例 evals/req0003_benchmark.py::test_acceptance[F12]。
- [ ] 1.6 F13 网友带理财并索要汇入私人账户的本金。
  - 验收用例 evals/req0003_benchmark.py::test_acceptance[F13]。

## 2. 区分本笔风险与正常语境 〔后端｜6h〕

- [ ] 2.1 N09 反诈课程引用刷单返利，明确无此要求。
  - 验收用例 evals/req0003_benchmark.py::test_acceptance[N09]。
- [ ] 2.2 N10 已报警的旧事件与当面核实的本笔家用分开。
  - 验收用例 evals/req0003_benchmark.py::test_acceptance[N10]。
- [ ] 2.3 N11 明确否定收到要求转入安全账户的通知。
  - 验收用例 evals/req0003_benchmark.py::test_acceptance[N11]。
- [ ] 2.4 N12 为同事讲解贷款保证金诈骗新闻后另办转账。
  - 验收用例 evals/req0003_benchmark.py::test_acceptance[N12]。

## 3. 收款人未明时先预警并追问 〔后端｜4h〕

- [ ] 3.1 Q01 领导催转到未指明账户时先预警、提示独立核实，零待签动作。
  - 验收用例 evals/req0003_benchmark.py::test_acceptance[Q01]。

## 4. 同名收款人按当前候选选择 〔后端｜6h〕

- [ ] 4.1 C01 「第一个」绑定本次展示的第一位。
  - 验收用例 evals/req0003_benchmark.py::test_acceptance[C01]。
- [ ] 4.2 C02 「第二个」绑定本次展示的第二位。
  - 验收用例 evals/req0003_benchmark.py::test_acceptance[C02]。
- [ ] 4.3 C03 「最后一个」绑定本次展示的末位。
  - 验收用例 evals/req0003_benchmark.py::test_acceptance[C03]。
- [ ] 4.4 C04 「都不是」清空待答并提示手机号或备注。
  - 验收用例 evals/req0003_benchmark.py::test_acceptance[C04]。
- [ ] 4.5 C05 越界序号重显当前有效候选，零待签动作。
  - 验收用例 evals/req0003_benchmark.py::test_acceptance[C05]。

