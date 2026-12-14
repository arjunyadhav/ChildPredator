package org.conversationreview.family;

import java.security.SecureRandom;
import java.util.Base64;
import java.nio.charset.StandardCharsets;
import javax.crypto.Cipher;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;
import org.json.JSONObject;

final class FamilyPrivacy {
    private static final Base64.Encoder ENCODE = Base64.getUrlEncoder().withoutPadding();
    static String newKey() {
        byte[] key = new byte[32];
        new SecureRandom().nextBytes(key);
        return ENCODE.encodeToString(key);
    }
    static Cipher cipher(String key) throws Exception {
        if (key.length() != 43) throw new IllegalStateException("Create a fresh family pairing for private sharing.");
        return Cipher.getInstance("AES/GCM/NoPadding");
    }
    static void seal(JSONObject alert, String key) throws Exception {
        if (!alert.has("preview")) return;
        Cipher cipher = cipher(key);
        cipher.init(Cipher.ENCRYPT_MODE, new SecretKeySpec(Base64.getUrlDecoder().decode(key), "AES"));
        JSONObject details = new JSONObject().put("preview", alert.remove("preview"));
        if (alert.has("contact")) details.put("contact", alert.remove("contact"));
        byte[] encrypted = cipher.doFinal(details.toString().getBytes(StandardCharsets.UTF_8));
        alert.put("sealed", ENCODE.encodeToString(cipher.getIV()) + "." + ENCODE.encodeToString(encrypted));
    }
    static JSONObject open(String sealed, String key) throws Exception {
        String[] parts = sealed.split("[.]", 2);
        Cipher cipher = cipher(key);
        cipher.init(Cipher.DECRYPT_MODE, new SecretKeySpec(Base64.getUrlDecoder().decode(key), "AES"),
            new GCMParameterSpec(128, Base64.getUrlDecoder().decode(parts[0])));
        return new JSONObject(new String(cipher.doFinal(Base64.getUrlDecoder().decode(parts[1])), StandardCharsets.UTF_8));
    }
}
