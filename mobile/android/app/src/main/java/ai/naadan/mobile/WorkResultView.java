package ai.naadan.mobile;

import android.app.AlertDialog;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

final class WorkResultView extends MobileComponent {
    WorkResultView(MobileSession session) {
        super(session);
    }

    void showWorkResult() {
        if (!WorkState.hasSavedWorkResult(modelState.mode, modelState.workState, modelState.workSteps)
                || modelState.workResultText.isEmpty()) return;
        final String result = modelState.workResultText;
        ScrollView scroll = new ScrollView(activity);
        LinearLayout body = session.widgets.vertical();
        body.setPadding(
                session.widgets.dp(20),
                session.widgets.dp(8),
                session.widgets.dp(20),
                session.widgets.dp(16));
        body.addView(
                session.widgets.text(
                        activity.getString(R.string.main_the_file_is_saved_on_your_laptop),
                        13,
                        session.widgets.muted));
        session.widgets.gap(body, 12);
        TextView content = session.widgets.text(result, 15, session.widgets.ink);
        content.setTextIsSelectable(true);
        body.addView(content);
        scroll.addView(body);
        new AlertDialog.Builder(session.widgets.context)
                .setTitle(activity.getString(R.string.main_saved_work_result))
                .setView(scroll)
                .setNegativeButton(activity.getString(R.string.main_close), null)
                .setPositiveButton(
                        activity.getString(R.string.main_copy_result),
                        (dialog, which) -> session.widgets.copy(result))
                .show();
    }

    void restoreWork(JSONObject work) {
        if (work == null || !"work".equals(work.optString("mode"))) return;
        modelState.workState = work.optString("state", "");
        modelState.workSteps = work.optJSONArray("steps");
        if (modelState.workSteps == null) modelState.workSteps = new JSONArray();
        modelState.workResultText =
                work.optBoolean("saved")
                                && WorkState.hasSavedWorkResult(
                                        "work", modelState.workState, modelState.workSteps)
                        ? work.optString("result_text", "")
                        : "";
    }
}
