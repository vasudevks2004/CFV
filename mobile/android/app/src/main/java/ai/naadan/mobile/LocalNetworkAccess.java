package ai.naadan.mobile;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;
import android.widget.Toast;

import java.util.function.BooleanSupplier;

/** Android 17 gates laptop traffic separately from the saved TLS identity. */
final class LocalNetworkAccess {
    static final int REQUEST = 1407;

    private LocalNetworkAccess() {}

    static boolean permitted(int sdk, BooleanSupplier granted) {
        return sdk < 37 || granted.getAsBoolean();
    }

    static boolean allowed(Context context) {
        return permitted(Build.VERSION.SDK_INT, () ->
                Build.VERSION.SDK_INT >= 37
                        && context.checkSelfPermission(Manifest.permission.ACCESS_LOCAL_NETWORK)
                        == PackageManager.PERMISSION_GRANTED);
    }

    /** Only called by a tap on the Connect screen. A heartbeat must never prompt. */
    static void request(Activity activity) {
        if (Build.VERSION.SDK_INT >= 37 && !allowed(activity)) {
            activity.requestPermissions(new String[]{Manifest.permission.ACCESS_LOCAL_NETWORK}, REQUEST);
        }
    }

    static void offerSettings(Activity activity) {
        if (Build.VERSION.SDK_INT < 37 || allowed(activity) || activity.isFinishing()
                || activity.isDestroyed()
                || activity.shouldShowRequestPermissionRationale(Manifest.permission.ACCESS_LOCAL_NETWORK)) {
            return;
        }
        new AlertDialog.Builder(activity)
                .setTitle(R.string.lan_offline)
                .setMessage(R.string.lan_settings_help)
                .setNegativeButton(R.string.lan_stay_offline, null)
                .setPositiveButton(R.string.lan_settings, (dialog, which) -> {
                    Uri app = Uri.fromParts("package", activity.getPackageName(), null);
                    try {
                        activity.startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, app));
                    } catch (ActivityNotFoundException unavailable) {
                        Toast.makeText(activity, R.string.lan_settings_help, Toast.LENGTH_LONG).show();
                    }
                }).show();
    }
}
