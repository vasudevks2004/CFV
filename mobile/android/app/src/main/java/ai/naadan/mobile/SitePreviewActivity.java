package ai.naadan.mobile;

import android.app.Activity;
import android.content.res.Configuration;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.webkit.CookieManager;
import android.webkit.PermissionRequest;
import android.webkit.SslErrorHandler;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.io.ByteArrayInputStream;
import java.io.File;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;

/** Visual-only local website preview. Never uses the paired laptop origin or token. */
public final class SitePreviewActivity extends Activity {
    private WebView web;
    private String bundleKey;
    static final String CSP = "default-src 'none'; script-src 'none'; style-src 'self' 'unsafe-inline'; img-src data:; "
            + "font-src 'none'; connect-src 'none'; media-src 'none'; object-src 'none'; frame-src 'none'; "
            + "worker-src 'none'; base-uri 'none'; form-action 'none'; sandbox";

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        boolean systemDark = (getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES;
        boolean dark = getSharedPreferences("naadan_ui", MODE_PRIVATE).getBoolean("dark", systemDark);
        int background = dark ? Color.rgb(33, 33, 33) : Color.WHITE, ink = dark ? 0xffececec : 0xff202123;
        LinearLayout root = new LinearLayout(this); root.setOrientation(LinearLayout.VERTICAL); root.setBackgroundColor(background);
        root.setFitsSystemWindows(true);
        Button back = new Button(this); back.setText("Back to Sites"); back.setAllCaps(false); back.setTextColor(ink);
        back.setBackgroundColor(background); back.setMinHeight(dp(48)); back.setOnClickListener(view -> finish()); root.addView(back);
        TextView label = new TextView(this); label.setText("Visual preview only · test interactions on your laptop");
        label.setTextSize(12); label.setTextColor(ink); label.setPadding(dp(12), dp(4), dp(12), dp(8)); root.addView(label);
        try {
            bundleKey = getIntent().getStringExtra("bundle_key");
            SiteBundle bundle = SiteBundle.load(this, bundleKey);
            web = new WebView(this); web.setContentDescription("Website visual preview"); configure(web);
            Assets assets = new Assets(bundle);
            web.setWebViewClient(assets);
            web.setWebChromeClient(new WebChromeClient() {
                @Override public void onPermissionRequest(PermissionRequest request) { request.deny(); }
                @Override public void onGeolocationPermissionsShowPrompt(String origin, android.webkit.GeolocationPermissions.Callback callback) {
                    callback.invoke(origin, false, false);
                }
                @Override public boolean onShowFileChooser(WebView view, android.webkit.ValueCallback<Uri[]> callback, FileChooserParams params) {
                    callback.onReceiveValue(null); return true;
                }
                @Override public boolean onCreateWindow(WebView view, boolean dialog, boolean gesture, android.os.Message result) { return false; }
            });
            web.setDownloadListener((url, agent, disposition, mime, length) -> { });
            root.addView(web, new LinearLayout.LayoutParams(-1, 0, 1));
            setContentView(root); web.loadUrl(assets.origin + "/index.html");
        } catch (Exception error) {
            TextView message = new TextView(this); message.setText("This preview is unavailable. Return to Sites and open it again.");
            message.setTextColor(ink); message.setPadding(dp(16), dp(16), dp(16), dp(16)); root.addView(message); setContentView(root);
        }
    }
    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }
    static void configure(WebView view) {
        WebView.setWebContentsDebuggingEnabled(false);
        WebSettings settings = view.getSettings();
        settings.setJavaScriptEnabled(false);
        settings.setJavaScriptCanOpenWindowsAutomatically(false); settings.setSupportMultipleWindows(false);
        settings.setAllowFileAccess(false); settings.setAllowContentAccess(false);
        settings.setAllowFileAccessFromFileURLs(false); settings.setAllowUniversalAccessFromFileURLs(false);
        settings.setBlockNetworkLoads(true); settings.setBlockNetworkImage(true);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setDomStorageEnabled(false); settings.setDatabaseEnabled(false); settings.setGeolocationEnabled(false);
        settings.setSaveFormData(false); settings.setCacheMode(WebSettings.LOAD_NO_CACHE);
        settings.setSafeBrowsingEnabled(true); settings.setMediaPlaybackRequiresUserGesture(true);
        view.setImportantForAutofill(android.view.View.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS);
        CookieManager.getInstance().setAcceptCookie(false); CookieManager.getInstance().setAcceptThirdPartyCookies(view, false);
        view.removeJavascriptInterface("searchBoxJavaBridge_"); view.removeJavascriptInterface("accessibility");
        view.removeJavascriptInterface("accessibilityTraversal");
    }
    static final class Assets extends WebViewClient {
        final String origin = "https://" + UUID.randomUUID() + ".preview.naadan.invalid";
        private final SiteBundle bundle;
        Assets(SiteBundle bundle) { this.bundle = bundle; }
        WebResourceResponse response(String method, Uri uri) {
            byte[] bytes = null; String mime = "text/plain";
            if ("GET".equals(method) && origin.equals(uri.getScheme() + "://" + uri.getAuthority())
                    && uri.getQuery() == null && uri.getFragment() == null) {
                String path = uri.getEncodedPath();
                if ("/index.html".equals(path)) { bytes = bundle.files.get("index.html"); mime = "text/html"; }
                else if ("/style.css".equals(path)) { bytes = bundle.files.get("style.css"); mime = "text/css"; }
                // app.js remains in the exported bundle, never executable in this phone preview.
            }
            boolean allowed = bytes != null;
            if (!allowed) bytes = "Blocked in the local visual preview.".getBytes(StandardCharsets.UTF_8);
            Map<String, String> headers = new LinkedHashMap<>();
            headers.put("Content-Security-Policy", CSP); headers.put("X-Content-Type-Options", "nosniff");
            headers.put("Cache-Control", "no-store"); headers.put("Referrer-Policy", "no-referrer");
            return new WebResourceResponse(mime, "UTF-8", allowed ? 200 : 403, allowed ? "OK" : "Blocked", headers,
                    new ByteArrayInputStream(bytes));
        }
        @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
            return response(request.getMethod(), request.getUrl());
        }
        @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) { return true; }
        @Override public boolean shouldOverrideUrlLoading(WebView view, String url) { return true; }
        @Override public void onReceivedSslError(WebView view, SslErrorHandler handler, android.net.http.SslError error) { handler.cancel(); }
    }
    @Override protected void onPause() { if (web != null) web.onPause(); super.onPause(); }
    @Override protected void onResume() { super.onResume(); if (web != null) web.onResume(); }
    @Override protected void onDestroy() {
        if (web != null) { web.stopLoading(); web.clearHistory(); web.destroy(); web = null; }
        if (isFinishing() && SiteBundle.uuid(bundleKey)) new File(new File(getCacheDir(), "site-previews"), bundleKey + ".json").delete();
        super.onDestroy();
    }
}
