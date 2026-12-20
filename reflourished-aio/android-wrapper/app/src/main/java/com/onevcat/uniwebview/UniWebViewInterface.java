package com.onevcat.uniwebview;

import android.app.Activity;
import android.app.AlertDialog;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.text.Html;
import android.text.Spanned;
import android.util.Log;
import android.widget.ScrollView;
import android.widget.TextView;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileInputStream;
import java.io.InputStreamReader;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

/**
 * Crash-free, static-text replacement for UniWebViewInterface.
 *
 * Replaces the gutted stub in terra-battle-5-5-7-reTB-64bit-webview-full.apk:
 *   - Never instantiates Chromium WebView (avoids Android 15/16 WebView crashes).
 *   - Never hangs on network/callback waits.
 *   - Renders What's New / News in clean English static text and renders Pact Lineup
 *     HTML (from loadHTMLString or local file:// HTML) as readable drop-rate tables.
 */
public class UniWebViewInterface {
    private static final String TAG = "TBReflourishedWebView";

    private static final Map<String, String> PAGE_TITLE = new ConcurrentHashMap<>();
    private static final Map<String, String> PAGE_TEXT = new ConcurrentHashMap<>();
    private static final Map<String, String> PAGE_URL = new ConcurrentHashMap<>();
    private static final Map<String, AlertDialog> DIALOGS = new ConcurrentHashMap<>();

    private static final String STATIC_NEWS_TEXT =
            "Terra Battle: Reflourished v1.1 (Offline)\n"
            + "========================================\n\n"
            + "• All Collabs & Retired Events Unlocked (Arena -> Special Quests):\n"
            + "  Final Fantasy XV (Gladiolus), Mobius FF, The Last Story,\n"
            + "  Little Noah / Battle Champs, Sarah (TB2), Jade Dragon & Captive Golem,\n"
            + "  plus all 3 Strikes Back tiers (I / II / III).\n\n"
            + "• Summative Luck Rework + Overflow Rewards:\n"
            + "  - Party Luck is summed (base cap 50 = 100% base chest scale).\n"
            + "  - Excess Luck past 50 boosts Chest C & D up to 100% and awards\n"
            + "    bonus Animata Cores + Coins on every quest clear.\n\n"
            + "• Faster Leveling (5x EXP):\n"
            + "  - 5x Character EXP from all battles & Metal Zones.\n"
            + "  - 5x Companion (Buddy) upgrade EXP.\n"
            + "  - Unlimited cheap Metal Tickets, EXP Boosts & Metal Minion AA/A\n"
            + "    in the Trading Post.\n\n"
            + "• Daily Trading Post (24h Rotation) + 75% Off:\n"
            + "  - Rotates and restocks every day with an 800 Animata Core price cap.\n\n"
            + "• Ad-Free Tavern & Offline Pact Rates:\n"
            + "  - Dead 'Watch Video' ad buttons hidden.\n"
            + "  - Pact of Truth: 8% Class Z / 16% Class SS | Pact of Luck: 18% Class Z.\n\n"
            + "• Classic Starter Rebalance:\n"
            + "  - Bahl, Grace & Kuscah boosted via live patchData.zip.\n\n"
            + "• Mods & Automatic OTA Updates:\n"
            + "  - External mods: Android/data/com.mistwalkercorp.guardians/files/mods/\n"
            + "  - Source & Releases: github.com/jg-oss-stack/terra-battle-reflourished";

    public UniWebViewInterface() {}

    private static Activity _getUnityActivity() {
        try {
            Class<?> unityPlayer = Class.forName("com.unity3d.player.UnityPlayer");
            Field f = unityPlayer.getField("currentActivity");
            Object val = f.get(null);
            if (val instanceof Activity) {
                return (Activity) val;
            }
        } catch (Throwable t) {
            Log.w(TAG, "Could not resolve UnityPlayer.currentActivity", t);
        }
        return null;
    }

