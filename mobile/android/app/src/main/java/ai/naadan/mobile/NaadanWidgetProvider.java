package ai.naadan.mobile;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Bundle;
import android.text.format.DateUtils;
import android.view.View;
import android.widget.RemoteViews;

/** Home-screen workspace actions with an explicitly dated, local status cache. */
public class NaadanWidgetProvider extends AppWidgetProvider {
    private static final String CACHE = "naadan_widget_status";

    @Override
    public void onUpdate(Context context, AppWidgetManager manager, int[] ids) {
        updateIds(context, manager, ids, true);
    }

    @Override
    public void onAppWidgetOptionsChanged(Context context, AppWidgetManager manager,
                                         int id, Bundle options) {
        updateIds(context, manager, new int[]{id}, true);
    }

    /** Refresh both widget types after a pairing/status change, without network work. */
    public static void updateAll(Context context) {
        Context app = context.getApplicationContext();
        AppWidgetManager manager = AppWidgetManager.getInstance(app);
        updateIds(app, manager, manager.getAppWidgetIds(
                new ComponentName(app, NaadanWidgetProvider.class)), true);
        updateIds(app, manager, manager.getAppWidgetIds(
                new ComponentName(app, AskWidgetProvider.class)), false);
    }

    /** Ask a supporting launcher to show its normal Add widget confirmation. */
    public static boolean requestPin(Context context, boolean workspace) {
        AppWidgetManager manager = AppWidgetManager.getInstance(context);
        if (!manager.isRequestPinAppWidgetSupported()) {
            return false;
        }
        ComponentName provider = new ComponentName(context,
                workspace ? NaadanWidgetProvider.class : AskWidgetProvider.class);
        try {
            return manager.requestPinAppWidget(provider, null, null);
        } catch (IllegalStateException | SecurityException unavailable) {
            return false;
        }
    }

    static void updateIds(Context context, AppWidgetManager manager, int[] ids,
                          boolean workspace) {
        SharedPreferences cache = context.getSharedPreferences(CACHE, Context.MODE_PRIVATE);
        boolean paired = cache.getBoolean("paired", false);
        String model = cache.getString("model", "");
        String status = cache.getString("status", "");
        long checked = cache.getLong("checked_at", 0L);
        for (int id : ids) {
            RemoteViews views = new RemoteViews(context.getPackageName(), workspace
                    ? R.layout.naadan_widget_workspace : R.layout.quick_widget_ask);
            if (workspace) {
                String summary = statusSummary(paired, status, checked, System.currentTimeMillis());
                views.setTextViewText(R.id.naadan_widget_status, summary);
                String detail = !paired || model == null || model.isEmpty()
                        ? "AI runs on your laptop" : shortText(model, 55);
                views.setTextViewText(R.id.naadan_widget_model, detail);
                String lastChecked = paired && checked > 0L
                        ? "Last checked " + DateUtils.formatDateTime(context, checked,
                                DateUtils.FORMAT_SHOW_DATE | DateUtils.FORMAT_SHOW_TIME
                                        | DateUtils.FORMAT_ABBREV_ALL)
                        : "No connection check yet";
                views.setTextViewText(R.id.naadan_widget_checked, lastChecked);
                views.setOnClickPendingIntent(R.id.naadan_widget_root,
                        open(context, id, "connect", 0));
                views.setOnClickPendingIntent(R.id.naadan_widget_new_chat,
                        open(context, id, "new_chat", 1));
                views.setOnClickPendingIntent(R.id.naadan_widget_chats,
                        open(context, id, "history", 2));
                views.setOnClickPendingIntent(R.id.naadan_widget_connect,
                        open(context, id, "connect", 3));
                int height = manager.getAppWidgetOptions(id)
                        .getInt(AppWidgetManager.OPTION_APPWIDGET_MIN_HEIGHT, 140);
                views.setViewVisibility(R.id.naadan_widget_model,
                        height < 135 ? View.GONE : View.VISIBLE);
            } else {
                views.setTextViewText(R.id.quick_widget_subtitle,
                        paired ? "Start a new chat" : "Connect, then ask");
                views.setOnClickPendingIntent(R.id.quick_widget_root,
                        open(context, id, paired ? "new_chat" : "connect", 4));
            }
            manager.updateAppWidget(id, views);
        }
    }

    private static String shortText(String text, int limit) {
        String oneLine = text.replace('\n', ' ').replace('\r', ' ');
        return oneLine.length() <= limit ? oneLine : oneLine.substring(0, limit - 1) + "…";
    }

    static String statusSummary(boolean paired, String status, long checked, long now) {
        if (!paired) return "Connect your laptop";
        if (checked <= 0 || now < checked || now - checked > 120000) return "Status may have changed · tap to check";
        return status == null || status.isEmpty() ? "Open app to check laptop" : status;
    }

    private static PendingIntent open(Context context, int widgetId, String action, int slot) {
        Intent intent = new Intent(context, MainActivity.class)
                .setAction("ai.naadan.mobile.WIDGET_" + action)
                .putExtra("action", action)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP
                        | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        return PendingIntent.getActivity(context, widgetId * 8 + slot, intent,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }
}
