package ai.naadan.mobile;

import android.app.Activity;
import android.app.Instrumentation;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
import android.widget.Spinner;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.lang.reflect.Field;
import java.lang.reflect.Modifier;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicReference;

/** Actual screen/state checks in the isolated quality app; never sends a request. */
final class MobileScreenReviewChecks {
    private final Instrumentation instrumentation;
    private final Activity activity;
    private final MobileSession session;
    private int checks;

    private interface Checked {
        void run() throws Exception;
    }

    private MobileScreenReviewChecks(Instrumentation instrumentation, Activity activity) throws Exception {
        this.instrumentation = instrumentation;
        this.activity = activity;
        require(
                activity.getPackageName().endsWith(".quality"),
                "Screen review requires the isolated quality app");
        require(
                (activity.getApplicationInfo().flags & android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE)
                        != 0,
                "Private screen state may only be inspected in the debug quality build");
        Field field = MainActivity.class.getDeclaredField("session");
        field.setAccessible(true);
        session = (MobileSession) field.get(activity);
        require(
                session != null && session.client == null && session.pairing == null,
                "Screen review must use an unpaired, offline activity");
        require(session.offline != null, "Secure draft storage must be available");
    }

    static int run(Instrumentation instrumentation, Activity activity) throws Exception {
        MobileScreenReviewChecks review = new MobileScreenReviewChecks(instrumentation, activity);
        AtomicReference<Snapshot> original = new AtomicReference<>();
        review.onMain(() -> original.set(new Snapshot(review.session)));
        try {
            review.onMain(review::draftAndFraming);
            review.onMain(review::workAndCache);
            review.onMain(review::unconfirmedDelivery);
            review.onMain(review::preferencesLayout);
            return review.checks;
        } finally {
            review.onMain(() -> original.get().restore(review.session));
        }
    }

    private void draftAndFraming() throws Exception {
        reset();
        MobileState state = session.modelState;
        String existing = "An unsent review draft stays unchanged";
        state.draft = existing;
        session.chat.showChat();
        verifyLayout();
        session.chat.prepareFollowup("A suggested follow-up");
        require(
                existing.equals(state.draft) && existing.contentEquals(session.chat.composer.getText()),
                "Follow-up action replaced an existing draft");
        state.messages.add(new MobileMessage("user", "Explain a concept"));
        state.messages.add(new MobileMessage("assistant", "How would you like me to explain this?"));
        state.answerPreferences =
                AnswerPreferences.envelope(
                        new JSONObject()
                                .put("state", "asked")
                                .put("pending_question", true)
                                .put("profile", AnswerPreferences.defaultProfile()));
        session.chat.showChat();
        verifyLayout();
        TextView choice = find(session.shell.content, AnswerPreferences.choiceLabels(activity)[0]);
        require(choice instanceof Button, "Framing choice must appear after the final assistant question");
        choice.performClick();
        require(existing.equals(state.draft), "A framing choice replaced an existing draft");
        TextView skip = find(session.shell.content, activity.getString(R.string.main_skip));
        require(skip instanceof Button, "Framing question needs a Skip action");
        skip.performClick();
        require(existing.equals(state.draft), "Skip replaced an existing draft");
        session.chat.composer.setText("");
        session.chat.prepareFollowup("Prepared locally, never sent");
        require(
                "Prepared locally, never sent".equals(state.draft),
                "Empty composer did not accept a draft-only follow-up");
        require(
                state.pendingSubmission == null && state.activeJob == null && session.client == null,
                "Draft-only actions started or queued a request");
        session.cache.saveDraft();
        session.cache.checkpoint(true);
        JSONObject durable = new OfflineStore(activity).draft();
        require(
                state.draft.equals(durable.optString("text")) && "chat".equals(durable.optString("mode")),
                "Chat draft did not survive a fresh encrypted store instance");
        state.messages.clear();
        state.answerPreferences = AnswerPreferences.envelope(null);
        reloadStore();
        session.cache.restoreCurrent();
        session.chat.showChat();
        require(
                AnswerPreferences.asksForPreference(state.answerPreferences),
                "Cached framing preference state was lost");
        require(
                find(session.shell.content, AnswerPreferences.choiceLabels(activity)[0]) != null,
                "Cached framing controls did not restore while offline");
        verifyLayout();
    }

