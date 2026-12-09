package ai.naadan.mobile;

import android.annotation.SuppressLint;
import android.content.Context;
import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import org.json.JSONObject;
import java.io.IOException;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.util.Locale;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/** The pairing credential is encrypted with a device-bound Android Keystore key. */
public final class PairingStore {
    private static final String PREFS = "naadan_pairing";
    private static final String KEY = "naadan.ai.mobile.pairing.v1";
    public static final String WIDGET_PREFS = "naadan_widget_status";

    public static final class Pairing {
        public final String url, token, fingerprint;
        public Pairing(String url, String token, String fingerprint) throws IOException {
            this.url = validateUrl(url);
            if (token == null || !token.matches("[A-Za-z0-9_-]{43}")) {
                throw new IOException("The connection code has an invalid credential. Copy a new code from your laptop.");
            }
            if (fingerprint == null || !fingerprint.matches("[a-fA-F0-9]{64}")) {
                throw new IOException("The connection code has an invalid laptop identity.");
            }
            this.token = token;
            this.fingerprint = fingerprint.toLowerCase(Locale.ROOT);
        }

        // A changed URL/token is a refresh only when the exact paired pin agrees.
        public boolean sameIdentity(Pairing candidate) {
            return candidate != null && fingerprint.equals(candidate.fingerprint);
        }
    }

    private PairingStore() {}

    static String validateUrl(String value) throws IOException {
        try {
            if (value == null || value.length() > 2048) throw new IOException("The laptop address is invalid.");
            URI uri = new URI(value);
            String host = uri.getHost();
            if (!"https".equals(uri.getScheme()) || host == null || uri.getRawUserInfo() != null
                    || uri.getRawQuery() != null || uri.getRawFragment() != null
                    || !(uri.getRawPath().isEmpty() || "/".equals(uri.getRawPath()))
                    || uri.getPort() < 1 || uri.getPort() > 65535
                    || !host.matches("[0-9]+\\.[0-9]+\\.[0-9]+\\.[0-9]+")) {
                throw new IOException("Use a fresh connection code from your laptop's Phone access settings.");
            }
            String[] parts = host.split("\\.");
            int[] octets = new int[4];
            for (int i = 0; i < 4; i++) {
                octets[i] = Integer.parseInt(parts[i]);
                if (octets[i] < 0 || octets[i] > 255 || !Integer.toString(octets[i]).equals(parts[i])) {
                    throw new IOException("The laptop address is invalid.");
                }
            }
            boolean local = octets[0] == 10 || octets[0] == 127
                    || (octets[0] == 172 && octets[1] >= 16 && octets[1] <= 31)
                    || (octets[0] == 192 && octets[1] == 168)
                    || (octets[0] == 169 && octets[1] == 254);
            if (!local) throw new IOException("Phone access uses your local network. Public internet addresses are not accepted.");
            return new URI("https", null, host, uri.getPort(), null, null, null).toString();
        } catch (IOException error) {
            throw error;
        } catch (Exception error) {
            throw new IOException("The laptop address in this connection code is invalid.");
        }
    }

    public static Pairing parse(String input) throws IOException {
        try {
            String value = input == null ? "" : input.trim();
            if (value.length() > 8192) throw new IOException("The connection code is too long.");
            if (value.startsWith("naadan://")) {
                android.net.Uri link = android.net.Uri.parse(value);
                if (!"pair".equals(link.getHost())) throw new IOException("This is not a naadan.ai connection link.");
                value = "NAADAN1:" + link.getQueryParameter("data");
            }
            if (!value.startsWith("NAADAN1:")) throw new IOException("Paste the connection code copied from naadan.ai on your laptop.");
            String encoded = value.substring(8);
            if (!encoded.matches("[A-Za-z0-9_-]+={0,2}")) throw new IOException("The connection code is incomplete.");
            JSONObject object = new JSONObject(new String(Base64.decode(encoded,
                    Base64.URL_SAFE | Base64.NO_WRAP), StandardCharsets.UTF_8));
            if (object.getInt("version") != 1) throw new IOException("This connection code needs a newer version of naadan.ai.");
            return new Pairing(object.getString("url"), object.getString("token"), object.getString("fingerprint"));
        } catch (IOException error) {
            throw error;
        } catch (Exception error) {
            throw new IOException("The connection code could not be read. Copy it again from your laptop.");
        }
    }

