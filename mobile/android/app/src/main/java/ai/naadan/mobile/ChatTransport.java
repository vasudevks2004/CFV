package ai.naadan.mobile;

import android.app.AlertDialog;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.IOException;
import java.util.UUID;
import java.util.concurrent.TimeUnit;

final class ChatTransport extends MobileComponent {
    ChatTransport(MobileSession session) {
        super(session);
    }

    void send() {
        if (session.sites != null && session.sites.isBusy()) {
            session.widgets.notice(activity.getString(R.string.main_open_sites_to_finish_stop_or_check));
            return;
        }
        if (session.client == null) {
            session.connection.showConnect(null);
            return;
        }
        if (modelState.submitting || (modelState.working && modelState.pendingSubmission == null)) return;
        if (modelState.pendingSubmission == null
                && (!modelState.laptopReachable || !modelState.engineReady)) {
            session.actions.offerQueue();
            return;
        }
        try {
            if (modelState.pendingSubmission == null) {
                String prompt = modelState.draft.trim();
                if (prompt.isEmpty()) return;
                if (prompt.length() > 12000) {
                    session.widgets.notice(
                            activity.getString(R.string.main_please_shorten_this_message_to_12_000));
                    return;
                }
                JSONObject request =
                        new JSONObject()
                                .put("prompt", prompt)
                                .put("request_id", UUID.randomUUID().toString())
                                .put("mode", modelState.mode);
                if (modelState.conversationId != 0) request.put("conversation_id", modelState.conversationId);
                PairingStore.savePendingRequest(activity, request);
                modelState.pendingSubmission = request;
                modelState.messages.add(new MobileMessage("user", prompt));
                modelState.activeAnswer =
                        new MobileMessage("assistant", activity.getString(R.string.main_sending_request));
                modelState.messages.add(modelState.activeAnswer);
                modelState.draft = "";
                if (session.chat.composer != null) session.chat.composer.setText("");
                session.cache.saveDraft();
                session.cache.checkpoint(true);
            }
            modelState.working = true;
            modelState.submitting = true;
            modelState.retryNeeded = false;
            session.chat.drawMessages();
            session.chat.updateControls();
            JSONObject request = modelState.pendingSubmission;
            BridgeClient current = session.client;
            session.network.execute(
                    () -> {
                        try {
                            JSONObject result = current.request("POST", "/v1/chat", request);
                            session.ui(
                                    () -> {
                                        modelState.submitting = false;
                                        if (session.actions.acceptJob(result)) {
                                            modelState.pendingSubmission = null;
                                            PairingStore.clearPendingRequest(activity);
                                        }
                                        if (modelState.working) session.actions.schedulePoll(0);
                                    });
                        } catch (IOException error) {
                            session.ui(
                                    () -> {
                                        modelState.submitting = false;
                                        if (error instanceof BridgeClient.ApiException
                                                && !BridgeRecovery.keepPendingRequest(
                                                        ((BridgeClient.ApiException) error).status)) {
                                            modelState.draft =
                                                    modelState.pendingSubmission.optString("prompt", "");
                                            session.cache.saveDraft();
                                            if (session.chat.composer != null)
                                                session.chat.composer.setText(modelState.draft);
                                            modelState.working = false;
                                            PairingStore.clearPendingRequest(activity);
                                            modelState.pendingSubmission = null;
                                            modelState.activeAnswer.text = UiErrors.message(activity, error);
                                        } else {
                                            modelState.retryNeeded = true;
                                            if (error instanceof BridgeClient.IdentityException
                                                    || error instanceof BridgeClient.ApiException
                                                            && ((BridgeClient.ApiException) error).status
                                                                    == 401) modelState.working = false;
                                            modelState.activeAnswer.text =
                                                    UiErrors.message(activity, error)
                                                            + activity.getString(
                                                                    R.string
                                                                            .main_your_pending_message_is_kept_tap_retry);
                                        }
                                        session.connectivity.setStatus(
                                                UiErrors.message(activity, error), false);
                                        session.chat.drawMessages();
                                        session.chat.updateControls();
                                        session.cache.checkpoint(true);
                                    });
                        }
                    });
        } catch (Exception error) {
            session.widgets.notice(
                    UiErrors.message(activity, error) == null
                            ? activity.getString(R.string.main_this_message_could_not_be_prepared)
                            : UiErrors.message(activity, error));
        }
    }

