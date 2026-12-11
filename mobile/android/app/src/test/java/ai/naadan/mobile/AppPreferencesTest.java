package ai.naadan.mobile;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

import android.content.SharedPreferences;

import org.junit.Test;

import java.util.HashMap;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;

/** Existing keys and synchronous recovery writes survive the single storage boundary. */
public final class AppPreferencesTest {
    private final MemoryPreferences pairing = new MemoryPreferences();
    private final MemoryPreferences widget = new MemoryPreferences();
    private final MemoryPreferences ui = new MemoryPreferences();
    private final AppPreferences preferences = new AppPreferences(pairing, widget, ui);

    @Test
    public void existingSavedKeysAreReadWithoutMigrationOrClearing() {
        ui.data.put("mode", "work");
        ui.data.put("job", "saved-job");
        ui.data.put("conversation", 42L);
        ui.data.put("dark", false);
        assertEquals("work", preferences.mode());
        assertEquals("saved-job", preferences.activeJob());
        assertEquals(42L, preferences.conversation());
        assertFalse(preferences.dark(true));
        assertEquals(0, ui.commits + ui.applies);
    }

    @Test
    public void themeDefaultTracksSystemUntilTheUserMakesAChoice() {
        assertTrue(preferences.dark(true));
        assertFalse(preferences.dark(false));
        preferences.saveDark(false);
        assertFalse(preferences.dark(true));
        assertEquals(1, ui.applies);
        assertEquals(0, ui.commits);
    }

    @Test
    public void taskAndConversationAreTrackedInOneDurableWrite() {
        assertTrue(preferences.trackJob("job-1", 71));
        assertEquals("job-1", preferences.activeJob());
        assertEquals(71L, preferences.conversation());
        assertEquals(1, ui.commits);
        assertEquals(0, ui.applies);
        assertTrue(preferences.trackJob(null, 71));
        assertNull(preferences.activeJob());
        assertEquals(71L, preferences.conversation());
        assertEquals(2, ui.commits);
    }

    @Test
    public void failedDurableWritesAreReportedToRecoveryCallers() {
        ui.commitResult = false;
        pairing.commitResult = false;
        assertFalse(preferences.trackJob("job-1", 71));
        assertFalse(preferences.savePairing("encrypted-pairing", "pairing-iv"));
        assertFalse(preferences.savePendingRequest("encrypted-request", "request-iv"));
        assertEquals(1, ui.commits);
        assertEquals(2, pairing.commits);
    }

    @Test
    public void newConversationRetainsIdentityTaskAndThemeUntilExplicitlyChanged() {
        preferences.savePairing("encrypted", "iv");
        preferences.saveDark(true);
        preferences.trackJob("task", 4);
        preferences.newConversation("work");
        assertEquals(0L, preferences.conversation());
        assertEquals("work", preferences.mode());
        assertEquals("task", preferences.activeJob());
        assertTrue(preferences.dark(false));
        assertEquals("encrypted", preferences.pairing().ciphertext);
    }

    @Test
    public void pendingRequestUsesExistingCiphertextKeysAndIndependentDurableClear() {
        preferences.savePairing("pairing-data", "pairing-iv");
        assertNull(preferences.pendingRequest());
        assertTrue(preferences.savePendingRequest("request-data", "request-iv"));
        assertEquals("request-data", pairing.data.get("pending_ciphertext"));
        assertEquals("request-iv", pairing.data.get("pending_iv"));
        assertEquals("request-data", preferences.pendingRequest().ciphertext);
        preferences.clearPendingRequest();
        assertNull(preferences.pendingRequest());
        assertEquals("pairing-data", preferences.pairing().ciphertext);
        assertEquals(3, pairing.commits);
        assertEquals(0, pairing.applies);
    }

    @Test
    public void widgetMetadataIsSeparateAndKeepsCallerLocalizedDefaults() {
        assertEquals("localized status", preferences.cachedStatus("localized status"));
        assertEquals("localized model", preferences.cachedModel("localized model"));
        preferences.markPaired();
        preferences.cacheStatus("Ready", "Local fixture", 1234L);
        assertTrue(preferences.paired());
        assertEquals("Ready", preferences.cachedStatus(""));
        assertEquals("Local fixture", preferences.cachedModel(""));
        assertEquals(1234L, preferences.cachedCheckedAt());
        assertTrue(ui.data.isEmpty() && pairing.data.isEmpty());
        assertEquals(2, widget.applies);
    }

