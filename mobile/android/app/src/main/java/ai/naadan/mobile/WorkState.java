package ai.naadan.mobile;

import org.json.JSONArray;
import org.json.JSONObject;

final class WorkState {
    static boolean hasSavedWorkResult(String mode, String state, JSONArray steps) {
        if (!"work".equals(mode) || !"finished".equals(state) || steps == null) return false;
        for (int index = 0; index < steps.length(); index++) {
            JSONObject step = steps.optJSONObject(index);
            if (step != null
                    && "Save the result".equals(step.optString("title"))
                    && "finished".equals(step.optString("state"))) return true;
        }
        return false;
    }
}
