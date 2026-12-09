package ai.naadan.mobile;

import java.util.concurrent.TimeUnit;
import java.util.regex.Pattern;

/** Bounded recovery decisions; no credentials, bodies or Android services. */
final class BridgeRecovery {
    static final String CREDENTIAL_CHANGED = "This phone credential was changed or is no longer valid. On your laptop, open Connect phone and copy its current connection code. Updating the same laptop connection keeps your drafts and outbox.";
    private static final Pattern DELAY = Pattern.compile("[0-9]{1,10}");
    private static final int DEFAULT_DELAY_SECONDS = 30;
    private static final int MAX_DELAY_SECONDS = 300;

    static int retryAfterSeconds(String value) {
        if (value == null || value.length() > 10 || !DELAY.matcher(value).matches()) {
            return DEFAULT_DELAY_SECONDS;
        }
        return (int) Math.max(1, Math.min(MAX_DELAY_SECONDS, Long.parseLong(value)));
    }

    static int remainingSeconds(long deadline, long now) {
        long remaining = deadline - now;
        if (deadline == 0 || remaining <= 0) return 0;
        return (int) Math.min(MAX_DELAY_SECONDS, 1 + TimeUnit.NANOSECONDS.toSeconds(remaining - 1));
    }

    static boolean keepPendingRequest(int status) {
        return status == 401 || status == 408 || status == 429 || status >= 500;
    }

    static boolean blocksIdentityReplacement(String draft, boolean pending, int outboxCount,
            boolean siteDrafts) {
        return draft != null && !draft.trim().isEmpty() || pending || outboxCount > 0 || siteDrafts;
    }

    private BridgeRecovery() { }
}
