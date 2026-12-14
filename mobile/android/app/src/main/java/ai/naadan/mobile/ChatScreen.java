package ai.naadan.mobile;

import android.app.AlertDialog;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.RippleDrawable;
import android.text.Editable;
import android.text.TextWatcher;
import android.view.Gravity;
import android.view.View;
import android.view.inputmethod.EditorInfo;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONObject;

import java.io.IOException;

/** ChatScreen responsibilities extracted from the existing activity. */
final class ChatScreen extends MobileComponent {
    TextView chatStatus;
    LinearLayout messageList;
    ScrollView chatScroll;
    EditText composer;
    Button sendButton, stopButton, answerStyleButton;

    ChatScreen(MobileSession session) {
        super(session);
    }

    void showChat() {
        if (session.sites != null) session.sites.hide();
        modelState.conversationLoadSerial++;
        modelState.page = "chat";
        session.shell.content.removeAllViews();
        session.shell.updateNavigation();
        LinearLayout layout =
                (LinearLayout)
                        android.view.LayoutInflater.from(session.widgets.context)
                                .inflate(R.layout.main_chat, session.shell.content, false);
        LinearLayout tools = layout.findViewById(R.id.main_chat_tools);
        if (session.widgets.largeText()) tools.setOrientation(LinearLayout.VERTICAL);
        chatScroll = layout.findViewById(R.id.main_chat_scroll);
        messageList = layout.findViewById(R.id.main_messages);
        composer = layout.findViewById(R.id.main_composer);
        stopButton = layout.findViewById(R.id.main_stop);
        sendButton = layout.findViewById(R.id.main_send);
        chatStatus = layout.findViewById(R.id.main_chat_status);
        LinearLayout composeCard = layout.findViewById(R.id.main_composer_card);
        composeCard.setBackground(session.widgets.shape(session.widgets.panel, 26, true));
        session.widgets.decorate(stopButton, false);
        session.widgets.decorate(sendButton, true);
        sendButton.setPadding(0, 0, 0, 0);
        if (session.widgets.largeText()) {
            composeCard.setOrientation(LinearLayout.VERTICAL);
            composer.setLayoutParams(new LinearLayout.LayoutParams(-1, -2));
            composeCard.removeView(stopButton);
            composeCard.removeView(sendButton);
            LinearLayout actions = session.widgets.horizontal();
            actions.setGravity(Gravity.END);
            actions.addView(stopButton, new LinearLayout.LayoutParams(-2, -2));
            LinearLayout.LayoutParams send = new LinearLayout.LayoutParams(session.widgets.dp(48), -2);
            send.setMarginStart(session.widgets.dp(8));
            actions.addView(sendButton, send);
            composeCard.addView(actions, new LinearLayout.LayoutParams(-1, -2));
        }
        LinearLayout modes = session.widgets.horizontal();
        modes.setBackground(session.widgets.shape(session.widgets.panel, 14, false));
        for (String value : new String[] {"chat", "work"}) {
            Button select =
                    session.widgets.quietButton(
                            "chat".equals(value)
                                    ? activity.getString(R.string.main_chat)
                                    : activity.getString(R.string.main_work),
                            view -> session.actions.chooseMode(value));
            select.setTextColor(value.equals(modelState.mode) ? session.widgets.ink : session.widgets.muted);
            select.setTypeface(null, value.equals(modelState.mode) ? Typeface.BOLD : Typeface.NORMAL);
            select.setTextSize(13);
            select.setPadding(session.widgets.dp(8), 0, session.widgets.dp(8), 0);
            select.setBackground(
                    new RippleDrawable(
                            ColorStateList.valueOf(session.widgets.line),
                            session.widgets.shape(
                                    value.equals(modelState.mode)
                                            ? session.widgets.raised
                                            : Color.TRANSPARENT,
                                    14,
                                    false),
                            null));
            modes.addView(select, new LinearLayout.LayoutParams(-2, -2));
        }
        tools.addView(modes);
        if (!session.widgets.largeText())
            tools.addView(new View(activity), new LinearLayout.LayoutParams(0, 1, 1));
        if ("chat".equals(modelState.mode)) {
            session.chat.answerStyleButton =
                    session.widgets.quietButton(
                            activity.getString(R.string.main_answer_style),
                            view -> session.preferences.showAnswerPreferences());
            session.chat.answerStyleButton.setTextSize(12);
            session.chat.answerStyleButton.setPadding(session.widgets.dp(8), 0, session.widgets.dp(8), 0);
            session.chat.renderAnswerStyle();
            tools.addView(session.chat.answerStyleButton, new LinearLayout.LayoutParams(-2, -2));
        } else {
            session.chat.answerStyleButton = null;
            tools.addView(
                    session.widgets.quietButton(
                            activity.getString(R.string.main_what_work_does),
                            view ->
                                    new AlertDialog.Builder(session.widgets.context)
                                            .setTitle(activity.getString(R.string.main_what_work_does))
                                            .setMessage(
                                                    activity.getString(
                                                            R.string.main_work_makes_a_plan_writes_a_draft))
                                            .setPositiveButton(activity.getString(R.string.main_got_it), null)
                                            .show()));
        }
        if (modelState.messages.isEmpty()) {
            LinearLayout welcome = session.widgets.vertical();
            welcome.setPadding(
                    session.widgets.dp(8),
                    session.widgets.dp(20),
                    session.widgets.dp(8),
                    session.widgets.dp(16));
            TextView title =
                    session.widgets.text(
                            "work".equals(modelState.mode)
                                    ? activity.getString(R.string.main_what_are_we_working_on)
                                    : activity.getString(R.string.main_how_can_i_help),
                            26,
                            session.widgets.ink);
            title.setTypeface(null, Typeface.BOLD);
            welcome.addView(title);
            session.widgets.gap(welcome, 12);
            welcome.addView(
                    session.widgets.text(
                            "work".equals(modelState.mode)
                                    ? activity.getString(R.string.main_turn_a_request_into_a_plan_a)
                                    : activity.getString(
                                            R.string.main_ask_a_question_write_something_or_explore),
                            15,
                            session.widgets.muted));
            session.widgets.gap(welcome, 22);
            welcome.addView(
                    session.widgets.button(
                            "work".equals(modelState.mode)
                                    ? activity.getString(R.string.main_plan_a_project)
                                    : activity.getString(R.string.main_explore_an_idea),
                            false,
                            view -> {
                                session.chat.prepareFollowup(
                                        "work".equals(modelState.mode)
                                                ? activity.getString(R.string.main_help_me_plan)
                                                : activity.getString(R.string.main_help_me_think_through));
                            }));
            session.chat.messageList.addView(welcome);
        } else session.chat.drawMessages();
        session.chat.composer.setText(modelState.draft);
        session.chat.composer.addTextChangedListener(
                new TextWatcher() {
                    public void beforeTextChanged(CharSequence s, int start, int count, int after) {}

                    public void onTextChanged(CharSequence s, int start, int before, int count) {
                        modelState.draft = s.toString();
                        session.saves.removeCallbacks(session.saveDraftLater);
                        session.saves.postDelayed(session.saveDraftLater, 350);
                    }

                    public void afterTextChanged(Editable value) {}
                });
        session.chat.composer.setOnEditorActionListener(
                (view, action, event) -> {
                    if (action == EditorInfo.IME_ACTION_SEND) {
                        session.actions.send();
                        return true;
                    }
                    return false;
                });
        stopButton.setOnClickListener(view -> session.actions.stop());
        sendButton.setOnClickListener(view -> session.actions.send());
        session.chat.chatStatus.setOnClickListener(
                view -> {
                    if (modelState.cacheReadOnly
                            && modelState.laptopReachable
                            && modelState.engineReady
                            && modelState.conversationId > 0
                            && !modelState.working)
                        session.history.openConversation(modelState.conversationId);
                    else session.connection.showConnect(null);
                });
        session.chat.renderPhoneState();
        session.shell.content.addView(layout, new FrameLayout.LayoutParams(-1, -1));
        session.chat.updateControls();
    }

