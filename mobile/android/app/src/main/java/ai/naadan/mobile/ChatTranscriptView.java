package ai.naadan.mobile;

import android.graphics.Typeface;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONObject;

final class ChatTranscriptView extends MobileComponent {
    ChatTranscriptView(MobileSession session) {
        super(session);
    }

    void drawMessages() {
        if (!"chat".equals(modelState.page) || session.chat.messageList == null) return;
        final int previousScroll = session.chat.chatScroll == null ? 0 : session.chat.chatScroll.getScrollY();
        final boolean followLatest =
                session.chat.chatScroll == null
                        || session.chat.messageList.getHeight()
                                        - session.chat.chatScroll.getHeight()
                                        - previousScroll
                                < session.widgets.dp(80);
        session.chat.messageList.removeAllViews();
        if ("work".equals(modelState.mode) && modelState.workSteps.length() > 0) {
            LinearLayout plan = session.widgets.vertical();
            plan.setPadding(
                    session.widgets.dp(12),
                    session.widgets.dp(8),
                    session.widgets.dp(12),
                    session.widgets.dp(8));
            plan.setBackground(session.widgets.shape(session.widgets.panel, 14, true));
            LinearLayout summary = session.widgets.horizontal();
            TextView title =
                    session.widgets.text(
                            activity.getString(
                                    R.string.main_work_2,
                                    PhonePresentation.workStateLabel(activity, modelState.workState)),
                            14,
                            session.widgets.ink);
            title.setTypeface(null, Typeface.BOLD);
            summary.addView(title, new LinearLayout.LayoutParams(0, -2, 1));
            if (WorkState.hasSavedWorkResult(modelState.mode, modelState.workState, modelState.workSteps)
                    && !modelState.workResultText.isEmpty()) {
                Button open =
                        session.widgets.button(
                                activity.getString(R.string.main_open_result),
                                false,
                                view -> session.chat.showWorkResult());
                open.setTextSize(12);
                open.setPadding(session.widgets.dp(10), 0, session.widgets.dp(10), 0);
                summary.addView(open, new LinearLayout.LayoutParams(-2, -2));
            }
            plan.addView(summary);
            int completed = 0;
            for (int i = 0; i < modelState.workSteps.length(); i++)
                if (modelState.workSteps.optJSONObject(i) != null
                        && "finished".equals(modelState.workSteps.optJSONObject(i).optString("state")))
                    completed++;
            if (completed > 0) {
                Button toggle =
                        session.widgets.quietButton(
                                (modelState.completedStepsExpanded
                                                ? activity.getString(R.string.main_hide)
                                                : activity.getString(R.string.main_show))
                                        + activity.getString(R.string.main_completed_steps)
                                        + completed
                                        + ")",
                                view -> {
                                    modelState.completedStepsExpanded = !modelState.completedStepsExpanded;
                                    session.chat.drawMessages();
                                });
                toggle.setTextSize(12);
                toggle.setPadding(session.widgets.dp(4), 0, session.widgets.dp(4), 0);
                plan.addView(toggle);
            }
            for (int i = 0; i < modelState.workSteps.length(); i++) {
                JSONObject step = modelState.workSteps.optJSONObject(i);
                if (step == null) continue;
                String state = step.optString("state", "queued");
                if ("finished".equals(state) && !modelState.completedStepsExpanded) continue;
                String symbol =
                        "finished".equals(state)
                                ? "✓ "
                                : "working".equals(state)
                                        ? "◉ "
                                        : "failed".equals(state)
                                                ? "! "
                                                : "stopped".equals(state) ? "■ " : "○ ";
                TextView progress =
                        session.widgets.text(
                                symbol
                                        + step.optString("title")
                                        + " · "
                                        + PhonePresentation.workStateLabel(activity, state),
                                13,
                                "working".equals(state) ? session.widgets.ink : session.widgets.muted);
                progress.setPadding(0, session.widgets.dp(4), 0, session.widgets.dp(4));
                plan.addView(progress);
            }
            session.chat.messageList.addView(plan);
            session.widgets.gap(session.chat.messageList, 10);
        }
        boolean framing =
                !modelState.working
                        && "chat".equals(modelState.mode)
                        && AnswerPreferences.asksForPreference(modelState.answerPreferences);
        for (int messageIndex = 0; messageIndex < modelState.messages.size(); messageIndex++) {
            MobileMessage message = modelState.messages.get(messageIndex);
            LinearLayout item = session.widgets.vertical();
            item.setPadding(
                    session.widgets.dp(12),
                    session.widgets.dp(10),
                    session.widgets.dp(12),
                    session.widgets.dp(10));
            if ("user".equals(message.role))
                item.setBackground(session.widgets.shape(session.widgets.raised, 15, false));
            TextView role =
                    session.widgets.text(
                            "user".equals(message.role)
                                    ? activity.getString(R.string.main_you)
                                    : "notice".equals(message.role)
                                            ? activity.getString(R.string.main_connection)
                                            : activity.getString(R.string.main_naadan_ai),
                            12,
                            session.widgets.muted);
            item.addView(role);
            session.widgets.gap(item, 7);
            if (framing
                    && messageIndex == modelState.messages.size() - 1
                    && "assistant".equals(message.role)) {
                item.setBackground(session.widgets.shape(session.widgets.panel, 14, true));
                item.setContentDescription(activity.getString(R.string.main_answer_framing_question));
                TextView question =
                        session.widgets.text(
                                activity.getString(R.string.main_how_would_you_like_me_to_explain),
                                16,
                                session.widgets.ink);
                question.setTypeface(null, Typeface.BOLD);
                item.addView(question);
                TextView hint =
                        session.widgets.text(
                                activity.getString(R.string.main_choose_a_draft_then_send_you_can),
                                12,
                                session.widgets.muted);
                hint.setPadding(0, session.widgets.dp(4), 0, session.widgets.dp(4));
                item.addView(hint);
                for (int index = 0; index < AnswerPreferences.choiceLabels(activity).length - 1; index++) {
                    final String choice = AnswerPreferences.choiceDrafts(activity)[index];
                    Button option =
                            session.widgets.quietButton(
                                    AnswerPreferences.choiceLabels(activity)[index],
                                    view -> session.chat.prepareFollowup(choice));
                    option.setTextSize(13);
                    item.addView(option);
                }
                LinearLayout last = session.widgets.horizontal();
                Button skip =
                        session.widgets.quietButton(
                                activity.getString(R.string.main_skip),
                                view ->
                                        session.chat.prepareFollowup(
                                                AnswerPreferences.choiceDrafts(activity)[3]));
                Button copy =
                        session.widgets.quietButton(
                                activity.getString(R.string.main_copy_question),
                                view -> session.widgets.copy(message.text));
                if (session.widgets.largeText()) {
                    last.setOrientation(LinearLayout.VERTICAL);
                    last.addView(skip, new LinearLayout.LayoutParams(-1, -2));
                    last.addView(copy, new LinearLayout.LayoutParams(-1, -2));
                } else {
                    last.addView(skip, new LinearLayout.LayoutParams(0, -2, 1));
                    last.addView(copy, new LinearLayout.LayoutParams(-2, -2));
                }
                item.addView(last);
            } else if ("assistant".equals(message.role))
                item.addView(
                        new RichMessageView(
                                activity,
                                message.text,
                                session.widgets.ink,
                                session.widgets.muted,
                                session.widgets.raised,
                                session.widgets.line,
                                modelState.visualExpansions));
            else {
                TextView body = session.widgets.text("", 16, session.widgets.ink);
                body.setLineSpacing(session.widgets.dp(4), 1f);
                body.setTextIsSelectable(true);
                body.setText(session.formatter.markdown(message.text));
                body.setMinHeight(session.widgets.dp(48));
                body.setOnLongClickListener(
                        view -> {
                            session.widgets.copy(message.text);
                            session.widgets.notice(activity.getString(R.string.main_message_copied));
                            return true;
                        });
                item.addView(body);
            }
            LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, -2);
            params.setMargins(0, 0, 0, session.widgets.dp(10));
            session.chat.messageList.addView(item, params);
        }
        if (!framing
                && !modelState.messages.isEmpty()
                && "assistant".equals(modelState.messages.get(modelState.messages.size() - 1).role)
                && !modelState.working
                && "chat".equals(modelState.mode)) {
            android.widget.HorizontalScrollView scroll = new android.widget.HorizontalScrollView(activity);
            LinearLayout choices = new LinearLayout(activity);
            String[] labels = {
                activity.getString(R.string.main_explain_simply),
                activity.getString(R.string.main_show_example),
                activity.getString(R.string.main_show_visually),
                activity.getString(R.string.main_quiz_me)
            };
            String[] prompts = {
                activity.getString(R.string.main_explain_the_last_concept_more_simply_with),
                activity.getString(R.string.main_show_a_small_complete_example_of_the),
                activity.getString(R.string.main_explain_the_last_concept_with_a_visual),
                activity.getString(R.string.main_quiz_me_on_the_last_concept_one)
            };
            for (int index = 0; index < labels.length; index++) {
                final String prompt = prompts[index];
                choices.addView(
                        session.widgets.quietButton(
                                labels[index], view -> session.chat.prepareFollowup(prompt)));
            }
            scroll.addView(choices);
            session.chat.messageList.addView(scroll);
        }
        if (session.chat.chatScroll != null)
            session.chat.chatScroll.post(
                    () -> {
                        if (followLatest) session.chat.chatScroll.fullScroll(View.FOCUS_DOWN);
                        else session.chat.chatScroll.scrollTo(0, previousScroll);
                    });
    }
}
