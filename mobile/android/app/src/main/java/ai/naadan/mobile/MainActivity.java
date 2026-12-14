package ai.naadan.mobile;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.content.res.Configuration;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.graphics.drawable.ColorDrawable;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.Editable;
import android.text.InputType;
import android.text.TextUtils;
import android.text.SpannableStringBuilder;
import android.text.Spanned;
import android.text.TextWatcher;
import android.text.style.BackgroundColorSpan;
import android.text.style.StyleSpan;
import android.text.style.TypefaceSpan;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.view.inputmethod.EditorInfo;
import android.widget.Button;
import android.widget.ArrayAdapter;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;
import android.widget.Toast;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.IOException;
import java.net.URI;
import java.util.ArrayList;
import java.util.UUID;
import java.util.LinkedHashMap;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledFuture;
import java.util.concurrent.TimeUnit;

/** Native phone companion. Inference and durable chat history remain on the paired laptop. */
public final class MainActivity extends Activity {
    private final ScheduledExecutorService network = Executors.newScheduledThreadPool(2);
    private final ArrayList<Message> messages = new ArrayList<>();
    private final LinkedHashMap<String, Boolean> visualExpansions = new LinkedHashMap<>();
    private volatile boolean destroyed, visible;
    private long pollSerial;
    private ScheduledFuture<?> polling;
    private ScheduledFuture<?> heartbeat;
    private final Handler saves = new Handler(Looper.getMainLooper());
    private final Runnable saveDraftLater = this::saveDraft;
    private OfflineStore offline;
    private SitesScreen sites;
    private boolean cacheReadOnly, savingProblem;
    private long checkpointAt;
    private long draftConversation;
    private int pollFailures;
    private boolean searching, checkingConnection;
    private long nextAutoSearch;
    private long conversationLoadSerial;
    private PairingStore.Pairing pairing;
    private BridgeClient client;
    private boolean lanAllowed;
    private View lanPrompt, lanActions;
    private TextView savedAddress;
    private Button connectButton;
    private FrameLayout content;
    private TextView headerTitle, chatStatus, connectionPageState, connectionPageDetail;
    private ImageView brandLogo;
    private Button backButton;
    private LinearLayout messageList;
    private ScrollView chatScroll;
    private EditText composer;
    private Button sendButton, stopButton, answerStyleButton;
    private JSONObject answerPreferences = AnswerPreferences.envelope(null);
    private boolean defaultsLoaded;
    private long preferencesLoadSerial;
    private String workState = "";
    private String workResultText = "";
    private boolean completedStepsExpanded;
    private String page = "chat", draft = "", model = "Local AI on your laptop", status = "Connect your laptop";
    private long conversationId;
    private String activeJob;
    private Message activeAnswer;
    private JSONObject pendingSubmission;
    private boolean working, submitting, retryNeeded;
    private boolean laptopReachable;
    private boolean engineReady = true;
    private String mode = "chat";
    private JSONArray workSteps = new JSONArray();
    private int bg, panel, raised, ink, muted, line, accent, onAccent;

