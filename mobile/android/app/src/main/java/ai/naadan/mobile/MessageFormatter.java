package ai.naadan.mobile;

import android.graphics.Typeface;
import android.text.SpannableStringBuilder;
import android.text.Spanned;
import android.text.style.BackgroundColorSpan;
import android.text.style.StyleSpan;
import android.text.style.TypefaceSpan;

/** MessageFormatter responsibilities extracted from the existing activity. */
final class MessageFormatter extends MobileComponent {
    MessageFormatter(MobileSession session) {
        super(session);
    }

    CharSequence markdown(String input) {
        SpannableStringBuilder output = new SpannableStringBuilder();
        boolean code = false;
        for (String original : input.split("\n", -1)) {
            if (original.trim().startsWith("```")) {
                code = !code;
                continue;
            }
            String value =
                    code
                            ? original
                            : original.replaceFirst("^#{1,6}\\s+", "").replaceFirst("^\\s*[-*]\\s+", "• ");
            int start = output.length();
            if (code) {
                output.append(value);
                output.setSpan(
                        new TypefaceSpan("monospace"),
                        start,
                        output.length(),
                        Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
            } else {
                int cursor = 0;
                while (cursor < value.length()) {
                    int bold = value.indexOf("**", cursor), mono = value.indexOf('`', cursor);
                    int next = bold < 0 ? mono : mono < 0 ? bold : Math.min(bold, mono);
                    if (next < 0) {
                        output.append(value.substring(cursor));
                        break;
                    }
                    boolean strong = next == bold;
                    String marker = strong ? "**" : "`";
                    int end = value.indexOf(marker, next + marker.length());
                    if (end < 0) {
                        output.append(value.substring(cursor));
                        break;
                    }
                    output.append(value.substring(cursor, next));
                    int spanStart = output.length();
                    output.append(value.substring(next + marker.length(), end));
                    output.setSpan(
                            strong ? new StyleSpan(Typeface.BOLD) : new TypefaceSpan("monospace"),
                            spanStart,
                            output.length(),
                            Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
                    if (!strong)
                        output.setSpan(
                                new BackgroundColorSpan(session.widgets.raised),
                                spanStart,
                                output.length(),
                                Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
                    cursor = end + marker.length();
                }
            }
            output.append('\n');
        }
        if (output.length() > 0) output.delete(output.length() - 1, output.length());
        return output;
    }
}
