# 言行安卓套壳（apps/android-shell）

用 Capacitor 做的安卓 App。App 里只有一个 WebView，直接加载线上网页 `https://saydo.leeyl.de`，网页更新后 App 不需要重装。

- 配置在 `capacitor.config.json`：`server.url` 指向线上网页，`server.allowNavigation` 只放行 `saydo.leeyl.de`，不允许明文 HTTP。
- `www/` 只有一个占位页，Capacitor 要求 `webDir` 存在；App 不打包网页本身。
- 返回键在 `android/app/src/main/java/de/leeyl/saydo/MainActivity.java` 里处理：网页有历史就后退，回到第一页后再按才退到桌面。
- 站外链接（主机名不是 `saydo.leeyl.de`）由 Capacitor 自带逻辑交给系统浏览器打开，App 停在原页面。依据写在 `MainActivity.java` 的注释里。
- 没网时首页加载失败，显示 App 内置的离线页 `www/offline.html`（`server.errorPath`），点「重新加载」或网络恢复后回到首页。离线页上按返回键直接退出，不会在失败地址和离线页之间来回。
- 启动页按 `apps/web/design.md` 第 8 节：`bg` #f2f4f7 底，中间 96dp App 图标，Android 12 以上底部有「演示环境 · 模拟数据」徽标（Android 11 及以下系统不支持启动页底部图片，只有图标）。启动页一直显示到首页加载完，最多 8 秒。
- 图标是言行 logo 红底版（白色对话气泡 + 红色对勾），源文件是网页的 `apps/web/public/icons/icon.svg`。自适应图标前景 `drawable/ic_launcher_foreground.xml` 和启动页图标 `drawable/splash_icon.xml` 是由这份 SVG 改写的矢量图；Android 7（API 24–25）用的 `mipmap-*/ic_launcher*.png` 由 SVG 渲染后缩放生成。底部徽标 `drawable-xxxhdpi/splash_badge.png` 用苹方字体渲染。改 logo 时这几处要一起更新。
- 状态栏与手势栏：`SystemBars` 用深色图标；安全区交给网页的 `env(safe-area-inset-*)`（WebView 140 以上），更早的 WebView 由 Capacitor 给页面四周留出系统栏的边距。

## 本地构建

需要 Node 22 以上、JDK 21 和 Android SDK（设置 `JAVA_HOME`、`ANDROID_HOME`）。SDK 至少要 `platform-tools`、`platforms;android-36`、`build-tools;36.0.0`。

```bash
cd apps/android-shell
npm ci
npx cap sync android
cd android && ./gradlew assembleDebug
```

APK 在 `android/app/build/outputs/apk/debug/app-debug.apk`。

## 云端构建

本机不装 Android Studio 也可以：GitHub Actions 工作流 `.github/workflows/android-apk.yml` 在改动本目录时自动构建，也可以在 Actions 页面手动运行（workflow_dispatch）。APK 在该次运行页面底部的 Artifacts 里，名为 `saydo-android-debug-apk`，下载后是一个 zip，解压得到 `app-debug.apk`。

## 安装说明

APK 用 debug 证书签名，没有上架应用商店。安装时手机会提示「未知来源」或「未知应用」，需要在系统设置里允许用浏览器或文件管理器安装应用。

## 修改提示

- 改了 `capacitor.config.json` 后要重新 `npx cap sync android`，配置会复制到 `android/app/src/main/assets/`（该目录不进仓库）。
- `node_modules/`、`android/build/`、`android/app/build/`、`.gradle/`、`local.properties`、`*.apk` 都不进仓库，见本目录和 `android/` 下的 `.gitignore`。
