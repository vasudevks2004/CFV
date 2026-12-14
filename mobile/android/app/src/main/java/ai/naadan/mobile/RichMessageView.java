package ai.naadan.mobile;

import android.annotation.SuppressLint;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.text.SpannableStringBuilder;
import android.text.Spanned;
import android.text.style.StyleSpan;
import android.text.style.TypefaceSpan;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.HorizontalScrollView;
import android.widget.LinearLayout;
import android.widget.TableLayout;
import android.widget.TableRow;
import android.widget.TextView;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/** Bounded native lesson rendering: no HTML execution, JavaScript or remote loads. */
// Constructed with message data and theme colors, never inflated from XML.
@SuppressLint("ViewConstructor")
public final class RichMessageView extends LinearLayout {
    private final int ink, muted, panel, line;
    public RichMessageView(Context context, String source, int ink, int muted, int panel, int line) {
        this(context, source, ink, muted, panel, line, null);
    }
    RichMessageView(Context context, String source, int ink, int muted, int panel, int line, Map<String, Boolean> visualStates) {
        super(context); this.ink = ink; this.muted = muted; this.panel = panel; this.line = line;
        setOrientation(VERTICAL);
        String bounded = source.length() > 128000 ? source.substring(0, 128000) + s(R.string.ui_rich_display_shortened_use_copy_message_for_the_full_response) : source;
        String[] rows = bounded.split("\n", -1); int cursor = 0, blocks = 0;
        while (cursor < rows.length && blocks++ < 240) {
            String value = rows[cursor], trimmed = value.trim();
            if (trimmed.startsWith("```") || trimmed.startsWith("~~~")) {
                char fenceCharacter = trimmed.charAt(0); int fenceLength = 3;
                while (fenceLength < trimmed.length() && trimmed.charAt(fenceLength) == fenceCharacter) fenceLength++;
                String language = trimmed.substring(fenceLength).trim();
                StringBuilder code = new StringBuilder(); boolean firstLine = true; cursor++;
                while (cursor < rows.length && !closingFence(rows[cursor], fenceCharacter, fenceLength)) {
                    if (!firstLine) code.append('\n'); firstLine = false; code.append(rows[cursor++]);
                }
                boolean closed = cursor < rows.length;
                if (closed) cursor++;
                LessonVisualView.Diagram visual = closed && "naadan-visual".equals(language)
                        ? LessonVisualView.parse(code.toString()) : null;
                if (visual != null) {
                    LayoutParams params = new LayoutParams(-1, -2); params.setMargins(0, dp(8), 0, dp(10));
                    String key = code.toString();
                    boolean expanded = visualStates != null && Boolean.TRUE.equals(visualStates.get(key));
                    addView(new LessonVisualView(context, visual, ink, muted, panel, line, expanded, isExpanded -> {
                        if (visualStates == null) return;
                        if (visualStates.size() >= 64 && !visualStates.containsKey(key)) visualStates.remove(visualStates.keySet().iterator().next());
                        visualStates.put(key, isExpanded);
                    }), params);
                } else codeBlock(code.toString(), language);
                continue;
            }
            if (cursor + 1 < rows.length && value.contains("|") && separator(rows[cursor + 1])) {
                List<List<String>> table = new ArrayList<>(); table.add(cells(value)); cursor += 2;
                while (cursor < rows.length && rows[cursor].contains("|") && !rows[cursor].trim().isEmpty() && table.size() < 81) {
                    table.add(cells(rows[cursor++]));
                }
                tableBlock(table); continue;
            }
            if (trimmed.isEmpty()) { cursor++; continue; }
            int heading = 0;
            while (heading < trimmed.length() && heading < 6 && trimmed.charAt(heading) == '#') heading++;
            TextView text = label(value.replaceFirst("^\\s*[-*]\\s+", "• "), 16, ink);
            if (heading > 0 && trimmed.length() > heading && Character.isWhitespace(trimmed.charAt(heading))) {
                text.setText(inline(trimmed.substring(heading).trim())); text.setTextSize(heading == 1 ? 23 : heading == 2 ? 20 : 18);
                text.setTypeface(null, Typeface.BOLD); text.setPadding(0, dp(10), 0, dp(3));
            }
            addView(text, new LayoutParams(-1, -2)); cursor++;
        }
        if (cursor < rows.length) addView(label(s(R.string.ui_rich_more_content_is_available_using_copy_message), 12, muted));
        Button copyMessage = (Button) android.view.LayoutInflater.from(getContext()).inflate(R.layout.ui_action_button, this, false); copyMessage.setText(R.string.copy_message); copyMessage.setAllCaps(false);
        copyMessage.setTextColor(ink); copyMessage.setBackgroundTintList(android.content.res.ColorStateList.valueOf(panel)); copyMessage.setMinHeight(dp(48)); copyMessage.setMinWidth(dp(48)); copyMessage.setTextSize(12); copyMessage.setContentDescription(s(R.string.ui_rich_copy_complete_message));
        copyMessage.setOnClickListener(view -> ((ClipboardManager)getContext().getSystemService(Context.CLIPBOARD_SERVICE))
            .setPrimaryClip(ClipData.newPlainText(s(R.string.ui_rich_naadan_ai_message), source)));
        addView(copyMessage, new LayoutParams(-2, -2));
    }
    private static boolean closingFence(String line, char character, int length) {
        String value = line.trim(); if (value.length() < length) return false;
        for (int index = 0; index < value.length(); index++) if (value.charAt(index) != character) return false;
        return true;
    }
    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }
    private TextView label(String value, int size, int color) {
        TextView result = new TextView(getContext()); result.setText(inline(value)); result.setTextColor(color);
        result.setTextSize(size); result.setTextIsSelectable(true); result.setLineSpacing(dp(3), 1f);
        result.setPadding(0, dp(3), 0, dp(3)); return result;
    }
    private GradientDrawable card() {
        GradientDrawable result = new GradientDrawable(); result.setColor(panel); result.setCornerRadius(dp(10));
        result.setStroke(dp(1), line); return result;
    }
    private void codeBlock(String value, String language) {
        LinearLayout frame = new LinearLayout(getContext()); frame.setOrientation(VERTICAL); frame.setBackground(card());
        frame.setPadding(dp(12), dp(6), dp(12), dp(10));
        LinearLayout header = new LinearLayout(getContext());
        header.addView(label(language.isEmpty() ? s(R.string.ui_rich_code) : language.substring(0, Math.min(32, language.length())), 12, muted), new LayoutParams(0, -2, 1));
        Button copy = (Button) android.view.LayoutInflater.from(getContext()).inflate(R.layout.ui_action_button, this, false); copy.setText(R.string.copy_code); copy.setAllCaps(false); copy.setTextSize(12);
        copy.setTextColor(ink); copy.setBackgroundTintList(android.content.res.ColorStateList.valueOf(panel)); copy.setMinHeight(dp(48)); copy.setMinWidth(dp(48)); copy.setContentDescription(s(R.string.ui_rich_copy_code_example));
        copy.setOnClickListener(view -> ((ClipboardManager)getContext().getSystemService(Context.CLIPBOARD_SERVICE))
            .setPrimaryClip(ClipData.newPlainText(s(R.string.ui_rich_naadan_ai_code), value)));
        header.addView(copy, new LayoutParams(-2, -2)); frame.addView(header);
        HorizontalScrollView scroll = new HorizontalScrollView(getContext());
        TextView code = label("", 14, ink); code.setText(value); code.setTypeface(Typeface.MONOSPACE);
        code.setHorizontallyScrolling(true); scroll.addView(code);
        frame.addView(scroll, new LayoutParams(-1, -2)); LayoutParams params = new LayoutParams(-1, -2);
        params.setMargins(0, dp(8), 0, dp(10)); addView(frame, params);
    }
    private void tableBlock(List<List<String>> values) {
        HorizontalScrollView scroll = new HorizontalScrollView(getContext()); scroll.setContentDescription(s(R.string.ui_rich_comparison_table));
        TableLayout table = new TableLayout(getContext()); table.setBackground(card());
        for (int rowIndex = 0; rowIndex < values.size(); rowIndex++) {
            TableRow row = new TableRow(getContext()); List<String> valuesRow = values.get(rowIndex);
            for (int column = 0; column < Math.min(8, valuesRow.size()); column++) {
                TextView cell = label(valuesRow.get(column), 14, ink); cell.setMinWidth(dp(125)); cell.setMaxWidth(dp(245));
                cell.setPadding(dp(10), dp(9), dp(10), dp(9));
                if (rowIndex == 0) cell.setTypeface(null, Typeface.BOLD);
                row.addView(cell, new TableRow.LayoutParams(-2, -2));
            }
            table.addView(row, new TableLayout.LayoutParams(-2, -2));
        }
        scroll.addView(table, new ViewGroup.LayoutParams(-2, -2)); LayoutParams params = new LayoutParams(-1, -2);
        params.setMargins(0, dp(8), 0, dp(10)); addView(scroll, params);
    }
    static List<String> cells(String row) {
        String value = row.trim(); if (value.startsWith("|")) value = value.substring(1);
        if (value.endsWith("|") && !value.endsWith("\\|")) value = value.substring(0, value.length() - 1);
        ArrayList<String> result = new ArrayList<>(); StringBuilder current = new StringBuilder(); boolean escaped = false, code = false;
        for (char character : value.toCharArray()) {
            if (escaped) { if (character != '|' && character != '\\') current.append('\\'); current.append(character); escaped = false; continue; }
            if (character == '\\' && !code) { escaped = true; continue; }
            if (character == '`') code = !code;
            if (character == '|' && !code) { result.add(current.toString().trim()); current.setLength(0); }
            else current.append(character);
        }
        if (escaped) current.append('\\'); result.add(current.toString().trim()); return result;
    }
    private static boolean separator(String row) {
        List<String> values = cells(row); if (values.size() < 2) return false;
        for (String value : values) if (!value.matches(":?-{3,}:?")) return false; return true;
    }
    private static CharSequence inline(String value) {
        SpannableStringBuilder output = new SpannableStringBuilder(); int cursor = 0;
        while (cursor < value.length()) {
            int bold = value.indexOf("**", cursor), mono = value.indexOf('`', cursor);
            int next = bold < 0 ? mono : mono < 0 ? bold : Math.min(bold, mono);
            if (next < 0) { output.append(value.substring(cursor)); break; }
            boolean strong = next == bold; String marker = strong ? "**" : "`"; int end = value.indexOf(marker, next + marker.length());
            if (end < 0) { output.append(value.substring(cursor)); break; }
            output.append(value.substring(cursor, next)); int start = output.length();
            output.append(value.substring(next + marker.length(), end));
            output.setSpan(strong ? new StyleSpan(Typeface.BOLD) : new TypefaceSpan("monospace"), start, output.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
            cursor = end + marker.length();
        }
        return output;
    }
    private String s(int resource, Object... values) { return values.length == 0 ? getContext().getString(resource) : getContext().getString(resource, values); }

}
