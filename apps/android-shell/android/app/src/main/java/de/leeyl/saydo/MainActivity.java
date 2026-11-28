package de.leeyl.saydo;

import android.os.Bundle;
import android.webkit.WebView;
import androidx.activity.OnBackPressedCallback;
import com.getcapacitor.BridgeActivity;

/**
 * 言行安卓壳：WebView 直接加载 capacitor.config.json 里的 server.url（https://saydo.leeyl.de）。
 *
 * 站外链接：不需要在这里另写 WebViewClient。Capacitor 的 BridgeWebViewClient.shouldOverrideUrlLoading
 * 会调用 Bridge.launchIntent(url)：主机名既不是 server.url 的主机、也不在 server.allowNavigation 里时，
 * 用 Intent.ACTION_VIEW 交给系统浏览器打开并拦下这次导航，App 停在原页面
 * （见 node_modules/@capacitor/android/capacitor/src/main/java/com/getcapacitor/Bridge.java 的 launchIntent）。
 * Capacitor 没有开启 WebSettings.setSupportMultipleWindows，所以 target="_blank" 的链接
 * 也会走同一个 shouldOverrideUrlLoading，同样交给系统浏览器。
 */
public class MainActivity extends BridgeActivity {

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        // 返回键：网页有历史就后退，回到第一页后再按才交还系统（退到桌面）。
        // 用 OnBackPressedDispatcher 而不是重写 onBackPressed：targetSdk 36 下系统不再调用 onBackPressed，
        // AndroidX 会把这个回调接到 Android 13+ 的 OnBackInvokedCallback（预测性返回）上。
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                WebView webView = getBridge() != null ? getBridge().getWebView() : null;
                if (webView != null && webView.canGoBack()) {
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
}
