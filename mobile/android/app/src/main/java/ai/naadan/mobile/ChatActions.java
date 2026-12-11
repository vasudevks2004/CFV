package ai.naadan.mobile;

import android.app.AlertDialog;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.IOException;

/** ChatActions responsibilities extracted from the existing activity. */
final class ChatActions extends MobileComponent {
    ChatActions(MobileSession session) {
        super(session);
    }

    void newChat() {
        if (modelState.working || modelState.pendingSubmission != null) {
            session.widgets.notice(
                    activity.getString(R.string.main_finish_or_stop_this_response_before_starting));
            session.chat.showChat();
            return;
        }
        if (!modelState.draft.trim().isEmpty()) {
            session.actions.protectDraft(() -> session.actions.newChat());
            return;
        }
        session.cache.checkpoint(true);
        modelState.conversationId = 0;
        modelState.messages.clear();
        modelState.activeAnswer = null;
        modelState.draft = "";
        modelState.mode = "chat";
        modelState.completedStepsExpanded = false;
        modelState.workSteps = new JSONArray();
        modelState.workState = "";
        modelState.workResultText = "";
        modelState.answerPreferences =
                session.offline == null
                        ? AnswerPreferences.envelope(null)
                        : session.offline.defaultPreferences();
        modelState.defaultsLoaded = false;
        modelState.preferencesLoadSerial++;
        modelState.cacheReadOnly = false;
        session.cache.saveDraft();
        session.cache.checkpoint(true);
        AppPreferences.from(activity).newConversation(modelState.mode);
        session.chat.showChat();
        session.preferences.loadDefaultPreferences();
    }

    void chooseMode(String value) {
        if (modelState.working || modelState.pendingSubmission != null) {
            session.widgets.notice(activity.getString(R.string.main_finish_or_stop_the_current_task_before));
            return;
        }
        modelState.mode = value;
        AppPreferences.from(activity).saveMode(modelState.mode);
        session.cache.saveDraft();
        session.chat.showChat();
    }

    void confirmDelete(long id) {
        if (modelState.working || modelState.pendingSubmission != null) {
            session.widgets.notice(
                    activity.getString(R.string.main_finish_or_stop_the_current_task_before_2));
            return;
        }
        if (!modelState.laptopReachable || modelState.cacheReadOnly) {
            session.widgets.notice(
                    activity.getString(R.string.main_open_this_conversation_from_the_connected_laptop));
            return;
        }
        if (session.offline != null) {
            JSONArray queue = session.offline.outbox();
            for (int i = 0; i < queue.length(); i++)
                if (queue.optJSONObject(i) != null
                        && queue.optJSONObject(i).optLong("conversation_id", 0) == id) {
                    session.widgets.notice(
                            activity.getString(R.string.main_send_or_discard_this_chat_s_queued));
                    return;
                }
        }
        new AlertDialog.Builder(session.widgets.context)
                .setTitle(activity.getString(R.string.main_delete_conversation))
                .setMessage(activity.getString(R.string.main_delete_this_conversation_and_all_its_messages))
                .setNegativeButton(activity.getString(R.string.main_keep_chat), null)
                .setPositiveButton(
                        activity.getString(R.string.main_delete),
                        (dialog, which) -> {
                            if (session.client == null) return;
                            BridgeClient current = session.client;
                            session.network.execute(
                                    () -> {
                                        try {
                                            current.request("DELETE", "/v1/conversations/" + id, null);
                                            session.ui(
                                                    () -> {
                                                        if (current != session.client) return;
                                                        if (session.offline != null)
                                                            try {
                                                                session.offline.removeConversation(id);
                                                            } catch (IOException error) {
                                                                session.cache.savingFailed(error);
                                                            }
                                                        if (modelState.conversationId == id) {
                                                            modelState.conversationId = 0;
                                                            modelState.messages.clear();
                                                            modelState.activeAnswer = null;
                                                            modelState.workSteps = new JSONArray();
                                                            modelState.workState = "";
                                                            modelState.workResultText = "";
                                                            modelState.answerPreferences =
                                                                    AnswerPreferences.envelope(null);
                                                            modelState.preferencesLoadSerial++;
                                                            modelState.defaultsLoaded = false;
                                                            AppPreferences.from(activity).clearConversation();
                                                        }
                                                        session.history.showHistory();
                                                        session.widgets.notice(
                                                                activity.getString(
                                                                        R.string.main_conversation_deleted));
                                                    });
                                        } catch (IOException error) {
                                            session.ui(
                                                    () -> {
                                                        if (current == session.client)
                                                            session.widgets.notice(
                                                                    UiErrors.message(activity, error));
                                                    });
                                        }
                                    });
                        })
                .show();
    }

    void send() {
        session.transport.send();
    }

    boolean acceptJob(JSONObject result) {
        return session.transport.acceptJob(result);
    }

    void schedulePoll(long delay) {
        session.transport.schedulePoll(delay);
    }

    void stop() {
        session.transport.stop();
    }

    void offerQueue() {
        session.outbox.offerQueue();
    }

    void protectDraft(Runnable continueAction) {
        session.outbox.protectDraft(continueAction);
    }

    void showOutbox() {
        session.outbox.showOutbox();
    }

    void sendQueued(JSONObject request) {
        session.outbox.sendQueued(request);
    }
}
