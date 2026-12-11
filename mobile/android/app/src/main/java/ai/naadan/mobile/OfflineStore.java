package ai.naadan.mobile;

import android.content.Context;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.AtomicFile;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/** Bounded, atomic, device-encrypted drafts, explicit outbox and offline chat cache. */
public final class OfflineStore {
    private static final String KEY = "naadan.ai.mobile.offline.v1";
    private static final int LIMIT = 2 * 1024 * 1024;
    private final AtomicFile file;
    private JSONObject data;

    public OfflineStore(Context context) throws IOException {
        file = new AtomicFile(new File(context.getFilesDir(), "offline-v1.enc"));
        data = new JSONObject();
        try {
            if (!file.getBaseFile().exists() && !new File(file.getBaseFile() + ".bak").exists()) {
                data.put("version", 1); return;
            }
            byte[] stored = file.readFully();
            if (stored.length < 30 || stored.length > LIMIT + 64) throw UiErrors.error(R.string.phone_error_invalid_saved_phone_data, "Invalid saved phone data.");
            ByteBuffer input = ByteBuffer.wrap(stored);
            int ivLength = input.get() & 255;
            if (ivLength != 12) throw UiErrors.error(R.string.phone_error_invalid_saved_phone_data, "Invalid saved phone data.");
            byte[] iv = new byte[ivLength]; input.get(iv);
            byte[] encrypted = new byte[input.remaining()]; input.get(encrypted);
            Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
            cipher.init(Cipher.DECRYPT_MODE, key(), new GCMParameterSpec(128, iv));
            data = new JSONObject(new String(cipher.doFinal(encrypted), StandardCharsets.UTF_8));
            if (data.optInt("version") != 1) throw UiErrors.error(R.string.phone_error_this_phone_data_needs_a_newer_app_version, "This phone data needs a newer app version.");
        } catch (Exception error) {
            throw UiErrors.error(R.string.phone_error_saved_phone_data_could_not_be_unlocked_the_encrypted, "Saved phone data could not be unlocked. The encrypted file was kept; do not uninstall the app.");
        }
    }

