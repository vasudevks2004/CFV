package ai.naadan.mobile;

import android.annotation.SuppressLint;
import android.content.Context;
import android.content.SharedPreferences;

/** The sole SharedPreferences boundary. Existing namespaces and durability are retained. */
final class AppPreferences {
    private static final String PAIRING_FILE = "naadan_pairing";
    static final String WIDGET_FILE = "naadan_widget_status";
    private static final String UI_FILE = "naadan_ui";
    private final SharedPreferences pairing, widget, ui;

    static final class EncryptedRecord {
        final String ciphertext, iv;

        EncryptedRecord(String ciphertext, String iv) {
            this.ciphertext = ciphertext;
            this.iv = iv;
        }
    }

    static AppPreferences from(Context context) {
        return new AppPreferences(
                context.getSharedPreferences(PAIRING_FILE, Context.MODE_PRIVATE),
                context.getSharedPreferences(WIDGET_FILE, Context.MODE_PRIVATE),
                context.getSharedPreferences(UI_FILE, Context.MODE_PRIVATE));
    }

    // Inject the Android interfaces for JVM storage-contract tests; no platform service is needed.
    AppPreferences(SharedPreferences pairing, SharedPreferences widget, SharedPreferences ui) {
        this.pairing = pairing;
        this.widget = widget;
        this.ui = ui;
    }

    String mode() {
        return ui.getString("mode", "chat");
    }

    long conversation() {
        return ui.getLong("conversation", 0);
    }

    String activeJob() {
        return ui.getString("job", null);
    }

    boolean dark(boolean systemDefault) {
        return ui.getBoolean("dark", systemDefault);
    }

    void saveMode(String mode) {
        ui.edit().putString("mode", mode).apply();
    }

    void saveDark(boolean dark) {
        ui.edit().putBoolean("dark", dark).apply();
    }

    void saveConversation(long conversation) {
        ui.edit().putLong("conversation", conversation).apply();
    }

    void clearConversation() {
        ui.edit().remove("conversation").apply();
    }

    void newConversation(String mode) {
        ui.edit().remove("conversation").putString("mode", mode).apply();
    }

    @SuppressLint("ApplySharedPref")
    boolean trackJob(String job, long conversation) {
        SharedPreferences.Editor edit = ui.edit().putLong("conversation", conversation);
        if (job == null) edit.remove("job");
        else edit.putString("job", job);
        return edit.commit();
    }

    void clearJob() {
        ui.edit().remove("job").apply();
    }

    void clearUi() {
        ui.edit().clear().apply();
    }

    EncryptedRecord pairing() {
        return new EncryptedRecord(pairing.getString("ciphertext", ""), pairing.getString("iv", ""));
    }

    @SuppressLint("ApplySharedPref")
    boolean savePairing(String ciphertext, String iv) {
        return pairing.edit().putString("ciphertext", ciphertext).putString("iv", iv).commit();
    }

    EncryptedRecord pendingRequest() {
        if (!pairing.contains("pending_ciphertext")) return null;
        return new EncryptedRecord(
                pairing.getString("pending_ciphertext", ""), pairing.getString("pending_iv", ""));
    }

    @SuppressLint("ApplySharedPref")
    boolean savePendingRequest(String ciphertext, String iv) {
        return pairing.edit()
                .putString("pending_ciphertext", ciphertext)
                .putString("pending_iv", iv)
                .commit();
    }

    @SuppressLint("ApplySharedPref")
    void clearPendingRequest() {
        pairing.edit().remove("pending_ciphertext").remove("pending_iv").commit();
    }

    void markPaired() {
        widget.edit().putBoolean("paired", true).apply();
    }

    boolean paired() {
        return widget.getBoolean("paired", false);
    }

    void cacheStatus(String status, String model, long checkedAt) {
        widget.edit()
                .putString("status", status)
                .putString("model", model)
                .putLong("checked_at", checkedAt)
                .apply();
    }

    String cachedStatus(String fallback) {
        return widget.getString("status", fallback);
    }

    String cachedModel(String fallback) {
        return widget.getString("model", fallback);
    }

    long cachedCheckedAt() {
        return widget.getLong("checked_at", 0);
    }

    @SuppressLint("ApplySharedPref")
    void forgetPairing() {
        pairing.edit().clear().commit();
        widget.edit().clear().putBoolean("paired", false).commit();
        clearUi();
    }
}
