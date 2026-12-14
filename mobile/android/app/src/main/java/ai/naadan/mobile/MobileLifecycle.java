package ai.naadan.mobile;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.view.WindowManager;
import android.widget.FrameLayout;

import org.json.JSONObject;

import java.io.IOException;
import java.util.concurrent.TimeUnit;

/** MobileLifecycle responsibilities extracted from the existing activity. */
final class MobileLifecycle extends MobileComponent {
    MobileLifecycle(MobileSession session) {
        super(session);
    }

    void create(Bundle state) {
        modelState.mode = AppPreferences.from(activity).mode();
        activity.getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
        try {
            session.offline = new OfflineStore(activity);
            modelState.answerPreferences = session.offline.defaultPreferences();
            JSONObject savedDraft = session.offline.draft();
            modelState.draft = savedDraft.optString("text", "");
            modelState.draftConversation = savedDraft.optLong("conversation_id", 0);
            modelState.mode = savedDraft.optString("mode", modelState.mode);
        } catch (IOException error) {
            modelState.savingProblem = true;
            modelState.status = UiErrors.message(activity, error);
        }
        if (state != null) modelState.draft = state.getString("draft", modelState.draft);
        session.pairing = PairingStore.load(activity);
        if (session.pairing != null) modelState.model = PairingStore.cachedModel(activity);
        syncNetworkAccess();
        modelState.pendingSubmission = PairingStore.loadPendingRequest(activity);
        modelState.activeJob = AppPreferences.from(activity).activeJob();
        modelState.conversationId = AppPreferences.from(activity).conversation();
        if (modelState.activeJob == null
                && modelState.pendingSubmission == null
                && !modelState.draft.isEmpty()) modelState.conversationId = modelState.draftConversation;
        session.cache.restoreCurrent();
        session.shell.buildShell();
        session.lifecycle.initializeSites();
        if (session.pairing == null) session.connection.showConnect(null);
        else if (modelState.pendingSubmission != null) {
            modelState.conversationId = modelState.pendingSubmission.optLong("conversation_id", 0);
            if (modelState.messages.isEmpty())
                modelState.messages.add(
                        new MobileMessage("user", modelState.pendingSubmission.optString("prompt")));
            if (!modelState.messages.isEmpty()
                    && "assistant".equals(modelState.messages.get(modelState.messages.size() - 1).role))
                modelState.activeAnswer = modelState.messages.get(modelState.messages.size() - 1);
            else {
                modelState.activeAnswer =
                        new MobileMessage(
                                "assistant",
                                activity.getString(R.string.main_delivery_is_unconfirmed_tap_retry_to_check));
                modelState.messages.add(modelState.activeAnswer);
            }
            modelState.working = true;
            modelState.retryNeeded = true;
            session.chat.showChat();
        } else if (modelState.activeJob != null) {
            modelState.working = true;
            if (!modelState.messages.isEmpty()
                    && "assistant".equals(modelState.messages.get(modelState.messages.size() - 1).role))
                modelState.activeAnswer = modelState.messages.get(modelState.messages.size() - 1);
            else {
                modelState.activeAnswer =
                        new MobileMessage(
                                "assistant", activity.getString(R.string.main_checking_saved_task_progress));
                modelState.messages.add(modelState.activeAnswer);
            }
            session.chat.showChat();
        } else session.chat.showChat();
        session.lifecycle.handleIntent(activity.getIntent());
    }

    void initializeSites() {
        session.sites =
                new SitesScreen(
                        new SitesScreen.Host() {
                            public Activity activity() {
                                return activity;
                            }

                            public BridgeClient client() {
                                return session.client;
                            }

                            public String identity() {
                                return session.pairing == null ? "unpaired" : session.pairing.fingerprint;
                            }

                            public boolean canStart() {
                                return !modelState.working
                                        && !modelState.submitting
                                        && modelState.pendingSubmission == null;
                            }

                            public void jobChanged() {
                                session.chat.updateControls();
                                session.chat.renderPhoneState();
                            }

                            public int background() {
                                return session.widgets.bg;
                            }

                            public int panel() {
                                return session.widgets.panel;
                            }

                            public int ink() {
                                return session.widgets.ink;
                            }

                            public int muted() {
                                return session.widgets.muted;
                            }

                            public int line() {
                                return session.widgets.line;
                            }
                        },
                        session.offline);
    }