    private static SecretKey key() throws Exception {
        KeyStore store = KeyStore.getInstance("AndroidKeyStore"); store.load(null);
        if (store.containsAlias(KEY)) return (SecretKey) store.getKey(KEY, null);
        KeyGenerator generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
        generator.init(new KeyGenParameterSpec.Builder(KEY, KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
        return generator.generateKey();
    }

    private void write(JSONObject next) throws IOException {
        FileOutputStream output = null;
        try {
            byte[] plain = next.toString().getBytes(StandardCharsets.UTF_8);
            JSONArray order = next.optJSONArray("cache_order"); JSONObject cache = next.optJSONObject("conversations");
            while (plain.length > LIMIT && order != null && order.length() > 0 && cache != null) {
                // Disposable cached history yields space before durable drafts,
                // outbox entries or the current view are ever put at risk.
                cache.remove(order.optString(0)); order.remove(0);
                plain = next.toString().getBytes(StandardCharsets.UTF_8);
            }
            if (plain.length > LIMIT) throw UiErrors.error(R.string.phone_error_the_phone_cache_is_full_remove_a_cached_conversation, "The phone cache is full. Remove a cached conversation and try again.");
            Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding"); cipher.init(Cipher.ENCRYPT_MODE, key());
            byte[] encrypted = cipher.doFinal(plain), iv = cipher.getIV();
            output = file.startWrite(); output.write(iv.length); output.write(iv); output.write(encrypted);
            file.finishWrite(output); data = next;
        } catch (Exception error) {
            if (output != null) file.failWrite(output);
            throw UiErrors.ioFailure(error, R.string.phone_error_the_phone_could_not_save_your_work_securely, "The phone could not save your work securely.");
        }
    }

    private JSONObject copy() throws Exception { return new JSONObject(data.toString()); }

    public synchronized JSONObject defaultPreferences() {
        return AnswerPreferences.envelope(data.optJSONObject("answer_defaults"));
    }

    public synchronized void saveDefaultPreferences(JSONObject preferences) throws IOException {
        try { JSONObject next = copy(); next.put("answer_defaults", AnswerPreferences.envelope(preferences)); write(next); }
        catch (IOException error) { throw error; }
        catch (Exception error) { throw UiErrors.error(R.string.phone_error_the_phone_could_not_cache_answer_preferences, "The phone could not cache answer preferences."); }
    }

    public synchronized JSONObject draft() {
        JSONObject value = data.optJSONObject("draft"); return value == null ? new JSONObject() : value;
    }

    public synchronized JSONObject sitesState() {
        try { JSONObject value = data.optJSONObject("sites"); return value == null ? new JSONObject() : new JSONObject(value.toString()); }
        catch (Exception error) { return new JSONObject(); }
    }

    public synchronized void saveSitesState(JSONObject value) throws IOException {
        try {
            if (value.toString().getBytes(StandardCharsets.UTF_8).length > 512000)
                throw UiErrors.error(R.string.phone_error_website_drafts_need_less_space_shorten_an_unsent_request, "Website drafts need less space. Shorten an unsent request before continuing.");
            JSONObject next = copy(); next.put("sites", new JSONObject(value.toString())); write(next);
        } catch (IOException error) { throw error; }
        catch (Exception error) { throw UiErrors.error(R.string.phone_error_the_phone_could_not_save_website_drafts_securely, "The phone could not save website drafts securely."); }
    }

    public synchronized void saveDraft(String text, long conversation, String mode) throws IOException {
        try {
            JSONObject next = copy();
            next.put("draft", new JSONObject().put("text", text).put("conversation_id", conversation).put("mode", mode));
            write(next);
        } catch (IOException error) { throw error; }
        catch (Exception error) { throw UiErrors.error(R.string.phone_error_the_phone_could_not_save_this_draft, "The phone could not save this draft."); }
    }

    public synchronized JSONObject current() {
        JSONObject value = data.optJSONObject("current"); return value == null ? new JSONObject() : value;
    }

    public synchronized void saveCurrent(JSONObject conversation) throws IOException {
        try { JSONObject next = copy(); next.put("current", conversation); write(next); }
        catch (IOException error) { throw error; }
        catch (Exception error) { throw UiErrors.error(R.string.phone_error_the_phone_could_not_save_this_conversation_view, "The phone could not save this conversation view."); }
    }

    public synchronized JSONArray outbox() {
        try { return new JSONArray(data.optJSONArray("outbox") == null ? "[]" : data.getJSONArray("outbox").toString()); }
        catch (Exception error) { return new JSONArray(); }
    }

    public synchronized void queue(JSONObject request) throws IOException {
        try {
            JSONArray queue = outbox();
            if (queue.length() >= 10) throw UiErrors.error(R.string.phone_error_your_outbox_already_has_10_messages_send_or_discard, "Your outbox already has 10 messages. Send or discard one first.");
            queue.put(new JSONObject(request.toString())); JSONObject next = copy(); next.put("outbox", queue); write(next);
        } catch (IOException error) { throw error; }
        catch (Exception error) { throw UiErrors.error(R.string.phone_error_the_phone_could_not_save_this_queued_message, "The phone could not save this queued message."); }
    }

    public synchronized void removeQueued(String requestId) throws IOException {
        try {
            JSONArray queue = outbox(), kept = new JSONArray();
            for (int i = 0; i < queue.length(); i++) {
                JSONObject value = queue.optJSONObject(i);
                if (value != null && !requestId.equals(value.optString("request_id"))) kept.put(value);
            }
            JSONObject next = copy(); next.put("outbox", kept); write(next);
        } catch (IOException error) { throw error; }
        catch (Exception error) { throw UiErrors.error(R.string.phone_error_the_phone_could_not_update_its_outbox, "The phone could not update its outbox."); }
    }

    public synchronized JSONArray history() {
        JSONArray value = data.optJSONArray("history"); return value == null ? new JSONArray() : value;
    }

    public synchronized void saveHistory(JSONArray history) throws IOException {
        try { JSONObject next = copy(); next.put("history", history); next.put("history_checked", System.currentTimeMillis()); write(next); }
        catch (IOException error) { throw error; }
        catch (Exception error) { throw UiErrors.error(R.string.phone_error_the_phone_could_not_cache_chat_titles, "The phone could not cache chat titles."); }
    }

    public synchronized JSONObject conversation(long id) {
        JSONObject cache = data.optJSONObject("conversations"); return cache == null ? null : cache.optJSONObject(Long.toString(id));
    }

    public synchronized void saveConversation(JSONObject conversation) throws IOException {
        try {
            JSONObject next = copy(), cache = next.optJSONObject("conversations");
            if (cache == null) cache = new JSONObject();
            String id = Long.toString(conversation.getLong("id"));
            JSONArray order = next.optJSONArray("cache_order"); if (order == null) order = new JSONArray();
            JSONArray ordered = new JSONArray();
            for (int i = 0; i < order.length(); i++) if (!id.equals(order.optString(i))) ordered.put(order.optString(i));
            ordered.put(id); cache.put(id, conversation);
            while (ordered.length() > 10) { cache.remove(ordered.optString(0)); ordered.remove(0); }
            JSONArray previous = history(), titles = new JSONArray();
            String title = conversation.optString("title", "");
            if (title.isEmpty()) for (int i = 0; i < previous.length(); i++) {
                JSONObject value = previous.optJSONObject(i);
                if (value != null && id.equals(Long.toString(value.optLong("id")))) { title = value.optString("title"); break; }
            }
            if (title.isEmpty()) {
                JSONArray messages = conversation.optJSONArray("messages");
                if (messages != null) for (int i = 0; i < messages.length(); i++) {
                    JSONObject value = messages.optJSONObject(i);
                    if (value != null && "user".equals(value.optString("role"))) { title = value.optString("content"); break; }
                }
            }
            if (title.isEmpty()) title = "Conversation";
            title = title.substring(0, Math.min(100, title.length())).replace('\n', ' ');
            titles.put(new JSONObject().put("id", conversation.getLong("id")).put("title", title));
            for (int i = 0; i < previous.length() && titles.length() < 50; i++) {
                JSONObject value = previous.optJSONObject(i);
                if (value != null && !id.equals(Long.toString(value.optLong("id")))) titles.put(value);
            }
            next.put("conversations", cache).put("cache_order", ordered).put("history", titles); write(next);
        } catch (IOException error) { throw error; }
        catch (Exception error) { throw UiErrors.error(R.string.phone_error_the_phone_could_not_cache_this_conversation, "The phone could not cache this conversation."); }
    }

    public synchronized void removeConversation(long id) throws IOException {
        try {
            JSONObject next = copy(), cache = next.optJSONObject("conversations");
            if (cache != null) cache.remove(Long.toString(id));
            JSONArray history = history(), kept = new JSONArray();
            for (int i = 0; i < history.length(); i++) if (history.optJSONObject(i) != null && history.optJSONObject(i).optLong("id") != id) kept.put(history.optJSONObject(i));
            next.put("history", kept);
            if (next.optJSONObject("current") != null && next.optJSONObject("current").optLong("id") == id) next.remove("current");
            write(next);
        } catch (IOException error) { throw error; }
        catch (Exception error) { throw UiErrors.error(R.string.phone_error_the_phone_could_not_remove_this_cached_conversation, "The phone could not remove this cached conversation."); }
    }

    public synchronized void clear() { file.delete(); data = new JSONObject(); try { data.put("version", 1); } catch (Exception ignored) { } }

    public static void forget(Context context) { new AtomicFile(new File(context.getFilesDir(), "offline-v1.enc")).delete(); }
}
