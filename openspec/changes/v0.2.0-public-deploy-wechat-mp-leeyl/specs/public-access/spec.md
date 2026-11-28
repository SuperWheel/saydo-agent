# Spec Delta

## Purpose

规定言行公网实例的访问入口和安全边界：评委通过 HTTPS 域名、主屏幕图标或安卓 App 打开同一个网页，公网上不暴露数据重置与免口令后台，服务异常后自动恢复。

## ADDED Requirements

### Requirement: HTTPS 访问入口
公网实例 MUST 通过 `https://saydo.leeyl.de` 提供网页与接口，证书有效；HTTP 请求 MUST 跳转到 HTTPS。

#### Scenario: 外网手机访问
- **WHEN** 在任意网络用手机浏览器打开 `https://saydo.leeyl.de`
- **THEN** 证书有效，进入登录页

#### Scenario: HTTP 跳转
- **WHEN** 用 `http://saydo.leeyl.de` 访问
- **THEN** 跳转到对应的 HTTPS 地址

### Requirement: 常驻与自动恢复
后端服务（含企业微信长连接与公众号回调）MUST 以常驻方式运行；进程异常退出或服务器重启后 MUST 自动恢复服务，不需要人工登录服务器。

#### Scenario: 进程异常退出
- **WHEN** 后端进程被意外终止
- **THEN** 服务在一分钟内自动恢复，网页和公众号可正常使用

#### Scenario: 服务器重启
- **WHEN** 服务器重启完成
- **THEN** 网页可访问，企业微信机器人发「查余额」仍能收到回复

### Requirement: 公网保护开发与后台接口
公网实例 MUST 关闭 `/dev` 下的全部接口，且不影响模拟验证码在页面回显；`/admin` 下的页面和接口 MUST 校验运营后台口令。

#### Scenario: 公网请求开发接口
- **WHEN** 从公网请求 `/dev/seed`、`/dev/time-travel` 等开发接口
- **THEN** 返回 404，演示数据和演示时间不变

#### Scenario: 未带口令访问后台
- **WHEN** 未带口令从公网请求 `/admin` 下任意接口
- **THEN** 返回 401

#### Scenario: 模拟验证仍可用
- **WHEN** 公网实例上用户发起需要短信验证的操作
- **THEN** 页面照常回显模拟验证码，验证流程可以完成

### Requirement: 凭据不外泄
模型密钥、公众号 AppSecret、Token、EncodingAESKey 与企业微信 Secret MUST 只存在于服务器环境配置中，不出现在前端资源、接口响应、日志和仓库里。

#### Scenario: 检查前端与接口
- **WHEN** 检查网页源码、构建产物、接口响应和服务日志
- **THEN** 找不到上述任何凭据原文

### Requirement: 主屏幕与安卓 App 入口
网页 MUST 提供 PWA 配置，从主屏幕打开时全屏显示；安卓 App MUST 只加载 `https://saydo.leeyl.de`，网页更新后 App 不需要重装。安卓 App 的返回键 MUST 在页面之间后退，站外链接 MUST 用系统浏览器打开。

#### Scenario: iPhone 添加到主屏幕
- **WHEN** 在 iPhone Safari 打开网站并添加到主屏幕后，从图标打开
- **THEN** 全屏显示，没有浏览器地址栏

#### Scenario: 安卓 App 加载线上网页
- **WHEN** 安装 APK 后打开 App
- **THEN** 直接加载言行网页，内容与浏览器和微信里打开的一致

#### Scenario: 安卓返回键
- **WHEN** 在 App 内二级页面按返回键
- **THEN** 回到上一页；回到首页后再按才退出 App

#### Scenario: 站外链接
- **WHEN** 在 App 内点开不属于 `saydo.leeyl.de` 的链接
- **THEN** 用系统浏览器打开，App 停留在原页面
