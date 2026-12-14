package ai.naadan.mobile;

import org.json.JSONObject;

import java.io.IOException;

/** ConnectionController responsibilities extracted from the existing activity. */
final class ConnectionController extends MobileComponent {
    ConnectionController(MobileSession session) {
        super(session);
    }

    void checkConnection(boolean report) {
        if (!LocalNetworkAccess.allowed(activity)) return;
        if (session.client == null) {
            if (report) session.connection.showConnect(null);
            return;
        }
        if (modelState.checkingConnection || modelState.searching) return;
        modelState.checkingConnection = true;
        session.chat.renderPhoneState();
        BridgeClient current = session.client;
        session.network.execute(
                () -> {
                    try {
                        JSONObject info = current.request("GET", "/v1/status", null);
                        session.ui(
                                () -> {
                                    if (current != session.client || !LocalNetworkAccess.allowed(activity))
                                        return;
                                    modelState.checkingConnection = false;
                                    session.connectivity.setStatus(
                                            session.connectivity.runtimeStatus(info), true);
                                    session.preferences.loadDefaultPreferences();
                                    if (report)
                                        session.widgets.notice(
                                                activity.getString(R.string.main_laptop_connection_verified));
                                    if (modelState.activeJob != null) session.actions.schedulePoll(0);
                                });
                    } catch (IOException error) {
                        session.ui(
                                () -> {
                                    if (current != session.client || !LocalNetworkAccess.allowed(activity))
                                        return;
                                    modelState.checkingConnection = false;
                                    session.connectivity.setStatus(UiErrors.message(activity, error), false);
                                    if (report) session.widgets.notice(UiErrors.message(activity, error));
                                    if (!(error instanceof BridgeClient.ApiException))
                                        session.connectivity.findLaptop(false);
                                });
                    }
                });
    }

    private boolean discoveryAllowed() {
        return modelState.visible && !modelState.destroyed && LocalNetworkAccess.allowed(activity);
    }

    void findLaptop(boolean extended) {
        if (session.pairing == null || modelState.searching || !discoveryAllowed()) return;
        if (!extended && System.currentTimeMillis() < modelState.nextAutoSearch) return;
        modelState.nextAutoSearch = System.currentTimeMillis() + 60000;
        modelState.searching = true;
        session.connectivity.setStatus(
                activity.getString(R.string.main_finding_your_trusted_laptop_on_wi_fi), false);
        PairingStore.Pairing previous = session.pairing;
        session.network.execute(
                () -> {
                    try {
                        LaptopDiscovery.Found found =
                                LaptopDiscovery.find(activity, previous, extended, this::discoveryAllowed);
                        if (found == null || !discoveryAllowed()) {
                            session.ui(
                                    () -> {
                                        modelState.searching = false;
                                        if (session.pairing != previous || !discoveryAllowed()) return;
                                        session.connectivity.setStatus(
                                                activity.getString(
                                                        R.string
                                                                .main_laptop_unavailable_keep_it_awake_run_connect),
                                                false);
                                        if (extended)
                                            session.widgets.notice(
                                                    activity.getString(
                                                            R.string
                                                                    .main_your_trusted_laptop_was_not_found_in));
                                    });
                            return;
                        }
                        BridgeClient next = new BridgeClient(found.pairing, found.network, 4000, 8000);
                        session.ui(
                                () -> {
                                    modelState.searching = false;
                                    if (session.pairing != previous || !discoveryAllowed()) {
                                        next.close();
                                        return;
                                    }
                                    try {
                                        PairingStore.save(activity, found.pairing);
                                    } catch (IOException error) {
                                        next.close();
                                        session.connectivity.setStatus(
                                                UiErrors.message(activity, error), false);
                                        return;
                                    }
                                    if (session.client != null) session.client.close();
                                    session.pairing = found.pairing;
                                    session.client = next;
                                    modelState.checkingConnection = false;
                                    session.connectivity.setStatus(
                                            session.connectivity.runtimeStatus(found.status), true);
                                    if (modelState.activeJob != null) session.actions.schedulePoll(0);
                                    session.connection.refreshAddress();
                                });
                    } catch (IOException error) {
                        session.ui(
                                () -> {
                                    modelState.searching = false;
                                    if (session.pairing == previous && discoveryAllowed()) {
                                        session.connectivity.setStatus(
                                                UiErrors.message(activity, error), false);
                                        if (extended)
                                            session.widgets.notice(UiErrors.message(activity, error));
                                    }
                                });
                    }
                });
    }

    void setStatus(String value, boolean reachable) {
        modelState.status =
                value == null ? activity.getString(R.string.main_check_your_laptop_connection) : value;
        modelState.laptopReachable = reachable;
        session.chat.renderPhoneState();
        PairingStore.cacheStatus(
                activity,
                reachable
                        ? activity.getString(R.string.main_laptop_reachable)
                        : activity.getString(R.string.main_laptop_unavailable),
                modelState.model);
        NaadanWidgetProvider.updateAll(activity);
    }

    String runtimeStatus(JSONObject info) {
        modelState.model = info.optString("model", modelState.model);
        modelState.engineReady = PhonePresentation.engineAvailable(info);
        return modelState.engineReady
                ? info.optBoolean("busy")
                        ? activity.getString(R.string.main_laptop_is_working, modelState.model)
                        : activity.getString(R.string.main_ready, modelState.model)
                : activity.getString(R.string.main_laptop_connected_local_ai_unavailable)
                        + info.optString(
                                "status_message",
                                activity.getString(R.string.main_check_ai_status_on_your_laptop));
    }
}