    boolean acceptJob(JSONObject result) {
        modelState.mode = result.optString("mode", modelState.mode);
        if (result.optJSONObject("answer_preferences") != null)
            modelState.answerPreferences =
                    AnswerPreferences.envelope(result.optJSONObject("answer_preferences"));
        if ("work".equals(modelState.mode)) {
            modelState.workSteps = result.optJSONArray("steps");
            if (modelState.workSteps == null) modelState.workSteps = new JSONArray();
        }
        modelState.activeJob = result.optString("id", "");
        modelState.conversationId = result.optLong("conversation_id", modelState.conversationId);
        String state = result.optString("state", "failed"), value = result.optString("text", "");
        if ("work".equals(modelState.mode)) {
            modelState.workState = state;
            modelState.workResultText =
                    WorkState.hasSavedWorkResult(modelState.mode, state, modelState.workSteps) ? value : "";
        }
        modelState.working = "working".equals(state) || "idle".equals(state) || "waiting".equals(state);
        if (modelState.activeAnswer == null) {
            modelState.activeAnswer = new MobileMessage("assistant", "");
            modelState.messages.add(modelState.activeAnswer);
        }
        modelState.activeAnswer.text =
                value.isEmpty() && modelState.working
                        ? activity.getString(R.string.main_request_received_waiting_for_output)
                        : value;
        if (!modelState.working && result.has("error"))
            modelState.activeAnswer.text += "\n\n" + result.optString("error");
        if (!modelState.working && "stopped".equals(state) && !result.has("error"))
            modelState.activeAnswer.text += "\n\n[Stopped]";
        if (!modelState.working && "interrupted".equals(state) && !result.has("error"))
            modelState.activeAnswer.text +=
                    activity.getString(R.string.main_interrupted_on_laptop_saved_output_was_recovered);
        boolean tracked;
        if (modelState.working)
            tracked = AppPreferences.from(activity).trackJob(modelState.activeJob, modelState.conversationId);
        else {
            modelState.activeJob = null;
            modelState.pollSerial++;
            tracked = AppPreferences.from(activity).trackJob(null, modelState.conversationId);
        }
        modelState.pollFailures = 0;
        modelState.cacheReadOnly = false;
        session.connectivity.setStatus(
                modelState.working
                        ? (value.isEmpty()
                                ? activity.getString(R.string.main_request_received_waiting_for_output)
                                : activity.getString(R.string.main_generating_on_your_laptop))
                        : "finished".equals(state)
                                ? activity.getString(R.string.main_response_saved_on_your_laptop)
                                : activity.getString(
                                        R.string.main_task,
                                        PhonePresentation.workStateLabel(activity, state)),
                true);
        session.chat.drawMessages();
        session.chat.updateControls();
        session.cache.checkpoint(!modelState.working);
        if (!tracked)
            session.cache.savingFailed(
                    new IOException(
                            activity.getString(R.string.main_the_phone_could_not_save_task_tracking)));
        return tracked;
    }