    private static final class Message {
        final String role;
        String text;
        Message(String role, String text) { this.role = role; this.text = text; }
    }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        mode = getSharedPreferences("naadan_ui", MODE_PRIVATE).getString("mode", "chat");
        getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
        try {
            offline = new OfflineStore(this);
            answerPreferences = offline.defaultPreferences();
            JSONObject savedDraft = offline.draft(); draft = savedDraft.optString("text", "");
            draftConversation = savedDraft.optLong("conversation_id", 0);
            mode = savedDraft.optString("mode", mode);
        } catch (IOException error) { savingProblem = true; status = error.getMessage(); }
        if (state != null) draft = state.getString("draft", draft);
        pairing = PairingStore.load(this);
        lanAllowed = LocalNetworkAccess.allowed(this);
        if (pairing != null) {
            model = PairingStore.cachedModel(this);
            if (lanAllowed) openSavedConnection();
        }
        pendingSubmission = PairingStore.loadPendingRequest(this);
        activeJob = getSharedPreferences("naadan_ui", MODE_PRIVATE).getString("job", null);
        conversationId = getSharedPreferences("naadan_ui", MODE_PRIVATE).getLong("conversation", 0);
        if (activeJob == null && pendingSubmission == null && !draft.isEmpty()) conversationId = draftConversation;
        restoreCurrent();
        buildShell();
        initializeSites();
        if (pairing == null) showConnect(null);
        else if (pendingSubmission != null) {
            conversationId = pendingSubmission.optLong("conversation_id", 0);
            if (messages.isEmpty()) messages.add(new Message("user", pendingSubmission.optString("prompt")));
            if (!messages.isEmpty() && "assistant".equals(messages.get(messages.size() - 1).role)) activeAnswer = messages.get(messages.size() - 1);
            else { activeAnswer = new Message("assistant", "Delivery is unconfirmed. Tap retry to check the same request."); messages.add(activeAnswer); }
            working = true;
            retryNeeded = true;
            showChat();
        } else if (activeJob != null) {
            working = true;
            if (!messages.isEmpty() && "assistant".equals(messages.get(messages.size() - 1).role)) activeAnswer = messages.get(messages.size() - 1);
            else { activeAnswer = new Message("assistant", "Checking saved task progress…"); messages.add(activeAnswer); }
            showChat();
        } else showChat();
        handleIntent(getIntent());
    }

    private void initializeSites() {
        sites = new SitesScreen(new SitesScreen.Host() {
            public Activity activity() { return MainActivity.this; }
            public BridgeClient client() { return client; }
            public String identity() { return pairing == null ? "unpaired" : pairing.fingerprint; }
            public boolean canStart() { return !working && !submitting && pendingSubmission == null; }
            public void jobChanged() { updateControls(); renderPhoneState(); }
            public int background() { return bg; } public int panel() { return panel; }
            public int ink() { return ink; } public int muted() { return muted; } public int line() { return line; }
        }, offline);
    }

    private void showSites() {
        if (sites == null) return;
        conversationLoadSerial++; saveDraft(); checkpoint(true); page = "sites"; content.removeAllViews(); updateNavigation();
        content.addView(sites.show(), new FrameLayout.LayoutParams(-1, -1));
    }

    private void openSavedConnection() {
        if (pairing == null || client != null || !LocalNetworkAccess.allowed(this)) return;
        try {
            client = new BridgeClient(pairing);
            status = "Checking laptop…";
        } catch (IOException error) { status = error.getMessage(); }
    }

    // Permission changes affect the transport only. Keep the current editor, cached
    // messages, drafts and unconfirmed requests. Never submit on a permission grant.
    private void refreshLanAccess() {
        boolean granted = LocalNetworkAccess.allowed(this);
        if (destroyed || granted == lanAllowed) return;
        lanAllowed = granted;
        if (!granted) {
            pollSerial++;
            if (polling != null) polling.cancel(false);
            if (client != null) client.close();
            client = null;
            laptopReachable = checkingConnection = searching = false;
            status = getString(R.string.lan_offline);
        } else {
            openSavedConnection();
            if (visible && client != null) {
                checkConnection(false);
                if (activeJob != null) schedulePoll(0);
                if (sites != null) sites.resume();
            }
        }
        updateLanControls();
        updateControls();
        renderPhoneState();
    }

    private void updateLanControls() {
        if (lanPrompt != null) lanPrompt.setVisibility(lanAllowed ? View.GONE : View.VISIBLE);
        if (lanActions != null) lanActions.setVisibility(lanAllowed ? View.VISIBLE : View.GONE);
        if (connectButton != null) connectButton.setEnabled(lanAllowed);
    }

    @Override public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(requestCode, permissions, results);
        if (requestCode != LocalNetworkAccess.REQUEST) return;
        refreshLanAccess();
        if (results.length > 0 && !LocalNetworkAccess.allowed(this)) LocalNetworkAccess.offerSettings(this);
    }

    @Override protected void onResume() {
        super.onResume();
        refreshLanAccess();
    }

    @Override protected void onStart() {
        super.onStart();
        refreshLanAccess();
        visible = true;
        if (client != null) { laptopReachable = false; checkConnection(false); }
        heartbeat = network.scheduleWithFixedDelay(() -> ui(() -> {
            if (visible && client != null && activeJob == null) checkConnection(false);
        }), 20, 20, TimeUnit.SECONDS);
        if (activeJob != null) schedulePoll(0);
        if (sites != null) sites.resume();
    }

    @Override protected void onStop() {
        visible = false;
        saves.removeCallbacks(saveDraftLater); saveDraft(); checkpoint(true);
        if (polling != null) polling.cancel(false);
        if (heartbeat != null) heartbeat.cancel(false);
        if (sites != null) sites.pause();
        super.onStop();
    }

    @Override protected void onDestroy() {
        destroyed = true; visible = false; pollSerial++;
        saves.removeCallbacksAndMessages(null);
        if (polling != null) polling.cancel(true);
        if (client != null) client.close();
        if (sites != null) sites.close();
        network.shutdownNow();
        super.onDestroy();
    }

    @Override protected void onSaveInstanceState(Bundle state) {
        state.putString("draft", draft);
        super.onSaveInstanceState(state);
    }

    @Override protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent); setIntent(intent); handleIntent(intent);
    }

    private void handleIntent(Intent intent) {
        if (intent == null) return;
        if (Intent.ACTION_VIEW.equals(intent.getAction()) && intent.getData() != null) {
            showConnect(intent.getData().toString());
            return;
        }
        String action = intent.getStringExtra("action");
        if ("new_chat".equals(action)) newChat();
        else if ("history".equals(action)) showHistory();
        else if ("connect".equals(action)) showConnect(null);
    }

    private int dp(float value) { return Math.round(value * getResources().getDisplayMetrics().density); }
    private LinearLayout vertical() {
        LinearLayout layout = new LinearLayout(this); layout.setOrientation(LinearLayout.VERTICAL); return layout;
    }
    private LinearLayout horizontal() {
        LinearLayout layout = new LinearLayout(this); layout.setGravity(Gravity.CENTER_VERTICAL); return layout;
    }
    private TextView text(String value, int size, int color) {
        TextView view = new TextView(this); view.setText(value); view.setTextSize(size); view.setTextColor(color); return view;
    }
    private GradientDrawable shape(int color, int radius, boolean border) {
        GradientDrawable drawable = new GradientDrawable(); drawable.setColor(color); drawable.setCornerRadius(dp(radius));
        if (border) drawable.setStroke(dp(1), line); return drawable;
    }
    private Button button(String title, boolean primary, View.OnClickListener action) {
        Button view = new Button(this); view.setText(title); view.setTextSize(14); view.setAllCaps(false);
        view.setTextColor(primary ? onAccent : ink);
        view.setBackground(new RippleDrawable(ColorStateList.valueOf(line), shape(primary ? accent : Color.TRANSPARENT, 14, !primary), null));
        view.setStateListAnimator(null); view.setElevation(0); view.setMinWidth(0); view.setMinimumWidth(0);
        view.setPadding(dp(16), dp(9), dp(16), dp(9)); view.setMinHeight(dp(48)); view.setMinimumHeight(dp(48));
        view.setOnClickListener(action); return view;
    }
    private Button quietButton(String title, View.OnClickListener action) {
        Button result = button(title, false, action);
        result.setBackground(new RippleDrawable(ColorStateList.valueOf(raised), shape(Color.TRANSPARENT, 12, false), null));
        result.setTextColor(muted);
        return result;
    }
    private void updateNavigation() {
        if (headerTitle == null) return;
        lanPrompt = lanActions = null;
        connectButton = null;
        savedAddress = null;
        boolean chat = "chat".equals(page);
        headerTitle.setText(chat ? "naadan.ai" : "history".equals(page) ? "Chat history" : "sites".equals(page) ? "Sites" : "Connect laptop");
        backButton.setVisibility(chat ? View.GONE : View.VISIBLE);
        brandLogo.setVisibility(chat ? View.VISIBLE : View.GONE);
    }
    private void gap(LinearLayout parent, int height) {
        View view = new View(this); parent.addView(view, new LinearLayout.LayoutParams(1, dp(height)));
    }
    private void notice(String value) { Toast.makeText(this, value, Toast.LENGTH_LONG).show(); }
    private void ui(Runnable action) { if (!destroyed) runOnUiThread(() -> { if (!destroyed) action.run(); }); }

    private void savingFailed(IOException error) {
        if (!savingProblem) notice(error.getMessage());
        savingProblem = true;
        renderPhoneState();
    }

    private void saveDraft() {
        if (offline == null) return;
        try { offline.saveDraft(draft, conversationId, mode); }
        catch (IOException error) { savingFailed(error); }
    }

    private void restoreCurrent() {
        if (offline == null) return;
        JSONObject saved = offline.current();
        if (saved.optLong("id", -1) != conversationId) {
            saved = offline.conversation(conversationId); if (saved == null) return;
        }
        JSONArray rows = saved.optJSONArray("messages");
        if (rows != null) for (int i = 0; i < rows.length(); i++) {
            JSONObject row = rows.optJSONObject(i);
            if (row != null) messages.add(new Message(row.optString("role"), row.optString("content")));
        }
        mode = saved.optString("mode", mode);
        JSONArray steps = saved.optJSONArray("steps"); if (steps != null) workSteps = steps;
        answerPreferences = AnswerPreferences.envelope(saved.optJSONObject("answer_preferences"));
        workState = saved.optString("work_state", "");
        workResultText = saved.optString("work_result_text", "");
        restoreWork(saved.optJSONObject("work"));
        cacheReadOnly = activeJob == null && pendingSubmission == null;
    }

    private JSONObject snapshot() throws Exception {
        JSONObject saved = new JSONObject().put("id", conversationId).put("mode", mode).put("steps", workSteps)
                .put("answer_preferences", answerPreferences).put("work_state", workState).put("work_result_text", workResultText);
        if (!workState.isEmpty()) saved.put("work", new JSONObject().put("mode", "work").put("state", workState)
                .put("steps", workSteps).put("saved", hasSavedWorkResult("work", workState, workSteps) && !workResultText.isEmpty())
                .put("result_text", workResultText));
        JSONArray rows = new JSONArray(); int remaining = 120000;
        for (int i = Math.max(0, messages.size() - 50); i < messages.size() && remaining > 0; i++) {
            Message message = messages.get(i); String value = message.text.substring(0, Math.min(message.text.length(), remaining));
            rows.put(new JSONObject().put("role", message.role).put("content", value)); remaining -= value.length();
        }
        return saved.put("messages", rows);
    }

    private void checkpoint(boolean force) {
        if (offline == null || (!force && System.currentTimeMillis() - checkpointAt < 2500)) return;
        try {
            JSONObject saved = snapshot(); offline.saveCurrent(saved);
            getSharedPreferences("naadan_ui", MODE_PRIVATE).edit().putLong("conversation", conversationId).apply();
            if (!working && conversationId != 0) offline.saveConversation(saved);
            checkpointAt = System.currentTimeMillis();
        } catch (IOException error) { savingFailed(error); }
        catch (Exception error) { savingFailed(new IOException("The phone could not save this conversation view.")); }
    }

    private void buildShell() {
        boolean systemDark = (getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES;
        boolean dark = getSharedPreferences("naadan_ui", MODE_PRIVATE).getBoolean("dark", systemDark);
        bg = Color.parseColor(dark ? "#212121" : "#ffffff"); panel = Color.parseColor(dark ? "#2b2b2b" : "#f7f7f7");
        raised = Color.parseColor(dark ? "#343434" : "#ededeb"); ink = Color.parseColor(dark ? "#ececec" : "#202123");
        muted = Color.parseColor(dark ? "#a8a8a8" : "#6b6b6b"); line = Color.parseColor(dark ? "#3b3b3b" : "#e1e1de");
        accent = Color.parseColor(dark ? "#ececec" : "#202123"); onAccent = dark ? bg : Color.WHITE;
        getWindow().setStatusBarColor(bg); getWindow().setNavigationBarColor(bg);
        getWindow().getDecorView().setSystemUiVisibility(dark ? 0 : View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        LinearLayout shell = vertical(); shell.setBackgroundColor(bg); shell.setFitsSystemWindows(true);
        shell.setOnApplyWindowInsetsListener((view, insets) -> {
            view.setPadding(insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(), insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom());
            return insets;
        });
        LinearLayout header = horizontal(); header.setPadding(dp(12), 0, dp(4), 0);
        backButton = quietButton("‹", view -> showChat()); backButton.setTextSize(26);
        backButton.setPadding(0, 0, 0, 0); backButton.setContentDescription("Back to conversation");
        header.addView(backButton, new LinearLayout.LayoutParams(dp(48), dp(48)));
        brandLogo = new ImageView(this); brandLogo.setImageResource(R.drawable.naadan_logo); brandLogo.setContentDescription("naadan.ai logo");
        header.addView(brandLogo, new LinearLayout.LayoutParams(dp(22), dp(22)));
        headerTitle = text("naadan.ai", 16, ink); headerTitle.setTypeface(null, Typeface.BOLD);
        headerTitle.setSingleLine(true); headerTitle.setEllipsize(TextUtils.TruncateAt.END); headerTitle.setPadding(dp(7), 0, 0, 0);
        header.addView(headerTitle, new LinearLayout.LayoutParams(0, -2, 1));
        Button newChat = quietButton("New chat", view -> newChat()); newChat.setTextSize(13); newChat.setPadding(dp(10), 0, dp(10), 0);
        header.addView(newChat, new LinearLayout.LayoutParams(-2, dp(48)));
        Button menu = quietButton("⋯", view -> showMenu()); menu.setTextSize(25); menu.setPadding(0, 0, 0, 0);
        menu.setContentDescription("More options: search chats, connect laptop and settings");
        header.addView(menu, new LinearLayout.LayoutParams(dp(48), dp(48)));
        shell.addView(header);
        content = new FrameLayout(this); shell.addView(content, new LinearLayout.LayoutParams(-1, 0, 1));
        setContentView(shell); updateNavigation();
    }

    private void showMenu() {
        LinearLayout items = vertical(); items.setPadding(dp(12), dp(4), dp(12), dp(8)); items.setBackgroundColor(bg);
        AlertDialog dialog = new AlertDialog.Builder(this).setView(items).setNegativeButton("Close", null).create();
        items.addView(quietButton("Search chats", view -> { dialog.dismiss(); showHistory(); }));
        items.addView(quietButton("Sites · build a website", view -> { dialog.dismiss(); showSites(); }));
        items.addView(quietButton("Connect laptop", view -> { dialog.dismiss(); showConnect(null); }));
        if (offline != null && offline.outbox().length() > 0)
            items.addView(quietButton("Outbox (" + offline.outbox().length() + ")", view -> { dialog.dismiss(); showOutbox(); }));
        if (conversationId != 0) items.addView(quietButton("Delete chat", view -> { dialog.dismiss(); confirmDelete(conversationId); }));
        boolean dark = bg == Color.parseColor("#212121");
        items.addView(quietButton(dark ? "Appearance: Dark · use Light" : "Appearance: Light · use Dark", view -> {
            dialog.dismiss(); getSharedPreferences("naadan_ui", MODE_PRIVATE).edit().putBoolean("dark", !dark).apply();
            buildShell(); if ("history".equals(page)) showHistory(); else if ("connect".equals(page)) showConnect(null); else if ("sites".equals(page)) showSites(); else showChat();
        }));
        dialog.setOnShowListener(ignored -> {
            dialog.getWindow().setBackgroundDrawable(new ColorDrawable(bg));
            dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setTextColor(muted);
        }); dialog.show();
    }

    static String phoneStatus(boolean paired, boolean reachable, boolean engine, boolean cached,
                              boolean checking, boolean searching, boolean active, boolean saving) {
        if (saving) return "Phone saving needs attention · keep the app installed";
        if (!paired) return "Connect your laptop to send a message";
        if (searching) return "Finding your trusted laptop…" + (cached ? " · saved copy" : "");
        if (!reachable && checking) return "Checking laptop…" + (cached ? " · saved copy" : "");
        if (!reachable) return cached ? "Offline · showing a saved copy" : "Laptop unavailable · your draft is kept";
        if (!engine) return "AI unavailable on laptop" + (cached ? " · showing a saved copy" : "");
        if (active) return "Working on your laptop…";
        return cached ? "Live link ready · showing a saved copy" : "Ready · AI runs on your laptop";
    }

    private void renderPhoneState() {
        if ("connect".equals(page) && connectionPageState != null) {
            String label = phoneStatus(pairing != null, laptopReachable, engineReady, false,
                    checkingConnection, searching, working, savingProblem);
            connectionPageState.setText(lanAllowed || savingProblem ? label : getString(R.string.lan_offline));
            if (connectionPageDetail != null) {
                boolean showHelp = lanAllowed && !laptopReachable && !checkingConnection && !searching;
                connectionPageDetail.setVisibility(showHelp ? View.VISIBLE : View.GONE);
                if (showHelp) connectionPageDetail.setText(connectionAdvice(new IOException(status)));
            }
        }
        if (chatStatus == null || !"chat".equals(page)) return;
        boolean cached = cacheReadOnly && !messages.isEmpty();
        String label = phoneStatus(pairing != null, laptopReachable, engineReady, cached, checkingConnection,
                searching, working, savingProblem);
        if (sites != null && sites.isBusy() && !working && laptopReachable && engineReady && !savingProblem) label = sites.activeLabel();
        if (!lanAllowed && !savingProblem) label = getString(R.string.lan_offline);
        boolean refresh = cached && laptopReachable && engineReady && !working && conversationId > 0;
        if (refresh) label += " · Refresh";
        boolean action = refresh || pairing == null || !laptopReachable || !engineReady;
        chatStatus.setClickable(action); chatStatus.setMinHeight(dp(action ? 48 : 24));
        chatStatus.setText(label); chatStatus.setContentDescription("Connection and chat status: " + label);
    }

    private void showChat() {
        if (sites != null) sites.hide();
        conversationLoadSerial++;
        page = "chat"; content.removeAllViews(); updateNavigation();
        LinearLayout layout = vertical(); layout.setPadding(dp(12), 0, dp(12), dp(6));
        LinearLayout tools = horizontal();
        LinearLayout modes = horizontal(); modes.setBackground(shape(panel, 14, false));
        for (String value : new String[]{"chat", "work"}) {
            Button select = quietButton("chat".equals(value) ? "Chat" : "Work", view -> chooseMode(value));
            select.setTextColor(value.equals(mode) ? ink : muted); select.setTypeface(null, value.equals(mode) ? Typeface.BOLD : Typeface.NORMAL);
            select.setTextSize(13); select.setPadding(dp(8), 0, dp(8), 0);
            select.setBackground(new RippleDrawable(ColorStateList.valueOf(line), shape(value.equals(mode) ? raised : Color.TRANSPARENT, 14, false), null));
            modes.addView(select, new LinearLayout.LayoutParams(dp(64), dp(48)));
        }
        tools.addView(modes); tools.addView(new View(this), new LinearLayout.LayoutParams(0, 1, 1));
        if ("chat".equals(mode)) {
            answerStyleButton = quietButton("Answer style ▾", view -> showAnswerPreferences());
            answerStyleButton.setTextSize(12); answerStyleButton.setPadding(dp(8), 0, dp(8), 0);
            renderAnswerStyle(); tools.addView(answerStyleButton, new LinearLayout.LayoutParams(-2, dp(48)));
        } else {
            answerStyleButton = null;
            tools.addView(quietButton("What Work does", view -> new AlertDialog.Builder(this).setTitle("What Work does")
                    .setMessage("Work makes a plan, writes a draft and saves the result on your laptop. Generated code is not run.")
                    .setPositiveButton("Got it", null).show()));
        }
        layout.addView(tools);
        chatScroll = new ScrollView(this); chatScroll.setContentDescription("Conversation messages"); chatScroll.setFillViewport(true); chatScroll.setClipToPadding(false);
        messageList = vertical(); messageList.setPadding(0, dp(8), 0, dp(10)); chatScroll.addView(messageList);
        layout.addView(chatScroll, new LinearLayout.LayoutParams(-1, 0, 1));
        if (messages.isEmpty()) {
            LinearLayout welcome = vertical(); welcome.setPadding(dp(8), dp(20), dp(8), dp(16));
            TextView title = text("work".equals(mode) ? "What are we working on?" : "How can I help?", 26, ink); title.setTypeface(null, Typeface.BOLD);
            welcome.addView(title); gap(welcome, 12);
            welcome.addView(text("work".equals(mode) ? "Turn a request into a plan, a draft and a saved result." : "Ask a question, write something, or explore an idea.", 15, muted));
            gap(welcome, 22);
            welcome.addView(button("work".equals(mode) ? "Plan a project" : "Explore an idea", false, view -> {
                prepareFollowup("work".equals(mode) ? "Help me plan " : "Help me think through ");
            }));
            messageList.addView(welcome);
        } else drawMessages();
        LinearLayout composeCard = horizontal(); composeCard.setGravity(Gravity.BOTTOM); composeCard.setPadding(dp(14), dp(8), dp(8), dp(8)); composeCard.setBackground(shape(panel, 26, true));
        composer = new EditText(this); composer.setTextColor(ink); composer.setHintTextColor(muted); composer.setTextSize(16);
        composer.setHint("Ask naadan.ai anything…"); composer.setBackgroundColor(Color.TRANSPARENT); composer.setPadding(0, dp(4), 0, dp(4));
        composer.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        composer.setMinLines(1); composer.setMinHeight(dp(48)); composer.setMaxLines(5); composer.setImeOptions(EditorInfo.IME_ACTION_SEND | EditorInfo.IME_FLAG_NO_EXTRACT_UI);
        composer.setText(draft); composer.setContentDescription("Message to naadan.ai");
        composer.addTextChangedListener(new TextWatcher() {
            public void beforeTextChanged(CharSequence s, int start, int count, int after) {}
            public void onTextChanged(CharSequence s, int start, int before, int count) {
                draft = s.toString(); saves.removeCallbacks(saveDraftLater); saves.postDelayed(saveDraftLater, 350);
            }
            public void afterTextChanged(Editable value) {}
        });
        composer.setOnEditorActionListener((view, action, event) -> { if (action == EditorInfo.IME_ACTION_SEND) { send(); return true; } return false; });
        composeCard.addView(composer, new LinearLayout.LayoutParams(0, -2, 1));
        stopButton = quietButton("Stop", view -> stop()); composeCard.addView(stopButton, new LinearLayout.LayoutParams(-2, dp(48)));
        sendButton = button("↑", true, view -> send()); sendButton.setContentDescription("Send message");
        sendButton.setPadding(0, 0, 0, 0); sendButton.setTextSize(21);
        LinearLayout.LayoutParams sendParams = new LinearLayout.LayoutParams(dp(48), dp(48)); sendParams.setMargins(dp(8), 0, 0, 0); composeCard.addView(sendButton, sendParams);
        layout.addView(composeCard);
        chatStatus = text("", 11, muted);
        chatStatus.setMaxLines(2); chatStatus.setEllipsize(TextUtils.TruncateAt.END);
        chatStatus.setPadding(dp(3), dp(4), dp(3), 0); chatStatus.setMinHeight(dp(48));
        chatStatus.setOnClickListener(view -> {
            if (cacheReadOnly && laptopReachable && engineReady && conversationId > 0 && !working) openConversation(conversationId);
            else showConnect(null);
        }); layout.addView(chatStatus);
        renderPhoneState();
        content.addView(layout, new FrameLayout.LayoutParams(-1, -1)); updateControls();
    }

    private void drawMessages() {
        if (!"chat".equals(page) || messageList == null) return;
        final int previousScroll = chatScroll == null ? 0 : chatScroll.getScrollY();
        final boolean followLatest = chatScroll == null || messageList.getHeight() - chatScroll.getHeight() - previousScroll < dp(80);
        messageList.removeAllViews();
        if ("work".equals(mode) && workSteps.length() > 0) {
            LinearLayout plan = vertical(); plan.setPadding(dp(12), dp(8), dp(12), dp(8)); plan.setBackground(shape(panel, 14, true));
            LinearLayout summary = horizontal();
            TextView title = text("Work · " + workStateLabel(workState), 14, ink); title.setTypeface(null, Typeface.BOLD);
            summary.addView(title, new LinearLayout.LayoutParams(0, -2, 1));
            if (hasSavedWorkResult(mode, workState, workSteps) && !workResultText.isEmpty()) {
                Button open = button("Open result", false, view -> showWorkResult()); open.setTextSize(12); open.setPadding(dp(10), 0, dp(10), 0);
                summary.addView(open, new LinearLayout.LayoutParams(-2, dp(48)));
            }
            plan.addView(summary);
            int completed = 0;
            for (int i = 0; i < workSteps.length(); i++) if (workSteps.optJSONObject(i) != null
                    && "finished".equals(workSteps.optJSONObject(i).optString("state"))) completed++;
            if (completed > 0) {
                Button toggle = quietButton((completedStepsExpanded ? "Hide" : "Show") + " completed steps (" + completed + ")", view -> {
                    completedStepsExpanded = !completedStepsExpanded; drawMessages();
                }); toggle.setTextSize(12); toggle.setPadding(dp(4), 0, dp(4), 0); plan.addView(toggle);
            }
            for (int i = 0; i < workSteps.length(); i++) {
                JSONObject step = workSteps.optJSONObject(i); if (step == null) continue;
                String state = step.optString("state", "queued");
                if ("finished".equals(state) && !completedStepsExpanded) continue;
                String symbol = "finished".equals(state) ? "✓ " : "working".equals(state) ? "◉ " : "failed".equals(state) ? "! " : "stopped".equals(state) ? "■ " : "○ ";
                TextView progress = text(symbol + step.optString("title") + " · " + workStateLabel(state), 13,
                        "working".equals(state) ? ink : muted); progress.setPadding(0, dp(4), 0, dp(4)); plan.addView(progress);
            }
            messageList.addView(plan); gap(messageList, 10);
        }
        boolean framing = !working && "chat".equals(mode) && AnswerPreferences.asksForPreference(answerPreferences);
        for (int messageIndex = 0; messageIndex < messages.size(); messageIndex++) {
            Message message = messages.get(messageIndex);
            LinearLayout item = vertical(); item.setPadding(dp(12), dp(10), dp(12), dp(10));
            if ("user".equals(message.role)) item.setBackground(shape(raised, 15, false));
            TextView role = text("user".equals(message.role) ? "You" : "notice".equals(message.role) ? "Connection" : "naadan.ai", 12, muted);
            item.addView(role); gap(item, 7);
            if (framing && messageIndex == messages.size() - 1 && "assistant".equals(message.role)) {
                item.setBackground(shape(panel, 14, true)); item.setContentDescription("Answer framing question");
                TextView question = text("How would you like me to explain this?", 16, ink); question.setTypeface(null, Typeface.BOLD); item.addView(question);
                TextView hint = text("Choose a draft, then Send. You can also type your own preference.", 12, muted);
                hint.setPadding(0, dp(4), 0, dp(4)); item.addView(hint);
                for (int index = 0; index < AnswerPreferences.CHOICE_LABELS.length - 1; index++) {
                    final String choice = AnswerPreferences.CHOICE_DRAFTS[index];
                    Button option = quietButton(AnswerPreferences.CHOICE_LABELS[index], view -> prepareFollowup(choice));
                    option.setTextSize(13); item.addView(option);
                }
                LinearLayout last = horizontal();
                last.addView(quietButton("Skip", view -> prepareFollowup(AnswerPreferences.CHOICE_DRAFTS[3])), new LinearLayout.LayoutParams(0, dp(48), 1));
                last.addView(quietButton("Copy question", view -> copy(message.text)), new LinearLayout.LayoutParams(-2, dp(48)));
                item.addView(last);
            } else if ("assistant".equals(message.role)) item.addView(new RichMessageView(this, message.text, ink, muted, raised, line, visualExpansions));
            else {
                TextView body = text("", 16, ink); body.setLineSpacing(dp(4), 1f); body.setTextIsSelectable(true);
                body.setText(markdown(message.text));
                body.setOnLongClickListener(view -> { copy(message.text); notice("Message copied"); return true; });
                item.addView(body);
            }
            LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, -2); params.setMargins(0, 0, 0, dp(10)); messageList.addView(item, params);
        }
        if (!framing && !messages.isEmpty() && "assistant".equals(messages.get(messages.size() - 1).role) && !working && "chat".equals(mode)) {
            android.widget.HorizontalScrollView scroll = new android.widget.HorizontalScrollView(this);
            LinearLayout choices = new LinearLayout(this);
            String[] labels = {"Explain simply", "Show example", "Show visually", "Quiz me"};
            String[] prompts = {"Explain the last concept more simply with one everyday example.",
                "Show a small complete example of the last concept and explain every line and why it is needed.",
                "Explain the last concept with a visual flow diagram and a short explanation of each step.",
                "Quiz me on the last concept, one question at a time. Wait for my answer before revealing the solution."};
            for (int index = 0; index < labels.length; index++) {
                final String prompt = prompts[index];
                choices.addView(quietButton(labels[index], view -> prepareFollowup(prompt)));
            }
            scroll.addView(choices); messageList.addView(scroll);
        }
        if (chatScroll != null) chatScroll.post(() -> {
            if (followLatest) chatScroll.fullScroll(View.FOCUS_DOWN); else chatScroll.scrollTo(0, previousScroll);
        });
    }

    private void prepareFollowup(String prompt) {
        if (composer == null || working) return;
        String existing = composer.getText().toString();
        if (!existing.trim().isEmpty()) { notice("Your current draft is safe. Send or clear it before choosing a follow-up."); return; }
        composer.setText(AnswerPreferences.draftChoice(existing, prompt)); composer.requestFocus();
    }

    private void renderAnswerStyle() {
        if (answerStyleButton == null) return;
        answerStyleButton.setText(R.string.answer_style_button);
        answerStyleButton.setContentDescription("Answer style: " + AnswerPreferences.label(answerPreferences) + ". Change this chat's answer style");
        answerStyleButton.setEnabled(!working && !submitting);
    }

    private Spinner preferenceSpinner(LinearLayout parent, String label, String[] labels, int selected) {
        LinearLayout row = horizontal();
        TextView title = text(label, 13, ink); row.addView(title, new LinearLayout.LayoutParams(0, -2, .85f));
        Spinner field = new Spinner(this); field.setContentDescription(label);
        ArrayAdapter<String> options = new ArrayAdapter<String>(this, android.R.layout.simple_spinner_item, labels) {
            @Override public View getView(int position, View recycled, ViewGroup parent) {
                TextView view = (TextView) super.getView(position, recycled, parent); view.setTextColor(ink); view.setTextSize(14); return view;
            }
            @Override public View getDropDownView(int position, View recycled, ViewGroup parent) {
                TextView view = (TextView) super.getDropDownView(position, recycled, parent);
                view.setTextColor(ink); view.setBackgroundColor(panel); view.setMinHeight(dp(48)); return view;
            }
        };
        options.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item); field.setAdapter(options);
        field.setBackgroundTintList(ColorStateList.valueOf(muted));
        field.setPopupBackgroundDrawable(shape(panel, 12, true));
        field.setSelection(selected); row.addView(field, new LinearLayout.LayoutParams(0, dp(48), 1.25f));
        parent.addView(row, new LinearLayout.LayoutParams(-1, dp(48))); return field;
    }

    private CheckBox preferenceCheck(LinearLayout parent, String label, boolean checked) {
        CheckBox field = new CheckBox(this); field.setText(label); field.setTextColor(ink); field.setTextSize(13);
        field.setButtonTintList(new ColorStateList(new int[][]{new int[]{android.R.attr.state_checked}, new int[]{}},
                new int[]{accent, muted}));
        field.setMinHeight(dp(48)); field.setChecked(checked); parent.addView(field); return field;
    }

    private void showAnswerPreferences() {
        if (working || submitting) { notice("Finish the current response before changing its style."); return; }
        if (client == null || !laptopReachable) { preferenceDialog(answerPreferences, conversationId, false); return; }
        final long id = conversationId, serial = ++preferencesLoadSerial; final BridgeClient current = client;
        network.execute(() -> {
            try {
                JSONObject result = current.request("GET", id == 0 ? "/v1/preferences" : "/v1/conversations/" + id + "/preferences", null);
                ui(() -> {
                    if (serial != preferencesLoadSerial || current != client || conversationId != id || working) return;
                    answerPreferences = AnswerPreferences.envelope(result); renderAnswerStyle(); checkpoint(true);
                    if (id == 0) cacheDefaultPreferences(result);
                    preferenceDialog(answerPreferences, id, true);
                });
            } catch (IOException error) { ui(() -> {
                if (serial != preferencesLoadSerial || current != client || conversationId != id || working) return;
                notice(error instanceof BridgeClient.ApiException && ((BridgeClient.ApiException) error).status == 404
                        ? "Update naadan.ai on your laptop to use answer preferences." : error.getMessage());
            }); }
        });
    }

    private void preferenceDialog(JSONObject envelope, long id, boolean connected) {
        JSONObject profile = AnswerPreferences.profile(envelope); boolean wasAsked = AnswerPreferences.asksForPreference(envelope);
        ScrollView scroll = new ScrollView(this); LinearLayout fields = vertical();
        fields.setPadding(dp(16), dp(4), dp(16), dp(4)); fields.setBackgroundColor(bg); scroll.addView(fields);
        TextView scope = text("For this chat. A later message can always ask for a different format.", 12, muted);
        scope.setPadding(0, 0, 0, dp(8)); fields.addView(scope);
        Spinner style = preferenceSpinner(fields, "Answer style", AnswerPreferences.STYLE_LABELS,
                AnswerPreferences.index(AnswerPreferences.STYLE_VALUES, profile.optString("style")));
        Spinner length = preferenceSpinner(fields, "Answer length", AnswerPreferences.LENGTH_LABELS,
                AnswerPreferences.index(AnswerPreferences.LENGTH_VALUES, profile.optString("length")));
        Spinner level = preferenceSpinner(fields, "Experience level", AnswerPreferences.LEVEL_LABELS,
                AnswerPreferences.index(AnswerPreferences.LEVEL_VALUES, profile.optString("level")));
        CheckBox examples = preferenceCheck(fields, "Include examples", profile.optBoolean("examples", true));
        CheckBox visuals = preferenceCheck(fields, "Include diagrams when helpful", profile.optBoolean("visuals", true));
        CheckBox defaults = preferenceCheck(fields, "Use for new chats", false);
        final int[] previousStyle = {style.getSelectedItemPosition()};
        style.setOnItemSelectedListener(new android.widget.AdapterView.OnItemSelectedListener() {
            @Override public void onItemSelected(android.widget.AdapterView<?> parent, View selected, int position, long row) {
                if (position == previousStyle[0]) return;
                previousStyle[0] = position;
                length.setSelection(AnswerPreferences.index(AnswerPreferences.LENGTH_VALUES,
                        position == 0 ? "brief" : position == 2 ? "detailed" : "normal"));
                examples.setChecked(position != 0); visuals.setChecked(position != 0);
            }
            @Override public void onNothingSelected(android.widget.AdapterView<?> parent) { }
        });
        TextView result = text(connected ? "" : "Connect your laptop to save changes.", 12, muted); fields.addView(result);
        TextView title = text("Answer style", 18, ink); title.setTypeface(null, Typeface.BOLD); title.setPadding(dp(16), dp(14), dp(16), dp(8));
        AlertDialog dialog = new AlertDialog.Builder(this).setCustomTitle(title).setView(scroll)
                .setNegativeButton("Cancel", null).setPositiveButton("Save", null).create();
        dialog.setOnShowListener(ignored -> {
            dialog.getWindow().setBackgroundDrawable(new ColorDrawable(bg));
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setTextColor(new ColorStateList(
                    new int[][]{new int[]{android.R.attr.state_enabled}, new int[]{}}, new int[]{ink, muted}));
            dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setTextColor(muted);
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(connected);
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(view -> {
                if (working || submitting || conversationId != id || client == null) { result.setText(R.string.answer_preferences_changed); return; }
                try {
                    JSONObject chosen = new JSONObject().put("style", AnswerPreferences.STYLE_VALUES[style.getSelectedItemPosition()])
                            .put("length", AnswerPreferences.LENGTH_VALUES[length.getSelectedItemPosition()])
                            .put("level", AnswerPreferences.LEVEL_VALUES[level.getSelectedItemPosition()])
                            .put("examples", examples.isChecked()).put("visuals", visuals.isChecked());
                    JSONObject body = new JSONObject().put("conversation_id", id == 0 ? JSONObject.NULL : id)
                            .put("profile", chosen).put("use_for_new_chats", defaults.isChecked());
                    final boolean useForNew = defaults.isChecked(); final BridgeClient current = client;
                    view.setEnabled(false); result.setText(R.string.answer_preferences_saving);
                    dialog.setCancelable(false); dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(false);
                    network.execute(() -> {
                        try { JSONObject saved = current.request("POST", "/v1/preferences", body); ui(() -> {
                            if (current != client || conversationId != id || working || submitting) { dialog.dismiss(); return; }
                            long updatedId = saved.optLong("conversation_id", id);
                            if (id == 0 && updatedId > 0) conversationId = updatedId;
                            answerPreferences = AnswerPreferences.envelope(saved);
                            if (useForNew) cacheDefaultPreferences(saved);
                            saveDraft(); checkpoint(true); dialog.dismiss(); showChat();
                            if (wasAsked) { prepareFollowup("Answer my previous question"); notice("Style saved. Press Send to continue your earlier question."); }
                            else notice("Answer style saved for this chat.");
                        }); } catch (IOException error) { ui(() -> {
                            if (current != client || conversationId != id) { dialog.dismiss(); return; }
                            view.setEnabled(true); dialog.setCancelable(true);
                            dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(true); result.setText(error.getMessage());
                        }); }
                    });
                } catch (Exception error) { result.setText(R.string.answer_preferences_unavailable); }
            });
        });
        dialog.show();
    }

    private void cacheDefaultPreferences(JSONObject value) {
        if (offline == null) return;
        try { offline.saveDefaultPreferences(value); }
        catch (IOException error) { savingFailed(error); }
    }

    private void loadDefaultPreferences() {
        if (defaultsLoaded || conversationId != 0 || client == null || working || !laptopReachable) return;
        defaultsLoaded = true; final BridgeClient current = client;
        network.execute(() -> {
            try { JSONObject value = current.request("GET", "/v1/preferences", null); ui(() -> {
                if (current != client || conversationId != 0 || working) return;
                answerPreferences = AnswerPreferences.envelope(value); cacheDefaultPreferences(value); renderAnswerStyle(); checkpoint(true);
            }); } catch (IOException error) { /* Existing laptop versions retain Chat compatibility. */ }
        });
    }

    static String workStateLabel(String value) {
        return "working".equals(value) ? "Running" : "finished".equals(value) ? "Completed"
                : "failed".equals(value) ? "Failed" : "stopped".equals(value) ? "Stopped" : "Queued";
    }

    static boolean hasSavedWorkResult(String mode, String state, JSONArray steps) {
        if (!"work".equals(mode) || !"finished".equals(state) || steps == null) return false;
        for (int index = 0; index < steps.length(); index++) {
            JSONObject step = steps.optJSONObject(index);
            if (step != null && "Save the result".equals(step.optString("title")) && "finished".equals(step.optString("state"))) return true;
        }
        return false;
    }

    private void showWorkResult() {
        if (!hasSavedWorkResult(mode, workState, workSteps) || workResultText.isEmpty()) return;
        final String result = workResultText;
        ScrollView scroll = new ScrollView(this); LinearLayout body = vertical(); body.setPadding(dp(20), dp(8), dp(20), dp(16));
        body.addView(text("The file is saved on your laptop. This is its delivered text copy.", 13, muted)); gap(body, 12);
        TextView content = text(result, 15, ink); content.setTextIsSelectable(true); body.addView(content); scroll.addView(body);
        new AlertDialog.Builder(this).setTitle("Saved Work result").setView(scroll).setNegativeButton("Close", null)
                .setPositiveButton("Copy result", (dialog, which) -> copy(result)).show();
    }

    private void restoreWork(JSONObject work) {
        if (work == null || !"work".equals(work.optString("mode"))) return;
        workState = work.optString("state", "");
        workSteps = work.optJSONArray("steps"); if (workSteps == null) workSteps = new JSONArray();
        workResultText = work.optBoolean("saved") && hasSavedWorkResult("work", workState, workSteps)
                ? work.optString("result_text", "") : "";
    }

    private CharSequence markdown(String input) {
        SpannableStringBuilder output = new SpannableStringBuilder(); boolean code = false;
        for (String original : input.split("\n", -1)) {
            if (original.trim().startsWith("```")) { code = !code; continue; }
            String value = code ? original : original.replaceFirst("^#{1,6}\\s+", "").replaceFirst("^\\s*[-*]\\s+", "• ");
            int start = output.length();
            if (code) { output.append(value); output.setSpan(new TypefaceSpan("monospace"), start, output.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE); }
            else {
                int cursor = 0;
                while (cursor < value.length()) {
                    int bold = value.indexOf("**", cursor), mono = value.indexOf('`', cursor);
                    int next = bold < 0 ? mono : mono < 0 ? bold : Math.min(bold, mono);
                    if (next < 0) { output.append(value.substring(cursor)); break; }
                    boolean strong = next == bold; String marker = strong ? "**" : "`";
                    int end = value.indexOf(marker, next + marker.length());
                    if (end < 0) { output.append(value.substring(cursor)); break; }
                    output.append(value.substring(cursor, next)); int spanStart = output.length();
                    output.append(value.substring(next + marker.length(), end));
                    output.setSpan(strong ? new StyleSpan(Typeface.BOLD) : new TypefaceSpan("monospace"), spanStart, output.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
                    if (!strong) output.setSpan(new BackgroundColorSpan(raised), spanStart, output.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
                    cursor = end + marker.length();
                }
            }
            output.append('\n');
        }
        if (output.length() > 0) output.delete(output.length() - 1, output.length()); return output;
    }

    private void newChat() {
        if (working || pendingSubmission != null) { notice("Finish or stop this response before starting a new chat."); showChat(); return; }
        if (!draft.trim().isEmpty()) { protectDraft(() -> newChat()); return; }
        checkpoint(true); conversationId = 0; messages.clear(); activeAnswer = null; draft = ""; mode = "chat"; completedStepsExpanded = false;
        workSteps = new JSONArray(); workState = ""; workResultText = "";
        answerPreferences = offline == null ? AnswerPreferences.envelope(null) : offline.defaultPreferences();
        defaultsLoaded = false; preferencesLoadSerial++; cacheReadOnly = false; saveDraft(); checkpoint(true);
        getSharedPreferences("naadan_ui", MODE_PRIVATE).edit().remove("conversation").putString("mode", mode).apply(); showChat(); loadDefaultPreferences();
    }

    private void chooseMode(String value) {
        if (working || pendingSubmission != null) { notice("Finish or stop the current task before switching modes."); return; }
        mode = value;
        getSharedPreferences("naadan_ui", MODE_PRIVATE).edit().putString("mode", mode).apply();
        saveDraft();
        showChat();
    }

    private void confirmDelete(long id) {
        if (working || pendingSubmission != null) { notice("Finish or stop the current task before deleting a chat."); return; }
        if (!laptopReachable || cacheReadOnly) { notice("Open this conversation from the connected laptop before deleting it."); return; }
        if (offline != null) {
            JSONArray queue = offline.outbox();
            for (int i = 0; i < queue.length(); i++) if (queue.optJSONObject(i) != null && queue.optJSONObject(i).optLong("conversation_id", 0) == id) {
                notice("Send or discard this chat's queued messages in Outbox before deleting it."); return;
            }
        }
        new AlertDialog.Builder(this).setTitle("Delete conversation?")
            .setMessage("Delete this conversation and all its messages? This cannot be undone.")
            .setNegativeButton("Keep chat", null).setPositiveButton("Delete", (dialog, which) -> {
                if (client == null) return;
                BridgeClient current = client;
                network.execute(() -> {
                    try { current.request("DELETE", "/v1/conversations/" + id, null); ui(() -> {
                        if (current != client) return;
                        if (offline != null) try { offline.removeConversation(id); } catch (IOException error) { savingFailed(error); }
                        if (conversationId == id) { conversationId = 0; messages.clear(); activeAnswer = null; workSteps = new JSONArray(); workState = ""; workResultText = "";
                            answerPreferences = AnswerPreferences.envelope(null); preferencesLoadSerial++; defaultsLoaded = false;
                            getSharedPreferences("naadan_ui", MODE_PRIVATE).edit().remove("conversation").apply(); }
                        showHistory(); notice("Conversation deleted");
                    }); } catch (IOException error) { ui(() -> { if (current == client) notice(error.getMessage()); }); }
                });
            }).show();
    }

    private void updateControls() {
        if (!"chat".equals(page) || composer == null) return;
        boolean retry = pendingSubmission != null && retryNeeded && !submitting;
        composer.setEnabled(!working);
        sendButton.setText(retry ? "↻" : "↑"); sendButton.setContentDescription(retry ? "Retry the pending message" : "Send message");
        sendButton.setEnabled(client != null && (!working || retry) && !submitting && (sites == null || !sites.isBusy())); sendButton.setAlpha(sendButton.isEnabled() ? 1f : .4f);
        sendButton.setVisibility(!working || retry ? View.VISIBLE : View.GONE);
        stopButton.setText(activeJob == null && pendingSubmission != null ? "Cancel retry" : "Stop");
        stopButton.setVisibility(working ? View.VISIBLE : View.GONE); stopButton.setEnabled((activeJob != null || pendingSubmission != null) && !submitting);
        renderAnswerStyle(); renderPhoneState();
    }

    private void send() {
        if (sites != null && sites.isBusy()) { notice("Open Sites to finish, stop or check the current website task. Your message is kept."); return; }
        if (client == null) { showConnect(null); return; }
        if (submitting || (working && pendingSubmission == null)) return;
        if (pendingSubmission == null && (!laptopReachable || !engineReady)) { offerQueue(); return; }
        try {
            if (pendingSubmission == null) {
                String prompt = draft.trim(); if (prompt.isEmpty()) return;
                if (prompt.length() > 12000) { notice("Please shorten this message to 12,000 characters or fewer."); return; }
                JSONObject request = new JSONObject().put("prompt", prompt).put("request_id", UUID.randomUUID().toString()).put("mode", mode);
                if (conversationId != 0) request.put("conversation_id", conversationId);
                PairingStore.savePendingRequest(this, request);
                pendingSubmission = request; messages.add(new Message("user", prompt));
                activeAnswer = new Message("assistant", "Sending request…"); messages.add(activeAnswer);
                draft = ""; if (composer != null) composer.setText("");
                saveDraft(); checkpoint(true);
            }
            working = true; submitting = true; retryNeeded = false; drawMessages(); updateControls();
            JSONObject request = pendingSubmission; BridgeClient current = client;
            network.execute(() -> {
                try { JSONObject result = current.request("POST", "/v1/chat", request); ui(() -> {
                    submitting = false;
                    if (acceptJob(result)) { pendingSubmission = null; PairingStore.clearPendingRequest(this); }
                    if (working) schedulePoll(0);
                }); }
                catch (IOException error) { ui(() -> {
                    submitting = false;
                    if (error instanceof BridgeClient.ApiException
                            && !BridgeRecovery.keepPendingRequest(((BridgeClient.ApiException) error).status)) {
                        draft = pendingSubmission.optString("prompt", ""); saveDraft(); if (composer != null) composer.setText(draft);
                        working = false; PairingStore.clearPendingRequest(this); pendingSubmission = null;
                        activeAnswer.text = error.getMessage();
                    } else {
                        retryNeeded = true;
                        if (error instanceof BridgeClient.IdentityException
                                || error instanceof BridgeClient.ApiException && ((BridgeClient.ApiException) error).status == 401) working = false;
                        activeAnswer.text = error.getMessage() + "\n\nYour pending message is kept. Tap Retry after restoring the connection to check this same request.";
                    }
                    setStatus(error.getMessage(), false); drawMessages(); updateControls();
                    checkpoint(true);
                }); }
            });
        } catch (Exception error) { notice(error.getMessage() == null ? "This message could not be prepared." : error.getMessage()); }
    }

    private boolean acceptJob(JSONObject result) {
        mode = result.optString("mode", mode);
        if (result.optJSONObject("answer_preferences") != null) answerPreferences = AnswerPreferences.envelope(result.optJSONObject("answer_preferences"));
        if ("work".equals(mode)) { workSteps = result.optJSONArray("steps"); if (workSteps == null) workSteps = new JSONArray(); }
        activeJob = result.optString("id", ""); conversationId = result.optLong("conversation_id", conversationId);
        String state = result.optString("state", "failed"), value = result.optString("text", "");
        if ("work".equals(mode)) {
            workState = state;
            workResultText = hasSavedWorkResult(mode, state, workSteps) ? value : "";
        }
        working = "working".equals(state) || "idle".equals(state) || "waiting".equals(state);
        if (activeAnswer == null) { activeAnswer = new Message("assistant", ""); messages.add(activeAnswer); }
        activeAnswer.text = value.isEmpty() && working ? "Request received · waiting for output…" : value;
        if (!working && result.has("error")) activeAnswer.text += "\n\n" + result.optString("error");
        if (!working && "stopped".equals(state) && !result.has("error")) activeAnswer.text += "\n\n[Stopped]";
        if (!working && "interrupted".equals(state) && !result.has("error")) activeAnswer.text += "\n\n[Interrupted on laptop. Saved output was recovered; use a new message to continue.]";
        boolean tracked;
        if (working) tracked = getSharedPreferences("naadan_ui", MODE_PRIVATE).edit().putString("job", activeJob).putLong("conversation", conversationId).commit();
        else { activeJob = null; pollSerial++; tracked = getSharedPreferences("naadan_ui", MODE_PRIVATE).edit().remove("job").putLong("conversation", conversationId).commit(); }
        pollFailures = 0; cacheReadOnly = false;
        setStatus(working ? (value.isEmpty() ? "Request received · waiting for output…" : "Generating on your laptop…") : "finished".equals(state) ? "Response saved on your laptop" : "Task " + state, true);
        drawMessages(); updateControls(); checkpoint(!working);
        if (!tracked) savingFailed(new IOException("The phone could not save task tracking. Its pending request was kept for safe recovery."));
        return tracked;
    }

    private void schedulePoll(long delay) {
        if (destroyed || !visible || activeJob == null || client == null) return;
        if (polling != null) polling.cancel(false);
        final long serial = ++pollSerial; final String job = activeJob; final BridgeClient current = client;
        polling = network.schedule(() -> {
            try { JSONObject result = current.request("GET", "/v1/jobs/" + job, null); ui(() -> {
                if (serial != pollSerial || !job.equals(activeJob)) return;
                acceptJob(result); if (working) schedulePoll(650);
            }); }
            catch (IOException error) { ui(() -> {
                if (serial != pollSerial) return;
                if (error instanceof BridgeClient.ApiException && ((BridgeClient.ApiException) error).status == 404) {
                    working = false; activeJob = null; getSharedPreferences("naadan_ui", MODE_PRIVATE).edit().remove("job").apply();
                    if (activeAnswer != null) activeAnswer.text += "\n\nThe previous task ended. Check History for its saved messages.";
                }
                if (error instanceof BridgeClient.IdentityException
                        || error instanceof BridgeClient.ApiException && ((BridgeClient.ApiException) error).status == 401) {
                    // Keep the job id/partial answer so a verified credential refresh can resume it.
                    working = false;
                }
                setStatus(error.getMessage(), false); drawMessages(); updateControls();
                checkpoint(true);
                if (!(error instanceof BridgeClient.ApiException)) findLaptop(false);
                if (working && activeJob != null && visible) {
                    long retryDelay = Math.min(20000, 1500L << Math.min(++pollFailures, 4));
                    if (error instanceof BridgeClient.ApiException && ((BridgeClient.ApiException) error).status == 429) {
                        retryDelay = Math.max(retryDelay, ((BridgeClient.ApiException) error).retryAfterSeconds * 1000L);
                    }
                    schedulePoll(retryDelay);
                }
            }); }
        }, delay, TimeUnit.MILLISECONDS);
    }

    private void stop() {
        if (activeJob == null && pendingSubmission != null && !submitting) {
            new AlertDialog.Builder(this).setTitle("Stop retrying this message?")
                .setMessage("Delivery has not been confirmed. This removes the phone's retry, but a task already accepted by your laptop may still be running. Check History before sending it again.")
                .setNegativeButton("Keep retry", null).setPositiveButton("Stop retry", (dialog, which) -> {
                    PairingStore.clearPendingRequest(this); pendingSubmission = null; working = false; retryNeeded = false;
                    if (activeAnswer != null) activeAnswer.text = "Local retry cancelled. Check laptop History for any accepted task.";
                    drawMessages(); updateControls(); checkpoint(true);
                }).show();
            return;
        }
        if (activeJob == null || submitting || client == null) return;
        submitting = true; updateControls(); String job = activeJob; BridgeClient current = client;
        network.execute(() -> {
            try { JSONObject result = current.request("POST", "/v1/jobs/" + job + "/stop", new JSONObject()); ui(() -> {
                submitting = false; acceptJob(result); if (working) schedulePoll(200);
            }); }
            catch (IOException error) { ui(() -> { submitting = false; setStatus(error.getMessage(), false); updateControls(); }); }
        });
    }

    private void offerQueue() {
        String prompt = draft.trim(); if (prompt.isEmpty()) return;
        if (offline == null) { notice("Phone storage is unavailable. Your message has not been sent."); return; }
        if (prompt.length() > 12000) { notice("Please shorten this message to 12,000 characters or fewer."); return; }
        new AlertDialog.Builder(this).setTitle("Save in outbox?")
            .setMessage((laptopReachable && !engineReady ? "The laptop is connected, but local AI is unavailable." : "Your laptop is unavailable.") + " Save this message securely on your phone? It will only send when you open Outbox and choose Send.")
            .setNegativeButton("Keep editing", null).setPositiveButton("Save on phone", (dialog, which) -> {
                try {
                    JSONObject request = new JSONObject().put("prompt", prompt).put("request_id", UUID.randomUUID().toString()).put("mode", mode);
                    if (conversationId != 0) request.put("conversation_id", conversationId);
                    offline.queue(request); draft = ""; saveDraft(); showChat(); notice("Saved on phone. Open Outbox to send or discard it.");
                } catch (Exception error) { notice(error.getMessage()); }
            }).show();
    }

    private void protectDraft(Runnable continueAction) {
        AlertDialog.Builder prompt = new AlertDialog.Builder(this).setTitle("Keep your unsent draft?")
            .setMessage("You have an unsent draft in this conversation.")
            .setNegativeButton("Keep editing", null)
            .setPositiveButton("Discard draft", (dialog, which) -> { draft = ""; saveDraft(); continueAction.run(); });
        if (offline != null && pairing != null) prompt.setNeutralButton("Save in outbox", (dialog, which) -> {
            try {
                JSONObject request = new JSONObject().put("prompt", draft.trim()).put("mode", mode).put("request_id", UUID.randomUUID().toString());
                if (conversationId != 0) request.put("conversation_id", conversationId);
                offline.queue(request); draft = ""; saveDraft(); continueAction.run();
            } catch (Exception error) { notice(error.getMessage()); }
        });
        prompt.show();
    }

    private void showOutbox() {
        if (offline == null) return;
        JSONArray queue = offline.outbox();
        if (queue.length() == 0) { notice("Your outbox is empty."); return; }
        String[] labels = new String[queue.length()];
        for (int i = 0; i < queue.length(); i++) {
            String prompt = queue.optJSONObject(i).optString("prompt").replace('\n', ' ');
            labels[i] = "Waiting · " + prompt.substring(0, Math.min(65, prompt.length()));
        }
        new AlertDialog.Builder(this).setTitle("Outbox · saved on phone").setItems(labels, (list, index) -> {
            JSONObject request = queue.optJSONObject(index); if (request == null) return;
            new AlertDialog.Builder(this).setTitle("Queued message").setMessage(request.optString("prompt"))
                .setNegativeButton("Keep queued", null).setNeutralButton("Discard", (dialog, which) -> {
                    try { offline.removeQueued(request.optString("request_id")); showChat(); notice("Queued message discarded. It was never sent."); }
                    catch (IOException error) { savingFailed(error); }
                }).setPositiveButton("Send now", (dialog, which) -> sendQueued(request)).show();
        }).setNegativeButton("Close", null).show();
    }

    private void sendQueued(JSONObject request) {
        if (working || pendingSubmission != null) { notice("Finish or stop the current task first."); return; }
        if (!draft.trim().isEmpty()) { notice("Keep editing or save your current draft in Outbox before sending another queued message."); return; }
        if (client == null || !laptopReachable) { notice("Waiting for your laptop. Check Connect, then choose Send now again."); return; }
        if (!engineReady) { notice("Your laptop is connected, but local AI needs attention. Check AI status on the laptop, then choose Send now again."); return; }
        try {
            PairingStore.savePendingRequest(this, request);
            offline.removeQueued(request.optString("request_id"));
            checkpoint(true); pendingSubmission = request; conversationId = request.optLong("conversation_id", 0);
            mode = request.optString("mode", "chat"); messages.clear(); workSteps = new JSONArray(); workState = ""; workResultText = "";
            JSONObject cached = offline.conversation(conversationId);
            answerPreferences = AnswerPreferences.envelope(cached == null ? null : cached.optJSONObject("answer_preferences"));
            messages.add(new Message("user", request.optString("prompt")));
            activeAnswer = new Message("assistant", "Sending saved message…"); messages.add(activeAnswer);
            retryNeeded = true; working = true; showChat(); checkpoint(true); send();
        } catch (IOException error) { savingFailed(error); }
    }

    private void showHistory() {
        if (sites != null) sites.hide();
        conversationLoadSerial++;
        page = "history"; content.removeAllViews(); updateNavigation();
        ScrollView scroll = new ScrollView(this); LinearLayout list = vertical(); list.setPadding(dp(20), dp(20), dp(20), dp(20)); scroll.addView(list);
        TextView title = text("Recent chats", 26, ink); title.setTypeface(null, Typeface.BOLD); list.addView(title); gap(list, 12);
        TextView note = text("Cached titles on this phone · checking laptop…", 14, muted); list.addView(note);
        if (offline != null && offline.outbox().length() > 0) list.addView(button("Outbox (" + offline.outbox().length() + ")", false, view -> showOutbox()));
        LinearLayout rows = vertical(); list.addView(rows);
        renderHistoryRows(rows, offline == null ? new JSONArray() : offline.history(), true);
        content.addView(scroll);
        if (client == null) { note.setText(R.string.history_connect_refresh); gap(list, 20); list.addView(button("Connect laptop", true, view -> showConnect(null))); return; }
        BridgeClient current = client;
        network.execute(() -> {
            try { JSONObject result = current.request("GET", "/v1/conversations", null); ui(() -> {
                if (current != client || !"history".equals(page)) return;
                JSONArray conversations = result.optJSONArray("conversations");
                note.setText(conversations == null || conversations.length() == 0 ? "Your saved chats will appear here." : "Saved on your laptop");
                if (conversations != null && offline != null) try { offline.saveHistory(conversations); } catch (IOException error) { savingFailed(error); }
                setStatus(engineReady ? "Laptop history refreshed" : "History refreshed · local AI unavailable", true); renderHistoryRows(rows, conversations == null ? new JSONArray() : conversations, false);
            }); } catch (IOException error) { ui(() -> { if (current != client) return; if ("history".equals(page)) note.setText(R.string.history_offline_cached); setStatus(error.getMessage(), false); }); }
        });
    }

    private void renderHistoryRows(LinearLayout rows, JSONArray conversations, boolean cached) {
        rows.removeAllViews();
        for (int i = 0; i < conversations.length(); i++) {
            JSONObject conversation = conversations.optJSONObject(i); if (conversation == null) continue;
            long id = conversation.optLong("id"); gap(rows, 10);
            Button item = quietButton(conversation.optString("title", "Conversation"), view -> openConversation(id));
            item.setTextColor(ink); item.setMaxLines(2); item.setEllipsize(TextUtils.TruncateAt.END); item.setGravity(Gravity.START | Gravity.CENTER_VERTICAL);
            LinearLayout row = horizontal(); row.addView(item, new LinearLayout.LayoutParams(0, -2, 1));
            if (!cached) {
                Button delete = quietButton("Delete", view -> { cacheReadOnly = false; confirmDelete(id); });
                delete.setContentDescription("Delete " + conversation.optString("title", "conversation"));
                LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-2, dp(48)); params.setMargins(dp(8), 0, 0, 0); row.addView(delete, params);
            }
            rows.addView(row);
        }
    }

    private void openConversation(long id) {
        if (working) { notice("Finish or stop the current response before opening another chat."); return; }
        if (conversationId != id && !draft.trim().isEmpty()) { protectDraft(() -> openConversation(id)); return; }
        boolean cached = offline != null && offline.conversation(id) != null;
        if (cached) loadConversation(offline.conversation(id), true);
        if (client == null) { notice(cached ? "Showing the copy saved on this phone." : "This chat is not cached yet. Connect to your laptop to open it."); return; } BridgeClient current = client;
        final long loadSerial = ++conversationLoadSerial;
        network.execute(() -> {
            try { JSONObject result = current.request("GET", "/v1/conversations/" + id, null); ui(() -> {
                if (working || current != client || loadSerial != conversationLoadSerial) return;
                if (offline != null) try { offline.saveConversation(result); } catch (IOException error) { savingFailed(error); }
                loadConversation(result, false); setStatus("Conversation loaded from laptop", true);
            }); } catch (IOException error) { ui(() -> { if (current != client || loadSerial != conversationLoadSerial) return; setStatus(error.getMessage(), false); notice(offline != null && offline.conversation(id) != null ? "Offline · showing your cached conversation." : "This chat has not been saved on this phone yet. Connect to your laptop to open it."); }); }
        });
    }

    private void loadConversation(JSONObject result, boolean cached) {
        checkpoint(true); if (conversationId != result.optLong("id")) completedStepsExpanded = false;
        conversationId = result.optLong("id"); messages.clear(); JSONArray rows = result.optJSONArray("messages");
        preferencesLoadSerial++;
        answerPreferences = AnswerPreferences.envelope(result.optJSONObject("answer_preferences"));
        if (rows != null) for (int i = 0; i < rows.length(); i++) {
            JSONObject row = rows.optJSONObject(i); if (row == null) continue;
            String value = row.optString("content"), state = row.optString("status", "finished");
            if (!"finished".equals(state)) value += "\n\n[" + state + "]";
            messages.add(new Message(row.optString("role"), value));
        }
        if (result.optBoolean("truncated")) messages.add(0, new Message("notice", "Showing the most recent part of this conversation."));
        mode = result.optString("mode", "chat");
        workState = result.optString("work_state", result.optString("state", ""));
        workResultText = result.optString("work_result_text", "");
        workSteps = result.optJSONArray("steps"); if (workSteps == null) workSteps = new JSONArray();
        JSONObject work = result.optJSONObject("work");
        if (work != null) restoreWork(work);
        activeAnswer = null; cacheReadOnly = cached; showChat(); checkpoint(true);
    }

    private LinearLayout card() {
        LinearLayout result = vertical(); result.setPadding(dp(16), dp(16), dp(16), dp(16)); result.setBackground(shape(panel, 18, false)); return result;
    }

    private void connectionStep(LinearLayout parent, String number, String title, String detail) {
        LinearLayout row = horizontal(); row.setGravity(Gravity.TOP);
        TextView count = text(number, 12, ink); count.setGravity(Gravity.CENTER); count.setBackground(shape(raised, 14, false));
        row.addView(count, new LinearLayout.LayoutParams(dp(28), dp(28)));
        LinearLayout words = vertical(); words.setPadding(dp(12), 0, 0, 0);
        TextView heading = text(title, 14, ink); heading.setTypeface(null, Typeface.BOLD); words.addView(heading);
        TextView description = text(detail, 13, muted); description.setLineSpacing(dp(2), 1f); words.addView(description);
        row.addView(words, new LinearLayout.LayoutParams(0, -2, 1)); parent.addView(row);
    }

    private String connectionAdvice(IOException error) {
        String message = error.getMessage() == null ? "The laptop could not be reached." : error.getMessage();
        String lower = message.toLowerCase(java.util.Locale.ROOT);
        if (lower.contains("cannot reach") || lower.contains("unreachable") || lower.contains("took too long") || lower.contains("timed out")) {
            return message + "\n\nKeep naadan.ai open on your laptop. Check both devices are on the same Wi-Fi, then open Connect phone on the laptop and run its connection check.";
        }
        return message;
    }

    private void showConnect(String initialCode) {
        if (sites != null) sites.hide();
        conversationLoadSerial++;
        page = "connect"; connectionPageState = null; connectionPageDetail = null; content.removeAllViews(); updateNavigation();
        ScrollView scroll = new ScrollView(this); scroll.setClipToPadding(false);
        LinearLayout layout = vertical(); layout.setPadding(dp(20), dp(18), dp(20), dp(24)); scroll.addView(layout);
        TextView title = text("Connect your laptop", 28, ink); title.setTypeface(null, Typeface.BOLD); layout.addView(title); gap(layout, 10);
        layout.addView(text("Your phone, powered by the local AI on your laptop.", 15, muted)); gap(layout, 22);
        LinearLayout permission = card();
        permission.addView(text(getString(R.string.lan_explanation), 14, ink));
        gap(permission, 12);
        permission.addView(button(getString(R.string.lan_allow), true, view -> LocalNetworkAccess.request(this)));
        lanPrompt = permission;
        layout.addView(permission);
        if (pairing != null) {
            LinearLayout paired = card();
            String address; try { address = new URI(pairing.url).getHost(); } catch (Exception error) { address = "your laptop"; }
            TextView saved = text("Saved laptop", 16, ink); saved.setTypeface(null, Typeface.BOLD); paired.addView(saved); gap(paired, 6);
            TextView addressDetails = text(address, 13, muted); addressDetails.setVisibility(View.GONE);
            paired.addView(quietButton("Connection details", view -> addressDetails.setVisibility(addressDetails.getVisibility() == View.VISIBLE ? View.GONE : View.VISIBLE)));
            savedAddress = addressDetails;
            paired.addView(addressDetails); gap(paired, 8);
            connectionPageState = text(phoneStatus(true, laptopReachable, engineReady, false, checkingConnection,
                    searching, working, savingProblem), 13, muted);
            paired.addView(connectionPageState); gap(paired, 10);
            connectionPageDetail = text("", 12, muted); paired.addView(connectionPageDetail); renderPhoneState();
            LinearLayout actions = vertical();
            actions.addView(button("Check connection", false, view -> checkConnection(true)));
            actions.addView(button("Find laptop on Wi-Fi", false, view -> findLaptop(true)));
            actions.addView(text("Finds your saved laptop on the current Wi-Fi and verifies its existing identity. No messages are sent automatically.", 12, muted));
            lanActions = actions;
            paired.addView(actions);
            paired.addView(quietButton("Forget this laptop", view -> {
                if (working || sites != null && sites.isBusy()) { notice("Finish or stop current Chat, Work and Sites tasks before forgetting this laptop."); return; }
                new AlertDialog.Builder(this).setTitle("Forget this laptop?").setMessage("This removes its phone cache, drafts and queued messages. Your saved chats stay on the laptop.")
                    .setNegativeButton("Keep laptop", null).setPositiveButton("Forget", (dialog, which) -> {
                        if (client != null) client.close(); client = null; checkingConnection = false; pairing = null; pendingSubmission = null; activeJob = null;
                        if (sites != null) sites.close();
                        PairingStore.clear(this); NaadanWidgetProvider.updateAll(this); status = "Connect your laptop"; model = "Local AI on your laptop";
                        try { offline = new OfflineStore(this); savingProblem = false; } catch (IOException error) { offline = null; savingProblem = true; }
                        initializeSites();
                        draft = ""; messages.clear(); conversationId = 0; cacheReadOnly = false;
                        answerPreferences = AnswerPreferences.envelope(null); defaultsLoaded = false; preferencesLoadSerial++;
                        laptopReachable = false; renderPhoneState(); showConnect(null);
                    }).show();
            }));
            layout.addView(paired); gap(layout, 20);
        }
        LinearLayout setup = vertical();
        if (pairing != null && initialCode == null) {
            setup.setVisibility(View.GONE);
            layout.addView(quietButton("Update connection code or pair another laptop", view -> setup.setVisibility(setup.getVisibility() == View.VISIBLE ? View.GONE : View.VISIBLE)));
        }
        layout.addView(setup);
        LinearLayout steps = card();
        connectionStep(steps, "1", "Use the same Wi-Fi", "Connect your phone and laptop to the same network."); gap(steps, 16);
        connectionStep(steps, "2", "Prepare your laptop", "Open naadan.ai and choose Connect phone at the top. After rotating a phone credential or renewing its certificate, copy the new connection code here. Only use a code from your own laptop."); gap(steps, 16);
        connectionStep(steps, "3", "Connect this phone", "Paste the code below, then tap Connect.");
        setup.addView(steps); gap(setup, 22);
        TextView field = text("Paste connection code", 14, ink); field.setTypeface(null, Typeface.BOLD); setup.addView(field); gap(setup, 8);
        EditText code = new EditText(this); code.setTextColor(ink); code.setHintTextColor(muted); code.setTextSize(14);
        code.setHint("Connection code from your laptop"); code.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE | InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD);
        code.setMinLines(2); code.setMaxLines(4); code.setPadding(dp(14), dp(12), dp(14), dp(12)); code.setBackground(shape(panel, 14, true));
        code.setSaveEnabled(false); code.setContentDescription("Laptop connection code"); if (initialCode != null) code.setText(initialCode); setup.addView(code);
        setup.addView(quietButton("Paste from clipboard", view -> {
            ClipboardManager clipboard = (ClipboardManager) getSystemService(CLIPBOARD_SERVICE);
            if (clipboard.hasPrimaryClip() && clipboard.getPrimaryClip().getItemCount() > 0) code.setText(clipboard.getPrimaryClip().getItemAt(0).coerceToText(this));
            else notice("Copy the connection code from your laptop first.");
        })); gap(setup, 6);
        TextView resultLabel = text("Only use a code from your own laptop.", 12, muted);
        Button connect = button("Connect", true, view -> {
            if (!LocalNetworkAccess.allowed(this)) { refreshLanAccess(); return; }
            if (submitting) { notice("Wait for this delivery attempt to finish before updating the connection. Your pending message is kept."); return; }
            try {
                PairingStore.Pairing candidate = PairingStore.parse(code.getText().toString()); BridgeClient next = new BridgeClient(candidate);
                PairingStore.Pairing startedWith = pairing;
                resultLabel.setText(R.string.connection_connecting); resultLabel.setTextColor(muted); view.setEnabled(false);
                boolean changedLaptop = pairing != null && !pairing.sameIdentity(candidate);
                boolean credentialRefresh = pairing != null && pairing.sameIdentity(candidate);
                if (changedLaptop && working) {
                    next.close(); view.setEnabled(true); resultLabel.setText(R.string.connection_identity_busy); return;
                }
                if (changedLaptop && BridgeRecovery.blocksIdentityReplacement(draft, pendingSubmission != null,
                        offline == null ? 0 : offline.outbox().length(), sites != null && sites.hasDrafts())) {
                    next.close(); view.setEnabled(true);
                    resultLabel.setText(R.string.connection_identity_unsent); return;
                }
                if (changedLaptop && sites != null && sites.isBusy()) {
                    next.close(); view.setEnabled(true); resultLabel.setText(R.string.connection_sites_busy); return;
                }
                Runnable connectNow = () -> network.execute(() -> {
                    if (!LocalNetworkAccess.allowed(this)) {
                        next.close();
                        ui(() -> { refreshLanAccess(); view.setEnabled(lanAllowed); });
                        return;
                    }
                    try { JSONObject info = next.request("GET", "/v1/status", null); ui(() -> {
                        if (pairing != startedWith || !LocalNetworkAccess.allowed(this)) {
                            next.close(); refreshLanAccess(); view.setEnabled(lanAllowed); return;
                        }
                        try { PairingStore.save(this, candidate); }
                        catch (IOException error) { next.close(); view.setEnabled(true); resultLabel.setText(error.getMessage()); return; }
                        if (changedLaptop && sites != null) sites.close();
                        if (changedLaptop && offline != null) offline.clear();
                        pollSerial++;
                        if (client != null) client.close(); pairing = candidate; client = next; checkingConnection = false; code.setText("");
                        if (changedLaptop) initializeSites();
                        if (!credentialRefresh) {
                            pendingSubmission = null; PairingStore.clearPendingRequest(this); messages.clear(); conversationId = 0;
                            answerPreferences = AnswerPreferences.envelope(null); defaultsLoaded = false; preferencesLoadSerial++;
                            if (changedLaptop) draft = "";
                            activeAnswer = null; workSteps = new JSONArray(); cacheReadOnly = false;
                        }
                        saveDraft(); checkpoint(true);
                        setStatus(runtimeStatus(info), true); showChat(); loadDefaultPreferences();
                        if (credentialRefresh && activeJob != null) schedulePoll(0);
                    }); } catch (IOException error) { next.close(); ui(() -> {
                        view.setEnabled(lanAllowed); ((Button) view).setText(R.string.try_again); resultLabel.setText(connectionAdvice(error)); resultLabel.setTextColor(ink);
                        scroll.post(() -> scroll.smoothScrollTo(0, Math.max(0, setup.getTop() + resultLabel.getTop() - dp(200))));
                    }); }
                });
                if (changedLaptop) new AlertDialog.Builder(this).setTitle("Replace the saved laptop certificate?")
                    .setMessage("The certificate is different. This can mean certificate renewal or a different laptop. Verify the code directly on your own laptop. Accepting removes the previous laptop's phone cache; saved chats remain on that laptop. Unsent messages must be preserved first.")
                    .setNegativeButton("Keep current", (dialog, which) -> { next.close(); view.setEnabled(true); })
                    .setPositiveButton("Trust this code", (dialog, which) -> connectNow.run()).show();
                else connectNow.run();
            } catch (IOException error) { resultLabel.setText(connectionAdvice(error)); resultLabel.setTextColor(ink); }
        }); setup.addView(connect, new LinearLayout.LayoutParams(-1, dp(48))); gap(setup, 12); setup.addView(resultLabel); gap(layout, 28);
        connectButton = connect;
        updateLanControls();
        TextView widgetTitle = text("Add to your home screen", 20, ink); widgetTitle.setTypeface(null, Typeface.BOLD); layout.addView(widgetTitle); gap(layout, 8);
        layout.addView(text("Start a chat or open your workspace with a widget. Your private messages stay inside the app.", 13, muted)); gap(layout, 14);
        layout.addView(button("Add workspace widget", false, view -> {
            if (!NaadanWidgetProvider.requestPin(this, true)) notice("Long-press your home screen, choose Widgets, then find naadan.ai.");
        })); gap(layout, 10);
        layout.addView(button("Add quick ask widget", false, view -> {
            if (!NaadanWidgetProvider.requestPin(this, false)) notice("Long-press your home screen, choose Widgets, then find naadan.ai.");
        })); gap(layout, 24);
        boolean dark = bg == Color.parseColor("#212121");
        layout.addView(quietButton(dark ? "Appearance: Dark · switch to Light" : "Appearance: Light · switch to Dark", view -> {
            String enteredCode = code.getText().toString();
            getSharedPreferences("naadan_ui", MODE_PRIVATE).edit().putBoolean("dark", !dark).apply();
            buildShell(); showConnect(enteredCode);
        })); content.addView(scroll);
    }

    private void checkConnection(boolean report) {
        if (!LocalNetworkAccess.allowed(this)) { refreshLanAccess(); return; }
        if (client == null) { if (report) notice(status); return; }
        if (checkingConnection || searching) return;
        checkingConnection = true; renderPhoneState();
        BridgeClient current = client;
        network.execute(() -> {
            try { JSONObject info = current.request("GET", "/v1/status", null); ui(() -> {
                if (current != client) return;
                checkingConnection = false;
                setStatus(runtimeStatus(info), true);
                loadDefaultPreferences();
                if (report) notice("Laptop connection verified");
                if (activeJob != null) schedulePoll(0);
            }); } catch (IOException error) { ui(() -> {
                if (current != client) return;
                checkingConnection = false;
                setStatus(error.getMessage(), false); if (report) notice(error.getMessage()); if (!(error instanceof BridgeClient.ApiException)) findLaptop(false);
            }); }
        });
    }

    private void findLaptop(boolean extended) {
        if (pairing == null || searching || !visible || destroyed || !LocalNetworkAccess.allowed(this)) return;
        if (!extended && System.currentTimeMillis() < nextAutoSearch) return;
        nextAutoSearch = System.currentTimeMillis() + 60000;
        searching = true; setStatus("Finding your trusted laptop on Wi-Fi…", false);
        PairingStore.Pairing previous = pairing;
        network.execute(() -> {
            try {
                if (!LocalNetworkAccess.allowed(this)) {
                    ui(() -> { searching = false; refreshLanAccess(); });
                    return;
                }
                LaptopDiscovery.Found found = LaptopDiscovery.find(this, previous, extended,
                        () -> visible && !destroyed && LocalNetworkAccess.allowed(this));
                if (!LocalNetworkAccess.allowed(this)) {
                    ui(() -> { searching = false; refreshLanAccess(); });
                    return;
                }
                if (found == null) { ui(() -> {
                    searching = false;
                    if (pairing != previous) return;
                    setStatus("Laptop unavailable. Keep it awake; run Connect phone on the laptop if Windows needs attention.", false);
                    if (extended) notice("Your trusted laptop was not found in this bounded Wi-Fi search. Try the laptop's connection check or copy a fresh code.");
                }); return; }
                BridgeClient next = new BridgeClient(found.pairing, found.network, 4000, 8000);
                ui(() -> {
                    searching = false;
                    if (pairing != previous || !visible || !LocalNetworkAccess.allowed(this)) { next.close(); return; }
                    try { PairingStore.save(this, found.pairing); }
                    catch (IOException error) { next.close(); setStatus(error.getMessage(), false); return; }
                    if (client != null) client.close(); pairing = found.pairing; client = next; checkingConnection = false;
                    setStatus(runtimeStatus(found.status), true);
                    if (activeJob != null) schedulePoll(0);
                    if (savedAddress != null) savedAddress.setText(URI.create(pairing.url).getHost());
                });
            } catch (IOException error) { ui(() -> { searching = false; if (pairing == previous) { setStatus(error.getMessage(), false); if (extended) notice(error.getMessage()); } }); }
        });
    }

    private void setStatus(String value, boolean reachable) {
        status = value == null ? "Check your laptop connection" : value;
        laptopReachable = reachable; renderPhoneState();
        PairingStore.cacheStatus(this, reachable ? "Laptop reachable" : "Laptop unavailable", model);
        NaadanWidgetProvider.updateAll(this);
    }

    private String runtimeStatus(JSONObject info) {
        model = info.optString("model", model);
        engineReady = engineAvailable(info);
        return engineReady ? info.optBoolean("busy") ? "Laptop is working · " + model : "Ready · " + model
                : "Laptop connected · local AI unavailable. " + info.optString("status_message", "Check AI status on your laptop.");
    }

    static boolean engineAvailable(JSONObject info) {
        return info.optBoolean("runtime_ready", true) && info.optBoolean("model_available", true);
    }

    private void copy(String value) {
        ((ClipboardManager) getSystemService(CLIPBOARD_SERVICE)).setPrimaryClip(ClipData.newPlainText("naadan.ai message", value));
    }
}
