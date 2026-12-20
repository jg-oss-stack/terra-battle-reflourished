package com.tbreflourished.app;

import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.content.res.Configuration;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.ParcelFileDescriptor;
import android.util.Log;
import android.view.Gravity;
import android.view.InputEvent;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import java.io.File;
import java.lang.reflect.Constructor;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicReference;

/**
 * All-in-One launcher Activity for Terra Battle: Reflourished.
 *
 * Replaces com.unity3d.player.UnityPlayerActivity (exact 38-char length match)
 * in the merged APK:
 *   1. Checks for gdresources (internal or external Android/data/.../files/gdresources).
 *      If absent, shows a built-in one-tap importer for gdresources.zip / .tar.
 *   2. Starts the embedded reTB + Reflourished server on 127.0.0.1:8080 via Chaquopy.
 *   3. Waits for GET http://127.0.0.1:8080/health -> 200 OK.
 *   4. Instantiates com.unity3d.player.UnityPlayer via reflection and launches the game.
 */
public final class ReflourishedAct extends Activity {
    private static final String TAG = "TBReflourished";
    private static final int REQ_PICK_ASSETS = 9401;
    private static final int GUARD_LIMIT = 64;
    private static final String HEALTH_URL = "http://127.0.0.1:8080/health";
    private static final int READY_ATTEMPTS = 240;
    private static final long RETRY_DELAY_MS = 250;

    private static final ExecutorService STARTUP = Executors.newSingleThreadExecutor();
    private static final AtomicReference<CompletableFuture<Void>> READINESS = new AtomicReference<>();

