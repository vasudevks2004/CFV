package ai.naadan.mobile;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.content.res.Configuration;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.text.Editable;
import android.text.InputType;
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
    private PairingStore.Pairing pairing;
    private BridgeClient client;
    private FrameLayout content;
    private TextView connectionStatus, chatStatus;
    private LinearLayout messageList;
    private ScrollView chatScroll;
    private EditText composer;
    private Button sendButton, stopButton;
    private String page = "chat", draft = "", model = "Local AI on your laptop", status = "Connect your laptop";
    private long conversationId;
    private String activeJob;
    private Message activeAnswer;
    private JSONObject pendingSubmission;
    private boolean working, submitting, retryNeeded;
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
        if (client != null) checkConnection(false);
    }

    @Override protected void onStart() {
        super.onStart(); visible = true;
        if (activeJob != null) schedulePoll(0);
    }

    @Override protected void onStop() {
        visible = false;
        if (polling != null) polling.cancel(false);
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
        view.setTextColor(primary ? onAccent : ink); view.setBackground(shape(primary ? accent : raised, 12, false));
        view.setPadding(dp(14), dp(7), dp(14), dp(7)); view.setMinHeight(dp(44)); view.setMinimumHeight(dp(44));
        view.setOnClickListener(action); return view;
    }
    private void gap(LinearLayout parent, int height) {
        View view = new View(this); parent.addView(view, new LinearLayout.LayoutParams(1, dp(height)));
    }
    private void notice(String value) { Toast.makeText(this, value, Toast.LENGTH_LONG).show(); }
    private void ui(Runnable action) { if (!destroyed) runOnUiThread(() -> { if (!destroyed) action.run(); }); }

    private void buildShell() {
        boolean systemDark = (getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES;
        boolean dark = getSharedPreferences("naadan_ui", MODE_PRIVATE).getBoolean("dark", systemDark);
        bg = Color.parseColor(dark ? "#252627" : "#faf9f5"); panel = Color.parseColor(dark ? "#2d2e2f" : "#ffffff");
        raised = Color.parseColor(dark ? "#363738" : "#e8e6df"); ink = Color.parseColor(dark ? "#eceae5" : "#34352f");
        muted = Color.parseColor(dark ? "#a2a29d" : "#77786f"); line = Color.parseColor(dark ? "#414242" : "#d9d9d0");
        accent = Color.parseColor(dark ? "#e4e0d7" : "#393a34"); onAccent = dark ? bg : Color.parseColor("#faf9f5");
        getWindow().setStatusBarColor(bg); getWindow().setNavigationBarColor(bg);
        getWindow().getDecorView().setSystemUiVisibility(dark ? 0 : View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        LinearLayout shell = vertical(); shell.setBackgroundColor(bg); shell.setFitsSystemWindows(true);
        shell.setOnApplyWindowInsetsListener((view, insets) -> {
            view.setPadding(insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(), insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom());
            return insets;
        });
        LinearLayout header = horizontal(); header.setPadding(dp(20), dp(14), dp(20), dp(12));
        ImageView logo = new ImageView(this); logo.setImageResource(R.drawable.naadan_logo); logo.setContentDescription("naadan.ai logo");
        header.addView(logo, new LinearLayout.LayoutParams(dp(30), dp(30)));
        TextView brand = text("naadan.ai", 20, ink); brand.setTypeface(null, Typeface.BOLD); brand.setPadding(dp(10), 0, 0, 0);
        header.addView(brand, new LinearLayout.LayoutParams(0, -2, 1));
        TextView local = text("LOCAL AI", 10, muted); header.addView(local);
        shell.addView(header);
        connectionStatus = text(status, 12, muted); connectionStatus.setPadding(dp(20), 0, dp(20), dp(13)); shell.addView(connectionStatus);
        View divider = new View(this); divider.setBackgroundColor(line); shell.addView(divider, new LinearLayout.LayoutParams(-1, dp(1)));
        content = new FrameLayout(this); shell.addView(content, new LinearLayout.LayoutParams(-1, 0, 1));
        LinearLayout navigation = horizontal(); navigation.setPadding(dp(14), dp(10), dp(14), dp(10));
        String[] labels = {"Chat", "History", "Connect"};
        for (String label : labels) {
            Button nav = button(label, false, view -> {
                if ("Chat".equals(label)) showChat(); else if ("History".equals(label)) showHistory(); else showConnect(null);
            });
            LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(0, dp(44), 1); params.setMargins(dp(4), 0, dp(4), 0);
            navigation.addView(nav, params);
        }
        shell.addView(navigation); setContentView(shell);
    }

    private void showChat() {
        page = "chat"; content.removeAllViews();
        LinearLayout layout = vertical(); layout.setPadding(dp(16), dp(14), dp(16), dp(6));
        LinearLayout modes = horizontal();
        modes.addView(button("Chat", "chat".equals(mode), view -> chooseMode("chat")), new LinearLayout.LayoutParams(0, dp(44), 1));
        LinearLayout.LayoutParams workParams = new LinearLayout.LayoutParams(0, dp(44), 1); workParams.setMargins(dp(8), 0, 0, 0);
        modes.addView(button("Work", "work".equals(mode), view -> chooseMode("work")), workParams);
        layout.addView(modes); gap(layout, 10);
        LinearLayout toolbar = horizontal();
        TextView heading = text(conversationId == 0 ? "New conversation" : "Conversation", 14, muted);
        toolbar.addView(heading, new LinearLayout.LayoutParams(0, -2, 1));
        toolbar.addView(button("New", false, view -> newChat())); layout.addView(toolbar);
        if (conversationId != 0) toolbar.addView(button("Delete", false, view -> confirmDelete(conversationId)));
        chatScroll = new ScrollView(this); chatScroll.setFillViewport(true); chatScroll.setClipToPadding(false);
        messageList = vertical(); messageList.setPadding(0, dp(16), 0, dp(18)); chatScroll.addView(messageList);
        layout.addView(chatScroll, new LinearLayout.LayoutParams(-1, 0, 1));
        if (messages.isEmpty()) {
            LinearLayout welcome = vertical(); welcome.setPadding(dp(8), dp(32), dp(8), dp(24));
            TextView title = text("What shall we work on?", 30, ink); title.setTypeface(Typeface.create("serif", Typeface.NORMAL));
            welcome.addView(title); gap(welcome, 14); welcome.addView(text("A little space for your next big idea.\nPowered by your laptop.", 15, muted));
            gap(welcome, 22);
            welcome.addView(button("Explore an idea", false, view -> { composer.setText("Help me think through "); composer.requestFocus(); }));
            messageList.addView(welcome);
        } else drawMessages();
        LinearLayout composeCard = vertical(); composeCard.setPadding(dp(14), dp(10), dp(14), dp(10)); composeCard.setBackground(shape(panel, 20, true));
        composer = new EditText(this); composer.setTextColor(ink); composer.setHintTextColor(muted); composer.setTextSize(16);
        composer.setHint("Ask naadan.ai anything…"); composer.setBackgroundColor(Color.TRANSPARENT); composer.setPadding(0, dp(4), 0, dp(4));
        composer.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        composer.setMinLines(2); composer.setMaxLines(5); composer.setImeOptions(EditorInfo.IME_ACTION_SEND | EditorInfo.IME_FLAG_NO_EXTRACT_UI);
        composer.setText(draft); composer.setContentDescription("Message to naadan.ai");
        composer.addTextChangedListener(new TextWatcher() {
            public void beforeTextChanged(CharSequence s, int start, int count, int after) {}
            public void onTextChanged(CharSequence s, int start, int before, int count) { draft = s.toString(); }
            public void afterTextChanged(Editable value) {}
        });
        composer.setOnEditorActionListener((view, action, event) -> { if (action == EditorInfo.IME_ACTION_SEND) { send(); return true; } return false; });
        composeCard.addView(composer);
        LinearLayout controls = horizontal();
        TextView modelLabel = text(model, 12, muted); controls.addView(modelLabel, new LinearLayout.LayoutParams(0, -2, 1));
        stopButton = button("Stop", false, view -> stop()); controls.addView(stopButton);
        sendButton = button("↑", true, view -> send()); sendButton.setContentDescription("Send message");
        LinearLayout.LayoutParams sendParams = new LinearLayout.LayoutParams(dp(48), dp(44)); sendParams.setMargins(dp(8), 0, 0, 0); controls.addView(sendButton, sendParams);
        composeCard.addView(controls); layout.addView(composeCard);
        chatStatus = text(pairing == null ? "Connect your laptop to start chatting." :
                "work".equals(mode) ? "Work plans your task, drafts each step and saves text on your laptop." : "Your laptop stays in charge of the AI.", 11, muted);
        chatStatus.setPadding(dp(3), dp(9), dp(3), 0); layout.addView(chatStatus);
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
                    if (activeAnswer != null) activeAnswer.text += "\n\nThe laptop session ended. Reconnect or check History.";
                }
                setStatus(error.getMessage(), false); drawMessages(); updateControls();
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
        page = "history"; content.removeAllViews();
        ScrollView scroll = new ScrollView(this); LinearLayout list = vertical(); list.setPadding(dp(20), dp(20), dp(20), dp(20)); scroll.addView(list);
        TextView title = text("Your conversations", 25, ink); title.setTypeface(null, Typeface.BOLD); list.addView(title); gap(list, 12);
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
                    Button item = button(conversation.optString("title", "Conversation"), false, view -> openConversation(id));
                    item.setGravity(Gravity.START | Gravity.CENTER_VERTICAL);
                    LinearLayout row = horizontal(); row.addView(item, new LinearLayout.LayoutParams(0, -2, 1));
                    Button delete = button("Delete", false, view -> confirmDelete(id));
                    delete.setContentDescription("Delete " + conversation.optString("title", "conversation"));
                    LinearLayout.LayoutParams deleteParams = new LinearLayout.LayoutParams(-2, dp(44)); deleteParams.setMargins(dp(8), 0, 0, 0);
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

    private void showConnect(String initialCode) {
        page = "connect"; content.removeAllViews();
        ScrollView scroll = new ScrollView(this); LinearLayout layout = vertical(); layout.setPadding(dp(20), dp(20), dp(20), dp(24)); scroll.addView(layout);
        TextView title = text("Your laptop, in your pocket.", 28, ink); title.setTypeface(Typeface.create("serif", Typeface.NORMAL)); layout.addView(title); gap(layout, 14);
        layout.addView(text("Your laptop runs the AI. Keep naadan.ai open and both devices on the same Wi-Fi.", 15, muted)); gap(layout, 22);
        if (pairing != null) {
            String address; try { address = new URI(pairing.url).getHost(); } catch (Exception error) { address = "your laptop"; }
            layout.addView(text("Paired with " + address, 16, ink)); gap(layout, 10);
            layout.addView(button("Check laptop connection", false, view -> checkConnection(true))); gap(layout, 10);
            Button forget = button("Forget laptop", false, view -> {
                if (working) { notice("Stop the current response before forgetting this laptop."); return; }
                if (client != null) client.close(); client = null; pairing = null; pendingSubmission = null; activeJob = null;
                PairingStore.clear(this); NaadanWidgetProvider.updateAll(this); status = "Connect your laptop"; model = "Local AI on your laptop";
                connectionStatus.setText(status); showConnect(null);
            }); layout.addView(forget); gap(layout, 24);
        }
        layout.addView(text("1. On your laptop, open Settings → Phone access.\n2. Enable phone access and copy the connection code.\n3. Paste that code below.", 14, muted)); gap(layout, 14);
        EditText code = new EditText(this); code.setTextColor(ink); code.setHintTextColor(muted); code.setTextSize(14);
        code.setHint("Paste connection code"); code.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE | InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD);
        code.setMinLines(2); code.setMaxLines(4); code.setPadding(dp(14), dp(12), dp(14), dp(12)); code.setBackground(shape(panel, 14, true));
        code.setSaveEnabled(false); code.setContentDescription("Laptop connection code"); if (initialCode != null) code.setText(initialCode); layout.addView(code); gap(layout, 10);
        layout.addView(button("Paste from clipboard", false, view -> {
            ClipboardManager clipboard = (ClipboardManager) getSystemService(CLIPBOARD_SERVICE);
            if (clipboard.hasPrimaryClip() && clipboard.getPrimaryClip().getItemCount() > 0) code.setText(clipboard.getPrimaryClip().getItemAt(0).coerceToText(this));
            else notice("Copy your laptop's connection code first.");
        })); gap(layout, 10);
        TextView resultLabel = text("The code includes your laptop's identity. Only paste codes from your own laptop.", 12, muted);
        Button connect = button("Connect & verify", true, view -> {
            if (working) { notice("Finish or stop the current response before changing laptops."); return; }
            try {
                PairingStore.Pairing candidate = PairingStore.parse(code.getText().toString()); BridgeClient next = new BridgeClient(candidate);
                resultLabel.setText("Verifying your laptop…"); view.setEnabled(false);
                network.execute(() -> {
                    try { JSONObject info = next.request("GET", "/v1/status", null); PairingStore.save(this, candidate); ui(() -> {
                        if (client != null) client.close(); pairing = candidate; client = next; code.setText("");
                        pendingSubmission = null; PairingStore.clearPendingRequest(this); messages.clear(); conversationId = 0;
                        model = info.optString("model", "Local model"); setStatus("Ready · " + model, true); showChat();
                    }); } catch (IOException error) { next.close(); ui(() -> { view.setEnabled(true); resultLabel.setText(error.getMessage()); }); }
                });
            } catch (IOException error) { resultLabel.setText(error.getMessage()); }
        }); layout.addView(connect); gap(layout, 12); layout.addView(resultLabel); gap(layout, 26);
        TextView widgetTitle = text("Home-screen widgets", 20, ink); widgetTitle.setTypeface(null, Typeface.BOLD); layout.addView(widgetTitle); gap(layout, 10);
        layout.addView(text("Open a new chat or your recent conversations without searching for the app. Widgets show the last checked connection status, not private messages.", 14, muted)); gap(layout, 12);
        layout.addView(button("Add workspace widget", false, view -> NaadanWidgetProvider.requestPin(this, true))); gap(layout, 10);
        layout.addView(button("Add quick ask widget", false, view -> NaadanWidgetProvider.requestPin(this, false))); gap(layout, 12);
        layout.addView(text("You can also long-press an empty area on your home screen, choose Widgets, then find naadan.ai.", 12, muted)); gap(layout, 22);
        layout.addView(button("Switch light / dark appearance", false, view -> {
            boolean dark = bg == Color.parseColor("#252627"); getSharedPreferences("naadan_ui", MODE_PRIVATE).edit().putBoolean("dark", !dark).apply();
            buildShell(); showConnect(null);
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
        connectionStatus.setText(status);
        if (chatStatus != null && "chat".equals(page)) chatStatus.setText(reachable ? "Local processing on your laptop" : status);
        PairingStore.cacheStatus(this, reachable ? "Laptop reachable" : "Laptop unavailable", model);
        NaadanWidgetProvider.updateAll(this);
    }

    private void copy(String value) {
        ((ClipboardManager) getSystemService(CLIPBOARD_SERVICE)).setPrimaryClip(ClipData.newPlainText("naadan.ai message", value));
    }
}