    private void workAndCache() throws Exception {
        reset();
        MobileState state = session.modelState;
        state.draft = "An unsent Work draft";
        session.actions.chooseMode("work");
        require(
                "work".equals(state.mode)
                        && "work".equals(new OfflineStore(activity).draft().optString("mode")),
                "Changing to Work did not preserve the draft mode");
        state.workSteps =
                new JSONArray()
                        .put(step("Plan", "finished"))
                        .put(step("Write the draft", "finished"))
                        .put(step("Save the result", "finished"));
        state.workState = "finished";
        state.workResultText = "Isolated saved result";
        state.messages.add(new MobileMessage("user", "Make a local draft"));
        state.messages.add(new MobileMessage("assistant", "The result is saved on the laptop"));
        session.chat.showChat();
        verifyLayout();
        require(
                find(session.shell.content, activity.getString(R.string.main_open_result)) instanceof Button,
                "Saved Work metadata did not expose Open result");
        session.cache.checkpoint(true);
        JSONObject current = new OfflineStore(activity).current();
        require(
                current.optJSONObject("work") != null && current.getJSONObject("work").optBoolean("saved"),
                "Saved Work result metadata did not persist");
        state.workState = "";
        state.workResultText = "";
        state.workSteps = new JSONArray();
        state.messages.clear();
        reloadStore();
        session.cache.restoreCurrent();
        session.chat.showChat();
        require(
                "Isolated saved result".equals(state.workResultText)
                        && WorkState.hasSavedWorkResult(state.mode, state.workState, state.workSteps),
                "Cached Work result did not restore independently of network state");
        verifyLayout();
    }

    private void unconfirmedDelivery() throws Exception {
        reset();
        MobileState state = session.modelState;
        state.pendingSubmission =
                new JSONObject()
                        .put("request_id", UUID.randomUUID().toString())
                        .put("prompt", "Unconfirmed fixture")
                        .put("mode", "chat");
        state.working = true;
        state.retryNeeded = true;
        state.messages.add(new MobileMessage("user", "Unconfirmed fixture"));
        state.messages.add(new MobileMessage("assistant", "Delivery is unconfirmed"));
        session.chat.showChat();
        verifyLayout();
        require(
                session.chat.stopButton.getVisibility() == View.VISIBLE
                        && session.chat.sendButton.getVisibility() == View.VISIBLE,
                "Unconfirmed delivery must expose Cancel retry and Retry controls");
        require(
                activity.getString(R.string.main_retry_the_pending_message)
                        .contentEquals(session.chat.sendButton.getContentDescription()),
                "Retry action needs an accessible description");
    }

    private void reloadStore() throws Exception {
        session.saves.removeCallbacks(session.saveDraftLater);
        if (session.sites != null) session.sites.close();
        session.offline = new OfflineStore(activity);
        session.lifecycle.initializeSites();
    }

    private void preferencesLayout() throws Exception {
        reset();
        session.chat.showChat();
        android.widget.LinearLayout panel = session.widgets.vertical();
        Spinner field =
                session.preferences.preferenceSpinner(
                        panel, "Experience level", AnswerPreferences.levelLabels(activity), 0);
        session.shell.content.removeAllViews();
        session.shell.content.addView(panel, new android.widget.FrameLayout.LayoutParams(-1, -2));
        verifyLayout();
        android.widget.ListView parent = new android.widget.ListView(activity);
        View dropdown = field.getAdapter().getDropDownView(0, null, parent);
        require(
                dropdown.getLayoutParams() == null
                        || dropdown.getLayoutParams() instanceof android.widget.AbsListView.LayoutParams,
                "Dropdown rows must preserve native ListView layout parameters");
        int width = session.widgets.dp(280);
        dropdown.measure(
                View.MeasureSpec.makeMeasureSpec(width, View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED));
        dropdown.layout(0, 0, width, dropdown.getMeasuredHeight());
        require(
                dropdown.getMeasuredHeight() >= session.widgets.dp(48),
                "Dropdown rows need a 48dp touch target at large font sizes");
        if (dropdown instanceof TextView) {
            TextView text = (TextView) dropdown;
            require(
                    text.getLayout() == null
                            || text.getLayout().getHeight()
                                    <= text.getHeight()
                                            - text.getCompoundPaddingTop()
                                            - text.getCompoundPaddingBottom(),
                    "Dropdown labels must wrap instead of clipping");
        }
    }

    private void reset() {
        session.saves.removeCallbacks(session.saveDraftLater);
        MobileState state = session.modelState;
        state.messages.clear();
        state.working = false;
        state.submitting = false;
        state.retryNeeded = false;
        state.pendingSubmission = null;
        state.activeJob = null;
        state.activeAnswer = null;
        state.conversationId = 0;
        state.cacheReadOnly = false;
        state.savingProblem = false;
        state.mode = "chat";
        state.workSteps = new JSONArray();
        state.workState = "";
        state.workResultText = "";
        state.completedStepsExpanded = false;
        state.answerPreferences = AnswerPreferences.envelope(null);
        state.draft = "";
    }

