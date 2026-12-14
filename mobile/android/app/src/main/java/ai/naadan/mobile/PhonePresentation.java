package ai.naadan.mobile;

import android.content.Context;

import org.json.JSONObject;

final class PhonePresentation {
    static String phoneStatus(
            Context context,
            boolean paired,
            boolean reachable,
            boolean engine,
            boolean cached,
            boolean checking,
            boolean searching,
            boolean active,
            boolean saving) {
        if (saving) return context.getString(R.string.main_phone_saving_needs_attention_keep_the_app);
        if (!paired) return context.getString(R.string.main_connect_your_laptop_to_send_a_message);
        if (searching)
            return context.getString(R.string.main_finding_your_trusted_laptop)
                    + (cached ? context.getString(R.string.main_saved_copy) : "");
        if (!reachable && checking)
            return context.getString(R.string.main_checking_laptop)
                    + (cached ? context.getString(R.string.main_saved_copy) : "");
        if (!reachable)
            return cached
                    ? context.getString(R.string.main_offline_showing_a_saved_copy)
                    : context.getString(R.string.main_laptop_unavailable_your_draft_is_kept);
        if (!engine)
            return context.getString(R.string.main_ai_unavailable_on_laptop)
                    + (cached ? context.getString(R.string.main_showing_a_saved_copy) : "");
        if (active) return context.getString(R.string.main_working_on_your_laptop);
        return cached
                ? context.getString(R.string.main_live_link_ready_showing_a_saved_copy)
                : context.getString(R.string.main_ready_ai_runs_on_your_laptop);
    }

    static String workStateLabel(Context context, String value) {
        return "working".equals(value)
                ? context.getString(R.string.main_running)
                : "finished".equals(value)
                        ? context.getString(R.string.main_completed)
                        : "failed".equals(value)
                                ? context.getString(R.string.main_failed)
                                : "stopped".equals(value)
                                        ? context.getString(R.string.main_stopped)
                                        : context.getString(R.string.main_queued);
    }

    static boolean engineAvailable(JSONObject info) {
        return info.optBoolean("runtime_ready", true) && info.optBoolean("model_available", true);
    }
}
