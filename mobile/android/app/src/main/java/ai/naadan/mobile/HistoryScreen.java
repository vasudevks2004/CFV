package ai.naadan.mobile;

import android.graphics.Typeface;
import android.text.TextUtils;
import android.view.Gravity;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.IOException;

/** HistoryScreen responsibilities extracted from the existing activity. */
final class HistoryScreen extends MobileComponent {
    HistoryScreen(MobileSession session) {
        super(session);
    }

    void showHistory() {
        if (session.sites != null) session.sites.hide();
        modelState.conversationLoadSerial++;
        modelState.page = "history";
        session.shell.content.removeAllViews();
        session.shell.updateNavigation();
        ScrollView scroll = new ScrollView(activity);
        LinearLayout list = session.widgets.vertical();
        list.setPadding(
                session.widgets.dp(20),
                session.widgets.dp(20),
                session.widgets.dp(20),
                session.widgets.dp(20));
        scroll.addView(list);
        TextView title =
                session.widgets.text(activity.getString(R.string.main_recent_chats), 26, session.widgets.ink);
        title.setTypeface(null, Typeface.BOLD);
        list.addView(title);
        session.widgets.gap(list, 12);
        TextView note =
                session.widgets.text(
                        activity.getString(R.string.main_cached_titles_on_this_phone_checking_laptop),
                        14,
                        session.widgets.muted);
        list.addView(note);
        if (session.offline != null && session.offline.outbox().length() > 0)
            list.addView(
                    session.widgets.button(
                            activity.getString(R.string.main_outbox, session.offline.outbox().length()),
                            false,
                            view -> session.actions.showOutbox()));
        LinearLayout rows = session.widgets.vertical();
        list.addView(rows);
        session.history.renderHistoryRows(
                rows, session.offline == null ? new JSONArray() : session.offline.history(), true);
        session.shell.content.addView(scroll);
        if (session.client == null) {
            note.setText(R.string.history_connect_refresh);
            session.widgets.gap(list, 20);
            list.addView(
                    session.widgets.button(
                            activity.getString(R.string.main_connect_laptop),
                            true,
                            view -> session.connection.showConnect(null)));
            return;
        }
        BridgeClient current = session.client;
        session.network.execute(
                () -> {
                    try {
                        JSONObject result = current.request("GET", "/v1/conversations", null);
                        session.ui(
                                () -> {
                                    if (current != session.client || !"history".equals(modelState.page))
                                        return;
                                    JSONArray conversations = result.optJSONArray("conversations");
                                    note.setText(
                                            conversations == null || conversations.length() == 0
                                                    ? activity.getString(
                                                            R.string.main_your_saved_chats_will_appear_here)
                                                    : activity.getString(R.string.main_saved_on_your_laptop));
                                    if (conversations != null && session.offline != null)
                                        try {
                                            session.offline.saveHistory(conversations);
                                        } catch (IOException error) {
                                            session.cache.savingFailed(error);
                                        }
                                    session.connectivity.setStatus(
                                            modelState.engineReady
                                                    ? activity.getString(
                                                            R.string.main_laptop_history_refreshed)
                                                    : activity.getString(
                                                            R.string
                                                                    .main_history_refreshed_local_ai_unavailable),
                                            true);
                                    session.history.renderHistoryRows(
                                            rows,
                                            conversations == null ? new JSONArray() : conversations,
                                            false);
                                });
                    } catch (IOException error) {
                        session.ui(
                                () -> {
                                    if (current != session.client) return;
                                    if ("history".equals(modelState.page))
                                        note.setText(R.string.history_offline_cached);
                                    session.connectivity.setStatus(UiErrors.message(activity, error), false);
                                });
                    }
                });
    }

