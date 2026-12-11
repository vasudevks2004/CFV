package ai.naadan.mobile;

import android.annotation.SuppressLint;
import android.content.Context;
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
    private static final String KEY = "naadan.ai.mobile.pairing.v1";
    public static final String WIDGET_PREFS = AppPreferences.WIDGET_FILE;

    public static final class Pairing {
        public final String url, token, fingerprint;
        public Pairing(String url, String token, String fingerprint) throws IOException {
            this.url = validateUrl(url);
            if (token == null || !token.matches("[A-Za-z0-9_-]{43}")) {
                throw UiErrors.error(R.string.phone_error_the_connection_code_has_an_invalid_credential_copy_a, "The connection code has an invalid credential. Copy a new code from your laptop.");
            }
            if (fingerprint == null || !fingerprint.matches("[a-fA-F0-9]{64}")) {
                throw UiErrors.error(R.string.phone_error_the_connection_code_has_an_invalid_laptop_identity, "The connection code has an invalid laptop identity.");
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
            if (value == null || value.length() > 2048) throw UiErrors.error(R.string.phone_error_the_laptop_address_is_invalid, "The laptop address is invalid.");
            URI uri = new URI(value);
            String host = uri.getHost();
            if (!"https".equals(uri.getScheme()) || host == null || uri.getRawUserInfo() != null
                    || uri.getRawQuery() != null || uri.getRawFragment() != null
                    || !(uri.getRawPath().isEmpty() || "/".equals(uri.getRawPath()))
                    || uri.getPort() < 1 || uri.getPort() > 65535
                    || !host.matches("[0-9]+\\.[0-9]+\\.[0-9]+\\.[0-9]+")) {
                throw UiErrors.error(R.string.phone_error_use_a_fresh_connection_code_from_your_laptop_s, "Use a fresh connection code from your laptop's Phone access settings.");
            }
            String[] parts = host.split("\\.");
            int[] octets = new int[4];
            for (int i = 0; i < 4; i++) {
                octets[i] = Integer.parseInt(parts[i]);
                if (octets[i] < 0 || octets[i] > 255 || !Integer.toString(octets[i]).equals(parts[i])) {
                    throw UiErrors.error(R.string.phone_error_the_laptop_address_is_invalid, "The laptop address is invalid.");
                }
            }
            boolean local = octets[0] == 10 || octets[0] == 127
                    || (octets[0] == 172 && octets[1] >= 16 && octets[1] <= 31)
                    || (octets[0] == 192 && octets[1] == 168)
                    || (octets[0] == 169 && octets[1] == 254);
            if (!local) throw UiErrors.error(R.string.phone_error_phone_access_uses_your_local_network_public_internet_addresses, "Phone access uses your local network. Public internet addresses are not accepted.");
            return new URI("https", null, host, uri.getPort(), null, null, null).toString();
        } catch (IOException error) {
            throw error;
        } catch (Exception error) {
            throw UiErrors.error(R.string.phone_error_the_laptop_address_in_this_connection_code_is_invalid, "The laptop address in this connection code is invalid.");
        }
    }

    public static Pairing parse(String input) throws IOException {
        try {
            String value = input == null ? "" : input.trim();
            if (value.length() > 8192) throw UiErrors.error(R.string.phone_error_the_connection_code_is_too_long, "The connection code is too long.");
            if (value.startsWith("naadan://")) {
                android.net.Uri link = android.net.Uri.parse(value);
                if (!"pair".equals(link.getHost())) throw UiErrors.error(R.string.phone_error_this_is_not_a_naadan_ai_connection_link, "This is not a naadan.ai connection link.");
                value = "NAADAN1:" + link.getQueryParameter("data");
            }
            if (!value.startsWith("NAADAN1:")) throw UiErrors.error(R.string.phone_error_paste_the_connection_code_copied_from_naadan_ai_on, "Paste the connection code copied from naadan.ai on your laptop.");
            String encoded = value.substring(8);
            if (!encoded.matches("[A-Za-z0-9_-]+={0,2}")) throw UiErrors.error(R.string.phone_error_the_connection_code_is_incomplete, "The connection code is incomplete.");
            JSONObject object = new JSONObject(new String(Base64.decode(encoded,
                    Base64.URL_SAFE | Base64.NO_WRAP), StandardCharsets.UTF_8));
            if (object.getInt("version") != 1) throw UiErrors.error(R.string.phone_error_this_connection_code_needs_a_newer_version_of_naadan, "This connection code needs a newer version of naadan.ai.");
            return new Pairing(object.getString("url"), object.getString("token"), object.getString("fingerprint"));
        } catch (IOException error) {
            throw error;
        } catch (Exception error) {
            throw UiErrors.error(R.string.phone_error_the_connection_code_could_not_be_read_copy_it, "The connection code could not be read. Copy it again from your laptop.");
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
            AppPreferences preferences = AppPreferences.from(context);
            boolean saved = preferences.savePairing(Base64.encodeToString(encrypted, Base64.NO_WRAP),
                    Base64.encodeToString(cipher.getIV(), Base64.NO_WRAP));
            if (!saved) throw UiErrors.error(R.string.phone_error_the_phone_could_not_save_this_connection, "The phone could not save this connection.");
            preferences.markPaired();
        } catch (IOException error) {
            throw error;
        } catch (Exception error) {
            throw UiErrors.error(R.string.phone_error_the_phone_could_not_protect_this_connection_please_try, "The phone could not protect this connection. Please try pairing again.");
        }
    }

    public static Pairing load(Context context) {
        AppPreferences.EncryptedRecord saved = AppPreferences.from(context).pairing();
        String encoded = saved.ciphertext;
        if (encoded.isEmpty()) return null;
        try {
            Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
            cipher.init(Cipher.DECRYPT_MODE, key(), new GCMParameterSpec(128,
                    Base64.decode(saved.iv, Base64.NO_WRAP)));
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
            if (!AppPreferences.from(context).savePendingRequest(
                    Base64.encodeToString(encrypted, Base64.NO_WRAP),
                    Base64.encodeToString(cipher.getIV(), Base64.NO_WRAP))) {
                throw UiErrors.error(R.string.phone_error_the_phone_could_not_save_the_pending_message, "The phone could not save the pending message.");
            }
        } catch (IOException error) { throw error; }
        catch (Exception error) { throw UiErrors.error(R.string.phone_error_the_phone_could_not_protect_the_pending_message, "The phone could not protect the pending message."); }
    }

    public static JSONObject loadPendingRequest(Context context) {
        AppPreferences.EncryptedRecord saved = AppPreferences.from(context).pendingRequest();
        if (saved == null) return null;
        try {
            Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
            cipher.init(Cipher.DECRYPT_MODE, key(), new GCMParameterSpec(128,
                    Base64.decode(saved.iv, Base64.NO_WRAP)));
            return new JSONObject(new String(cipher.doFinal(Base64.decode(
                    saved.ciphertext, Base64.NO_WRAP)), StandardCharsets.UTF_8));
        } catch (Exception error) { return null; }
    }

    // A cleared outbox entry must reach storage before a later retry/restart.
    @SuppressLint("ApplySharedPref")
    public static void clearPendingRequest(Context context) {
        AppPreferences.from(context).clearPendingRequest();
    }

    // Forgetting credentials is synchronous; apply() could retain them on crash.
    @SuppressLint("ApplySharedPref")
    public static void clear(Context context) {
        OfflineStore.forget(context);
        AppPreferences.from(context).forgetPairing();
    }

    public static void cacheStatus(Context context, String status, String model) {
        AppPreferences.from(context).cacheStatus(status, model, System.currentTimeMillis());
    }

    public static String cachedStatus(Context context) {
        return AppPreferences.from(context).cachedStatus(context.getString(R.string.ui_not_checked_yet));
    }
    public static String cachedModel(Context context) {
        return AppPreferences.from(context).cachedModel(context.getString(R.string.ui_local_ai_on_laptop));
    }
    public static long cachedCheckedAt(Context context) {
        return AppPreferences.from(context).cachedCheckedAt();
    }
}
