package ai.naadan.mobile;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.os.Bundle;

import org.json.JSONArray;
import org.json.JSONObject;

/** Lifecycle shell; screen widgets and workflows have focused owners. */
public final class MainActivity extends Activity {
    private MobileSession session;

    @Override
    public void onCreate(Bundle saved) {
        super.onCreate(saved);
        session = new MobileSession(this);
        session.lifecycle.create(saved);
    }

    @Override
    protected void onStart() {
        super.onStart();
        session.lifecycle.start();
    }

    @Override
    protected void onStop() {
        session.lifecycle.pause();
        super.onStop();
    }

    @Override
    protected void onDestroy() {
        session.lifecycle.destroy();
        super.onDestroy();
    }

    @Override
    protected void onSaveInstanceState(Bundle state) {
        session.lifecycle.saveInstanceState(state);
        super.onSaveInstanceState(state);
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        session.lifecycle.newIntent(intent);
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode != LocalNetworkAccess.REQUEST) return;
        session.lifecycle.networkPermissionChanged();
        if (grantResults.length > 0 && !LocalNetworkAccess.allowed(this))
            LocalNetworkAccess.offerSettings(this);
    }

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
        return PhonePresentation.phoneStatus(
                context, paired, reachable, engine, cached, checking, searching, active, saving);
    }

    static boolean engineAvailable(JSONObject info) {
        return PhonePresentation.engineAvailable(info);
    }

    static boolean hasSavedWorkResult(String mode, String state, JSONArray steps) {
        return WorkState.hasSavedWorkResult(mode, state, steps);
    }
}