    private TextView statusView;
    private ProgressBar progressBar;
    private LinearLayout buttonBox;
    private volatile Throwable startupFailure;
    private volatile Object unityPlayer;
    private volatile boolean destroyed;
    private volatile boolean resumed;
    private volatile boolean focused;
    private volatile boolean importing;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        installServiceConnectionGuard();
        if (findGdResourcesDir() == null) {
            showDataSetupScreen();
        } else {
            showBootScreen("Iniciando Terra Battle: Reflourished…", false);
            awaitService();
        }
    }

    /**
     * Prevents Android 16+ Unity 2017 bitter.jnibridge ServiceConnection crashes.
     */
    private void installServiceConnectionGuard() {
        new Handler(Looper.getMainLooper()).post(() -> {
            int swallowed = 0;
            while (true) {
                try {
                    Looper.loop();
                    return;
                } catch (NoSuchMethodError error) {
                    String msg = error.getMessage();
                    if (msg == null
                            || !msg.contains("android.content.ServiceConnection.onServiceConnected")
                            || ++swallowed > GUARD_LIMIT) {
                        throw error;
                    }
                    Log.w(TAG, "Ignored Android 16+ ServiceConnection bridge mismatch (" + swallowed + ")", error);
                }
            }
        });
    }

    private File findGdResourcesDir() {
        File internal = new File(new File(getFilesDir(), "retb"), "gdresources");
        if (hasDataU2017(internal)) return internal;
        File extRoot = getExternalFilesDir(null);
        if (extRoot != null) {
            File extGd = new File(extRoot, "gdresources");
            if (hasDataU2017(extGd)) return extGd;
            if (hasDataU2017(extRoot)) return extRoot;
        }
        return null;
    }

    private static boolean hasDataU2017(File dir) {
        if (dir == null || !dir.isDirectory()) return false;
        File u2017 = new File(dir, "data_u2017");
        if (u2017.isDirectory()) {
            String[] list = u2017.list();
            if (list != null && list.length > 0) return true;
        }
        File nested = new File(new File(dir, "gdresources"), "data_u2017");
        if (nested.isDirectory()) {
            String[] list = nested.list();
            return list != null && list.length > 0;
        }
        return false;
    }

    private void showDataSetupScreen() {
        File extRoot = getExternalFilesDir(null);
        String extHint = extRoot != null
                ? new File(extRoot, "gdresources").getAbsolutePath()
                : "Android/data/" + getPackageName() + "/files/gdresources";

        LinearLayout root = buildBaseLayout();
        addTitle(root, "Terra Battle: Reflourished");

        statusView = addBodyText(root,
                "Primera ejecucion: faltan los datos del juego (gdresources).\n\n"
                        + "Opcion 1: Toca 'Importar gdresources' y elige tu gdresources.zip o gdresources.tar.\n\n"
                        + "Opcion 2: Copia la carpeta gdresources descomprimida por USB en:\n"
                        + extHint);

        progressBar = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        progressBar.setIndeterminate(false);
        progressBar.setMax(100);
        progressBar.setVisibility(View.GONE);
        root.addView(progressBar, new LinearLayout.LayoutParams(-1, -2));

        buttonBox = new LinearLayout(this);
        buttonBox.setOrientation(LinearLayout.VERTICAL);
        buttonBox.setPadding(0, 32, 0, 0);

        Button pickBtn = makeButton("Importar gdresources (.zip / .tar)", 0xFF1F6FEB);
        pickBtn.setOnClickListener(v -> openFilePicker());
        buttonBox.addView(pickBtn);

        Button retryBtn = makeButton("Ya copie la carpeta — Iniciar juego", 0xFF238636);
        retryBtn.setOnClickListener(v -> {
            if (findGdResourcesDir() != null) {
                showBootScreen("Iniciando Terra Battle: Reflourished…", false);
                awaitService();
            } else {
                statusView.setText("Aun no se detecta data_u2017 en:\n" + extHint
                        + "\n\nImporta el .zip/.tar o copia la carpeta primero.");
            }
        });
        buttonBox.addView(retryBtn);

        Button skipBtn = makeButton("Iniciar de todas formas (sin pack local)", 0xFF30363D);
        skipBtn.setOnClickListener(v -> {
            showBootScreen("Iniciando Terra Battle: Reflourished…", false);
            awaitService();
        });
        buttonBox.addView(skipBtn);

        root.addView(buttonBox);
        setContentView(root);
    }

    private void openFilePicker() {
        if (importing) return;
        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        intent.setType("*/*");
        startActivityForResult(intent, REQ_PICK_ASSETS);
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode != REQ_PICK_ASSETS || resultCode != RESULT_OK || data == null) return;
        Uri uri = data.getData();
        if (uri == null) return;
        importArchiveUri(uri);
    }

    private void importArchiveUri(Uri uri) {
        importing = true;
        if (buttonBox != null) buttonBox.setVisibility(View.GONE);
        if (progressBar != null) {
            progressBar.setVisibility(View.VISIBLE);
            progressBar.setIndeterminate(true);
        }
        if (statusView != null) {
            statusView.setText("Importando gdresources…\nEsto puede tardar unos minutos (4.5 GB). No cierres la app.");
        }

        final Handler ui = new Handler(Looper.getMainLooper());
        STARTUP.execute(() -> {
            ParcelFileDescriptor pfd = null;
            try {
                if (!Python.isStarted()) {
                    Python.start(new AndroidPlatform(getApplicationContext()));
                }
                pfd = getContentResolver().openFileDescriptor(uri, "r");
                if (pfd == null) throw new IllegalStateException("No se pudo abrir el archivo seleccionado.");
                File dest = new File(new File(getFilesDir(), "retb"), "gdresources");
                dest.mkdirs();

                PyObject mod = Python.getInstance().getModule("aio_boot");
                // Poll progress on UI thread
                final boolean[] done = {false};
                Runnable poller = new Runnable() {
                    @Override
                    public void run() {
                        if (done[0] || destroyed) return;
                        try {
                            int pct = mod.callAttr("get_import_percent").toInt();
                            if (pct > 0 && progressBar != null) {
                                progressBar.setIndeterminate(false);
                                progressBar.setProgress(Math.min(100, pct));
                            }
                            if (statusView != null && pct > 0) {
                                statusView.setText("Importando gdresources… " + pct + "%\nNo cierres la app.");
                            }
                        } catch (Throwable ignored) { }
                        ui.postDelayed(this, 600);
                    }
                };
                ui.postDelayed(poller, 600);

                String err = mod.callAttr("import_archive_fd", pfd.detachFd(), dest.getAbsolutePath()).toString();
                done[0] = true;
                importing = false;

                ui.post(() -> {
                    if (destroyed) return;
                    if (!err.isEmpty()) {
                        if (buttonBox != null) buttonBox.setVisibility(View.VISIBLE);
                        if (progressBar != null) progressBar.setVisibility(View.GONE);
                        if (statusView != null) statusView.setText("Error al importar:\n" + err);
                    } else {
                        showBootScreen("Datos importados! Iniciando Terra Battle: Reflourished…", false);
                        awaitService();
                    }
                });
            } catch (Throwable t) {
                importing = false;
                Log.e(TAG, "Import failed", t);
                ui.post(() -> {
                    if (destroyed) return;
                    if (buttonBox != null) buttonBox.setVisibility(View.VISIBLE);
                    if (progressBar != null) progressBar.setVisibility(View.GONE);
                    if (statusView != null) statusView.setText("Error al importar:\n" + t.getMessage());
                });
            } finally {
                if (pfd != null) {
                    try { pfd.close(); } catch (Throwable ignored) { }
                }
            }
        });
    }

    private void showBootScreen(String message, boolean failed) {
        LinearLayout root = buildBaseLayout();
        addTitle(root, "Terra Battle: Reflourished");
        statusView = addBodyText(root, message);
        if (!failed) {
            ProgressBar spinner = new ProgressBar(this);
            root.addView(spinner);
        } else {
            Button retry = makeButton("Reintentar", 0xFF1F6FEB);
            retry.setOnClickListener(v -> {
                READINESS.set(null);
                startupFailure = null;
                showBootScreen("Reintentando iniciar servidor…", false);
                awaitService();
            });
            root.addView(retry);

            Button copy = makeButton("Copiar error", 0xFF30363D);
            copy.setOnClickListener(v -> {
                String msg = startupFailure != null ? Log.getStackTraceString(startupFailure) : "unknown";
                ((ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE))
                        .setPrimaryClip(ClipData.newPlainText("TBReflourished error", msg));
                statusView.setText("Error copiado al portapapeles.");
            });
            root.addView(copy);
        }
        setContentView(root);
    }

    private void awaitService() {
        CompletableFuture<Void> ready = ensureStarted();
        ready.whenComplete((ignored, failure) -> runOnUiThread(() -> {
            if (destroyed) return;
            if (failure != null) {
                startupFailure = unwrap(failure);
                Log.e(TAG, "Embedded server failed", startupFailure);
                showBootScreen("No se pudo iniciar el servidor embebido:\n" + startupFailure.getMessage(), true);
                return;
            }
            showUnity();
        }));
    }

    private CompletableFuture<Void> ensureStarted() {
        CompletableFuture<Void> existing = READINESS.get();
        if (existing != null) return existing;
        CompletableFuture<Void> candidate = CompletableFuture.runAsync(this::startAndProbe, STARTUP);
        if (READINESS.compareAndSet(null, candidate)) return candidate;
        return READINESS.get();
    }

    private void startAndProbe() {
        if (!Python.isStarted()) {
            Python.start(new AndroidPlatform(getApplicationContext()));
        }
        File extRoot = getExternalFilesDir(null);
        String extPath = extRoot != null ? extRoot.getAbsolutePath() : getFilesDir().getAbsolutePath();
        File gd = findGdResourcesDir();
        String gdPath = gd != null ? gd.getAbsolutePath() : new File(new File(getFilesDir(), "retb"), "gdresources").getAbsolutePath();

        PyObject bootMod = Python.getInstance().getModule("aio_boot");
        // Check OTA mod updates before starting reTB (short timeout, safe offline)
        final Handler ui = new Handler(Looper.getMainLooper());
        final boolean[] otaDone = {false};
        Runnable otaPoller = new Runnable() {
            @Override
            public void run() {
                if (otaDone[0] || destroyed) return;
                try {
                    String s = bootMod.callAttr("get_ota_status").toString();
                    if (!s.isEmpty() && statusView != null) {
                        statusView.setText(s);
                    }
                } catch (Throwable ignored) { }
                ui.postDelayed(this, 300);
            }
        };
        ui.postDelayed(otaPoller, 200);
        try {
            bootMod.callAttr("run_ota_check", getFilesDir().getAbsolutePath(), extPath, BuildConfig.OTA_MANIFEST_URL, gdPath);
        } catch (Throwable t) {
            Log.w(TAG, "OTA check skipped", t);
        } finally {
            otaDone[0] = true;
        }

        ui.post(() -> {
            if (!destroyed && statusView != null) {
                statusView.setText("Iniciando Terra Battle: Reflourished…");
            }
        });

        bootMod.callAttr("start_server", getFilesDir().getAbsolutePath(), extPath, gdPath);

        Throwable last = null;
        for (int i = 0; i < READY_ATTEMPTS; i++) {
            try {
                if (healthOk()) return;
            } catch (Throwable t) {
                last = t;
            }
            try {
                String pyErr = bootMod.callAttr("get_last_error").toString();
                if (pyErr != null && !pyErr.isEmpty()) {
                    throw new IllegalStateException("Python error: " + pyErr);
                }
            } catch (IllegalStateException ise) {
                throw ise;
            } catch (Throwable ignored) { }
            try {
                Thread.sleep(RETRY_DELAY_MS);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                throw new IllegalStateException("Interrupted waiting for server", e);
            }
        }
        throw new IllegalStateException("Timeout esperando a 127.0.0.1:8080/health", last);
    }

    private static boolean healthOk() throws Exception {
        HttpURLConnection conn = (HttpURLConnection) new URL(HEALTH_URL).openConnection();
        conn.setConnectTimeout(500);
        conn.setReadTimeout(500);
        conn.setRequestMethod("GET");
        try {
            return conn.getResponseCode() == HttpURLConnection.HTTP_OK;
        } finally {
            conn.disconnect();
        }
    }

    private void showUnity() {
        try {
            Class<?> type = Class.forName("com.unity3d.player.UnityPlayer");
            Constructor<?> ctor = type.getConstructor(Context.class);
            unityPlayer = ctor.newInstance(this);
            setContentView((View) unityPlayer);
            callUnity("requestFocus");
            if (resumed) callUnity("resume");
            if (focused) callUnity("windowFocusChanged", new Class<?>[]{boolean.class}, true);
        } catch (Throwable t) {
            startupFailure = t;
            Log.e(TAG, "UnityPlayer launch failed", t);
            showBootScreen("No se pudo iniciar UnityPlayer:\n" + t.getMessage(), true);
        }
    }

    private LinearLayout buildBaseLayout() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setGravity(Gravity.CENTER);
        root.setPadding(56, 56, 56, 56);
        root.setBackgroundColor(0xFF0D1117);
        return root;
    }

    private void addTitle(LinearLayout root, String title) {
        TextView tv = new TextView(this);
        tv.setText(title);
        tv.setTextColor(0xFF58A6FF);
        tv.setTextSize(22);
        tv.setGravity(Gravity.CENTER);
        tv.setPadding(0, 0, 0, 28);
        root.addView(tv);
    }

    private TextView addBodyText(LinearLayout root, String text) {
        TextView tv = new TextView(this);
        tv.setText(text);
        tv.setTextColor(Color.WHITE);
        tv.setTextSize(15);
        tv.setGravity(Gravity.CENTER);
        tv.setPadding(0, 0, 0, 28);
        root.addView(tv, new LinearLayout.LayoutParams(-1, -2));
        return tv;
    }

    private Button makeButton(String label, int bgColor) {
        Button b = new Button(this);
        b.setText(label);
        b.setTextColor(Color.WHITE);
        b.setBackgroundColor(bgColor);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
        lp.setMargins(0, 12, 0, 12);
        b.setLayoutParams(lp);
        return b;
    }

    private void callUnity(String name, Class<?>[] types, Object... args) {
        if (unityPlayer == null) return;
        try {
            unityPlayer.getClass().getMethod(name, types).invoke(unityPlayer, args);
        } catch (ReflectiveOperationException ignored) { }
    }

    private void callUnity(String name) {
        callUnity(name, new Class<?>[0]);
    }

    private boolean injectUnityEvent(InputEvent event) {
        if (unityPlayer == null) return false;
        try {
            return (Boolean) unityPlayer.getClass().getMethod("injectEvent", InputEvent.class)
                    .invoke(unityPlayer, event);
        } catch (ReflectiveOperationException ignored) {
            return false;
        }
    }

    @Override protected void onResume() { super.onResume(); resumed = true; callUnity("resume"); }
    @Override protected void onPause() { resumed = false; callUnity("pause"); super.onPause(); }
    @Override public void onWindowFocusChanged(boolean hasFocus) { super.onWindowFocusChanged(hasFocus); focused = hasFocus; callUnity("windowFocusChanged", new Class<?>[]{boolean.class}, hasFocus); }
    @Override public void onConfigurationChanged(Configuration config) { super.onConfigurationChanged(config); callUnity("configurationChanged", new Class<?>[]{Configuration.class}, config); }
    @Override public void onLowMemory() { super.onLowMemory(); callUnity("lowMemory"); }
    @Override protected void onNewIntent(Intent intent) { super.onNewIntent(intent); setIntent(intent); callUnity("newIntent", new Class<?>[]{Intent.class}, intent); }
    @Override public boolean dispatchKeyEvent(KeyEvent event) {
        return event.getAction() == KeyEvent.ACTION_MULTIPLE
                ? injectUnityEvent(event) : super.dispatchKeyEvent(event);
    }
    @Override public boolean onKeyUp(int keyCode, KeyEvent event) { return injectUnityEvent(event) || super.onKeyUp(keyCode, event); }
    @Override public boolean onTouchEvent(MotionEvent event) { return injectUnityEvent(event) || super.onTouchEvent(event); }
    @Override public boolean dispatchGenericMotionEvent(MotionEvent event) { return injectUnityEvent(event) || super.dispatchGenericMotionEvent(event); }
    @Override protected void onDestroy() { destroyed = true; callUnity("quit"); unityPlayer = null; super.onDestroy(); }

    private static Throwable unwrap(Throwable t) {
        Throwable cur = t;
        while (cur.getCause() != null && cur.getCause() != cur) cur = cur.getCause();
        return cur;
    }
}
