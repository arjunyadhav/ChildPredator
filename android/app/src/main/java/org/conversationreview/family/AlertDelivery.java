package org.conversationreview.family;

import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import org.json.JSONObject;
import java.security.KeyStore;
import java.util.Arrays;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

public final class AlertDelivery extends JobService {
    private static final String STORE = "pending_alerts";
    private static final String KEY = "family-alert-queue-v1";
    private static final int JOB = 417;
    private static final int CHECK_IN = 418;
    private static final long DAY = 86400000L;

    private static SecretKey key() throws Exception {
        KeyStore store = KeyStore.getInstance("AndroidKeyStore");
        store.load(null);
        if (store.containsAlias(KEY)) return (SecretKey) store.getKey(KEY, null);
        KeyGenerator generator = KeyGenerator.getInstance("AES", "AndroidKeyStore");
        generator.init(new KeyGenParameterSpec.Builder(KEY, KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes("GCM").setEncryptionPaddings("NoPadding").build());
        return generator.generateKey();
    }

    static void enqueue(Context context, String token, String base, JSONObject alert) throws Exception {
        var queue = context.getSharedPreferences(STORE, MODE_PRIVATE);
        String id = alert.getString("event_id");
        JSONObject record = new JSONObject().put("token", token).put("base", base)
            .put("expires", System.currentTimeMillis() + DAY).put("alert", alert);
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE, key());
        byte[] data = cipher.doFinal(record.toString().getBytes(java.nio.charset.StandardCharsets.UTF_8));
        byte[] iv = cipher.getIV();
        byte[] packed = Arrays.copyOf(iv, iv.length + data.length);
        System.arraycopy(data, 0, packed, iv.length, data.length);
        if (!queue.edit().putString(id, Base64.encodeToString(packed, Base64.NO_WRAP)).commit())
            throw new java.io.IOException("Queue write failed");
        var scheduler = context.getSystemService(JobScheduler.class);
        scheduler.schedule(new JobInfo.Builder(JOB, new ComponentName(context, AlertDelivery.class))
            .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).setPersisted(true).build());
    }

    static void clear(Context context) {
        context.getSharedPreferences(STORE, MODE_PRIVATE).edit().clear().apply();
        context.getSystemService(JobScheduler.class).cancel(JOB);
        context.getSystemService(JobScheduler.class).cancel(CHECK_IN);
    }

    static void scheduleCheckIn(Context context) {
        var scheduler = context.getSystemService(JobScheduler.class);
        if (scheduler.getPendingJob(CHECK_IN) != null) return;
        scheduler.schedule(new JobInfo.Builder(CHECK_IN, new ComponentName(context, AlertDelivery.class))
            .setPeriodic(15 * 60 * 1000L).setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).setPersisted(true).build());
    }

    @Override public boolean onStartJob(JobParameters params) {
        Relay.IO.execute(() -> {
            boolean retry = false;
            var queue = getSharedPreferences(STORE, MODE_PRIVATE);
            var prefs = Relay.prefs(this);
            if (params.getJobId() == CHECK_IN) {
                try {
                    if (prefs.getBoolean("monitor", false)) {
                        Relay.request(prefs.getString("child_url", ""), "POST", "check-in", prefs.getString("child", ""), null);
                    }
                } catch (Exception ignored) {
                    // Android will run the next periodic check-in.
                }
                jobFinished(params, false);
                return;
            }
            for (var entry : queue.getAll().entrySet()) {
                try {
                    byte[] bytes = Base64.decode((String) entry.getValue(), Base64.NO_WRAP);
                    Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
                    cipher.init(Cipher.DECRYPT_MODE, key(), new GCMParameterSpec(128, bytes, 0, 12));
                    JSONObject record = new JSONObject(new String(cipher.doFinal(bytes, 12, bytes.length - 12),
                        java.nio.charset.StandardCharsets.UTF_8));
                    if (record.getLong("expires") > System.currentTimeMillis() && prefs.getBoolean("monitor", false)
                        && record.getString("token").equals(prefs.getString("child", ""))
                        && record.getString("base").equals(prefs.getString("child_url", ""))) {
                        JSONObject alert = record.getJSONObject("alert");
                        if (!"Help request".equals(alert.getString("app")) && !prefs.getBoolean("share_details", false)) {
                            alert.remove("preview");
                            alert.remove("contact");
                        }
                        FamilyPrivacy.seal(alert, prefs.getString("child_secret", ""));
                        Relay.request(record.getString("base"), "POST", "alerts", record.getString("token"), alert);
                        prefs.edit().putString("delivery", "Last advisory alert delivered.").apply();
                    }
                    queue.edit().remove(entry.getKey()).commit();
                } catch (Exception failure) { retry = true; }
            }
            jobFinished(params, retry);
        });
        return true;
    }
    @Override public boolean onStopJob(JobParameters params) { return true; }
}
