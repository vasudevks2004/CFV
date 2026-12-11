package ai.naadan.mobile;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.LinkedHashMap;

final class MobileState {
    final ArrayList<MobileMessage> messages = new ArrayList<>();
    final LinkedHashMap<String, Boolean> visualExpansions = new LinkedHashMap<>();
    volatile boolean destroyed, visible;
    long pollSerial,
            checkpointAt,
            draftConversation,
            nextAutoSearch,
            conversationLoadSerial,
            preferencesLoadSerial;
    int pollFailures;
    boolean cacheReadOnly,
            savingProblem,
            searching,
            checkingConnection,
            defaultsLoaded,
            completedStepsExpanded;
    JSONObject answerPreferences, pendingSubmission;
    String workState = "",
            workResultText = "",
            page = "chat",
            draft = "",
            model = "",
            status = "",
            mode = "chat";
    long conversationId;
    String activeJob;
    MobileMessage activeAnswer;
    boolean working, submitting, retryNeeded, laptopReachable;
    boolean engineReady = true;
    JSONArray workSteps;
}
