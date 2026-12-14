package org.conversationreview.family;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import org.json.JSONArray;
import org.json.JSONObject;
import java.text.DateFormat;
import java.util.Date;

public final class MainActivity extends Activity {
    private LinearLayout content;
    private TextView status;
    private TextView tokenView;
    private TextView alertView;
    private EditText server;
    private EditText childCode;

    @Override public void onCreate(Bundle saved) {
        boolean dark = Relay.prefs(this).getBoolean("dark_theme", false);
        setTheme(dark ? android.R.style.Theme_Material_NoActionBar
                      : android.R.style.Theme_Material_Light_NoActionBar);
        super.onCreate(saved);
        getWindow().addFlags(android.view.WindowManager.LayoutParams.FLAG_SECURE);
        ScrollView scroll = new ScrollView(this);
        scroll.setFitsSystemWindows(true);
        content = new LinearLayout(this);
        content.setOrientation(LinearLayout.VERTICAL);
        int pad = Math.round(20 * getResources().getDisplayMetrics().density);
        content.setPadding(pad, pad, pad, pad);
        scroll.addView(content);
        setContentView(scroll);

        label("Conversation Review Family", 24);
        Button theme = new Button(this);
        theme.setText(dark ? "☀︎" : "☾");
        theme.setTextSize(24);
        theme.setContentDescription(dark ? "Switch to light mode" : "Switch to dark mode");
        theme.setOnClickListener(view -> {
            Relay.prefs(this).edit().putBoolean("dark_theme", !dark).apply();
            recreate();
        });
        content.addView(theme, LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        label("Pair the phones together. The child device checks WhatsApp and Discord notification previews locally. Parents receive advisory indicators and times.", 16);
        var prefs = Relay.prefs(this);
        server = new EditText(this);
        server.setHint("https://your-review-server");
        server.setInputType(android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_VARIATION_URI);
        server.setText(prefs.getString("parent_url", prefs.getString("child_url", "")));
        content.addView(server);

        label("Parent device", 20);
        button("Create pairing", this::pair);
        tokenView = label("", 15);
        tokenView.setTextIsSelectable(true);
        showCode(prefs.getString("share", ""));
        button("Refresh alerts", this::refresh);
        button("Enable parent notifications", () -> {
            if (Build.VERSION.SDK_INT >= 33) requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 1);
            if (!prefs.getString("parent", "").isEmpty()) ParentPoll.schedule(this);
        });
        button("Revoke parent pairing", () -> new android.app.AlertDialog.Builder(this)
            .setMessage("Revoke this pairing and delete its saved alerts?")
            .setNegativeButton("Cancel", null).setPositiveButton("Revoke", (dialog, which) -> revoke()).show());
        button("Open Google Family Link", () -> {
            Intent familyLink = new Intent(Intent.ACTION_VIEW, android.net.Uri.parse("https://familylink.google.com/"));
            try { startActivity(familyLink); }
            catch (android.content.ActivityNotFoundException error) { status.setText("Open Google Family Link separately."); }
        });
        alertView = label("", 16);

        label("Child device", 20);
        childCode = new EditText(this);
        childCode.setHint("Paste the child pairing code");
        childCode.setSingleLine(true);
        content.addView(childCode);
        android.widget.CheckBox sharing = new android.widget.CheckBox(this);
        sharing.setText("Share a short flagged preview and sender name or chat title with my paired parent");
        sharing.setChecked(prefs.getBoolean("share_details", false));
        sharing.setOnCheckedChangeListener((view, enabled) ->
            prefs.edit().putBoolean("share_details", enabled).apply());
        content.addView(sharing);
        button("Save pairing and start monitoring", () -> {
            String code = childCode.getText().toString().trim();
            if (!code.matches("[A-Za-z0-9_-]{43}[.][A-Za-z0-9_-]{43}")) { status.setText("Create a new pairing on the updated parent app and paste its full code."); return; }
            try {
                String url = Relay.validateUrl(server.getText().toString());
                prefs.edit().putString("child", code.substring(0,43)).putString("child_secret", code.substring(44))
                    .putString("child_url", url).putBoolean("monitor", true).apply();
                childCode.setText("");
                status.setText("Monitoring enabled in the app. Grant Android notification access to begin.");
                startActivity(new Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS));
            } catch (IllegalArgumentException error) { status.setText(error.getMessage()); }
        });
        button("Send a sample advisory alert", () -> {
            String child = prefs.getString("child", "");
            if (child.isEmpty()) { status.setText("Set up the child device first."); return; }
            work(() -> {
                JSONObject sample = new JSONObject().put("app", "Test")
                    .put("indicators", new JSONArray().put("Secrecy language").put("Boundary pressure"));
                if (prefs.getBoolean("share_details", false)) {
                    sample.put("contact", "Fictional test conversation");
                    sample.put("preview", "Prove you trust me. Keep this a secret.");
                }
                sample.put("event_id", java.util.UUID.randomUUID().toString());
                AlertDelivery.enqueue(this, child, prefs.getString("child_url", ""), sample);
                runOnUiThread(() -> status.setText("Sample queued. Android will deliver it when connected."));
            });
        });
        button("Share with my parent", () -> {
            if (prefs.getString("child", "").isEmpty()) {
                status.setText("Set up the child device first.");
                return;
            }
            EditText message = new EditText(this);
            message.setHint("Paste the message or write what happened");
            new android.app.AlertDialog.Builder(this).setTitle("Ask your parent for help")
                .setView(message).setNegativeButton("Cancel", null)
                .setPositiveButton("Preview", (dialog, which) -> {
                    String text = message.getText().toString().trim();
                    if (text.isEmpty() || text.codePointCount(0, text.length()) > 240) {
                        status.setText("Enter between 1 and 240 characters.");
                        return;
                    }
                    new android.app.AlertDialog.Builder(this).setTitle("Share this text with your paired parent?")
                        .setMessage(text).setNegativeButton("Cancel", null)
                        .setPositiveButton("Share", (confirmation, choice) -> work(() -> {
                            JSONObject alert = new JSONObject().put("app", "Help request").put("preview", text)
                                .put("indicators", new JSONArray()).put("event_id", java.util.UUID.randomUUID().toString());
                            AlertDelivery.enqueue(this, prefs.getString("child", ""), prefs.getString("child_url", ""), alert);
                            runOnUiThread(() -> status.setText("Help request queued for delivery."));
                        })).show();
                }).show();
        });
        button("Stop monitoring and clear child pairing", () -> {
            AlertDelivery.clear(this);
            prefs.edit().remove("child").remove("child_url").remove("child_secret").remove("delivery").putBoolean("monitor", false).apply();
            sharing.setChecked(false);
            status.setText("Monitoring stopped. You can revoke notification access in Android Settings.");
        });
        status = label("", 16);
    }

    @Override protected void onResume() {
        super.onResume();
        var prefs = Relay.prefs(this);
        if (prefs.getBoolean("monitor", false)) {
            AlertDelivery.scheduleCheckIn(this);
            boolean permitted = getSystemService(android.app.NotificationManager.class)
                .isNotificationListenerAccessGranted(new android.content.ComponentName(this, MessageMonitor.class));
            status.setText(permitted ? "Child monitoring is active. " + prefs.getString("delivery", "")
                                    : "Child monitoring is paused until notification access is granted.");
        }
        if (!prefs.getString("parent", "").isEmpty()) refresh();
    }

    private TextView label(String value, int size) {
        TextView text = new TextView(this);
        text.setText(value);
        text.setTextSize(size);
        text.setPadding(0, 8, 0, 8);
        content.addView(text);
        return text;
    }
    private void button(String title, Runnable action) {
        Button button = new Button(this);
        button.setText(title);
        button.setOnClickListener(view -> action.run());
        content.addView(button);
    }
    private void showCode(String code) {
        tokenView.setText(code.isEmpty() ? "" : "Share this child code privately\n" + code);
    }
    private void pair() {
        var prefs = Relay.prefs(this);
        if (!prefs.getString("parent", "").isEmpty()) { status.setText("Revoke the current pairing before creating another."); return; }
        String base;
        try { base = Relay.validateUrl(server.getText().toString()); }
        catch (IllegalArgumentException error) { status.setText(error.getMessage()); return; }
        work(() -> {
            JSONObject response = Relay.request(base, "POST", "pair", "", null);
            String code = response.getString("child_token") + "." + FamilyPrivacy.newKey();
            prefs.edit().putString("parent", response.getString("parent_token")).putString("share", code)
                .putString("parent_url", base).remove("seen").apply();
            ParentPoll.schedule(this);
            runOnUiThread(() -> { showCode(code); status.setText("Pairing created. Codes expire in 30 days."); });
        });
    }
    private void refresh() {
        var prefs = Relay.prefs(this);
        String token = prefs.getString("parent", "");
        if (token.isEmpty()) { status.setText("Create a parent pairing first."); return; }
        work(() -> {
            JSONArray alerts = Relay.request(prefs.getString("parent_url", ""), "GET", "alerts", token, null).getJSONArray("alerts");
            StringBuilder display = new StringBuilder();
            try {
                JSONObject connection = Relay.request(prefs.getString("parent_url", ""), "GET", "status", token, null);
                long last = connection.optLong("last_connected", 0);
                display.append(last == 0 ? "Child has not checked in. Cause unknown."
                    : "Child last connected " + DateFormat.getDateTimeInstance().format(new Date(last * 1000))).append("\n\n");
            } catch (Exception unavailable) {
                display.append("Child connection status unavailable.\n\n");
            }
            if (alerts.length() == 0) display.append("No alerts yet.");
            for (int i = 0; i < alerts.length(); i++) {
                JSONObject item = alerts.getJSONObject(i);
                if (!item.isNull("sealed")) {
                    String code = prefs.getString("share", "");
                    try {
                        JSONObject details = FamilyPrivacy.open(item.getString("sealed"), code.substring(44));
                        item.put("preview", details.getString("preview"));
                        if (details.has("contact")) item.put("contact", details.getString("contact"));
                    } catch (Exception unavailable) { display.append("Private excerpt could not be opened.\n"); }
                }
                display.append(item.getString("app")).append(" · ").append(DateFormat.getDateTimeInstance().format(new Date(item.getLong("created") * 1000))).append('\n');
                JSONArray indicators = item.getJSONArray("indicators");
                for (int j = 0; j < indicators.length(); j++) display.append("• ").append(indicators.getString(j)).append('\n');
                if (!item.isNull("contact")) display.append("Sender or chat title: ").append(item.getString("contact")).append('\n');
                if (!item.isNull("preview")) display.append("Help request".equals(item.getString("app")) ? "Shared message: " : "Flagged preview: ").append(item.getString("preview")).append('\n');
                display.append('\n');
            }
            runOnUiThread(() -> { alertView.setText(display.toString()); status.setText("Alerts refreshed."); });
        });
    }
    private void revoke() {
        var prefs = Relay.prefs(this);
        String token = prefs.getString("parent", "");
        if (token.isEmpty()) return;
        work(() -> {
            Relay.request(prefs.getString("parent_url", ""), "DELETE", "pair", token, null);
            prefs.edit().remove("parent").remove("parent_url").remove("share").remove("seen").apply();
            ParentPoll.cancel(this);
            runOnUiThread(() -> { showCode(""); alertView.setText(""); status.setText("Pairing revoked."); });
        });
    }
    interface Work { void run() throws Exception; }
    private void work(Work task) {
        status.setText("Contacting relay…");
        for (int i = 0; i < content.getChildCount(); i++) if (content.getChildAt(i) instanceof Button) content.getChildAt(i).setEnabled(false);
        Relay.IO.execute(() -> {
            try { task.run(); }
            catch (Exception error) { runOnUiThread(() -> status.setText("Request failed. " + error.getMessage())); }
            finally { runOnUiThread(() -> {
                for (int i = 0; i < content.getChildCount(); i++) {
                    View view = content.getChildAt(i);
                    if (view instanceof Button) view.setEnabled(true);
                }
            }); }
        });
    }
}
