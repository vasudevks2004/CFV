package ai.naadan.mobile;

import android.os.Handler;
import android.os.Looper;

import org.json.JSONArray;

import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.ScheduledFuture;

/** Owns collaborators and thread resources; screens own their views. */
final class MobileSession {
    final MainActivity activity;
    final MobileState modelState = new MobileState();
    final ScheduledExecutorService network = Executors.newScheduledThreadPool(2);
    ScheduledFuture<?> polling, heartbeat;
    final Handler saves = new Handler(Looper.getMainLooper());
    final Runnable saveDraftLater;
    OfflineStore offline;
    SitesScreen sites;
    PairingStore.Pairing pairing;
    BridgeClient client;
    final MobileLifecycle lifecycle;
    final MobileWidgets widgets;
    final ConversationCache cache;
    final NavigationShell shell;
    final ChatScreen chat;
    final PreferencesScreen preferences;
    final ChatActions actions;
    final HistoryScreen history;
    final ConnectionScreen connection;
    final ConnectionController connectivity;
    final MessageFormatter formatter;

    final ChatTranscriptView transcript;
    final WorkResultView workResult;
    final ChatTransport transport;
    final OutboxScreen outbox;
    final PairingPanel pairingPanel;

    MobileSession(MainActivity activity) {
        this.activity = activity;
        modelState.answerPreferences = AnswerPreferences.envelope(null);
        modelState.workSteps = new JSONArray();
        modelState.model = activity.getString(R.string.main_local_ai_on_your_laptop);
        modelState.status = activity.getString(R.string.main_connect_your_laptop);
        lifecycle = new MobileLifecycle(this);
        widgets = new MobileWidgets(this);
        cache = new ConversationCache(this);
        shell = new NavigationShell(this);
        chat = new ChatScreen(this);
        preferences = new PreferencesScreen(this);
        actions = new ChatActions(this);
        history = new HistoryScreen(this);
        connection = new ConnectionScreen(this);
        connectivity = new ConnectionController(this);
        formatter = new MessageFormatter(this);
        transcript = new ChatTranscriptView(this);
        workResult = new WorkResultView(this);
        transport = new ChatTransport(this);
        outbox = new OutboxScreen(this);
        pairingPanel = new PairingPanel(this);
        saveDraftLater = cache::saveDraft;
    }

    void ui(Runnable action) {
        if (!modelState.destroyed)
            activity.runOnUiThread(
                    () -> {
                        if (!modelState.destroyed) action.run();
                    });
    }
}