    @Test
    public void explicitForgetDurablyRevokesPairingAndWidgetStateBeforeUiReset() {
        preferences.savePairing("pairing-data", "pairing-iv");
        preferences.savePendingRequest("request-data", "request-iv");
        preferences.markPaired();
        preferences.cacheStatus("Ready", "Local fixture", 1234L);
        preferences.saveConversation(8);
        preferences.saveDark(true);
        preferences.forgetPairing();
        assertEquals("", preferences.pairing().ciphertext);
        assertNull(preferences.pendingRequest());
        assertFalse(preferences.paired());
        assertEquals("fallback", preferences.cachedStatus("fallback"));
        assertEquals(0L, preferences.cachedCheckedAt());
        assertEquals("chat", preferences.mode());
        assertEquals(0L, preferences.conversation());
        assertTrue(preferences.dark(true));
        assertEquals(3, pairing.commits);
        assertEquals(1, widget.commits);
        assertEquals(0, ui.commits);
    }

    private static final class MemoryPreferences implements SharedPreferences {
        final Map<String, Object> data = new HashMap<>();
        int commits, applies;
        boolean commitResult = true;

        public Map<String, ?> getAll() {
            return new HashMap<>(data);
        }

        public String getString(String key, String fallback) {
            return data.containsKey(key) ? (String) data.get(key) : fallback;
        }

        @SuppressWarnings("unchecked")
        public Set<String> getStringSet(String key, Set<String> fallback) {
            return data.containsKey(key) ? new HashSet<>((Set<String>) data.get(key)) : fallback;
        }

        public int getInt(String key, int fallback) {
            return data.containsKey(key) ? (Integer) data.get(key) : fallback;
        }

        public long getLong(String key, long fallback) {
            return data.containsKey(key) ? (Long) data.get(key) : fallback;
        }

        public float getFloat(String key, float fallback) {
            return data.containsKey(key) ? (Float) data.get(key) : fallback;
        }

        public boolean getBoolean(String key, boolean fallback) {
            return data.containsKey(key) ? (Boolean) data.get(key) : fallback;
        }

        public boolean contains(String key) {
            return data.containsKey(key);
        }

        public void registerOnSharedPreferenceChangeListener(OnSharedPreferenceChangeListener listener) {}

        public void unregisterOnSharedPreferenceChangeListener(OnSharedPreferenceChangeListener listener) {}

        public Editor edit() {
            return new MemoryEditor();
        }

        private final class MemoryEditor implements Editor {
            final Map<String, Object> updates = new HashMap<>();
            final Set<String> removals = new HashSet<>();
            boolean clear;

            public Editor putString(String key, String value) {
                updates.put(key, value);
                return this;
            }

            public Editor putStringSet(String key, Set<String> value) {
                updates.put(key, value);
                return this;
            }

            public Editor putInt(String key, int value) {
                updates.put(key, value);
                return this;
            }

            public Editor putLong(String key, long value) {
                updates.put(key, value);
                return this;
            }

            public Editor putFloat(String key, float value) {
                updates.put(key, value);
                return this;
            }

            public Editor putBoolean(String key, boolean value) {
                updates.put(key, value);
                return this;
            }

            public Editor remove(String key) {
                removals.add(key);
                return this;
            }

            public Editor clear() {
                clear = true;
                return this;
            }

            public boolean commit() {
                commits++;
                write();
                return commitResult;
            }

            public void apply() {
                applies++;
                write();
            }

            private void write() {
                if (clear) data.clear();
                for (String key : removals) data.remove(key);
                for (Map.Entry<String, Object> entry : updates.entrySet()) {
                    if (entry.getValue() == null) data.remove(entry.getKey());
                    else data.put(entry.getKey(), entry.getValue());
                }
            }
        }
    }
}
