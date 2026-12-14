package ai.naadan.mobile;

import android.app.AlertDialog;
import android.graphics.Color;
import android.graphics.Typeface;
import android.view.Gravity;
import android.view.View;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.io.IOException;
import java.net.URI;

/** ConnectionScreen responsibilities extracted from the existing activity. */
final class ConnectionScreen extends MobileComponent {
    TextView connectionPageState, connectionPageDetail;
    private LinearLayout permissionCard, networkActions;
    private TextView addressDetails;

    ConnectionScreen(MobileSession session) {
        super(session);
    }

    LinearLayout card() {
        LinearLayout result = session.widgets.vertical();
        result.setPadding(
                session.widgets.dp(16),
                session.widgets.dp(16),
                session.widgets.dp(16),
                session.widgets.dp(16));
        result.setBackground(session.widgets.shape(session.widgets.panel, 18, false));
        return result;
    }

    void connectionStep(LinearLayout parent, String number, String title, String detail) {
        LinearLayout row = session.widgets.horizontal();
        row.setGravity(Gravity.TOP);
        TextView count = session.widgets.text(number, 12, session.widgets.ink);
        count.setGravity(Gravity.CENTER);
        count.setBackground(session.widgets.shape(session.widgets.raised, 14, false));
        row.addView(count, new LinearLayout.LayoutParams(session.widgets.dp(28), session.widgets.dp(28)));
        LinearLayout words = session.widgets.vertical();
        words.setPadding(session.widgets.dp(12), 0, 0, 0);
        TextView heading = session.widgets.text(title, 14, session.widgets.ink);
        heading.setTypeface(null, Typeface.BOLD);
        words.addView(heading);
        TextView description = session.widgets.text(detail, 13, session.widgets.muted);
        description.setLineSpacing(session.widgets.dp(2), 1f);
        words.addView(description);
        row.addView(words, new LinearLayout.LayoutParams(0, -2, 1));
        parent.addView(row);
    }

    String connectionAdvice(IOException error) {
        String message =
                error.getMessage() == null
                        ? activity.getString(R.string.main_the_laptop_could_not_be_reached)
                        : error.getMessage();
        String lower = message.toLowerCase(java.util.Locale.ROOT);
        if (lower.contains("cannot reach")
                || lower.contains("unreachable")
                || lower.contains("took too long")
                || lower.contains("timed out")) {
            return UiErrors.message(activity, error)
                    + activity.getString(R.string.main_keep_naadan_ai_open_on_your_laptop);
        }
        return UiErrors.message(activity, error);
    }

    void refreshPermission() {
        if (!"connect".equals(modelState.page) || permissionCard == null) return;
        boolean allowed = LocalNetworkAccess.allowed(activity);
        permissionCard.setVisibility(allowed ? View.GONE : View.VISIBLE);
        if (networkActions != null) networkActions.setVisibility(allowed ? View.VISIBLE : View.GONE);
        // Update the existing form in place. The pairing code must stay out of saved state.
        session.chat.renderPhoneState();
    }

