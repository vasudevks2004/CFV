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
import org.json.JSONArray;
import java.io.IOException;
import java.io.File;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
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
            String recoveryStage = arguments.getString("recovery_stage", "");
            if ("seed".equals(recoveryStage) || "verify".equals(recoveryStage)) {
                OfflineStore recovery = new OfflineStore(context);
                if ("seed".equals(recoveryStage)) {
                    recovery.clear(); PairingStore.save(context, pairing);
                    PairingStore.clearPendingRequest(context);
                    context.getSharedPreferences("naadan_ui", Context.MODE_PRIVATE).edit().remove("job").putLong("conversation", 0).commit();
                    recovery.saveDraft("Recovered unsent review draft", 0, "chat");
                    recovery.queue(new JSONObject().put("prompt", "Queued review message; never auto-send").put("mode", "chat").put("request_id", UUID.randomUUID().toString()));
                    recovery.saveCurrent(new JSONObject().put("id", 0).put("messages", new JSONArray().put(new JSONObject().put("role", "assistant").put("content", "Cached review response"))));
                    result.putString("stream", "Recovery fixture seeded. Force-stop the app, remove forwarding, then run recovery_stage=verify.");
                } else {
                    check("Recovered unsent review draft".equals(recovery.draft().optString("text")), "Draft did not survive process death");
                    check(recovery.outbox().length() == 1, "Queued message did not survive process death");
                    check("Cached review response".equals(recovery.current().getJSONArray("messages").getJSONObject(0).getString("content")), "Cached response did not survive process death");
                    Activity review = startActivitySync(new Intent(context, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
                    waitForIdleSync();
                    runOnMainSync(() -> {
                        check(find(review.getWindow().getDecorView(), "Recovered unsent review draft") != null, "Recovered draft did not appear in composer");
                        check(find(review.getWindow().getDecorView(), "Outbox (1)") != null, "Explicit outbox action missing");
                    });
                    Thread.sleep(2000);
                    check(new OfflineStore(context).outbox().length() == 1, "Activity automatically sent or removed an old queued message");
                    result.putString("stream", "Process-death recovery passed: encrypted draft, cached response and explicit unsent outbox survived; no automatic queued send.");
                }
                result.putInt("checks", checks); finish(Activity.RESULT_OK, result); return;
            }
            PairingStore.save(context, pairing);
            check(PairingStore.load(context).token.equals(pairing.token), "Encrypted pairing did not round-trip");
            check(!context.getSharedPreferences("naadan_pairing", Context.MODE_PRIVATE)
                    .getString("ciphertext", "").contains(pairing.token), "Plaintext credential persisted");
            OfflineStore offline = new OfflineStore(context);
            offline.clear();
            String privateDraft = "PRIVATE_REVIEW_DRAFT_" + UUID.randomUUID();
            offline.saveDraft(privateDraft, 0, "chat");
            check(new OfflineStore(context).draft().getString("text").equals(privateDraft), "Encrypted draft did not survive a fresh store instance");
            JSONObject queued = new JSONObject().put("prompt", privateDraft).put("mode", "chat").put("request_id", UUID.randomUUID().toString());
            offline.queue(queued);
            check(new OfflineStore(context).outbox().getJSONObject(0).getString("request_id").equals(queued.getString("request_id")), "Outbox request identity was lost");
            byte[] privateCache = Files.readAllBytes(new File(context.getFilesDir(), "offline-v1.enc").toPath());
            check(!new String(privateCache, StandardCharsets.ISO_8859_1).contains(privateDraft), "Phone draft or queue was stored as plaintext");
            offline.removeQueued(queued.getString("request_id"));
            check(new OfflineStore(context).outbox().length() == 0, "Discarded outbox request remained queued");
            JSONArray history = new JSONArray().put(new JSONObject().put("id", 999999991).put("title", "Offline review fixture"));
            JSONObject cachedConversation = new JSONObject().put("id", 999999991).put("messages", new JSONArray().put(new JSONObject().put("role", "assistant").put("content", privateDraft)));
            offline.saveHistory(history); offline.saveConversation(cachedConversation); offline.saveCurrent(cachedConversation);
            check(new OfflineStore(context).history().getJSONObject(0).getString("title").equals("Offline review fixture"), "Offline history titles were lost");
            check(new OfflineStore(context).conversation(999999991).getJSONArray("messages").getJSONObject(0).getString("content").equals(privateDraft), "Offline conversation was lost");
            offline.removeConversation(999999991);
            check(new OfflineStore(context).conversation(999999991) == null, "Deleted conversation remained cached");
            check(new OfflineStore(context).history().length() == 0, "Deleted conversation remained in cached history");
            offline.saveConversation(new JSONObject().put("id", 999999992).put("messages", new JSONArray().put(new JSONObject().put("role", "user").put("content", "Newly completed offline title"))));
            check("Newly completed offline title".equals(new OfflineStore(context).history().getJSONObject(0).getString("title")), "A newly completed chat was missing from offline history");
            for (int i = 0; i < 10; i++) offline.queue(new JSONObject().put("request_id", UUID.randomUUID().toString()).put("prompt", "Never automatically sent " + i));
            try { offline.queue(new JSONObject().put("request_id", UUID.randomUUID().toString()).put("prompt", "Overflow")); throw new AssertionError("Outbox accepted unbounded requests"); }
            catch (IOException expected) { checks++; }
            check(new OfflineStore(context).outbox().length() == 10, "Outbox limit damaged existing messages");
            for (int i = 0; i < 6; i++) offline.saveConversation(new JSONObject().put("id", 9000000 + i).put("messages", new JSONArray().put(new JSONObject().put("role", "assistant").put("content", "x".repeat(400000)))));
            check(new OfflineStore(context).conversation(9000000) == null, "A full cache did not evict old disposable conversations");
            check(new OfflineStore(context).outbox().length() == 10 && privateDraft.equals(new OfflineStore(context).draft().getString("text")), "Cache eviction damaged drafts or queued messages");
            check(!MainActivity.engineAvailable(new JSONObject().put("runtime_ready", false).put("model_available", true)), "Unavailable runtime was shown ready");
            check(!MainActivity.engineAvailable(new JSONObject().put("runtime_ready", true).put("model_available", false)), "Missing model was shown ready");
            check(MainActivity.engineAvailable(new JSONObject()), "Legacy laptop status compatibility failed");
            ArrayList<String> candidates = LaptopDiscovery.candidates(0xc0a8188fL, 22, "192.168.24.40", 256);
            check(candidates.size() <= 256 && !candidates.contains("192.168.24.143") && candidates.contains("192.168.24.40"), "Automatic Wi-Fi discovery bounds are wrong");
            check(LaptopDiscovery.candidates(0xc0a8188fL, 22, "192.168.24.40", 1024).size() <= 1024, "Manual Wi-Fi search exceeded its limit");
            check(NaadanWidgetProvider.statusSummary(true, "Laptop reachable", 1, 180001).contains("may have changed"), "Widget presented stale connectivity as current");
            offline.clear();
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
            long focusDeadline = System.currentTimeMillis() + 6000;
            while (!activity.hasWindowFocus() && System.currentTimeMillis() < focusDeadline) Thread.sleep(100);
            check(activity.hasWindowFocus(), "Review activity must be foreground for clipboard checks");
            runOnMainSync(() -> {
                View root = activity.getWindow().getDecorView();
                check(find(root, "Chat") != null, "Chat mode missing");
                View work = find(root, "Work"); check(work != null, "Work mode missing"); work.performClick();
                check(find(activity.getWindow().getDecorView(), "History") != null, "History navigation missing");
                String code = "\nx = 1\n\nprint(x)";
                String sample = "## Teaching example\n| Code | Purpose |\n| --- | --- |\n| `x` | Named value |\n```python\n" + code + "\n```";
                RichMessageView lesson = new RichMessageView(activity, sample, 0xffeeeeee, 0xffaaaaaa, 0xff2b2b2b, 0xff444444);
                check(find(lesson, "Teaching example") != null, "Native lesson heading missing");
                check(find(lesson, "Purpose") != null, "Native table header missing");
                View copyCode = find(lesson, "Copy code"); check(copyCode != null, "Code copy action missing"); copyCode.performClick();
                android.content.ClipboardManager clipboard = (android.content.ClipboardManager) activity.getSystemService(Context.CLIPBOARD_SERVICE);
                check(clipboard.getPrimaryClip() != null && code.contentEquals(clipboard.getPrimaryClip().getItemAt(0).getText()), "Code copy unavailable or changed its source");
                View copyMessage = find(lesson, "Copy message"); check(copyMessage != null, "Full message copy action missing"); copyMessage.performClick();
                check(clipboard.getPrimaryClip() != null && sample.contentEquals(clipboard.getPrimaryClip().getItemAt(0).getText()), "Full message copy unavailable or changed its source");
                check(RichMessageView.cells("| `a|b` | C:\\Users\\review | a\\|b |").size() == 3, "Escaped table columns split incorrectly");
                check(RichMessageView.cells("| `a|b` | C:\\Users\\review | a\\|b |").get(1).equals("C:\\Users\\review"), "Table changed a Windows path");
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
