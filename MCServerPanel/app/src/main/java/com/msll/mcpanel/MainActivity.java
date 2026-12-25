package com.msll.mcpanel;

import android.app.Activity;
import android.os.Bundle;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.webkit.WebSettings;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.view.Window;
import android.view.WindowManager;
import android.graphics.Color;

public class MainActivity extends Activity {
    private WebView webView;

    /** 主资源加载失败时展示的离线降级页（不依赖网络与外部资源）。 */
    private static final String ERROR_PAGE =
        "<!DOCTYPE html><html lang=\"zh-CN\"><head><meta charset=\"UTF-8\">"
        + "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1.0\">"
        + "<style>"
        + "body{margin:0;min-height:100vh;display:flex;flex-direction:column;"
        + "align-items:center;justify-content:center;gap:14px;padding:32px;"
        + "background:linear-gradient(135deg,#5a67d8,#6b46c1,#d53f8c);color:#fff;"
        + "font-family:Microsoft YaHei,sans-serif;text-align:center;}"
        + ".icon{font-size:48px;}h1{font-size:18px;margin:0;}"
        + "p{font-size:13px;opacity:.85;margin:0;line-height:1.6;}"
        + "</style></head><body>"
        + "<div class=\"icon\">📡</div><h1>面板加载失败</h1>"
        + "<p>内置页面资源未能加载，请检查应用安装是否完整后重新打开。<br>"
        + "若仍异常，请联系服主更新到最新版本。</p>"
        + "</body></html>";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        requestWindowFeature(Window.FEATURE_NO_TITLE);
        getWindow().setStatusBarColor(Color.parseColor("#6b46c1"));

        webView = new WebView(this);
        setContentView(webView);

        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        // 面板仅加载内置 asset 页面，关闭磁盘 file 与 content URI 访问，缩小本地暴露面
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        // 禁止混合内容：不在安全页面中加载明文 http 子资源
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);

        webView.setWebViewClient(new WebViewClient() {
            @Override
            public void onReceivedError(WebView view, WebResourceRequest request,
                                         WebResourceError error) {
                // 仅主文档加载失败时展示离线降级页，子资源错误不打断页面
                if (request != null && request.isForMainFrame()) {
                    view.loadData(ERROR_PAGE, "text/html; charset=utf-8", "UTF-8");
                }
            }
        });
        webView.loadUrl("file:///android_asset/index.html");
    }

    @Override
    public void onBackPressed() {
        if (webView.canGoBack()) {
            webView.goBack();
        } else {
            super.onBackPressed();
        }
    }

    @Override
    protected void onDestroy() {
        if (webView != null) {
            webView.stopLoading();
            webView.removeAllViews();
            webView.destroy();
            webView = null;
        }
        super.onDestroy();
    }
}
