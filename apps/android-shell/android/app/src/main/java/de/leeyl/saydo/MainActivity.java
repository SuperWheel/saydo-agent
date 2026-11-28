package de.leeyl.saydo;

import android.os.Bundle;
import android.os.SystemClock;
import android.webkit.WebView;
import androidx.activity.OnBackPressedCallback;
import androidx.core.splashscreen.SplashScreen;
import com.getcapacitor.Bridge;
import com.getcapacitor.BridgeActivity;
import com.getcapacitor.WebViewListener;

/**
 * 言行安卓壳：WebView 直接加载 capacitor.config.json 里的 server.url（https://saydo.leeyl.de）。
 *
 * 站外链接：不需要在这里另写 WebViewClient。Capacitor 的 BridgeWebViewClient.shouldOverrideUrlLoading
 * 会调用 Bridge.launchIntent(url)：主机名既不是 server.url 的主机、也不在 server.allowNavigation 里时，
 * 用 Intent.ACTION_VIEW 交给系统浏览器打开并拦下这次导航，App 停在原页面
 * （见 node_modules/@capacitor/android/capacitor/src/main/java/com/getcapacitor/Bridge.java 的 launchIntent）。
 * Capacitor 没有开启 WebSettings.setSupportMultipleWindows，所以 target="_blank" 的链接
 * 也会走同一个 shouldOverrideUrlLoading，同样交给系统浏览器。
 *
 * 没网：capacitor.config.json 的 server.errorPath 指向 www/offline.html。首页加载失败时
 * BridgeWebViewClient.onReceivedError 用 loadUrl 打开它（地址是 Bridge.getErrorUrl()，即 https://localhost/offline.html，
 * 由 WebViewLocalServer 从 App 内置资源返回，不走网络）。
 */
public class MainActivity extends BridgeActivity {

    /** 首页最多让启动页等这么久，网络慢时也不会一直卡在启动页 */
    private static final long SPLASH_MAX_MS = 8000;

    private volatile boolean firstPageDone = false;
    /** 上一个加载完成的页面是离线页：重试成功后清掉离线页那段历史，返回键不会退回离线页 */
    private boolean fromErrorPage = false;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        // 必须在 super.onCreate 之前：接管 AppTheme.NoActionBarLaunch 的启动页，结束后切到 postSplashScreenTheme
        SplashScreen splash = SplashScreen.installSplashScreen(this);
        super.onCreate(savedInstanceState);

        // 启动页一直显示到首页加载完（或加载出错），避免启动页消失后到网页出来之间的白屏
        final long deadline = SystemClock.uptimeMillis() + SPLASH_MAX_MS;
        splash.setKeepOnScreenCondition(() -> !firstPageDone && SystemClock.uptimeMillis() < deadline);

        final Bridge bridge = getBridge();
        if (bridge == null) {
            // 设备 WebView 不可用时 BridgeActivity 显示 no_webview 布局，不建 Bridge
            firstPageDone = true;
            return;
        }

        bridge.addWebViewListener(new WebViewListener() {
            @Override
            public void onPageLoaded(WebView webView) {
                firstPageDone = true;
                boolean onErrorPage = isErrorPage(webView);
                if (fromErrorPage && !onErrorPage) {
                    webView.clearHistory();
                }
                fromErrorPage = onErrorPage;
            }

            @Override
            public void onReceivedError(WebView webView) {
                firstPageDone = true;
            }
        });

        // 返回键：网页有历史就后退，回到第一页后再按才交还系统（退到桌面）。
        // 用 OnBackPressedDispatcher 而不是重写 onBackPressed：targetSdk 36 下系统不再调用 onBackPressed，
        // AndroidX 会把这个回调接到 Android 13+ 的 OnBackInvokedCallback（预测性返回）上。
        // 离线页上不后退：后退会回到刚才加载失败的地址，再次失败又回到离线页，返回键就退不出去了。
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                WebView webView = bridge.getWebView();
                if (webView != null && webView.canGoBack() && !isErrorPage(webView)) {
                    webView.goBack();
                    return;
                }
                // 暂时关掉自己，让系统按默认方式处理（Android 12+ 根页面是退到后台，更早的版本是结束 Activity）
                setEnabled(false);
                getOnBackPressedDispatcher().onBackPressed();
                setEnabled(true);
            }
        });
    }

    private boolean isErrorPage(WebView webView) {
        String errorUrl = getBridge().getErrorUrl();
        String url = webView.getUrl();
        return errorUrl != null && url != null && url.equals(errorUrl);
    }
}
