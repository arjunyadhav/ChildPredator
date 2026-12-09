package org.conversationreview.family;

import android.app.Notification;
import android.os.Bundle;
import android.service.notification.NotificationListenerService;
import android.service.notification.StatusBarNotification;
import org.json.JSONArray;
import org.json.JSONObject;
import java.util.HashMap;
import java.util.regex.Pattern;

public final class MessageMonitor extends NotificationListenerService {
    private final HashMap<String, Long> sent = new HashMap<>();
    private JSONObject phrases;

    static JSONArray indicators(String text, JSONObject phrases) throws Exception {
        for (var keys = phrases.keys(); keys.hasNext();) {
            String english = keys.next();
            JSONArray variants = phrases.getJSONArray(english);
            for (int i = 0; i < variants.length(); i++) {
                String variant = Pattern.quote(variants.getString(i));
                text = text.replaceAll("(?i)\\b" + variant + "\\b", java.util.regex.Matcher.quoteReplacement(english));
            }
        }
        JSONArray labels = new JSONArray();
        if (Pattern.compile("(?i)\\b(?:keep (?:this|it) a secret|don['’]t tell anyone)\\b").matcher(text).find()) labels.put("Secrecy language");
        if (Pattern.compile("(?i)\\b(?:move to a private chat|switch to private messages)\\b").matcher(text).find()) labels.put("Private channel request");
        if (Pattern.compile("(?i)\\b(?:you owe me|prove you trust me)\\b").matcher(text).find()) labels.put("Boundary pressure");
        return labels;
    }

    private static String excerpt(CharSequence content, int limit) {
        String text = content.toString().trim();
        int end = text.offsetByCodePoints(0, Math.min(limit, text.codePointCount(0, text.length())));
        return text.substring(0, end);
    }

    @Override public void onNotificationPosted(StatusBarNotification entry) {
        var prefs = Relay.prefs(this);
        String childToken = prefs.getString("child", "");
        if (childToken.isEmpty() || !prefs.getBoolean("monitor", false)) return;
        String app;
        switch (entry.getPackageName()) {
            case "com.whatsapp": case "com.whatsapp.w4b": app = "WhatsApp"; break;
            case "com.discord": app = "Discord"; break;
            default: return;
        }
        Notification notification = entry.getNotification();
        if ((notification.flags & Notification.FLAG_GROUP_SUMMARY) != 0) return;
        Bundle extras = notification.extras;
        if (extras == null) return;
        CharSequence contactName = extras.getCharSequence(Notification.EXTRA_TITLE);
        CharSequence preview = extras.getCharSequence(Notification.EXTRA_BIG_TEXT);
        if (preview == null) preview = extras.getCharSequence(Notification.EXTRA_TEXT);
        Notification.Style style = Notification.Builder.recoverBuilder(this, notification).getStyle();
        if (style instanceof Notification.MessagingStyle) {
            var messages = ((Notification.MessagingStyle) style).getMessages();
            if (!messages.isEmpty()) {
                var latest = messages.get(messages.size() - 1);
                // MessagingStyle uses a null sender for a reply from this device.
                if (latest.getSender() == null) return;
                contactName = latest.getSender();
                preview = latest.getText();
            }
        }
        if (preview == null || preview.length() == 0) return;
        long posted = entry.getPostTime();
        sent.entrySet().removeIf(item -> item.getValue() < System.currentTimeMillis() - 600_000);
        if (sent.getOrDefault(entry.getKey(), -1L) == posted) return;
        try {
            if (phrases == null) {
                try (var stream = getAssets().open("manglish-phrases.json")) {
                    phrases = new JSONObject(Relay.readText(stream));
                }
            }
            JSONArray labels = indicators(preview.subSequence(0, Math.min(2000, preview.length())).toString(), phrases);
            long messageTime = posted;
            if (labels.length() > 0 && style instanceof Notification.MessagingStyle) {
                var thread = ((Notification.MessagingStyle) style).getMessages();
                if (!thread.isEmpty()) {
                    var latest = thread.get(thread.size() - 1);
                    messageTime = latest.getTimestamp();
                    for (int i = thread.size() - 2; i >= Math.max(0, thread.size() - 5) && labels.length() < 2; i--) {
                        var earlier = thread.get(i);
                        long age = messageTime - earlier.getTimestamp();
                        if (age < 0 || age > 600000 || earlier.getText() == null ||
                            !android.text.TextUtils.equals(latest.getSender(), earlier.getSender())) continue;
                        CharSequence text = earlier.getText();
                        JSONArray previous = indicators(text.subSequence(0, Math.min(2000, text.length())).toString(), phrases);
                        for (int j = 0; j < previous.length(); j++) {
                            if (!previous.getString(j).equals(labels.getString(0))) {
                                labels.put(previous.getString(j));
                                break;
                            }
                        }
                    }
                }
            }
            if (labels.length() < 2) return;
            sent.put(entry.getKey(), posted);
            String base = prefs.getString("child_url", "");
            JSONObject alert = new JSONObject().put("app", app).put("indicators", labels);
            String identity = entry.getKey() + "|" + messageTime + "|" + preview;
            alert.put("event_id", java.util.UUID.nameUUIDFromBytes(identity.getBytes(java.nio.charset.StandardCharsets.UTF_8)).toString());
            if (prefs.getBoolean("share_details", false)) {
                alert.put("preview_candidate", excerpt(preview, 240));
                if (contactName != null && !contactName.toString().trim().isEmpty()) {
                    alert.put("contact_candidate", excerpt(contactName, 100));
                }
            }
            Relay.IO.execute(() -> {
                if (!prefs.getBoolean("monitor", false) || !childToken.equals(prefs.getString("child", ""))) return;
                try {
                    if (prefs.getBoolean("share_details", false) && alert.has("preview_candidate")) {
                        alert.put("preview", alert.remove("preview_candidate"));
                        Object contact = alert.remove("contact_candidate");
                        if (contact != null) alert.put("contact", contact);
                    } else {
                        alert.remove("preview_candidate");
                        alert.remove("contact_candidate");
                    }
                    AlertDelivery.enqueue(this, childToken, base, alert);
                    prefs.edit().putString("delivery", "Advisory alert queued for delivery.").apply();
                } catch (Exception error) {
                    prefs.edit().putString("delivery", "An advisory alert could not be queued.").apply();
                }
            });
        } catch (Exception error) {
            prefs.edit().putString("delivery", "A notification could not be checked.").apply();
        }
    }
}
