# dev-endpoints Specification

## Purpose

规定演示用开发接口（`/dev` 下的重置演示数据、时间快进、AA 代付、撤回支付协议等）谁能调用：只在演示模式下存在，设置了运营后台口令时必须带口令，防止同一网络里的其他设备重置数据或改动系统时间。

## Requirements

### Requirement: 开发接口只在演示模式下存在

系统 MUST 只在演示模式下提供 `/dev` 下的接口。非演示模式下，无论是否带口令，请求 `/dev` 下任意接口 MUST 返回 404，且不产生任何数据变化。

#### Scenario: 非演示模式请求重置
- **WHEN** 系统不在演示模式，请求 `POST /dev/seed`
- **THEN** 返回 404，演示数据不变

### Requirement: 设置口令后开发接口必须带口令

设置了运营后台口令（`ADMIN_PASSWORD`）时，`/dev` 下的每个接口 MUST 校验请求头 `X-Admin-Password`。口令缺失或不一致时 MUST 返回 401，且 MUST NOT 产生任何数据或时间变化；口令一致时照常执行。口令比较 MUST 使用与运营后台相同的定时安全比较。未设置口令且处于演示模式时，`/dev` 接口的行为 MUST 与本次改动之前一致，不需要口令。

#### Scenario: 未带口令请求重置
- **WHEN** 已设置 `ADMIN_PASSWORD`，请求 `POST /dev/seed` 时不带 `X-Admin-Password`
- **THEN** 返回 401，演示数据不被重置

#### Scenario: 口令错误
- **WHEN** 已设置 `ADMIN_PASSWORD`，请求 `POST /dev/fast-forward` 时带了错误的口令
- **THEN** 返回 401，系统时间不变

#### Scenario: 口令正确
- **WHEN** 已设置 `ADMIN_PASSWORD`，请求 `POST /dev/seed` 时带了正确的口令
- **THEN** 返回 200，演示数据重置为种子数据

#### Scenario: 演示模式未设口令
- **WHEN** 处于演示模式且未设置 `ADMIN_PASSWORD`，本机请求 `POST /dev/seed`
- **THEN** 返回 200，行为与改动前一致

### Requirement: 前端开发按钮携带口令

网页端调用 `/dev` 接口的按钮（重置演示数据、时间快进、AA 代付模拟）MUST 带上本标签页已输入的运营后台口令。服务端返回 401 时，页面 MUST 提示需要先输入运营后台口令，MUST NOT 显示为操作成功。

#### Scenario: 已输入口令后重置
- **WHEN** 已设置 `ADMIN_PASSWORD`，用户已在本标签页输入正确口令，点击「重置演示数据」
- **THEN** 演示数据被重置，页面按原流程回到人脸核身页

#### Scenario: 未输入口令时重置
- **WHEN** 已设置 `ADMIN_PASSWORD`，用户没有输入口令就点击「重置演示数据」
- **THEN** 页面提示需要运营后台口令，演示数据不变
