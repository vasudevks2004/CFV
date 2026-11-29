package ai.naadan.mobile;

import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.Context;
import android.os.Bundle;

/** Small, native quick-ask widget; never starts inference from a broadcast. */
public final class AskWidgetProvider extends AppWidgetProvider {
    @Override
    public void onUpdate(Context context, AppWidgetManager manager, int[] ids) {
        NaadanWidgetProvider.updateIds(context, manager, ids, false);
    }

    @Override
    public void onAppWidgetOptionsChanged(Context context, AppWidgetManager manager,
                                         int id, Bundle options) {
        NaadanWidgetProvider.updateIds(context, manager, new int[]{id}, false);
    }
}
