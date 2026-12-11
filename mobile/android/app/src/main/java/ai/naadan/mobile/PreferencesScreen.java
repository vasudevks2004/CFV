package ai.naadan.mobile;

import android.app.AlertDialog;
import android.content.res.ColorStateList;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ArrayAdapter;
import android.widget.CheckBox;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;

import org.json.JSONObject;

import java.io.IOException;

/** PreferencesScreen responsibilities extracted from the existing activity. */
final class PreferencesScreen extends MobileComponent {
    PreferencesScreen(MobileSession session) {
        super(session);
    }

    Spinner preferenceSpinner(LinearLayout parent, String label, String[] labels, int selected) {
        LinearLayout row = session.widgets.horizontal();
        boolean large = session.widgets.largeText();
        if (large) row.setOrientation(LinearLayout.VERTICAL);
        TextView title = session.widgets.text(label, 13, session.widgets.ink);
        row.addView(
                title,
                large ? new LinearLayout.LayoutParams(-1, -2) : new LinearLayout.LayoutParams(0, -2, .85f));
        Spinner field = new Spinner(session.widgets.context);
        field.setContentDescription(label);
        field.setMinimumHeight(session.widgets.dp(48));
        field.setMinimumWidth(session.widgets.dp(48));
        ArrayAdapter<String> options =
                new ArrayAdapter<String>(activity, android.R.layout.simple_spinner_item, labels) {
                    @Override
                    public View getView(int position, View recycled, ViewGroup parent) {
                        TextView view = (TextView) super.getView(position, recycled, parent);
                        view.setTextColor(session.widgets.ink);
                        view.setTextSize(14);
                        view.setSingleLine(false);
                        view.setMinHeight(session.widgets.dp(48));
                        wrapText(view);
                        return view;
                    }

                    @Override
                    public View getDropDownView(int position, View recycled, ViewGroup parent) {
                        TextView view = (TextView) super.getDropDownView(position, recycled, parent);
                        view.setTextColor(session.widgets.ink);
                        view.setBackgroundColor(session.widgets.panel);
                        view.setMinHeight(session.widgets.dp(48));
                        view.setSingleLine(false);
                        wrapText(view);
                        return view;
                    }
                };
        options.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        field.setAdapter(options);
        field.setBackgroundTintList(ColorStateList.valueOf(session.widgets.muted));
        field.setPopupBackgroundDrawable(session.widgets.shape(session.widgets.panel, 12, true));
        field.setSelection(selected);
        row.addView(
                field,
                large ? new LinearLayout.LayoutParams(-1, -2) : new LinearLayout.LayoutParams(0, -2, 1.25f));
        parent.addView(row, new LinearLayout.LayoutParams(-1, -2));
        return field;
    }

    private void wrapText(TextView view) {
        ViewGroup.LayoutParams params = view.getLayoutParams();
        if (params != null) {
            params.width = ViewGroup.LayoutParams.MATCH_PARENT;
            params.height = ViewGroup.LayoutParams.WRAP_CONTENT;
            view.setLayoutParams(params);
        }
    }

    CheckBox preferenceCheck(LinearLayout parent, String label, boolean checked) {
        CheckBox field = new CheckBox(activity);
        field.setText(label);
        field.setTextColor(session.widgets.ink);
        field.setTextSize(13);
        field.setButtonTintList(
                new ColorStateList(
                        new int[][] {new int[] {android.R.attr.state_checked}, new int[] {}},
                        new int[] {session.widgets.accent, session.widgets.muted}));
        field.setMinHeight(session.widgets.dp(48));
        field.setChecked(checked);
        parent.addView(field);
        return field;
    }

    void showAnswerPreferences() {
        if (modelState.working || modelState.submitting) {
            session.widgets.notice(
                    activity.getString(R.string.main_finish_the_current_response_before_changing_its));
            return;
        }
        if (session.client == null || !modelState.laptopReachable) {
            session.preferences.preferenceDialog(
                    modelState.answerPreferences, modelState.conversationId, false);
            return;
        }
        final long id = modelState.conversationId, serial = ++modelState.preferencesLoadSerial;
        final BridgeClient current = session.client;
        session.network.execute(
                () -> {
                    try {
                        JSONObject result =
                                current.request(
                                        "GET",
                                        id == 0
                                                ? "/v1/preferences"
                                                : "/v1/conversations/" + id + "/preferences",
                                        null);
                        session.ui(
                                () -> {
                                    if (serial != modelState.preferencesLoadSerial
                                            || current != session.client
                                            || modelState.conversationId != id
                                            || modelState.working) return;
                                    modelState.answerPreferences = AnswerPreferences.envelope(result);
                                    session.chat.renderAnswerStyle();
                                    session.cache.checkpoint(true);
                                    if (id == 0) session.preferences.cacheDefaultPreferences(result);
                                    session.preferences.preferenceDialog(
                                            modelState.answerPreferences, id, true);
                                });
                    } catch (IOException error) {
                        session.ui(
                                () -> {
                                    if (serial != modelState.preferencesLoadSerial
                                            || current != session.client
                                            || modelState.conversationId != id
                                            || modelState.working) return;
                                    session.widgets.notice(
                                            error instanceof BridgeClient.ApiException
                                                            && ((BridgeClient.ApiException) error).status
                                                                    == 404
                                                    ? activity.getString(
                                                            R.string.main_update_naadan_ai_on_your_laptop_to)
                                                    : UiErrors.message(activity, error));
                                });
                    }
                });
    }

