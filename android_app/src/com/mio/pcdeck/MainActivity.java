package com.mio.pcdeck;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.text.InputType;
import android.view.HapticFeedbackConstants;
import android.view.View;
import android.view.WindowManager;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.EditText;

public class MainActivity extends Activity {
    private static final String PREFS = "pc_deck_prefs";
    private static final String KEY_CONN_MODE = "conn_mode";
    private static final String KEY_WIFI_URL = "wifi_url";
    private static final String USB_URL = "http://127.0.0.1:8765";
    private static final String DEFAULT_WIFI_URL = "http://192.168.1.100:8765";

    private WebView webView;
    private String connMode = "usb";
    private String wifiUrl = DEFAULT_WIFI_URL;

    @SuppressLint({"SetJavaScriptEnabled", "AddJavascriptInterface"})
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);

        SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        connMode = prefs.getString(KEY_CONN_MODE, "usb");
        wifiUrl = prefs.getString(KEY_WIFI_URL, DEFAULT_WIFI_URL);

        webView = new WebView(this);
        webView.setBackgroundColor(Color.parseColor("#05060b"));
        WebSettings ws = webView.getSettings();
        ws.setJavaScriptEnabled(true);
        ws.setDomStorageEnabled(true);
        ws.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);
        ws.setCacheMode(WebSettings.LOAD_NO_CACHE);

        webView.addJavascriptInterface(new DeckBridge(), "AndroidDeck");
        webView.setWebViewClient(new WebViewClient() {
            @Override
            public void onReceivedError(WebView view, WebResourceRequest req, WebResourceError err) {
                if (req.isForMainFrame()) showOfflinePage();
            }
        });

        setContentView(webView);
        hideSystemUi();
        loadTarget();
    }

    @Override
    public void onWindowFocusChanged(boolean hasFocus) {
        super.onWindowFocusChanged(hasFocus);
        if (hasFocus) hideSystemUi();
    }

    private void hideSystemUi() {
        getWindow().getDecorView().setSystemUiVisibility(
                View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                        | View.SYSTEM_UI_FLAG_FULLSCREEN
                        | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                        | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                        | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
                        | View.SYSTEM_UI_FLAG_LAYOUT_STABLE);
    }

    private String activeUrl() {
        return "wifi".equals(connMode) ? wifiUrl : USB_URL;
    }

    private void loadTarget() {
        webView.loadUrl(activeUrl());
    }

    private void showOfflinePage() {
        String html = "<!DOCTYPE html><html><body style='margin:0;background:#070913;color:#fff;"
                + "font-family:sans-serif;display:flex;align-items:center;justify-content:center;height:100vh'>"
                + "<div style='background:rgba(28,28,34,0.85);border:1px solid rgba(255,255,255,0.16);"
                + "border-radius:24px;padding:24px 28px;text-align:center;max-width:360px'>"
                + "<div style='font-size:18px;font-weight:700;margin-bottom:6px'>Zypher Deck Offline</div>"
                + "<div style='font-size:12px;color:#8E8E93;margin-bottom:18px'>Target: " + activeUrl() + "</div>"
                + "<div style='display:flex;gap:10px;justify-content:center'>"
                + "<button onclick='AndroidDeck.retry()' style='padding:10px 18px;border-radius:12px;border:none;background:#0A84FF;color:#fff;font-weight:700'>Retry</button>"
                + "<button onclick='AndroidDeck.setConnMode(\"usb\")' style='padding:10px 14px;border-radius:12px;border:1px solid rgba(255,255,255,0.2);background:rgba(255,255,255,0.08);color:#fff;font-weight:700'>USB</button>"
                + "<button onclick='AndroidDeck.setConnMode(\"wifi\")' style='padding:10px 14px;border-radius:12px;border:1px solid rgba(255,255,255,0.2);background:rgba(255,255,255,0.08);color:#fff;font-weight:700'>Wi-Fi</button>"
                + "<button onclick='AndroidDeck.editWifiUrl()' style='padding:10px 14px;border-radius:12px;border:1px solid rgba(255,255,255,0.2);background:rgba(255,255,255,0.08);color:#64D2FF;font-weight:700'>Edit IP</button>"
                + "</div></div></body></html>";
        webView.loadDataWithBaseURL(null, html, "text/html", "utf-8", null);
    }

    private class DeckBridge {
        @JavascriptInterface public String getConnMode() { return connMode; }
        @JavascriptInterface public String getWifiUrl() { return wifiUrl; }

        @JavascriptInterface
        public void saveWifiUrl(String url) {
            if (url == null || url.isEmpty()) return;
            wifiUrl = url;
            getSharedPreferences(PREFS, MODE_PRIVATE).edit().putString(KEY_WIFI_URL, wifiUrl).apply();
        }

        @JavascriptInterface
        public void setConnMode(String mode) {
            connMode = "wifi".equals(mode) ? "wifi" : "usb";
            getSharedPreferences(PREFS, MODE_PRIVATE).edit().putString(KEY_CONN_MODE, connMode).apply();
            runOnUiThread(() -> loadTarget());
        }

        @JavascriptInterface
        public void setWifiUrlAndConnect(String url) {
            saveWifiUrl(url);
            setConnMode("wifi");
        }

        @JavascriptInterface public void retry() { runOnUiThread(() -> loadTarget()); }

        @JavascriptInterface
        public void editWifiUrl() {
            runOnUiThread(() -> {
                EditText input = new EditText(MainActivity.this);
                input.setInputType(InputType.TYPE_TEXT_VARIATION_URI);
                input.setText(wifiUrl);
                new AlertDialog.Builder(MainActivity.this)
                        .setTitle("Wi-Fi Server URL")
                        .setView(input)
                        .setPositiveButton("Connect", (d, w) -> setWifiUrlAndConnect(input.getText().toString().trim()))
                        .setNegativeButton("Cancel", null)
                        .show();
            });
        }

        @JavascriptInterface
        public void haptic() {
            runOnUiThread(() -> webView.performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP));
        }

        @JavascriptInterface
        public void openUrl(String url) {
            if (url == null || url.isEmpty()) return;
            runOnUiThread(() -> {
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
                } catch (Exception ignored) { }
            });
        }
    }
}