    void showSites() {
        if (session.sites == null) return;
        modelState.conversationLoadSerial++;
        session.cache.saveDraft();
        session.cache.checkpoint(true);
        modelState.page = "sites";
        session.shell.content.removeAllViews();
        session.shell.updateNavigation();
        session.shell.content.addView(session.sites.show(), new FrameLayout.LayoutParams(-1, -1));
    }

    private void syncNetworkAccess() {
        if (!LocalNetworkAccess.allowed(activity)) {
            if (session.client != null) {
                modelState.pollSerial++;
                if (session.polling != null) session.polling.cancel(false);
                session.client.close();
                session.client = null;
            }
            modelState.laptopReachable = false;
            modelState.checkingConnection = false;
            modelState.searching = false;
            modelState.status = activity.getString(R.string.lan_offline);
        } else if (session.pairing != null && session.client == null) {
            try {
                session.client = new BridgeClient(session.pairing);
                modelState.status = activity.getString(R.string.main_checking_laptop);
            } catch (IOException error) {
                modelState.status = UiErrors.message(activity, error);
            }
        }
    }

    void networkPermissionChanged() {
        syncNetworkAccess();
        session.connection.refreshPermission();
        session.chat.updateControls();
        if (!LocalNetworkAccess.allowed(activity)) {
            session.widgets.notice(activity.getString(R.string.lan_offline));
        } else if (modelState.visible && session.client != null) {
            // Only refresh the saved laptop. A pasted code or pending message still needs a tap.
            session.connectivity.checkConnection(false);
        }
    }

    void start() {
        modelState.visible = true;
        syncNetworkAccess();
        session.connection.refreshPermission();
        session.chat.updateControls();
        if (session.client != null) {
            modelState.laptopReachable = false;
            session.connectivity.checkConnection(false);
        }
        session.heartbeat =
                session.network.scheduleWithFixedDelay(
                        () ->
                                session.ui(
                                        () -> {
                                            if (modelState.visible
                                                    && session.client != null
                                                    && modelState.activeJob == null)
                                                session.connectivity.checkConnection(false);
                                        }),
                        20,
                        20,
                        TimeUnit.SECONDS);
        if (modelState.activeJob != null) session.actions.schedulePoll(0);
        if (session.sites != null) session.sites.resume();
    }

    void pause() {
        modelState.visible = false;
        session.saves.removeCallbacks(session.saveDraftLater);
        session.cache.saveDraft();
        session.cache.checkpoint(true);
        if (session.polling != null) session.polling.cancel(false);
        if (session.heartbeat != null) session.heartbeat.cancel(false);
        if (session.sites != null) session.sites.pause();
    }

    void destroy() {
        modelState.destroyed = true;
        modelState.visible = false;
        modelState.pollSerial++;
        session.saves.removeCallbacksAndMessages(null);
        if (session.polling != null) session.polling.cancel(true);
        if (session.client != null) session.client.close();
        if (session.sites != null) session.sites.close();
        session.network.shutdownNow();
    }

    void saveInstanceState(Bundle state) {
        state.putString("draft", modelState.draft);
    }

    void newIntent(Intent intent) {
        activity.setIntent(intent);
        session.lifecycle.handleIntent(intent);
    }

    void handleIntent(Intent intent) {
        if (intent == null) return;
        if (Intent.ACTION_VIEW.equals(intent.getAction()) && intent.getData() != null) {
            session.connection.showConnect(intent.getData().toString());
            return;
        }
        String action = intent.getStringExtra("action");
        if ("new_chat".equals(action)) session.actions.newChat();
        else if ("history".equals(action)) session.history.showHistory();
        else if ("connect".equals(action)) session.connection.showConnect(null);
    }
}