    void drawMessages() {
        session.transcript.drawMessages();
    }

    void prepareFollowup(String prompt) {
        if (session.chat.composer == null || modelState.working) return;
        String existing = session.chat.composer.getText().toString();
        if (!existing.trim().isEmpty()) {
            session.widgets.notice(activity.getString(R.string.main_your_current_draft_is_safe_send_or));
            return;
        }
        session.chat.composer.setText(AnswerPreferences.draftChoice(existing, prompt));
        session.chat.composer.requestFocus();
    }

    void renderPhoneState() {
        if ("connect".equals(modelState.page) && session.connection.connectionPageState != null) {
            session.connection.connectionPageState.setText(
                    PhonePresentation.phoneStatus(
                            activity,
                            session.pairing != null,
                            modelState.laptopReachable,
                            modelState.engineReady,
                            false,
                            modelState.checkingConnection,
                            modelState.searching,
                            modelState.working,
                            modelState.savingProblem));
            if (session.connection.connectionPageDetail != null) {
                boolean showHelp =
                        !modelState.laptopReachable
                                && !modelState.checkingConnection
                                && !modelState.searching;
                session.connection.connectionPageDetail.setVisibility(showHelp ? View.VISIBLE : View.GONE);
                if (showHelp)
                    session.connection.connectionPageDetail.setText(
                            session.connection.connectionAdvice(new IOException(modelState.status)));
            }
        }
        if (session.chat.chatStatus == null || !"chat".equals(modelState.page)) return;
        boolean cached = modelState.cacheReadOnly && !modelState.messages.isEmpty();
        String label =
                PhonePresentation.phoneStatus(
                        activity,
                        session.pairing != null,
                        modelState.laptopReachable,
                        modelState.engineReady,
                        cached,
                        modelState.checkingConnection,
                        modelState.searching,
                        modelState.working,
                        modelState.savingProblem);
        if (session.sites != null
                && session.sites.isBusy()
                && !modelState.working
                && modelState.laptopReachable
                && modelState.engineReady
                && !modelState.savingProblem) label = session.sites.activeLabel();
        boolean refresh =
                cached
                        && modelState.laptopReachable
                        && modelState.engineReady
                        && !modelState.working
                        && modelState.conversationId > 0;
        if (refresh) label += activity.getString(R.string.main_refresh);
        boolean action =
                refresh || session.pairing == null || !modelState.laptopReachable || !modelState.engineReady;
        session.chat.chatStatus.setClickable(action);
        session.chat.chatStatus.setMinHeight(session.widgets.dp(action ? 48 : 24));
        session.chat.chatStatus.setText(label);
        session.chat.chatStatus.setContentDescription(
                activity.getString(R.string.main_connection_and_chat_status, label));
    }