    void preferenceDialog(JSONObject envelope, long id, boolean connected) {
        JSONObject profile = AnswerPreferences.profile(envelope);
        boolean wasAsked = AnswerPreferences.asksForPreference(envelope);
        ScrollView scroll = new ScrollView(activity);
        LinearLayout fields = session.widgets.vertical();
        fields.setPadding(
                session.widgets.dp(16), session.widgets.dp(4), session.widgets.dp(16), session.widgets.dp(4));
        fields.setBackgroundColor(session.widgets.bg);
        scroll.addView(fields);
        TextView scope =
                session.widgets.text(
                        activity.getString(R.string.main_for_this_chat_a_later_message_can),
                        12,
                        session.widgets.muted);
        scope.setPadding(0, 0, 0, session.widgets.dp(8));
        fields.addView(scope);
        Spinner style =
                session.preferences.preferenceSpinner(
                        fields,
                        activity.getString(R.string.main_answer_style_3),
                        AnswerPreferences.styleLabels(activity),
                        AnswerPreferences.index(AnswerPreferences.STYLE_VALUES, profile.optString("style")));
        Spinner length =
                session.preferences.preferenceSpinner(
                        fields,
                        activity.getString(R.string.main_answer_length),
                        AnswerPreferences.lengthLabels(activity),
                        AnswerPreferences.index(
                                AnswerPreferences.LENGTH_VALUES, profile.optString("length")));
        Spinner level =
                session.preferences.preferenceSpinner(
                        fields,
                        activity.getString(R.string.main_experience_level),
                        AnswerPreferences.levelLabels(activity),
                        AnswerPreferences.index(AnswerPreferences.LEVEL_VALUES, profile.optString("level")));
        CheckBox examples =
                session.preferences.preferenceCheck(
                        fields,
                        activity.getString(R.string.main_include_examples),
                        profile.optBoolean("examples", true));
        CheckBox visuals =
                session.preferences.preferenceCheck(
                        fields,
                        activity.getString(R.string.main_include_diagrams_when_helpful),
                        profile.optBoolean("visuals", true));
        CheckBox defaults =
                session.preferences.preferenceCheck(
                        fields, activity.getString(R.string.main_use_for_new_chats), false);
        final int[] previousStyle = {style.getSelectedItemPosition()};
        style.setOnItemSelectedListener(
                new android.widget.AdapterView.OnItemSelectedListener() {
                    @Override
                    public void onItemSelected(
                            android.widget.AdapterView<?> parent, View selected, int position, long row) {
                        if (position == previousStyle[0]) return;
                        previousStyle[0] = position;
                        length.setSelection(
                                AnswerPreferences.index(
                                        AnswerPreferences.LENGTH_VALUES,
                                        position == 0 ? "brief" : position == 2 ? "detailed" : "normal"));
                        examples.setChecked(position != 0);
                        visuals.setChecked(position != 0);
                    }

                    @Override
                    public void onNothingSelected(android.widget.AdapterView<?> parent) {}
                });
        TextView result =
                session.widgets.text(
                        connected
                                ? ""
                                : activity.getString(R.string.main_connect_your_laptop_to_save_changes),
                        12,
                        session.widgets.muted);
        fields.addView(result);
        TextView title =
                session.widgets.text(
                        activity.getString(R.string.main_answer_style_3), 18, session.widgets.ink);
        title.setTypeface(null, Typeface.BOLD);
        title.setPadding(
                session.widgets.dp(16),
                session.widgets.dp(14),
                session.widgets.dp(16),
                session.widgets.dp(8));
        AlertDialog dialog =
                new AlertDialog.Builder(session.widgets.context)
                        .setCustomTitle(title)
                        .setView(scroll)
                        .setNegativeButton(activity.getString(R.string.main_cancel), null)
                        .setPositiveButton(activity.getString(R.string.main_save), null)
                        .create();
        dialog.setOnShowListener(
                ignored -> {
                    dialog.getWindow().setBackgroundDrawable(new ColorDrawable(session.widgets.bg));
                    dialog.getButton(AlertDialog.BUTTON_POSITIVE)
                            .setTextColor(
                                    new ColorStateList(
                                            new int[][] {
                                                new int[] {android.R.attr.state_enabled}, new int[] {}
                                            },
                                            new int[] {session.widgets.ink, session.widgets.muted}));
                    dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setTextColor(session.widgets.muted);
                    dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(connected);
                    dialog.getButton(AlertDialog.BUTTON_POSITIVE)
                            .setOnClickListener(
                                    view -> {
                                        if (modelState.working
                                                || modelState.submitting
                                                || modelState.conversationId != id
                                                || session.client == null) {
                                            result.setText(R.string.answer_preferences_changed);
                                            return;
                                        }
                                        try {
                                            JSONObject chosen =
                                                    new JSONObject()
                                                            .put(
                                                                    "style",
                                                                    AnswerPreferences.STYLE_VALUES[
                                                                            style.getSelectedItemPosition()])
                                                            .put(
                                                                    "length",
                                                                    AnswerPreferences.LENGTH_VALUES[
                                                                            length.getSelectedItemPosition()])
                                                            .put(
                                                                    "level",
                                                                    AnswerPreferences.LEVEL_VALUES[
                                                                            level.getSelectedItemPosition()])
                                                            .put("examples", examples.isChecked())
                                                            .put("visuals", visuals.isChecked());
                                            JSONObject body =
                                                    new JSONObject()
                                                            .put(
                                                                    "conversation_id",
                                                                    id == 0 ? JSONObject.NULL : id)
                                                            .put("profile", chosen)
                                                            .put("use_for_new_chats", defaults.isChecked());
                                            final boolean useForNew = defaults.isChecked();
                                            final BridgeClient current = session.client;
                                            view.setEnabled(false);
                                            result.setText(R.string.answer_preferences_saving);
                                            dialog.setCancelable(false);
                                            dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(false);
                                            session.network.execute(
                                                    () -> {
                                                        try {
                                                            JSONObject saved =
                                                                    current.request(
                                                                            "POST", "/v1/preferences", body);
                                                            session.ui(
                                                                    () -> {
                                                                        if (current != session.client
                                                                                || modelState.conversationId
                                                                                        != id
                                                                                || modelState.working
                                                                                || modelState.submitting) {
                                                                            dialog.dismiss();
                                                                            return;
                                                                        }
                                                                        long updatedId =
                                                                                saved.optLong(
                                                                                        "conversation_id",
                                                                                        id);
                                                                        if (id == 0 && updatedId > 0)
                                                                            modelState.conversationId =
                                                                                    updatedId;
                                                                        modelState.answerPreferences =
                                                                                AnswerPreferences.envelope(
                                                                                        saved);
                                                                        if (useForNew)
                                                                            session.preferences
                                                                                    .cacheDefaultPreferences(
                                                                                            saved);
                                                                        session.cache.saveDraft();
                                                                        session.cache.checkpoint(true);
                                                                        dialog.dismiss();
                                                                        session.chat.showChat();
                                                                        if (wasAsked) {
                                                                            session.chat.prepareFollowup(
                                                                                    activity.getString(
                                                                                            R.string
                                                                                                    .main_answer_my_previous_question));
                                                                            session.widgets.notice(
                                                                                    activity.getString(
                                                                                            R.string
                                                                                                    .main_style_saved_press_send_to_continue_your));
                                                                        } else
                                                                            session.widgets.notice(
                                                                                    activity.getString(
                                                                                            R.string
                                                                                                    .main_answer_style_saved_for_this_chat));
                                                                    });
                                                        } catch (IOException error) {
                                                            session.ui(
                                                                    () -> {
                                                                        if (current != session.client
                                                                                || modelState.conversationId
                                                                                        != id) {
                                                                            dialog.dismiss();
                                                                            return;
                                                                        }
                                                                        view.setEnabled(true);
                                                                        dialog.setCancelable(true);
                                                                        dialog.getButton(
                                                                                        AlertDialog
                                                                                                .BUTTON_NEGATIVE)
                                                                                .setEnabled(true);
                                                                        result.setText(
                                                                                UiErrors.message(
                                                                                        activity, error));
                                                                    });
                                                        }
                                                    });
                                        } catch (Exception error) {
                                            result.setText(R.string.answer_preferences_unavailable);
                                        }
                                    });
                });
        dialog.show();
    }

    void cacheDefaultPreferences(JSONObject value) {
        if (session.offline == null) return;
        try {
            session.offline.saveDefaultPreferences(value);
        } catch (IOException error) {
            session.cache.savingFailed(error);
        }
    }

    void loadDefaultPreferences() {
        if (modelState.defaultsLoaded
                || modelState.conversationId != 0
                || session.client == null
                || modelState.working
                || !modelState.laptopReachable) return;
        modelState.defaultsLoaded = true;
        final BridgeClient current = session.client;
        session.network.execute(
                () -> {
                    try {
                        JSONObject value = current.request("GET", "/v1/preferences", null);
                        session.ui(
                                () -> {
                                    if (current != session.client
                                            || modelState.conversationId != 0
                                            || modelState.working) return;
                                    modelState.answerPreferences = AnswerPreferences.envelope(value);
                                    session.preferences.cacheDefaultPreferences(value);
                                    session.chat.renderAnswerStyle();
                                    session.cache.checkpoint(true);
                                });
                    } catch (IOException error) {
                        /* Existing laptop versions retain Chat compatibility. */
                    }
                });
    }
}
