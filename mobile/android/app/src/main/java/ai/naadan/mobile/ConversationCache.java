package ai.naadan.mobile;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.IOException;

/** ConversationCache responsibilities extracted from the existing activity. */
final class ConversationCache extends MobileComponent {
    ConversationCache(MobileSession session) {
        super(session);
    }

    void savingFailed(IOException error) {
        if (!modelState.savingProblem) session.widgets.notice(UiErrors.message(activity, error));
        modelState.savingProblem = true;
        session.chat.renderPhoneState();
    }

    void saveDraft() {
        if (session.offline == null) return;
        try {
            session.offline.saveDraft(modelState.draft, modelState.conversationId, modelState.mode);
        } catch (IOException error) {
            session.cache.savingFailed(error);
        }
    }

    void restoreCurrent() {
        if (session.offline == null) return;
        JSONObject saved = session.offline.current();
        if (saved.optLong("id", -1) != modelState.conversationId) {
            saved = session.offline.conversation(modelState.conversationId);
            if (saved == null) return;
        }
        JSONArray rows = saved.optJSONArray("messages");
        if (rows != null)
            for (int i = 0; i < rows.length(); i++) {
                JSONObject row = rows.optJSONObject(i);
                if (row != null)
                    modelState.messages.add(
                            new MobileMessage(row.optString("role"), row.optString("content")));
            }
        modelState.mode = saved.optString("mode", modelState.mode);
        JSONArray steps = saved.optJSONArray("steps");
        if (steps != null) modelState.workSteps = steps;
        modelState.answerPreferences = AnswerPreferences.envelope(saved.optJSONObject("answer_preferences"));
        modelState.workState = saved.optString("work_state", "");
        modelState.workResultText = saved.optString("work_result_text", "");
        session.chat.restoreWork(saved.optJSONObject("work"));
        modelState.cacheReadOnly = modelState.activeJob == null && modelState.pendingSubmission == null;
    }

    JSONObject snapshot() throws Exception {
        JSONObject saved =
                new JSONObject()
                        .put("id", modelState.conversationId)
                        .put("mode", modelState.mode)
                        .put("steps", modelState.workSteps)
                        .put("answer_preferences", modelState.answerPreferences)
                        .put("work_state", modelState.workState)
                        .put("work_result_text", modelState.workResultText);
        if (!modelState.workState.isEmpty())
            saved.put(
                    "work",
                    new JSONObject()
                            .put("mode", "work")
                            .put("state", modelState.workState)
                            .put("steps", modelState.workSteps)
                            .put(
                                    "saved",
                                    WorkState.hasSavedWorkResult(
                                                    "work", modelState.workState, modelState.workSteps)
                                            && !modelState.workResultText.isEmpty())
                            .put("result_text", modelState.workResultText));
        JSONArray rows = new JSONArray();
        int remaining = 120000;
        for (int i = Math.max(0, modelState.messages.size() - 50);
                i < modelState.messages.size() && remaining > 0;
                i++) {
            MobileMessage message = modelState.messages.get(i);
            String value = message.text.substring(0, Math.min(message.text.length(), remaining));
            rows.put(new JSONObject().put("role", message.role).put("content", value));
            remaining -= value.length();
        }
        return saved.put("messages", rows);
    }

    void checkpoint(boolean force) {
        if (session.offline == null
                || (!force && System.currentTimeMillis() - modelState.checkpointAt < 2500)) return;
        try {
            JSONObject saved = session.cache.snapshot();
            session.offline.saveCurrent(saved);
            AppPreferences.from(activity).saveConversation(modelState.conversationId);
            if (!modelState.working && modelState.conversationId != 0)
                session.offline.saveConversation(saved);
            modelState.checkpointAt = System.currentTimeMillis();
        } catch (IOException error) {
            session.cache.savingFailed(error);
        } catch (Exception error) {
            session.cache.savingFailed(
                    new IOException(
                            activity.getString(R.string.main_the_phone_could_not_save_this_conversation)));
        }
    }
}