    void schedulePoll(long delay) {
        if (modelState.destroyed
                || !modelState.visible
                || modelState.activeJob == null
                || session.client == null) return;
        if (session.polling != null) session.polling.cancel(false);
        final long serial = ++modelState.pollSerial;
        final String job = modelState.activeJob;
        final BridgeClient current = session.client;
        session.polling =
                session.network.schedule(
                        () -> {
                            try {
                                JSONObject result = current.request("GET", "/v1/jobs/" + job, null);
                                session.ui(
                                        () -> {
                                            if (serial != modelState.pollSerial
                                                    || !job.equals(modelState.activeJob)) return;
                                            session.actions.acceptJob(result);
                                            if (modelState.working) session.actions.schedulePoll(650);
                                        });
                            } catch (IOException error) {
                                session.ui(
                                        () -> {
                                            if (serial != modelState.pollSerial) return;
                                            if (error instanceof BridgeClient.ApiException
                                                    && ((BridgeClient.ApiException) error).status == 404) {
                                                modelState.working = false;
                                                modelState.activeJob = null;
                                                AppPreferences.from(activity).clearJob();
                                                if (modelState.activeAnswer != null)
                                                    modelState.activeAnswer.text +=
                                                            activity.getString(
                                                                    R.string
                                                                            .main_the_previous_task_ended_check_history_for);
                                            }
                                            if (error instanceof BridgeClient.IdentityException
                                                    || error instanceof BridgeClient.ApiException
                                                            && ((BridgeClient.ApiException) error).status
                                                                    == 401) {
                                                // Keep the job id/partial answer so a verified credential
                                                // refresh can resume it.
                                                modelState.working = false;
                                            }
                                            session.connectivity.setStatus(
                                                    UiErrors.message(activity, error), false);
                                            session.chat.drawMessages();
                                            session.chat.updateControls();
                                            session.cache.checkpoint(true);
                                            if (!(error instanceof BridgeClient.ApiException))
                                                session.connectivity.findLaptop(false);
                                            if (modelState.working
                                                    && modelState.activeJob != null
                                                    && modelState.visible) {
                                                long retryDelay =
                                                        Math.min(
                                                                20000,
                                                                1500L
                                                                        << Math.min(
                                                                                ++modelState.pollFailures,
                                                                                4));
                                                if (error instanceof BridgeClient.ApiException
                                                        && ((BridgeClient.ApiException) error).status
                                                                == 429) {
                                                    retryDelay =
                                                            Math.max(
                                                                    retryDelay,
                                                                    ((BridgeClient.ApiException) error)
                                                                                    .retryAfterSeconds
                                                                            * 1000L);
                                                }
                                                session.actions.schedulePoll(retryDelay);
                                            }
                                        });
                            }
                        },
                        delay,
                        TimeUnit.MILLISECONDS);
    }

    void stop() {
        if (modelState.activeJob == null && modelState.pendingSubmission != null && !modelState.submitting) {
            new AlertDialog.Builder(session.widgets.context)
                    .setTitle(activity.getString(R.string.main_stop_retrying_this_message))
                    .setMessage(
                            activity.getString(R.string.main_delivery_has_not_been_confirmed_this_removes))
                    .setNegativeButton(activity.getString(R.string.main_keep_retry), null)
                    .setPositiveButton(
                            activity.getString(R.string.main_stop_retry),
                            (dialog, which) -> {
                                PairingStore.clearPendingRequest(activity);
                                modelState.pendingSubmission = null;
                                modelState.working = false;
                                modelState.retryNeeded = false;
                                if (modelState.activeAnswer != null)
                                    modelState.activeAnswer.text =
                                            activity.getString(
                                                    R.string
                                                            .main_local_retry_cancelled_check_laptop_history_for);
                                session.chat.drawMessages();
                                session.chat.updateControls();
                                session.cache.checkpoint(true);
                            })
                    .show();
            return;
        }
        if (modelState.activeJob == null || modelState.submitting || session.client == null) return;
        modelState.submitting = true;
        session.chat.updateControls();
        String job = modelState.activeJob;
        BridgeClient current = session.client;
        session.network.execute(
                () -> {
                    try {
                        JSONObject result =
                                current.request("POST", "/v1/jobs/" + job + "/stop", new JSONObject());
                        session.ui(
                                () -> {
                                    modelState.submitting = false;
                                    session.actions.acceptJob(result);
                                    if (modelState.working) session.actions.schedulePoll(200);
                                });
                    } catch (IOException error) {
                        session.ui(
                                () -> {
                                    modelState.submitting = false;
                                    session.connectivity.setStatus(UiErrors.message(activity, error), false);
                                    session.chat.updateControls();
                                });
                    }
                });
    }
}
