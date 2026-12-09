package org.conversationreview.family;

import android.content.Context;
import android.content.SharedPreferences;
import org.json.JSONObject;
import java.net.HttpURLConnection;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

final class Relay {
    static final ExecutorService IO = Executors.newSingleThreadExecutor();
    static SharedPreferences prefs(Context context) {
        return context.getSharedPreferences("family", Context.MODE_PRIVATE);
    }
    static String validateUrl(String value) {
        URI uri = URI.create(value.trim());
        if (!"https".equals(uri.getScheme()) || uri.getHost() == null ||
            uri.getUserInfo() != null || uri.getQuery() != null || uri.getFragment() != null ||
            !(uri.getPath().isEmpty() || "/".equals(uri.getPath()))) {
            throw new IllegalArgumentException("Enter the HTTPS origin of the review server.");
        }
        return uri.toString().replaceFirst("/$", "");
    }
    static String readText(java.io.InputStream stream) throws java.io.IOException {
        var bytes = new java.io.ByteArrayOutputStream();
        byte[] buffer = new byte[4096];
        int size;
        while ((size = stream.read(buffer)) != -1) bytes.write(buffer, 0, size);
        return new String(bytes.toByteArray(), StandardCharsets.UTF_8);
    }
    static JSONObject request(String base, String method, String path, String token, JSONObject payload) throws Exception {
        HttpURLConnection connection = (HttpURLConnection) URI.create(validateUrl(base) + "/mobile/" + path).toURL().openConnection();
        try {
            connection.setConnectTimeout(8000);
            connection.setReadTimeout(8000);
            connection.setInstanceFollowRedirects(false);
            connection.setRequestMethod(method);
            if (!token.isEmpty()) connection.setRequestProperty("Authorization", "Bearer " + token);
            if (payload != null) {
                connection.setDoOutput(true);
                connection.setRequestProperty("Content-Type", "application/json");
                try (var stream = connection.getOutputStream()) {
                    stream.write(payload.toString().getBytes(StandardCharsets.UTF_8));
                }
            }
            int code = connection.getResponseCode();
            if (code == 401) throw new IllegalStateException("Pairing was revoked or expired.");
            if (code < 200 || code >= 300) throw new IllegalStateException("Server returned HTTP " + code);
            if (code == 204) return new JSONObject();
            try (var stream = connection.getInputStream()) {
                return new JSONObject(readText(stream));
            }
        } finally { connection.disconnect(); }
    }
}
