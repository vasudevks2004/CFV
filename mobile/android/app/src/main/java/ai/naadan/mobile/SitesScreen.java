package ai.naadan.mobile;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.res.ColorStateList;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Handler;
import android.os.Looper;
import android.text.Editable;
import android.text.InputFilter;
import android.text.TextWatcher;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.IOException;
import java.util.UUID;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.ScheduledFuture;
import java.util.concurrent.TimeUnit;

/** Phone website projects, drafts and real laptop job events. Generated code is never an app command. */
final class SitesScreen implements AutoCloseable {
    interface Host {
        Activity activity(); BridgeClient client(); String identity(); boolean canStart(); void jobChanged();
        int background(); int panel(); int ink(); int muted(); int line();
    }
    private final Host host;
    private final OfflineStore offline;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ScheduledExecutorService worker = Executors.newSingleThreadScheduledExecutor();
    private final Runnable deferredSave = this::save;
    private ScheduledFuture<?> polling;
    private LinearLayout root;
    private JSONObject state, revisionDrafts, job, pending, accepted;
    private JSONArray gallery;
    private JSONObject selected;
    private String selectedId, selectedVersion, titleDraft, createDraft, notice = "";
    private boolean visible, foreground, loading, closed;
    private long requestSerial;
    private int storagePolls;
    private BridgeClient requestClient;
    private interface Success { void accept(JSONObject result) throws Exception; }
    SitesScreen(Host host, OfflineStore offline) {
        this.host = host; this.offline = offline;
        state = offline == null ? new JSONObject() : offline.sitesState();
        revisionDrafts = state.optJSONObject("drafts"); if (revisionDrafts == null) revisionDrafts = new JSONObject();
        gallery = state.optJSONArray("gallery"); if (gallery == null) gallery = new JSONArray();
        selected = state.optJSONObject("selected"); selectedId = state.optString("selected_id", "");
        selectedVersion = state.optString("selected_version", ""); titleDraft = state.optString("title", ""); createDraft = state.optString("prompt", "");
        job = state.optJSONObject("job"); pending = state.optJSONObject("pending"); accepted = state.optJSONObject("accepted");
        if (!SiteBundle.uuid(selectedId)) { selectedId = ""; selected = null; selectedVersion = ""; }
        if (job != null && !SiteBundle.uuid(job.optString("id"))) job = null;
        resolveAccepted();
    }
    static boolean needsProgress(JSONObject job) { return job != null && ("working".equals(job.optString("state")) || job.optBoolean("persistence_pending")); }
    boolean isBusy() { return pending != null || needsProgress(job); }
    boolean hasDrafts() {
        if (!titleDraft.trim().isEmpty() || !createDraft.trim().isEmpty()) return true;
        for (java.util.Iterator<String> keys = revisionDrafts.keys(); keys.hasNext();) {
            if (!revisionDrafts.optString(keys.next()).trim().isEmpty()) return true;
        }
        return false;
    }
    String activeLabel() { return pending != null ? "Sites delivery unconfirmed · open Sites"
            : job != null && job.optBoolean("persistence_pending") ? "Sites is saving on your laptop · open Sites" : "Website task running · open Sites"; }
    View show() {
        if (loading && requestClient != host.client()) { loading = false; requestSerial++; }
        visible = true; foreground = true; root = column(); root.setPadding(dp(12), 0, dp(12), dp(8)); render();
        if (host.client() != null) refresh(); else { notice = "Connect your laptop to build or refresh websites. Your drafts stay on this phone."; render(); }
        resume(); return root;
    }
    void hide() { visible = false; main.removeCallbacks(deferredSave); save(); }
    void pause() { foreground = false; if (polling != null) polling.cancel(false); main.removeCallbacks(deferredSave); save(); }
    void resume() { foreground = true; storagePolls = 0; if (needsProgress(job)) schedulePoll(0); }
    private void saveSoon() { main.removeCallbacks(deferredSave); main.postDelayed(deferredSave, 350); }
    private boolean save() {
        if (offline == null || closed) return false;
        try {
            JSONObject value = new JSONObject().put("title", titleDraft).put("prompt", createDraft).put("drafts", revisionDrafts)
                    .put("selected_id", selectedId).put("selected_version", selectedVersion).put("gallery", gallery);
            if (selected != null) value.put("selected", selected);
            if (job != null) value.put("job", job);
            if (pending != null) value.put("pending", pending);
            if (accepted != null) value.put("accepted", accepted);
            offline.saveSitesState(value); return true;
        } catch (Exception error) { notice = "Website drafts could not be saved on this phone. Keep the app installed."; return false; }
    }
    private void request(String method, String path, JSONObject body, Success success) {
        BridgeClient client = host.client();
        if (client == null) { notice = "Connect your laptop to continue. Your draft is kept."; render(); return; }
        requestClient = client; loading = true; render(); long serial = ++requestSerial;
        worker.execute(() -> {
            try { JSONObject result = client.request(method, path, body); main.post(() -> {
                if (closed || client != host.client() || serial != requestSerial) return;
                loading = false;
                try { success.accept(result); save(); }
                catch (Exception error) { notice = error.getMessage() == null ? "The laptop returned an invalid website response." : error.getMessage(); }
                render(); host.jobChanged();
            }); } catch (IOException error) { main.post(() -> {
                if (closed || client != host.client() || serial != requestSerial) return;
                loading = false; notice = error.getMessage();
                if (pending != null && "POST".equals(method) && path.equals(pending.optString("path"))
                        && error instanceof BridgeClient.ApiException) {
                    int status = ((BridgeClient.ApiException) error).status;
                    if (status >= 400 && status < 500 && status != 408 && status != 429) {
                        pending = null; notice = "Request not accepted. " + notice + " Your draft is kept."; save();
                    }
                }
                render(); host.jobChanged();
            }); }
        });
    }
    private void refresh() {
        if (loading) return;
        request("GET", "/v1/sites", null, result -> {
            JSONArray rows = result.optJSONArray("sites"); if (rows == null) throw new IOException("The website list could not be read.");
            gallery = new JSONArray();
            for (int index = 0; index < rows.length() && index < 50; index++) {
                JSONObject site = rows.optJSONObject(index);
                if (site != null && SiteBundle.uuid(site.optString("id"))) gallery.put(site);
            }
            notice = gallery.length() == 0 ? "Describe a website to create your first project." : "Website projects loaded from your laptop.";
            if (SiteBundle.uuid(selectedId)) main.post(() -> loadSite(selectedId));
        });
    }
    private void loadSite(String id) {
        if (!SiteBundle.uuid(id) || loading) return;
        request("GET", "/v1/sites/" + id, null, result -> {
            if (!id.equals(selectedId)) return;
            JSONObject record = result.optJSONObject("site");
            if (record == null || !id.equals(record.optString("id"))) throw new IOException("The website project could not be read.");
            selected = record; selectedId = id;
            if (!hasVersion(selectedVersion)) selectedVersion = record.optString("current_version_id", "");
            notice = "";
        });
    }
    private boolean hasVersion(String id) {
        JSONArray versions = selected == null ? null : selected.optJSONArray("versions");
        if (versions != null) for (int index = 0; index < versions.length(); index++)
            if (versions.optJSONObject(index) != null && id.equals(versions.optJSONObject(index).optString("id"))) return true;
        return false;
    }
    private String versionPath(String suffix) {
        if (!SiteBundle.uuid(selectedId)) return "";
        return "/v1/sites/" + selectedId + (SiteBundle.uuid(selectedVersion) ? "/versions/" + selectedVersion : "") + "/" + suffix;
    }
    private void submit(boolean create) {
        if (loading || isBusy() || !host.canStart()) { notice = "Finish or stop the current Chat, Work or Sites task first."; render(); return; }
        String prompt = create ? createDraft.trim() : revisionDrafts.optString(selectedId).trim();
        if (prompt.isEmpty() || prompt.length() > 8000 || create && titleDraft.trim().isEmpty()) {
            notice = create ? "Add a title and describe the website you want." : "Describe the changes you want."; render(); return;
        }
        try {
            JSONObject body = new JSONObject().put("prompt", prompt).put("request_id", UUID.randomUUID().toString());
            if (create) body.put("title", titleDraft.trim());
            pending = new JSONObject().put("path", create ? "/v1/sites" : "/v1/sites/" + selectedId + "/revisions")
                    .put("body", body).put("kind", create ? "create" : "revise").put("site_id", selectedId);
            if (!save()) { pending = null; render(); return; }
            sendPending(); host.jobChanged();
        } catch (Exception error) { notice = "This website request could not be prepared."; render(); }
    }
    private void sendPending() {
        if (pending == null || loading) return;
        JSONObject sent = pending;
        request("POST", sent.optString("path"), sent.optJSONObject("body"), result -> {
            JSONObject accepted = result.optJSONObject("job");
            if (accepted == null || !SiteBundle.uuid(accepted.optString("id")) || !SiteBundle.uuid(accepted.optString("site_id")))
                throw new IOException("The laptop did not confirm this website task. Retry safely using the same request.");
            job = accepted;
            this.accepted = new JSONObject(sent.toString()).put("site_id", accepted.getString("site_id")).put("job_id", accepted.getString("id"));
            pending = null; storagePolls = 0;
            String prompt = sent.getJSONObject("body").optString("prompt");
            if ("create".equals(sent.optString("kind"))) {
                if (createDraft.trim().equals(prompt)) createDraft = "";
                selectedId = accepted.getString("site_id"); selected = null; selectedVersion = "";
            } else if (revisionDrafts.optString(sent.optString("site_id")).trim().equals(prompt)) revisionDrafts.remove(sent.optString("site_id"));
            notice = "Website task accepted on your laptop.";
            resolveAccepted();
            if (needsProgress(job)) schedulePoll(100);
            else main.post(this::refresh);
        });
    }
    private void resolveAccepted() {
        if (accepted == null || job == null || !job.optString("id").equals(accepted.optString("job_id")) || needsProgress(job)) return;
        if ("finished".equals(job.optString("state"))) { accepted = null; return; }
        if (!"failed".equals(job.optString("state")) && !"stopped".equals(job.optString("state"))) return;
        String id = accepted.optString("site_id"), prompt = accepted.optJSONObject("body") == null ? "" : accepted.optJSONObject("body").optString("prompt");
        if (!SiteBundle.uuid(id) || prompt.isEmpty()) return;
        String draft = revisionDrafts.optString(id);
        if (draft.trim().isEmpty() || draft.equals(prompt)) {
            try { revisionDrafts.put(id, prompt); accepted = null; notice = "The full build request is kept under Describe changes. Review it before trying again."; }
            catch (Exception error) { notice = "The earlier build request is still available through Recover build request."; }
        }
    }
    private void recoverRequest() {
        if (accepted == null || accepted.optJSONObject("body") == null) return;
        String prompt = accepted.optJSONObject("body").optString("prompt");
        new AlertDialog.Builder(host.activity()).setTitle("Earlier build request")
                .setMessage(prompt + "\n\nYour current revision draft will stay unchanged.")
                .setNegativeButton("Close", null).setPositiveButton("Copy request", (dialog, which) -> {
                    android.content.ClipboardManager clipboard = (android.content.ClipboardManager) host.activity().getSystemService(android.content.Context.CLIPBOARD_SERVICE);
                    clipboard.setPrimaryClip(android.content.ClipData.newPlainText("Website build request", prompt));
                }).show();
    }
    private void schedulePoll(long delay) {
        if (closed || !foreground || !needsProgress(job)) return;
        if (polling != null) polling.cancel(false);
        final String id = job.optString("id"); final BridgeClient client = host.client(); if (client == null) return;
        polling = worker.schedule(() -> {
            try { JSONObject result = client.request("GET", "/v1/site-jobs/" + id, null); main.post(() -> {
                if (closed || client != host.client() || job == null || !id.equals(job.optString("id"))) return;
                JSONObject update = result.optJSONObject("job");
                if (update == null || !id.equals(update.optString("id"))) { notice = "Website progress could not be read. Check progress again."; render(); return; }
                job = update; notice = ""; resolveAccepted(); save(); render(); host.jobChanged();
                if (needsProgress(job)) {
                    if ("working".equals(job.optString("state"))) storagePolls = 0;
                    else storagePolls++;
                    if (storagePolls < 60) schedulePoll(1000);
                    else { notice = "Laptop storage still needs attention. Choose Check progress after fixing it on the laptop."; render(); }
                }
                else {
                    if (selectedId.equals(job.optString("site_id")) && SiteBundle.uuid(job.optString("version_id"))) selectedVersion = job.optString("version_id");
                    if (foreground) refresh();
                }
            }); } catch (IOException error) { main.post(() -> {
                if (closed || client != host.client()) return;
                notice = error instanceof BridgeClient.ApiException || error instanceof BridgeClient.IdentityException
                        ? error.getMessage() : "Connection interrupted. The laptop task may still be running. Check progress to reconnect.";
                render();
            }); }
        }, delay, TimeUnit.MILLISECONDS);
    }
    private void stop() {
        if (job == null || !SiteBundle.uuid(job.optString("id")) || loading) return;
        request("POST", "/v1/site-jobs/" + job.optString("id") + "/cancel", new JSONObject(), result -> {
            JSONObject update = result.optJSONObject("job"); if (update != null) job = update;
            notice = "Stop requested. The task state below comes from your laptop."; schedulePoll(200);
        });
    }
    private void preview() {
        String path = versionPath("bundle"); if (path.isEmpty() || loading) return;
        request("GET", path, null, result -> {
            String key = SiteBundle.save(host.activity(), result);
            host.activity().startActivity(new Intent(host.activity(), SitePreviewActivity.class).putExtra("bundle_key", key));
        });
    }
    private void export() {
        String path = versionPath("export"); if (path.isEmpty() || loading) return;
        request("GET", path, null, result -> {
            String key = SiteExportActivity.prepare(host.activity(), result);
            host.activity().startActivity(new Intent(host.activity(), SiteExportActivity.class)
                    .putExtra("export_key", key).putExtra("filename", result.optString("filename", "naadan-website.zip")));
        });
    }
    private void restore() {
        if (loading || isBusy() || !host.canStart() || !SiteBundle.uuid(selectedVersion)) return;
        final String site = selectedId, version = selectedVersion;
        new AlertDialog.Builder(host.activity()).setTitle("Restore this version?")
                .setMessage("Make this saved version current. Other saved versions and your revision draft stay available.")
                .setNegativeButton("Keep current", null).setPositiveButton("Restore", (dialog, which) -> {
                    try { request("POST", "/v1/sites/" + site + "/restore", new JSONObject().put("version_id", version), result -> {
                        JSONObject record = result.optJSONObject("site"); if (record == null) throw new IOException("The restore was not confirmed.");
                        if (site.equals(selectedId)) { selected = record; selectedVersion = record.optString("current_version_id", ""); }
                        notice = "Saved version restored on your laptop.";
                    }); } catch (Exception error) { notice = "The restore request could not be prepared."; render(); }
                }).show();
    }
    private void render() {
        if (!visible || root == null || closed) return;
        root.removeAllViews();
        LinearLayout toolbar = row(); toolbar.addView(action("New site", () -> { selectedId = ""; selected = null; selectedVersion = ""; save(); render(); }), new LinearLayout.LayoutParams(0, dp(48), 1));
        toolbar.addView(action("Refresh", this::refresh), new LinearLayout.LayoutParams(0, dp(48), 1)); root.addView(toolbar);
        ScrollView scroll = new ScrollView(host.activity()); LinearLayout body = column(); scroll.addView(body); root.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
        body.addView(label("Build websites on your laptop. Review versions here and save a ZIP when ready.", 12, host.muted()));
        if (!notice.isEmpty()) { TextView note = label(notice, 12, host.muted()); note.setPadding(0, dp(6), 0, dp(6)); body.addView(note); }
        if (pending != null) {
            body.addView(label("Delivery is unconfirmed. Retrying checks the same request; it does not start a second website task.", 13, host.ink()));
            Button retry = action("Retry safely", this::sendPending); retry.setEnabled(!loading); body.addView(retry);
        }
        if (job != null) {
            LinearLayout progress = card(); progress.addView(label("Website task · " + (job.optBoolean("persistence_pending") ? "saving" : job.optString("state", "unknown")), 15, host.ink()));
            String message = job.optString("message"); if (!message.isEmpty()) progress.addView(label(message, 13, host.ink()));
            JSONArray events = job.optJSONArray("events");
            if (events != null) for (int index = Math.max(0, events.length() - 8); index < events.length(); index++) {
                JSONObject event = events.optJSONObject(index);
                if (event != null) {
                    String text = "preview".equals(event.optString("kind")) ? "Local preview ready on the laptop." : event.optString("text");
                    progress.addView(label(text + " · " + event.optString("state"), 12, host.muted()));
                }
            }
            String error = job.opt("error") instanceof String ? job.optString("error") : "";
            if (!error.isEmpty()) progress.addView(label(error, 13, host.ink()));
            if (!job.optString("storage_warning").isEmpty()) progress.addView(label(job.optString("storage_warning"), 13, host.ink()));
            if (needsProgress(job)) {
                LinearLayout controls = row(); controls.addView(action("Check progress", () -> { storagePolls = 0; schedulePoll(0); }), new LinearLayout.LayoutParams(0, dp(48), 1));
                if ("working".equals(job.optString("state"))) controls.addView(action("Stop", this::stop), new LinearLayout.LayoutParams(0, dp(48), 1));
                progress.addView(controls);
            }
            if (accepted != null && !needsProgress(job) && ("failed".equals(job.optString("state")) || "stopped".equals(job.optString("state"))))
                progress.addView(action("Recover build request", this::recoverRequest));
            body.addView(progress);
        }
        if (selectedId.isEmpty()) renderCreate(body); else renderProject(body);
        TextView projects = label("Your websites", 16, host.ink()); projects.setTypeface(null, Typeface.BOLD); projects.setPadding(0, dp(12), 0, dp(4)); body.addView(projects);
        for (int index = 0; index < gallery.length(); index++) {
            JSONObject site = gallery.optJSONObject(index); if (site == null) continue;
            final String id = site.optString("id");
            Button item = action(site.optString("title", "Website") + " · " + site.optString("status", "saved"), () -> {
                selectedId = id; selected = null; selectedVersion = ""; save(); render(); loadSite(id);
            }); item.setEnabled(!loading); body.addView(item);
        }
    }
    private void renderCreate(LinearLayout body) {
        TextView title = label("Create a website", 18, host.ink()); title.setTypeface(null, Typeface.BOLD); body.addView(title);
        body.addView(editor("Website title", titleDraft, false, 80, value -> titleDraft = value));
        body.addView(editor("Describe your website", createDraft, true, 8000, value -> createDraft = value));
        Button create = action("Build website", () -> submit(true)); create.setEnabled(!loading && !isBusy() && host.canStart()); body.addView(create);
        if (!host.canStart()) body.addView(label("Finish or stop your Chat or Work task before building a website.", 12, host.muted()));
    }
    private void renderProject(LinearLayout body) {
        if (selected == null) { body.addView(label("Select Refresh to load this project from your laptop.", 13, host.muted())); return; }
        TextView title = label(selected.optString("title", "Website"), 18, host.ink()); title.setTypeface(null, Typeface.BOLD); body.addView(title);
        if (!selected.optString("description").isEmpty()) body.addView(label(selected.optString("description"), 13, host.muted()));
        if (selected.optJSONObject("last_attempt") != null) body.addView(action("Latest build checks", this::showChecks));
        JSONArray versions = selected.optJSONArray("versions");
        if (versions != null && versions.length() > 0) {
            java.util.ArrayList<String> labels = new java.util.ArrayList<>(), ids = new java.util.ArrayList<>(); int selectedIndex = 0;
            for (int index = 0; index < versions.length(); index++) {
                JSONObject version = versions.optJSONObject(index); if (version == null || !SiteBundle.uuid(version.optString("id"))) continue;
                String id = version.optString("id"); if (id.equals(selectedVersion)) selectedIndex = ids.size(); ids.add(id);
                labels.add((id.equals(selected.optString("current_version_id")) ? "Current · " : "Saved · ")
                        + version.optString("created_at", "version") + " · " + version.optString("summary", "Website version"));
            }
            if (!ids.isEmpty()) {
                Spinner history = new Spinner(host.activity()); history.setContentDescription("Website version history");
                ArrayAdapter<String> adapter = new ArrayAdapter<String>(host.activity(), android.R.layout.simple_spinner_item, labels) {
                    @Override public View getView(int index, View old, ViewGroup parent) { TextView text = (TextView) super.getView(index, old, parent); text.setTextColor(host.ink()); text.setSingleLine(false); text.setTextSize(12); return text; }
                    @Override public View getDropDownView(int index, View old, ViewGroup parent) { TextView text = (TextView) super.getDropDownView(index, old, parent); text.setTextColor(host.ink()); text.setBackgroundColor(host.panel()); text.setMinHeight(dp(48)); text.setTextSize(12); return text; }
                }; adapter.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item); history.setAdapter(adapter);
                history.setBackgroundTintList(ColorStateList.valueOf(host.muted())); history.setSelection(selectedIndex);
                history.setOnItemSelectedListener(new android.widget.AdapterView.OnItemSelectedListener() {
                    @Override public void onItemSelected(android.widget.AdapterView<?> parent, View view, int position, long row) { selectedVersion = ids.get(position); saveSoon(); }
                    @Override public void onNothingSelected(android.widget.AdapterView<?> parent) { }
                }); body.addView(history, new LinearLayout.LayoutParams(-1, dp(64)));
                LinearLayout controls = row(); controls.addView(action("Preview", this::preview), new LinearLayout.LayoutParams(0, dp(48), 1));
                controls.addView(action("Save ZIP…", this::export), new LinearLayout.LayoutParams(0, dp(48), 1)); body.addView(controls);
                Button restore = action("Restore selected version", this::restore); restore.setEnabled(!loading && !isBusy() && host.canStart()); body.addView(restore);
                body.addView(label("Phone preview is visual only. Test interactions on your laptop.", 12, host.muted()));
            }
        }
        body.addView(editor("Describe changes", revisionDrafts.optString(selectedId), true, 8000, value -> {
            try { revisionDrafts.put(selectedId, value); } catch (Exception ignored) { }
        }));
        Button revise = action("Revise website", () -> submit(false)); revise.setEnabled(!loading && !isBusy() && host.canStart()); body.addView(revise);
    }
    private void showChecks() {
        JSONObject attempt = selected == null ? null : selected.optJSONObject("last_attempt");
        JSONObject report = attempt == null ? null : attempt.optJSONObject("checks");
        StringBuilder details = new StringBuilder("Latest build: ").append(attempt == null ? "unavailable" : attempt.optString("status", "unknown"));
        if (report != null) {
            JSONObject results = report.optJSONObject("checks");
            if (results != null) {
                java.util.Iterator<String> names = results.keys(); int count = 0;
                while (names.hasNext() && count++ < 16) { String name = names.next(); details.append("\n").append(name.replace('_', ' ')).append(": ").append(results.optBoolean(name) ? "passed" : "needs attention"); }
            }
            JSONArray errors = report.optJSONArray("errors");
            if (errors != null) for (int index = 0; index < Math.min(errors.length(), 8); index++) {
                String text = errors.optString(index); details.append("\n\n").append(text.substring(0, Math.min(text.length(), 500)));
            }
        }
        if (attempt != null && !attempt.optString("error").isEmpty()) details.append("\n\n").append(attempt.optString("error"));
        if (report == null) details.append("\nNo completed check results are available yet.");
        new AlertDialog.Builder(host.activity()).setTitle("Latest build checks").setMessage(details.toString()).setPositiveButton("Close", null).show();
    }
    private interface Edit { void update(String value); }
    private EditText editor(String hint, String value, boolean multiline, int limit, Edit edit) {
        EditText field = new EditText(host.activity()); field.setTextColor(host.ink()); field.setHintTextColor(host.muted());
        field.setHint(hint); field.setContentDescription(hint); field.setTextSize(14); field.setMinHeight(dp(48)); field.setFilters(new InputFilter[]{new InputFilter.LengthFilter(limit)});
        field.setInputType(android.text.InputType.TYPE_CLASS_TEXT | (multiline ? android.text.InputType.TYPE_TEXT_FLAG_MULTI_LINE : android.text.InputType.TYPE_TEXT_FLAG_CAP_SENTENCES));
        field.setMinLines(multiline ? 3 : 1); field.setMaxLines(multiline ? 6 : 1); field.setText(value);
        field.setEnabled(!isBusy() && !loading);
        field.addTextChangedListener(new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence text, int start, int count, int after) { }
            @Override public void onTextChanged(CharSequence text, int start, int before, int count) { edit.update(text.toString()); saveSoon(); }
            @Override public void afterTextChanged(Editable text) { }
        }); return field;
    }
    private LinearLayout column() { LinearLayout view = new LinearLayout(host.activity()); view.setOrientation(LinearLayout.VERTICAL); return view; }
    private LinearLayout row() { LinearLayout view = new LinearLayout(host.activity()); view.setOrientation(LinearLayout.HORIZONTAL); view.setGravity(android.view.Gravity.CENTER_VERTICAL); return view; }
    private LinearLayout card() { LinearLayout view = column(); view.setPadding(dp(10), dp(8), dp(10), dp(8)); GradientDrawable bg = new GradientDrawable(); bg.setColor(host.panel()); bg.setCornerRadius(dp(12)); bg.setStroke(dp(1), host.line()); view.setBackground(bg); return view; }
    private TextView label(String text, int size, int color) { TextView view = new TextView(host.activity()); view.setText(text); view.setTextSize(size); view.setTextColor(color); return view; }
    private Button action(String text, Runnable callback) { Button view = new Button(host.activity()); view.setText(text); view.setAllCaps(false); view.setTextSize(13); view.setTextColor(host.ink()); view.setBackgroundTintList(ColorStateList.valueOf(host.panel())); view.setMinHeight(dp(48)); view.setOnClickListener(ignored -> callback.run()); return view; }
    private int dp(int value) { return Math.round(value * host.activity().getResources().getDisplayMetrics().density); }
    @Override public void close() { pause(); closed = true; main.removeCallbacksAndMessages(null); worker.shutdownNow(); }
}
