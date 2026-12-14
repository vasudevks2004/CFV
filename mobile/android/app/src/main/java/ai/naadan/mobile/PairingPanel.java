package ai.naadan.mobile;

import android.app.AlertDialog;
import android.content.ClipboardManager;
import android.content.Context;
import android.graphics.Typeface;
import android.text.InputType;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.IOException;

/** Builds the explicit QR/code trust-migration form, preserving its guards. */
final class PairingPanel extends MobileComponent {
    PairingPanel(MobileSession session) {
        super(session);
    }

    private JSONObject verifyLaptop(BridgeClient candidate) throws IOException {
        // Permission may have changed while the user reviewed a certificate change.
        if (!LocalNetworkAccess.allowed(activity))
            throw new IOException(activity.getString(R.string.lan_offline));
        return candidate.request("GET", "/v1/status", null);
    }

    private boolean canPair(PairingStore.Pairing previous) {
        return session.pairing == previous && LocalNetworkAccess.allowed(activity);
    }

    EditText build(LinearLayout layout, String initialCode, android.widget.ScrollView scroll) {
        LinearLayout setup = session.widgets.vertical();
        if (session.pairing != null && initialCode == null) {
            setup.setVisibility(View.GONE);
            layout.addView(
                    session.widgets.quietButton(
                            activity.getString(R.string.main_update_connection_code_or_pair_another_laptop),
                            view ->
                                    setup.setVisibility(
                                            setup.getVisibility() == View.VISIBLE
                                                    ? View.GONE
                                                    : View.VISIBLE)));
        }
        layout.addView(setup);
        LinearLayout steps = session.connection.card();
        session.connection.connectionStep(
                steps,
                "1",
                activity.getString(R.string.main_use_the_same_wi_fi),
                activity.getString(R.string.main_connect_your_phone_and_laptop_to_the));
        session.widgets.gap(steps, 16);
        session.connection.connectionStep(
                steps,
                "2",
                activity.getString(R.string.main_prepare_your_laptop),
                activity.getString(R.string.main_open_naadan_ai_and_choose_connect_phone));
        session.widgets.gap(steps, 16);
        session.connection.connectionStep(
                steps,
                "3",
                activity.getString(R.string.main_connect_this_phone),
                activity.getString(R.string.main_paste_the_code_below_then_tap_connect));
        setup.addView(steps);
        session.widgets.gap(setup, 22);
        TextView field =
                session.widgets.text(
                        activity.getString(R.string.main_paste_connection_code), 14, session.widgets.ink);
        field.setTypeface(null, Typeface.BOLD);
        setup.addView(field);
        session.widgets.gap(setup, 8);
        EditText code = new EditText(activity);
        code.setTextColor(session.widgets.ink);
        code.setHintTextColor(session.widgets.muted);
        code.setTextSize(14);
        code.setHint(activity.getString(R.string.main_connection_code_from_your_laptop));
        code.setInputType(
                InputType.TYPE_CLASS_TEXT
                        | InputType.TYPE_TEXT_FLAG_MULTI_LINE
                        | InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD);
        code.setMinLines(2);
        code.setMaxLines(4);
        code.setPadding(
                session.widgets.dp(14),
                session.widgets.dp(12),
                session.widgets.dp(14),
                session.widgets.dp(12));
        code.setBackground(session.widgets.shape(session.widgets.panel, 14, true));
        code.setSaveEnabled(false);
        code.setContentDescription(activity.getString(R.string.main_laptop_connection_code));
        if (initialCode != null) code.setText(initialCode);
        setup.addView(code);
        setup.addView(
                session.widgets.quietButton(
                        activity.getString(R.string.main_paste_from_clipboard),
                        view -> {
                            ClipboardManager clipboard =
                                    (ClipboardManager) activity.getSystemService(Context.CLIPBOARD_SERVICE);
                            if (clipboard.hasPrimaryClip() && clipboard.getPrimaryClip().getItemCount() > 0)
                                code.setText(clipboard.getPrimaryClip().getItemAt(0).coerceToText(activity));
                            else
                                session.widgets.notice(
                                        activity.getString(
                                                R.string.main_copy_the_connection_code_from_your_laptop));
                        }));
        session.widgets.gap(setup, 6);
        TextView resultLabel =
                session.widgets.text(
                        activity.getString(R.string.main_only_use_a_code_from_your_own),
                        12,
                        session.widgets.muted);
        Button connect =
                session.widgets.button(
                        activity.getString(R.string.main_connect),
                        true,
                        view -> {
                            if (!LocalNetworkAccess.allowed(activity)) {
                                session.connection.refreshPermission();
                                scroll.smoothScrollTo(0, 0);
                                session.widgets.notice(activity.getString(R.string.lan_offline));
                                return;
                            }
                            if (modelState.submitting) {
                                session.widgets.notice(
                                        activity.getString(
                                                R.string.main_wait_for_this_delivery_attempt_to_finish));
                                return;
                            }
                            try {
                                PairingStore.Pairing candidate =
                                        PairingStore.parse(code.getText().toString());
                                BridgeClient next = new BridgeClient(candidate);
                                PairingStore.Pairing startedWith = session.pairing;
                                resultLabel.setText(R.string.connection_connecting);
                                resultLabel.setTextColor(session.widgets.muted);
                                view.setEnabled(false);
                                boolean changedLaptop =
                                        session.pairing != null && !session.pairing.sameIdentity(candidate);
                                boolean credentialRefresh =
                                        session.pairing != null && session.pairing.sameIdentity(candidate);
                                if (changedLaptop && modelState.working) {
                                    next.close();
                                    view.setEnabled(true);
                                    resultLabel.setText(R.string.connection_identity_busy);
                                    return;
                                }
                                if (changedLaptop
                                        && BridgeRecovery.blocksIdentityReplacement(
                                                modelState.draft,
                                                modelState.pendingSubmission != null,
                                                session.offline == null
                                                        ? 0
                                                        : session.offline.outbox().length(),
                                                session.sites != null && session.sites.hasDrafts())) {
                                    next.close();
                                    view.setEnabled(true);
                                    resultLabel.setText(R.string.connection_identity_unsent);
                                    return;
                                }
                                if (changedLaptop && session.sites != null && session.sites.isBusy()) {
                                    next.close();
                                    view.setEnabled(true);
                                    resultLabel.setText(R.string.connection_sites_busy);
                                    return;
                                }
                                Runnable connectNow =
                                        () ->
                                                session.network.execute(
                                                        () -> {
                                                            try {
                                                                JSONObject info = verifyLaptop(next);
                                                                session.ui(
                                                                        () -> {
                                                                            if (!canPair(startedWith)) {
                                                                                next.close();
                                                                                view.setEnabled(true);
                                                                                return;
                                                                            }
                                                                            try {
                                                                                PairingStore.save(
                                                                                        activity, candidate);
                                                                            } catch (IOException error) {
                                                                                next.close();
                                                                                view.setEnabled(true);
                                                                                resultLabel.setText(
                                                                                        UiErrors.message(
                                                                                                activity,
                                                                                                error));
                                                                                return;
                                                                            }
                                                                            if (changedLaptop
                                                                                    && session.sites != null)
                                                                                session.sites.close();
                                                                            if (changedLaptop
                                                                                    && session.offline
                                                                                            != null)
                                                                                session.offline.clear();
                                                                            modelState.pollSerial++;
                                                                            if (session.client != null)
                                                                                session.client.close();
                                                                            session.pairing = candidate;
                                                                            session.client = next;
                                                                            modelState.checkingConnection =
                                                                                    false;
                                                                            code.setText("");
                                                                            if (changedLaptop)
                                                                                session.lifecycle
                                                                                        .initializeSites();
                                                                            if (!credentialRefresh) {
                                                                                modelState.pendingSubmission =
                                                                                        null;
                                                                                PairingStore
                                                                                        .clearPendingRequest(
                                                                                                activity);
                                                                                modelState.messages.clear();
                                                                                modelState.conversationId = 0;
                                                                                modelState.answerPreferences =
                                                                                        AnswerPreferences
                                                                                                .envelope(
                                                                                                        null);
                                                                                modelState.defaultsLoaded =
                                                                                        false;
                                                                                modelState
                                                                                        .preferencesLoadSerial++;
                                                                                if (changedLaptop)
                                                                                    modelState.draft = "";
                                                                                modelState.activeAnswer =
                                                                                        null;
                                                                                modelState.workSteps =
                                                                                        new JSONArray();
                                                                                modelState.cacheReadOnly =
                                                                                        false;
                                                                            }
                                                                            session.cache.saveDraft();
                                                                            session.cache.checkpoint(true);
                                                                            session.connectivity.setStatus(
                                                                                    session.connectivity
                                                                                            .runtimeStatus(
                                                                                                    info),
                                                                                    true);
                                                                            session.chat.showChat();
                                                                            session.preferences
                                                                                    .loadDefaultPreferences();
                                                                            if (credentialRefresh
                                                                                    && modelState.activeJob
                                                                                            != null)
                                                                                session.actions.schedulePoll(
                                                                                        0);
                                                                        });
                                                            } catch (IOException error) {
                                                                next.close();
                                                                session.ui(
                                                                        () -> {
                                                                            view.setEnabled(true);
                                                                            ((Button) view)
                                                                                    .setText(
                                                                                            R.string
                                                                                                    .try_again);
                                                                            resultLabel.setText(
                                                                                    session.connection
                                                                                            .connectionAdvice(
                                                                                                    error));
                                                                            resultLabel.setTextColor(
                                                                                    session.widgets.ink);
                                                                            scroll.post(
                                                                                    () ->
                                                                                            scroll
                                                                                                    .smoothScrollTo(
                                                                                                            0,
                                                                                                            Math
                                                                                                                    .max(
                                                                                                                            0,
                                                                                                                            setup
                                                                                                                                            .getTop()
                                                                                                                                    + resultLabel
                                                                                                                                            .getTop()
                                                                                                                                    - session
                                                                                                                                            .widgets
                                                                                                                                            .dp(
                                                                                                                                                    200))));
                                                                        });
                                                            }
                                                        });
                                if (changedLaptop)
                                    new AlertDialog.Builder(session.widgets.context)
                                            .setTitle(
                                                    activity.getString(
                                                            R.string
                                                                    .main_replace_the_saved_laptop_certificate))
                                            .setMessage(
                                                    activity.getString(
                                                            R.string
                                                                    .main_the_certificate_is_different_this_can_mean))
                                            .setNegativeButton(
                                                    activity.getString(R.string.main_keep_current),
                                                    (dialog, which) -> {
                                                        next.close();
                                                        view.setEnabled(true);
                                                    })
                                            .setPositiveButton(
                                                    activity.getString(R.string.main_trust_this_code),
                                                    (dialog, which) -> connectNow.run())
                                            .show();
                                else connectNow.run();
                            } catch (IOException error) {
                                resultLabel.setText(session.connection.connectionAdvice(error));
                                resultLabel.setTextColor(session.widgets.ink);
                            }
                        });
        setup.addView(connect, new LinearLayout.LayoutParams(-1, -2));
        session.widgets.gap(setup, 12);
        setup.addView(resultLabel);
        return code;
    }
}