    private static SecretKey key() throws Exception {
        KeyStore store = KeyStore.getInstance("AndroidKeyStore");
        store.load(null);
        if (store.containsAlias(KEY)) return (SecretKey) store.getKey(KEY, null);
        KeyGenerator generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
        generator.init(new KeyGenParameterSpec.Builder(KEY,
                KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
        return generator.generateKey();
    }

    public static void save(Context context, Pairing pairing) throws IOException {
        try {
            JSONObject object = new JSONObject();
            object.put("url", pairing.url).put("token", pairing.token).put("fingerprint", pairing.fingerprint);
            Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
            cipher.init(Cipher.ENCRYPT_MODE, key());
            byte[] encrypted = cipher.doFinal(object.toString().getBytes(StandardCharsets.UTF_8));
            boolean saved = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
                    .putString("ciphertext", Base64.encodeToString(encrypted, Base64.NO_WRAP))
                    .putString("iv", Base64.encodeToString(cipher.getIV(), Base64.NO_WRAP)).commit();
            if (!saved) throw new IOException("The phone could not save this connection.");
            context.getSharedPreferences(WIDGET_PREFS, Context.MODE_PRIVATE).edit().putBoolean("paired", true).apply();
        } catch (IOException error) {
            throw error;
        } catch (Exception error) {
            throw new IOException("The phone could not protect this connection. Please try pairing again.");
        }
    }

    public static Pairing load(Context context) {
        SharedPreferences prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        String encoded = prefs.getString("ciphertext", "");
        if (encoded.isEmpty()) return null;
        try {
            Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
            cipher.init(Cipher.DECRYPT_MODE, key(), new GCMParameterSpec(128,
                    Base64.decode(prefs.getString("iv", ""), Base64.NO_WRAP)));
            JSONObject object = new JSONObject(new String(cipher.doFinal(Base64.decode(encoded, Base64.NO_WRAP)), StandardCharsets.UTF_8));
            return new Pairing(object.getString("url"), object.getString("token"), object.getString("fingerprint"));
        } catch (Exception error) {
            return null;
        }
    }

    public static void savePendingRequest(Context context, JSONObject request) throws IOException {
        try {
            Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
            cipher.init(Cipher.ENCRYPT_MODE, key());
            byte[] encrypted = cipher.doFinal(request.toString().getBytes(StandardCharsets.UTF_8));
            if (!context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
                    .putString("pending_ciphertext", Base64.encodeToString(encrypted, Base64.NO_WRAP))
                    .putString("pending_iv", Base64.encodeToString(cipher.getIV(), Base64.NO_WRAP)).commit()) {
                throw new IOException("The phone could not save the pending message.");
            }
        } catch (IOException error) { throw error; }
        catch (Exception error) { throw new IOException("The phone could not protect the pending message."); }
    }

    public static JSONObject loadPendingRequest(Context context) {
        SharedPreferences prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        if (!prefs.contains("pending_ciphertext")) return null;
        try {
            Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
            cipher.init(Cipher.DECRYPT_MODE, key(), new GCMParameterSpec(128,
                    Base64.decode(prefs.getString("pending_iv", ""), Base64.NO_WRAP)));
            return new JSONObject(new String(cipher.doFinal(Base64.decode(
                    prefs.getString("pending_ciphertext", ""), Base64.NO_WRAP)), StandardCharsets.UTF_8));
        } catch (Exception error) { return null; }
    }

    // A cleared outbox entry must reach storage before a later retry/restart.
    @SuppressLint("ApplySharedPref")
    public static void clearPendingRequest(Context context) {
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
                .remove("pending_ciphertext").remove("pending_iv").commit();
    }

    // Forgetting credentials is synchronous; apply() could retain them on crash.
    @SuppressLint("ApplySharedPref")
    public static void clear(Context context) {
        OfflineStore.forget(context);
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().clear().commit();
        context.getSharedPreferences(WIDGET_PREFS, Context.MODE_PRIVATE).edit().clear().putBoolean("paired", false).commit();
        context.getSharedPreferences("naadan_ui", Context.MODE_PRIVATE).edit().clear().apply();
    }

    public static void cacheStatus(Context context, String status, String model) {
        context.getSharedPreferences(WIDGET_PREFS, Context.MODE_PRIVATE).edit()
                .putString("status", status).putString("model", model)
                .putLong("checked_at", System.currentTimeMillis()).apply();
    }

    public static String cachedStatus(Context context) {
        return context.getSharedPreferences(WIDGET_PREFS, Context.MODE_PRIVATE).getString("status", "Not checked yet");
    }
    public static String cachedModel(Context context) {
        return context.getSharedPreferences(WIDGET_PREFS, Context.MODE_PRIVATE).getString("model", "Local AI on your laptop");
    }
    public static long cachedCheckedAt(Context context) {
        return context.getSharedPreferences(WIDGET_PREFS, Context.MODE_PRIVATE).getLong("checked_at", 0);
    }
}
