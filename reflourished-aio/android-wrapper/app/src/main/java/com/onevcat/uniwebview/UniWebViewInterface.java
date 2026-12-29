package com.onevcat.uniwebview;

import android.app.Activity;
import android.app.AlertDialog;
import android.graphics.Color;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Build;
import android.text.Html;
import android.text.Spanned;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TableLayout;
import android.widget.TableRow;
import android.widget.TextView;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileInputStream;
import java.io.InputStreamReader;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Crash-free, native-UI replacement for UniWebViewInterface.
 *
 * Replaces the gutted stub in terra-battle-5-5-7-reTB-64bit-webview-full.apk:
 *   - Never instantiates Chromium WebView (avoids Android 15/16 WebView crashes).
 *   - Fetches live What's New text from the embedded Reflourished server (with
 *     instant static fallback) so OTA events appear automatically.
 *   - Parses Pact Line-up HTML (file:// or loadHTMLString) into a super-organized,
 *     color-coded native TableLayout grouped by Class (Z / SS / S / A / B) with
 *     total class rates and right-aligned per-unit drop percentages.
 */
public class UniWebViewInterface {
    private static final String TAG = "TBReflourishedWebView";

    private static final Map<String, String> PAGE_TITLE = new ConcurrentHashMap<>();
    private static final Map<String, String> PAGE_TEXT = new ConcurrentHashMap<>();
    private static final Map<String, String> PAGE_HTML = new ConcurrentHashMap<>();
    private static final Map<String, String> PAGE_URL = new ConcurrentHashMap<>();
    private static final Map<String, AlertDialog> DIALOGS = new ConcurrentHashMap<>();

    private static final String STATIC_NEWS_TEXT =
            "Terra Battle: Reflourished v1.2.0 (End of the Year Update)\n"
            + "==========================================================\n\n"
            + "• Active Event (Live on BOTH Pact of Truth & Pact of Fate):\n"
            + "  - End of the Year 2026 All-Stars Banner: ALL 132 Units including EVERY\n"
            + "    Collab (TB2, FFXV Noctis, The Last Story, Mobius FF, Little Noah &\n"
            + "    Lucia — 15% Z / 25% SS / 25% S + 1x Class Z guaranteed on 10-pull!)\n\n"
            + "• Endgame Overhaul & Reforged Relics:\n"
            + "  - 4 Pinnacle Z Reforged Companions: Grand Ragnarok, Grand Rune,\n"
            + "    Holy Bow of Genji & Star Master Reforged.\n"
            + "  - Tiered Early/Mid/Endgame Drops across Melting Pot I-III (custom\n"
            + "    banners), Towers of Temptation (9010-9013), 12 Solo Eidolons\n"
            + "    (4100-4111) & Captive Golem (2008).\n\n"
            + "• Progression, QoL & Stability:\n"
            + "  - 100% Cumulative Team Luck (cap 100 + overflow boosts C/D + Cores/Coins).\n"
            + "  - Shared Job Levels & Companions unlocked from start (Lv. 25 floor).\n"
            + "  - 25% Battle-End Luck (+1.0/+2.0/+3.0) & 25% Battle-End Skill Boost (+1.0%).\n"
            + "  - 1-Hour Trading Post Refresh + 75% Off + Lustrous Tail (5 Cores).\n"
            + "  - 4 Daily Quests/Day (2 slots rotating every 12h AM/PM UTC).\n"
            + "  - 5x EXP + Free Stamina Refills + Daily +250 Energy.\n"
            + "  - Android 15/16 Stability Fix (libhighaddressfix.so + auto UnityCache wipe).\n\n"
            + "• Source & Automatic OTA Updates:\n"
            + "  - github.com/jg-oss-stack/terra-battle-reflourished";

    private static final Pattern ROW_PATTERN = Pattern.compile("(?is)<tr[^>]*>(.*?)</tr>");
    private static final Pattern CELL_PATTERN = Pattern.compile("(?is)<t[dh][^>]*>(.*?)</t[dh]>");
    private static final Pattern RANK_IMG_PATTERN = Pattern.compile("(?i)([a-z]+)_rank\\.png");
    private static final Pattern PCT_PATTERN = Pattern.compile("(\\d+(?:\\.\\d+)?)\\s*%");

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

    private static String fetchLocalNews() {
        HttpURLConnection conn = null;
        try {
            URL u = new URL("http://127.0.0.1:8080/reflourished/api/news_text");
            conn = (HttpURLConnection) u.openConnection();
            conn.setConnectTimeout(350);
            conn.setReadTimeout(450);
            conn.setRequestMethod("GET");
            if (conn.getResponseCode() == 200) {
                StringBuilder sb = new StringBuilder();
                try (BufferedReader br = new BufferedReader(
                        new InputStreamReader(conn.getInputStream(), StandardCharsets.UTF_8))) {
                    String line;
                    while ((line = br.readLine()) != null) {
                        sb.append(line).append('\n');
                    }
                }
                String res = sb.toString().trim();
                if (!res.isEmpty()) return res;
            }
        } catch (Throwable ignored) {
        } finally {
            if (conn != null) conn.disconnect();
        }
        return STATIC_NEWS_TEXT;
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

    private static String stripTags(String html) {
        if (html == null || html.isEmpty()) return "";
        String cleaned = html
                .replaceAll("(?is)<br\\s*/?>", " ")
                .replaceAll("(?is)<[^>]+>", " ");
        Spanned spanned = Build.VERSION.SDK_INT >= 24
                ? Html.fromHtml(cleaned, Html.FROM_HTML_MODE_LEGACY)
                : Html.fromHtml(cleaned);
        return spanned.toString().replaceAll("\\s+", " ").trim();
    }

    private static String htmlToReadableText(String html) {
        if (html == null || html.isEmpty()) return "";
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

    private static final class LineupRow {
        final String rank;
        final String name;
        final String rate;
        final double rateVal;

        LineupRow(String rank, String name, String rate, double rateVal) {
            this.rank = rank;
            this.name = name;
            this.rate = rate;
            this.rateVal = rateVal;
        }
    }

    private static final class LineupSection {
        final String rank;
        final List<LineupRow> rows = new ArrayList<>();
        double totalRate = 0.0;

        LineupSection(String rank) {
            this.rank = rank;
        }
    }

    private static String normalizeRank(String raw) {
        if (raw == null) return "";
        String up = raw.trim().toUpperCase(Locale.US);
        if (up.equals("Z") || up.equals("SS") || up.equals("S") || up.equals("A") || up.equals("B") || up.equals("C") || up.equals("D")) {
            return up;
        }
        return "";
    }

    private static int rankOrder(String rank) {
        switch (rank) {
            case "Z":  return 0;
            case "SS": return 1;
            case "S":  return 2;
            case "A":  return 3;
            case "B":  return 4;
            case "C":  return 5;
            case "D":  return 6;
            default:   return 99;
        }
    }

    private static int rankColor(String rank) {
        switch (rank) {
            case "Z":  return 0xFFFFD700; // Gold
            case "SS": return 0xFFCE93D8; // Purple
            case "S":  return 0xFF64B5F6; // Sky Blue
            case "A":  return 0xFF81C784; // Green
            case "B":  return 0xFFB0BEC5; // Silver
            default:   return 0xFFE6EDF3;
        }
    }

    private static int rankBannerBg(String rank) {
        switch (rank) {
            case "Z":  return 0xFF3A2E0B;
            case "SS": return 0xFF2B1838;
            case "S":  return 0xFF102840;
            case "A":  return 0xFF132E1C;
            case "B":  return 0xFF1E262E;
            default:   return 0xFF1F2937;
        }
    }

    private static List<LineupSection> parseLineupSections(String html) {
        List<LineupSection> sections = new ArrayList<>();
        if (html == null || html.isEmpty()) return sections;

        String body = html
                .replaceAll("(?is)<head[^>]*>.*?</head>", "")
                .replaceAll("(?is)<style[^>]*>.*?</style>", "")
                .replaceAll("(?is)<script[^>]*>.*?</script>", "");

        Matcher rowMatcher = ROW_PATTERN.matcher(body);
        String currentRank = "";
        LineupSection currentSection = null;

        while (rowMatcher.find()) {
            String rowHtml = rowMatcher.group(1);
            if (rowHtml == null) continue;

            Matcher rm = RANK_IMG_PATTERN.matcher(rowHtml);
            String rowRank = "";
            if (rm.find()) {
                rowRank = normalizeRank(rm.group(1));
            }

            List<String> cells = new ArrayList<>();
            Matcher cm = CELL_PATTERN.matcher(rowHtml);
            while (cm.find()) {
                String txt = stripTags(cm.group(1));
                if (!txt.isEmpty()) {
                    cells.add(txt);
                }
            }

            if (cells.isEmpty() && !rowRank.isEmpty()) {
                currentRank = rowRank;
                continue;
            }
            if (cells.isEmpty()) continue;

            // Skip generic table headers like "Name | Rate"
            if (cells.size() >= 2 && cells.get(0).equalsIgnoreCase("name") && cells.get(1).toLowerCase(Locale.US).contains("rate")) {
                continue;
            }

            // Detect rank from first cell if text-based ("Z", "SS", "S", "A", "B")
            if (rowRank.isEmpty() && cells.size() >= 2) {
                String maybe = normalizeRank(cells.get(0));
                if (!maybe.isEmpty()) {
                    rowRank = maybe;
                    cells.remove(0);
                }
            }

            // Find rate cell (contains '%')
            String rateStr = "";
            double rateVal = 0.0;
            int rateIdx = -1;
            for (int i = cells.size() - 1; i >= 0; i--) {
                Matcher pm = PCT_PATTERN.matcher(cells.get(i));
                if (pm.find()) {
                    rateStr = pm.group(1) + "%";
                    try { rateVal = Double.parseDouble(pm.group(1)); } catch (NumberFormatException ignored) {}
                    rateIdx = i;
                    break;
                }
            }

            if (rateIdx < 0) {
                // Header / section title row (e.g. "Class Z (65%)")
                if (!rowRank.isEmpty()) currentRank = rowRank;
                continue;
            }

            StringBuilder nameBuilder = new StringBuilder();
            for (int i = 0; i < cells.size(); i++) {
                if (i == rateIdx) continue;
                if (nameBuilder.length() > 0) nameBuilder.append(" — ");
                nameBuilder.append(cells.get(i));
            }
            String unitName = nameBuilder.toString().trim();
            if (unitName.isEmpty()) continue;

            String effectiveRank = !rowRank.isEmpty() ? rowRank : (!currentRank.isEmpty() ? currentRank : "OTHER");
            if (currentSection == null || !currentSection.rank.equals(effectiveRank)) {
                // Reuse existing section if same rank already exists
                LineupSection found = null;
                for (LineupSection s : sections) {
                    if (s.rank.equals(effectiveRank)) { found = s; break; }
                }
                if (found == null) {
                    found = new LineupSection(effectiveRank);
                    sections.add(found);
                }
                currentSection = found;
            }
            currentSection.rows.add(new LineupRow(effectiveRank, unitName, rateStr, rateVal));
            currentSection.totalRate += rateVal;
        }
        sections.sort((a, b) -> Integer.compare(rankOrder(a.rank), rankOrder(b.rank)));
        return sections;
    }

    private static View buildLineupTableView(Activity act, String html, String fallbackText) {
        List<LineupSection> sections = parseLineupSections(html);
        if (sections.isEmpty()) {
            TextView tv = new TextView(act);
            tv.setText(fallbackText);
            tv.setTextColor(Color.WHITE);
            tv.setTextSize(14f);
            tv.setLineSpacing(6f, 1.0f);
            tv.setTextIsSelectable(true);
            return tv;
        }

        LinearLayout container = new LinearLayout(act);
        container.setOrientation(LinearLayout.VERTICAL);

        // Summary header bar showing total class probabilities
        LinearLayout summaryBox = new LinearLayout(act);
        summaryBox.setOrientation(LinearLayout.VERTICAL);
        summaryBox.setBackgroundColor(0xFF161B22);
        summaryBox.setPadding(24, 18, 24, 18);

        TextView sumTitle = new TextView(act);
        int totalUnitsCount = 0;
        for (LineupSection sec : sections) totalUnitsCount += sec.rows.size();
        String bannerHint = totalUnitsCount >= 100
                ? "END OF THE YEAR 2026 ALL-STARS  •  DROP RATE SUMMARY"
                : (totalUnitsCount <= 25
                        ? "TB2 & ALL-COLLABS GUARDIANS PACT  •  DROP RATE SUMMARY"
                        : "PACT LINE-UP  •  DROP RATE SUMMARY");
        sumTitle.setText(bannerHint);
        sumTitle.setTextColor(0xFF58A6FF);
        sumTitle.setTextSize(12f);
        sumTitle.setTypeface(Typeface.DEFAULT_BOLD);
        summaryBox.addView(sumTitle);

        int totalUnits = 0;
        StringBuilder sumLine = new StringBuilder();
        for (LineupSection sec : sections) {
            totalUnits += sec.rows.size();
            if (sumLine.length() > 0) sumLine.append("\n");
            String label = sec.rank.equals("OTHER") ? "Pool" : ("Class " + sec.rank);
            sumLine.append(String.format(Locale.US, "• %-8s  %6.2f%%   (%d units)", label, sec.totalRate, sec.rows.size()));
        }
        TextView sumRates = new TextView(act);
        sumRates.setText(sumLine.toString() + "\nTotal Listed: " + totalUnits + " units");
        sumRates.setTextColor(0xFFE6EDF3);
        sumRates.setTextSize(13f);
        sumRates.setTypeface(Typeface.MONOSPACE);
        sumRates.setPadding(0, 8, 0, 0);
        summaryBox.addView(sumRates);
        container.addView(summaryBox);

        // One organized TableLayout per Class section
        for (LineupSection sec : sections) {
            TextView secHeader = new TextView(act);
            String label = sec.rank.equals("OTHER")
                    ? String.format(Locale.US, "SUMMON POOL  (%d units — %.2f%%)", sec.rows.size(), sec.totalRate)
                    : String.format(Locale.US, "★ CLASS %s   (%d units — %.2f%% total)", sec.rank, sec.rows.size(), sec.totalRate);
            secHeader.setText(label);
            secHeader.setTextColor(rankColor(sec.rank));
            secHeader.setBackgroundColor(rankBannerBg(sec.rank));
            secHeader.setTypeface(Typeface.DEFAULT_BOLD);
            secHeader.setTextSize(14f);
            secHeader.setPadding(22, 14, 22, 14);
            LinearLayout.LayoutParams hdrLp = new LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
            hdrLp.topMargin = 20;
            container.addView(secHeader, hdrLp);

            TableLayout table = new TableLayout(act);
            table.setStretchAllColumns(false);
            table.setColumnStretchable(0, true);

            // Column headers
            TableRow colHdr = new TableRow(act);
            colHdr.setBackgroundColor(0xFF21262D);
            colHdr.setPadding(20, 8, 20, 8);
            TextView hName = new TextView(act);
            hName.setText("Character / Companion");
            hName.setTextColor(0xFF8B949E);
            hName.setTextSize(12f);
            hName.setTypeface(Typeface.DEFAULT_BOLD);
            TextView hRate = new TextView(act);
            hRate.setText("Rate");
            hRate.setTextColor(0xFF8B949E);
            hRate.setTextSize(12f);
            hRate.setTypeface(Typeface.DEFAULT_BOLD);
            hRate.setGravity(Gravity.END);
            colHdr.addView(hName);
            colHdr.addView(hRate);
            table.addView(colHdr);

            for (int i = 0; i < sec.rows.size(); i++) {
                LineupRow r = sec.rows.get(i);
                TableRow tr = new TableRow(act);
                tr.setBackgroundColor((i % 2 == 0) ? 0xFF0D1117 : 0xFF161B22);
                tr.setPadding(20, 10, 20, 10);

                TextView cName = new TextView(act);
                cName.setText(r.name);
                cName.setTextColor(0xFFE6EDF3);
                cName.setTextSize(13.5f);
                cName.setPadding(0, 0, 16, 0);

                TextView cRate = new TextView(act);
                cRate.setText(r.rate);
                cRate.setTextColor(rankColor(sec.rank));
                cRate.setTextSize(13.5f);
                cRate.setTypeface(Typeface.MONOSPACE, Typeface.BOLD);
                cRate.setGravity(Gravity.END);

                tr.addView(cName);
                tr.addView(cRate);
                table.addView(tr);
            }
            container.addView(table);
        }
        return container;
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
                String rawHtml = PAGE_HTML.get(name);

                ScrollView scroll = new ScrollView(act);
                scroll.setBackgroundColor(0xFF0D1117);
                scroll.setPadding(24, 24, 24, 24);

                if (rawHtml != null && !rawHtml.isEmpty()) {
                    scroll.addView(buildLineupTableView(act, rawHtml, body));
                } else {
                    TextView tv = new TextView(act);
                    tv.setText(body);
                    tv.setTextColor(Color.WHITE);
                    tv.setTextSize(14f);
                    tv.setLineSpacing(6f, 1.0f);
                    tv.setTextIsSelectable(true);
                    scroll.addView(tv);
                }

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
            PAGE_HTML.remove(name);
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
            PAGE_HTML.put(name, rawHtml);
            PAGE_TEXT.put(name, parsed.isEmpty() ? "No lineup entries available." : parsed);
            _sendMessage(name, "PageFinished", pageFinishedPayload(safeUrl));
            return;
        }

        PAGE_HTML.remove(name);
        String liveNews = fetchLocalNews();
        if (safeUrl.contains("news")) {
            PAGE_TITLE.put(name, "What's New — Reflourished");
            PAGE_TEXT.put(name, liveNews);
        } else if (safeUrl.contains("support") || safeUrl.contains("license") || safeUrl.contains("terms")) {
            PAGE_TITLE.put(name, "Terra Battle: Reflourished Info");
            PAGE_TEXT.put(name, liveNews);
        } else {
            PAGE_TITLE.put(name, "Terra Battle: Reflourished");
            PAGE_TEXT.put(name, liveNews);
        }
        _sendMessage(name, "PageFinished", pageFinishedPayload(safeUrl));
    }

    public static void loadHTMLString(String name, String htmlString, String baseUrl) {
        if (name == null) return;
        PAGE_URL.put(name, baseUrl != null ? baseUrl : "http://127.0.0.1:8080/");
        PAGE_TITLE.put(name, "Pact Line-up (Drop Rates)");
        PAGE_HTML.put(name, htmlString != null ? htmlString : "");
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
    public static String getUserAgent(String name) { return "TBReflourished/1.2.0"; }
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
