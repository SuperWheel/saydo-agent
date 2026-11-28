# 言行安卓套壳（apps/android-shell）

用 Capacitor 做的安卓 App。App 里只有一个 WebView，直接加载线上网页 `https://saydo.leeyl.de`，网页更新后 App 不需要重装。

- 配置在 `capacitor.config.json`：`server.url` 指向线上网页，`server.allowNavigation` 只放行 `saydo.leeyl.de`，不允许明文 HTTP。
- `www/` 只有一个占位页，Capacitor 要求 `webDir` 存在；App 不打包网页本身。
- 返回键在 `android/app/src/main/java/de/leeyl/saydo/MainActivity.java` 里处理：网页有历史就后退，回到第一页后再按才退到桌面。
- 站外链接（主机名不是 `saydo.leeyl.de`）由 Capacitor 自带逻辑交给系统浏览器打开，App 停在原页面。依据写在 `MainActivity.java` 的注释里。
- 图标和启动图是品牌红底白色「言」字，与网页 PWA 图标（`apps/web/public/icons/`）一致。

## 本地构建

需要 Node 22 以上、JDK 21 和 Android SDK（设置 `ANDROID_HOME`）。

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
