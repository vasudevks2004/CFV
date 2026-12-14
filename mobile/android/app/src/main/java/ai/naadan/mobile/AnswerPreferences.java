package ai.naadan.mobile;

import org.json.JSONObject;
import android.content.Context;

/** Typed presentation preferences; never personal memory or an instruction to act. */
final class AnswerPreferences {
    static final String[] STYLE_VALUES = {"concise", "guided", "deep"};
    static final String[] STYLE_LABELS = {"Quick answer", "Step by step", "Detailed lesson"};
    static final String[] LENGTH_VALUES = {"brief", "normal", "detailed"};
    static final String[] LENGTH_LABELS = {"Short", "Balanced", "Detailed"};
    static final String[] LEVEL_VALUES = {"beginner", "general", "advanced"};
    static final String[] LEVEL_LABELS = {"Beginner", "General", "Advanced"};
    static final String[] CHOICE_LABELS = {"Quick answer", "Step by step", "Detailed lesson", "Skip"};
    static final String[] CHOICE_DRAFTS = {"Quick answer", "Step by step with examples",
            "Detailed lesson with visuals and practice", "Skip and answer using the default style"};

    private AnswerPreferences() { }

    static JSONObject defaultProfile() {
        try { return new JSONObject().put("style", "guided").put("length", "normal")
                .put("level", "general").put("examples", true).put("visuals", true); }
        catch (Exception error) { throw new IllegalStateException(error); }
    }

    static JSONObject profile(JSONObject envelope) {
        JSONObject source = envelope == null ? null : envelope.optJSONObject("profile");
        JSONObject result = defaultProfile();
        if (source == null) return result;
        try {
            if ((source.length() != 5 && source.length() != 6) || (source.length() == 6 && !source.has("format"))
                    || !(source.opt("examples") instanceof Boolean)
                    || !(source.opt("visuals") instanceof Boolean)
                    || !contains(STYLE_VALUES, source.optString("style"))
                    || !contains(LENGTH_VALUES, source.optString("length"))
                    || !contains(LEVEL_VALUES, source.optString("level"))) return result;
            for (String key : new String[]{"style", "length", "level", "examples", "visuals"}) result.put(key, source.get(key));
            return result;
        } catch (Exception error) { return result; }
    }

    static JSONObject envelope(JSONObject value) {
        try {
            String state = value == null ? "unknown" : value.optString("state", "unknown");
            if (!contains(new String[]{"unknown", "asked", "resolved", "skipped"}, state)) state = "unknown";
            JSONObject result = new JSONObject().put("profile", profile(value)).put("state", state)
                    .put("pending_question", "asked".equals(state) && value != null && value.optBoolean("pending_question"));
            if (value != null && value.optLong("conversation_id", 0) > 0)
                result.put("conversation_id", value.optLong("conversation_id"));
            return result;
        } catch (Exception error) { throw new IllegalStateException(error); }
    }

    static boolean asksForPreference(JSONObject value) {
        return value != null && "asked".equals(value.optString("state")) && value.optBoolean("pending_question");
    }

    static String label(JSONObject value) {
        return STYLE_LABELS[index(STYLE_VALUES, profile(value).optString("style"))];
    }

    static int index(String[] values, String current) {
        for (int index = 0; index < values.length; index++) if (values[index].equals(current)) return index;
        return 1;
    }

    static boolean contains(String[] values, String current) {
        for (String value : values) if (value.equals(current)) return true;
        return false;
    }

    static String draftChoice(String current, String requested) {
        return current == null || current.trim().isEmpty() ? requested : current;
    }
    static String[] styleLabels(Context context) { return context.getResources().getStringArray(R.array.ui_answer_style_labels); }
    static String[] lengthLabels(Context context) { return context.getResources().getStringArray(R.array.ui_answer_length_labels); }
    static String[] levelLabels(Context context) { return context.getResources().getStringArray(R.array.ui_answer_level_labels); }
    static String[] choiceLabels(Context context) { return context.getResources().getStringArray(R.array.ui_answer_choice_labels); }
    static String[] choiceDrafts(Context context) { return context.getResources().getStringArray(R.array.ui_answer_choice_drafts); }
    static String label(Context context, JSONObject value) {
        return styleLabels(context)[index(STYLE_VALUES, profile(value).optString("style"))];
    }

}