    private static void _sendMessage(String name, String method, String message) {
        if (name == null || method == null) return;
        try {
            Class<?> unityPlayer = Class.forName("com.unity3d.player.UnityPlayer");
            Method send = unityPlayer.getMethod("UnitySendMessage", String.class, String.class, String.class);
            send.invoke(null, name, method, message != null ? message : "");
        } catch (Throwable t) {
            Log.w(TAG, "UnitySendMessage failed: " + method, t);
        }
    }

    private static String readLocalFile(String fileUrl) {
        try {
            Uri uri = Uri.parse(fileUrl);
            String path = uri.getPath();
            if (path == null || path.isEmpty()) return "";
            File f = new File(path);
            if (!f.isFile()) return "";
            StringBuilder sb = new StringBuilder();
            try (BufferedReader br = new BufferedReader(
                    new InputStreamReader(new FileInputStream(f), StandardCharsets.UTF_8))) {
                String line;
                while ((line = br.readLine()) != null) {
                    sb.append(line).append('\n');
                }
            }
            return sb.toString();
        } catch (Throwable t) {
            Log.w(TAG, "Failed reading local HTML file: " + fileUrl, t);
            return "";
        }
    }

    private static String htmlToReadableText(String html) {
        if (html == null || html.isEmpty()) {
            return "";
        }
        String cleaned = html
                .replaceAll("(?is)<head[^>]*>.*?</head>", "")
                .replaceAll("(?is)<style[^>]*>.*?</style>", "")
                .replaceAll("(?is)<script[^>]*>.*?</script>", "")
                .replaceAll("(?is)<img[^>]*src=[\"'][^\"']*?([a-z]+)_rank\\.png[\"'][^>]*>", "\n=== CLASS $1 ===\n")
                .replaceAll("(?is)<img[^>]*alt=[\"']([^\"']+)[\"'][^>]*>", " [$1] ")
                .replaceAll("(?is)<tr[^>]*>", "")
                .replaceAll("(?is)</tr>", "\n")
                .replaceAll("(?is)<t[dh][^>]*>", "")
                .replaceAll("(?is)</t[dh]>", "   ")
                .replaceAll("(?is)<br\\s*/?>", "\n")
                .replaceAll("(?is)</p>", "\n")
                .replaceAll("(?is)<hr\\s*/?>", "\n------------------------\n");
        Spanned spanned = Build.VERSION.SDK_INT >= 24
                ? Html.fromHtml(cleaned, Html.FROM_HTML_MODE_LEGACY)
                : Html.fromHtml(cleaned);
        return spanned.toString()
                .replaceAll("[ \\t]+\\n", "\n")
                .replaceAll("\\n{3,}", "\n\n")
                .trim();
    }

    private static String pageFinishedPayload(String url) {
        String safeUrl = url == null ? "" : url.replace("\\", "\\\\").replace("\"", "\\\"");
        return "{\"identifier\":\"\",\"resultCode\":\"200\",\"data\":\"" + safeUrl + "\"}";
    }

    private static void showStaticDialog(final String name) {
        final Activity act = _getUnityActivity();
        if (act == null || act.isFinishing()) {
            _sendMessage(name, "WebViewDone", "");
            return;
        }
        act.runOnUiThread(() -> {
            try {
                dismissDialog(name);
                String title = PAGE_TITLE.getOrDefault(name, "Terra Battle: Reflourished");
                String body = PAGE_TEXT.getOrDefault(name, STATIC_NEWS_TEXT);

                ScrollView scroll = new ScrollView(act);
                scroll.setBackgroundColor(0xFF0D1117);
                scroll.setPadding(36, 28, 36, 28);

                TextView tv = new TextView(act);
                tv.setText(body);
                tv.setTextColor(Color.WHITE);
                tv.setTextSize(14f);
                tv.setLineSpacing(6f, 1.0f);
                tv.setTextIsSelectable(true);
                scroll.addView(tv);

                AlertDialog dlg = new AlertDialog.Builder(act, android.R.style.Theme_Material_Dialog_Alert)
                        .setTitle(title)
                        .setView(scroll)
                        .setCancelable(true)
                        .setPositiveButton("Close", (d, w) -> d.dismiss())
                        .setOnDismissListener(d -> {
                            DIALOGS.remove(name);
                            _sendMessage(name, "WebViewDone", "");
                        })
                        .create();
                DIALOGS.put(name, dlg);
                dlg.show();
            } catch (Throwable t) {
                Log.e(TAG, "Failed to show static dialog", t);
                _sendMessage(name, "WebViewDone", "");
            }
        });
    }

