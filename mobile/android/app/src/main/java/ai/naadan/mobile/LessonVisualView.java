package ai.naadan.mobile;

import android.annotation.SuppressLint;
import android.content.Context;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.util.JsonReader;
import android.util.JsonToken;
import android.view.Gravity;
import android.view.View;
import android.text.TextUtils;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.io.IOException;
import java.io.StringReader;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.function.Consumer;

/** Bounded, declarative lesson flows. Every label is literal native text. */
// Constructed with validated diagram data, never inflated from an XML layout.
@SuppressLint("ViewConstructor")
public final class LessonVisualView extends LinearLayout {
    private LinearLayout detail, summary;
    private Button expandButton;
    private boolean expanded;
    private int stepCount;
    static final int MAX_SOURCE = 32768;
    static final class Flow {
        final String title, note;
        final List<String> steps;
        Flow(String title, List<String> steps, String note) {
            this.title = title; this.steps = Collections.unmodifiableList(new ArrayList<>(steps)); this.note = note;
        }
    }
    static final class Diagram {
        final String title;
        final List<Flow> flows;
        Diagram(String title, List<Flow> flows) { this.title = title; this.flows = Collections.unmodifiableList(new ArrayList<>(flows)); }
    }

    public LessonVisualView(Context context, Diagram diagram, int ink, int muted, int panel, int line) {
        this(context, diagram, ink, muted, panel, line, false, null);
    }

    LessonVisualView(Context context, Diagram diagram, int ink, int muted, int panel, int line,
                     boolean initiallyExpanded, Consumer<Boolean> changed) {
        super(context); setOrientation(VERTICAL);
        setPadding(dp(12), dp(12), dp(12), dp(12));
        setBackground(shape(panel, line, 14));
        TextView title = text(diagram.title, 18, ink); title.setTypeface(null, Typeface.BOLD);
        addView(title, new LayoutParams(-1, -2));
        summary = new LinearLayout(context); summary.setOrientation(VERTICAL);
        detail = new LinearLayout(context); detail.setOrientation(VERTICAL);
        addView(summary, new LayoutParams(-1, -2)); addView(detail, new LayoutParams(-1, -2));
        int index = 0;
        for (Flow flow : diagram.flows) {
            stepCount += flow.steps.size();
            TextView overview = text(flow.title + ": " + flow.steps.get(0) + " → " + flow.steps.get(flow.steps.size() - 1), 14, ink);
            overview.setMaxLines(3); overview.setEllipsize(TextUtils.TruncateAt.END); overview.setPadding(0, dp(9), 0, dp(2));
            summary.addView(overview, new LayoutParams(-1, -2));
            if (!flow.note.isEmpty()) {
                TextView note = text(flow.note, 12, muted); note.setMaxLines(2); note.setEllipsize(TextUtils.TruncateAt.END);
                summary.addView(note, new LayoutParams(-1, -2));
            }
            int accent = index++ % 2 == 0 ? 0xff36a873 : 0xff4a8def;
            LinearLayout card = new LinearLayout(context); card.setOrientation(VERTICAL);
            card.setPadding(dp(12), dp(12), dp(12), dp(12));
            card.setBackground(shape(blend(panel, ink, 0.035f), line, 12));
            TextView heading = text(flow.title, 17, ink); heading.setTypeface(null, Typeface.BOLD);
            heading.setPadding(0, 0, 0, dp(10)); card.addView(heading, new LayoutParams(-1, -2));
            for (int step = 0; step < flow.steps.size(); step++) {
                if (step > 0) {
                    TextView arrow = text("↓", 24, muted); arrow.setGravity(Gravity.CENTER);
                    arrow.setContentDescription(s(R.string.ui_next_step)); card.addView(arrow, new LayoutParams(-1, -2));
                }
                TextView node = text(flow.steps.get(step), 15, ink);
                node.setGravity(Gravity.CENTER); node.setPadding(dp(12), dp(12), dp(12), dp(12));
                node.setMinHeight(dp(48)); node.setContentDescription(s(R.string.ui_step_description, step + 1, flow.steps.get(step)));
                boolean last = step == flow.steps.size() - 1;
                node.setBackground(shape(last ? blend(panel, accent, 0.12f) : panel, last ? accent : line, 9));
                card.addView(node, new LayoutParams(-1, -2));
            }
            if (!flow.note.isEmpty()) {
                TextView note = text(flow.note, 13, muted); note.setPadding(0, dp(10), 0, 0);
                card.addView(note, new LayoutParams(-1, -2));
            }
            LayoutParams params = new LayoutParams(-1, -2); params.topMargin = dp(12); detail.addView(card, params);
        }
        boolean compact = diagram.flows.size() > 1 || stepCount > 4;
        if (compact) {
            expandButton = (Button) android.view.LayoutInflater.from(context).inflate(R.layout.ui_action_button, this, false); expandButton.setAllCaps(false); expandButton.setTextSize(13);
            expandButton.setBackgroundTintList(android.content.res.ColorStateList.valueOf(panel)); expandButton.setMinHeight(dp(48)); expandButton.setMinWidth(dp(48)); expandButton.setTextColor(ink);
            expandButton.setOnClickListener(view -> { setExpanded(!expanded); if (changed != null) changed.accept(expanded); });
            addView(expandButton, new LayoutParams(-1, -2)); setExpanded(initiallyExpanded);
        } else {
            expanded = true; summary.setVisibility(View.GONE);
        }
    }