    private void addPermissionCard(LinearLayout layout) {
        permissionCard = card();
        permissionCard.addView(
                session.widgets.text(activity.getString(R.string.lan_explanation), 14, session.widgets.ink));
        session.widgets.gap(permissionCard, 12);
        permissionCard.addView(
                session.widgets.button(
                        activity.getString(R.string.lan_allow),
                        true,
                        view -> LocalNetworkAccess.request(activity)));
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, -2);
        params.bottomMargin = session.widgets.dp(20);
        layout.addView(permissionCard, params);
    }

    void refreshAddress() {
        if (!"connect".equals(modelState.page) || addressDetails == null || session.pairing == null) return;
        try {
            addressDetails.setText(URI.create(session.pairing.url).getHost());
        } catch (IllegalArgumentException error) {
            addressDetails.setText(R.string.main_your_laptop);
        }
    }

    void showConnect(String initialCode) {
        if (session.sites != null) session.sites.hide();
        modelState.conversationLoadSerial++;
        modelState.page = "connect";
        session.connection.connectionPageState = null;
        session.connection.connectionPageDetail = null;
        networkActions = null;
        addressDetails = null;
        session.shell.content.removeAllViews();
        session.shell.updateNavigation();
        ScrollView scroll = new ScrollView(activity);
        scroll.setClipToPadding(false);
        LinearLayout layout = session.widgets.vertical();
        layout.setPadding(
                session.widgets.dp(20),
                session.widgets.dp(18),
                session.widgets.dp(20),
                session.widgets.dp(24));
        scroll.addView(layout);
        TextView title =
                session.widgets.text(
                        activity.getString(R.string.main_connect_your_laptop), 28, session.widgets.ink);
        title.setTypeface(null, Typeface.BOLD);
        layout.addView(title);
        session.widgets.gap(layout, 10);
        layout.addView(
                session.widgets.text(
                        activity.getString(R.string.main_your_phone_powered_by_the_local_ai),
                        15,
                        session.widgets.muted));
        session.widgets.gap(layout, 22);
        addPermissionCard(layout);
        if (session.pairing != null) {
            LinearLayout paired = session.connection.card();
            TextView saved =
                    session.widgets.text(
                            activity.getString(R.string.main_saved_laptop), 16, session.widgets.ink);
            saved.setTypeface(null, Typeface.BOLD);
            paired.addView(saved);
            session.widgets.gap(paired, 6);
            addressDetails = session.widgets.text("", 13, session.widgets.muted);
            refreshAddress();
            addressDetails.setVisibility(View.GONE);
            paired.addView(
                    session.widgets.quietButton(
                            activity.getString(R.string.main_connection_details),
                            view ->
                                    addressDetails.setVisibility(
                                            addressDetails.getVisibility() == View.VISIBLE
                                                    ? View.GONE
                                                    : View.VISIBLE)));
            paired.addView(addressDetails);
            session.widgets.gap(paired, 8);
            session.connection.connectionPageState =
                    session.widgets.text(
                            PhonePresentation.phoneStatus(
                                    activity,
                                    true,
                                    modelState.laptopReachable,
                                    modelState.engineReady,
                                    false,
                                    modelState.checkingConnection,
                                    modelState.searching,
                                    modelState.working,
                                    modelState.savingProblem),
                            13,
                            session.widgets.muted);
            paired.addView(session.connection.connectionPageState);
            session.widgets.gap(paired, 10);
            session.connection.connectionPageDetail = session.widgets.text("", 12, session.widgets.muted);
            paired.addView(session.connection.connectionPageDetail);
            networkActions = session.widgets.vertical();
            networkActions.addView(
                    session.widgets.button(
                            activity.getString(R.string.main_check_connection),
                            false,
                            view -> session.connectivity.checkConnection(true)));
            networkActions.addView(
                    session.widgets.button(
                            activity.getString(R.string.main_find_laptop_on_wi_fi),
                            false,
                            view -> session.connectivity.findLaptop(true)));
            networkActions.addView(
                    session.widgets.text(
                            activity.getString(R.string.main_finds_your_saved_laptop_on_the_current),
                            12,
                            session.widgets.muted));
            paired.addView(networkActions);
            paired.addView(
                    session.widgets.quietButton(
                            activity.getString(R.string.main_forget_this_laptop),
                            view -> {
                                if (modelState.working || session.sites != null && session.sites.isBusy()) {
                                    session.widgets.notice(
                                            activity.getString(
                                                    R.string.main_finish_or_stop_current_chat_work_and));
                                    return;
                                }
                                new AlertDialog.Builder(session.widgets.context)
                                        .setTitle(activity.getString(R.string.main_forget_this_laptop_2))
                                        .setMessage(
                                                activity.getString(
                                                        R.string
                                                                .main_this_removes_its_phone_cache_drafts_and))
                                        .setNegativeButton(
                                                activity.getString(R.string.main_keep_laptop), null)
                                        .setPositiveButton(
                                                activity.getString(R.string.main_forget),
                                                (dialog, which) -> {
                                                    if (session.client != null) session.client.close();
                                                    session.client = null;
                                                    modelState.checkingConnection = false;
                                                    session.pairing = null;
                                                    modelState.pendingSubmission = null;
                                                    modelState.activeJob = null;
                                                    if (session.sites != null) session.sites.close();
                                                    PairingStore.clear(activity);
                                                    NaadanWidgetProvider.updateAll(activity);
                                                    modelState.status =
                                                            activity.getString(
                                                                    R.string.main_connect_your_laptop);
                                                    modelState.model =
                                                            activity.getString(
                                                                    R.string.main_local_ai_on_your_laptop);
                                                    try {
                                                        session.offline = new OfflineStore(activity);
                                                        modelState.savingProblem = false;
                                                    } catch (IOException error) {
                                                        session.offline = null;
                                                        modelState.savingProblem = true;
                                                    }
                                                    session.lifecycle.initializeSites();
                                                    modelState.draft = "";
                                                    modelState.messages.clear();
                                                    modelState.conversationId = 0;
                                                    modelState.cacheReadOnly = false;
                                                    modelState.answerPreferences =
                                                            AnswerPreferences.envelope(null);
                                                    modelState.defaultsLoaded = false;
                                                    modelState.preferencesLoadSerial++;
                                                    modelState.laptopReachable = false;
                                                    session.chat.renderPhoneState();
                                                    session.connection.showConnect(null);
                                                })
                                        .show();
                            }));
            layout.addView(paired);
            session.widgets.gap(layout, 20);
        }
        refreshPermission();
        EditText code = session.pairingPanel.build(layout, initialCode, scroll);
        session.widgets.gap(layout, 28);
        TextView widgetTitle =
                session.widgets.text(
                        activity.getString(R.string.main_add_to_your_home_screen), 20, session.widgets.ink);
        widgetTitle.setTypeface(null, Typeface.BOLD);
        layout.addView(widgetTitle);
        session.widgets.gap(layout, 8);
        layout.addView(
                session.widgets.text(
                        activity.getString(R.string.main_start_a_chat_or_open_your_workspace),
                        13,
                        session.widgets.muted));
        session.widgets.gap(layout, 14);
        layout.addView(
                session.widgets.button(
                        activity.getString(R.string.main_add_workspace_widget),
                        false,
                        view -> {
                            if (!NaadanWidgetProvider.requestPin(activity, true))
                                session.widgets.notice(
                                        activity.getString(
                                                R.string.main_long_press_your_home_screen_choose_widgets));
                        }));
        session.widgets.gap(layout, 10);
        layout.addView(
                session.widgets.button(
                        activity.getString(R.string.main_add_quick_ask_widget),
                        false,
                        view -> {
                            if (!NaadanWidgetProvider.requestPin(activity, false))
                                session.widgets.notice(
                                        activity.getString(
                                                R.string.main_long_press_your_home_screen_choose_widgets));
                        }));
        session.widgets.gap(layout, 24);
        boolean dark = session.widgets.bg == Color.parseColor("#212121");
        layout.addView(
                session.widgets.quietButton(
                        dark
                                ? activity.getString(R.string.main_appearance_dark_switch_to_light)
                                : activity.getString(R.string.main_appearance_light_switch_to_dark),
                        view -> {
                            String enteredCode = code.getText().toString();
                            AppPreferences.from(activity).saveDark(!dark);
                            session.shell.buildShell();
                            session.connection.showConnect(enteredCode);
                        }));
        session.shell.content.addView(scroll);
    }
}
