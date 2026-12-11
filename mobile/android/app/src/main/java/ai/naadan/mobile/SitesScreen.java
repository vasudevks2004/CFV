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
    String activeLabel() { return pending != null ? s(R.string.ui_sites_sites_delivery_unconfirmed_open_sites)
            : job != null && job.optBoolean("persistence_pending") ? s(R.string.ui_sites_sites_is_saving_on_your_laptop_open_sites) : s(R.string.ui_sites_website_task_running_open_sites); }
    View show() {
        if (loading && requestClient != host.client()) { loading = false; requestSerial++; }
        visible = true; foreground = true; root = column(); root.setPadding(dp(12), 0, dp(12), dp(8)); render();
        if (host.client() != null) refresh(); else { notice = s(R.string.ui_sites_connect_your_laptop_to_build_or_refresh_websites_your_drafts_stay); render(); }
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
        } catch (Exception error) { notice = s(R.string.ui_sites_website_drafts_could_not_be_saved_on_this_phone_keep_the_app_inst); return false; }
    }
    private void request(String method, String path, JSONObject body, Success success) {
        BridgeClient client = host.client();
        if (client == null) { notice = s(R.string.ui_sites_connect_your_laptop_to_continue_your_draft_is_kept); render(); return; }
        requestClient = client; loading = true; render(); long serial = ++requestSerial;
        worker.execute(() -> {
            try { JSONObject result = client.request(method, path, body); main.post(() -> {
                if (closed || client != host.client() || serial != requestSerial) return;
                loading = false;
                try { success.accept(result); save(); }
                catch (Exception error) { notice = error.getMessage() == null ? s(R.string.ui_sites_the_laptop_returned_an_invalid_website_response) : UiErrors.message(host.activity(), error); }
                render(); host.jobChanged();
            }); } catch (IOException error) { main.post(() -> {
                if (closed || client != host.client() || serial != requestSerial) return;
                loading = false; notice = UiErrors.message(host.activity(), error);
                if (pending != null && "POST".equals(method) && path.equals(pending.optString("path"))
                        && error instanceof BridgeClient.ApiException) {
                    int status = ((BridgeClient.ApiException) error).status;
                    if (status >= 400 && status < 500 && !BridgeRecovery.keepPendingRequest(status)) {
                        pending = null; notice = s(R.string.ui_sites_request_rejected_draft, notice); save();
                    }
                }
                render(); host.jobChanged();
            }); }
        });
    }
    private void refresh() {
        if (loading) return;
        request("GET", "/v1/sites", null, result -> {
            JSONArray rows = result.optJSONArray("sites"); if (rows == null) throw new IOException(s(R.string.ui_sites_the_website_list_could_not_be_read));
            gallery = new JSONArray();
            for (int index = 0; index < rows.length() && index < 50; index++) {
                JSONObject site = rows.optJSONObject(index);
                if (site != null && SiteBundle.uuid(site.optString("id"))) gallery.put(site);
            }
            notice = gallery.length() == 0 ? s(R.string.ui_sites_describe_a_website_to_create_your_first_project) : s(R.string.ui_sites_website_projects_loaded_from_your_laptop);
            if (SiteBundle.uuid(selectedId)) main.post(() -> loadSite(selectedId));
        });
    }
    private void loadSite(String id) {
        if (!SiteBundle.uuid(id) || loading) return;
        request("GET", "/v1/sites/" + id, null, result -> {
            if (!id.equals(selectedId)) return;
            JSONObject record = result.optJSONObject("site");
            if (record == null || !id.equals(record.optString("id"))) throw new IOException(s(R.string.ui_sites_the_website_project_could_not_be_read));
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
        if (loading || isBusy() || !host.canStart()) { notice = s(R.string.ui_sites_finish_or_stop_the_current_chat_work_or_sites_task_first); render(); return; }
        String prompt = create ? createDraft.trim() : revisionDrafts.optString(selectedId).trim();
        if (prompt.isEmpty() || prompt.length() > 8000 || create && titleDraft.trim().isEmpty()) {
            notice = create ? s(R.string.ui_sites_add_a_title_and_describe_the_website_you_want) : s(R.string.ui_sites_describe_the_changes_you_want); render(); return;
        }
        try {
            JSONObject body = new JSONObject().put("prompt", prompt).put("request_id", UUID.randomUUID().toString());
            if (create) body.put("title", titleDraft.trim());
            pending = new JSONObject().put("path", create ? "/v1/sites" : "/v1/sites/" + selectedId + "/revisions")
                    .put("body", body).put("kind", create ? "create" : "revise").put("site_id", selectedId);
            if (!save()) { pending = null; render(); return; }
            sendPending(); host.jobChanged();
        } catch (Exception error) { notice = s(R.string.ui_sites_this_website_request_could_not_be_prepared); render(); }
    }
    private void sendPending() {
        if (pending == null || loading) return;
        JSONObject sent = pending;
        request("POST", sent.optString("path"), sent.optJSONObject("body"), result -> {
            JSONObject accepted = result.optJSONObject("job");
            if (accepted == null || !SiteBundle.uuid(accepted.optString("id")) || !SiteBundle.uuid(accepted.optString("site_id")))
                throw new IOException(s(R.string.ui_sites_the_laptop_did_not_confirm_this_website_task_retry_safely_using_t));
            job = accepted;
            this.accepted = new JSONObject(sent.toString()).put("site_id", accepted.getString("site_id")).put("job_id", accepted.getString("id"));
            pending = null; storagePolls = 0;
            String prompt = sent.getJSONObject("body").optString("prompt");
            if ("create".equals(sent.optString("kind"))) {
                if (createDraft.trim().equals(prompt)) createDraft = "";
                selectedId = accepted.getString("site_id"); selected = null; selectedVersion = "";
            } else if (revisionDrafts.optString(sent.optString("site_id")).trim().equals(prompt)) revisionDrafts.remove(sent.optString("site_id"));
            notice = s(R.string.ui_sites_website_task_accepted_on_your_laptop);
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
            try { revisionDrafts.put(id, prompt); accepted = null; notice = s(R.string.ui_sites_the_full_build_request_is_kept_under_describe_changes_review_it_b); }
            catch (Exception error) { notice = s(R.string.ui_sites_the_earlier_build_request_is_still_available_through_recover_buil); }
        }
    }
    private void recoverRequest() {
        if (accepted == null || accepted.optJSONObject("body") == null) return;
        String prompt = accepted.optJSONObject("body").optString("prompt");
        new AlertDialog.Builder(host.activity()).setTitle(s(R.string.ui_sites_earlier_build_request))
                .setMessage(prompt + s(R.string.ui_sites_your_current_revision_draft_will_stay_unchanged))
                .setNegativeButton(s(R.string.ui_sites_close), null).setPositiveButton(s(R.string.ui_sites_copy_request), (dialog, which) -> {
                    android.content.ClipboardManager clipboard = (android.content.ClipboardManager) host.activity().getSystemService(android.content.Context.CLIPBOARD_SERVICE);
                    clipboard.setPrimaryClip(android.content.ClipData.newPlainText(s(R.string.ui_sites_website_build_request), prompt));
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
                if (update == null || !id.equals(update.optString("id"))) { notice = s(R.string.ui_sites_website_progress_could_not_be_read_check_progress_again); render(); return; }
                job = update; notice = ""; resolveAccepted(); save(); render(); host.jobChanged();
                if (needsProgress(job)) {
                    if ("working".equals(job.optString("state"))) storagePolls = 0;
                    else storagePolls++;
                    if (storagePolls < 60) schedulePoll(1000);
                    else { notice = s(R.string.ui_sites_laptop_storage_still_needs_attention_choose_check_progress_after); render(); }
                }
                else {
                    if (selectedId.equals(job.optString("site_id")) && SiteBundle.uuid(job.optString("version_id"))) selectedVersion = job.optString("version_id");
                    if (foreground) refresh();
                }
            }); } catch (IOException error) { main.post(() -> {
                if (closed || client != host.client()) return;
                notice = error instanceof BridgeClient.ApiException || error instanceof BridgeClient.IdentityException
                        ? UiErrors.message(host.activity(), error) : s(R.string.ui_sites_connection_interrupted_the_laptop_task_may_still_be_running_check);
                render();
            }); }
        }, delay, TimeUnit.MILLISECONDS);
    }
    private void stop() {
        if (job == null || !SiteBundle.uuid(job.optString("id")) || loading) return;
        request("POST", "/v1/site-jobs/" + job.optString("id") + "/cancel", new JSONObject(), result -> {
            JSONObject update = result.optJSONObject("job"); if (update != null) job = update;
            notice = s(R.string.ui_sites_stop_requested_the_task_state_below_comes_from_your_laptop); schedulePoll(200);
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
        new AlertDialog.Builder(host.activity()).setTitle(s(R.string.ui_sites_restore_this_version))
                .setMessage(s(R.string.ui_sites_make_this_saved_version_current_other_saved_versions_and_your_rev))
                .setNegativeButton(s(R.string.ui_sites_keep_current), null).setPositiveButton(s(R.string.ui_sites_restore), (dialog, which) -> {
                    try { request("POST", "/v1/sites/" + site + "/restore", new JSONObject().put("version_id", version), result -> {
                        JSONObject record = result.optJSONObject("site"); if (record == null) throw new IOException(s(R.string.ui_sites_the_restore_was_not_confirmed));
                        if (site.equals(selectedId)) { selected = record; selectedVersion = record.optString("current_version_id", ""); }
                        notice = s(R.string.ui_sites_saved_version_restored_on_your_laptop);
                    }); } catch (Exception error) { notice = s(R.string.ui_sites_the_restore_request_could_not_be_prepared); render(); }
                }).show();
    }
    private void render() {
        if (!visible || root == null || closed) return;
        root.removeAllViews();
        LinearLayout toolbar = row(); toolbar.addView(action(s(R.string.ui_sites_new_site), () -> { selectedId = ""; selected = null; selectedVersion = ""; save(); render(); }), new LinearLayout.LayoutParams(0, -2, 1));
        toolbar.addView(action(s(R.string.ui_sites_refresh), this::refresh), new LinearLayout.LayoutParams(0, -2, 1)); root.addView(toolbar);
        ScrollView scroll = new ScrollView(host.activity()); LinearLayout body = column(); scroll.addView(body); root.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
        body.addView(label(s(R.string.ui_sites_build_websites_on_your_laptop_review_versions_here_and_save_a_zip), 12, host.muted()));
        if (!notice.isEmpty()) { TextView note = label(notice, 12, host.muted()); note.setPadding(0, dp(6), 0, dp(6)); body.addView(note); }
        if (pending != null) {
            body.addView(label(s(R.string.ui_sites_delivery_is_unconfirmed_retrying_checks_the_same_request_it_does), 13, host.ink()));
            Button retry = action(s(R.string.ui_sites_retry_safely), this::sendPending); retry.setEnabled(!loading); body.addView(retry);
        }
        if (job != null) {
            LinearLayout progress = card(); progress.addView(label(s(R.string.ui_sites_task_state, displayState(job.optBoolean("persistence_pending") ? "saving" : job.optString("state", "unknown"))), 15, host.ink()));
            String message = job.optString("message"); if (!message.isEmpty()) progress.addView(label(message, 13, host.ink()));
            JSONArray events = job.optJSONArray("events");
            if (events != null) for (int index = Math.max(0, events.length() - 8); index < events.length(); index++) {
                JSONObject event = events.optJSONObject(index);
                if (event != null) {
                    String text = "preview".equals(event.optString("kind")) ? s(R.string.ui_sites_local_preview_ready_on_the_laptop) : event.optString("text");
                    progress.addView(label(s(R.string.ui_sites_event_state, text, displayState(event.optString("state"))), 12, host.muted()));
                }
            }
            String error = job.opt("error") instanceof String ? job.optString("error") : "";
            if (!error.isEmpty()) progress.addView(label(error, 13, host.ink()));
            if (!job.optString("storage_warning").isEmpty()) progress.addView(label(job.optString("storage_warning"), 13, host.ink()));
            if (needsProgress(job)) {
                LinearLayout controls = row(); controls.addView(action(s(R.string.ui_sites_check_progress), () -> { storagePolls = 0; schedulePoll(0); }), new LinearLayout.LayoutParams(0, -2, 1));
                if ("working".equals(job.optString("state"))) controls.addView(action(s(R.string.ui_sites_stop), this::stop), new LinearLayout.LayoutParams(0, -2, 1));
                progress.addView(controls);
            }
            if (accepted != null && !needsProgress(job) && ("failed".equals(job.optString("state")) || "stopped".equals(job.optString("state"))))
                progress.addView(action(s(R.string.ui_sites_recover_build_request), this::recoverRequest));
            body.addView(progress);
        }
        if (selectedId.isEmpty()) renderCreate(body); else renderProject(body);
        TextView projects = label(s(R.string.ui_sites_your_websites), 16, host.ink()); projects.setTypeface(null, Typeface.BOLD); projects.setPadding(0, dp(12), 0, dp(4)); body.addView(projects);
        for (int index = 0; index < gallery.length(); index++) {
            JSONObject site = gallery.optJSONObject(index); if (site == null) continue;
            final String id = site.optString("id");
            Button item = action(s(R.string.ui_sites_event_state, site.optString("title", s(R.string.ui_sites_website)), displayState(site.optString("status", "saved"))), () -> {
                selectedId = id; selected = null; selectedVersion = ""; save(); render(); loadSite(id);
            }); item.setEnabled(!loading); body.addView(item);
        }
    }
    private void renderCreate(LinearLayout body) {
        TextView title = label(s(R.string.ui_sites_create_a_website), 18, host.ink()); title.setTypeface(null, Typeface.BOLD); body.addView(title);
        body.addView(editor(s(R.string.ui_sites_website_title), titleDraft, false, 80, value -> titleDraft = value));
        body.addView(editor(s(R.string.ui_sites_describe_your_website), createDraft, true, 8000, value -> createDraft = value));
        Button create = action(s(R.string.ui_sites_build_website), () -> submit(true)); create.setEnabled(!loading && !isBusy() && host.canStart()); body.addView(create);
        if (!host.canStart()) body.addView(label(s(R.string.ui_sites_finish_or_stop_your_chat_or_work_task_before_building_a_website), 12, host.muted()));
    }
    private void renderProject(LinearLayout body) {
        if (selected == null) { body.addView(label(s(R.string.ui_sites_select_refresh_to_load_this_project_from_your_laptop), 13, host.muted())); return; }
        TextView title = label(selected.optString("title", s(R.string.ui_sites_website)), 18, host.ink()); title.setTypeface(null, Typeface.BOLD); body.addView(title);
        if (!selected.optString("description").isEmpty()) body.addView(label(selected.optString("description"), 13, host.muted()));
        if (selected.optJSONObject("last_attempt") != null) body.addView(action(s(R.string.ui_sites_latest_build_checks), this::showChecks));
        JSONArray versions = selected.optJSONArray("versions");
        if (versions != null && versions.length() > 0) {
            java.util.ArrayList<String> labels = new java.util.ArrayList<>(), ids = new java.util.ArrayList<>(); int selectedIndex = 0;
            for (int index = 0; index < versions.length(); index++) {
                JSONObject version = versions.optJSONObject(index); if (version == null || !SiteBundle.uuid(version.optString("id"))) continue;
                String id = version.optString("id"); if (id.equals(selectedVersion)) selectedIndex = ids.size(); ids.add(id);
                labels.add(s(R.string.ui_sites_version_label,
                        id.equals(selected.optString("current_version_id")) ? s(R.string.ui_sites_current) : s(R.string.ui_sites_saved),
                        version.optString("created_at", s(R.string.ui_sites_version_timestamp)),
                        version.optString("summary", s(R.string.ui_sites_website_version))));
            }
            if (!ids.isEmpty()) {
                Spinner history = new Spinner(host.activity()); history.setContentDescription(s(R.string.ui_sites_website_version_history));
                ArrayAdapter<String> adapter = new ArrayAdapter<String>(host.activity(), android.R.layout.simple_spinner_item, labels) {
                    @Override public View getView(int index, View old, ViewGroup parent) { TextView text = (TextView) super.getView(index, old, parent); text.setTextColor(host.ink()); text.setMinHeight(dp(48)); text.setSingleLine(false); text.setTextSize(12); return text; }
                    @Override public View getDropDownView(int index, View old, ViewGroup parent) { TextView text = (TextView) super.getDropDownView(index, old, parent); text.setTextColor(host.ink()); text.setBackgroundColor(host.panel()); text.setSingleLine(false); text.setMinHeight(dp(48)); text.setTextSize(12); return text; }
                }; adapter.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item); history.setAdapter(adapter);
                history.setMinimumHeight(dp(48)); history.setMinimumWidth(dp(48)); history.setBackgroundTintList(ColorStateList.valueOf(host.muted())); history.setSelection(selectedIndex);
                history.setOnItemSelectedListener(new android.widget.AdapterView.OnItemSelectedListener() {
                    @Override public void onItemSelected(android.widget.AdapterView<?> parent, View view, int position, long row) { selectedVersion = ids.get(position); saveSoon(); }
                    @Override public void onNothingSelected(android.widget.AdapterView<?> parent) { }
                }); body.addView(history, new LinearLayout.LayoutParams(-1, -2));
                LinearLayout controls = row(); controls.addView(action(s(R.string.ui_sites_preview), this::preview), new LinearLayout.LayoutParams(0, -2, 1));
                controls.addView(action(s(R.string.ui_sites_save_zip), this::export), new LinearLayout.LayoutParams(0, -2, 1)); body.addView(controls);
                Button restore = action(s(R.string.ui_sites_restore_selected_version), this::restore); restore.setEnabled(!loading && !isBusy() && host.canStart()); body.addView(restore);
                body.addView(label(s(R.string.ui_sites_phone_preview_is_visual_only_test_interactions_on_your_laptop), 12, host.muted()));
            }
        }
        body.addView(editor(s(R.string.ui_sites_describe_changes), revisionDrafts.optString(selectedId), true, 8000, value -> {
            try { revisionDrafts.put(selectedId, value); } catch (Exception ignored) { }
        }));
        Button revise = action(s(R.string.ui_sites_revise_website), () -> submit(false)); revise.setEnabled(!loading && !isBusy() && host.canStart()); body.addView(revise);
    }
    private void showChecks() {
        JSONObject attempt = selected == null ? null : selected.optJSONObject("last_attempt");
        JSONObject report = attempt == null ? null : attempt.optJSONObject("checks");
        StringBuilder details = new StringBuilder(s(R.string.ui_sites_latest_build_state, displayState(attempt == null ? "unavailable" : attempt.optString("status", "unknown"))));
        if (report != null) {
            JSONObject results = report.optJSONObject("checks");
            if (results != null) {
                java.util.Iterator<String> names = results.keys(); int count = 0;
                while (names.hasNext() && count++ < 16) { String name = names.next(); details.append("\n").append(name.replace('_', ' ')).append(": ").append(results.optBoolean(name) ? s(R.string.ui_sites_passed) : s(R.string.ui_sites_needs_attention)); }
            }
            JSONArray errors = report.optJSONArray("errors");
            if (errors != null) for (int index = 0; index < Math.min(errors.length(), 8); index++) {
                String text = errors.optString(index); details.append("\n\n").append(text.substring(0, Math.min(text.length(), 500)));
            }
        }
        if (attempt != null && !attempt.optString("error").isEmpty()) details.append("\n\n").append(attempt.optString("error"));
        if (report == null) details.append(s(R.string.ui_sites_no_completed_check_results_are_available_yet));
        new AlertDialog.Builder(host.activity()).setTitle(s(R.string.ui_sites_latest_build_checks)).setMessage(details.toString()).setPositiveButton(s(R.string.ui_sites_close), null).show();
    }
    private interface Edit { void update(String value); }
    private EditText editor(String hint, String value, boolean multiline, int limit, Edit edit) {
        EditText field = (EditText) android.view.LayoutInflater.from(host.activity()).inflate(R.layout.ui_text_editor, root, false); field.setTextColor(host.ink()); field.setHintTextColor(host.muted());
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
    private Button action(String text, Runnable callback) { Button view = (Button) android.view.LayoutInflater.from(host.activity()).inflate(R.layout.ui_action_button, root, false); view.setText(text); view.setAllCaps(false); view.setTextSize(13); view.setTextColor(host.ink()); view.setBackgroundTintList(ColorStateList.valueOf(host.panel())); view.setMinHeight(dp(48)); view.setMinWidth(dp(48)); view.setOnClickListener(ignored -> callback.run()); return view; }
    private int dp(int value) { return Math.round(value * host.activity().getResources().getDisplayMetrics().density); }
    @Override public void close() { pause(); closed = true; main.removeCallbacksAndMessages(null); worker.shutdownNow(); }
    private String s(int resource, Object... values) { return values.length == 0 ? host.activity().getString(resource) : host.activity().getString(resource, values); }

    private String displayState(String value) {
        switch (value) {
            case "working": return s(R.string.ui_state_working);
            case "queued": return s(R.string.ui_state_queued);
            case "finished": return s(R.string.ui_state_finished);
            case "failed": return s(R.string.ui_state_failed);
            case "stopped": return s(R.string.ui_state_stopped);
            case "ready": return s(R.string.ui_state_ready);
            case "saved": return s(R.string.ui_state_saved);
            case "saving": return s(R.string.ui_state_saving);
            case "draft": return s(R.string.ui_state_draft);
            case "unavailable": return s(R.string.ui_state_unavailable);
            default: return s(R.string.ui_state_unknown);
        }
    }

}
