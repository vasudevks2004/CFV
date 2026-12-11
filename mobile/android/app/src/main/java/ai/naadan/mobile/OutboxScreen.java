package ai.naadan.mobile;

import android.app.AlertDialog;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.IOException;
import java.util.UUID;

final class OutboxScreen extends MobileComponent {
    OutboxScreen(MobileSession session) {
        super(session);
    }

    void offerQueue() {
        String prompt = modelState.draft.trim();
        if (prompt.isEmpty()) return;
        if (session.offline == null) {
            session.widgets.notice(
                    activity.getString(R.string.main_phone_storage_is_unavailable_your_message_has));
            return;
        }
        if (prompt.length() > 12000) {
            session.widgets.notice(activity.getString(R.string.main_please_shorten_this_message_to_12_000));
            return;
        }
        new AlertDialog.Builder(session.widgets.context)
                .setTitle(activity.getString(R.string.main_save_in_outbox))
                .setMessage(
                        (modelState.laptopReachable && !modelState.engineReady
                                        ? activity.getString(
                                                R.string.main_the_laptop_is_connected_but_local_ai)
                                        : activity.getString(R.string.main_your_laptop_is_unavailable))
                                + activity.getString(R.string.main_save_this_message_securely_on_your_phone))
                .setNegativeButton(activity.getString(R.string.main_keep_editing), null)
                .setPositiveButton(
                        activity.getString(R.string.main_save_on_phone),
                        (dialog, which) -> {
                            try {
                                JSONObject request =
                                        new JSONObject()
                                                .put("prompt", prompt)
                                                .put("request_id", UUID.randomUUID().toString())
                                                .put("mode", modelState.mode);
                                if (modelState.conversationId != 0)
                                    request.put("conversation_id", modelState.conversationId);
                                session.offline.queue(request);
                                modelState.draft = "";
                                session.cache.saveDraft();
                                session.chat.showChat();
                                session.widgets.notice(
                                        activity.getString(R.string.main_saved_on_phone_open_outbox_to_send));
                            } catch (Exception error) {
                                session.widgets.notice(UiErrors.message(activity, error));
                            }
                        })
                .show();
    }

    void protectDraft(Runnable continueAction) {
        AlertDialog.Builder prompt =
                new AlertDialog.Builder(session.widgets.context)
                        .setTitle(activity.getString(R.string.main_keep_your_unsent_draft))
                        .setMessage(activity.getString(R.string.main_you_have_an_unsent_draft_in_this))
                        .setNegativeButton(activity.getString(R.string.main_keep_editing), null)
                        .setPositiveButton(
                                activity.getString(R.string.main_discard_draft),
                                (dialog, which) -> {
                                    modelState.draft = "";
                                    session.cache.saveDraft();
                                    continueAction.run();
                                });
        if (session.offline != null && session.pairing != null)
            prompt.setNeutralButton(
                    activity.getString(R.string.main_save_in_outbox_2),
                    (dialog, which) -> {
                        try {
                            JSONObject request =
                                    new JSONObject()
                                            .put("prompt", modelState.draft.trim())
                                            .put("mode", modelState.mode)
                                            .put("request_id", UUID.randomUUID().toString());
                            if (modelState.conversationId != 0)
                                request.put("conversation_id", modelState.conversationId);
                            session.offline.queue(request);
                            modelState.draft = "";
                            session.cache.saveDraft();
                            continueAction.run();
                        } catch (Exception error) {
                            session.widgets.notice(UiErrors.message(activity, error));
                        }
                    });
        prompt.show();
    }

    void showOutbox() {
        if (session.offline == null) return;
        JSONArray queue = session.offline.outbox();
        if (queue.length() == 0) {
            session.widgets.notice(activity.getString(R.string.main_your_outbox_is_empty));
            return;
        }
        String[] labels = new String[queue.length()];
        for (int i = 0; i < queue.length(); i++) {
            String prompt = queue.optJSONObject(i).optString("prompt").replace('\n', ' ');
            labels[i] =
                    activity.getString(R.string.main_waiting)
                            + prompt.substring(0, Math.min(65, prompt.length()));
        }
        new AlertDialog.Builder(session.widgets.context)
                .setTitle(activity.getString(R.string.main_outbox_saved_on_phone))
                .setItems(
                        labels,
                        (list, index) -> {
                            JSONObject request = queue.optJSONObject(index);
                            if (request == null) return;
                            new AlertDialog.Builder(session.widgets.context)
                                    .setTitle(activity.getString(R.string.main_queued_message))
                                    .setMessage(request.optString("prompt"))
                                    .setNegativeButton(activity.getString(R.string.main_keep_queued), null)
                                    .setNeutralButton(
                                            activity.getString(R.string.main_discard),
                                            (dialog, which) -> {
                                                try {
                                                    session.offline.removeQueued(
                                                            request.optString("request_id"));
                                                    session.chat.showChat();
                                                    session.widgets.notice(
                                                            activity.getString(
                                                                    R.string
                                                                            .main_queued_message_discarded_it_was_never_sent));
                                                } catch (IOException error) {
                                                    session.cache.savingFailed(error);
                                                }
                                            })
                                    .setPositiveButton(
                                            activity.getString(R.string.main_send_now),
                                            (dialog, which) -> session.actions.sendQueued(request))
                                    .show();
                        })
                .setNegativeButton(activity.getString(R.string.main_close), null)
                .show();
    }

    void sendQueued(JSONObject request) {
        if (modelState.working || modelState.pendingSubmission != null) {
            session.widgets.notice(activity.getString(R.string.main_finish_or_stop_the_current_task_first));
            return;
        }
        if (!modelState.draft.trim().isEmpty()) {
            session.widgets.notice(activity.getString(R.string.main_keep_editing_or_save_your_current_draft));
            return;
        }
        if (session.client == null || !modelState.laptopReachable) {
            session.widgets.notice(
                    activity.getString(R.string.main_waiting_for_your_laptop_check_connect_then));
            return;
        }
        if (!modelState.engineReady) {
            session.widgets.notice(activity.getString(R.string.main_your_laptop_is_connected_but_local_ai));
            return;
        }
        try {
            PairingStore.savePendingRequest(activity, request);
            session.offline.removeQueued(request.optString("request_id"));
            session.cache.checkpoint(true);
            modelState.pendingSubmission = request;
            modelState.conversationId = request.optLong("conversation_id", 0);
            modelState.mode = request.optString("mode", "chat");
            modelState.messages.clear();
            modelState.workSteps = new JSONArray();
            modelState.workState = "";
            modelState.workResultText = "";
            JSONObject cached = session.offline.conversation(modelState.conversationId);
            modelState.answerPreferences =
                    AnswerPreferences.envelope(
                            cached == null ? null : cached.optJSONObject("answer_preferences"));
            modelState.messages.add(new MobileMessage("user", request.optString("prompt")));
            modelState.activeAnswer =
                    new MobileMessage("assistant", activity.getString(R.string.main_sending_saved_message));
            modelState.messages.add(modelState.activeAnswer);
            modelState.retryNeeded = true;
            modelState.working = true;
            session.chat.showChat();
            session.cache.checkpoint(true);
            session.actions.send();
        } catch (IOException error) {
            session.cache.savingFailed(error);
        }
    }
}
