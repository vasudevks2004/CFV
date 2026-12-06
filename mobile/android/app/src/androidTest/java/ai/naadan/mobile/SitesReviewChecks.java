package ai.naadan.mobile;

import android.app.Activity;
import android.app.Instrumentation;
import android.content.Intent;
import android.net.Uri;
import android.view.View;
import android.view.ViewGroup;
import android.view.accessibility.AccessibilityNodeInfo;
import android.webkit.WebView;
import android.widget.EditText;
import android.widget.TextView;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;
import java.util.zip.ZipInputStream;

/** Sites owner-fixture integration plus actual visual-preview boundaries. Never run on personal phone data. */
final class SitesReviewChecks {
    private final Instrumentation instrumentation;
    private final PairingStore.Pairing pairing;
    private int checks;
    SitesReviewChecks(Instrumentation instrumentation, PairingStore.Pairing pairing) { this.instrumentation = instrumentation; this.pairing = pairing; }
    private void check(boolean condition, String message) { if (!condition) throw new AssertionError(message); checks++; }
    int run() throws Exception {
        verifyPreview();
        String siteId, version1, version2; JSONObject createdRequest, createdJob, record;
        PairingStore.save(instrumentation.getTargetContext(), pairing);
        try (BridgeClient client = new BridgeClient(pairing)) {
            String id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
            check(BridgeClient.supportedPath("/v1/sites/" + id + "/versions/" + id + "/bundle"), "Canonical version route rejected");
            check(!BridgeClient.supportedPath("/v1/sites/" + id + "/bundle?token=x")
                    && !BridgeClient.supportedPath("/v1/sites/../status")
                    && !BridgeClient.supportedPath("/v1/sites/" + id.toUpperCase(java.util.Locale.ROOT) + "/export"), "Unsafe Sites request path accepted");
            createdRequest = new JSONObject().put("title", "Native website review").put("prompt", "Build a portfolio with a projects section and theme toggle.")
                    .put("request_id", UUID.randomUUID().toString());
            createdJob = client.request("POST", "/v1/sites", createdRequest).getJSONObject("job");
            check(SiteBundle.uuid(createdJob.getString("id")), "Website task identifier missing");
            check(createdJob.getString("id").equals(client.request("POST", "/v1/sites", createdRequest).getJSONObject("job").getString("id")), "Retry started a duplicate website task");
            JSONObject complete = finished(client, createdJob);
            check("finished".equals(complete.getString("state")), "Fixture website did not pass its real checks: " + complete.optString("error"));
            check(complete.getJSONArray("events").length() > 0, "Website task has no actual application events");
            siteId = complete.getString("site_id"); version1 = complete.getString("version_id");
            record = client.request("GET", "/v1/sites/" + siteId, null).getJSONObject("site");
            check(version1.equals(record.getString("current_version_id")) && record.getJSONArray("versions").length() == 1, "First website version was not saved");
            JSONObject bundle = client.request("GET", "/v1/sites/" + siteId + "/bundle", null);
            SiteBundle first = new SiteBundle(bundle);
            check(first.files.size() == 3 && first.versionId.equals(version1), "Current bundle lost source files or version identity");
            verifyExport(client.request("GET", "/v1/sites/" + siteId + "/export", null), first);
            JSONObject revision = client.request("POST", "/v1/sites/" + siteId + "/revisions", new JSONObject()
                    .put("prompt", "Keep the projects section and make the introduction clearer.").put("request_id", UUID.randomUUID().toString())).getJSONObject("job");
            revision = finished(client, revision);
            check("finished".equals(revision.getString("state")), "Fixture revision failed: " + revision.optString("error")); version2 = revision.getString("version_id");
            check(!version1.equals(version2), "Revision reused the previous version identifier");
            record = client.request("GET", "/v1/sites/" + siteId, null).getJSONObject("site");
            check(record.getJSONArray("versions").length() == 2, "Revision lost website version history");
            check(version1.equals(client.request("GET", "/v1/sites/" + siteId + "/versions/" + version1 + "/bundle", null).getString("version_id")), "Saved version bundle changed identity");
            record = client.request("POST", "/v1/sites/" + siteId + "/restore", new JSONObject().put("version_id", version1)).getJSONObject("site");
            check(version1.equals(record.getString("current_version_id")) && record.getJSONArray("versions").length() == 2, "Restore removed history or failed to select the saved version");
            JSONObject stopJob = client.request("POST", "/v1/sites", new JSONObject().put("title", "Stopped native review")
                    .put("prompt", "Create another portfolio.").put("request_id", UUID.randomUUID().toString())).getJSONObject("job");
            stopJob = client.request("POST", "/v1/site-jobs/" + stopJob.getString("id") + "/cancel", new JSONObject()).getJSONObject("job");
            stopJob = finished(client, stopJob);
            check("stopped".equals(stopJob.optString("state")), "A stopped website task claimed completed work");
            verifyUi(client, siteId, record, createdRequest, complete);
            verifyAcceptedRestart(client);
            verifyRecoveryState(siteId, record);
        }
        return checks;
    }
    private JSONObject finished(BridgeClient client, JSONObject job) throws Exception {
        long deadline = System.currentTimeMillis() + 90000;
        while ("working".equals(job.optString("state")) && System.currentTimeMillis() < deadline) {
            Thread.sleep(250); job = client.request("GET", "/v1/site-jobs/" + job.getString("id"), null).getJSONObject("job");
        }
        check(!"working".equals(job.optString("state")), "Website task did not reach a terminal state"); return job;
    }
    private void verifyExport(JSONObject exported, SiteBundle bundle) throws Exception {
        byte[] bytes = android.util.Base64.decode(exported.getString("data_base64"), android.util.Base64.DEFAULT);
        check(bytes.length == exported.getInt("bytes") && bytes.length <= 350000, "ZIP export bounds mismatch");
        StringBuilder digest = new StringBuilder(); for (byte value : MessageDigest.getInstance("SHA-256").digest(bytes)) digest.append(String.format(java.util.Locale.ROOT, "%02x", value & 255));
        check(digest.toString().equals(exported.getString("sha256")), "ZIP export hash mismatch");
        Map<String, byte[]> files = new LinkedHashMap<>();
        try (ZipInputStream zip = new ZipInputStream(new ByteArrayInputStream(bytes))) {
            java.util.zip.ZipEntry entry;
            while ((entry = zip.getNextEntry()) != null) {
                ByteArrayOutputStream content = new ByteArrayOutputStream(); byte[] buffer = new byte[4096]; int size;
                while ((size = zip.read(buffer)) >= 0) { if (content.size() + size > 100000) throw new AssertionError("Oversized ZIP entry"); content.write(buffer, 0, size); }
                files.put(entry.getName(), content.toByteArray());
            }
        }
        check(files.keySet().equals(bundle.files.keySet()), "Export contains unexpected website paths");
        for (String name : bundle.files.keySet()) check(java.util.Arrays.equals(files.get(name), bundle.files.get(name)), "ZIP changed " + name);
        String exportKey = SiteExportActivity.prepare(instrumentation.getTargetContext(), exported);
        java.io.File prepared = new java.io.File(instrumentation.getTargetContext().getCacheDir(), "site-export-" + exportKey + ".zip");
        check(java.util.Arrays.equals(bytes, java.nio.file.Files.readAllBytes(prepared.toPath())), "Prepared phone export changed the verified ZIP");
        check(prepared.delete(), "Temporary export fixture could not be removed");
        try {
            SiteExportActivity.prepare(instrumentation.getTargetContext(), new JSONObject(exported.toString()).put("sha256", "0".repeat(64)));
            throw new AssertionError("Phone export accepted an invalid ZIP hash");
        } catch (java.io.IOException expected) { checks++; }
    }
    private void verifyPreview() throws Exception {
        JSONObject body = new JSONObject().put("site_id", UUID.randomUUID().toString()).put("version_id", UUID.randomUUID().toString())
                .put("files", new JSONObject().put("index.html", "<!doctype html><html><head><title>Safe visual preview</title><link rel=\"stylesheet\" href=\"style.css\"></head><body><h1>Local website</h1><script>document.title='SCRIPT_EXECUTED'</script><script src=\"app.js\"></script><img src=\"https://example.invalid/leak\"></body></html>")
                        .put("style.css", "body{color:#123456}").put("app.js", "document.title='EXTERNAL_SCRIPT_EXECUTED';"));
        SiteBundle bundle = new SiteBundle(body); SitePreviewActivity.Assets assets = new SitePreviewActivity.Assets(bundle);
        check(assets.response("GET", Uri.parse(assets.origin + "/index.html")).getStatusCode() == 200
                && assets.response("GET", Uri.parse(assets.origin + "/style.css")).getStatusCode() == 200, "Local preview assets could not be served");
        for (String url : new String[]{"https://example.invalid/", "https://127.0.0.1:18765/v1/status", "file:///data/data/ai.naadan.mobile/files/offline-v1.enc", "content://private/data", assets.origin + "/../index.html", assets.origin + "/index.html?x=1", assets.origin + "/app.js"})
            check(assets.response("GET", Uri.parse(url)).getStatusCode() == 403, "Preview allowed an external, file, content or script resource");
        check(assets.response("POST", Uri.parse(assets.origin + "/index.html")).getStatusCode() == 403, "Preview accepted a form submission");
        try { new SiteBundle(new JSONObject(body.toString()).put("files", new JSONObject().put("../index.html", "bad"))); throw new AssertionError("Arbitrary preview filename accepted"); }
        catch (java.io.IOException expected) { checks++; }
        String key = SiteBundle.save(instrumentation.getTargetContext(), body);
        Activity activity = instrumentation.startActivitySync(new Intent(instrumentation.getTargetContext(), SitePreviewActivity.class)
                .putExtra("bundle_key", key).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        instrumentation.waitForIdleSync();
        final WebView[] web = new WebView[1];
        instrumentation.runOnMainSync(() -> { web[0] = (WebView) findDescription(activity.getWindow().getDecorView(), "Website visual preview");
            check(web[0] != null && !web[0].getSettings().getJavaScriptEnabled(), "Phone preview enabled generated scripts");
            check(!web[0].getSettings().getAllowFileAccess() && !web[0].getSettings().getAllowContentAccess()
                    && web[0].getSettings().getBlockNetworkLoads(), "Phone preview lost file/content/network isolation");
        });
        long deadline = System.currentTimeMillis() + 10000; final String[] title = {""};
        while (System.currentTimeMillis() < deadline) { instrumentation.runOnMainSync(() -> title[0] = web[0].getTitle()); if ("Safe visual preview".equals(title[0])) break; Thread.sleep(100); }
        check("Safe visual preview".equals(title[0]), "Local visual preview did not load, or generated scripts executed");
        finishActivity(activity);
    }
    private void verifyUi(BridgeClient client, String id, JSONObject record, JSONObject request, JSONObject completed) throws Exception {
        OfflineStore cache = new OfflineStore(instrumentation.getTargetContext()); String chatDraft = cache.draft().optString("text");
        JSONObject drafts = new JSONObject().put(id, "Keep this revision draft");
        cache.saveSitesState(new JSONObject().put("title", "Keep website title").put("prompt", "Keep create draft").put("drafts", drafts)
                .put("selected_id", id).put("selected", record).put("selected_version", record.getString("current_version_id"))
                .put("gallery", client.request("GET", "/v1/sites", null).getJSONArray("sites")));
        Activity activity = instrumentation.startActivitySync(new Intent(instrumentation.getTargetContext(), MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        instrumentation.waitForIdleSync();
        instrumentation.runOnMainSync(() -> findDescription(activity.getWindow().getDecorView(), "More options: search chats, connect laptop and settings").performClick());
        AccessibilityNodeInfo menu = windowText("Sites · build a website"); check(menu != null, "Sites menu entry missing");
        menu.findAccessibilityNodeInfosByText("Sites · build a website").get(0).performAction(AccessibilityNodeInfo.ACTION_CLICK);
        check(windowText("Keep this revision draft") != null, "Saved per-project revision draft did not appear");
        instrumentation.runOnMainSync(() -> {
            View root = activity.getWindow().getDecorView(); check(findDescription(root, "Website version history") != null, "Version selector missing");
            check(find(root, "Preview") != null && find(root, "Save ZIP…") != null && find(root, "Restore selected version") != null, "Project preview/export/restore actions missing");
            find(root, "New site").performClick();
            check("Keep website title".contentEquals(((EditText) findDescription(activity.getWindow().getDecorView(), "Website title")).getText()), "Create title draft was replaced by project selection");
            ((EditText) findDescription(activity.getWindow().getDecorView(), "Describe your website")).setText("A new unsent website request");
            findDescription(activity.getWindow().getDecorView(), "Back to conversation").performClick();
        });
        JSONObject restored = new OfflineStore(instrumentation.getTargetContext()).sitesState();
        check("Keep this revision draft".equals(restored.getJSONObject("drafts").getString(id))
                && "A new unsent website request".equals(restored.getString("prompt")), "Leaving Sites lost create or revision drafts");
        check(chatDraft.equals(new OfflineStore(instrumentation.getTargetContext()).draft().optString("text")), "Sites changed an unsent chat draft");
        finishActivity(activity);
        int projectCount = client.request("GET", "/v1/sites", null).getJSONArray("sites").length();
        restored.put("pending", new JSONObject().put("path", "/v1/sites").put("body", request).put("kind", "create").put("site_id", ""));
        restored.remove("job"); cache = new OfflineStore(instrumentation.getTargetContext()); cache.saveSitesState(restored);
        Activity retryActivity = instrumentation.startActivitySync(new Intent(instrumentation.getTargetContext(), MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        instrumentation.waitForIdleSync(); Thread.sleep(1000);
        check(new OfflineStore(instrumentation.getTargetContext()).sitesState().optJSONObject("pending") != null,
                "Restart automatically sent an unconfirmed website request");
        instrumentation.runOnMainSync(() -> {
            check(!findDescription(retryActivity.getWindow().getDecorView(), "Send message").isEnabled(), "Chat ignored the pending Sites task");
            findDescription(retryActivity.getWindow().getDecorView(), "More options: search chats, connect laptop and settings").performClick();
        });
        AccessibilityNodeInfo retryMenu = windowText("Sites · build a website");
        retryMenu.findAccessibilityNodeInfosByText("Sites · build a website").get(0).performAction(AccessibilityNodeInfo.ACTION_CLICK);
        AccessibilityNodeInfo retryWindow = windowText("Retry safely"); check(retryWindow != null, "Unconfirmed website request lost its safe retry action");
        clickEnabledText("Retry safely");
        long deadline = System.currentTimeMillis() + 10000; JSONObject retried;
        do { Thread.sleep(100); retried = new OfflineStore(instrumentation.getTargetContext()).sitesState(); }
        while (retried.optJSONObject("pending") != null && System.currentTimeMillis() < deadline);
        check(retried.optJSONObject("pending") == null && completed.getString("id").equals(retried.getJSONObject("job").getString("id")),
                "Safe retry failed to recover the original accepted job: pending=" + (retried.optJSONObject("pending") != null)
                        + ", recovered=" + (retried.optJSONObject("job") == null ? "missing" : retried.optJSONObject("job").optString("id")));
        check("A new unsent website request".equals(retried.optString("prompt")), "Recovering an earlier request replaced a later website draft");
        check(projectCount == client.request("GET", "/v1/sites", null).getJSONArray("sites").length(), "Safe retry created an additional website project");
        finishActivity(retryActivity);
    }
    private AccessibilityNodeInfo windowText(String text) throws Exception {
        long deadline = System.currentTimeMillis() + 10000;
        while (System.currentTimeMillis() < deadline) { AccessibilityNodeInfo root = instrumentation.getUiAutomation().getRootInActiveWindow(); if (root != null && !root.findAccessibilityNodeInfosByText(text).isEmpty()) return root; Thread.sleep(100); }
        return null;
    }
    private void verifyRecoveryState(String id, JSONObject record) throws Exception {
        StringBuilder full = new StringBuilder(); for (int index = 0; index < 100; index++) full.append("Keep the complete website request, including examples. ");
        String prompt = full.toString(), jobId = UUID.randomUUID().toString();
        JSONObject accepted = new JSONObject().put("site_id", id).put("job_id", jobId).put("kind", "create")
                .put("body", new JSONObject().put("title", "Recovery test").put("prompt", prompt).put("request_id", UUID.randomUUID().toString()));
        JSONObject failed = new JSONObject().put("id", jobId).put("site_id", id).put("state", "failed").put("events", new JSONArray());
        JSONObject state = new JSONObject().put("selected_id", id).put("selected", record).put("selected_version", record.getString("current_version_id"))
                .put("title", "Saved title").put("prompt", "A later new-site draft").put("drafts", new JSONObject()).put("job", failed).put("accepted", accepted);
        OfflineStore cache = new OfflineStore(instrumentation.getTargetContext()); cache.saveSitesState(state);
        Activity activity = instrumentation.startActivitySync(new Intent(instrumentation.getTargetContext(), MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        instrumentation.waitForIdleSync(); openSites(activity);
        instrumentation.runOnMainSync(() -> {
            check(prompt.contentEquals(((EditText) findDescription(activity.getWindow().getDecorView(), "Describe changes")).getText()), "Failed accepted build lost its full request on restart");
            findDescription(activity.getWindow().getDecorView(), "Back to conversation").performClick();
        });
        JSONObject saved = new OfflineStore(instrumentation.getTargetContext()).sitesState();
        check(prompt.equals(saved.getJSONObject("drafts").getString(id)) && "A later new-site draft".equals(saved.getString("prompt")), "Request recovery lost a later create draft");
        finishActivity(activity);
        state.put("drafts", new JSONObject().put(id, "A later revision draft")).put("accepted", accepted).put("job", failed);
        cache = new OfflineStore(instrumentation.getTargetContext()); cache.saveSitesState(state);
        Activity later = instrumentation.startActivitySync(new Intent(instrumentation.getTargetContext(), MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        instrumentation.waitForIdleSync(); openSites(later);
        instrumentation.runOnMainSync(() -> {
            check("A later revision draft".contentEquals(((EditText) findDescription(later.getWindow().getDecorView(), "Describe changes")).getText()), "Recovery overwrote a later revision draft");
            View recover = find(later.getWindow().getDecorView(), "Recover build request"); check(recover != null, "An earlier request had no recovery action beside a later draft"); recover.performClick();
        });
        check(windowText("Earlier build request") != null, "Earlier build request could not be reviewed");
        clickEnabledText("Close"); finishActivity(later);
        JSONObject saving = new JSONObject(failed.toString()).put("persistence_pending", true).put("storage_warning", "Laptop storage needs attention.");
        state.put("job", saving); cache = new OfflineStore(instrumentation.getTargetContext()); cache.saveSitesState(state);
        Activity pendingSave = instrumentation.startActivitySync(new Intent(instrumentation.getTargetContext(), MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        instrumentation.waitForIdleSync();
        instrumentation.runOnMainSync(() -> check(!findDescription(pendingSave.getWindow().getDecorView(), "Send message").isEnabled(), "Chat started while a Sites terminal result was not durable"));
        openSites(pendingSave);
        instrumentation.runOnMainSync(() -> {
            View root = pendingSave.getWindow().getDecorView();
            check(SitesScreen.needsProgress(saving) && find(root, "Check progress") != null, "Pending terminal save stopped exposing progress recovery");
            check(find(root, "Stop") == null && find(root, "Laptop storage needs attention.") != null, "Terminal save warning or Stop visibility was misleading");
        });
        finishActivity(pendingSave);
        state.remove("job"); state.remove("accepted"); cache = new OfflineStore(instrumentation.getTargetContext()); cache.saveSitesState(state);
    }
    private void verifyAcceptedRestart(BridgeClient client) throws Exception {
        int before = client.request("GET", "/v1/sites", null).getJSONArray("sites").length();
        StringBuilder request = new StringBuilder("OWNER_FIXTURE_ACCEPTED_FAILURE ");
        for (int index = 0; index < 80; index++) request.append("Keep this complete request across acceptance and reconnection. ");
        String prompt = request.toString().trim();
        OfflineStore cache = new OfflineStore(instrumentation.getTargetContext());
        cache.saveSitesState(new JSONObject().put("title", "Accepted request recovery").put("prompt", prompt).put("drafts", new JSONObject()));
        Activity first = instrumentation.startActivitySync(new Intent(instrumentation.getTargetContext(), MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        instrumentation.waitForIdleSync(); openSites(first);
        clickEnabledText("Build website");
        long deadline = System.currentTimeMillis() + 10000; JSONObject accepted;
        do { Thread.sleep(100); accepted = new OfflineStore(instrumentation.getTargetContext()).sitesState(); }
        while (accepted.optJSONObject("accepted") == null && System.currentTimeMillis() < deadline);
        check(accepted.optJSONObject("accepted") != null && prompt.equals(accepted.getJSONObject("accepted").getJSONObject("body").getString("prompt")),
                "Accepted website request was not retained in encrypted storage");
        String jobId = accepted.getJSONObject("job").getString("id"), siteId = accepted.getJSONObject("job").getString("site_id");
        finishActivity(first);
        Activity reconnected = instrumentation.startActivitySync(new Intent(instrumentation.getTargetContext(), MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        instrumentation.waitForIdleSync(); openSites(reconnected);
        deadline = System.currentTimeMillis() + 20000; JSONObject recovered;
        do { Thread.sleep(100); recovered = new OfflineStore(instrumentation.getTargetContext()).sitesState(); }
        while ((recovered.optJSONObject("job") == null || !"failed".equals(recovered.getJSONObject("job").optString("state"))) && System.currentTimeMillis() < deadline);
        check(jobId.equals(recovered.getJSONObject("job").getString("id")) && "failed".equals(recovered.getJSONObject("job").getString("state")),
                "Reopening did not reconnect to the same accepted website task");
        check(prompt.equals(recovered.getJSONObject("drafts").getString(siteId)), "Failed reconnected task lost the full accepted request");
        check(client.request("GET", "/v1/sites", null).getJSONArray("sites").length() == before + 1, "Reconnection submitted an additional website project");
        finishActivity(reconnected);
    }
    private void openSites(Activity activity) throws Exception {
        instrumentation.runOnMainSync(() -> findDescription(activity.getWindow().getDecorView(), "More options: search chats, connect laptop and settings").performClick());
        check(windowText("Sites · build a website") != null, "Sites navigation was unavailable during recovery");
        clickEnabledText("Sites · build a website");
        check(windowText("Your websites") != null, "Website project view did not open during recovery");
    }
    private void finishActivity(Activity activity) throws Exception {
        instrumentation.runOnMainSync(activity::finish); instrumentation.waitForIdleSync();
        long deadline = System.currentTimeMillis() + 10000;
        while (!activity.isDestroyed() && System.currentTimeMillis() < deadline) Thread.sleep(50);
        check(activity.isDestroyed(), "Review activity did not finish before the next isolated recovery state was written");
    }
    private void clickEnabledText(String text) throws Exception {
        long deadline = System.currentTimeMillis() + 10000;
        while (System.currentTimeMillis() < deadline) {
            AccessibilityNodeInfo root = instrumentation.getUiAutomation().getRootInActiveWindow();
            if (root != null) for (AccessibilityNodeInfo node : root.findAccessibilityNodeInfosByText(text)) {
                if (node.isEnabled() && node.isClickable() && node.performAction(AccessibilityNodeInfo.ACTION_CLICK)) { checks++; return; }
            }
            Thread.sleep(100);
        }
        throw new AssertionError("The enabled action was unavailable: " + text);
    }
    private View findDescription(View root, String text) { if (text.contentEquals(root.getContentDescription() == null ? "" : root.getContentDescription())) return root; if (root instanceof ViewGroup) for (int index = 0; index < ((ViewGroup) root).getChildCount(); index++) { View found = findDescription(((ViewGroup) root).getChildAt(index), text); if (found != null) return found; } return null; }
    private View find(View root, String text) { if (root instanceof TextView && text.contentEquals(((TextView) root).getText())) return root; if (root instanceof ViewGroup) for (int index = 0; index < ((ViewGroup) root).getChildCount(); index++) { View found = find(((ViewGroup) root).getChildAt(index), text); if (found != null) return found; } return null; }
}