    private static void dismissDialog(final String name) {
        final AlertDialog dlg = name != null ? DIALOGS.remove(name) : null;
        if (dlg == null) return;
        Activity act = _getUnityActivity();
        if (act != null) {
            act.runOnUiThread(() -> {
                try { if (dlg.isShowing()) dlg.dismiss(); } catch (Throwable ignored) {}
            });
        }
    }

    // ---- UniWebView 3 public static JNI API ----

    public static void prepare() {}

    public static void init(String name, int x, int y, int width, int height) {
        if (name != null) {
            PAGE_TITLE.putIfAbsent(name, "Terra Battle: Reflourished");
            PAGE_TEXT.putIfAbsent(name, STATIC_NEWS_TEXT);
        }
    }

    public static void destroy(String name) {
        dismissDialog(name);
        if (name != null) {
            PAGE_TITLE.remove(name);
            PAGE_TEXT.remove(name);
            PAGE_URL.remove(name);
        }
    }

    public static void load(String name, String url) {
        if (name == null) return;
        String safeUrl = url != null ? url.trim() : "";
        PAGE_URL.put(name, safeUrl);

        if (safeUrl.isEmpty() || safeUrl.equalsIgnoreCase("about:blank")) {
            _sendMessage(name, "PageFinished", pageFinishedPayload(safeUrl));
            return;
        }

        if (safeUrl.startsWith("file://")) {
            String rawHtml = readLocalFile(safeUrl);
            String parsed = htmlToReadableText(rawHtml);
            PAGE_TITLE.put(name, "Pact Line-up (Drop Rates)");
            PAGE_TEXT.put(name, parsed.isEmpty() ? "No lineup entries available." : parsed);
            _sendMessage(name, "PageFinished", pageFinishedPayload(safeUrl));
            return;
        }

        if (safeUrl.contains("news")) {
            PAGE_TITLE.put(name, "What's New — Reflourished");
            PAGE_TEXT.put(name, STATIC_NEWS_TEXT);
        } else if (safeUrl.contains("support") || safeUrl.contains("license") || safeUrl.contains("terms")) {
            PAGE_TITLE.put(name, "Terra Battle: Reflourished Info");
            PAGE_TEXT.put(name, STATIC_NEWS_TEXT);
        } else {
            PAGE_TITLE.put(name, "Terra Battle: Reflourished");
            PAGE_TEXT.put(name, STATIC_NEWS_TEXT);
        }
        _sendMessage(name, "PageFinished", pageFinishedPayload(safeUrl));
    }

    public static void loadHTMLString(String name, String htmlString, String baseUrl) {
        if (name == null) return;
        PAGE_URL.put(name, baseUrl != null ? baseUrl : "http://127.0.0.1:8080/");
        PAGE_TITLE.put(name, "Pact Line-up (Drop Rates)");
        String parsed = htmlToReadableText(htmlString);
        if (parsed.isEmpty()) {
            parsed = "Pact Line-up loaded (empty table).";
        }
        PAGE_TEXT.put(name, parsed);
        _sendMessage(name, "PageFinished", pageFinishedPayload(baseUrl));
    }

    public static boolean show(String name, boolean fade, int edge, float duration, String identifier) {
        if (name == null) return false;
        showStaticDialog(name);
        if (identifier != null && !identifier.isEmpty()) {
            _sendMessage(name, "ShowTransitionFinished", identifier);
        }
        return true;
    }

