package ai.naadan.mobile;

import android.app.Activity;
import android.app.Instrumentation;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProviderInfo;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.os.Bundle;
import android.view.View;
import android.view.ViewGroup;
import android.widget.TextView;
import org.json.JSONObject;
import org.json.JSONArray;
import java.io.IOException;
import java.io.File;
import java.io.FileOutputStream;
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
            if ("true".equals(arguments.getString("sites_only"))) {
                int siteChecks = new SitesReviewChecks(this, pairing).run();
                result.putString("stream", "Native Sites checks passed: " + siteChecks + ". Project lifecycle, versions, ZIP, drafts and isolated visual preview verified.");
                result.putInt("checks", siteChecks); finish(Activity.RESULT_OK, result); return;
            }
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
                    recovery.saveCurrent(new JSONObject(recovery.current().toString()).put("answer_preferences", preferenceEnvelope("concise", "resolved")));
                    result.putString("stream", "Recovery fixture seeded. Force-stop the app, remove forwarding, then run recovery_stage=verify.");
                } else {
                    check("Recovered unsent review draft".equals(recovery.draft().optString("text")), "Draft did not survive process death");
                    check(recovery.outbox().length() == 1, "Queued message did not survive process death");
                    check("Cached review response".equals(recovery.current().getJSONArray("messages").getJSONObject(0).getString("content")), "Cached response did not survive process death");
                    check("resolved".equals(recovery.current().getJSONObject("answer_preferences").getString("state")), "Resolved preference state did not survive process death");
                    Activity review = startActivitySync(new Intent(context, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
                    waitForIdleSync();
                    runOnMainSync(() -> {
                        check(find(review.getWindow().getDecorView(), "Recovered unsent review draft") != null, "Recovered draft did not appear in composer");
                        check(findDescription(review.getWindow().getDecorView(), "Answer style: Quick answer. Change this chat's answer style") != null,
                                "Saved answer preference did not restore while offline");
                        findDescription(review.getWindow().getDecorView(), "More options: search chats, connect laptop and settings").performClick();
                    });
                    android.view.accessibility.AccessibilityNodeInfo recoveryMenu = waitForWindowText("Outbox (1)", 5000);
                    check(recoveryMenu != null, "Explicit outbox action missing from compact menu");
                    recoveryMenu.findAccessibilityNodeInfosByText("Close").get(0).performAction(android.view.accessibility.AccessibilityNodeInfo.ACTION_CLICK);
                    waitForIdleSync();
                    android.view.accessibility.AccessibilityNodeInfo recoveryWindow = waitForWindowText("saved copy", 6000);
                    check(recoveryWindow != null && recoveryWindow.findAccessibilityNodeInfosByText("Live link ready").isEmpty(),
                            "Offline process recovery falsely claimed a live laptop link");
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
            verifyPreferenceCache(context);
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
            verifyPreferenceApi(pairing);
            int widgetProviders = 0;
            for (AppWidgetProviderInfo info : AppWidgetManager.getInstance(context).getInstalledProviders()) {
                if (info.provider.getPackageName().equals("ai.naadan.mobile")) widgetProviders++;
            }
            check(widgetProviders == 2, "Both native widgets must be registered");
            check(context.getResources().getLayout(R.layout.naadan_widget_workspace) != null, "Workspace widget layout missing");
            check(context.getResources().getLayout(R.layout.quick_widget_ask) != null, "Quick widget layout missing");
            NaadanWidgetProvider.updateAll(context);
            JSONObject savedStep = new JSONObject().put("title", "Save the result").put("state", "finished");
            offline.saveCurrent(new JSONObject().put("id", 900003).put("mode", "chat")
                    .put("messages", new JSONArray().put(new JSONObject().put("role", "assistant").put("content", "How would you like me to explain this?")))
                    .put("answer_preferences", preferenceEnvelope("guided", "asked"))
                    .put("work", new JSONObject().put("mode", "work").put("state", "finished").put("saved", true)
                            .put("steps", new JSONArray().put(savedStep)).put("result_text", "Saved native review result")));
            context.getSharedPreferences("naadan_ui", Context.MODE_PRIVATE).edit().putLong("conversation", 900003)
                    .remove("job").putString("mode", "chat").commit();
            Intent launch = new Intent(context, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            Activity activity = startActivitySync(launch);
            waitForIdleSync();
            long focusDeadline = System.currentTimeMillis() + 6000;
            while (!activity.hasWindowFocus() && System.currentTimeMillis() < focusDeadline) Thread.sleep(100);
            check(activity.hasWindowFocus(), "Review activity must be foreground for clipboard checks");
            check(waitForWindowText("Live link ready", 5000) != null,
                    "A reachable laptop with a cached transcript must identify both states truthfully");
            check(MainActivity.phoneStatus(true, false, true, true, true, false, false, false).startsWith("Checking laptop"),
                    "A cache reload hid the in-progress laptop check");
            check(MainActivity.phoneStatus(true, false, true, true, false, false, false, false).equals("Offline · showing a saved copy"),
                    "An offline saved copy claimed live readiness");
            check(MainActivity.phoneStatus(true, true, false, true, false, false, false, false).startsWith("AI unavailable on laptop"),
                    "Transport readiness incorrectly claimed AI readiness");
            check(MainActivity.phoneStatus(true, true, true, true, false, false, false, true).startsWith("Phone saving needs attention"),
                    "Live connection status hid a local saving failure");
            runOnMainSync(() -> {
                View root = activity.getWindow().getDecorView();
                check(find(root, "Chat") != null, "Chat mode missing");
                check(countText(root, "Chat") == 1, "Chat mode was duplicated in navigation chrome");
                check(find(root, "Answer style ▾") != null, "Compact per-chat answer style control missing");
                check(countText(root, "How would you like me to explain this?") == 1
                                && find(root, "Choose how to explain it") == null,
                        "Preference framing repeated its question in a second card");
                View viewport = findDescription(root, "Conversation messages");
                check(viewport != null && viewport.getHeight() >= activity.getResources().getDisplayMetrics().heightPixels * .45,
                        "Navigation chrome left too little room for conversation messages");
                View quick = find(root, "Quick answer"); check(quick != null, "Preference answer options missing"); quick.performClick();
                android.widget.EditText draft = (android.widget.EditText)findDescription(activity.getWindow().getDecorView(), "Message to naadan.ai");
                check(draft != null && "Quick answer".contentEquals(draft.getText()), "Preference option did not prepare a draft");
                check(PairingStore.loadPendingRequest(context) == null, "A preference choice silently sent a message");
                draft.setText("My unsent draft remains safe"); find(root, "Detailed lesson").performClick();
                check("My unsent draft remains safe".contentEquals(draft.getText()), "A preference choice overwrote an existing draft");
                View work = find(root, "Work"); check(work != null, "Work mode missing"); work.performClick();
                check(findDescription(activity.getWindow().getDecorView(), "More options: search chats, connect laptop and settings") != null,
                        "Search and connection menu navigation missing");
                check(find(activity.getWindow().getDecorView(), "Open result") != null, "Saved Work result action missing");
                check(find(activity.getWindow().getDecorView(), "✓ Save the result · Completed") == null,
                        "Finished Work steps did not start collapsed");
                find(activity.getWindow().getDecorView(), "Show completed steps (1)").performClick();
                check(find(activity.getWindow().getDecorView(), "✓ Save the result · Completed") != null,
                        "Expanded Work progress lost a completed step");
                find(activity.getWindow().getDecorView(), "Hide completed steps (1)").performClick();
                check(find(activity.getWindow().getDecorView(), "Open result") != null,
                        "Collapsing completed steps hid the saved result action");
                ((android.widget.EditText)findDescription(activity.getWindow().getDecorView(), "Message to naadan.ai")).setText("");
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
                verifyVisualLesson(activity, clipboard);
            });
            runOnMainSync(() -> findDescription(activity.getWindow().getDecorView(), "More options: search chats, connect laptop and settings").performClick());
            waitForIdleSync();
            android.view.accessibility.AccessibilityNodeInfo menuWindow = waitForWindowText("Search chats", 5000);
            check(menuWindow != null && !menuWindow.findAccessibilityNodeInfosByText("Connect laptop").isEmpty()
                            && !menuWindow.findAccessibilityNodeInfosByText("Delete chat").isEmpty(),
                    "Compact menu lost search, connection or deletion controls");
            menuWindow.findAccessibilityNodeInfosByText("Close").get(0).performAction(android.view.accessibility.AccessibilityNodeInfo.ACTION_CLICK);
            waitForIdleSync();
            runOnMainSync(() -> find(activity.getWindow().getDecorView(), "Open result").performClick());
            waitForIdleSync();
            // An idle app looper does not imply that the accessibility service has
            // received a newly attached dialog window yet. Wait for that window,
            // rather than checking the preceding conversation snapshot.
            android.view.accessibility.AccessibilityNodeInfo resultWindow = waitForWindowText("Saved native review result", 5000);
            check(resultWindow != null,
                    "Open result did not show the saved Work text independently of a later Chat response");
            java.util.List<android.view.accessibility.AccessibilityNodeInfo> copyResult = resultWindow.findAccessibilityNodeInfosByText("Copy result");
            check(!copyResult.isEmpty() && copyResult.get(0).performAction(android.view.accessibility.AccessibilityNodeInfo.ACTION_CLICK),
                    "Saved Work result copy action was unavailable");
            waitForIdleSync();
            runOnMainSync(() -> {
                android.content.ClipboardManager clipboard = (android.content.ClipboardManager) activity.getSystemService(Context.CLIPBOARD_SERVICE);
                check(clipboard.getPrimaryClip() != null && "Saved native review result".contentEquals(clipboard.getPrimaryClip().getItemAt(0).getText()),
                        "Open result copied another conversation message instead of the saved Work result");
                find(activity.getWindow().getDecorView(), "New chat").performClick();
                View starter = find(activity.getWindow().getDecorView(), "Explore an idea");
                check(starter != null, "New chat did not return to the clear Chat starting point");
                android.widget.EditText draft = (android.widget.EditText)findDescription(activity.getWindow().getDecorView(), "Message to naadan.ai");
                draft.setText("A welcome draft remains safe"); starter.performClick();
                check("A welcome draft remains safe".contentEquals(draft.getText()), "A welcome suggestion replaced an unsent draft");
            });
            runOnMainSync(() -> find(activity.getWindow().getDecorView(), "Answer style ▾").performClick());
            waitForIdleSync();
            android.view.accessibility.AccessibilityNodeInfo preferencesWindow = waitForWindowText("Experience level", 5000);
            check(preferencesWindow != null && !preferencesWindow.findAccessibilityNodeInfosByText("Use for new chats").isEmpty(),
                    "Compact preferences lost experience level or explicit new-chat opt-in");
            android.graphics.Rect preferenceBounds = new android.graphics.Rect(); preferencesWindow.getBoundsInScreen(preferenceBounds);
            check(preferenceBounds.height() <= activity.getResources().getDisplayMetrics().heightPixels * .8,
                    "Preference rows still consume nearly the whole phone screen");
            preferencesWindow.findAccessibilityNodeInfosByText("Cancel").get(0).performAction(android.view.accessibility.AccessibilityNodeInfo.ACTION_CLICK);
            waitForIdleSync();
            runOnMainSync(() -> check("A welcome draft remains safe".contentEquals(((android.widget.EditText)findDescription(
                            activity.getWindow().getDecorView(), "Message to naadan.ai")).getText()),
                    "Opening compact preferences changed an unsent draft"));
            result.putString("stream", "Native phone checks passed: " + checks + ". TLS, encrypted pairing, work, history, delete and widgets verified.");
            result.putInt("checks", checks);
            finish(Activity.RESULT_OK, result);
        } catch (Throwable error) {
            result.putString("stream", "Native phone check failed: " + error.getClass().getSimpleName() + " " + error.getMessage());
            finish(Activity.RESULT_CANCELED, result);
        }
    }

    private JSONObject preferenceEnvelope(String style, String state) throws Exception {
        return new JSONObject().put("profile", new JSONObject(AnswerPreferences.defaultProfile().toString()).put("style", style))
                .put("state", state).put("pending_question", "asked".equals(state));
    }

    private android.view.accessibility.AccessibilityNodeInfo waitForWindowText(String text, long timeoutMillis) throws InterruptedException {
        long deadline = System.currentTimeMillis() + timeoutMillis;
        while (System.currentTimeMillis() < deadline) {
            android.view.accessibility.AccessibilityNodeInfo window = getUiAutomation().getRootInActiveWindow();
            if (window != null && !window.findAccessibilityNodeInfosByText(text).isEmpty()) return window;
            Thread.sleep(100);
        }
        return null;
    }

    private void verifyPreferenceCache(Context context) throws Exception {
        OfflineStore cache = new OfflineStore(context); cache.clear();
        JSONObject asked = preferenceEnvelope("guided", "asked"), concise = preferenceEnvelope("concise", "resolved");
        cache.saveConversation(new JSONObject().put("id", 900001).put("answer_preferences", asked).put("messages", new JSONArray()));
        cache.saveConversation(new JSONObject().put("id", 900002).put("answer_preferences", concise).put("messages", new JSONArray()));
        cache.saveDefaultPreferences(concise);
        OfflineStore reopened = new OfflineStore(context);
        check(AnswerPreferences.asksForPreference(reopened.conversation(900001).getJSONObject("answer_preferences")), "Pending preference question was lost from encrypted cache");
        check("Quick answer".equals(AnswerPreferences.label(reopened.conversation(900002).getJSONObject("answer_preferences"))), "Resolved style was lost from encrypted cache");
        check("Step by step".equals(AnswerPreferences.label(reopened.conversation(900001).getJSONObject("answer_preferences"))), "One chat's preference leaked to another");
        check("Quick answer".equals(AnswerPreferences.label(reopened.defaultPreferences())), "Opt-in default preference cache was not retained");
        check(!AnswerPreferences.asksForPreference(preferenceEnvelope("guided", "skipped")), "Skipped style still showed a framing question");
        check("Existing draft".equals(AnswerPreferences.draftChoice("Existing draft", "Quick answer")), "Follow-up draft helper replaced unsent work");
        JSONArray saved = new JSONArray().put(new JSONObject().put("title", "Save the result").put("state", "finished"));
        check(MainActivity.hasSavedWorkResult("work", "finished", saved), "Finished saved Work was not recognized");
        check(!MainActivity.hasSavedWorkResult("work", "failed", saved), "Failed Work claimed a saved result");
        check(!MainActivity.hasSavedWorkResult("work", "finished", new JSONArray()), "A finished response without a save step claimed a saved file");
        cache.removeConversation(900001);
        check(new OfflineStore(context).conversation(900001) == null, "Deleted chat retained its cached preference state");
        cache.clear();
    }

    private JSONObject finished(BridgeClient client, JSONObject response) throws Exception {
        long deadline = System.currentTimeMillis() + 15000;
        while (("working".equals(response.optString("state")) || "waiting".equals(response.optString("state"))) && System.currentTimeMillis() < deadline) {
            Thread.sleep(100); response = client.request("GET", "/v1/jobs/" + response.getString("id"), null);
        }
        check("finished".equals(response.optString("state")), "Preference review response did not finish"); return response;
    }

    private JSONObject chat(BridgeClient client, String prompt, long conversation) throws Exception {
        JSONObject body = new JSONObject().put("prompt", prompt).put("mode", "chat").put("request_id", UUID.randomUUID().toString());
        if (conversation > 0) body.put("conversation_id", conversation);
        return finished(client, client.request("POST", "/v1/chat", body));
    }

    private void verifyPreferenceApi(PairingStore.Pairing pairing) throws Exception {
        try (BridgeClient client = new BridgeClient(pairing)) {
            JSONObject defaults = client.request("GET", "/v1/preferences", null);
            JSONObject profile = AnswerPreferences.defaultProfile().put("style", "concise").put("length", "brief").put("level", "beginner").put("examples", false).put("visuals", false);
            JSONObject saved = client.request("POST", "/v1/preferences", new JSONObject().put("conversation_id", JSONObject.NULL)
                    .put("profile", profile).put("use_for_new_chats", false));
            long id = saved.getLong("conversation_id");
            check(id > 0 && "resolved".equals(saved.getString("state")), "Per-chat style before first message was not saved");
            JSONObject loaded = client.request("GET", "/v1/conversations/" + id + "/preferences", null);
            check("concise".equals(loaded.getJSONObject("profile").getString("style")) && !loaded.getJSONObject("profile").getBoolean("visuals"), "Saved per-chat preferences did not reload");
            JSONObject unchanged = client.request("GET", "/v1/preferences", null);
            check(defaults.getJSONObject("profile").getString("style").equals(unchanged.getJSONObject("profile").getString("style")), "A per-chat save changed the new-chat default without opt-in");
            check(client.request("GET", "/v1/conversations/" + id, null).getJSONObject("answer_preferences").getString("state").equals("resolved"), "Conversation response omitted durable preference state");
            client.request("DELETE", "/v1/conversations/" + id, null);
            JSONObject question = chat(client, "Teach me Python programming.", 0); id = question.getLong("conversation_id");
            check("asked".equals(question.getJSONObject("answer_preferences").getString("state")), "Broad learning question did not offer answer framing");
            JSONObject answer = chat(client, "Quick answer", id);
            check("resolved".equals(answer.getJSONObject("answer_preferences").getString("state")), "Preference answer did not resolve the framing request");
            check(!answer.getJSONObject("answer_preferences").getBoolean("pending_question"), "Resolved chat kept asking how to frame its answer");
            check("resolved".equals(client.request("GET", "/v1/conversations/" + id + "/preferences", null).getString("state")), "Resolved state did not persist across requests");
            client.request("DELETE", "/v1/conversations/" + id, null);
            JSONObject skipped = chat(client, "Teach me Django.", 0); id = skipped.getLong("conversation_id");
            skipped = chat(client, "Skip and answer using the default style", id);
            check("skipped".equals(skipped.getJSONObject("answer_preferences").getString("state")), "Skip did not stop answer framing questions");
            JSONObject later = chat(client, "Teach me web development.", id);
            check("skipped".equals(later.getJSONObject("answer_preferences").getString("state")), "A skipped chat asked again on a later message");
            client.request("DELETE", "/v1/conversations/" + id, null);
        }
    }

    private void verifyVisualLesson(Activity activity, android.content.ClipboardManager clipboard) {
        String source = "{\"version\":1,\"title\":\"Render vs redirect\",\"flows\":["
                + "{\"title\":\"render()\",\"steps\":[\"GET /home/\",\"Django + home.html\",\"200 HTML response\"],"
                + "\"note\":\"Browser stays on /home/.\"},"
                + "{\"title\":\"redirect()\",\"steps\":[\"GET /home/\",\"302 + Location: /login/\",\"GET /login/\",\"200 HTML response\"],"
                + "\"note\":\"Browser makes another request; URL becomes /login/.\"}]}";
        check(LessonVisualView.parse(source) != null, "Valid flow lesson was rejected");
        String message = "A visual comparison:\n```naadan-visual\n" + source + "\n```\nSame topic, two request flows.";
        RichMessageView lesson = new RichMessageView(activity, message, 0xffeeeeee, 0xffaaaaaa, 0xff2b2b2b, 0xff444444);
        check(!findDiagram(lesson).isExpanded() && find(lesson, "Expand diagram (7 steps)") != null,
                "A long phone diagram was not compact by default");
        check(find(lesson, "Render vs redirect") != null && find(lesson, "render()") != null && find(lesson, "redirect()") != null,
                "Native flow panel titles missing");
        check(find(lesson, "↓") != null && find(lesson, "302 + Location: /login/") != null, "Flow arrows or redirect response missing");
        check(find(lesson, "Browser stays on /home/.") != null && find(lesson, "Browser makes another request; URL becomes /login/.") != null,
                "URL outcome notes missing");
        check(find(lesson, "Copy code") == null, "A visual diagram was exposed as executable code");
        View copy = find(lesson, "Copy message"); copy.performClick();
        check(clipboard.getPrimaryClip() != null && message.contentEquals(clipboard.getPrimaryClip().getItemAt(0).getText()),
                "Copy message changed its original visual source");
        check(LessonVisualView.parse(source.replace("\"version\":1", "\"version\":1,\"script\":\"alert(1)\"")) == null,
                "Unknown visual fields were accepted");
        check(LessonVisualView.parse(source.replace("\"version\":1", "\"version\":1,\"version\":1")) == null,
                "Duplicate visual keys were accepted");
        check(LessonVisualView.parse(source.replace("\"version\":1", "\"version\":1.0")) == null,
                "A noninteger visual version was accepted");
        check(LessonVisualView.parse(source + " {}") == null && LessonVisualView.parse("{'version':1}") == null,
                "Trailing or nonstandard JSON was accepted");
        check(LessonVisualView.parse(source.replace("\"GET /home/\",\"Django + home.html\",\"200 HTML response\"",
                "\"A\",\"B\",\"C\",\"D\",\"E\",\"F\",\"G\"")) == null, "An unbounded flow was accepted");
        check(LessonVisualView.parse(source.replace("GET /home/", " ")) == null,
                "An empty flow step was accepted");
        check(LessonVisualView.parse(source.replace("GET /home/", "x".repeat(121))) == null,
                "An oversized flow label was accepted");
        check(LessonVisualView.parse(source.replace("GET /home/", "\\u0000")) == null,
                "A control character was accepted in a flow label");
        RichMessageView malformed = new RichMessageView(activity, "```naadan-visual\n{\"version\":99}\n```", 0xffeeeeee, 0xffaaaaaa, 0xff2b2b2b, 0xff444444);
        check(find(malformed, "Copy code") != null, "Malformed visual source lost its safe fallback");
        RichMessageView partial = new RichMessageView(activity, "```naadan-visual\n" + source, 0xffeeeeee, 0xffaaaaaa, 0xff2b2b2b, 0xff444444);
        check(find(partial, "Copy code") != null, "An unfinished streamed fence became a diagram");
        int width = Math.round(280 * activity.getResources().getDisplayMetrics().density);
        lesson.measure(View.MeasureSpec.makeMeasureSpec(width, View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED));
        lesson.layout(0, 0, width, lesson.getMeasuredHeight());
        int compactHeight = lesson.getMeasuredHeight();
        saveVisualPreview(activity, lesson, "lesson-native-compact.png", 0xff1c1c1c);
        find(lesson, "Expand diagram (7 steps)").performClick();
        lesson.measure(View.MeasureSpec.makeMeasureSpec(width, View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED));
        lesson.layout(0, 0, width, lesson.getMeasuredHeight());
        check(findDiagram(lesson).isExpanded() && lesson.getMeasuredHeight() > compactHeight,
                "Expand did not reveal the complete diagram");
        check(fitsWidth(lesson), "Dark visual lesson extends outside a narrow phone width");
        saveVisualPreview(activity, lesson, "lesson-native-dark.png", 0xff1c1c1c);
        RichMessageView light = new RichMessageView(activity, message.replace("Django + home.html", "<img src=example>"), 0xff161616, 0xff555555, 0xfff7f7f7, 0xffcccccc);
        find(light, "Expand diagram (7 steps)").performClick();
        light.measure(View.MeasureSpec.makeMeasureSpec(width, View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED));
        light.layout(0, 0, width, light.getMeasuredHeight());
        check(fitsWidth(light) && find(light, "<img src=example>") != null, "Light visual layout clipped or interpreted a text label as HTML");
        saveVisualPreview(activity, light, "lesson-native-light.png", 0xffffffff);
        java.util.LinkedHashMap<String, Boolean> expansion = new java.util.LinkedHashMap<>();
        RichMessageView original = new RichMessageView(activity, message, 0xffeeeeee, 0xffaaaaaa, 0xff2b2b2b, 0xff444444, expansion);
        find(original, "Expand diagram (7 steps)").performClick();
        RichMessageView rebuilt = new RichMessageView(activity, message, 0xffeeeeee, 0xffaaaaaa, 0xff2b2b2b, 0xff444444, expansion);
        check(findDiagram(rebuilt).isExpanded(), "A response redraw collapsed a diagram the user had expanded");
        find(rebuilt, "Collapse diagram").performClick();
        check(!findDiagram(rebuilt).isExpanded(), "Collapse did not restore the compact diagram");
    }

    private void saveVisualPreview(Context context, View view, String name, int background) {
        File folder = context.getExternalFilesDir(null);
        if (folder == null) throw new IllegalStateException("Native preview storage unavailable");
        Bitmap bitmap = Bitmap.createBitmap(view.getWidth(), view.getHeight(), Bitmap.Config.ARGB_8888);
        try {
            Canvas canvas = new Canvas(bitmap); canvas.drawColor(background); view.draw(canvas);
            try (FileOutputStream output = new FileOutputStream(new File(folder, name))) {
                if (!bitmap.compress(Bitmap.CompressFormat.PNG, 100, output))
                    throw new IOException("Native preview could not be encoded");
            }
        } catch (IOException error) { throw new IllegalStateException("Could not save native visual preview", error); }
        finally { bitmap.recycle(); }
    }

    private boolean fitsWidth(View view) {
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int index = 0; index < group.getChildCount(); index++) {
                View child = group.getChildAt(index);
                if (child.getVisibility() == View.GONE) continue;
                if (child.getLeft() < 0 || child.getRight() > group.getWidth() || !fitsWidth(child)) return false;
            }
        }
        return true;
    }

    private View find(View root, String text) {
        if (root instanceof TextView && ((TextView) root).getText().toString().equals(text)) return root;
        if (root instanceof ViewGroup) for (int i = 0; i < ((ViewGroup) root).getChildCount(); i++) {
            View found = find(((ViewGroup) root).getChildAt(i), text); if (found != null) return found;
        }
        return null;
    }

    private int countText(View root, String text) {
        int count = root instanceof TextView && text.contentEquals(((TextView) root).getText()) ? 1 : 0;
        if (root instanceof ViewGroup) for (int index = 0; index < ((ViewGroup) root).getChildCount(); index++)
            count += countText(((ViewGroup) root).getChildAt(index), text);
        return count;
    }

    private LessonVisualView findDiagram(View root) {
        if (root instanceof LessonVisualView) return (LessonVisualView) root;
        if (root instanceof ViewGroup) for (int index = 0; index < ((ViewGroup) root).getChildCount(); index++) {
            LessonVisualView found = findDiagram(((ViewGroup) root).getChildAt(index)); if (found != null) return found;
        }
        return null;
    }

    private View findDescription(View root, String description) {
        if (description.contentEquals(root.getContentDescription() == null ? "" : root.getContentDescription())) return root;
        if (root instanceof ViewGroup) for (int index = 0; index < ((ViewGroup) root).getChildCount(); index++) {
            View found = findDescription(((ViewGroup) root).getChildAt(index), description); if (found != null) return found;
        }
        return null;
    }
}
