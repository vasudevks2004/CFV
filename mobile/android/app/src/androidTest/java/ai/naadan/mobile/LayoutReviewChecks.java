package ai.naadan.mobile;

import android.app.Activity;
import android.app.Instrumentation;
import android.content.Context;
import android.content.res.Configuration;
import android.graphics.Color;
import android.view.ContextThemeWrapper;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
import android.widget.Spinner;
import android.widget.TextView;

import java.util.concurrent.atomic.AtomicReference;

/** Isolated layout checks; no network, pairing changes or device setting writes. */
final class LayoutReviewChecks {
    private final Instrumentation instrumentation;
    private int checks;

    private LayoutReviewChecks(Instrumentation instrumentation) {
        this.instrumentation = instrumentation;
    }

    static int run(Instrumentation instrumentation, Activity activity) throws Exception {
        LayoutReviewChecks review = new LayoutReviewChecks(instrumentation);
        review.onMain(() -> review.targets(activity.getWindow().getDecorView()));
        for (boolean dark : new boolean[] {false, true}) {
            for (float scale : new float[] {1f, 2f}) {
                review.onMain(() -> review.components(activity, dark, scale));
            }
        }
        return review.checks + SitesRecoveryReview.run(instrumentation, activity);
    }

    static int verifyTargets(Instrumentation instrumentation, View view) throws Exception {
        LayoutReviewChecks review = new LayoutReviewChecks(instrumentation);
        review.onMain(
                () -> {
                    measure(view, view.getContext());
                    review.targets(view);
                });
        return review.checks;
    }

    private void onMain(Runnable operation) throws Exception {
        AtomicReference<Throwable> failure = new AtomicReference<>();
        instrumentation.runOnMainSync(
                () -> {
                    try {
                        operation.run();
                    } catch (Throwable error) {
                        failure.set(error);
                    }
                });
        if (failure.get() != null)
            throw new AssertionError("Android layout verification failed", failure.get());
    }

    private void components(Activity activity, boolean dark, float scale) {
        Configuration configuration = new Configuration(activity.getResources().getConfiguration());
        configuration.fontScale = scale;
        configuration.uiMode =
                (configuration.uiMode & ~Configuration.UI_MODE_NIGHT_MASK)
                        | (dark ? Configuration.UI_MODE_NIGHT_YES : Configuration.UI_MODE_NIGHT_NO);
        Context context =
                new ContextThemeWrapper(
                        activity.createConfigurationContext(configuration), R.style.Theme_Naadan);
        int ink = dark ? 0xffececec : 0xff202123;
        int muted = dark ? 0xffa5a5a5 : 0xff63666b;
        int panel = dark ? 0xff2d2f31 : 0xfff4f5f7;
        int line = dark ? 0xff55575b : 0xffc8c9cb;
        int background = dark ? 0xff212121 : Color.WHITE;
        check(contrast(ink, background) >= 4.5, "Body text contrast must meet 4.5:1");
        check(contrast(muted, background) >= 4.5, "Secondary text contrast must meet 4.5:1");
        String source =
                "# Review\nSource text stays available.\n```java\nint value = 1;\n```\n"
                        + "| First | Second |\n| --- | --- |\n| One | Two |\n"
                        + "```naadan-visual\n{\"version\":1,\"title\":\"Review flow\",\"flows\":["
                        + "{\"title\":\"First flow\",\"steps\":[\"Input\",\"Process\",\"Result\"],\"note\":\"Saved result\"},"
                        + "{\"title\":\"Second flow\",\"steps\":[\"Request\",\"Destination\"],\"note\":\"Next page\"}]}\n```";
        RichMessageView lesson = new RichMessageView(context, source, ink, muted, panel, line);
        measure(lesson, context);
        targets(lesson);
        TextView code = find(lesson, "int value = 1;");
        check(
                code != null && code.getContentDescription() == null,
                "A generic accessibility label must not replace the actual code text");
        TextView expand =
                find(
                        lesson,
                        context.getResources().getQuantityString(R.plurals.ui_expand_diagram_count, 5, 5));
        check(expand instanceof Button, "Long diagram must have an accessible Expand action");
        expand.performClick();
        measure(lesson, context);
        targets(lesson);
        check(
                find(lesson, "Input") != null && find(lesson, "Destination") != null,
                "Expanded diagrams must retain every step");
        check(
                find(lesson, context.getString(R.string.ui_collapse_diagram)) != null,
                "Expanded diagram must offer Collapse");
    }

    private void targets(View view) {
        if (view.getVisibility() != View.VISIBLE) return;
        if (view instanceof Button || view instanceof EditText || view instanceof Spinner) {
            int minimum = Math.round(48 * view.getResources().getDisplayMetrics().density);
            check(
                    view.getMeasuredHeight() >= minimum && view.getMeasuredWidth() >= minimum,
                    "Interactive controls must have at least 48dp touch targets");
            String text = view instanceof TextView ? ((TextView) view).getText().toString() : "";
            String hint =
                    view instanceof EditText && ((EditText) view).getHint() != null
                            ? ((EditText) view).getHint().toString()
                            : "";
            String description =
                    view.getContentDescription() == null ? "" : view.getContentDescription().toString();
            check(
                    !text.isEmpty() || !hint.isEmpty() || !description.isEmpty(),
                    "Controls need an accessible label");
            if (!text.isEmpty() && text.codePoints().noneMatch(Character::isLetterOrDigit)) {
                check(!description.isEmpty(), "Icon-only actions need a meaningful content description");
            }
            if (view instanceof TextView) {
                TextView field = (TextView) view;
                if (field.getLayout() != null)
                    check(
                            field.getLayout().getHeight()
                                    <= field.getMeasuredHeight()
                                            - field.getCompoundPaddingTop()
                                            - field.getCompoundPaddingBottom(),
                            "Large-font action labels must not be vertically clipped");
            }
        }
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int index = 0; index < group.getChildCount(); index++) targets(group.getChildAt(index));
        }
    }

    private static void measure(View view, Context context) {
        int width = Math.round(320 * context.getResources().getDisplayMetrics().density);
        view.measure(
                View.MeasureSpec.makeMeasureSpec(width, View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED));
        view.layout(0, 0, width, view.getMeasuredHeight());
    }

    private static TextView find(View view, String text) {
        if (view instanceof TextView && text.equals(((TextView) view).getText().toString()))
            return (TextView) view;
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int index = 0; index < group.getChildCount(); index++) {
                TextView result = find(group.getChildAt(index), text);
                if (result != null) return result;
            }
        }
        return null;
    }

    private void check(boolean value, String message) {
        if (!value) throw new AssertionError(message);
        checks++;
    }

    private static double contrast(int first, int second) {
        double a = luminance(first), b = luminance(second);
        return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
    }

    private static double luminance(int color) {
        double[] channels = {Color.red(color) / 255.0, Color.green(color) / 255.0, Color.blue(color) / 255.0};
        for (int index = 0; index < channels.length; index++) {
            channels[index] =
                    channels[index] <= 0.04045
                            ? channels[index] / 12.92
                            : Math.pow((channels[index] + 0.055) / 1.055, 2.4);
        }
        return channels[0] * 0.2126 + channels[1] * 0.7152 + channels[2] * 0.0722;
    }
}