    public static boolean hide(String name, boolean fade, int edge, float duration, String identifier) {
        dismissDialog(name);
        if (name != null && identifier != null && !identifier.isEmpty()) {
            _sendMessage(name, "HideTransitionFinished", identifier);
        }
        return true;
    }

    public static void showWebViewDialog(String name, boolean show) {
        if (show) showStaticDialog(name);
        else dismissDialog(name);
    }

    public static void reload(String name) {
        if (name != null) _sendMessage(name, "PageFinished", pageFinishedPayload(PAGE_URL.get(name)));
    }

    public static void stop(String name) {}
    public static void goBack(String name) {}
    public static void goForward(String name) {}
    public static boolean canGoBack(String name) { return false; }
    public static boolean canGoForward(String name) { return false; }
    public static void cleanCache(String name) {}
    public static void clearCookies() {}
    public static void clearHttpAuthUsernamePassword(String host, String realm) {}
    public static void setCookie(String url, String cookie) {}
    public static String getCookie(String url, String key) { return ""; }
    public static String getUrl(String name) { return name != null ? PAGE_URL.getOrDefault(name, "") : ""; }
    public static String getUserAgent(String name) { return "TBReflourished/1.1"; }
    public static float getWebViewAlpha(String name) { return 1.0f; }
    public static void setWebViewAlpha(String name, float alpha) {}
    public static void setFrame(String name, int x, int y, int width, int height) {}
    public static void setPosition(String name, int x, int y) {}
    public static void setSize(String name, int width, int height) {}
    public static boolean animateTo(String name, int x, int y, int width, int height, float duration, float delay, String identifier) {
        if (name != null && identifier != null && !identifier.isEmpty()) {
            _sendMessage(name, "AnimateToFinished", identifier);
        }
        return true;
    }
    public static void addJavaScript(String name, String jsString, String identifier) {
        if (name != null && identifier != null && !identifier.isEmpty()) {
            _sendMessage(name, "AddJavaScriptFinished", "{\"identifier\":\"" + identifier + "\",\"resultCode\":\"0\",\"data\":\"\"}");
        }
    }
    public static void evaluateJavaScript(String name, String jsString, String identifier) {
        if (name != null && identifier != null && !identifier.isEmpty()) {
            _sendMessage(name, "EvalJavaScriptFinished", "{\"identifier\":\"" + identifier + "\",\"resultCode\":\"0\",\"data\":\"\"}");
        }
    }
    public static void addUrlScheme(String name, String scheme) {}
    public static void removeUrlScheme(String name, String scheme) {}
    public static void addSslExceptionDomain(String name, String domain) {}
    public static void removeSslExceptionDomain(String name, String domain) {}
    public static void addPermissionTrustDomain(String name, String domain) {}
    public static void removePermissionTrustDomain(String name, String domain) {}
    public static void setHeaderField(String name, String key, String value) {}
    public static void setUserAgent(String name, String userAgent) {}
    public static void setAllowAutoPlay(boolean flag) {}
    public static void setAllowJavaScriptOpenWindow(boolean flag) {}
    public static void setJavaScriptEnabled(boolean enabled) {}
    public static void setBackButtonEnabled(String name, boolean enabled) {}
    public static void setBackgroundColor(String name, float r, float g, float b, float a) {}
    public static void setBouncesEnabled(String name, boolean enabled) {}
    public static void setHorizontalScrollBarEnabled(String name, boolean enabled) {}
    public static void setVerticalScrollBarEnabled(String name, boolean enabled) {}
    public static void setImmersiveModeEnabled(String name, boolean enabled) {}
    public static void setLoadWithOverviewMode(String name, boolean overview) {}
    public static void setLogLevel(int level) {}
    public static void setOpenLinksInExternalBrowser(String name, boolean flag) {}
    public static void setShowSpinnerWhileLoading(String name, boolean flag) {}
    public static void setSpinnerText(String name, String text) {}
    public static void setUseWideViewPort(String name, boolean use) {}
    public static void setWebContentsDebuggingEnabled(boolean enabled) {}
    public static void setZoomEnabled(String name, boolean flag) {}
    public static void print(String name) {}
}