    private void verifyLayout() {
        View root = activity.findViewById(R.id.main_shell);
        int width = session.widgets.dp(320), height = Math.max(root.getHeight(), session.widgets.dp(640));
        root.measure(
                View.MeasureSpec.makeMeasureSpec(width, View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(height, View.MeasureSpec.EXACTLY));
        root.layout(0, 0, width, height);
        controls(root);
    }

    private void controls(View view) {
        if (view.getVisibility() != View.VISIBLE) return;
        if (view instanceof Button || view instanceof EditText || view instanceof Spinner) {
            int minimum = session.widgets.dp(48);
            require(
                    view.getMeasuredHeight() >= minimum && view.getMeasuredWidth() >= minimum,
                    "Chat/Work controls need 48dp targets at 320dp width");
            String text = view instanceof TextView ? ((TextView) view).getText().toString() : "";
            String description =
                    view.getContentDescription() == null ? "" : view.getContentDescription().toString();
            String hint =
                    view instanceof EditText && ((EditText) view).getHint() != null
                            ? ((EditText) view).getHint().toString()
                            : "";
            require(
                    !text.isEmpty() || !description.isEmpty() || !hint.isEmpty(),
                    "Chat/Work control has no accessible label");
            if (view instanceof Button) {
                TextView button = (TextView) view;
                require(
                        button.getLayout() == null
                                || button.getLayout().getHeight()
                                        <= button.getHeight()
                                                - button.getCompoundPaddingTop()
                                                - button.getCompoundPaddingBottom(),
                        "Large-font action label was vertically clipped");
            }
        }
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int index = 0; index < group.getChildCount(); index++) controls(group.getChildAt(index));
        }
    }

    private void onMain(Checked action) throws Exception {
        AtomicReference<Throwable> failure = new AtomicReference<>();
        instrumentation.runOnMainSync(
                () -> {
                    try {
                        action.run();
                    } catch (Throwable error) {
                        failure.set(error);
                    }
                });
        if (failure.get() != null)
            throw new AssertionError("Actual mobile screen verification failed", failure.get());
    }

    private void require(boolean value, String message) {
        if (!value) throw new AssertionError(message);
        checks++;
    }

    private static JSONObject step(String title, String state) throws Exception {
        return new JSONObject().put("title", title).put("state", state);
    }

    private static TextView find(View view, String text) {
        if (view instanceof TextView && text.contentEquals(((TextView) view).getText()))
            return (TextView) view;
        if (view instanceof ViewGroup)
            for (int index = 0; index < ((ViewGroup) view).getChildCount(); index++) {
                TextView result = find(((ViewGroup) view).getChildAt(index), text);
                if (result != null) return result;
            }
        return null;
    }

    private static final class Snapshot {
        final Map<Field, Object> fields = new LinkedHashMap<>();
        final ArrayList<MobileMessage> messages;
        final LinkedHashMap<String, Boolean> expansions;
        final OfflineStore offline;
        final JSONObject draft, current, sites;
        final String mode, job;
        final long conversation;

        Snapshot(MobileSession session) throws Exception {
            for (Field field : MobileState.class.getDeclaredFields())
                if (!Modifier.isStatic(field.getModifiers()) && !Modifier.isFinal(field.getModifiers())) {
                    field.setAccessible(true);
                    fields.put(field, field.get(session.modelState));
                }
            messages = new ArrayList<>(session.modelState.messages);
            expansions = new LinkedHashMap<>(session.modelState.visualExpansions);
            offline = session.offline;
            draft = new JSONObject(offline.draft().toString());
            current = new JSONObject(offline.current().toString());
            sites = offline.sitesState();
            AppPreferences preferences = AppPreferences.from(session.activity);
            mode = preferences.mode();
            job = preferences.activeJob();
            conversation = preferences.conversation();
        }

        void restore(MobileSession session) throws Exception {
            session.saves.removeCallbacks(session.saveDraftLater);
            for (Map.Entry<Field, Object> entry : fields.entrySet())
                entry.getKey().set(session.modelState, entry.getValue());
            session.modelState.messages.clear();
            session.modelState.messages.addAll(messages);
            session.modelState.visualExpansions.clear();
            session.modelState.visualExpansions.putAll(expansions);
            if (session.sites != null) session.sites.close();
            session.offline = offline;
            offline.saveDraft(
                    draft.optString("text", ""),
                    draft.optLong("conversation_id", 0),
                    draft.optString("mode", mode));
            offline.saveCurrent(current);
            offline.saveSitesState(sites);
            session.lifecycle.initializeSites();
            AppPreferences preferences = AppPreferences.from(session.activity);
            preferences.saveMode(mode);
            if (!preferences.trackJob(job, conversation))
                throw new AssertionError("Failed to restore fixture tracking");
            if ("connect".equals(session.modelState.page)) session.connection.showConnect(null);
            else session.chat.showChat();
            session.saves.removeCallbacks(session.saveDraftLater);
            session.activity.getWindow().getDecorView().requestLayout();
        }
    }
}
