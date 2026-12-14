package ai.naadan.mobile;

import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.res.ColorStateList;
import android.content.res.Configuration;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.view.ContextThemeWrapper;
import android.view.Gravity;
import android.view.LayoutInflater;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

/** MobileWidgets responsibilities extracted from the existing activity. */
final class MobileWidgets extends MobileComponent {
    int bg, panel, raised, ink, muted, line, accent, onAccent;
    Context context;

    MobileWidgets(MobileSession session) {
        super(session);
    }

    void appearance(boolean dark) {
        Configuration config = new Configuration(activity.getResources().getConfiguration());
        config.uiMode =
                (config.uiMode & ~Configuration.UI_MODE_NIGHT_MASK)
                        | (dark ? Configuration.UI_MODE_NIGHT_YES : Configuration.UI_MODE_NIGHT_NO);
        ContextThemeWrapper styled = new ContextThemeWrapper(activity, R.style.Theme_Naadan);
        styled.applyOverrideConfiguration(config);
        context = styled;
        bg = context.getColor(R.color.main_background);
        panel = context.getColor(R.color.main_panel);
        raised = context.getColor(R.color.main_raised);
        ink = context.getColor(R.color.main_ink);
        muted = context.getColor(R.color.main_muted);
        line = context.getColor(R.color.main_line);
        accent = context.getColor(R.color.main_accent);
        onAccent = context.getColor(R.color.main_on_accent);
    }

    boolean largeText() {
        return activity.getResources().getConfiguration().fontScale >= 1.3f
                || activity.getResources().getConfiguration().screenWidthDp < 360;
    }

    int dp(float value) {
        return Math.round(value * activity.getResources().getDisplayMetrics().density);
    }

    LinearLayout vertical() {
        LinearLayout layout = new LinearLayout(activity);
        layout.setOrientation(LinearLayout.VERTICAL);
        return layout;
    }

    LinearLayout horizontal() {
        LinearLayout layout = new LinearLayout(activity);
        layout.setGravity(Gravity.CENTER_VERTICAL);
        return layout;
    }

    TextView text(String value, int size, int color) {
        TextView view =
                (TextView)
                        LayoutInflater.from(context)
                                .inflate(R.layout.main_text, session.shell.content, false);
        view.setText(value);
        view.setTextSize(size);
        view.setTextColor(color);
        return view;
    }

    GradientDrawable shape(int color, int radius, boolean border) {
        GradientDrawable drawable = new GradientDrawable();
        drawable.setColor(color);
        drawable.setCornerRadius(session.widgets.dp(radius));
        if (border) drawable.setStroke(session.widgets.dp(1), session.widgets.line);
        return drawable;
    }

    Button button(String title, boolean primary, View.OnClickListener action) {
        Button view =
                (Button)
                        LayoutInflater.from(context)
                                .inflate(R.layout.ui_action_button, session.shell.content, false);
        view.setText(title);
        view.setTextSize(14);
        view.setAllCaps(false);
        decorate(view, primary);
        view.setOnClickListener(action);
        return view;
    }

    void decorate(Button view, boolean primary) {
        view.setTextColor(primary ? session.widgets.onAccent : session.widgets.ink);
        view.setBackground(
                new RippleDrawable(
                        ColorStateList.valueOf(session.widgets.line),
                        session.widgets.shape(
                                primary ? session.widgets.accent : Color.TRANSPARENT, 14, !primary),
                        null));
        view.setStateListAnimator(null);
        view.setElevation(0);
        view.setMinWidth(dp(48));
        view.setMinimumWidth(dp(48));
        view.setPadding(
                session.widgets.dp(16), session.widgets.dp(9), session.widgets.dp(16), session.widgets.dp(9));
        view.setMinHeight(session.widgets.dp(48));
        view.setMinimumHeight(session.widgets.dp(48));
    }

    Button quietButton(String title, View.OnClickListener action) {
        Button result = session.widgets.button(title, false, action);
        result.setBackground(
                new RippleDrawable(
                        ColorStateList.valueOf(session.widgets.raised),
                        session.widgets.shape(Color.TRANSPARENT, 12, false),
                        null));
        result.setTextColor(session.widgets.muted);
        return result;
    }

    void gap(LinearLayout parent, int height) {
        View view = new View(activity);
        parent.addView(view, new LinearLayout.LayoutParams(1, session.widgets.dp(height)));
    }

    void notice(String value) {
        Toast.makeText(activity, value, Toast.LENGTH_LONG).show();
    }

    void copy(String value) {
        ((ClipboardManager) activity.getSystemService(Context.CLIPBOARD_SERVICE))
                .setPrimaryClip(
                        ClipData.newPlainText(activity.getString(R.string.main_naadan_ai_message), value));
    }
}
