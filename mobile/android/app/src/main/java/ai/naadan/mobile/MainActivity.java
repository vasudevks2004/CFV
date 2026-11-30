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
import android.os.Bundle;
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
import android.view.WindowManager;
import android.view.inputmethod.EditorInfo;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.IOException;
import java.net.URI;
import java.util.ArrayList;
import java.util.UUID;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledFuture;
import java.util.concurrent.TimeUnit;

/** Native phone companion. Inference and durable chat history remain on the paired laptop. */
public final class MainActivity extends Activity {
    private final ScheduledExecutorService network = Executors.newScheduledThreadPool(2);
    private final ArrayList<Message> messages = new ArrayList<>();
    private volatile boolean destroyed, visible;
    private long pollSerial;
    private ScheduledFuture<?> polling;
    private ScheduledFuture<?> heartbeat;
    private PairingStore.Pairing pairing;
    private BridgeClient client;
    private FrameLayout content;
    private TextView connectionStatus, chatStatus;
    private LinearLayout messageList;
    private ScrollView chatScroll;
    private EditText composer;
    private Button sendButton, stopButton;
    private final Button[] navButtons = new Button[3];
    private String page = "chat", draft = "", model = "Local AI on your laptop", status = "Connect your laptop";
    private long conversationId;
    private String activeJob;
    private Message activeAnswer;
    private JSONObject pendingSubmission;
    private boolean working, submitting, retryNeeded;
    private boolean laptopReachable;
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
        if (state != null) draft = state.getString("draft", "");
        pairing = PairingStore.load(this);
        if (pairing != null) {
            try { client = new BridgeClient(pairing); status = "Checking laptop…"; }
            catch (IOException error) { status = error.getMessage(); }
            model = PairingStore.cachedModel(this);
        }
        pendingSubmission = PairingStore.loadPendingRequest(this);
        activeJob = getSharedPreferences("naadan_ui", MODE_PRIVATE).getString("job", null);
        conversationId = getSharedPreferences("naadan_ui", MODE_PRIVATE).getLong("conversation", 0);
        buildShell();
        if (pairing == null) showConnect(null);
        else if (pendingSubmission != null) {
            conversationId = pendingSubmission.optLong("conversation_id", 0);
            messages.add(new Message("user", pendingSubmission.optString("prompt")));
            activeAnswer = new Message("assistant", "Reconnecting to your request…");
            messages.add(activeAnswer);
            working = true;
            retryNeeded = true;
            showChat();
        } else if (activeJob != null) {
            working = true;
            activeAnswer = new Message("assistant", "Resuming your response…");
            messages.add(activeAnswer);
            showChat();
        } else showChat();
        handleIntent(getIntent());
    }

    @Override protected void onStart() {
        super.onStart(); visible = true;
        if (client != null) checkConnection(false);
        heartbeat = network.scheduleWithFixedDelay(() -> ui(() -> {
            if (visible && client != null && activeJob == null) checkConnection(false);
        }), 20, 20, TimeUnit.SECONDS);
        if (activeJob != null) schedulePoll(0);
    }

    @Override protected void onStop() {
        visible = false;
        if (polling != null) polling.cancel(false);
        if (heartbeat != null) heartbeat.cancel(false);
        super.onStop();
    }

    @Override protected void onDestroy() {
        destroyed = true; visible = false; pollSerial++;
        if (polling != null) polling.cancel(true);
        if (client != null) client.close();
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
        String[] pages = {"chat", "history", "connect"};
        for (int i = 0; i < navButtons.length; i++) if (navButtons[i] != null) {
            boolean selected = pages[i].equals(page);
            navButtons[i].setTextColor(selected ? ink : muted);
            navButtons[i].setTypeface(null, selected ? Typeface.BOLD : Typeface.NORMAL);
            navButtons[i].setBackground(new RippleDrawable(ColorStateList.valueOf(raised), shape(selected ? panel : Color.TRANSPARENT, 16, false), null));
        }
    }
    private void gap(LinearLayout parent, int height) {
        View view = new View(this); parent.addView(view, new LinearLayout.LayoutParams(1, dp(height)));
    }
    private void notice(String value) { Toast.makeText(this, value, Toast.LENGTH_LONG).show(); }
    private void ui(Runnable action) { if (!destroyed) runOnUiThread(() -> { if (!destroyed) action.run(); }); }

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
        LinearLayout header = horizontal(); header.setPadding(dp(18), dp(8), dp(18), dp(8)); header.setMinimumHeight(dp(60));
        ImageView logo = new ImageView(this); logo.setImageResource(R.drawable.naadan_logo); logo.setContentDescription("naadan.ai logo");
        header.addView(logo, new LinearLayout.LayoutParams(dp(26), dp(26)));
        TextView brand = text("naadan.ai", 18, ink); brand.setTypeface(null, Typeface.BOLD); brand.setPadding(dp(9), 0, 0, 0);
        header.addView(brand, new LinearLayout.LayoutParams(0, -2, 1));
        connectionStatus = text("", 11, muted); connectionStatus.setSingleLine(true); connectionStatus.setMaxWidth(dp(124));
        connectionStatus.setEllipsize(TextUtils.TruncateAt.END); connectionStatus.setPadding(dp(12), dp(8), dp(12), dp(8));
        connectionStatus.setBackground(shape(panel, 18, false)); connectionStatus.setOnClickListener(view -> showConnect(null));
        connectionStatus.setContentDescription("Laptop connection: " + status); header.addView(connectionStatus); renderConnectionChip();
        shell.addView(header);
        content = new FrameLayout(this); shell.addView(content, new LinearLayout.LayoutParams(-1, 0, 1));
        View divider = new View(this); divider.setBackgroundColor(line); shell.addView(divider, new LinearLayout.LayoutParams(-1, dp(1)));
        LinearLayout navigation = horizontal(); navigation.setPadding(dp(14), dp(4), dp(14), dp(4));
        String[] labels = {"Chat", "History", "Connect"};
        for (int i = 0; i < labels.length; i++) {
            String label = labels[i];
            Button nav = quietButton(label, view -> {
                if ("Chat".equals(label)) showChat(); else if ("History".equals(label)) showHistory(); else showConnect(null);
            });
            navButtons[i] = nav;
            LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(0, dp(48), 1); params.setMargins(dp(3), 0, dp(3), 0);
            navigation.addView(nav, params);
        }
        shell.addView(navigation); setContentView(shell); updateNavigation();
    }

    private void renderConnectionChip() {
        if (connectionStatus == null) return;
        connectionStatus.setText(pairing == null ? "Connect laptop" : laptopReachable ? "Connected" : status.startsWith("Checking") ? "Checking…" : "Check connection");
        connectionStatus.setContentDescription("Laptop connection: " + status);
    }

    private void showChat() {
        page = "chat"; content.removeAllViews(); updateNavigation();
        LinearLayout layout = vertical(); layout.setPadding(dp(16), dp(4), dp(16), dp(8));
        LinearLayout modes = horizontal(); modes.setBackground(shape(panel, 24, false));
        for (String value : new String[]{"chat", "work"}) {
            Button select = quietButton("chat".equals(value) ? "Chat" : "Work", view -> chooseMode(value));
            select.setTextColor(value.equals(mode) ? ink : muted); select.setTypeface(null, value.equals(mode) ? Typeface.BOLD : Typeface.NORMAL);
            select.setBackground(new RippleDrawable(ColorStateList.valueOf(line), shape(value.equals(mode) ? raised : Color.TRANSPARENT, 24, false), null));
            modes.addView(select, new LinearLayout.LayoutParams(dp(84), dp(48)));
        }
        LinearLayout.LayoutParams modeParams = new LinearLayout.LayoutParams(-2, dp(48)); modeParams.gravity = Gravity.CENTER_HORIZONTAL;
        layout.addView(modes, modeParams); gap(layout, 4);
        LinearLayout toolbar = horizontal();
        TextView heading = text(conversationId == 0 ? "New conversation" : "Conversation", 12, muted);
        toolbar.addView(heading, new LinearLayout.LayoutParams(0, -2, 1));
        toolbar.addView(quietButton("New chat", view -> newChat())); layout.addView(toolbar);
        if (conversationId != 0) toolbar.addView(quietButton("Delete", view -> confirmDelete(conversationId)));
        chatScroll = new ScrollView(this); chatScroll.setFillViewport(true); chatScroll.setClipToPadding(false);
        messageList = vertical(); messageList.setPadding(0, dp(16), 0, dp(18)); chatScroll.addView(messageList);
        layout.addView(chatScroll, new LinearLayout.LayoutParams(-1, 0, 1));
        if (messages.isEmpty()) {
            LinearLayout welcome = vertical(); welcome.setPadding(dp(8), dp(34), dp(8), dp(24));
            TextView title = text("work".equals(mode) ? "What are we working on?" : "How can I help?", 30, ink); title.setTypeface(null, Typeface.BOLD);
            welcome.addView(title); gap(welcome, 12);
            welcome.addView(text("work".equals(mode) ? "Turn a request into a plan, a draft and a saved result." : "Ask a question, write something, or explore an idea.", 15, muted));
            gap(welcome, 22);
            welcome.addView(button("work".equals(mode) ? "Plan a project" : "Explore an idea", false, view -> {
                composer.setText("work".equals(mode) ? "Help me plan " : "Help me think through "); composer.requestFocus();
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
            public void onTextChanged(CharSequence s, int start, int before, int count) { draft = s.toString(); }
            public void afterTextChanged(Editable value) {}
        });
        composer.setOnEditorActionListener((view, action, event) -> { if (action == EditorInfo.IME_ACTION_SEND) { send(); return true; } return false; });
        composeCard.addView(composer, new LinearLayout.LayoutParams(0, -2, 1));
        stopButton = quietButton("Stop", view -> stop()); composeCard.addView(stopButton, new LinearLayout.LayoutParams(-2, dp(48)));
        sendButton = button("↑", true, view -> send()); sendButton.setContentDescription("Send message");
        sendButton.setPadding(0, 0, 0, 0); sendButton.setTextSize(21);
        LinearLayout.LayoutParams sendParams = new LinearLayout.LayoutParams(dp(48), dp(48)); sendParams.setMargins(dp(8), 0, 0, 0); composeCard.addView(sendButton, sendParams);
        layout.addView(composeCard);
        chatStatus = text(pairing == null ? "Connect your laptop to start chatting." :
                "work".equals(mode) ? "Plan, draft and save · " + model : model + " · On your laptop", 11, muted);
        chatStatus.setMaxLines(2); chatStatus.setEllipsize(TextUtils.TruncateAt.END);
        chatStatus.setPadding(dp(3), dp(8), dp(3), 0); chatStatus.setOnClickListener(view -> { if (!laptopReachable) showConnect(null); }); layout.addView(chatStatus);
        content.addView(layout, new FrameLayout.LayoutParams(-1, -1)); updateControls();
    }

    private void drawMessages() {
        if (!"chat".equals(page) || messageList == null) return;
        messageList.removeAllViews();
        if ("work".equals(mode) && workSteps.length() > 0) {
            LinearLayout plan = vertical(); plan.setPadding(dp(14), dp(12), dp(14), dp(12)); plan.setBackground(shape(panel, 14, true));
            plan.addView(text("Work plan", 15, ink)); gap(plan, 8);
            for (int i = 0; i < workSteps.length(); i++) {
                JSONObject step = workSteps.optJSONObject(i); if (step == null) continue;
                String state = step.optString("state", "queued");
                String symbol = "finished".equals(state) ? "✓ " : "working".equals(state) ? "◉ " : "• ";
                plan.addView(text(symbol + step.optString("title") + " · " + state, 12, muted));
            }
            messageList.addView(plan); gap(messageList, 16);
        }
        for (Message message : messages) {
            LinearLayout item = vertical(); item.setPadding(dp(14), dp(13), dp(14), dp(14));
            if ("user".equals(message.role)) item.setBackground(shape(raised, 15, false));
            TextView role = text("user".equals(message.role) ? "You" : "notice".equals(message.role) ? "Connection" : "naadan.ai", 12, muted);
            item.addView(role); gap(item, 7);
            TextView body = text("", 16, ink); body.setLineSpacing(dp(4), 1f); body.setTextIsSelectable(true);
            body.setText(markdown(message.text));
            body.setOnLongClickListener(view -> { copy(message.text); notice("Message copied"); return true; });
            item.addView(body);
            LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, -2); params.setMargins(0, 0, 0, dp(14)); messageList.addView(item, params);
        }
        if (chatScroll != null) chatScroll.post(() -> chatScroll.fullScroll(View.FOCUS_DOWN));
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
        conversationId = 0; messages.clear(); activeAnswer = null; draft = ""; workSteps = new JSONArray();
        getSharedPreferences("naadan_ui", MODE_PRIVATE).edit().remove("conversation").apply(); showChat();
    }

    private void chooseMode(String value) {
        if (working || pendingSubmission != null) { notice("Finish or stop the current task before switching modes."); return; }
        mode = value;
        getSharedPreferences("naadan_ui", MODE_PRIVATE).edit().putString("mode", mode).apply();
        showChat();
    }

    private void confirmDelete(long id) {
        if (working || pendingSubmission != null) { notice("Finish or stop the current task before deleting a chat."); return; }
        new AlertDialog.Builder(this).setTitle("Delete conversation?")
            .setMessage("Delete this conversation and all its messages? This cannot be undone.")
            .setNegativeButton("Keep chat", null).setPositiveButton("Delete", (dialog, which) -> {
                if (client == null) return;
                BridgeClient current = client;
                network.execute(() -> {
                    try { current.request("DELETE", "/v1/conversations/" + id, null); ui(() -> {
                        if (conversationId == id) { conversationId = 0; messages.clear(); activeAnswer = null; workSteps = new JSONArray();
                            getSharedPreferences("naadan_ui", MODE_PRIVATE).edit().remove("conversation").apply(); }
                        showHistory(); notice("Conversation deleted");
                    }); } catch (IOException error) { ui(() -> notice(error.getMessage())); }
                });
            }).show();
    }

    private void updateControls() {
        if (!"chat".equals(page) || composer == null) return;
        boolean retry = pendingSubmission != null && retryNeeded && !submitting;
        composer.setEnabled(!working);
        sendButton.setText(retry ? "↻" : "↑"); sendButton.setContentDescription(retry ? "Retry the pending message" : "Send message");
        sendButton.setEnabled(client != null && (!working || retry) && !submitting); sendButton.setAlpha(sendButton.isEnabled() ? 1f : .4f);
        sendButton.setVisibility(!working || retry ? View.VISIBLE : View.GONE);
        stopButton.setVisibility(working ? View.VISIBLE : View.GONE); stopButton.setEnabled(activeJob != null && !submitting);
    }

    private void send() {
        if (client == null) { showConnect(null); return; }
        if (submitting || (working && pendingSubmission == null)) return;
        try {
            if (pendingSubmission == null) {
                String prompt = draft.trim(); if (prompt.isEmpty()) return;
                if (prompt.length() > 12000) { notice("Please shorten this message to 12,000 characters or fewer."); return; }
                JSONObject request = new JSONObject().put("prompt", prompt).put("request_id", UUID.randomUUID().toString()).put("mode", mode);
                if (conversationId != 0) request.put("conversation_id", conversationId);
                PairingStore.savePendingRequest(this, request);
                pendingSubmission = request; messages.add(new Message("user", prompt));
                activeAnswer = new Message("assistant", "Thinking…"); messages.add(activeAnswer);
                draft = ""; if (composer != null) composer.setText("");
            }
            working = true; submitting = true; retryNeeded = false; drawMessages(); updateControls();
            JSONObject request = pendingSubmission; BridgeClient current = client;
            network.execute(() -> {
                try { JSONObject result = current.request("POST", "/v1/chat", request); ui(() -> {
                    submitting = false; pendingSubmission = null; PairingStore.clearPendingRequest(this);
                    acceptJob(result); if (working) schedulePoll(0);
                }); }
                catch (IOException error) { ui(() -> {
                    submitting = false;
                    if (error instanceof BridgeClient.ApiException) {
                        working = false; PairingStore.clearPendingRequest(this); pendingSubmission = null;
                        activeAnswer.text = error.getMessage();
                    } else { retryNeeded = true; activeAnswer.text = "Connection interrupted. Tap retry to safely check this same request."; }
                    setStatus(error.getMessage(), false); drawMessages(); updateControls();
                }); }
            });
        } catch (Exception error) { notice(error.getMessage() == null ? "This message could not be prepared." : error.getMessage()); }
    }

    private void acceptJob(JSONObject result) {
        mode = result.optString("mode", mode);
        workSteps = result.optJSONArray("steps"); if (workSteps == null) workSteps = new JSONArray();
        activeJob = result.optString("id", ""); conversationId = result.optLong("conversation_id", conversationId);
        String state = result.optString("state", "failed"), value = result.optString("text", "");
        working = "working".equals(state) || "idle".equals(state) || "waiting".equals(state);
        if (activeAnswer == null) { activeAnswer = new Message("assistant", ""); messages.add(activeAnswer); }
        activeAnswer.text = value.isEmpty() && working ? "Thinking…" : value;
        if (!working && result.has("error")) activeAnswer.text += "\n\n" + result.optString("error");
        if (!working && "stopped".equals(state) && !result.has("error")) activeAnswer.text += "\n\n[Stopped]";
        if (working) getSharedPreferences("naadan_ui", MODE_PRIVATE).edit().putString("job", activeJob).putLong("conversation", conversationId).apply();
        else { activeJob = null; pollSerial++; getSharedPreferences("naadan_ui", MODE_PRIVATE).edit().remove("job").putLong("conversation", conversationId).apply(); }
        setStatus(working ? "Working on your laptop…" : "Ready · " + model, true); drawMessages(); updateControls();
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
                if (error instanceof BridgeClient.ApiException && (((BridgeClient.ApiException) error).status == 401 || ((BridgeClient.ApiException) error).status == 404)) {
                    working = false; activeJob = null; getSharedPreferences("naadan_ui", MODE_PRIVATE).edit().remove("job").apply();
                    if (activeAnswer != null) activeAnswer.text += "\n\nThe previous task ended. Check History for its saved messages.";
                }
                setStatus(error.getMessage(), false); drawMessages(); updateControls();
                if (working && activeJob != null && visible) schedulePoll(3000);
            }); }
        }, delay, TimeUnit.MILLISECONDS);
    }

    private void stop() {
        if (activeJob == null || submitting || client == null) return;
        submitting = true; updateControls(); String job = activeJob; BridgeClient current = client;
        network.execute(() -> {
            try { JSONObject result = current.request("POST", "/v1/jobs/" + job + "/stop", new JSONObject()); ui(() -> {
                submitting = false; acceptJob(result); if (working) schedulePoll(200);
            }); }
            catch (IOException error) { ui(() -> { submitting = false; setStatus(error.getMessage(), false); updateControls(); }); }
        });
    }

    private void showHistory() {
        page = "history"; content.removeAllViews(); updateNavigation();
        ScrollView scroll = new ScrollView(this); LinearLayout list = vertical(); list.setPadding(dp(20), dp(20), dp(20), dp(20)); scroll.addView(list);
        TextView title = text("Recent chats", 26, ink); title.setTypeface(null, Typeface.BOLD); list.addView(title); gap(list, 12);
        TextView note = text(client == null ? "Connect your laptop to load its chat history." : "Loading from your laptop…", 14, muted); list.addView(note);
        content.addView(scroll);
        if (client == null) { gap(list, 20); list.addView(button("Connect laptop", true, view -> showConnect(null))); return; }
        BridgeClient current = client;
        network.execute(() -> {
            try { JSONObject result = current.request("GET", "/v1/conversations", null); ui(() -> {
                if (!"history".equals(page)) return;
                JSONArray conversations = result.optJSONArray("conversations");
                note.setText(conversations == null || conversations.length() == 0 ? "Your saved chats will appear here." : "Saved on your laptop");
                if (conversations != null) for (int i = 0; i < conversations.length(); i++) {
                    JSONObject conversation = conversations.optJSONObject(i); if (conversation == null) continue;
                    long id = conversation.optLong("id"); gap(list, 10);
                    Button item = quietButton(conversation.optString("title", "Conversation"), view -> openConversation(id));
                    item.setTextColor(ink); item.setMaxLines(2); item.setEllipsize(TextUtils.TruncateAt.END);
                    item.setGravity(Gravity.START | Gravity.CENTER_VERTICAL);
                    LinearLayout row = horizontal(); row.addView(item, new LinearLayout.LayoutParams(0, -2, 1));
                    Button delete = quietButton("Delete", view -> confirmDelete(id));
                    delete.setContentDescription("Delete " + conversation.optString("title", "conversation"));
                    LinearLayout.LayoutParams deleteParams = new LinearLayout.LayoutParams(-2, dp(48)); deleteParams.setMargins(dp(8), 0, 0, 0);
                    row.addView(delete, deleteParams); list.addView(row);
                }
            }); } catch (IOException error) { ui(() -> { if ("history".equals(page)) note.setText(error.getMessage()); setStatus(error.getMessage(), false); }); }
        });
    }

    private void openConversation(long id) {
        if (working) { notice("Finish or stop the current response before opening another chat."); return; }
        if (client == null) return; BridgeClient current = client;
        network.execute(() -> {
            try { JSONObject result = current.request("GET", "/v1/conversations/" + id, null); ui(() -> {
                if (working) return;
                conversationId = id; messages.clear(); JSONArray rows = result.optJSONArray("messages");
                if (rows != null) for (int i = 0; i < rows.length(); i++) {
                    JSONObject row = rows.optJSONObject(i); if (row == null) continue;
                    String value = row.optString("content"); String state = row.optString("status", "finished");
                    if (!"finished".equals(state)) value += "\n\n[" + state + "]";
                    messages.add(new Message(row.optString("role"), value));
                }
                if (result.optBoolean("truncated")) messages.add(0, new Message("notice", "Showing the most recent part of this conversation."));
                activeAnswer = null; showChat();
            }); } catch (IOException error) { ui(() -> notice(error.getMessage())); }
        });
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
        page = "connect"; content.removeAllViews(); updateNavigation();
        ScrollView scroll = new ScrollView(this); scroll.setClipToPadding(false);
        LinearLayout layout = vertical(); layout.setPadding(dp(20), dp(18), dp(20), dp(24)); scroll.addView(layout);
        TextView title = text("Connect your laptop", 28, ink); title.setTypeface(null, Typeface.BOLD); layout.addView(title); gap(layout, 10);
        layout.addView(text("Your phone, powered by the local AI on your laptop.", 15, muted)); gap(layout, 22);
        if (pairing != null) {
            LinearLayout paired = card();
            String address; try { address = new URI(pairing.url).getHost(); } catch (Exception error) { address = "your laptop"; }
            TextView saved = text(laptopReachable ? "Laptop connected" : "A laptop is saved", 16, ink); saved.setTypeface(null, Typeface.BOLD); paired.addView(saved); gap(paired, 6);
            paired.addView(text(address, 13, muted)); gap(paired, 8);
            TextView connectionResult = text(laptopReachable ? "Ready for Chat and Work." : connectionAdvice(new IOException(status)), 13, muted);
            paired.addView(connectionResult); gap(paired, 10);
            Button retry = button("Try again", false, view -> {
                if (client == null) return;
                BridgeClient current = client; view.setEnabled(false); connectionResult.setText("Checking your laptop…");
                network.execute(() -> {
                    try { JSONObject info = current.request("GET", "/v1/status", null); ui(() -> {
                        if (current != client) return;
                        view.setEnabled(true); model = info.optString("model", model); setStatus("Ready · " + model, true);
                        connectionResult.setText("Connected. You can return to Chat.");
                    }); } catch (IOException error) { ui(() -> {
                        if (current != client) return;
                        view.setEnabled(true); setStatus(error.getMessage(), false); connectionResult.setText(connectionAdvice(error));
                    }); }
                });
            }); paired.addView(retry);
            paired.addView(quietButton("Forget this laptop", view -> {
                if (working) { notice("Stop the current response before forgetting this laptop."); return; }
                new AlertDialog.Builder(this).setTitle("Forget this laptop?").setMessage("Your saved chats will stay on the laptop. You can pair again whenever you like.")
                    .setNegativeButton("Keep laptop", null).setPositiveButton("Forget", (dialog, which) -> {
                        if (client != null) client.close(); client = null; pairing = null; pendingSubmission = null; activeJob = null;
                        PairingStore.clear(this); NaadanWidgetProvider.updateAll(this); status = "Connect your laptop"; model = "Local AI on your laptop";
                        laptopReachable = false; renderConnectionChip(); showConnect(null);
                    }).show();
            }));
            layout.addView(paired); gap(layout, 20);
        }
        LinearLayout steps = card();
        connectionStep(steps, "1", "Use the same Wi-Fi", "Connect your phone and laptop to the same network."); gap(steps, 16);
        connectionStep(steps, "2", "Prepare your laptop", "Open naadan.ai and choose Connect phone at the top. If Windows needs a repair, choose Fix Windows connection. Then copy the connection code."); gap(steps, 16);
        connectionStep(steps, "3", "Connect this phone", "Paste the code below, then tap Connect.");
        layout.addView(steps); gap(layout, 22);
        TextView field = text("Paste connection code", 14, ink); field.setTypeface(null, Typeface.BOLD); layout.addView(field); gap(layout, 8);
        EditText code = new EditText(this); code.setTextColor(ink); code.setHintTextColor(muted); code.setTextSize(14);
        code.setHint("Connection code from your laptop"); code.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE | InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD);
        code.setMinLines(2); code.setMaxLines(4); code.setPadding(dp(14), dp(12), dp(14), dp(12)); code.setBackground(shape(panel, 14, true));
        code.setSaveEnabled(false); code.setContentDescription("Laptop connection code"); if (initialCode != null) code.setText(initialCode); layout.addView(code);
        layout.addView(quietButton("Paste from clipboard", view -> {
            ClipboardManager clipboard = (ClipboardManager) getSystemService(CLIPBOARD_SERVICE);
            if (clipboard.hasPrimaryClip() && clipboard.getPrimaryClip().getItemCount() > 0) code.setText(clipboard.getPrimaryClip().getItemAt(0).coerceToText(this));
            else notice("Copy the connection code from your laptop first.");
        })); gap(layout, 6);
        TextView resultLabel = text("Only use a code from your own laptop.", 12, muted);
        Button connect = button("Connect", true, view -> {
            if (working) { notice("Finish or stop the current response before changing laptops."); return; }
            try {
                PairingStore.Pairing candidate = PairingStore.parse(code.getText().toString()); BridgeClient next = new BridgeClient(candidate);
                resultLabel.setText("Connecting securely to your laptop…"); resultLabel.setTextColor(muted); view.setEnabled(false);
                network.execute(() -> {
                    try { JSONObject info = next.request("GET", "/v1/status", null); PairingStore.save(this, candidate); ui(() -> {
                        if (client != null) client.close(); pairing = candidate; client = next; code.setText("");
                        pendingSubmission = null; PairingStore.clearPendingRequest(this); messages.clear(); conversationId = 0;
                        model = info.optString("model", "Local model"); setStatus("Ready · " + model, true); showChat();
                    }); } catch (IOException error) { next.close(); ui(() -> {
                        view.setEnabled(true); ((Button) view).setText("Try again"); resultLabel.setText(connectionAdvice(error)); resultLabel.setTextColor(ink);
                        scroll.post(() -> scroll.smoothScrollTo(0, Math.max(0, resultLabel.getTop() - dp(200))));
                    }); }
                });
            } catch (IOException error) { resultLabel.setText(connectionAdvice(error)); resultLabel.setTextColor(ink); }
        }); layout.addView(connect, new LinearLayout.LayoutParams(-1, dp(48))); gap(layout, 12); layout.addView(resultLabel); gap(layout, 28);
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
        if (client == null) { if (report) showConnect(null); return; }
        BridgeClient current = client;
        network.execute(() -> {
            try { JSONObject info = current.request("GET", "/v1/status", null); ui(() -> {
                if (current != client) return; model = info.optString("model", model);
                setStatus(info.optBoolean("busy") ? "Laptop is working · " + model : "Ready · " + model, true);
                if (report) notice("Laptop connection verified");
                if (activeJob != null) schedulePoll(0);
            }); } catch (IOException error) { ui(() -> { if (current == client) { setStatus(error.getMessage(), false); if (report) notice(error.getMessage()); } }); }
        });
    }

    private void setStatus(String value, boolean reachable) {
        status = value == null ? "Check your laptop connection" : value;
        laptopReachable = reachable; renderConnectionChip();
        if (chatStatus != null && "chat".equals(page)) chatStatus.setText(reachable ? ("work".equals(mode) ? "Plan, draft and save · " : "") + model + " · On your laptop" : status);
        PairingStore.cacheStatus(this, reachable ? "Laptop reachable" : "Laptop unavailable", model);
        NaadanWidgetProvider.updateAll(this);
    }

    private void copy(String value) {
        ((ClipboardManager) getSystemService(CLIPBOARD_SERVICE)).setPrimaryClip(ClipData.newPlainText("naadan.ai message", value));
    }
}