    void renderHistoryRows(LinearLayout rows, JSONArray conversations, boolean cached) {
        rows.removeAllViews();
        for (int i = 0; i < conversations.length(); i++) {
            JSONObject conversation = conversations.optJSONObject(i);
            if (conversation == null) continue;
            long id = conversation.optLong("id");
            session.widgets.gap(rows, 10);
            Button item =
                    session.widgets.quietButton(
                            conversation.optString("title", activity.getString(R.string.main_conversation)),
                            view -> session.history.openConversation(id));
            item.setTextColor(session.widgets.ink);
            item.setMaxLines(2);
            item.setEllipsize(TextUtils.TruncateAt.END);
            item.setGravity(Gravity.START | Gravity.CENTER_VERTICAL);
            LinearLayout row = session.widgets.horizontal();
            row.addView(item, new LinearLayout.LayoutParams(0, -2, 1));
            if (!cached) {
                Button delete =
                        session.widgets.quietButton(
                                activity.getString(R.string.main_delete),
                                view -> {
                                    modelState.cacheReadOnly = false;
                                    session.actions.confirmDelete(id);
                                });
                delete.setContentDescription(
                        activity.getString(R.string.main_delete_2)
                                + conversation.optString("title", "conversation"));
                LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-2, -2);
                params.setMargins(session.widgets.dp(8), 0, 0, 0);
                row.addView(delete, params);
            }
            rows.addView(row);
        }
    }

    void openConversation(long id) {
        if (modelState.working) {
            session.widgets.notice(
                    activity.getString(R.string.main_finish_or_stop_the_current_response_before));
            return;
        }
        if (modelState.conversationId != id && !modelState.draft.trim().isEmpty()) {
            session.actions.protectDraft(() -> session.history.openConversation(id));
            return;
        }
        boolean cached = session.offline != null && session.offline.conversation(id) != null;
        if (cached) session.history.loadConversation(session.offline.conversation(id), true);
        if (session.client == null) {
            session.widgets.notice(
                    cached
                            ? activity.getString(R.string.main_showing_the_copy_saved_on_this_phone)
                            : activity.getString(R.string.main_this_chat_is_not_cached_yet_connect));
            return;
        }
        BridgeClient current = session.client;
        final long loadSerial = ++modelState.conversationLoadSerial;
        session.network.execute(
                () -> {
                    try {
                        JSONObject result = current.request("GET", "/v1/conversations/" + id, null);
                        session.ui(
                                () -> {
                                    if (modelState.working
                                            || current != session.client
                                            || loadSerial != modelState.conversationLoadSerial) return;
                                    if (session.offline != null)
                                        try {
                                            session.offline.saveConversation(result);
                                        } catch (IOException error) {
                                            session.cache.savingFailed(error);
                                        }
                                    session.history.loadConversation(result, false);
                                    session.connectivity.setStatus(
                                            activity.getString(R.string.main_conversation_loaded_from_laptop),
                                            true);
                                });
                    } catch (IOException error) {
                        session.ui(
                                () -> {
                                    if (current != session.client
                                            || loadSerial != modelState.conversationLoadSerial) return;
                                    session.connectivity.setStatus(UiErrors.message(activity, error), false);
                                    session.widgets.notice(
                                            session.offline != null
                                                            && session.offline.conversation(id) != null
                                                    ? activity.getString(
                                                            R.string
                                                                    .main_offline_showing_your_cached_conversation)
                                                    : activity.getString(
                                                            R.string.main_this_chat_has_not_been_saved_on));
                                });
                    }
                });
    }

    void loadConversation(JSONObject result, boolean cached) {
        session.cache.checkpoint(true);
        if (modelState.conversationId != result.optLong("id")) modelState.completedStepsExpanded = false;
        modelState.conversationId = result.optLong("id");
        modelState.messages.clear();
        JSONArray rows = result.optJSONArray("messages");
        modelState.preferencesLoadSerial++;
        modelState.answerPreferences = AnswerPreferences.envelope(result.optJSONObject("answer_preferences"));
        if (rows != null)
            for (int i = 0; i < rows.length(); i++) {
                JSONObject row = rows.optJSONObject(i);
                if (row == null) continue;
                String value = row.optString("content"), state = row.optString("status", "finished");
                if (!"finished".equals(state)) value += "\n\n[" + state + "]";
                modelState.messages.add(new MobileMessage(row.optString("role"), value));
            }
        if (result.optBoolean("truncated"))
            modelState.messages.add(
                    0,
                    new MobileMessage(
                            "notice",
                            activity.getString(R.string.main_showing_the_most_recent_part_of_this)));
        modelState.mode = result.optString("mode", "chat");
        modelState.workState = result.optString("work_state", result.optString("state", ""));
        modelState.workResultText = result.optString("work_result_text", "");
        modelState.workSteps = result.optJSONArray("steps");
        if (modelState.workSteps == null) modelState.workSteps = new JSONArray();
        JSONObject work = result.optJSONObject("work");
        if (work != null) session.chat.restoreWork(work);
        modelState.activeAnswer = null;
        modelState.cacheReadOnly = cached;
        session.chat.showChat();
        session.cache.checkpoint(true);
    }
}