    void renderAnswerStyle() {
        if (session.chat.answerStyleButton == null) return;
        session.chat.answerStyleButton.setText(R.string.answer_style_button);
        session.chat.answerStyleButton.setContentDescription(
                activity.getString(
                        R.string.main_answer_style_2,
                        AnswerPreferences.label(activity, modelState.answerPreferences)));
        session.chat.answerStyleButton.setEnabled(!modelState.working && !modelState.submitting);
    }

    void showWorkResult() {
        session.workResult.showWorkResult();
    }

    void restoreWork(JSONObject work) {
        session.workResult.restoreWork(work);
    }

    void updateControls() {
        if (!"chat".equals(modelState.page) || session.chat.composer == null) return;
        boolean retry =
                modelState.pendingSubmission != null && modelState.retryNeeded && !modelState.submitting;
        session.chat.composer.setEnabled(!modelState.working);
        session.chat.sendButton.setText(retry ? "↻" : "↑");
        session.chat.sendButton.setContentDescription(
                retry
                        ? activity.getString(R.string.main_retry_the_pending_message)
                        : activity.getString(R.string.main_send_message));
        session.chat.sendButton.setEnabled(
                session.client != null
                        && (!modelState.working || retry)
                        && !modelState.submitting
                        && (session.sites == null || !session.sites.isBusy()));
        session.chat.sendButton.setAlpha(session.chat.sendButton.isEnabled() ? 1f : .4f);
        session.chat.sendButton.setVisibility(!modelState.working || retry ? View.VISIBLE : View.GONE);
        session.chat.stopButton.setText(
                modelState.activeJob == null && modelState.pendingSubmission != null
                        ? activity.getString(R.string.main_cancel_retry)
                        : activity.getString(R.string.main_stop));
        session.chat.stopButton.setVisibility(modelState.working ? View.VISIBLE : View.GONE);
        session.chat.stopButton.setEnabled(
                (modelState.activeJob != null || modelState.pendingSubmission != null)
                        && !modelState.submitting);
        session.chat.renderAnswerStyle();
        session.chat.renderPhoneState();
    }
}
