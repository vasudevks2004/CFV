package ai.naadan.mobile;

import android.app.Activity;
import android.app.Instrumentation;
import android.content.Context;
import android.content.Intent;
import android.os.Bundle;

import org.json.JSONObject;

/** Backend-free checks; available only through the isolated .quality debug build. */
public final class QualitySmokeInstrumentation extends Instrumentation {
    private int checks;
    private String stage = "isolation guard";

    @Override
    public void onCreate(Bundle arguments) {
        super.onCreate(arguments);
        start();
    }

    private void check(boolean condition, String message) {
        if (!condition) throw new AssertionError(message);
        checks++;
    }

    @Override
    public void onStart() {
        Bundle test = new Bundle();
        test.putString("id", "InstrumentationTestRunner");
        test.putInt("numtests", 1);
        test.putInt("current", 1);
        test.putString("class", getClass().getName());
        test.putString("test", "isolatedStorageAndLayout");
        sendStatus(1, test);
        Bundle result = new Bundle();
        try {
            runChecks();
            Bundle passed = new Bundle(test);
            passed.putString("stream", "Isolated Android quality checks passed: " + checks + "\n");
            sendStatus(0, passed);
            result.putString("stream", "OK (1 test; " + checks + " assertions)\n");
            result.putInt("checks", checks);
            finish(Activity.RESULT_OK, result);
        } catch (Exception | AssertionError error) {
            Bundle failure = new Bundle(test);
            failure.putString(
                    "stack",
                    "Quality check failed in "
                            + stage
                            + " ("
                            + error.getClass().getSimpleName()
                            + ") at "
                            + location(error));
            sendStatus(-2, failure);
            result.putString("stream", "Isolated Android quality checks failed in " + stage + "\n");
            finish(Activity.RESULT_CANCELED, result);
        }
    }

    private void runChecks() throws Exception {
        Context context = getTargetContext();
        check(
                context.getPackageName().endsWith(".quality"),
                "The quality runner requires its isolated app id");
        stage = "encrypted storage";
        verifyStorage(context);
        stage = "activity and accessible layouts";
        Activity activity =
                startActivitySync(
                        new Intent(context, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        try {
            waitForIdleSync();
            checks += LayoutReviewChecks.run(this, activity);
            stage = "chat, work and draft state";
            checks += MobileScreenReviewChecks.run(this, activity);
        } finally {
            runOnMainSync(activity::finish);
            waitForIdleSync();
        }
    }

    private static String location(Throwable error) {
        for (int level = 0; level < 3 && error.getCause() != null; level++) error = error.getCause();
        StackTraceElement[] stack = error.getStackTrace();
        StringBuilder result = new StringBuilder();
        for (int index = 0; index < Math.min(5, stack.length); index++) {
            if (index > 0) result.append(" > ");
            result.append(stack[index].getClassName())
                    .append(".")
                    .append(stack[index].getMethodName())
                    .append(":")
                    .append(stack[index].getLineNumber());
        }
        return result.length() == 0 ? "unknown" : result.toString();
    }

    private void verifyStorage(Context context) throws Exception {
        PairingStore.clear(context);
        PairingStore.Pairing first =
                new PairingStore.Pairing("https://127.0.0.1:65535", "a".repeat(43), "a".repeat(64));
        PairingStore.save(context, first);
        PairingStore.Pairing loaded = PairingStore.load(context);
        check(
                loaded != null && first.token.equals(loaded.token) && first.sameIdentity(loaded),
                "Keystore-protected pairing did not round trip");
        AppPreferences preferences = AppPreferences.from(context);
        check(
                !preferences.pairing().ciphertext.contains(first.token),
                "Pairing ciphertext exposed the token");
        JSONObject pending =
                new JSONObject()
                        .put("request_id", "00000000-0000-4000-8000-000000000001")
                        .put("prompt", "Isolated unsent quality fixture")
                        .put("mode", "chat");
        PairingStore.savePendingRequest(context, pending);
        preferences.saveMode("work");
        check(
                PairingStore.loadPendingRequest(context)
                        .getString("request_id")
                        .equals(pending.getString("request_id")),
                "Pending request did not survive a fresh read");
        PairingStore.save(context, new PairingStore.Pairing(first.url, "b".repeat(43), first.fingerprint));
        check(
                PairingStore.loadPendingRequest(context) != null,
                "Credential refresh removed a pending request");
        check(
                "work".equals(AppPreferences.from(context).mode()),
                "Credential refresh changed saved UI state");
        OfflineStore offline = new OfflineStore(context);
        offline.saveDraft("Isolated encrypted draft", 0, "chat");
        check(
                "Isolated encrypted draft".equals(new OfflineStore(context).draft().getString("text")),
                "Encrypted draft did not survive a fresh store");
        PairingStore.clearPendingRequest(context);
        check(PairingStore.loadPendingRequest(context) == null, "Pending request was not durably cleared");
        PairingStore.clear(context);
        check(
                PairingStore.load(context) == null,
                "The isolated pairing was not cleared before offline UI checks");
    }
}