    boolean isExpanded() { return expanded; }

    private void setExpanded(boolean value) {
        expanded = value; detail.setVisibility(value ? View.VISIBLE : View.GONE);
        summary.setVisibility(value ? View.GONE : View.VISIBLE);
        expandButton.setText(value ? s(R.string.ui_collapse_diagram) : getResources().getQuantityString(R.plurals.ui_expand_diagram_count, stepCount, stepCount));
        expandButton.setContentDescription(value ? s(R.string.ui_collapse_diagram) : s(R.string.ui_expand_diagram));
        requestLayout();
    }

    private TextView text(String value, int size, int color) {
        TextView text = new TextView(getContext()); text.setText(value); text.setTextSize(size); text.setTextColor(color);
        text.setTextIsSelectable(true); text.setLineSpacing(dp(2), 1f); text.setIncludeFontPadding(true);
        return text;
    }
    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }
    private GradientDrawable shape(int fill, int stroke, int radius) {
        GradientDrawable shape = new GradientDrawable(); shape.setColor(fill); shape.setCornerRadius(dp(radius));
        shape.setStroke(dp(1), stroke); return shape;
    }
    private static int blend(int first, int second, float amount) {
        int red = Math.round(((first >> 16) & 255) * (1 - amount) + ((second >> 16) & 255) * amount);
        int green = Math.round(((first >> 8) & 255) * (1 - amount) + ((second >> 8) & 255) * amount);
        int blue = Math.round((first & 255) * (1 - amount) + (second & 255) * amount);
        return 0xff000000 | red << 16 | green << 8 | blue;
    }

    static Diagram parse(String source) {
        if (source == null || source.startsWith("\ufeff") || source.codePointCount(0, source.length()) > MAX_SOURCE) return null;
        try (JsonReader reader = new JsonReader(new StringReader(source))) {
            reader.setLenient(false); reader.beginObject();
            Set<String> keys = new HashSet<>(); String title = null; List<Flow> flows = null; boolean version = false;
            while (reader.hasNext()) {
                String key = reader.nextName(); if (!keys.add(key)) return null;
                switch (key) {
                    case "version":
                        if (reader.peek() != JsonToken.NUMBER || !"1".equals(reader.nextString())) return null;
                        version = true; break;
                    case "title": title = string(reader, 80, false); break;
                    case "flows":
                        flows = new ArrayList<>(); reader.beginArray();
                        while (reader.hasNext()) {
                            if (flows.size() == 3) return null;
                            Flow flow = flow(reader); if (flow == null) return null; flows.add(flow);
                        }
                        reader.endArray(); if (flows.isEmpty()) return null; break;
                    default: return null;
                }
            }
            reader.endObject();
            return version && title != null && flows != null && reader.peek() == JsonToken.END_DOCUMENT
                    ? new Diagram(title, flows) : null;
        } catch (IOException | IllegalStateException | IllegalArgumentException error) { return null; }
    }
    private static Flow flow(JsonReader reader) throws IOException {
        reader.beginObject(); Set<String> keys = new HashSet<>(); String title = null, note = null; List<String> steps = null;
        while (reader.hasNext()) {
            String key = reader.nextName(); if (!keys.add(key)) return null;
            switch (key) {
                case "title": title = string(reader, 80, false); break;
                case "note": note = string(reader, 240, true); break;
                case "steps":
                    steps = new ArrayList<>(); reader.beginArray();
                    while (reader.hasNext()) { if (steps.size() == 6) return null; steps.add(string(reader, 120, false)); }
                    reader.endArray(); if (steps.size() < 2) return null; break;
                default: return null;
            }
        }
        reader.endObject(); return title != null && note != null && steps != null ? new Flow(title, steps, note) : null;
    }
    private static String string(JsonReader reader, int maximum, boolean allowEmpty) throws IOException {
        if (reader.peek() != JsonToken.STRING) throw new IOException("Expected diagram text");
        String value = reader.nextString();
        boolean visible = false;
        for (int offset = 0; offset < value.length();) {
            int point = value.codePointAt(offset); offset += Character.charCount(point);
            if (!Character.isWhitespace(point) && !Character.isSpaceChar(point) && point != 0x85) visible = true;
        }
        if ((!allowEmpty && !visible) || value.codePointCount(0, value.length()) > maximum)
            throw new IOException("Diagram text is outside its display limit");
        for (int index = 0; index < value.length(); index++) {
            char character = value.charAt(index);
            if (character < 32 && character != '\n' && character != '\t') throw new IOException("Invalid diagram text");
            if (Character.isHighSurrogate(character)) {
                if (index + 1 >= value.length() || !Character.isLowSurrogate(value.charAt(index + 1)))
                    throw new IOException("Invalid diagram Unicode");
                index++;
            } else if (Character.isLowSurrogate(character)) throw new IOException("Invalid diagram Unicode");
        }
        return value;
    }
    private String s(int resource, Object... values) { return values.length == 0 ? getContext().getString(resource) : getContext().getString(resource, values); }

}
