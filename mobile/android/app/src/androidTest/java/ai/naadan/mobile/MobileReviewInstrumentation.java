package ai.naadan.mobile;

import android.app.Activity;
import android.app.Instrumentation;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProviderInfo;
import android.content.Context;
import android.content.Intent;
import android.os.Bundle;
import android.view.View;
import android.view.ViewGroup;
import android.widget.TextView;
import org.json.JSONObject;
import java.io.IOException;
import java.util.UUID;

/** Device-side checks against an isolated laptop fixture; never a user's chats. */
public class MobileReviewInstrumentation extends Instrumentation {
    private Bundle arguments;
    private int checks;
    @Override public void onCreate(Bundle values) { super.onCreate(values); arguments = values; start(); }
    private void check(boolean value, String message) { if (!value) throw new AssertionError(message); checks++; }

    @Override public void onStart() {
        Bundle result = new Bundle();
        try {
            Context context = getTargetContext();
            PairingStore.Pairing pairing = PairingStore.parse(arguments.getString("pairing"));
            // Read-only check of a live desktop listener, without touching chats
            // or replacing the emulator's isolated fixture pairing.
            if ("true".equals(arguments.getString("status_only"))) {
                try (BridgeClient client = new BridgeClient(pairing)) {
                    JSONObject status = client.request("GET", "/v1/status", null);
                    check("naadan.ai".equals(status.getString("name")) && status.getBoolean("connected"),
                            "Live laptop HTTPS status failed");
                }
                result.putString("stream", "Native Android reached the live laptop Wi-Fi HTTPS listener. Read-only status check passed.");
                result.putInt("checks", checks);
                finish(Activity.RESULT_OK, result);
                return;
            }
            PairingStore.save(context, pairing);
            check(PairingStore.load(context).token.equals(pairing.token), "Encrypted pairing did not round-trip");
            check(!context.getSharedPreferences("naadan_pairing", Context.MODE_PRIVATE)
                    .getString("ciphertext", "").contains(pairing.token), "Plaintext credential persisted");
            try {
                PairingStore.parse("NAADAN1:invalid"); throw new AssertionError("Malformed code accepted");
            } catch (IOException expected) { checks++; }
            try {
                new PairingStore.Pairing("http://127.0.0.1:18765", pairing.token, pairing.fingerprint);
                throw new AssertionError("HTTP accepted");
            } catch (IOException expected) { checks++; }
            try {
                new PairingStore.Pairing("https://8.8.8.8:18765", pairing.token, pairing.fingerprint);
                throw new AssertionError("Public endpoint accepted");
            } catch (IOException expected) { checks++; }
            try (BridgeClient wrong = new BridgeClient(new PairingStore.Pairing(pairing.url, pairing.token, "0".repeat(64)))) {
                wrong.request("GET", "/v1/status", null); throw new AssertionError("Wrong TLS pin accepted");
            } catch (IOException expected) { checks++; }
            try (BridgeClient client = new BridgeClient(pairing)) {
                check(client.request("GET", "/v1/status", null).getString("name").equals("naadan.ai"), "Status check failed");
                JSONObject request = new JSONObject().put("prompt", "Review a short draft").put("mode", "work")
                        .put("request_id", UUID.randomUUID().toString());
                JSONObject job = client.request("POST", "/v1/chat", request);
                String id = job.getString("id");
                check(id.equals(client.request("POST", "/v1/chat", request).getString("id")), "Duplicate send created another task");
                long deadline = System.currentTimeMillis() + 15000;
                while ("working".equals(job.optString("state")) && System.currentTimeMillis() < deadline) {
                    Thread.sleep(100); job = client.request("GET", "/v1/jobs/" + id, null);
                }
                check("finished".equals(job.optString("state")), "Work task failed");
                check(job.getJSONArray("steps").length() >= 3, "Work progress missing");
                check(job.getString("text").contains("result.md"), "Saved work result missing");
                long conversation = job.getLong("conversation_id");
                check(client.request("GET", "/v1/conversations/" + conversation, null).getJSONArray("messages").length() == 2, "History missing");
                check(client.request("DELETE", "/v1/conversations/" + conversation, null).getBoolean("deleted"), "Delete failed");
                try { client.request("GET", "/v1/conversations/" + conversation, null); throw new AssertionError("Deleted chat still accessible"); }
                catch (BridgeClient.ApiException expected) { check(expected.status == 404, "Wrong deleted-chat status"); }
            }
            int widgetProviders = 0;
            for (AppWidgetProviderInfo info : AppWidgetManager.getInstance(context).getInstalledProviders()) {
                if (info.provider.getPackageName().equals("ai.naadan.mobile")) widgetProviders++;
            }
            check(widgetProviders == 2, "Both native widgets must be registered");
            check(context.getResources().getLayout(R.layout.naadan_widget_workspace) != null, "Workspace widget layout missing");
            check(context.getResources().getLayout(R.layout.quick_widget_ask) != null, "Quick widget layout missing");
            NaadanWidgetProvider.updateAll(context);
            Intent launch = new Intent(context, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            Activity activity = startActivitySync(launch);
            waitForIdleSync();
            runOnMainSync(() -> {
                View root = activity.getWindow().getDecorView();
                check(find(root, "Chat") != null, "Chat mode missing");
                View work = find(root, "Work"); check(work != null, "Work mode missing"); work.performClick();
                check(find(activity.getWindow().getDecorView(), "History") != null, "History navigation missing");
            });
            result.putString("stream", "Native phone checks passed: " + checks + ". TLS, encrypted pairing, work, history, delete and widgets verified.");
            result.putInt("checks", checks);
            finish(Activity.RESULT_OK, result);
        } catch (Throwable error) {
            result.putString("stream", "Native phone check failed: " + error.getClass().getSimpleName() + " " + error.getMessage());
            finish(Activity.RESULT_CANCELED, result);
        }
    }

    private View find(View root, String text) {
        if (root instanceof TextView && ((TextView) root).getText().toString().equals(text)) return root;
        if (root instanceof ViewGroup) for (int i = 0; i < ((ViewGroup) root).getChildCount(); i++) {
            View found = find(((ViewGroup) root).getChildAt(i), text); if (found != null) return found;
        }
        return null;
    }
}
